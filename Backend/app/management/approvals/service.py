"""Approval workflow service. See app/models/approval.py for the life cycle.

Who decides: the requester's reporting manager (Employee.manager_id). A request with no manager waits for an
administrator. An administrator (role:manage) can act on any request, except approve their own. Nobody approves their
own request. Escalation moves an overdue request to the approver's own manager.
"""
import json
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval import ApprovalEvent, ApprovalRequest
from app.models.entities import Employee, KPI
from app.models.kpi_access import KpiUserAccess
from app.models.location import LocationMaster
from app.models.meter_installation import InstallAreaOwner

TYPES = {
    'GENERAL': 'General request',
    'PLAN': 'Change my monthly plan',
    'KPI_ACCESS': 'KPI access',
    'AREA': 'Area (circle / division / sub-division)',
}
STATUS_LABEL = {'SUBMITTED': 'Waiting for approval', 'RETURNED': 'Sent back', 'APPROVED': 'Approved',
                'REJECTED': 'Rejected', 'CANCELLED': 'Cancelled'}
OPEN = ('SUBMITTED', 'RETURNED')
SLA_DAYS = {'HIGH': 1, 'NORMAL': 3, 'LOW': 7}
LEVELS = {'CIRCLE': 'Circle', 'DIVISION': 'Division', 'SUBDIVISION': 'Sub-division'}


def utc():
    return datetime.now(timezone.utc)


def aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def ref(r: ApprovalRequest) -> str:
    return f'APR-{r.seq:05d}' if r.seq else '—'


class Approvals:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str]):
        self.db, self.me = db, me
        self.admin = 'role:manage' in perms

    # ------------------------------------------------------------------ helpers
    async def _emp(self, emp_id):
        return await self.db.get(Employee, emp_id) if emp_id else None

    async def _get(self, rid: str) -> ApprovalRequest:
        r = await self.db.get(ApprovalRequest, rid)
        if not r:
            raise HTTPException(404, 'Request not found')
        if not (self.admin or self.me.id in (r.requester_id, r.approver_id) or await self._involved(r)):
            raise HTTPException(403, 'You cannot see this request.')
        return r

    async def _involved(self, r) -> bool:
        return bool(await self.db.scalar(select(ApprovalEvent.id).where(
            ApprovalEvent.request_id == r.id, ApprovalEvent.actor_id == self.me.id).limit(1)))

    async def _event(self, r, action, to=None, note=None):
        self.db.add(ApprovalEvent(request_id=r.id, actor_id=self.me.id, actor_name=self.me.full_name, action=action,
                                  from_status=r.status, to_status=to or r.status, note=(note or '')[:1000] or None))
        if to:
            r.status = to

    def _due(self, priority):
        return utc() + timedelta(days=SLA_DAYS.get(priority, 3))

    async def _manager_of(self, emp: Employee):
        m = await self._emp(emp.manager_id)
        return m if m and m.is_active else None

    def can_decide(self, r) -> bool:
        return r.status == 'SUBMITTED' and r.requester_id != self.me.id and (self.admin or r.approver_id == self.me.id)

    # ------------------------------------------------------------------ payload rules
    async def _check(self, type_: str, payload: dict, requester: Employee) -> dict:
        p = payload or {}
        if type_ == 'GENERAL':
            return {}
        if type_ == 'PLAN':
            kpi = await self.db.scalar(select(KPI).where(KPI.code == p.get('kpi_code')))
            if not kpi:
                raise HTTPException(422, 'Choose the KPI.')
            if not re.fullmatch(r'\d{4}-\d{2}', str(p.get('month') or '')):
                raise HTTPException(422, 'Choose the month.')
            try:
                value = float(p.get('value'))
            except (TypeError, ValueError):
                raise HTTPException(422, 'Enter the plan value.')
            return {'kpi_code': kpi.code, 'kpi_name': kpi.name, 'month': p['month'], 'value': value}
        if type_ == 'KPI_ACCESS':
            kpi = await self.db.scalar(select(KPI).where(KPI.code == p.get('kpi_code')))
            if not kpi:
                raise HTTPException(422, 'Choose the KPI.')
            mode = p.get('mode') if p.get('mode') in ('GRANT', 'REVOKE') else 'GRANT'
            return {'kpi_code': kpi.code, 'kpi_name': kpi.name, 'mode': mode}
        if type_ == 'AREA':
            if p.get('level') not in LEVELS:
                raise HTTPException(422, 'Choose the level.')
            col = {'CIRCLE': LocationMaster.circle_code, 'DIVISION': LocationMaster.division_code,
                   'SUBDIVISION': LocationMaster.subdivision_code}[p['level']]
            nm = {'CIRCLE': LocationMaster.circle_name, 'DIVISION': LocationMaster.division_name,
                  'SUBDIVISION': LocationMaster.subdivision_name}[p['level']]
            row = (await self.db.execute(select(nm).where(LocationMaster.tender_no == str(p.get('tender_no')),
                                                          col == p.get('area_code')).limit(1))).first()
            if not row:
                raise HTTPException(422, 'That area is not in the Location Master.')
            return {'level': p['level'], 'tender_no': str(p['tender_no']), 'area_code': p['area_code'], 'area_name': row[0]}
        raise HTTPException(422, 'Unknown request type.')

    def summary_of(self, type_: str, p: dict) -> str:
        if type_ == 'PLAN':
            return f"Set plan for {p.get('kpi_name') or p.get('kpi_code')} in {p.get('month')} to {p.get('value'):g}"
        if type_ == 'KPI_ACCESS':
            return f"{'Show' if p.get('mode') != 'REVOKE' else 'Hide'} KPI {p.get('kpi_name') or p.get('kpi_code')}"
        if type_ == 'AREA':
            return f"Take over {LEVELS.get(p.get('level'), '')} {p.get('area_name') or p.get('area_code')} (TN-{p.get('tender_no')})"
        return ''

    # ------------------------------------------------------------------ the change an approval makes
    async def _apply(self, r: ApprovalRequest) -> None:
        p = json.loads(r.payload or '{}')
        if r.type == 'PLAN':
            from app.management.targets.service import set_plan
            kpi = await self.db.scalar(select(KPI).where(KPI.code == p['kpi_code']))
            y, m = (int(x) for x in p['month'].split('-'))
            await set_plan(self.db, kpi, r.requester_id, date(y, m, 1), p['value'], 'APPROVED',
                           f'Approved request {ref(r)}')
        elif r.type == 'KPI_ACCESS':
            kpi = await self.db.scalar(select(KPI).where(KPI.code == p['kpi_code']))
            row = await self.db.scalar(select(KpiUserAccess).where(KpiUserAccess.employee_id == r.requester_id,
                                                                   KpiUserAccess.kpi_id == kpi.id))
            if row:
                row.mode, row.granted_by_id = p['mode'], self.me.id
                row.remarks = f'Approved request {ref(r)}'
            else:
                self.db.add(KpiUserAccess(employee_id=r.requester_id, kpi_id=kpi.id, mode=p['mode'],
                                          granted_by_id=self.me.id, remarks=f'Approved request {ref(r)}'))
        elif r.type == 'AREA':
            if not await self.db.scalar(select(InstallAreaOwner.id).where(
                    InstallAreaOwner.employee_id == r.requester_id, InstallAreaOwner.level == p['level'],
                    InstallAreaOwner.tender_no == p['tender_no'], InstallAreaOwner.area_code == p['area_code'])):
                self.db.add(InstallAreaOwner(employee_id=r.requester_id, level=p['level'], tender_no=p['tender_no'],
                                             area_code=p['area_code'], area_name=p.get('area_name'), source='MANUAL',
                                             updated_by=f'approval {ref(r)}'))
        await self.db.flush()

    async def _apply_safely(self, r) -> None:
        try:
            async with self.db.begin_nested():
                await self._apply(r)
            r.applied_at, r.apply_error = utc(), None
            await self._event(r, 'APPLIED', note='The change was made.' if r.type != 'GENERAL' else 'Nothing to apply for a general request.')
        except Exception as e:  # keep the approval; the change can be retried
            r.apply_error = str(e)[:500]
            await self._event(r, 'APPLY_FAILED', note=r.apply_error)

    # ------------------------------------------------------------------ rows
    async def _people(self, ids) -> dict[str, Employee]:
        ids = [i for i in set(ids) if i]
        out = {}
        for i in range(0, len(ids), 500):
            for e in (await self.db.scalars(select(Employee).where(Employee.id.in_(ids[i:i + 500])))).all():
                out[e.id] = e
        return out

    @staticmethod
    def _who(e):
        return None if not e else {'id': e.id, 'code': e.employee_code, 'name': e.full_name, 'designation': e.designation_code}

    def _row(self, r, ppl) -> dict:
        now = utc()
        due = aware(r.due_at)
        overdue = bool(r.status == 'SUBMITTED' and due and due < now)
        mine = r.requester_id == self.me.id
        return {'id': r.id, 'ref': ref(r), 'type': r.type, 'typeLabel': TYPES.get(r.type, r.type), 'title': r.title,
                'status': r.status, 'statusLabel': STATUS_LABEL.get(r.status, r.status), 'priority': r.priority,
                'requester': self._who(ppl.get(r.requester_id)), 'approver': self._who(ppl.get(r.approver_id)),
                'level': r.level, 'submittedAt': aware(r.submitted_at), 'dueAt': due, 'overdue': overdue,
                'ageDays': (now - aware(r.created_at)).days if r.created_at else 0,
                'decidedAt': aware(r.decided_at), 'decisionNote': r.decision_note, 'appliedAt': aware(r.applied_at),
                'applyError': r.apply_error, 'summary': self.summary_of(r.type, json.loads(r.payload or '{}')),
                'canDecide': self.can_decide(r), 'canCancel': r.status in OPEN and (mine or self.admin),
                'canResubmit': r.status == 'RETURNED' and mine,
                'canEscalate': r.status == 'SUBMITTED' and (mine or self.admin) and (overdue or not r.approver_id),
                'canReassign': r.status == 'SUBMITTED' and (self.admin or r.approver_id == self.me.id),
                'canRetry': r.status == 'APPROVED' and bool(r.apply_error) and (self.admin or r.approver_id == self.me.id)}

    async def _rows(self, reqs) -> list[dict]:
        ppl = await self._people([x for r in reqs for x in (r.requester_id, r.approver_id)])
        return [self._row(r, ppl) for r in reqs]

    # ------------------------------------------------------------------ queries
    async def list(self, scope: str, status: str | None, type_: str | None, q: str | None):
        s = select(ApprovalRequest)
        if scope == 'mine':
            s = s.where(ApprovalRequest.requester_id == self.me.id)
        elif scope == 'inbox':
            if status == 'decided':
                s = s.where(ApprovalRequest.decided_by_id == self.me.id)
            else:
                cond = ApprovalRequest.approver_id == self.me.id
                if self.admin:
                    cond = or_(cond, ApprovalRequest.approver_id.is_(None))
                s = s.where(cond, ApprovalRequest.status == 'SUBMITTED', ApprovalRequest.requester_id != self.me.id)
        elif scope == 'all':
            if not self.admin:
                raise HTTPException(403, 'Only an administrator can see every request.')
        else:
            raise HTTPException(422, 'Unknown scope')
        if status and status not in ('decided', 'pending', 'all'):
            s = s.where(ApprovalRequest.status == status)
        if type_:
            s = s.where(ApprovalRequest.type == type_)
        if q:
            s = s.where(or_(ApprovalRequest.title.ilike(f'%{q}%'), ApprovalRequest.details.ilike(f'%{q}%')))
        rows = (await self.db.scalars(s.order_by(ApprovalRequest.created_at.desc()).limit(300))).all()
        return await self._rows(rows)

    async def counts(self) -> dict:
        me = self.me.id
        cond = ApprovalRequest.approver_id == me
        if self.admin:
            cond = or_(cond, ApprovalRequest.approver_id.is_(None))
        pend = (await self.db.scalars(select(ApprovalRequest).where(
            cond, ApprovalRequest.status == 'SUBMITTED', ApprovalRequest.requester_id != me))).all()
        now = utc()
        mine = (await self.db.execute(select(ApprovalRequest.status, func.count()).where(
            ApprovalRequest.requester_id == me).group_by(ApprovalRequest.status))).all()
        by = {k: int(v) for k, v in mine}
        return {'admin': self.admin, 'toDecide': len(pending := pend), 'overdueToDecide': sum(1 for r in pending if aware(r.due_at) and aware(r.due_at) < now),
                'mineWaiting': by.get('SUBMITTED', 0), 'mineReturned': by.get('RETURNED', 0),
                'mineApproved': by.get('APPROVED', 0), 'mineRejected': by.get('REJECTED', 0)}

    async def detail(self, rid: str) -> dict:
        r = await self._get(rid)
        row = (await self._rows([r]))[0]
        evs = (await self.db.scalars(select(ApprovalEvent).where(ApprovalEvent.request_id == r.id)
                                     .order_by(ApprovalEvent.at))).all()
        row.update({'details': r.details, 'payload': json.loads(r.payload or '{}'),
                    'events': [{'at': aware(e.at), 'actor': e.actor_name, 'action': e.action, 'from': e.from_status,
                                'to': e.to_status, 'note': e.note} for e in evs]})
        return row

    async def options(self) -> dict:
        kpis = (await self.db.execute(select(KPI.code, KPI.name).order_by(KPI.code))).all()
        today = date.today()
        months = []
        y, m = today.year, today.month
        for k in range(-1, 5):
            yy, mm = y + (m - 1 + k) // 12, (m - 1 + k) % 12 + 1
            months.append(f'{yy}-{mm:02d}')
        tenders = sorted({t for t in re.findall(r'-(\d+)\)?\s*$', self.me.project or '')}) if self.me.project else []
        q = select(LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.circle_name,
                   LocationMaster.division_code, LocationMaster.division_name, LocationMaster.subdivision_code,
                   LocationMaster.subdivision_name).where(LocationMaster.is_active == True)  # noqa: E712
        if tenders:
            q = q.where(LocationMaster.tender_no.in_(tenders))
        areas, seen = [], set()
        for t, cc, cn, dc, dn, sc, sn in (await self.db.execute(q)).all():
            for level, code, name in (('CIRCLE', cc, cn), ('DIVISION', dc, dn), ('SUBDIVISION', sc, sn)):
                if code and (level, t, code) not in seen:
                    seen.add((level, t, code))
                    areas.append({'level': level, 'tender_no': t, 'area_code': code, 'name': name or code})
        areas.sort(key=lambda a: (a['tender_no'], a['level'], a['name']))
        mgr = await self._manager_of(self.me)
        return {'types': [{'id': k, 'label': v} for k, v in TYPES.items()],
                'kpis': [{'code': c, 'name': n} for c, n in kpis], 'months': months, 'areas': areas,
                'approver': self._who(mgr), 'slaDays': SLA_DAYS}

    async def find_people(self, q: str):
        s = select(Employee).where(Employee.is_active == True)  # noqa: E712
        if q:
            s = s.where(or_(Employee.full_name.ilike(f'%{q}%'), Employee.employee_code.ilike(f'%{q}%')))
        return [self._who(e) | {'project': e.project} for e in (await self.db.scalars(s.order_by(Employee.full_name).limit(15))).all()]

    # ------------------------------------------------------------------ actions
    async def raise_(self, type_, title, details, payload, priority):
        if type_ not in TYPES:
            raise HTTPException(422, 'Unknown request type.')
        clean = await self._check(type_, payload, self.me)
        mgr = await self._manager_of(self.me)
        r = ApprovalRequest(type=type_, title=title.strip()[:200], details=(details or '').strip() or None,
                            payload=json.dumps(clean), requester_id=self.me.id, approver_id=mgr.id if mgr else None,
                            priority=priority if priority in SLA_DAYS else 'NORMAL', due_at=self._due(priority),
                            status='SUBMITTED', level=1)
        self.db.add(r)
        await self.db.flush()
        r.status = 'DRAFT'  # so the first event reads DRAFT -> SUBMITTED
        await self._event(r, 'RAISED', 'SUBMITTED', f'Sent to {mgr.full_name}.' if mgr else
                          'You have no reporting manager; an administrator will decide it.')
        await self.db.commit()
        await self.db.refresh(r)
        return await self.detail(r.id)

    async def decide(self, rid, action, note):
        r = await self._get(rid)
        if not self.can_decide(r):
            raise HTTPException(403, 'You cannot decide this request (it is not waiting for you, or it is your own).')
        note = (note or '').strip()
        if action in ('reject', 'return') and not note:
            raise HTTPException(422, 'Write the reason.')
        to = {'approve': 'APPROVED', 'reject': 'REJECTED', 'return': 'RETURNED'}[action]
        r.decided_at, r.decided_by_id, r.decision_note = utc(), self.me.id, note[:1000] or None
        await self._event(r, {'approve': 'APPROVED', 'reject': 'REJECTED', 'return': 'RETURNED'}[action], to, note)
        if action == 'approve':
            await self._apply_safely(r)
        await self.db.commit()
        return await self.detail(rid)

    async def retry_apply(self, rid):
        r = await self._get(rid)
        if r.status != 'APPROVED' or not r.apply_error or not (self.admin or r.approver_id == self.me.id):
            raise HTTPException(403, 'Nothing to retry.')
        await self._apply_safely(r)
        await self.db.commit()
        return await self.detail(rid)

    async def resubmit(self, rid, title, details, payload, priority):
        r = await self._get(rid)
        if r.status != 'RETURNED' or r.requester_id != self.me.id:
            raise HTTPException(403, 'Only the requester can resubmit a request that was sent back.')
        if title:
            r.title = title.strip()[:200]
        if details is not None:
            r.details = details.strip() or None
        if payload is not None:
            r.payload = json.dumps(await self._check(r.type, payload, self.me))
        mgr = await self._manager_of(self.me)
        r.approver_id, r.level, r.due_at, r.submitted_at = (mgr.id if mgr else None), 1, self._due(r.priority), utc()
        r.decided_at = r.decided_by_id = r.decision_note = None
        await self._event(r, 'RESUBMITTED', 'SUBMITTED', 'Resubmitted after changes.')
        await self.db.commit()
        return await self.detail(rid)

    async def cancel(self, rid, note):
        r = await self._get(rid)
        if r.status not in OPEN or not (r.requester_id == self.me.id or self.admin):
            raise HTTPException(403, 'This request cannot be cancelled.')
        await self._event(r, 'CANCELLED', 'CANCELLED', note)
        await self.db.commit()
        return await self.detail(rid)

    async def comment(self, rid, note):
        r = await self._get(rid)
        if not (note or '').strip():
            raise HTTPException(422, 'Write a comment.')
        await self._event(r, 'COMMENTED', None, note)
        await self.db.commit()
        return await self.detail(rid)

    async def reassign(self, rid, code, note):
        r = await self._get(rid)
        if r.status != 'SUBMITTED' or not (self.admin or r.approver_id == self.me.id):
            raise HTTPException(403, 'You cannot reassign this request.')
        e = await self.db.scalar(select(Employee).where(Employee.employee_code == code, Employee.is_active == True))  # noqa: E712
        if not e or e.id == r.requester_id:
            raise HTTPException(422, 'Choose another active person.')
        r.approver_id, r.due_at = e.id, self._due(r.priority)
        await self._event(r, 'REASSIGNED', None, f'To {e.full_name}. {note or ""}'.strip())
        await self.db.commit()
        return await self.detail(rid)

    async def escalate(self, rid, note):
        r = await self._get(rid)
        if r.status != 'SUBMITTED' or not (r.requester_id == self.me.id or self.admin):
            raise HTTPException(403, 'You cannot escalate this request.')
        due = aware(r.due_at)
        if r.approver_id and due and due > utc():
            raise HTTPException(409, 'It is not overdue yet.')
        cur = await self._emp(r.approver_id)
        up = await self._manager_of(cur) if cur else None
        if not up or up.id == r.requester_id:
            raise HTTPException(409, 'There is nobody above the approver to escalate to; an administrator can reassign it.')
        r.approver_id, r.level, r.due_at = up.id, r.level + 1, self._due(r.priority)
        await self._event(r, 'ESCALATED', None, f'To {up.full_name} (level {r.level}). {note or ""}'.strip())
        await self.db.commit()
        return await self.detail(rid)
