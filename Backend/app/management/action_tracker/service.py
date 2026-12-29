"""Action Tracker business logic."""
import calendar
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select, func, delete, update as sql_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.entities import Employee
from app.models.checkin import AppNotification
from app.models.action_tracker import (
    ActionFunction, ActionReference, ActionTask, ActionTaskPerson, ActionTaskAttachment, ActionTaskMessage,
    ActionTaskActivity,
)

log = logging.getLogger(__name__)

STATUSES = [('TODO', 'To Do'), ('IN_PROGRESS', 'In Progress'), ('SUBMITTED', 'Submitted'),
            ('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled')]
STATUS_LABEL = dict(STATUSES)
OPEN = {'TODO', 'IN_PROGRESS', 'SUBMITTED'}
CLOSED = {'COMPLETED', 'CANCELLED'}
GROUPS = [('TODO', 'To Do'), ('IN_PROGRESS', 'In Progress'), ('SUBMITTED', 'Submitted'), ('DELAYED', 'Delayed'),
          ('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled')]
PRIORITIES = [('LOW', 'Low'), ('MEDIUM', 'Medium'), ('HIGH', 'High'), ('CRITICAL', 'Critical')]
FOLLOW_UPS = [('NONE', 'No Follow-up'), ('DAILY', 'Daily'), ('WEEKLY', 'Weekly'), ('BI_WEEKLY', 'Bi-Weekly'),
              ('MONTHLY', 'Monthly')]
# Participants move work forward; closing/reopening needs the creator, the accountable owner or action:manage.
WORK_TRANSITIONS = {'TODO': {'IN_PROGRESS', 'SUBMITTED'}, 'IN_PROGRESS': {'SUBMITTED', 'TODO'},
                    'SUBMITTED': {'IN_PROGRESS'}}
OWNER_TRANSITIONS = {'TODO': {'COMPLETED', 'CANCELLED'}, 'IN_PROGRESS': {'COMPLETED', 'CANCELLED'},
                     'SUBMITTED': {'COMPLETED', 'CANCELLED'}, 'COMPLETED': {'TODO'}, 'CANCELLED': {'TODO'}}
MAX_NAME, MAX_DESC, MAX_MSG = 150, 2000, 2000
REQUIRED = 'This field is required.'
NOTIFY_ACTIVITY, NOTIFY_COMMENT, NOTIFY_CHAT = 'ACTION', 'ACTION_COMMENT', 'ACTION_CHAT'
EDITABLE = ('name', 'description', 'priority', 'function_code', 'reference_code', 'target_date', 'follow_up',
            'accountable_id')


def today() -> date:
    return date.today()


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_follow_up(freq: str, base: date) -> date | None:
    steps = {'DAILY': lambda: base + timedelta(days=1), 'WEEKLY': lambda: base + timedelta(days=7),
             'BI_WEEKLY': lambda: base + timedelta(days=14), 'MONTHLY': lambda: add_months(base, 1)}
    return steps[freq]() if freq in steps else None


def display_status(t: ActionTask, ref: date | None = None) -> str:
    """Delayed is derived: an open task past its target date (as of `ref`, today when not given)."""
    if t.status in OPEN and t.target_date and t.target_date < (ref or today()):
        return 'DELAYED'
    return t.status


class Ctx:
    """Acting user, permission flags and the employee directory for one request."""

    def __init__(self, me: Employee, permissions: set[str], emps: dict[str, Employee]):
        self.me, self.perms, self.emps = me, permissions, emps
        self.manage = 'action:manage' in permissions
        children: dict[str | None, list[str]] = {}
        for e in emps.values():
            children.setdefault(e.manager_id, []).append(e.id)
        team, stack = set(), [me.id]
        while stack:
            for c in children.get(stack.pop(), []):
                if c not in team:
                    team.add(c)
                    stack.append(c)
        self.team = team  # everyone below me in the reporting tree

    def name(self, emp_id):
        e = self.emps.get(emp_id)
        return e.full_name if e else '—'


class ActionTrackerService:
    def __init__(self, db: AsyncSession, me: Employee, permissions: set[str]):
        self.db, self.me, self.permissions = db, me, permissions
        self._ctx: Ctx | None = None

    async def ctx(self) -> Ctx:
        if not self._ctx:
            emps = {e.id: e for e in (await self.db.scalars(select(Employee))).all()}
            self._ctx = Ctx(self.me, self.permissions, emps)
        return self._ctx

    # ------------------------------------------------------------------ helpers
    async def _people(self, task_ids: list[str]) -> dict[str, dict[str, list[str]]]:
        out = {t: {'RESPONSIBLE': [], 'COOWNER': []} for t in task_ids}
        if task_ids:
            for p in (await self.db.scalars(select(ActionTaskPerson).where(ActionTaskPerson.task_id.in_(task_ids)))).all():
                out[p.task_id][p.role].append(p.employee_id)
        return out

    async def _counts(self, col, task_ids, *where):
        if not task_ids:
            return {}
        q = select(col, func.count()).where(col.in_(task_ids), *where).group_by(col)
        return {k: int(v) for k, v in (await self.db.execute(q)).all()}

    @staticmethod
    def _participants(t: ActionTask, people) -> set[str]:
        return {t.created_by_id, t.accountable_id, *people['RESPONSIBLE'], *people['COOWNER']}

    def _involved(self, t, people, ctx: Ctx) -> bool:
        return ctx.me.id in self._participants(t, people)

    def _visible(self, t, people, ctx: Ctx) -> bool:
        return ctx.manage or self._involved(t, people, ctx) or bool(self._participants(t, people) & ctx.team)

    @staticmethod
    def _is_owner(t: ActionTask, ctx: Ctx) -> bool:
        return ctx.manage or ctx.me.id in (t.created_by_id, t.accountable_id)

    def allowed_statuses(self, t: ActionTask, people, ctx: Ctx) -> list[str]:
        allowed = set()
        if self._involved(t, people, ctx) or ctx.manage:
            allowed |= WORK_TRANSITIONS.get(t.status, set())
        if self._is_owner(t, ctx):
            allowed |= OWNER_TRANSITIONS.get(t.status, set())
        return [s for s, _ in STATUSES if s in allowed]

    def _log(self, task_id, action, detail=None):
        self.db.add(ActionTaskActivity(task_id=task_id, actor=self.me.full_name, action=action,
                                       detail=(detail or '')[:500] or None))

    # ------------------------------------------------------------------ in-app notifications
    async def _notify(self, t: ActionTask, recipients: set[str], title: str, body: str | None = None,
                      category: str = NOTIFY_ACTIVITY):
        """Bell notification for every active participant except the person who acted."""
        ctx = await self.ctx()
        for emp_id in recipients - {ctx.me.id, None}:
            e = ctx.emps.get(emp_id)
            if e and e.is_active:
                self.db.add(AppNotification(employee_id=emp_id, category=category, title=title[:200],
                                            body=(body or '')[:1000] or None, link_view='action_tracker', link_ref=t.id))

    async def _mark_read(self, task_id: str, categories: tuple[str, ...]):
        res = await self.db.execute(sql_update(AppNotification).where(
            AppNotification.employee_id == self.me.id, AppNotification.link_ref == task_id,
            AppNotification.category.in_(categories), AppNotification.is_read == False)  # noqa: E712
            .values(is_read=True))
        if res.rowcount:
            await self.db.commit()

    async def _unread(self, task_ids: list[str]) -> dict[str, dict[str, int]]:
        """Unread bell items per task for the current user: {task_id: {'activity', 'comment', 'chat'}}."""
        out: dict[str, dict[str, int]] = {}
        if not task_ids:
            return out
        q = (select(AppNotification.link_ref, AppNotification.category, func.count())
             .where(AppNotification.employee_id == self.me.id, AppNotification.is_read == False,  # noqa: E712
                    AppNotification.link_view == 'action_tracker', AppNotification.link_ref.in_(task_ids))
             .group_by(AppNotification.link_ref, AppNotification.category))
        keys = {NOTIFY_ACTIVITY: 'activity', NOTIFY_COMMENT: 'comment', NOTIFY_CHAT: 'chat'}
        for ref, cat, n in (await self.db.execute(q)).all():
            out.setdefault(ref, {'activity': 0, 'comment': 0, 'chat': 0})[keys.get(cat, 'activity')] += int(n)
        return out

    async def _get(self, task_id) -> ActionTask:
        t = await self.db.get(ActionTask, task_id)
        if not t:
            raise HTTPException(404, 'Task not found')
        return t

    async def _require_visible(self, t: ActionTask):
        ctx = await self.ctx()
        people = (await self._people([t.id]))[t.id]
        if not self._visible(t, people, ctx):
            raise HTTPException(404, 'Task not found')
        return ctx, people

    @staticmethod
    def _fail(errors: dict[str, str], message='Please correct the highlighted fields.'):
        raise HTTPException(422, {'message': message, 'errors': [{'field': k, 'message': v} for k, v in errors.items()]})

    @staticmethod
    def _exts():
        return {e.strip().lower().lstrip('.') for e in settings.action_attachment_extensions.split(',') if e.strip()}

    # ------------------------------------------------------------------ lookups
    async def lookups(self):
        ctx = await self.ctx()
        funcs = (await self.db.scalars(select(ActionFunction).where(ActionFunction.is_active == True)
                                       .order_by(ActionFunction.sort_order))).all()
        refs = (await self.db.scalars(select(ActionReference).where(ActionReference.is_active == True)
                                      .order_by(ActionReference.sort_order))).all()
        people = sorted([e for e in ctx.emps.values() if e.is_active], key=lambda e: e.full_name)
        return {
            'statuses': [{'code': c, 'label': l} for c, l in STATUSES],
            'groups': [{'code': c, 'label': l} for c, l in GROUPS],
            'priorities': [{'code': c, 'label': l} for c, l in PRIORITIES],
            'follow_ups': [{'code': c, 'label': l} for c, l in FOLLOW_UPS],
            'functions': [{'code': f.code, 'name': f.name} for f in funcs],
            'references': [{'code': r.code, 'name': r.name, 'function_code': r.function_code} for r in refs],
            'people': [{'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code,
                        'designation_code': e.designation_code} for e in people],
            'attachments': {'extensions': sorted(self._exts()), 'max_mb': settings.action_attachment_max_mb,
                            'max_count': settings.action_attachment_max_count},
            'can_create': 'action:create' in ctx.perms,
            'can_set_status': ctx.manage,
            'can_manage': ctx.manage,
            'allow_past_target_date': settings.action_allow_past_target_date,
            'me': {'id': ctx.me.id, 'name': ctx.me.full_name},
        }

    # ------------------------------------------------------------------ validation
    async def _validate(self, body: dict, ctx: Ctx, *, existing: ActionTask | None) -> dict:
        errors: dict[str, str] = {}
        d = dict(body)
        d['name'] = (d.get('name') or '').strip()
        d['description'] = (d.get('description') or '').strip()
        if not d['name']:
            errors['name'] = REQUIRED
        elif len(d['name']) > MAX_NAME:
            errors['name'] = f'Task Name must be at most {MAX_NAME} characters.'
        if len(d['description']) > MAX_DESC:  # Description is optional
            errors['description'] = f'Description must be at most {MAX_DESC} characters.'

        d['priority'] = d.get('priority') or None
        if d['priority'] and d['priority'] not in dict(PRIORITIES):
            errors['priority'] = 'Select a valid priority.'

        active_funcs = set((await self.db.scalars(select(ActionFunction.code).where(ActionFunction.is_active == True))).all())
        if not d.get('function_code'):
            errors['function_code'] = REQUIRED
        elif d['function_code'] not in active_funcs:
            errors['function_code'] = 'Selected Function is not active.'
        d['reference_code'] = d.get('reference_code') or None
        if d['reference_code']:
            ref = await self.db.scalar(select(ActionReference).where(ActionReference.code == d['reference_code'],
                                                                     ActionReference.is_active == True))
            if not ref:
                errors['reference_code'] = 'Selected Reference is not active.'
            elif ref.function_code and ref.function_code != d.get('function_code'):
                errors['reference_code'] = 'Reference is not applicable to the selected Function.'

        td = d.get('target_date')
        if isinstance(td, str):
            try:
                td = date.fromisoformat(td) if td else None
            except ValueError:
                errors['target_date'] = 'Enter a valid date.'
                td = None
        d['target_date'] = td
        date_changed = not existing or existing.target_date != td
        if td and td < today() and date_changed and not settings.action_allow_past_target_date:
            errors['target_date'] = 'Target Date cannot be earlier than today.'

        if not d.get('follow_up'):
            errors['follow_up'] = REQUIRED
        elif d['follow_up'] not in dict(FOLLOW_UPS):
            errors['follow_up'] = 'Select a valid follow-up.'

        def active(emp_id):
            e = ctx.emps.get(emp_id)
            return e is not None and e.is_active

        if not d.get('accountable_id'):
            errors['accountable_id'] = REQUIRED
        elif not active(d['accountable_id']):
            errors['accountable_id'] = 'Accountable must be an active user.'
        for key in ('responsible_ids', 'coowner_ids'):
            ids = list(dict.fromkeys(d.get(key) or []))
            if any(not active(i) for i in ids):
                errors[key] = 'Only active users can be selected.'
            d[key] = ids

        status = d.get('status') or (existing.status if existing else 'TODO')
        if status not in STATUS_LABEL:
            errors['status'] = 'Select a valid status.'
        elif not existing and status != 'TODO' and not ctx.manage:
            errors['status'] = 'Only authorised users can create a task in a status other than To Do.'
        d['status'] = status

        att_ids = list(dict.fromkeys(d.get('attachment_ids') or []))
        if att_ids:
            atts = (await self.db.scalars(select(ActionTaskAttachment).where(ActionTaskAttachment.id.in_(att_ids)))).all()
            if len([a for a in atts if a.task_id is None and a.uploaded_by_id == ctx.me.id]) != len(att_ids):
                errors['attachments'] = 'Please wait for all attachments to finish uploading.'
            current = 0
            if existing:
                current = int(await self.db.scalar(select(func.count()).select_from(ActionTaskAttachment)
                                                   .where(ActionTaskAttachment.task_id == existing.id)) or 0)
            if current + len(att_ids) > settings.action_attachment_max_count:
                errors['attachments'] = f'A task can have at most {settings.action_attachment_max_count} attachments.'
        d['attachment_ids'] = att_ids

        if d.get('parent_id'):
            parent = await self.db.get(ActionTask, d['parent_id'])
            if not parent:
                errors['parent_id'] = 'Parent task not found.'
            elif parent.parent_id:
                errors['parent_id'] = 'Sub-tasks can only be added to a top-level task.'
            elif parent.status not in OPEN:
                errors['parent_id'] = 'Sub-tasks can only be added to an open task.'
        if errors:
            self._fail(errors)
        return d

    async def _set_people(self, task_id, d):
        await self.db.execute(delete(ActionTaskPerson).where(ActionTaskPerson.task_id == task_id))
        for role, key in (('RESPONSIBLE', 'responsible_ids'), ('COOWNER', 'coowner_ids')):
            for emp_id in d[key]:
                self.db.add(ActionTaskPerson(task_id=task_id, employee_id=emp_id, role=role))

    async def _attach(self, task_id, att_ids):
        if att_ids:
            for a in (await self.db.scalars(select(ActionTaskAttachment).where(ActionTaskAttachment.id.in_(att_ids)))).all():
                a.task_id = task_id

    # ------------------------------------------------------------------ commands
    async def create(self, body: dict):
        ctx = await self.ctx()
        if 'action:create' not in ctx.perms:
            raise HTTPException(403, 'You do not have permission to create tasks')
        key = (body.get('request_key') or '').strip()[:64] or None
        if key:
            dup = await self.db.scalar(select(ActionTask).where(ActionTask.request_key == key))
            if dup:
                return {**(await self.detail(dup.id)), 'duplicate': True}
        d = await self._validate(body, ctx, existing=None)
        if d.get('parent_id'):
            await self._require_visible(await self._get(d['parent_id']))

        t = None
        for attempt in range(3):
            seq = int(await self.db.scalar(select(func.coalesce(func.max(ActionTask.seq), 0))) or 0) + 1
            t = ActionTask(
                seq=seq, task_code=f'AT-{seq:06d}', name=d['name'], description=d['description'], status=d['status'],
                priority=d['priority'], function_code=d['function_code'], reference_code=d['reference_code'],
                target_date=d['target_date'], follow_up=d['follow_up'],
                next_follow_up_date=next_follow_up(d['follow_up'], today()) if d['status'] in OPEN else None,
                accountable_id=d['accountable_id'], created_by_id=ctx.me.id, parent_id=d.get('parent_id'),
                request_key=key, updated_by=ctx.me.username,
                completed_at=datetime.now(timezone.utc) if d['status'] == 'COMPLETED' else None,
            )
            self.db.add(t)
            try:
                await self.db.flush()
                break
            except IntegrityError:
                await self.db.rollback()
                if key and await self.db.scalar(select(ActionTask).where(ActionTask.request_key == key)):
                    raise HTTPException(409, 'Your task is already being created. Please wait.')
                if attempt == 2:
                    raise HTTPException(500, 'Task could not be created. Please try again.')
        await self._set_people(t.id, d)
        await self._attach(t.id, d['attachment_ids'])
        self._log(t.id, 'CREATED', f'Created as {STATUS_LABEL[t.status]}')
        recipients = {t.created_by_id, t.accountable_id, *d['responsible_ids'], *d['coowner_ids']}
        await self._notify(t, recipients, f'New task assigned: {t.task_code}',
                           f'{t.name} · by {ctx.me.full_name}' + (f' · target {t.target_date:%d %b %Y}' if t.target_date else ''))
        if t.parent_id:
            parent = await self._get(t.parent_id)
            self._log(parent.id, 'SUBTASK_ADDED', f'{t.task_code} {t.name}')
            pp = (await self._people([parent.id]))[parent.id]
            await self._notify(parent, self._participants(parent, pp) - recipients,
                               f'Sub-task added to {parent.task_code}', f'{t.task_code} {t.name} · by {ctx.me.full_name}')
        await self.db.commit()
        return await self.detail(t.id)

    async def update(self, task_id, body: dict):
        t = await self._get(task_id)
        ctx, old_people = await self._require_visible(t)
        if not self._is_owner(t, ctx):
            raise HTTPException(403, 'Only the task creator, the accountable owner or an administrator can edit this task')
        if t.is_archived:
            raise HTTPException(409, 'Archived tasks cannot be edited')
        before = self._participants(t, old_people)
        d = await self._validate({**body, 'status': t.status, 'parent_id': None}, ctx, existing=t)
        changes = [f for f in EDITABLE if getattr(t, f) != d[f]]
        if t.follow_up != d['follow_up']:
            t.next_follow_up_date = next_follow_up(d['follow_up'], today()) if t.status in OPEN else None
        for f in EDITABLE:
            setattr(t, f, d[f])
        t.updated_by = ctx.me.username
        await self._set_people(t.id, d)
        await self._attach(t.id, d['attachment_ids'])
        summary = ', '.join(c.replace('_id', '').replace('_', ' ') for c in changes) or 'people / attachments'
        self._log(t.id, 'UPDATED', summary)
        after = {t.created_by_id, t.accountable_id, *d['responsible_ids'], *d['coowner_ids']}
        await self._notify(t, after - before, f'New task assigned: {t.task_code}', f'{t.name} · by {ctx.me.full_name}')
        await self._notify(t, after & before, f'{t.task_code} updated', f'{t.name} · {summary} · by {ctx.me.full_name}'
                           + (f" · {len(d['attachment_ids'])} attachment(s) added" if d['attachment_ids'] else ''))
        await self.db.commit()
        return await self.detail(t.id)

    async def change_status(self, task_id, status: str, note: str | None):
        t = await self._get(task_id)
        ctx, people = await self._require_visible(t)
        if t.is_archived or status not in self.allowed_statuses(t, people, ctx):
            raise HTTPException(409, f'You cannot move this task from {STATUS_LABEL[t.status]} to {STATUS_LABEL.get(status, status)}')
        if status == 'COMPLETED':
            open_subs = await self.db.scalar(select(func.count()).select_from(ActionTask).where(
                ActionTask.parent_id == t.id, ActionTask.status.in_(OPEN)))
            if open_subs:
                raise HTTPException(409, f'Complete or cancel the {open_subs} open sub-task(s) first')
        old, note = t.status, (note or '').strip()
        t.status = status
        t.completed_at = datetime.now(timezone.utc) if status == 'COMPLETED' else None
        t.next_follow_up_date = next_follow_up(t.follow_up, today()) if status in OPEN else None
        t.updated_by = ctx.me.username
        self._log(t.id, 'STATUS', f'{STATUS_LABEL[old]} → {STATUS_LABEL[status]}' + (f' · {note[:300]}' if note else ''))
        if note:
            self.db.add(ActionTaskMessage(task_id=t.id, channel='COMMENT', author_id=ctx.me.id,
                                          body=f'[{STATUS_LABEL[status]}] {note[:MAX_MSG]}'))
        await self._notify(t, self._participants(t, people), f'{t.task_code} moved to {STATUS_LABEL[status]}',
                           f'{t.name} · {STATUS_LABEL[old]} → {STATUS_LABEL[status]} by {ctx.me.full_name}'
                           + (f' · “{note[:200]}”' if note else ''))
        await self.db.commit()
        return await self.detail(t.id)

    async def set_archived(self, task_id, archived: bool):
        t = await self._get(task_id)
        ctx, people = await self._require_visible(t)
        if not self._is_owner(t, ctx):
            raise HTTPException(403, 'Only the task creator, the accountable owner or an administrator can archive this task')
        if archived and t.status in OPEN:
            raise HTTPException(409, 'Only completed or cancelled tasks can be archived')
        t.is_archived = archived
        self._log(t.id, 'ARCHIVED' if archived else 'RESTORED')
        await self._notify(t, self._participants(t, people), f"{t.task_code} {'archived' if archived else 'restored'}",
                           f'{t.name} · by {ctx.me.full_name}')
        await self.db.commit()
        return await self.detail(t.id)

    # ------------------------------------------------------------------ queries
    def _row(self, t: ActionTask, people, ctx: Ctx, funcs, refs, att, com, subs, codes, unread=None):
        ds = display_status(t)
        return {
            'unread': (unread or {}).get(t.id, {'activity': 0, 'comment': 0, 'chat': 0}),
            'id': t.id, 'task_code': t.task_code, 'name': t.name, 'status': t.status,
            'status_label': STATUS_LABEL[t.status], 'group': ds,
            'priority': t.priority, 'priority_label': dict(PRIORITIES).get(t.priority),
            'function_code': t.function_code, 'function': funcs.get(t.function_code, t.function_code),
            'reference_code': t.reference_code, 'reference': refs.get(t.reference_code) if t.reference_code else None,
            'accountable': {'id': t.accountable_id, 'name': ctx.name(t.accountable_id)},
            'responsible': [{'id': i, 'name': ctx.name(i)} for i in people['RESPONSIBLE']],
            'coowners': [{'id': i, 'name': ctx.name(i)} for i in people['COOWNER']],
            'target_date': t.target_date.isoformat() if t.target_date else None, 'overdue': ds == 'DELAYED',
            'follow_up': t.follow_up, 'follow_up_label': dict(FOLLOW_UPS)[t.follow_up],
            'next_follow_up_date': t.next_follow_up_date.isoformat() if t.next_follow_up_date else None,
            'added_by': {'id': t.created_by_id, 'name': ctx.name(t.created_by_id)},
            'created_at': t.created_at, 'updated_at': t.updated_at, 'completed_at': t.completed_at,
            'attachment_count': att.get(t.id, 0), 'comment_count': com.get(t.id, 0), 'subtask_count': subs.get(t.id, 0),
            'parent_id': t.parent_id, 'parent_code': codes.get(t.parent_id), 'is_archived': t.is_archived,
        }

    async def _names(self):
        funcs = {f.code: f.name for f in (await self.db.scalars(select(ActionFunction))).all()}
        refs = {r.code: r.name for r in (await self.db.scalars(select(ActionReference))).all()}
        return funcs, refs

    async def _visible_tasks(self, archived: bool | None):
        ctx = await self.ctx()
        q = select(ActionTask)
        if archived is not None:
            q = q.where(ActionTask.is_archived == archived)
        tasks = list((await self.db.scalars(q)).all())
        people = await self._people([t.id for t in tasks])
        return ctx, [t for t in tasks if self._visible(t, people[t.id], ctx)], people

    async def list(self, *, q=None, group=None, priority=None, function_code=None, reference_code=None,
                   accountable_id=None, follow_up=None, scope='all', archived=False, show_subtasks=False, due=None, target_date=None):
        ctx, tasks, people = await self._visible_tasks(archived)
        ids = [t.id for t in tasks]
        att = await self._counts(ActionTaskAttachment.task_id, ids)
        com = await self._counts(ActionTaskMessage.task_id, ids, ActionTaskMessage.channel == 'COMMENT')
        subs = await self._counts(ActionTask.parent_id, ids)
        unread = await self._unread(ids)
        codes = {t.id: t.task_code for t in tasks}
        funcs, refs = await self._names()
        if not show_subtasks:
            tasks = [t for t in tasks if not t.parent_id]
        if q:
            needle = q.strip().lower()
            tasks = [t for t in tasks if needle in t.task_code.lower() or needle in t.name.lower()]
        filters = [(priority, 'priority'), (function_code, 'function_code'), (reference_code, 'reference_code'),
                   (accountable_id, 'accountable_id'), (follow_up, 'follow_up')]
        for value, attr in filters:
            if value:
                tasks = [t for t in tasks if getattr(t, attr) == value]
        me = ctx.me.id
        if scope == 'accountable':
            tasks = [t for t in tasks if t.accountable_id == me]
        elif scope == 'assigned':
            tasks = [t for t in tasks if me in people[t.id]['RESPONSIBLE'] + people[t.id]['COOWNER']]
        elif scope == 'created':
            tasks = [t for t in tasks if t.created_by_id == me]
        if due == 'today':
            # Today's "To close today" line: not completed / cancelled, target date today or earlier
            tasks = [t for t in tasks if t.target_date and t.target_date <= today() and t.status not in ('COMPLETED', 'CANCELLED')]
        elif due == 'delayed':
            tasks = [t for t in tasks if t.target_date and t.target_date < today() and t.status not in ('COMPLETED', 'CANCELLED')]
        elif due == 'week':
            # the same tasks the Today page's "Due this week" card counts: open, target date from today to 7 days ahead
            end = today() + timedelta(days=7)
            tasks = [t for t in tasks if t.target_date and today() <= t.target_date <= end and t.status in OPEN]
        if target_date:
            tasks = [t for t in tasks if t.target_date == target_date]
        rows = [self._row(t, people[t.id], ctx, funcs, refs, att, com, subs, codes, unread) for t in tasks]
        if group:
            rows = [r for r in rows if r['group'] == group]
        rows.sort(key=lambda r: (r['target_date'] or '9999-12-31', r['task_code']))
        if show_subtasks:
            present = {r['id'] for r in rows}
            children: dict[str, list] = {}
            for r in rows:
                if r['parent_id'] in present:
                    children.setdefault(r['parent_id'], []).append(r)
            ordered = []
            for r in rows:
                if r['parent_id'] not in present:
                    ordered.append(r)
                    ordered.extend(children.get(r['id'], []))
            rows = ordered
        groups = [{'code': c, 'label': l, 'count': sum(1 for r in rows if r['group'] == c),
                   'tasks': [r for r in rows if r['group'] == c]} for c, l in GROUPS]
        return {'groups': groups, 'total': len(rows)}

    async def detail(self, task_id):
        t = await self._get(task_id)
        ctx, people = await self._require_visible(t)
        await self._mark_read(t.id, (NOTIFY_ACTIVITY,))  # opening the task acknowledges its activity updates
        funcs, refs = await self._names()
        att_rows = (await self.db.scalars(select(ActionTaskAttachment).where(ActionTaskAttachment.task_id == t.id)
                                          .order_by(ActionTaskAttachment.created_at))).all()
        com = await self._counts(ActionTaskMessage.task_id, [t.id], ActionTaskMessage.channel == 'COMMENT')
        sub_rows = (await self.db.scalars(select(ActionTask).where(ActionTask.parent_id == t.id)
                                          .order_by(ActionTask.seq))).all()
        parent = await self.db.get(ActionTask, t.parent_id) if t.parent_id else None
        row = self._row(t, people, ctx, funcs, refs, {t.id: len(att_rows)}, com, {t.id: len(sub_rows)},
                        {parent.id: parent.task_code} if parent else {}, await self._unread([t.id]))
        activity = (await self.db.scalars(select(ActionTaskActivity).where(ActionTaskActivity.task_id == t.id)
                                          .order_by(ActionTaskActivity.created_at.desc()))).all()
        involved = self._involved(t, people, ctx)
        return {
            **row, 'description': t.description, 'parent_name': parent.name if parent else None,
            'attachments': [{'id': a.id, 'file_name': a.file_name, 'size_bytes': a.size_bytes,
                             'uploaded_by': ctx.name(a.uploaded_by_id), 'uploaded_at': a.created_at} for a in att_rows],
            'subtasks': [{'id': s.id, 'task_code': s.task_code, 'name': s.name, 'status': s.status,
                          'status_label': STATUS_LABEL[s.status], 'group': display_status(s),
                          'accountable': ctx.name(s.accountable_id),
                          'target_date': s.target_date.isoformat() if s.target_date else None} for s in sub_rows],
            'activity': [{'actor': a.actor, 'action': a.action, 'detail': a.detail, 'at': a.created_at} for a in activity],
            'permissions': {
                'can_edit': self._is_owner(t, ctx) and not t.is_archived,
                'allowed_statuses': [] if t.is_archived else self.allowed_statuses(t, people, ctx),
                'can_archive': self._is_owner(t, ctx) and t.status in CLOSED and not t.is_archived,
                'can_restore': self._is_owner(t, ctx) and t.is_archived,
                'can_add_subtask': (not t.parent_id and not t.is_archived and t.status in OPEN
                                    and 'action:create' in ctx.perms and (involved or ctx.manage)),
                'can_message': involved or ctx.manage,
            },
        }

    # ------------------------------------------------------------------ comments & chat
    async def messages(self, task_id, channel: str):
        t = await self._get(task_id)
        ctx, _ = await self._require_visible(t)
        await self._mark_read(t.id, (NOTIFY_COMMENT if channel == 'COMMENT' else NOTIFY_CHAT,))
        order = ActionTaskMessage.created_at.desc() if channel == 'COMMENT' else ActionTaskMessage.created_at.asc()
        rows = (await self.db.scalars(select(ActionTaskMessage).where(
            ActionTaskMessage.task_id == t.id, ActionTaskMessage.channel == channel).order_by(order))).all()
        return [{'id': m.id, 'author': {'id': m.author_id, 'name': ctx.name(m.author_id)}, 'body': m.body,
                 'created_at': m.created_at, 'mine': m.author_id == ctx.me.id} for m in rows]

    async def post_message(self, task_id, channel: str, body: str):
        t = await self._get(task_id)
        ctx, people = await self._require_visible(t)
        if not (self._involved(t, people, ctx) or ctx.manage):
            raise HTTPException(403, 'Only the task creator and assignees can post on this task')
        text = (body or '').strip()
        if not text:
            self._fail({'body': REQUIRED})
        if len(text) > MAX_MSG:
            self._fail({'body': f'Message must be at most {MAX_MSG} characters.'})
        self.db.add(ActionTaskMessage(task_id=t.id, channel=channel, author_id=ctx.me.id, body=text))
        await self._notify(t, self._participants(t, people),
                           f"New {'comment' if channel == 'COMMENT' else 'chat message'} on {t.task_code}",
                           f'{ctx.me.full_name}: {text[:300]}', NOTIFY_COMMENT if channel == 'COMMENT' else NOTIFY_CHAT)
        await self.db.commit()
        return await self.messages(task_id, channel)

    # ------------------------------------------------------------------ attachments
    @staticmethod
    def _use_blob() -> bool:
        cs = settings.azure_storage_connection_string or ''
        return bool(settings.blob_managed_identity_enabled or (cs and 'UseDevelopmentStorage' not in cs))

    @staticmethod
    def _blob_client():
        from azure.storage.blob.aio import BlobServiceClient
        if settings.blob_managed_identity_enabled:
            from azure.identity.aio import DefaultAzureCredential
            return BlobServiceClient(settings.azure_storage_account_url, credential=DefaultAzureCredential())
        return BlobServiceClient.from_connection_string(settings.azure_storage_connection_string)

    async def upload(self, file: UploadFile):
        ctx = await self.ctx()
        if 'action:create' not in ctx.perms and 'action:update' not in ctx.perms:
            raise HTTPException(403, 'You do not have permission to upload attachments')
        name = Path(file.filename or 'file').name
        if Path(name).suffix.lower().lstrip('.') not in self._exts():
            raise HTTPException(415, 'This file type is not supported.')
        limit = settings.action_attachment_max_mb * 1024 * 1024
        content = await file.read(limit + 1)
        if len(content) > limit:
            raise HTTPException(413, 'The selected file exceeds the maximum allowed size.')
        if not content:
            raise HTTPException(422, 'The selected file is empty.')
        key = f"action-tracker/{date.today():%Y/%m}/{uuid.uuid4()}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}"
        if self._use_blob():
            async with self._blob_client() as client:
                container = client.get_container_client(settings.azure_storage_container)
                try:
                    await container.create_container()
                except Exception as exc:
                    if 'ContainerAlreadyExists' not in str(exc):
                        raise
                await container.get_blob_client(key).upload_blob(content, overwrite=False, content_type=file.content_type)
            storage = 'BLOB'
        else:
            path = Path(settings.local_storage_path) / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            storage = 'LOCAL'
        a = ActionTaskAttachment(file_name=name[:255], content_type=file.content_type, size_bytes=len(content),
                                 storage=storage, storage_key=key, uploaded_by_id=ctx.me.id)
        self.db.add(a)
        await self.db.commit()
        return {'id': a.id, 'file_name': a.file_name, 'size_bytes': a.size_bytes}

    async def remove_attachment(self, attachment_id):
        ctx = await self.ctx()
        a = await self.db.get(ActionTaskAttachment, attachment_id)
        if not a:
            raise HTTPException(404, 'Attachment not found')
        if a.task_id:
            t = await self._get(a.task_id)
            _, people = await self._require_visible(t)
            if not (self._is_owner(t, ctx) or a.uploaded_by_id == ctx.me.id):
                raise HTTPException(403, 'You cannot remove this attachment')
            self._log(t.id, 'ATTACHMENT_REMOVED', a.file_name)
            await self._notify(t, self._participants(t, people), f'Attachment removed on {t.task_code}',
                               f'{a.file_name} · by {ctx.me.full_name}')
        elif a.uploaded_by_id != ctx.me.id:
            raise HTTPException(404, 'Attachment not found')
        if a.storage == 'LOCAL':
            Path(settings.local_storage_path, a.storage_key).unlink(missing_ok=True)
        else:
            async with self._blob_client() as client:
                await client.get_container_client(settings.azure_storage_container).delete_blob(a.storage_key)
        await self.db.delete(a)
        await self.db.commit()

    async def download(self, attachment_id):
        a = await self.db.get(ActionTaskAttachment, attachment_id)
        if not a:
            raise HTTPException(404, 'Attachment not found')
        ctx = await self.ctx()
        if a.task_id:
            await self._require_visible(await self._get(a.task_id))
        elif a.uploaded_by_id != ctx.me.id:
            raise HTTPException(404, 'Attachment not found')
        if a.storage == 'LOCAL':
            path = Path(settings.local_storage_path, a.storage_key)
            if not path.exists():
                raise HTTPException(404, 'File is no longer available')
            return a, path.read_bytes()
        async with self._blob_client() as client:
            blob = client.get_container_client(settings.azure_storage_container).get_blob_client(a.storage_key)
            return a, await (await blob.download_blob()).readall()

    # ------------------------------------------------------------------ action taken report
    async def report(self, on: date | None = None):
        ctx, tasks, _ = await self._visible_tasks(archived=None)
        funcs, _ = await self._names()
        ref = on or today()  # the "as of" date picked on the Today page
        if on:  # a task that did not exist yet on that date is not counted
            tasks = [t for t in tasks if t.created_at and t.created_at.date() <= on]
        rows = [(t, display_status(t, ref)) for t in tasks]
        by_group = {c: sum(1 for _, g in rows if g == c) for c, _ in GROUPS}

        def on_time(t):
            return t.status == 'COMPLETED' and (not t.target_date or (t.completed_at and t.completed_at.date() <= t.target_date))

        def agg(key_fn, label_fn):
            out = {}
            for t, g in rows:
                k = key_fn(t)
                r = out.setdefault(k, {'key': k, 'label': label_fn(k), 'total': 0, 'open': 0, 'delayed': 0,
                                       'completed': 0, 'cancelled': 0, 'on_time': 0})
                r['total'] += 1
                r['open'] += g in OPEN
                r['delayed'] += g == 'DELAYED'
                r['completed'] += t.status == 'COMPLETED'
                r['cancelled'] += t.status == 'CANCELLED'
                r['on_time'] += on_time(t)
            for r in out.values():
                base = r['total'] - r['cancelled']
                r['completion_pct'] = round(r['completed'] / base * 100, 1) if base else None
                r['on_time_pct'] = round(r['on_time'] / r['completed'] * 100, 1) if r['completed'] else None
            return sorted(out.values(), key=lambda r: (-r['delayed'], -r['open'], r['label']))

        completed = [t for t, _ in rows if t.status == 'COMPLETED']
        overdue = sorted([t for t, g in rows if g == 'DELAYED'], key=lambda t: t.target_date)
        week = ref + timedelta(days=7)
        return {
            'summary': {
                'total': len(rows), 'open': sum(1 for _, g in rows if g in OPEN or g == 'DELAYED'),
                'delayed': by_group['DELAYED'], 'completed': len(completed), 'cancelled': by_group['CANCELLED'],
                'on_time_pct': round(sum(on_time(t) for t in completed) / len(completed) * 100, 1) if completed else None,
                'due_this_week': sum(1 for t, g in rows if g in OPEN and t.target_date and ref <= t.target_date <= week),
            },
            'by_group': [{'code': c, 'label': l, 'count': by_group[c]} for c, l in GROUPS],
            'by_function': agg(lambda t: t.function_code, lambda k: funcs.get(k, k)),
            'by_accountable': agg(lambda t: t.accountable_id, ctx.name),
            'overdue': [{'id': t.id, 'task_code': t.task_code, 'name': t.name, 'accountable': ctx.name(t.accountable_id),
                         'target_date': t.target_date.isoformat(), 'days_overdue': (ref - t.target_date).days,
                         'status_label': STATUS_LABEL[t.status]} for t in overdue[:25]],
        }


# ------------------------------------------------------------------ follow-up emails
async def run_follow_ups(db: AsyncSession, run_date: date | None = None) -> dict:
    """Email follow-up reminders for open tasks whose follow-up is due, then advance the schedule."""
    run_date = run_date or today()
    tasks = (await db.scalars(select(ActionTask).where(
        ActionTask.status.in_(OPEN), ActionTask.is_archived == False, ActionTask.follow_up != 'NONE',
        ActionTask.next_follow_up_date.is_not(None), ActionTask.next_follow_up_date <= run_date))).all()
    if not tasks:
        return {'due': 0, 'emailed': 0, 'not_sent': 0}
    emps = {e.id: e for e in (await db.scalars(select(Employee))).all()}
    people: dict[str, set] = {}
    for p in (await db.scalars(select(ActionTaskPerson).where(ActionTaskPerson.task_id.in_([t.id for t in tasks])))).all():
        people.setdefault(p.task_id, set()).add(p.employee_id)
    sender = None
    if settings.sendgrid_api_key:
        from app.services.sendgrid_email import SendGridEmailService
        sender = SendGridEmailService()
    emailed = not_sent = 0
    for t in tasks:
        recipients = sorted({emps[i].email for i in {t.accountable_id, *people.get(t.id, set())}
                             if i in emps and emps[i].is_active and emps[i].email})
        overdue = bool(t.target_date and t.target_date < run_date)
        subject = f"[Action Tracker] {'OVERDUE · ' if overdue else ''}Follow-up: {t.task_code} {t.name}"
        html = (f"<p>Reminder for task <b>{t.task_code} – {t.name}</b>.</p>"
                f"<p>Status: {STATUS_LABEL[t.status]}<br>Target date: {t.target_date or '—'}<br>"
                f"Follow-up: {dict(FOLLOW_UPS)[t.follow_up]}</p><p>{t.description[:500]}</p>")
        sent = 0
        if sender:
            for r in recipients:
                try:
                    await sender.send(r, subject, html)
                    sent += 1
                except Exception:
                    log.exception('Follow-up email to %s failed for %s', r, t.task_code)
        emailed += sent
        not_sent += 0 if sent else 1
        for emp_id in {t.accountable_id, *people.get(t.id, set())}:
            if emp_id in emps and emps[emp_id].is_active:
                db.add(AppNotification(employee_id=emp_id, category=NOTIFY_ACTIVITY, link_view='action_tracker', link_ref=t.id,
                                       title=f"{'Overdue' if overdue else 'Follow-up'} reminder: {t.task_code}"[:200],
                                       body=f"{t.name} · {STATUS_LABEL[t.status]}" + (f' · target {t.target_date:%d %b %Y}' if t.target_date else '')))
        db.add(ActionTaskActivity(task_id=t.id, actor='system', action='FOLLOW_UP',
                                  detail=f'Reminder emailed to {sent} recipient(s)' if sent
                                  else 'Reminder due; email not sent (SendGrid not configured)'))
        nxt = t.next_follow_up_date
        while nxt and nxt <= run_date:
            nxt = next_follow_up(t.follow_up, nxt)
        t.next_follow_up_date = nxt
        t.last_follow_up_sent_at = datetime.now(timezone.utc)
    await db.commit()
    return {'due': len(tasks), 'emailed': emailed, 'not_sent': not_sent}
