"""KPI Library business logic (US-KL-01 .. US-KL-13).

Lifecycle: DRAFT → SUBMITTED → (RETURNED → resubmit) | REJECTED | APPROVED → PUBLISHED (on/after the effective
date) → SUPERSEDED by a later revision | SUSPENDED | RETIRED. Published versions are immutable; changes always
create a new effective-dated revision. Maker-checker is enforced: anyone who created or edited a draft cannot
approve it.
"""
import hashlib
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee, KPI, KPITarget, KPIDesignation, Designation, Frequency, Polarity
from app.models.checkin import AppNotification
from app.models.kpi_library import (
    DataApi, KpiVersion, KpiTestCase, KpiChangeRequest, KpiLibraryAudit, KpiCalcResult, KpiPeriodLock,
)
from app.management.kpi_library.formula import analyse, evaluate, MissingOperand, ZeroDenominator, FormulaError, FUNCTIONS
from app.management.kpi_library.engine import Engine, jload, rounded
from app.management.kpi_library.datasets import month_end, parse_month

STATUSES = [('DRAFT', 'Draft'), ('SUBMITTED', 'Submitted'), ('RETURNED', 'Returned'), ('REJECTED', 'Rejected'),
            ('APPROVED', 'Approved / Scheduled'), ('PUBLISHED', 'Published'), ('SUPERSEDED', 'Superseded'),
            ('SUSPENDED', 'Suspended'), ('RETIRED', 'Retired')]
STATUS_LABEL = dict(STATUSES)
EDITABLE_STATUSES = ('DRAFT', 'RETURNED')
OPEN_STATUSES = ('DRAFT', 'RETURNED', 'SUBMITTED', 'APPROVED')
PUBLIC_STATUSES = ('PUBLISHED', 'SUPERSEDED', 'SUSPENDED', 'RETIRED')
CATEGORIES = ['Installation', 'Quality', 'Operations', 'Compliance', 'Productivity', 'Finance', 'Customer', 'Other']
UNITS = ['#', '%', 'Ratio', 'Days', 'Hours', 'INR']
DIRECTIONS = [('HIGHER', 'Higher is better'), ('LOWER', 'Lower is better'), ('RANGE', 'Range-based')]
POLARITY_TYPES = ['Achievement+', 'Achievement-', 'Consistency+', 'Consistency-', 'Limit Loss+', 'Limit Loss-',
                  'Variance-', 'Binary+', 'Binary-']
H_AGGS = ['SUM', 'AVERAGE', 'FIRST', 'LAST', 'RATIO_OF_SUMS']  # FIRST: opening balances (e.g. opening inventory)
V_AGGS = ['NONE', 'SUM', 'AVERAGE', 'RATIO_OF_SUMS']
ROUNDING = ['HALF_UP', 'HALF_EVEN', 'DOWN', 'UP']
DATA_RULES = [('NO_RESULT', 'No result (flag and skip)'), ('ZERO', 'Treat as zero (explicit)')]
TEST_TYPES = [('NORMAL', 'Normal'), ('BOUNDARY', 'Boundary'), ('MISSING', 'Missing data'), ('ZERO_DEN', 'Zero denominator')]
ROLLUPS = ['SUM', 'AVG', 'MIN', 'MAX', 'LAST']
CODE_RE = re.compile(r'^[A-Z][A-Z0-9_.\-]{2,49}$')

FIELDS = [  # (key, label, material change)
    ('name', 'KPI Name', True), ('definition', 'Definition', True), ('unit', 'Unit', True), ('category', 'Category', False),
    ('owner_id', 'KPI Owner', False), ('frequency', 'Frequency', True), ('effective_from', 'Effective From', True),
    ('source_mode', 'Source mode', True), ('operands', 'Sources & operands', True), ('plan_mode', 'Plan source', True),
    ('plan_constant', 'Plan constant', True), ('plan_formula', 'Plan formula', True), ('actual_formula', 'Actual formula', True),
    ('precision', 'Precision', True), ('rounding', 'Rounding', True), ('missing_data_rule', 'Missing-data rule', True),
    ('zero_denominator_rule', 'Zero-denominator rule', True), ('direction', 'Direction', True),
    ('polarity_type', 'Polarity type', True), ('lower_limit', 'Lower limit (LL)', True), ('upper_limit', 'Upper limit (UL)', True),
    ('floor_value', 'Floor %', True), ('cap_value', 'Cap %', True), ('boundary_inclusive', 'Boundary inclusive', True),
    ('horizontal_aggregation', 'Horizontal (time) aggregation', True), ('vertical_aggregation', 'Vertical (hierarchy) aggregation', True),
    ('parent_code', 'Parent KPI', True), ('contribution_pct', 'Contribution %', True), ('in_scorecard', 'In scorecard', False),
]
FIELD_LABEL = {k: l for k, l, _ in FIELDS}
CALC_FIELDS = ['unit', 'source_mode', 'operands', 'plan_mode', 'plan_constant', 'plan_formula', 'actual_formula', 'precision',
               'rounding', 'missing_data_rule', 'zero_denominator_rule', 'direction', 'polarity_type', 'lower_limit',
               'upper_limit', 'floor_value', 'cap_value', 'boundary_inclusive', 'vertical_aggregation']
SIGNIFICANT = ['unit', 'actual_formula', 'plan_formula', 'operands', 'source_mode', 'effective_from']
DECIMALS = ('plan_constant', 'lower_limit', 'upper_limit', 'floor_value', 'cap_value', 'contribution_pct')
REQUIRED = 'This field is required.'


def now():
    return datetime.now(timezone.utc)


def today():
    return date.today()


def _norm(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def field_value(v: KpiVersion, key: str):
    val = getattr(v, key)
    if key == 'operands':
        return jload(val, {})
    return _norm(val)


def config_hash(v: KpiVersion) -> str:
    payload = {k: field_value(v, k) for k in CALC_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def definition_hash(d: dict) -> str:
    return hashlib.sha256(json.dumps({k: d.get(k) for k, _, _ in FIELDS if k != 'effective_from'},
                                     sort_keys=True, default=str).encode()).hexdigest()


class KpiLibraryService:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str], roles: set[str] | None = None):
        self.db, self.me, self.perms, self.roles = db, me, perms, roles or set()
        self.can_manage = 'kpi_library:manage' in perms
        self.can_approve = 'kpi_library:approve' in perms
        self.can_export = 'kpi_library:export' in perms
        self.can_request = 'kpi_library:request_change' in perms
        self.full_scope = self.can_manage or self.can_approve or self.can_export or bool(self.roles & {'ADMIN', 'LEADERSHIP', 'TOP_MANAGEMENT'})
        self._emps: dict[str, Employee] | None = None

    # ------------------------------------------------------------------ helpers
    async def emps(self) -> dict[str, Employee]:
        if self._emps is None:
            self._emps = {e.id: e for e in (await self.db.scalars(select(Employee))).all()}
        return self._emps

    async def ename(self, emp_id) -> str | None:
        e = (await self.emps()).get(emp_id) if emp_id else None
        return e.full_name if e else None

    async def _scope_codes(self) -> set[str] | None:
        """KPI codes visible to a scoped (read-only / assigned-KPI) user; None = everything.

        Follows the KPI Access Master: my own KPI access plus the KPI access of the team I am allowed to see.
        """
        if self.full_scope:
            return None
        from app.services.kpi_access import KpiAccess
        acc = await KpiAccess(self.db).load()
        codes = set(acc.codes_for(self.me))
        for eid in acc.team_of(self.me):
            codes |= acc.codes_for(acc.emps[eid])
        return codes

    async def _visible(self, code: str):
        scope = await self._scope_codes()
        if scope is not None and code not in scope:
            raise HTTPException(404, 'KPI not found')

    def _require(self, flag: bool, msg: str):
        if not flag:
            raise HTTPException(403, msg)

    @staticmethod
    def _fail(errors: dict, message='Please correct the highlighted fields.'):
        raise HTTPException(422, {'message': message, 'errors': [{'field': k, 'message': v} for k, v in errors.items()]})

    def _audit(self, code, version_id, action, detail=None, actor=None):
        self.db.add(KpiLibraryAudit(kpi_code=code, version_id=version_id, actor=actor or self.me.full_name,
                                    action=action, detail=(detail or '')[:4000] or None))

    def _notify(self, emp_id, title, body, code):
        if emp_id and emp_id != self.me.id:
            self.db.add(AppNotification(employee_id=emp_id, category='KPI', title=title[:200], body=(body or '')[:1000],
                                        link_view='kpi_library', link_ref=code))

    async def _get(self, version_id) -> KpiVersion:
        v = await self.db.get(KpiVersion, version_id)
        if not v:
            raise HTTPException(404, 'KPI version not found')
        await self._visible(v.kpi_code)
        if not self.full_scope and v.status not in PUBLIC_STATUSES:
            raise HTTPException(404, 'KPI version not found')
        return v

    async def _versions(self, code) -> list[KpiVersion]:
        return list((await self.db.scalars(select(KpiVersion).where(KpiVersion.kpi_code == code)
                                           .order_by(KpiVersion.version_no))).all())

    @staticmethod
    def _current_published(versions: list[KpiVersion]) -> KpiVersion | None:
        live = [v for v in versions if v.status == 'PUBLISHED']
        return max(live, key=lambda v: (v.effective_from or date.min, v.version_no)) if live else None

    async def _approvers(self) -> list[Employee]:
        from app.models.entities import EmployeeRole, RolePermission, Permission
        q = (select(EmployeeRole.employee_id).join(RolePermission, RolePermission.role_id == EmployeeRole.role_id)
             .join(Permission, Permission.id == RolePermission.permission_id)
             .where(Permission.code == 'kpi_library:approve').distinct())
        ids = set((await self.db.scalars(q)).all())
        emps = await self.emps()
        return sorted([emps[i] for i in ids if i in emps and emps[i].is_active], key=lambda e: e.full_name)

    # ------------------------------------------------------------------ serialisation
    async def _version_out(self, v: KpiVersion, full: bool = True) -> dict:
        d = {k: field_value(v, k) for k, _, _ in FIELDS}
        d.update({'id': v.id, 'kpi_code': v.kpi_code, 'version_no': v.version_no, 'status': v.status,
                  'status_label': 'Approved / Scheduled' if v.status == 'APPROVED' else STATUS_LABEL[v.status],
                  'effective_to': _norm(v.effective_to), 'owner_name': await self.ename(v.owner_id),
                  'published_at': _norm(v.published_at), 'publication_ref': v.publication_ref,
                  'lifecycle_action': v.lifecycle_action, 'lifecycle_status': v.lifecycle_status,
                  'lifecycle_effective': _norm(v.lifecycle_effective), 'lifecycle_reason': v.lifecycle_reason})
        if full and self.full_scope:
            d.update({'remarks': v.remarks, 'revision_reason': v.revision_reason, 'config_hash': v.config_hash,
                      'created_by': await self.ename(v.created_by_id), 'submitted_by': await self.ename(v.submitted_by_id),
                      'submitted_at': _norm(v.submitted_at), 'reviewer_id': v.reviewer_id,
                      'reviewer': await self.ename(v.reviewer_id), 'decided_at': _norm(v.decided_at),
                      'decision_remarks': v.decision_remarks, 'publication_error': v.publication_error,
                      'batch_id': v.batch_id, 'editors': jload(v.editors, []),
                      'lifecycle_requested_by': await self.ename(v.lifecycle_requested_by_id),
                      'lifecycle_reviewer_id': v.lifecycle_reviewer_id,
                      'created_at': _norm(v.created_at), 'updated_at': _norm(v.updated_at)})
        return d

    # ------------------------------------------------------------------ lookups / list
    async def lookups(self):
        apis = (await self.db.scalars(select(DataApi).where(DataApi.is_active == True).order_by(DataApi.code))).all()  # noqa: E712
        emps = sorted([e for e in (await self.emps()).values() if e.is_active], key=lambda e: e.full_name)
        codes = sorted(set((await self.db.scalars(select(KpiVersion.kpi_code))).all()))
        return {
            'statuses': [{'code': c, 'label': l} for c, l in STATUSES], 'categories': CATEGORIES, 'units': UNITS,
            'frequencies': [f.value for f in Frequency], 'directions': [{'code': c, 'label': l} for c, l in DIRECTIONS],
            'polarity_types': POLARITY_TYPES, 'horizontal_aggregations': H_AGGS, 'vertical_aggregations': V_AGGS,
            'rounding': ROUNDING, 'data_rules': [{'code': c, 'label': l} for c, l in DATA_RULES],
            'test_types': [{'code': c, 'label': l} for c, l in TEST_TYPES], 'rollups': ROLLUPS,
            'functions': [{'name': k, 'signature': s, 'help': h} for k, (s, h) in FUNCTIONS.items()],
            'data_apis': [{'code': a.code, 'name': a.name, 'group_by': a.group_by,
                           'measures': [m['name'] for m in jload(a.measures, [])]} for a in apis],
            'people': [{'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code, 'email': e.email,
                        'designation_code': e.designation_code} for e in emps],
            'approvers': [{'id': e.id, 'name': e.full_name} for e in await self._approvers() if e.id != self.me.id],
            'kpi_codes': codes, 'fields': [{'key': k, 'label': l} for k, l, _ in FIELDS],
            'permissions': {'manage': self.can_manage, 'approve': self.can_approve, 'export': self.can_export,
                            'request_change': self.can_request, 'full_scope': self.full_scope},
            'me': {'id': self.me.id, 'name': self.me.full_name},
        }

    async def list(self, *, q=None, status=None, category=None, frequency=None, page=1, page_size=20,
                   sort_by=None, sort_dir='asc'):
        await self.publish_due()
        scope = await self._scope_codes()
        rows = (await self.db.scalars(select(KpiVersion).order_by(KpiVersion.kpi_code, KpiVersion.version_no))).all()
        active_of = {k.code: bool(k.is_active) for k in (await self.db.scalars(select(KPI))).all()}
        by_code: dict[str, list[KpiVersion]] = {}
        for v in rows:
            if scope is None or v.kpi_code in scope:
                by_code.setdefault(v.kpi_code, []).append(v)
        items = []
        for code, vs in by_code.items():
            visible = vs if self.full_scope else [v for v in vs if v.status in PUBLIC_STATUSES]
            if not visible:
                continue
            latest = visible[-1]
            pub = self._current_published(vs)
            shown = pub or latest
            pending = [v for v in vs if v.status in OPEN_STATUSES] if self.full_scope else []
            items.append({
                'kpi_code': code, 'name': shown.name, 'category': shown.category, 'frequency': shown.frequency,
                'unit': shown.unit, 'owner_name': await self.ename(shown.owner_id),
                'status': latest.status, 'status_label': STATUS_LABEL[latest.status] if latest.status != 'APPROVED' else 'Approved / Scheduled',
                'published_version': pub.version_no if pub else None, 'effective_from': _norm(pub.effective_from) if pub else None,
                'latest_version': latest.version_no, 'latest_version_id': latest.id,
                'pending': [{'version_no': p.version_no, 'status': p.status} for p in pending],
                'parent_code': shown.parent_code, 'source_mode': shown.source_mode,
                'lifecycle': latest.lifecycle_status and f'{latest.lifecycle_action} {latest.lifecycle_status}',
                'versions': len(visible),
                # no KPI master row yet (never published) counts as active; only a hand switch-off or a retirement makes it inactive
                'is_active': active_of.get(code, True),
            })
        ql = (q or '').strip().lower()
        if ql:
            items = [i for i in items if ql in i['kpi_code'].lower() or ql in (i['name'] or '').lower()]
        if status:
            items = [i for i in items if i['status'] == status or any(p['status'] == status for p in i['pending'])]
        if category:
            items = [i for i in items if i['category'] == category]
        if frequency:
            items = [i for i in items if i['frequency'] == frequency]
        items.sort(key=lambda i: i['kpi_code'])
        sort_keys = {'kpi_code', 'name', 'category', 'frequency', 'unit', 'owner_name', 'published_version', 'effective_from', 'status'}
        if sort_by in sort_keys:
            status_rank = {c: n for n, (c, _) in enumerate(STATUSES)}
            def key(i):
                v = status_rank.get(i['status']) if sort_by == 'status' else i.get(sort_by)
                return (v is None, v if not isinstance(v, str) else v.lower())
            present = [i for i in items if i.get(sort_by) is not None]
            missing = [i for i in items if i.get(sort_by) is None]  # empty values always last
            items = sorted(present, key=key, reverse=sort_dir == 'desc') + missing
        counts = {}
        for i in items:
            counts[i['status']] = counts.get(i['status'], 0) + 1
        total = len(items)
        page_size = max(5, min(int(page_size or 20), 100))
        page = max(1, int(page or 1))
        return {'items': items[(page - 1) * page_size: page * page_size], 'total': total, 'page': page,
                'page_size': page_size, 'counts': counts}

    async def detail(self, code: str, version_id: str | None = None):
        await self._visible(code)
        vs = await self._versions(code)
        visible = vs if self.full_scope else [v for v in vs if v.status in PUBLIC_STATUSES]
        if not visible:
            raise HTTPException(404, 'KPI not found')
        pub = self._current_published(vs)
        sel = next((v for v in visible if v.id == version_id), None) or \
            next((v for v in reversed(visible) if v.status in EDITABLE_STATUSES + ('SUBMITTED', 'APPROVED')), None) or pub or visible[-1]
        tests = (await self.db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == sel.id)
                                       .order_by(KpiTestCase.created_at))).all() if self.full_scope else []
        audit = (await self.db.scalars(select(KpiLibraryAudit).where(KpiLibraryAudit.kpi_code == code)
                                       .order_by(KpiLibraryAudit.created_at.desc()).limit(100))).all() if self.full_scope else []
        results = (await self.db.scalars(select(KpiCalcResult).where(KpiCalcResult.kpi_code == code)
                                         .order_by(KpiCalcResult.period_start.desc()).limit(24))).all()
        children = sorted({v.kpi_code for v in (await self.db.scalars(select(KpiVersion).where(
            KpiVersion.parent_code == code, KpiVersion.status.in_(('PUBLISHED', 'APPROVED', 'SUBMITTED', 'DRAFT', 'RETURNED'))))).all()})
        sel_out = await self._version_out(sel)
        readiness = await self.readiness(sel) if self.full_scope and sel.status in EDITABLE_STATUSES else None
        editable = sel.status in EDITABLE_STATUSES and self.can_manage
        open_draft = any(v.status in OPEN_STATUSES for v in vs)
        return {
            'kpi_code': code, 'versions': [await self._version_out(v, full=False) for v in visible],
            'selected': sel_out, 'published_id': pub.id if pub else None,
            'children': children,
            'tests': [self._test_out(t, sel) for t in tests],
            'readiness': readiness,
            'results': [{'period': r.period_start.strftime('%Y-%m'), 'employee': await self.ename(r.employee_id),
                         'plan': _norm(r.plan_value), 'actual': _norm(r.actual_value), 'achievement': _norm(r.achievement_pct),
                         'status': r.status, 'message': r.message, 'operands': jload(r.operand_values, {}),
                         'version_no': next((v.version_no for v in vs if v.id == r.version_id), None),
                         'run_ref': r.run_ref} for r in results],
            'audit': [{'actor': a.actor, 'action': a.action, 'detail': a.detail, 'at': _norm(a.created_at)} for a in audit],
            'actions': {
                'edit': editable, 'discard': editable,
                'submit': editable, 'run_tests': editable,
                'decide': sel.status == 'SUBMITTED' and self.can_approve and sel.reviewer_id == self.me.id,
                'self_review': sel.status == 'SUBMITTED' and self.me.id in self._makers(sel),
                'create_revision': self.can_manage and pub is not None and not open_draft,
                'publish_retry': self.can_manage and sel.status == 'APPROVED' and bool(sel.publication_error),
                'request_lifecycle': self.can_manage and sel.status == 'PUBLISHED' and sel.lifecycle_status != 'PENDING',
                'decide_lifecycle': self.can_approve and sel.lifecycle_status == 'PENDING' and sel.lifecycle_reviewer_id == self.me.id,
                'recalculate': self.can_manage and sel.status == 'PUBLISHED',
                'request_change': self.can_request or self.can_manage,
            },
        }

    def _makers(self, v: KpiVersion) -> set[str]:
        return {v.created_by_id, v.submitted_by_id, *jload(v.editors, [])} - {None}

    # ------------------------------------------------------------------ draft create / edit
    def _coerce(self, body: dict) -> tuple[dict, dict]:
        errors: dict[str, str] = {}
        d: dict = {}
        for key, _, _ in FIELDS:
            if key not in body:
                continue
            val = body[key]
            if isinstance(val, str):
                val = val.strip()
                if val == '':
                    val = None
            if key in DECIMALS and val is not None:
                try:
                    val = Decimal(str(val))
                    if not val.is_finite():
                        raise InvalidOperation
                except InvalidOperation:
                    errors[key] = 'Enter a valid number.'
                    continue
            elif key == 'effective_from' and val is not None:
                try:
                    val = val if isinstance(val, date) else date.fromisoformat(str(val)[:10])
                except ValueError:
                    errors[key] = 'Enter a valid date.'
                    continue
            elif key == 'precision':
                try:
                    val = int(val if val is not None else 2)
                    if not 0 <= val <= 6:
                        raise ValueError
                except (TypeError, ValueError):
                    errors[key] = 'Precision must be a whole number from 0 to 6.'
                    continue
            elif key in ('boundary_inclusive', 'in_scorecard'):
                val = bool(val) if val is not None else True
            elif key == 'operands':
                if isinstance(val, str):
                    try:
                        val = json.loads(val)
                    except ValueError:
                        errors[key] = 'Operands must be valid JSON.'
                        continue
                val = val or {}
                if not isinstance(val, dict):
                    errors[key] = 'Operands must be a mapping of name → source.'
                    continue
            d[key] = val
        return d, errors

    def _apply(self, v: KpiVersion, d: dict):
        for k, val in d.items():
            setattr(v, k, json.dumps(val) if k == 'operands' else val)

    async def _touch(self, v: KpiVersion):
        editors = jload(v.editors, [])
        if self.me.id not in editors:
            editors.append(self.me.id)
        v.editors = json.dumps(editors)
        new_hash = config_hash(v)
        if v.config_hash and v.config_hash != new_hash:
            # Test evidence belongs to the exact calculation configuration it was run against.
            for t in (await self.db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == v.id))).all():
                if t.result:
                    t.result, t.message = None, 'Invalidated: calculation configuration changed'
            self._audit(v.kpi_code, v.id, 'TESTS_INVALIDATED', 'Calculation configuration changed')
        v.config_hash = new_hash

    async def create_draft(self, body: dict, batch_id: str | None = None, commit=True):
        self._require(self.can_manage, 'Only KPI administrators can add KPIs.')
        code = (body.get('kpi_code') or '').strip().upper()
        if not CODE_RE.match(code):
            self._fail({'kpi_code': 'KPI Code must start with a letter and use 3-50 letters, digits, _ . or -.'})
        existing = await self.db.scalar(select(KpiVersion).where(KpiVersion.kpi_code == code).limit(1))
        if existing or await self.db.scalar(select(KPI.id).where(KPI.code == code)):
            raise HTTPException(409, {'message': f'KPI Code {code} already exists. Use Create Revision to change it.',
                                      'errors': [{'field': 'kpi_code', 'message': 'This KPI Code already exists — use Create Revision.'}],
                                      'kpi_code': code})
        d, errors = self._coerce(body)
        if not d.get('name'):
            errors['name'] = REQUIRED
        if errors:
            self._fail(errors)
        v = KpiVersion(kpi_code=code, version_no=1, status='DRAFT', name=d['name'], created_by_id=self.me.id,
                       source_mode='FORMULA', plan_mode='FORMULA', precision=2, rounding='HALF_UP', operands='{}',
                       editors='[]', batch_id=batch_id)
        self._apply(v, d)
        self.db.add(v)
        await self.db.flush()
        await self._touch(v)
        self._audit(code, v.id, 'DRAFT_CREATED', f'v1 · {v.name}' + (f' · batch {batch_id}' if batch_id else ''))
        if commit:
            await self.db.commit()
            return await self.detail(code, v.id)
        return v

    async def update_draft(self, version_id: str, body: dict, commit=True):
        self._require(self.can_manage, 'Only KPI administrators can edit KPI drafts.')
        v = await self._get(version_id)
        if v.status not in EDITABLE_STATUSES:
            raise HTTPException(409, f'A {STATUS_LABEL[v.status]} version is read-only. Create a revision to change it.')
        d, errors = self._coerce(body)
        if 'name' in d and not d['name']:
            errors['name'] = REQUIRED
        if errors:
            self._fail(errors)
        changed = [k for k, val in d.items() if field_value(v, k) != _norm(val if k != 'operands' else val)]
        self._apply(v, d)
        if 'remarks' in body:
            v.remarks = (body.get('remarks') or '').strip() or None
        await self._touch(v)
        if changed:
            self._audit(v.kpi_code, v.id, 'DRAFT_UPDATED', 'Changed: ' + ', '.join(FIELD_LABEL.get(c, c) for c in changed)
                        + (f' · Remarks: {v.remarks}' if 'remarks' in body and v.remarks else ''))
        if commit:
            await self.db.commit()
            return await self.detail(v.kpi_code, v.id)
        return v

    async def discard_draft(self, version_id: str):
        self._require(self.can_manage, 'Only KPI administrators can discard drafts.')
        v = await self._get(version_id)
        if v.status not in EDITABLE_STATUSES:
            raise HTTPException(409, 'Only drafts can be discarded. Published KPIs are never deleted.')
        await self.db.execute(delete(KpiTestCase).where(KpiTestCase.version_id == v.id))
        self._audit(v.kpi_code, v.id, 'DRAFT_DISCARDED', f'v{v.version_no}')
        await self.db.delete(v)
        await self.db.commit()
        return {'kpi_code': v.kpi_code, 'remaining': len(await self._versions(v.kpi_code))}

    async def set_active(self, code: str, active: bool):
        """Switch a KPI on or off. Off = no longer on scorecards, plans or check-ins; history and versions are kept."""
        self._require(self.can_manage, 'Only KPI administrators can activate or deactivate KPIs.')
        await self._visible(code)
        if not await self._versions(code):
            raise HTTPException(404, 'KPI not found')
        kpi = await self.db.scalar(select(KPI).where(KPI.code == code))
        if not kpi:
            raise HTTPException(409, 'This KPI is not published yet, so it is not in use. Publish it first.')
        if bool(kpi.is_active) != bool(active):
            kpi.is_active = bool(active)
            self._audit(code, None, 'ACTIVATED' if active else 'DEACTIVATED', None)
            await self.db.commit()
            from app.services.kpi_access import KpiAccess
            KpiAccess.invalidate()
        return {'kpi_code': code, 'is_active': bool(kpi.is_active)}

    async def delete_kpi(self, code: str):
        """Delete a KPI that was never used. A KPI that has been published, scored or assigned is deactivated instead."""
        self._require(self.can_manage, 'Only KPI administrators can delete KPIs.')
        await self._visible(code)
        vs = await self._versions(code)
        if not vs:
            raise HTTPException(404, 'KPI not found')
        if any(v.status in ('PUBLISHED', 'SUPERSEDED', 'SUSPENDED', 'RETIRED', 'APPROVED', 'SUBMITTED') for v in vs):
            raise HTTPException(409, 'This KPI has been submitted or published, so it cannot be deleted. Deactivate it instead.')
        kpi = await self.db.scalar(select(KPI).where(KPI.code == code))
        if kpi:
            used = (await self.db.scalar(select(func.count()).select_from(KPITarget).where(KPITarget.kpi_id == kpi.id))) or \
                   (await self.db.scalar(select(func.count()).select_from(KPIDesignation).where(KPIDesignation.kpi_id == kpi.id)))
            if used:
                raise HTTPException(409, 'This KPI is assigned to designations or people, so it cannot be deleted. Deactivate it instead.')
        children = await self.db.scalar(select(func.count()).select_from(KpiVersion).where(KpiVersion.parent_code == code))
        if children:
            raise HTTPException(409, 'Other KPIs roll up into this one. Remove that link first.')
        for v in vs:
            await self.db.execute(delete(KpiTestCase).where(KpiTestCase.version_id == v.id))
            await self.db.delete(v)
        if kpi:
            await self.db.delete(kpi)
        self._audit(code, None, 'KPI_DELETED', f'{len(vs)} draft version(s)')
        await self.db.commit()
        return {'kpi_code': code, 'deleted': True}

    async def create_revision(self, code: str, body: dict, commit=True):
        self._require(self.can_manage, 'Only KPI administrators can revise KPIs.')
        await self._visible(code)
        vs = await self._versions(code)
        pub = self._current_published(vs)
        if not pub:
            raise HTTPException(409, 'Only a published KPI can be revised.')
        if any(v.status in OPEN_STATUSES for v in vs):
            raise HTTPException(409, 'This KPI already has an open draft, submission or scheduled version.')
        errors = {}
        reason = (body.get('revision_reason') or '').strip()
        if not reason:
            errors['revision_reason'] = 'Revision Reason is required.'
        try:
            eff = date.fromisoformat(str(body.get('effective_from'))[:10])
            if eff <= pub.effective_from:
                errors['effective_from'] = f'Must be after the current effective date ({pub.effective_from:%d %b %Y}).'
        except ValueError:
            errors['effective_from'] = 'Proposed Effective Date is required.'
            eff = None
        if errors:
            self._fail(errors)
        v = KpiVersion(kpi_code=code, version_no=max(x.version_no for x in vs) + 1, status='DRAFT',
                       created_by_id=self.me.id, editors='[]', name=pub.name)
        for k, _, _ in FIELDS:
            setattr(v, k, getattr(pub, k))
        v.effective_from, v.revision_reason, v.batch_id = eff, reason, body.get('batch_id')
        self.db.add(v)
        await self.db.flush()
        await self._touch(v)
        # Copy the test cases as a starting point; they must be re-run for this revision.
        for t in (await self.db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == pub.id))).all():
            self.db.add(KpiTestCase(version_id=v.id, name=t.name, case_type=t.case_type, target=t.target, inputs=t.inputs,
                                    expected_value=t.expected_value, expect_no_result=t.expect_no_result))
        self._audit(code, v.id, 'REVISION_CREATED', f'v{v.version_no} from v{pub.version_no} · {reason} · effective {eff}')
        if commit:
            await self.db.commit()
            return await self.detail(code, v.id)
        return v

    # ------------------------------------------------------------------ validation / readiness
    async def validate(self, v: KpiVersion) -> list[dict]:
        """Full business validation. Returns [{field, message, severity}]."""
        issues: list[dict] = []

        def err(field, msg, severity='ERROR'):
            issues.append({'field': field, 'message': msg, 'severity': severity})

        for key in ('name', 'definition', 'unit', 'category', 'owner_id', 'frequency', 'effective_from'):
            if getattr(v, key) in (None, ''):
                err(key, f'{FIELD_LABEL[key]} is required.')
        emps = await self.emps()
        if v.owner_id and (v.owner_id not in emps or not emps[v.owner_id].is_active):
            err('owner_id', 'KPI Owner must be an active employee.')
        if v.frequency and v.frequency not in [f.value for f in Frequency]:
            err('frequency', 'Select a valid frequency.')
        if v.category and v.category not in CATEGORIES:
            err('category', 'Select a valid category.')

        # direction / limits
        if v.direction not in dict(DIRECTIONS):
            err('direction', 'Select Higher is Better, Lower is Better or Range-based.')
        if v.polarity_type not in POLARITY_TYPES:
            err('polarity_type', 'Select a valid polarity type.')
        elif v.direction == 'HIGHER' and v.polarity_type.endswith('-'):
            err('polarity_type', 'Higher is Better needs a "+" polarity type.')
        elif v.direction == 'LOWER' and v.polarity_type.endswith('+'):
            err('polarity_type', 'Lower is Better needs a "-" polarity type.')
        ll, ul = v.lower_limit, v.upper_limit
        if v.direction == 'RANGE' and (ll is None or ul is None):
            err('lower_limit', 'Range-based KPIs need both lower and upper limits.')
        for key in ('lower_limit', 'upper_limit'):
            val = getattr(v, key)
            if val is not None and (val < 0 or val > 10):
                err(key, f'{FIELD_LABEL[key]} must be a ratio between 0 and 10 (1 = 100% of plan).')
        if ll is not None and ul is not None and ll > ul:
            err('upper_limit', 'Inverted limits: the upper limit is lower than the lower limit.')
        if v.floor_value is not None and v.cap_value is not None and v.cap_value < v.floor_value:
            err('cap_value', 'The cap is lower than the floor.')
        for key in ('floor_value', 'cap_value'):
            val = getattr(v, key)
            if val is not None and (val < 0 or val > 1000):
                err(key, f'{FIELD_LABEL[key]} must be between 0 and 1000 (%).')
        if v.rounding not in ROUNDING:
            err('rounding', 'Select a rounding rule.')

        # sources & formulas
        operands = jload(v.operands, {})
        apis = {a.code: a for a in (await self.db.scalars(select(DataApi))).all()}
        has_div = False
        if v.source_mode == 'FORMULA':
            if not operands:
                err('operands', 'Map at least one operand to a Data API.')
            for name, op in operands.items():
                if not str(name).isidentifier():
                    err('operands', f'Operand "{name}" must be a valid name (letters, digits, _).')
                    continue
                api = apis.get(op.get('api'))
                if not api:
                    err('operands', f'Operand "{name}": Data API "{op.get("api")}" does not exist.')
                elif not api.is_active:
                    err('operands', f'Operand "{name}": Data API "{api.code}" is inactive.')
                elif op.get('measure') not in [m['name'] for m in jload(api.measures, [])]:
                    err('operands', f'Operand "{name}": measure "{op.get("measure")}" is not provided by {api.code}.')
                if (op.get('rollup') or 'SUM') not in ROLLUPS:
                    err('operands', f'Operand "{name}": roll-up must be one of {", ".join(ROLLUPS)}.')
            names = set(operands)
            if not v.actual_formula:
                err('actual_formula', 'Actual formula is required.')
            else:
                a = analyse(v.actual_formula, names)
                has_div |= a['has_division']
                for e in a['errors']:
                    err('actual_formula', e)
                unused = names - a['names'] - (analyse(v.plan_formula, names)['names'] if v.plan_formula else set())
                if unused:
                    err('operands', 'Unused operand(s): ' + ', '.join(sorted(unused)), 'WARNING')
        elif v.source_mode == 'ROLLUP':
            if v.vertical_aggregation in (None, 'NONE'):
                err('vertical_aggregation', 'Roll-up KPIs need a vertical aggregation.')
            kids = (await self.db.scalars(select(KpiVersion.kpi_code).where(
                KpiVersion.parent_code == v.kpi_code, KpiVersion.status.in_(('PUBLISHED', 'APPROVED'))))).all()
            if not kids:
                err('source_mode', 'No published child KPIs roll up into this KPI yet.', 'WARNING')
            if v.vertical_aggregation == 'RATIO_OF_SUMS':
                if not v.actual_formula:
                    err('actual_formula', 'Ratio of Sums needs the ratio formula over the children\'s operands.')
                else:
                    a = analyse(v.actual_formula)
                    has_div |= a['has_division']
                    for e in a['errors']:
                        err('actual_formula', e)
        else:
            err('source_mode', 'Select Formula or Roll-up.')

        if v.plan_mode == 'CONSTANT' and v.plan_constant is None:
            err('plan_constant', 'Enter the constant plan value.')
        elif v.plan_mode == 'FORMULA' and v.source_mode == 'FORMULA':
            if not v.plan_formula:
                err('plan_formula', 'Plan formula is required (or choose Constant / None).')
            else:
                a = analyse(v.plan_formula, set(operands))
                has_div |= a['has_division']
                for e in a['errors']:
                    err('plan_formula', e)
        elif v.plan_mode not in ('CONSTANT', 'FORMULA', 'NONE'):
            err('plan_mode', 'Select a plan source.')
        if v.plan_mode == 'NONE' and v.in_scorecard:
            err('plan_mode', 'Without a plan the KPI is information-only and will not be scored.', 'WARNING')

        ratio = has_div or v.unit == '%'
        if ratio or operands:
            if v.missing_data_rule not in dict(DATA_RULES):
                err('missing_data_rule', 'Choose how missing data is handled (missing actuals are never silently zero).')
        if ratio and v.zero_denominator_rule not in dict(DATA_RULES):
            err('zero_denominator_rule', 'Ratio KPIs need explicit zero-denominator handling.')

        # aggregation
        if v.horizontal_aggregation not in H_AGGS:
            err('horizontal_aggregation', 'Select a horizontal (time) aggregation.')
        elif ratio and v.horizontal_aggregation == 'AVERAGE':
            err('horizontal_aggregation', 'Ratio KPIs must not average displayed percentages; use Ratio of Sums or Last.')
        if v.vertical_aggregation and v.vertical_aggregation not in V_AGGS:
            err('vertical_aggregation', 'Select a vertical (hierarchy) aggregation.')
        elif ratio and v.source_mode == 'ROLLUP' and v.vertical_aggregation in ('SUM', 'AVERAGE') and v.unit == '%':
            err('vertical_aggregation', 'Percentages cannot be summed or averaged up the hierarchy; use Ratio of Sums.')

        # parent links
        if v.parent_code:
            if v.parent_code == v.kpi_code:
                err('parent_code', 'A KPI cannot be its own parent.')
            else:
                parent_versions = await self._versions(v.parent_code)
                if not parent_versions:
                    err('parent_code', f'Parent KPI {v.parent_code} does not exist.')
                else:
                    seen, cur = {v.kpi_code}, v.parent_code
                    for _ in range(20):
                        if cur in seen:
                            err('parent_code', f'Circular parent link via {cur}.')
                            break
                        seen.add(cur)
                        pv = await self._versions(cur)
                        nxt = (self._current_published(pv) or (pv[-1] if pv else None))
                        cur = nxt.parent_code if nxt else None
                        if not cur:
                            break
            if v.contribution_pct is not None:
                if not 0 < v.contribution_pct <= 100:
                    err('contribution_pct', 'Contribution must be between 0 and 100%.')
                siblings = {}
                for s in (await self.db.scalars(select(KpiVersion).where(
                        KpiVersion.parent_code == v.parent_code, KpiVersion.kpi_code != v.kpi_code,
                        KpiVersion.status.in_(('PUBLISHED', 'APPROVED', 'SUBMITTED'))))).all():
                    if s.kpi_code not in siblings or s.version_no > siblings[s.kpi_code].version_no:
                        siblings[s.kpi_code] = s
                weights = [float(s.contribution_pct) for s in siblings.values() if s.contribution_pct is not None]
                total = sum(weights) + float(v.contribution_pct)
                if weights and abs(total - 100) > 0.01:
                    err('contribution_pct', f'Contributions for parent {v.parent_code} total {total:g}% (must be 100%).')
        elif v.contribution_pct is not None:
            err('contribution_pct', 'Contribution % needs a Parent KPI.')

        # effective dating (no overlap with other live / scheduled versions)
        if v.effective_from:
            for o in await self._versions(v.kpi_code):
                if o.id != v.id and o.status in ('PUBLISHED', 'APPROVED') and o.effective_from and v.effective_from <= o.effective_from:
                    err('effective_from', f'Overlaps v{o.version_no} effective {o.effective_from:%d %b %Y}; choose a later date.')
            locked = await self.db.scalar(select(KpiPeriodLock).where(KpiPeriodLock.period_start == v.effective_from.replace(day=1)))
            if locked:
                err('effective_from', f'{v.effective_from:%b %Y} is a locked cycle; use the locked-period correction process.')
        return issues

    def _required_tests(self, v: KpiVersion) -> list[str]:
        if v.source_mode == 'ROLLUP' and v.vertical_aggregation != 'RATIO_OF_SUMS':
            return []  # plain SUM / AVERAGE of published child results: no formula to test
        req = ['NORMAL', 'BOUNDARY']
        if v.source_mode == 'FORMULA' and jload(v.operands, {}):
            req.append('MISSING')
        formulas = [f for f in (v.actual_formula, v.plan_formula if v.plan_mode == 'FORMULA' else None) if f]
        if any(analyse(f)['has_division'] for f in formulas):
            req.append('ZERO_DEN')
        return req

    async def readiness(self, v: KpiVersion) -> dict:
        issues = await self.validate(v)
        tests = (await self.db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == v.id))).all()
        current = config_hash(v)
        test_status = []
        for t in self._required_tests(v):
            cases = [c for c in tests if c.case_type == t]
            ok = bool(cases) and all(c.result == 'PASS' and c.config_hash == current for c in cases)
            test_status.append({'type': t, 'label': dict(TEST_TYPES)[t], 'count': len(cases), 'passed': ok})
            if not cases:
                issues.append({'field': 'tests', 'message': f'Add a {dict(TEST_TYPES)[t]} test case.', 'severity': 'ERROR'})
            elif not ok:
                issues.append({'field': 'tests', 'message': f'{dict(TEST_TYPES)[t]} test(s) not run or failing for the current configuration.',
                               'severity': 'ERROR'})
        failing = [c for c in tests if c.result == 'FAIL']
        if failing:
            issues.append({'field': 'tests', 'message': f'{len(failing)} test case(s) failing.', 'severity': 'ERROR'})
        return {'ready': not any(i['severity'] == 'ERROR' for i in issues), 'issues': issues, 'tests': test_status}

    # ------------------------------------------------------------------ formula tests (US-KL-06)
    def _test_out(self, t: KpiTestCase, v: KpiVersion):
        stale = t.result is not None and t.config_hash != config_hash(v)
        return {'id': t.id, 'name': t.name, 'case_type': t.case_type, 'target': t.target, 'inputs': jload(t.inputs, {}),
                'expected_value': _norm(t.expected_value), 'expect_no_result': t.expect_no_result,
                'actual_value': _norm(t.actual_value), 'result': None if stale else t.result,
                'message': 'Invalidated: configuration changed since this run' if stale else t.message,
                'run_at': _norm(t.run_at)}

    async def save_test(self, version_id: str, body: dict, test_id: str | None = None):
        self._require(self.can_manage, 'Only KPI administrators can maintain formula tests.')
        v = await self._get(version_id)
        if v.status not in EDITABLE_STATUSES:
            raise HTTPException(409, 'Tests can only be changed on a draft.')
        errors = {}
        name = (body.get('name') or '').strip()
        if not name:
            errors['name'] = REQUIRED
        if body.get('case_type') not in dict(TEST_TYPES):
            errors['case_type'] = 'Select a test type.'
        target = body.get('target') or 'ACTUAL'
        if target not in ('ACTUAL', 'PLAN'):
            errors['target'] = 'Target must be ACTUAL or PLAN.'
        inputs = body.get('inputs') or {}
        clean = {}
        for k, val in inputs.items():
            if val in (None, ''):
                clean[k] = None
                continue
            try:
                clean[k] = float(val)
            except (TypeError, ValueError):
                errors['inputs'] = f'Input "{k}" must be a number or blank (missing).'
        expect_none = bool(body.get('expect_no_result'))
        expected = body.get('expected_value')
        if not expect_none:
            try:
                expected = Decimal(str(expected))
            except (InvalidOperation, TypeError):
                errors['expected_value'] = 'Enter the expected result (or tick "Expect no result").'
        else:
            expected = None
        if errors:
            self._fail(errors)
        t = await self.db.get(KpiTestCase, test_id) if test_id else KpiTestCase(version_id=v.id)
        if test_id and (not t or t.version_id != v.id):
            raise HTTPException(404, 'Test case not found')
        t.name, t.case_type, t.target, t.inputs = name, body['case_type'], target, json.dumps(clean)
        t.expected_value, t.expect_no_result = expected, expect_none
        t.result = t.message = None
        t.actual_value = None
        self.db.add(t)
        self._audit(v.kpi_code, v.id, 'TEST_SAVED', f'{name} ({t.case_type})')
        await self.db.commit()
        return await self.detail(v.kpi_code, v.id)

    async def delete_test(self, version_id: str, test_id: str):
        self._require(self.can_manage, 'Only KPI administrators can maintain formula tests.')
        v = await self._get(version_id)
        if v.status not in EDITABLE_STATUSES:
            raise HTTPException(409, 'Tests can only be changed on a draft.')
        t = await self.db.get(KpiTestCase, test_id)
        if not t or t.version_id != v.id:
            raise HTTPException(404, 'Test case not found')
        await self.db.delete(t)
        self._audit(v.kpi_code, v.id, 'TEST_DELETED', t.name)
        await self.db.commit()
        return await self.detail(v.kpi_code, v.id)

    async def run_tests(self, version_id: str):
        """Evaluate every test case in isolation (no live results are touched)."""
        self._require(self.can_manage, 'Only KPI administrators can run formula tests.')
        v = await self._get(version_id)
        tests = (await self.db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == v.id))).all()
        if not tests:
            raise HTTPException(422, 'Add at least one test case first.')
        engine = Engine(self.db)
        h = config_hash(v)
        passed = 0
        for t in tests:
            inputs = jload(t.inputs, {})
            formula = v.plan_formula if t.target == 'PLAN' else v.actual_formula
            if t.target == 'PLAN' and v.plan_mode == 'CONSTANT':
                value, msg = (float(v.plan_constant) if v.plan_constant is not None else None), None
            elif not formula:
                value, msg = None, 'No formula configured'
            else:
                value, msg = await engine._evaluate(v, formula, inputs)
            value = rounded(value, v.precision, v.rounding)
            if t.expect_no_result:
                ok = value is None
            else:
                ok = value is not None and t.expected_value is not None and abs(value - float(t.expected_value)) <= 10 ** -(v.precision or 0) / 2 + 1e-9
            t.actual_value = None if value is None else Decimal(str(value))
            t.result = 'PASS' if ok else 'FAIL'
            t.message = msg if msg else (None if ok else f'Expected {"no result" if t.expect_no_result else _norm(t.expected_value)}, got {value}')
            t.run_at, t.config_hash = now(), h
            passed += ok
        self._audit(v.kpi_code, v.id, 'TESTS_RUN', f'{passed}/{len(tests)} passed')
        await self.db.commit()
        return await self.detail(v.kpi_code, v.id)

    async def preview(self, version_id: str, start: str | None = None, end: str | None = None):
        """Dry-run the draft against real source data without writing anything."""
        v = await self._get(version_id)
        engine = Engine(self.db)
        periods = sorted(await engine.periods_for(v))
        if start:
            periods = [p for p in periods if p >= start]
        if end:
            periods = [p for p in periods if p <= end]
        return {'rows': [{'period': p, **(await engine.compute(v, p))} for p in periods[-12:]]}

    # ------------------------------------------------------------------ submit / review (US-KL-08)
    def _snapshot(self, v: KpiVersion) -> str:
        return json.dumps({k: field_value(v, k) for k, _, _ in FIELDS} | {'config_hash': config_hash(v)}, default=str)

    async def submit(self, version_id: str, reviewer_id: str | None):
        self._require(self.can_manage, 'Only KPI administrators can submit KPIs.')
        v = await self._get(version_id)
        if v.status not in EDITABLE_STATUSES:
            raise HTTPException(409, 'Only a draft or returned version can be submitted.')
        r = await self.readiness(v)
        if not r['ready']:
            raise HTTPException(422, {'message': 'The draft is not ready for submission.',
                                      'errors': [{'field': i['field'], 'message': i['message']} for i in r['issues'] if i['severity'] == 'ERROR']})
        approvers = {e.id for e in await self._approvers()}
        makers = self._makers(v) | {self.me.id}
        if not reviewer_id or reviewer_id not in approvers:
            self._fail({'reviewer_id': 'Select an eligible checker (KPI Library approver).'})
        if reviewer_id in makers:
            self._fail({'reviewer_id': 'The checker must be independent of the maker / editors.'})
        v.status, v.submitted_by_id, v.submitted_at, v.reviewer_id = 'SUBMITTED', self.me.id, now(), reviewer_id
        v.snapshot, v.config_hash = self._snapshot(v), config_hash(v)
        v.decided_at = v.decision_remarks = None
        self._audit(v.kpi_code, v.id, 'SUBMITTED', f'v{v.version_no} → {await self.ename(reviewer_id)}')
        self._notify(reviewer_id, f'KPI {v.kpi_code} v{v.version_no} awaiting your review', f'{v.name} · submitted by {self.me.full_name}', v.kpi_code)
        await self.db.commit()
        return await self.detail(v.kpi_code, v.id)

    async def decide(self, version_id: str, decision: str, remarks: str | None):
        v = await self._get(version_id)
        if v.status != 'SUBMITTED':
            raise HTTPException(409, 'Only a submitted version can be reviewed.')
        if self.me.id in self._makers(v):
            self._audit(v.kpi_code, v.id, 'SELF_APPROVAL_BLOCKED', f'{decision} attempted by {self.me.full_name}')
            await self.db.commit()
            raise HTTPException(403, 'Maker-checker: you created or edited this version and cannot review it.')
        self._require(self.can_approve and v.reviewer_id == self.me.id, 'Only the assigned checker can review this version.')
        remarks = (remarks or '').strip()
        if decision in ('RETURN', 'REJECT') and not remarks:
            self._fail({'remarks': 'Remarks are required to return or reject.'})
        if v.snapshot and jload(v.snapshot, {}).get('config_hash') != config_hash(v):
            raise HTTPException(409, 'The submitted snapshot was modified; return it to the maker.')
        v.decided_at, v.decision_remarks = now(), remarks or None
        if decision == 'APPROVE':
            v.status = 'APPROVED'
            self._audit(v.kpi_code, v.id, 'APPROVED', remarks)
            self._notify(v.submitted_by_id, f'KPI {v.kpi_code} v{v.version_no} approved', remarks or v.name, v.kpi_code)
            await self.db.commit()
            if v.effective_from and v.effective_from <= today():
                await self.publish(v.id, internal=True)
        elif decision == 'RETURN':
            v.status = 'RETURNED'
            self._audit(v.kpi_code, v.id, 'RETURNED', remarks)
            self._notify(v.submitted_by_id, f'KPI {v.kpi_code} v{v.version_no} returned for correction', remarks, v.kpi_code)
            await self.db.commit()
        elif decision == 'REJECT':
            v.status = 'REJECTED'
            self._audit(v.kpi_code, v.id, 'REJECTED', remarks)
            self._notify(v.submitted_by_id, f'KPI {v.kpi_code} v{v.version_no} rejected', remarks, v.kpi_code)
            await self.db.commit()
        else:
            self._fail({'decision': 'Decision must be APPROVE, RETURN or REJECT.'})
        return await self.detail(v.kpi_code, v.id)

    # ------------------------------------------------------------------ publication (US-KL-09)
    async def _sync_master(self, v: KpiVersion):
        kpi = await self.db.scalar(select(KPI).where(KPI.code == v.kpi_code))
        freq = Frequency(v.frequency) if v.frequency in [f.value for f in Frequency] else Frequency.MONTHLY
        polarity = Polarity.NEGATIVE if (v.polarity_type or '').endswith('-') else Polarity.POSITIVE
        owner = (await self.emps()).get(v.owner_id)
        if not kpi:
            kpi = KPI(code=v.kpi_code, module_code='KPI', frequency=freq, polarity=polarity, name=v.name, unit=v.unit or '#', is_active=True)
            self.db.add(kpi)  # a KPI that was switched off by hand stays off when a new revision is published
        kpi.name, kpi.description, kpi.unit, kpi.frequency, kpi.polarity = v.name, v.definition, v.unit or '#', freq, polarity
        kpi.polarity_type, kpi.lower_limit, kpi.upper_limit = v.polarity_type, v.lower_limit, v.upper_limit
        kpi.horizontal_aggregation, kpi.vertical_aggregation = v.horizontal_aggregation, v.vertical_aggregation
        kpi.parent_code, kpi.in_scorecard = v.parent_code, bool(v.in_scorecard)
        kpi.accountability = owner.full_name if owner else kpi.accountability
        kpi.formula = (f'Actual = {v.actual_formula}' if v.source_mode == 'FORMULA' else f'Roll-up ({v.vertical_aggregation}) of child KPIs') + \
            ('\nPlan = ' + (str(v.plan_constant) if v.plan_mode == 'CONSTANT' else v.plan_formula or '(blank)') if v.plan_mode != 'NONE' else '\nPlan = (BLANK)')
        await self.db.flush()
        if owner and owner.designation_code:
            d = await self.db.scalar(select(Designation).where(Designation.code == owner.designation_code))
            if d and not await self.db.get(KPIDesignation, {'kpi_id': kpi.id, 'designation_id': d.id}):
                self.db.add(KPIDesignation(kpi_id=kpi.id, designation_id=d.id))
        return kpi

    async def publish(self, version_id: str, internal: bool = False):
        v = await self.db.get(KpiVersion, version_id)
        if not v:
            raise HTTPException(404, 'KPI version not found')
        if not internal:
            self._require(self.can_manage, 'Only KPI administrators can retry publication.')
        if v.status == 'PUBLISHED':
            return await self.detail(v.kpi_code, v.id) if not internal else None  # idempotent retry
        if v.status != 'APPROVED':
            raise HTTPException(409, 'Only an approved version can be published.')
        if v.effective_from and v.effective_from > today():
            raise HTTPException(409, f'Scheduled for {v.effective_from:%d %b %Y}; it cannot be published early.')
        ref = v.publication_ref or f'PUB-{v.kpi_code}-V{v.version_no}-{uuid.uuid4().hex[:6].upper()}'
        v.publication_ref = ref
        try:
            blocking = [i for i in await self.validate(v) if i['severity'] == 'ERROR' and i['field'] != 'effective_from']
            if blocking:
                raise ValueError('Revalidation failed: ' + '; '.join(i['message'] for i in blocking[:3]))
            impact = await self.impact(v.id, internal=True)
            if impact['blocking']:
                raise ValueError('Blocked by dependency: ' + '; '.join(impact['blocking']))
            for o in await self._versions(v.kpi_code):
                if o.id != v.id and o.status == 'PUBLISHED':
                    o.effective_to = v.effective_from - timedelta(days=1)
                    o.status = 'SUPERSEDED'
            v.status, v.published_at, v.publication_error = 'PUBLISHED', now(), None
            await self._sync_master(v)
            await self.db.flush()
            codes = [v.kpi_code]
            parent = v.parent_code
            while parent and parent not in codes and len(codes) < 10:
                codes.append(parent)
                pv = await self._versions(parent)
                parent = (self._current_published(pv) or (pv[-1] if pv else None))
                parent = parent.parent_code if parent else None
            stats = await Engine(self.db).apply(codes, run_ref=ref, from_period=v.effective_from.replace(day=1) if v.effective_from else None)
            self._audit(v.kpi_code, v.id, 'PUBLISHED', f'v{v.version_no} effective {v.effective_from} · {ref} · '
                        f'{stats["written"]} result(s) written, {stats["no_result"]} without result, {stats["skipped_locked"]} locked',
                        actor=self.me.full_name if not internal else f'{self.me.full_name} (auto)')
            self._notify(v.owner_id, f'KPI {v.kpi_code} v{v.version_no} published', f'{v.name} · effective {v.effective_from:%d %b %Y}', v.kpi_code)
            await self.db.commit()
        except Exception as exc:  # keep the approved version and expose an actionable status
            await self.db.rollback()
            v = await self.db.get(KpiVersion, version_id)
            v.publication_ref, v.publication_error = ref, str(exc)[:500]
            self._audit(v.kpi_code, v.id, 'PUBLICATION_FAILED', f'{ref}: {exc}')
            await self.db.commit()
        return await self.detail(v.kpi_code, v.id) if not internal else None

    async def publish_due(self):
        """Publish approved versions whose effective date has arrived and apply approved lifecycle changes."""
        due = (await self.db.scalars(select(KpiVersion).where(
            KpiVersion.status == 'APPROVED', KpiVersion.effective_from <= today(), KpiVersion.publication_error.is_(None)))).all()
        for v in due:
            await self.publish(v.id, internal=True)
        for v in (await self.db.scalars(select(KpiVersion).where(
                KpiVersion.lifecycle_status == 'APPROVED', KpiVersion.lifecycle_effective <= today(),
                KpiVersion.status == 'PUBLISHED'))).all():
            await self._apply_lifecycle(v)
        await self.db.commit()

    async def recalculate(self, code: str | None):
        self._require(self.can_manage, 'Only KPI administrators can recalculate.')
        stats = await Engine(self.db).apply([code] if code else None)
        self._audit(code, None, 'RECALCULATED', json.dumps(stats))
        await self.db.commit()
        return stats

    # ------------------------------------------------------------------ impact (US-KL-10)
    async def impact(self, version_id: str, internal: bool = False):
        v = await (self.db.get(KpiVersion, version_id) if internal else self._get(version_id))
        vs = await self._versions(v.kpi_code)
        pub = self._current_published([x for x in vs if x.id != v.id])
        changed = []
        if pub:
            for k, label, material in FIELDS:
                a, b = field_value(pub, k), field_value(v, k)
                if a != b:
                    changed.append({'field': k, 'label': label, 'from': a, 'to': b, 'significant': k in SIGNIFICANT})
        start = v.effective_from.replace(day=1) if v.effective_from else today().replace(day=1)
        kpi = await self.db.scalar(select(KPI).where(KPI.code == v.kpi_code))
        targets = []
        if kpi:
            targets = (await self.db.scalars(select(KPITarget).where(KPITarget.kpi_id == kpi.id, KPITarget.period_start >= start))).all()
        locked = {r.period_start for r in (await self.db.scalars(select(KpiPeriodLock))).all()}
        months = sorted({t.period_start for t in targets})
        emps = await self.emps()
        assignments = sorted({emps[t.employee_id].full_name for t in targets if t.employee_id in emps})
        children = sorted({c.kpi_code for c in (await self.db.scalars(select(KpiVersion).where(
            KpiVersion.parent_code == v.kpi_code, KpiVersion.status.in_(('PUBLISHED', 'APPROVED'))))).all()})
        blocking = []
        if v.effective_from and v.effective_from.replace(day=1) in locked:
            blocking.append(f'Effective date falls in locked cycle {v.effective_from:%b %Y}')
        if pub and any(c['field'] == 'unit' for c in changed) and children:
            blocking.append(f'Unit change breaks roll-up from child KPIs ({", ".join(children)}); revise them together')
        if v.parent_code:
            pv = await self._versions(v.parent_code)
            ppub = self._current_published(pv)
            if ppub and ppub.source_mode == 'ROLLUP' and ppub.unit and v.unit and ppub.unit != v.unit and ppub.vertical_aggregation in ('SUM', 'AVERAGE'):
                blocking.append(f'Unit {v.unit} differs from parent {v.parent_code} ({ppub.unit}) which sums its children')
        out = {
            'kpi_code': v.kpi_code, 'version_no': v.version_no, 'compared_to': pub.version_no if pub else None,
            'changed': changed, 'significant': any(c['significant'] for c in changed),
            'assignments': assignments, 'targets': len(targets),
            'active_cycles': [m.strftime('%Y-%m') for m in months if m not in locked],
            'locked_cycles': [m.strftime('%Y-%m') for m in months if m in locked],
            'children': children, 'parent': v.parent_code, 'blocking': blocking,
        }
        return out

    # ------------------------------------------------------------------ compare (US-KL-02)
    async def compare(self, code: str, a_id: str, b_id: str):
        a, b = await self._get(a_id), await self._get(b_id)
        if a.kpi_code != code or b.kpi_code != code:
            raise HTTPException(404, 'Version not found for this KPI')
        rows = []
        for k, label, _ in FIELDS:
            va, vb = field_value(a, k), field_value(b, k)
            if k == 'owner_id':
                va, vb = await self.ename(va), await self.ename(vb)
            rows.append({'field': k, 'label': label, 'a': va, 'b': vb, 'changed': va != vb})
        meta = lambda v: {'id': v.id, 'version_no': v.version_no, 'status': v.status, 'effective_from': _norm(v.effective_from),  # noqa: E731
                          'effective_to': _norm(v.effective_to)}
        return {'a': meta(a), 'b': meta(b), 'rows': rows}

    # ------------------------------------------------------------------ suspend / retire (US-KL-12)
    async def request_lifecycle(self, code: str, body: dict):
        self._require(self.can_manage, 'Only KPI administrators can request suspension or retirement.')
        await self._visible(code)
        pub = self._current_published(await self._versions(code))
        if not pub:
            raise HTTPException(409, 'Only a published KPI can be suspended or retired.')
        action = body.get('action')
        errors = {}
        if action not in ('SUSPEND', 'RETIRE'):
            errors['action'] = 'Choose Suspend or Retire.'
        reason = (body.get('reason') or '').strip()
        if not reason:
            errors['reason'] = 'A reason is required.'
        try:
            eff = date.fromisoformat(str(body.get('effective_date'))[:10])
        except ValueError:
            errors['effective_date'] = 'Propose an effective date.'
            eff = None
        reviewer = body.get('reviewer_id')
        if reviewer not in {e.id for e in await self._approvers()} or reviewer == self.me.id:
            errors['reviewer_id'] = 'Select an independent approver.'
        if errors:
            self._fail(errors)
        deps = await self.dependencies(code)
        if action == 'RETIRE' and deps['blocking']:
            raise HTTPException(409, {'message': 'Resolve blocking dependencies before retirement.',
                                      'errors': [{'field': 'dependencies', 'message': m} for m in deps['blocking']]})
        pub.lifecycle_action, pub.lifecycle_reason, pub.lifecycle_effective = action, reason, eff
        pub.lifecycle_status, pub.lifecycle_requested_by_id, pub.lifecycle_reviewer_id = 'PENDING', self.me.id, reviewer
        self._audit(code, pub.id, f'{action}_REQUESTED', f'{reason} · effective {eff}')
        self._notify(reviewer, f'{action.title()} request for KPI {code}', reason, code)
        await self.db.commit()
        return await self.detail(code, pub.id)

    async def dependencies(self, code: str):
        kpi = await self.db.scalar(select(KPI).where(KPI.code == code))
        active = 0
        if kpi:
            active = int(await self.db.scalar(select(func.count()).select_from(KPITarget).where(
                KPITarget.kpi_id == kpi.id, KPITarget.period_end >= today().replace(day=1))) or 0)
        children = sorted({c.kpi_code for c in (await self.db.scalars(select(KpiVersion).where(
            KpiVersion.parent_code == code, KpiVersion.status == 'PUBLISHED'))).all()})
        blocking = [f'Child KPI {c} still rolls up into this KPI' for c in children]
        return {'active_assignments': active, 'children': children, 'blocking': blocking}

    async def decide_lifecycle(self, version_id: str, approve: bool, remarks: str | None):
        v = await self._get(version_id)
        if v.lifecycle_status != 'PENDING':
            raise HTTPException(409, 'No pending suspension / retirement request.')
        if v.lifecycle_requested_by_id == self.me.id:
            self._audit(v.kpi_code, v.id, 'SELF_APPROVAL_BLOCKED', f'{v.lifecycle_action} by requester')
            await self.db.commit()
            raise HTTPException(403, 'Maker-checker: the requester cannot approve their own request.')
        self._require(self.can_approve and v.lifecycle_reviewer_id == self.me.id, 'Only the assigned approver can decide.')
        if not approve and not (remarks or '').strip():
            self._fail({'remarks': 'Remarks are required to reject.'})
        v.lifecycle_status = 'APPROVED' if approve else 'REJECTED'
        self._audit(v.kpi_code, v.id, f'{v.lifecycle_action}_{"APPROVED" if approve else "REJECTED"}', remarks)
        self._notify(v.lifecycle_requested_by_id, f'{v.lifecycle_action.title()} request for {v.kpi_code} {"approved" if approve else "rejected"}',
                     remarks or '', v.kpi_code)
        if approve and v.lifecycle_effective <= today():
            await self._apply_lifecycle(v)
        await self.db.commit()
        return await self.detail(v.kpi_code, v.id)

    async def _apply_lifecycle(self, v: KpiVersion):
        v.status = 'SUSPENDED' if v.lifecycle_action == 'SUSPEND' else 'RETIRED'
        v.effective_to = v.lifecycle_effective
        kpi = await self.db.scalar(select(KPI).where(KPI.code == v.kpi_code))
        if kpi:
            kpi.is_active = False  # no new / future use; history and references are preserved
        self._audit(v.kpi_code, v.id, v.status, f'Effective {v.lifecycle_effective}', actor='system')

    # ------------------------------------------------------------------ change requests (US-KL-13)
    async def create_change_request(self, code: str, body: dict):
        self._require(self.can_request or self.can_manage, 'You cannot raise KPI change requests.')
        await self._visible(code)
        vs = await self._versions(code)
        pub = self._current_published(vs) or (vs[-1] if vs else None)
        if not pub:
            raise HTTPException(404, 'KPI not found')
        errors = {}
        reason = (body.get('reason') or '').strip()
        if not reason:
            errors['reason'] = 'A reason is required.'
        period = (body.get('reporting_period') or '').strip()
        if not re.match(r'^\d{4}-\d{2}$', period):
            errors['reporting_period'] = 'Select the reporting period (YYYY-MM).'
        if errors:
            self._fail(errors)
        n = int(await self.db.scalar(select(func.count()).select_from(KpiChangeRequest)) or 0) + 1
        cr = KpiChangeRequest(code=f'KCR-{n:05d}', kpi_code=code, version_id=pub.id, reporting_period=period, reason=reason,
                              evidence=(body.get('evidence') or '').strip() or None, raised_by_id=self.me.id,
                              assigned_to_id=pub.owner_id)
        self.db.add(cr)
        self._audit(code, pub.id, 'CHANGE_REQUESTED', f'{cr.code} · {period} · {reason}')
        self._notify(pub.owner_id, f'Change request {cr.code} on {code}', f'{self.me.full_name}: {reason}', code)
        await self.db.commit()
        return await self.change_requests(code)

    async def change_requests(self, code: str | None = None):
        q = select(KpiChangeRequest).order_by(KpiChangeRequest.created_at.desc())
        if code:
            q = q.where(KpiChangeRequest.kpi_code == code)
        rows = (await self.db.scalars(q)).all()
        if not self.full_scope:
            rows = [r for r in rows if self.me.id in (r.raised_by_id, r.assigned_to_id)]
        vnos = {v.id: v.version_no for v in (await self.db.scalars(select(KpiVersion).where(
            KpiVersion.id.in_([r.version_id for r in rows if r.version_id])))).all()} if rows else {}
        return [{'id': r.id, 'code': r.code, 'kpi_code': r.kpi_code, 'version_no': vnos.get(r.version_id),
                 'reporting_period': r.reporting_period, 'reason': r.reason, 'evidence': r.evidence, 'status': r.status,
                 'raised_by': await self.ename(r.raised_by_id), 'assigned_to': await self.ename(r.assigned_to_id),
                 'resolution': r.resolution, 'created_at': _norm(r.created_at),
                 'can_resolve': self.can_manage or r.assigned_to_id == self.me.id} for r in rows]

    async def resolve_change_request(self, cr_id: str, body: dict):
        cr = await self.db.get(KpiChangeRequest, cr_id)
        if not cr:
            raise HTTPException(404, 'Change request not found')
        self._require(self.can_manage or cr.assigned_to_id == self.me.id, 'Only the KPI owner or an administrator can respond.')
        status = body.get('status')
        if status not in ('IN_REVIEW', 'RESOLVED', 'REJECTED'):
            self._fail({'status': 'Choose In review, Resolved or Rejected.'})
        resolution = (body.get('resolution') or '').strip()
        if status in ('RESOLVED', 'REJECTED') and not resolution:
            self._fail({'resolution': 'Add a resolution note.'})
        cr.status, cr.resolution = status, resolution or cr.resolution
        self._audit(cr.kpi_code, cr.version_id, f'CHANGE_REQUEST_{status}', f'{cr.code}: {resolution}')
        self._notify(cr.raised_by_id, f'{cr.code} on {cr.kpi_code}: {status.replace("_", " ").title()}', resolution, cr.kpi_code)
        await self.db.commit()
        return await self.change_requests(cr.kpi_code)

    # ------------------------------------------------------------------ period locks
    async def locks(self):
        return [{'period': r.period_start.strftime('%Y-%m'), 'locked_by': r.locked_by, 'at': _norm(r.created_at)}
                for r in (await self.db.scalars(select(KpiPeriodLock).order_by(KpiPeriodLock.period_start))).all()]

    async def set_lock(self, period: str, locked: bool):
        self._require(self.can_manage, 'Only KPI administrators can lock cycles.')
        p = parse_month(period)
        row = await self.db.scalar(select(KpiPeriodLock).where(KpiPeriodLock.period_start == p))
        if locked and not row:
            self.db.add(KpiPeriodLock(period_start=p, locked_by=self.me.full_name))
        elif not locked and row:
            await self.db.delete(row)
        self._audit(None, None, 'CYCLE_LOCKED' if locked else 'CYCLE_UNLOCKED', period)
        await self.db.commit()
        return await self.locks()

    # ------------------------------------------------------------------ export (US-KL-02)
    async def export(self, **filters) -> bytes:
        self._require(self.can_export, 'You do not have export rights.')
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        data = await self.list(page=1, page_size=100, **filters)
        rows = data['items']
        total = data['total']
        page = 2
        while len(rows) < total:
            rows += (await self.list(page=page, page_size=100, **filters))['items']
            page += 1
        wb = Workbook()
        ws = wb.active
        ws.title = 'KPI Library'
        headers = ['KPI Code', 'KPI Name', 'Version', 'Effective Date', 'Status', 'Category', 'Frequency', 'Unit', 'Owner']
        ws.append(headers)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color='0B3558'), PatternFill('solid', fgColor='BAE3F7')
        for r in rows:
            ws.append([r['kpi_code'], r['name'], r['published_version'] or r['latest_version'], r['effective_from'],
                       r['status_label'], r['category'], r['frequency'], r['unit'], r['owner_name']])
        for col, w in zip('ABCDEFGHI', (16, 40, 9, 14, 20, 14, 12, 8, 24)):
            ws.column_dimensions[col].width = w
        self._audit(None, None, 'EXPORTED', f'{len(rows)} KPI(s); filters: ' + json.dumps({k: v for k, v in filters.items() if v}))
        await self.db.commit()
        import io
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
