"""Check-in Management business logic.

Rules (US-CHK-001..005):
- A check-in is Accepting or Closed. Every response change is validated on the server against the
  check-in state at save time, so closing blocks changes even from an already-open browser tab.
- Creator / checkin:manage own the configuration (edit, open/close, delete). Deleting archives the record.
- Response owner = the assignee. The creator and checkin:manage may also edit while Accepting.
- Reviewers: creator, checkin:manage and managers above an assignee in the reporting tree.
"""
import calendar
import logging
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.entities import Employee, KPI, KPITarget, KPIAchievement
from app.models.checkin import (
    CheckinType, Checkin, CheckinAssignee, CheckinCard, CheckinKpiValue, CheckinActivity, AppNotification,
)

log = logging.getLogger(__name__)

STATUSES = [('ACCEPTING', 'Accepting'), ('CLOSED', 'Closed')]
RESPONSE_STATUSES = [('PENDING', 'Pending'), ('SUBMITTED', 'Submitted')]
CATEGORIES = [('HITS', 'Hits for the Period'), ('IMPROVEMENT', 'Area of Improvement'),
              ('PRIORITY', 'Priority for Next Period'), ('SUPPORT', 'Support Required from Management')]
CATEGORY_LABEL = dict(CATEGORIES)
MAX_CARD = 1000
MAX_ASSIGNEES = 200
REQUIRED = 'This field is required.'
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def now():
    return datetime.now(timezone.utc)


def fmt(d: date) -> str:
    return f'{d.day:02d} {MONTHS[d.month - 1]} {d.year}'


def period_label(start: date, end: date) -> str:
    if start.day == 1 and start.year == end.year and start.month == end.month \
            and end.day == calendar.monthrange(end.year, end.month)[1]:
        return f'{MONTHS[start.month - 1]} {start.year}'
    return f'{fmt(start)} – {fmt(end)}'


def pct(done: int, total: int) -> int:
    return round(done * 100 / total) if total else 0


class CheckinService:
    def __init__(self, db: AsyncSession, me: Employee, permissions: set[str]):
        self.db, self.me, self.perms = db, me, permissions
        self.manage = 'checkin:manage' in permissions
        self._emps: dict[str, Employee] | None = None
        self._team: set[str] | None = None

    # ------------------------------------------------------------------ context
    async def emps(self) -> dict[str, Employee]:
        if self._emps is None:
            self._emps = {e.id: e for e in (await self.db.scalars(select(Employee))).all()}
        return self._emps

    async def team(self) -> set[str]:
        """Everyone below me in the reporting tree."""
        if self._team is None:
            children: dict[str | None, list[str]] = {}
            for e in (await self.emps()).values():
                children.setdefault(e.manager_id, []).append(e.id)
            team, stack = set(), [self.me.id]
            while stack:
                for c in children.get(stack.pop(), []):
                    if c not in team:
                        team.add(c)
                        stack.append(c)
            self._team = team
        return self._team

    async def name(self, emp_id) -> str:
        e = (await self.emps()).get(emp_id)
        return e.full_name if e else '—'

    def _owner(self, c: Checkin) -> bool:
        return self.manage or c.created_by_id == self.me.id

    async def _reviewable(self, c: Checkin, assignee_ids: list[str]) -> list[str]:
        """Assignees whose responses I may see."""
        if self._owner(c):
            return assignee_ids
        team = await self.team()
        return [a for a in assignee_ids if a == self.me.id or a in team]

    def _can_respond(self, c: Checkin, a: CheckinAssignee) -> bool:
        if c.is_deleted or not c.accepting:
            return False
        if a.status == 'SUBMITTED' and not settings.checkin_allow_resubmit:
            return False
        return a.employee_id == self.me.id or self._owner(c)

    def _log(self, checkin_id, action, detail=None):
        self.db.add(CheckinActivity(checkin_id=checkin_id, actor=self.me.full_name, action=action,
                                    detail=(detail or '')[:500] or None))

    @staticmethod
    def _fail(errors: dict[str, str], message='Please correct the highlighted fields.'):
        raise HTTPException(422, {'message': message, 'errors': [{'field': k, 'message': v} for k, v in errors.items()]})

    async def _get(self, checkin_id) -> Checkin:
        c = await self.db.get(Checkin, checkin_id)
        if not c or c.is_deleted:
            raise HTTPException(404, 'Check-in not found')
        return c

    async def _assignees(self, checkin_ids: list[str]) -> dict[str, list[CheckinAssignee]]:
        out = {i: [] for i in checkin_ids}
        if checkin_ids:
            rows = (await self.db.scalars(select(CheckinAssignee).where(CheckinAssignee.checkin_id.in_(checkin_ids)))).all()
            for a in rows:
                out[a.checkin_id].append(a)
        return out

    async def _require_visible(self, c: Checkin) -> list[CheckinAssignee]:
        assignees = (await self._assignees([c.id]))[c.id]
        if not self._owner(c) and not await self._reviewable(c, [a.employee_id for a in assignees]):
            raise HTTPException(404, 'Check-in not found')
        return assignees

    async def _assignee(self, c: Checkin, employee_id: str) -> CheckinAssignee:
        assignees = await self._require_visible(c)
        allowed = await self._reviewable(c, [a.employee_id for a in assignees])
        a = next((x for x in assignees if x.employee_id == employee_id), None)
        if not a or employee_id not in allowed:
            raise HTTPException(404, 'Response not found')
        return a

    def _ensure_can_respond(self, c: Checkin, a: CheckinAssignee):
        if not c.accepting:
            raise HTTPException(409, 'This check-in is Closed. Responses are read-only.')
        if a.status == 'SUBMITTED' and not settings.checkin_allow_resubmit:
            raise HTTPException(409, 'This response has already been submitted and can no longer be changed.')
        if not self._can_respond(c, a):
            raise HTTPException(403, 'You are not allowed to change this response.')

    # ------------------------------------------------------------------ lookups
    async def lookups(self):
        types = (await self.db.scalars(select(CheckinType).where(CheckinType.is_active == True)  # noqa: E712
                                       .order_by(CheckinType.sort_order))).all()
        people = sorted([e for e in (await self.emps()).values() if e.is_active], key=lambda e: e.full_name)
        return {
            'types': [{'code': t.code, 'name': t.name, 'period': t.period} for t in types],
            'statuses': [{'code': c, 'label': l} for c, l in STATUSES],
            'response_statuses': [{'code': c, 'label': l} for c, l in RESPONSE_STATUSES],
            'categories': [{'code': c, 'label': l} for c, l in CATEGORIES],
            'people': [{'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code, 'email': e.email,
                        'designation_code': e.designation_code} for e in people],
            'accepting_default': settings.checkin_accepting_default,
            'allow_resubmit': settings.checkin_allow_resubmit,
            'can_create': 'checkin:create' in self.perms,
            'can_manage': self.manage,
            'me': {'id': self.me.id, 'name': self.me.full_name},
        }

    # ------------------------------------------------------------------ validation
    async def _validate(self, body: dict, existing: Checkin | None) -> dict:
        errors: dict[str, str] = {}
        d: dict = {}
        t = None
        if not body.get('type_code'):
            errors['type_code'] = REQUIRED
        else:
            t = await self.db.scalar(select(CheckinType).where(CheckinType.code == body['type_code']))
            if not t or (not t.is_active and (not existing or existing.type_code != t.code)):
                errors['type_code'] = 'Select an active check-in type.'
        d['type'] = t

        for key, label in (('checkin_date', 'Check-in Date'), ('period_start', 'Period Start Date'),
                           ('period_end', 'Period End Date')):
            v = body.get(key)
            d[key] = None
            if not v:
                errors[key] = REQUIRED
                continue
            try:
                d[key] = v if isinstance(v, date) else date.fromisoformat(str(v))
            except ValueError:
                errors[key] = f'Enter a valid {label}.'
        if d['period_start'] and d['period_end'] and d['period_start'] > d['period_end']:
            errors['period_end'] = 'Period End Date must be on or after the Period Start Date.'

        emps = await self.emps()
        ids = list(dict.fromkeys(body.get('assignee_ids') or []))
        if not ids:
            errors['assignee_ids'] = 'Assign at least one person.'
        elif len(ids) > MAX_ASSIGNEES:
            errors['assignee_ids'] = f'A check-in can have at most {MAX_ASSIGNEES} assignees.'
        else:
            existing_ids = set()
            if existing:
                existing_ids = {a.employee_id for a in (await self._assignees([existing.id]))[existing.id]}
            if any(i not in emps or (not emps[i].is_active and i not in existing_ids) for i in ids):
                errors['assignee_ids'] = 'Only active employees can be assigned.'
        d['assignee_ids'] = ids

        acc = body.get('accepting')
        d['accepting'] = settings.checkin_accepting_default if acc is None else bool(acc)
        if errors:
            self._fail(errors)
        return d

    # ------------------------------------------------------------------ notifications
    async def _notify(self, c: Checkin, assignees: list[CheckinAssignee], *, title: str, kind: str):
        """In-app notification (always) + email when SendGrid is configured. Failures are logged, never raised."""
        emps = await self.emps()
        sender = None
        if settings.sendgrid_api_key:
            from app.services.sendgrid_email import SendGridEmailService
            sender = SendGridEmailService()
        period = period_label(c.period_start, c.period_end)
        creator = await self.name(c.created_by_id)
        link = f'{settings.app_base_url.rstrip("/")}/?view=check_in&checkin={c.id}'
        body = f'{c.name} · Reporting period {period} · Check-in date {fmt(c.checkin_date)} · Created by {creator}'
        for a in assignees:
            e = emps.get(a.employee_id)
            if not e:
                continue
            self.db.add(AppNotification(employee_id=e.id, category='CHECKIN', title=title, body=body,
                                        link_view='check_in', link_ref=c.id))
            if not sender:
                a.notified_at, a.notify_error = now(), 'Email not configured; in-app notification only'
                continue
            html = (f'<p>Hi {e.full_name},</p><p>{title}: <b>{c.name}</b></p>'
                    f'<p>Reporting period: {period}<br>Check-in date: {fmt(c.checkin_date)}<br>Created by: {creator}</p>'
                    f'<p><a href="{link}">Open the check-in</a></p>')
            try:
                await sender.send(e.email, f'[Check-in] {title}: {c.name}', html)
                a.notified_at, a.notify_error = now(), None
            except Exception as exc:  # delivery failure must not undo the check-in
                log.exception('Check-in %s email to %s failed', c.code, e.email)
                a.notify_error = f'Email failed: {str(exc)[:250]}'
        self._log(c.id, kind, f'Notified {len(assignees)} assignee(s)')

    async def retry_notifications(self, checkin_id):
        c = await self._get(checkin_id)
        if not self._owner(c):
            raise HTTPException(403, 'Only the creator can retry notifications.')
        failed = [a for a in (await self._assignees([c.id]))[c.id]
                  if a.notify_error and a.notify_error.startswith('Email failed')]
        if failed:
            await self._notify(c, failed, title='Check-in assigned to you', kind='NOTIFY_RETRY')
            await self.db.commit()
        return {'retried': len(failed)}

    # ------------------------------------------------------------------ commands
    async def create(self, body: dict):
        if 'checkin:create' not in self.perms:
            raise HTTPException(403, 'You do not have permission to create check-ins.')
        key = (body.get('request_key') or '').strip()[:64] or None
        if key:
            dup = await self.db.scalar(select(Checkin).where(Checkin.request_key == key))
            if dup:
                return {**(await self.detail(dup.id)), 'duplicate': True}
        d = await self._validate(body, None)
        c = None
        for attempt in range(3):
            seq = int(await self.db.scalar(select(func.coalesce(func.max(Checkin.seq), 0))) or 0) + 1
            c = Checkin(seq=seq, code=f'CHK-{seq:05d}', type_code=d['type'].code,
                        name=f"{d['type'].name} · {period_label(d['period_start'], d['period_end'])}",
                        checkin_date=d['checkin_date'], period_start=d['period_start'], period_end=d['period_end'],
                        accepting=d['accepting'], closed_at=None if d['accepting'] else now(),
                        created_by_id=self.me.id, request_key=key, updated_by=self.me.username)
            self.db.add(c)
            try:
                await self.db.flush()
                break
            except IntegrityError:
                await self.db.rollback()
                if key and await self.db.scalar(select(Checkin).where(Checkin.request_key == key)):
                    raise HTTPException(409, 'This check-in is already being created. Please wait.')
                if attempt == 2:
                    raise HTTPException(500, 'Check-in could not be created. Please try again.')
        assignees = [CheckinAssignee(checkin_id=c.id, employee_id=i) for i in d['assignee_ids']]
        self.db.add_all(assignees)
        await self.db.flush()
        self._log(c.id, 'CREATED', f"{c.name}; {len(assignees)} assignee(s); {'Accepting' if c.accepting else 'Closed'}")
        await self._notify(c, assignees, title='Check-in assigned to you', kind='NOTIFIED')
        await self.db.commit()
        return await self.detail(c.id)

    async def update(self, checkin_id, body: dict):
        c = await self._get(checkin_id)
        if not self._owner(c):
            raise HTTPException(403, 'Only the creator can edit this check-in.')
        d = await self._validate(body, c)
        current = (await self._assignees([c.id]))[c.id]
        cur_ids = {a.employee_id for a in current}
        removed = [a for a in current if a.employee_id not in d['assignee_ids']]
        if removed:
            rem_ids = [a.employee_id for a in removed]
            responded = set((await self.db.scalars(select(CheckinCard.employee_id).where(
                CheckinCard.checkin_id == c.id, CheckinCard.employee_id.in_(rem_ids)))).all())
            responded |= set((await self.db.scalars(select(CheckinKpiValue.employee_id).where(
                CheckinKpiValue.checkin_id == c.id, CheckinKpiValue.employee_id.in_(rem_ids)))).all())
            blocked = [a for a in removed if a.status == 'SUBMITTED' or a.employee_id in responded]
            if blocked:
                names = ', '.join([await self.name(a.employee_id) for a in blocked])
                self._fail({'assignee_ids': f'{names} already responded and cannot be removed.'})

        changes = []
        for attr, val, label in (('type_code', d['type'].code, 'Type'), ('checkin_date', d['checkin_date'], 'Check-in date'),
                                 ('period_start', d['period_start'], 'Period start'),
                                 ('period_end', d['period_end'], 'Period end')):
            if getattr(c, attr) != val:
                changes.append(f'{label}: {getattr(c, attr)} → {val}')
                setattr(c, attr, val)
        c.name = f"{d['type'].name} · {period_label(d['period_start'], d['period_end'])}"
        for a in removed:
            await self.db.delete(a)
        added = [CheckinAssignee(checkin_id=c.id, employee_id=i) for i in d['assignee_ids'] if i not in cur_ids]
        self.db.add_all(added)
        if removed:
            changes.append('Removed: ' + ', '.join([await self.name(a.employee_id) for a in removed]))
        if added:
            changes.append('Added: ' + ', '.join([await self.name(a.employee_id) for a in added]))
        c.updated_by = self.me.username
        await self.db.flush()
        if changes:
            self._log(c.id, 'UPDATED', '; '.join(changes))
        if added:
            await self._notify(c, added, title='Check-in assigned to you', kind='NOTIFIED')
        if d['accepting'] != c.accepting:
            await self._set_accepting(c, d['accepting'])
        await self.db.commit()
        return await self.detail(c.id)

    async def _set_accepting(self, c: Checkin, accepting: bool):
        c.accepting = accepting
        c.closed_at = None if accepting else now()
        self._log(c.id, 'REOPENED' if accepting else 'CLOSED',
                  'Accepting responses' if accepting else 'Responses closed; check-in is read-only')
        if not accepting and settings.checkin_notify_on_close:
            await self._notify(c, (await self._assignees([c.id]))[c.id], title='Check-in closed', kind='CLOSE_NOTIFIED')

    async def set_accepting(self, checkin_id, accepting: bool):
        c = await self._get(checkin_id)
        if not self._owner(c):
            raise HTTPException(403, 'Only the creator can open or close responses.')
        if c.accepting != accepting:
            await self._set_accepting(c, accepting)
            c.updated_by = self.me.username
            await self.db.commit()
        return await self.detail(c.id)

    async def delete(self, checkin_id):
        c = await self._get(checkin_id)
        if not self._owner(c):
            raise HTTPException(403, 'Only the creator can delete this check-in.')
        # Archive rather than remove so submitted responses and the audit trail are retained.
        c.is_deleted, c.accepting = True, False
        c.closed_at = c.closed_at or now()
        c.updated_by = self.me.username
        self._log(c.id, 'DELETED', 'Archived; responses and history retained')
        await self.db.commit()

    # ------------------------------------------------------------------ queries
    async def _row(self, c: Checkin, assignees: list[CheckinAssignee]):
        submitted = sum(1 for a in assignees if a.status == 'SUBMITTED')
        mine = next((a for a in assignees if a.employee_id == self.me.id), None)
        emps = await self.emps()
        return {
            'id': c.id, 'code': c.code, 'name': c.name, 'type_code': c.type_code,
            'checkin_date': c.checkin_date.isoformat(), 'period_start': c.period_start.isoformat(),
            'period_end': c.period_end.isoformat(), 'period_label': period_label(c.period_start, c.period_end),
            'status': 'ACCEPTING' if c.accepting else 'CLOSED',
            'submitted': submitted, 'expected': len(assignees), 'percent': pct(submitted, len(assignees)),
            'assignees': [{'id': a.employee_id, 'name': emps[a.employee_id].full_name if a.employee_id in emps else '—',
                           'status': a.status} for a in assignees],
            'created_by': {'id': c.created_by_id, 'name': await self.name(c.created_by_id)},
            'created_at': c.created_at.isoformat() if c.created_at else None,
            'my_status': mine.status if mine else None,
            'can_edit': self._owner(c), 'can_delete': self._owner(c),
        }

    async def list(self, *, tab='created', q=None, type_code=None, status=None):
        base = select(Checkin).where(Checkin.is_deleted == False)  # noqa: E712
        created = (await self.db.scalars(base.where(Checkin.created_by_id == self.me.id))).all()
        assigned_ids = select(CheckinAssignee.checkin_id).where(CheckinAssignee.employee_id == self.me.id)
        assigned = (await self.db.scalars(base.where(Checkin.id.in_(assigned_ids)))).all()
        rows = list(created if tab == 'created' else assigned)
        people = await self._assignees([c.id for c in rows])

        ppl = {a.employee_id for c in rows for a in people[c.id]}
        exp = sum(len(people[c.id]) for c in rows)
        sub = sum(1 for c in rows for a in people[c.id] if a.status == 'SUBMITTED')
        summary = {'total': len(rows), 'accepting': sum(1 for c in rows if c.accepting),
                   'closed': sum(1 for c in rows if not c.accepting), 'people': len(ppl),
                   'submitted': sub, 'expected': exp, 'percent': pct(sub, exp)}

        ql = (q or '').strip().lower()
        if ql:
            rows = [c for c in rows if ql in c.name.lower() or ql in c.code.lower()]
        if type_code:
            rows = [c for c in rows if c.type_code == type_code]
        if status in ('ACCEPTING', 'CLOSED'):
            rows = [c for c in rows if c.accepting == (status == 'ACCEPTING')]
        rows.sort(key=lambda c: (c.checkin_date, c.seq), reverse=True)
        return {'items': [await self._row(c, people[c.id]) for c in rows], 'summary': summary,
                'counts': {'created': len(created), 'assigned': len(assigned)}}

    async def detail(self, checkin_id):
        c = await self._get(checkin_id)
        assignees = await self._require_visible(c)
        visible = set(await self._reviewable(c, [a.employee_id for a in assignees]))
        counts = {emp_id: int(n) for emp_id, n in (await self.db.execute(
            select(CheckinCard.employee_id, func.count()).where(CheckinCard.checkin_id == c.id)
            .group_by(CheckinCard.employee_id))).all()}
        emps = await self.emps()
        owner = self._owner(c)
        row = await self._row(c, assignees)
        row['people'] = sorted([
            {'id': a.employee_id, 'name': emps[a.employee_id].full_name if a.employee_id in emps else '—',
             'employee_code': emps[a.employee_id].employee_code if a.employee_id in emps else '',
             'designation_code': emps[a.employee_id].designation_code if a.employee_id in emps else None,
             'status': a.status, 'submitted_at': a.submitted_at.isoformat() if a.submitted_at else None,
             'cards': counts.get(a.employee_id, 0), 'notify_error': a.notify_error if owner else None}
            for a in assignees if a.employee_id in visible], key=lambda p: (p['id'] != self.me.id, p['name']))
        row['assignee_ids'] = [a.employee_id for a in assignees] if owner else None
        row['closed_at'] = c.closed_at.isoformat() if c.closed_at else None
        row['activity'] = [
            {'actor': x.actor, 'action': x.action, 'detail': x.detail, 'at': x.created_at.isoformat()}
            for x in (await self.db.scalars(select(CheckinActivity).where(CheckinActivity.checkin_id == c.id)
                                            .order_by(CheckinActivity.created_at.desc()).limit(50))).all()
        ] if owner else []
        return row

    async def _kpis(self, c: Checkin, employee_id: str):
        """Scorecard KPIs with a target overlapping the reporting period (latest period wins)."""
        ach = (select(KPIAchievement.target_id, func.coalesce(func.sum(KPIAchievement.actual_value), 0).label('a'))
               .group_by(KPIAchievement.target_id).subquery())
        q = (select(KPITarget, KPI, ach.c.a).join(KPI, KPI.id == KPITarget.kpi_id)
             .outerjoin(ach, ach.c.target_id == KPITarget.id)
             .where(KPITarget.employee_id == employee_id, KPI.in_scorecard == True, KPI.is_active == True,  # noqa: E712
                    KPITarget.period_start <= c.period_end, KPITarget.period_end >= c.period_start)
             .order_by(KPI.code, KPITarget.period_start))
        latest: dict[str, tuple] = {}
        for t, k, a in (await self.db.execute(q)).all():
            latest[k.id] = (t, k, a)
        overrides = {v.kpi_id: v for v in (await self.db.scalars(select(CheckinKpiValue).where(
            CheckinKpiValue.checkin_id == c.id, CheckinKpiValue.employee_id == employee_id))).all()}
        from app.services.installed import KPI_MI, installed_of   # GEN_001 on the installed count (every WFM row)
        inst = await installed_of(self.db, [employee_id])
        out = []
        for t, k, a in sorted(latest.values(), key=lambda r: r[1].code):
            o = overrides.get(k.id)
            system = float(a) if a is not None else None
            if k.code == KPI_MI:
                system = inst.get((employee_id, t.period_start), system)
            out.append({
                'kpi_id': k.id, 'code': k.code, 'name': k.name, 'strategy': k.module_code,
                'priority': k.polarity_type or getattr(k.polarity, 'value', k.polarity),
                'unit': k.unit, 'frequency': getattr(k.frequency, 'value', k.frequency),
                'plan': float(t.target_value) if t.target_value is not None else None,
                'system_actual': system,
                'actual': float(o.actual_value) if o and o.actual_value is not None else system,
                'overridden': bool(o and o.actual_value is not None),
                'period_label': period_label(t.period_start, t.period_end),
            })
        return out

    async def response(self, checkin_id, employee_id):
        c = await self._get(checkin_id)
        a = await self._assignee(c, employee_id)
        cards = (await self.db.scalars(select(CheckinCard).where(
            CheckinCard.checkin_id == c.id, CheckinCard.employee_id == employee_id)
            .order_by(CheckinCard.created_at))).all()
        e = (await self.emps()).get(employee_id)
        sections = []
        for code, label in CATEGORIES:
            sections.append({'code': code, 'label': label, 'cards': [
                {'id': x.id, 'body': x.body, 'author': await self.name(x.author_id),
                 'updated_at': (x.updated_at or x.created_at).isoformat()} for x in cards if x.category == code]})
        return {
            'checkin_id': c.id,
            'employee': {'id': employee_id, 'name': e.full_name if e else '—', 'employee_code': e.employee_code if e else '',
                         'designation_code': e.designation_code if e else None},
            'status': a.status, 'submitted_at': a.submitted_at.isoformat() if a.submitted_at else None,
            'checkin_status': 'ACCEPTING' if c.accepting else 'CLOSED',
            'can_edit': self._can_respond(c, a),
            'can_withdraw': c.accepting and a.status == 'SUBMITTED' and (a.employee_id == self.me.id or self._owner(c)),
            'sections': sections,
            'kpis': await self._kpis(c, employee_id),
        }

    # ------------------------------------------------------------------ response changes
    def _clean_card(self, body: dict) -> tuple[str, str]:
        cat, text_ = body.get('category'), (body.get('body') or '').strip()
        errors = {}
        if cat not in CATEGORY_LABEL:
            errors['category'] = 'Select a valid agenda section.'
        if not text_:
            errors['body'] = REQUIRED
        elif len(text_) > MAX_CARD:
            errors['body'] = f'A card can have at most {MAX_CARD} characters.'
        if errors:
            self._fail(errors)
        return cat, text_

    async def add_card(self, checkin_id, employee_id, body: dict):
        c = await self._get(checkin_id)
        a = await self._assignee(c, employee_id)
        self._ensure_can_respond(c, a)
        cat, text_ = self._clean_card(body)
        self.db.add(CheckinCard(checkin_id=c.id, employee_id=employee_id, category=cat, body=text_, author_id=self.me.id))
        self._log(c.id, 'CARD_ADDED', f'{await self.name(employee_id)} · {CATEGORY_LABEL[cat]}')
        await self.db.commit()
        return await self.response(c.id, employee_id)

    async def _card(self, card_id):
        card = await self.db.get(CheckinCard, card_id)
        if not card:
            raise HTTPException(404, 'Card not found')
        c = await self._get(card.checkin_id)
        a = await self._assignee(c, card.employee_id)
        self._ensure_can_respond(c, a)
        return c, card

    async def update_card(self, card_id, body: dict):
        c, card = await self._card(card_id)
        cat, text_ = self._clean_card({'category': body.get('category') or card.category, 'body': body.get('body')})
        card.category, card.body = cat, text_
        self._log(c.id, 'CARD_UPDATED', f'{await self.name(card.employee_id)} · {CATEGORY_LABEL[cat]}')
        await self.db.commit()
        return await self.response(c.id, card.employee_id)

    async def delete_card(self, card_id):
        c, card = await self._card(card_id)
        emp = card.employee_id
        self._log(c.id, 'CARD_DELETED', f'{await self.name(emp)} · {CATEGORY_LABEL.get(card.category, card.category)}')
        await self.db.delete(card)
        await self.db.commit()
        return await self.response(c.id, emp)

    async def set_kpi_actual(self, checkin_id, employee_id, kpi_id, value):
        c = await self._get(checkin_id)
        a = await self._assignee(c, employee_id)
        self._ensure_can_respond(c, a)
        if kpi_id not in {k['kpi_id'] for k in await self._kpis(c, employee_id)}:
            raise HTTPException(404, 'KPI is not on this scorecard for the reporting period.')
        val = None
        if value not in (None, ''):
            try:
                val = Decimal(str(value))
            except InvalidOperation:
                self._fail({'actual_value': 'Enter a valid number.'})
            if not val.is_finite() or val < 0:
                self._fail({'actual_value': 'Actual value must be zero or a positive number.'})
        row = await self.db.scalar(select(CheckinKpiValue).where(
            CheckinKpiValue.checkin_id == c.id, CheckinKpiValue.employee_id == employee_id,
            CheckinKpiValue.kpi_id == kpi_id))
        if val is None:
            if row:
                await self.db.delete(row)
        else:
            row = row or CheckinKpiValue(checkin_id=c.id, employee_id=employee_id, kpi_id=kpi_id)
            row.actual_value, row.updated_by = val, self.me.username
            self.db.add(row)
        k = await self.db.get(KPI, kpi_id)
        self._log(c.id, 'KPI_UPDATED',
                  f'{await self.name(employee_id)} · {k.name if k else kpi_id} = {val if val is not None else "system value"}')
        await self.db.commit()
        return await self.response(c.id, employee_id)

    async def submit(self, checkin_id, employee_id):
        c = await self._get(checkin_id)
        a = await self._assignee(c, employee_id)
        self._ensure_can_respond(c, a)
        n = await self.db.scalar(select(func.count()).select_from(CheckinCard).where(
            CheckinCard.checkin_id == c.id, CheckinCard.employee_id == employee_id))
        if not n:
            raise HTTPException(422, 'Add at least one card before submitting.')
        resubmit = a.status == 'SUBMITTED'
        a.status, a.submitted_at = 'SUBMITTED', now()
        self._log(c.id, 'RESUBMITTED' if resubmit else 'SUBMITTED', await self.name(employee_id))
        await self.db.commit()
        return await self.response(c.id, employee_id)

    async def withdraw(self, checkin_id, employee_id):
        c = await self._get(checkin_id)
        a = await self._assignee(c, employee_id)
        if not c.accepting:
            raise HTTPException(409, 'This check-in is Closed. Responses are read-only.')
        if a.status != 'SUBMITTED':
            raise HTTPException(409, 'Only a submitted response can be withdrawn.')
        if not (a.employee_id == self.me.id or self._owner(c)):
            raise HTTPException(403, 'You are not allowed to change this response.')
        a.status, a.submitted_at = 'PENDING', None
        self._log(c.id, 'WITHDRAWN', await self.name(employee_id))
        await self.db.commit()
        return await self.response(c.id, employee_id)


# ------------------------------------------------------------------ in-app notification inbox
class InboxService:
    def __init__(self, db: AsyncSession, me: Employee):
        self.db, self.me = db, me

    async def list(self, limit: int = 50):
        rows = (await self.db.scalars(select(AppNotification).where(AppNotification.employee_id == self.me.id)
                                      .order_by(AppNotification.created_at.desc()).limit(limit))).all()
        by_cat = {c: int(n) for c, n in (await self.db.execute(
            select(AppNotification.category, func.count()).where(
                AppNotification.employee_id == self.me.id, AppNotification.is_read == False)  # noqa: E712
            .group_by(AppNotification.category))).all()}
        return {'unread': sum(by_cat.values()), 'unread_by': by_cat, 'items': [
            {'id': n.id, 'category': n.category, 'title': n.title, 'body': n.body, 'link_view': n.link_view,
             'link_ref': n.link_ref, 'is_read': n.is_read, 'created_at': n.created_at.isoformat()} for n in rows]}

    async def mark_read(self, notification_id: str | None = None):
        q = select(AppNotification).where(AppNotification.employee_id == self.me.id,
                                          AppNotification.is_read == False)  # noqa: E712
        if notification_id:
            q = q.where(AppNotification.id == notification_id)
        for n in (await self.db.scalars(q)).all():
            n.is_read = True
        await self.db.commit()
        return await self.list()
