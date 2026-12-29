"""Targets and plans. Target = given by the manager (Team targets); Plan = entered by the person (My plan);
Achievement = the actual (e.g. meter installations completed).

GET  /targets/my?period=YYYY-MM                  the signed-in person's KPIs: target (who set it), own plan, actual
PUT  /targets/my-plan                             the signed-in person enters / changes / clears their own plan
GET  /targets/team?period=YYYY-MM[&manager_id=]  a manager's direct reports with each KPI's target and actual
GET  /targets/managers?q=                         (admin / leadership) people who have direct reports
PUT  /targets/team                                set / change / clear targets for direct reports
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.entities import Employee, KPITarget
from app.management.targets import service as tg
from app.models.kpi_library import KpiPeriodLock
from app.services.access_control import Principal, current_principal
from app.services.kpi_access import KpiAccess
from app.services.scorecard import person_weights
from app.services.periods import Periods, public as public_period

from app.management.targets import rules as kpi_rules
router = APIRouter(prefix='/targets', tags=['Team targets'])
NO_MANAGER = 'none'


def _has(p: Principal, *codes: str) -> bool:
    return any(c in p.permissions for c in codes) or '*' in p.permissions or KpiAccess.is_full(p.roles, p.permissions)


def can_read_team(p: Principal) -> None:
    """Team targets is a Module Access Master module: View = target:read (or target:set), Edit = target:set;
    admin / leadership always may."""
    if not _has(p, 'target:read', 'target:set'):
        raise HTTPException(403, 'You do not have access to Team targets.')


def can_set(p: Principal) -> None:
    if not _has(p, 'target:set'):
        raise HTTPException(403, 'You can view Team targets but not change them.')


def can_plan(p: Principal) -> bool:
    """My plan Edit (plan:enter); View is plan:read but GET /targets/my stays open to everyone (it also feeds My KPIs)."""
    return _has(p, 'plan:enter')


def parse_month(period: str | None) -> date:
    today = date.today()
    try:
        y, m = (int(x) for x in (period or f'{today:%Y-%m}').split('-')[:2])
        return date(y, m, 1)
    except ValueError:
        raise HTTPException(422, 'period must be YYYY-MM')


async def pick_period(db, period: str | None, period_type: str) -> tuple[date, dict]:
    """(first month, resolved period). MONTH keeps the old YYYY-MM `period`; other types take a period key
    (see app.services.periods). Targets and plans are entered per month; other periods are read-only views."""
    ptype = (period_type or 'MONTH').upper()
    if ptype == 'MONTH':
        month = parse_month(period)
        return month, await Periods(db).resolve('MONTH', f'{month:%Y-%m}')
    per = await Periods(db).resolve(ptype, period or None)
    return per['parts'][0]['month'], per


async def load(db) -> KpiAccess:
    return await KpiAccess(db).load()


def kpis_for(acc: KpiAccess, emp: Employee):
    codes = acc.codes_for(emp)
    return sorted([k for k in acc.kpis.values() if k.is_active and k.code in codes], key=lambda k: k.code)


def _agg(kpi, vals: list[tuple[float, float | None]], prorate: bool):
    """Combine monthly values over a period by the KPI's time aggregation. vals = [(share of month, value)].
    SUM (counts) adds the months, a part month by its share of working days; AVERAGE / ratio KPIs take the mean;
    FIRST / LAST the first / last month with a value."""
    have = [(s, v) for s, v in vals if v is not None]
    if not have:
        return None
    how = (kpi.horizontal_aggregation or 'SUM').upper()
    if how in ('AVERAGE', 'RATIO_OF_SUMS'):
        return sum(v for _, v in have) / len(have)
    if how == 'LAST':
        return have[-1][1]
    if how == 'FIRST':
        return have[0][1]
    return sum(v * (s if prorate else 1) for s, v in have)


async def _period_rows(db, acc: KpiAccess, people: list[Employee], period: dict, names, weights) -> list[dict]:
    """Rows for a period other than one month: targets / plans / actuals of its months combined (see _agg).
    Day and week: the month's target and plan spread over its working days; the actual comes from daily data,
    which exists for meter installation (WFM) only; other KPIs have monthly actuals and show none."""
    from app.management.installations.today import KPI_MI, areas_of, daily
    from app.services.scorecard import achievement_pct
    ids = [e.id for e in people]
    # A quarter / half / year still running counts the months up to this one ("to date"), so future targets
    # do not pull the achievement down.
    this_month = date.today().replace(day=1)
    parts = [p for p in period['parts'] if p['month'] <= this_month] or period['parts'][:1]
    partial = not period['whole_months']
    per_month = [(p, await tg.targets_of(db, ids, p['month']),
                  None if partial else await tg.actuals(db, ids, p['month'])) for p in parts]
    out = []
    for e in people:
        w = weights.get(e.id)
        mi_actual = None
        rows = []
        for k in kpis_for(acc, e):
            ts = [(p['share'], tm.get((e.id, k.code))) for p, tm, _ in per_month]
            target = _agg(k, [(s, tg.fl(t.target_value) if tg.is_individual(t) else None) for s, t in ts], True)
            # same plan rule as the month view (rules.apply): placeholder (DUMMY) plans are no plan, and GEN_001's plan
            # is only the uploaded installation plan
            # Plan = "My plan" only, as the month view (rules.apply): GEN_001's plan is the uploaded installation plan,
            # other KPIs the person's own plan; a placeholder (DUMMY) plan or a target is never a plan. A month
            # without a plan adds nothing, the same rule Today / Command centre / Performance use (today.period_block).
            plan = _agg(k, [(s, tg.fl(t.plan_value) if t is not None and t.plan_value is not None
                             and t.plan_source != 'DUMMY' and (k.code != KPI_MI or t.plan_source == 'UPLOAD') else None)
                            for s, t in ts], True)
            if k.code == KPI_MI and len(ts) > 1:
                # Quarter / half-year / year: a month without an uploaded plan is planned at its target (as the month view
                # shows it), so the plan covers the same months as the actual and the achievement is on the plan basis.
                plan = _agg(k, [(s, tg.fl(t.plan_value) if t is not None and t.plan_value is not None and t.plan_source == 'UPLOAD'
                                 else (tg.fl(t.target_value) if t is not None and tg.is_individual(t) else None)) for s, t in ts], True)
            if not partial:
                actual = _agg(k, [(1.0, am.get((e.id, k.code))) for _, _, am in per_month], False)
            elif k.code == KPI_MI:
                if mi_actual is None:
                    basis, owned = await areas_of(db, e, False)
                    mi_actual = float(sum((await daily(db, owned, period['start'], period['end'])).values())) if basis == 'seat' else None
                actual = mi_actual
            else:
                actual = None
            last = next((t for _, t in reversed(ts) if tg.is_individual(t)), None)
            pct = achievement_pct(k, target, actual) if target is not None and actual is not None else None
            ppct = achievement_pct(k, plan, actual) if plan is not None and actual is not None else None
            rows.append({'kpi_code': k.code, 'kpi_name': k.name, 'unit': k.unit, 'polarity': k.polarity_type,
                         'target': None if target is None else round(target, 2),
                         'plan': None if plan is None else round(plan, 2), 'actual': actual,
                         'achievement': None if pct is None else round(pct, 1),
                         'plan_achievement': None if ppct is None else round(ppct, 1),
                         'plan_source': None, 'plan_set_at': None, 'plan_remarks': None,
                         'set_by': names.get(last.set_by_id) if last else None,
                         'set_source': last.set_source if last else None, 'set_at': last.set_at if last else None,
                         'remarks': None, 'weight': w.get(k.id) if w else None,
                         'aggregation': (k.horizontal_aggregation or 'SUM').upper(),
                         'actual_note': 'Monthly data only' if partial and k.code != KPI_MI else None})
        out.append({**tg.employee_brief(e), 'kpis': rows, 'kpi_count': len(rows),
                    'targets_set': sum(r['target'] is not None for r in rows), 'weightage_set': bool(w)})
    return out


async def people_rows(db, acc: KpiAccess, people: list[Employee], month: date, period: dict | None = None,
                      extra_codes: tuple = ()) -> list[dict]:
    ids = [e.id for e in people]
    names = {e.id: e.full_name for e in acc.emps.values()}
    weights = await person_weights(db, ids)  # KPI weightage the manager set (Team KPI access)
    if period and period['type'] != 'MONTH':
        return await _period_rows(db, acc, people, period, names, weights)
    targets = await tg.targets_of(db, ids, month)
    actual = await tg.actuals(db, ids, month)
    out = []
    built = {}
    for e in people:
        w = weights.get(e.id)
        mine = kpis_for(acc, e)
        have = {k.code for k in mine}
        # extra_codes: the report's KPIs the person is not assigned (shown for reading only, flagged `extra`)
        more = [k for k in sorted(acc.kpis.values(), key=lambda k: k.code) if k.is_active and k.code in extra_codes and k.code not in have]
        built[e.id] = [{**tg.row(k, targets.get((e.id, k.code)), actual.get((e.id, k.code)), names),
                        'weight': w.get(k.id) if w else None, 'extra': k.code not in have} for k in mine + more]
    await kpi_rules.apply(db, people, month, built)   # per-KPI meaning of Target / Plan (no plan, constants, uploads)
    for e in people:
        rows = built[e.id]
        out.append({**tg.employee_brief(e), 'kpis': rows, 'kpi_count': len(rows),
                    'targets_set': sum(r['target'] is not None for r in rows),
                    'weightage_set': bool(w)})
    return out


async def _installer_days(db, emp_id: str, month: date) -> dict | None:
    """The figures behind GEN_009 (MI productivity) for the person and month, as the engine stored them."""
    import json
    from app.models.kpi_library import KpiCalcResult
    from app.management.installations.today import wdays
    from app.management.kpi_library.datasets import month_end
    res = await db.scalar(select(KpiCalcResult).where(
        KpiCalcResult.employee_id == emp_id, KpiCalcResult.period_start == month, KpiCalcResult.status == 'OK',
        KpiCalcResult.kpi_code.in_(('GEN_009', 'GEN_009A', 'GEN_001'))).order_by(KpiCalcResult.kpi_code.desc()))
    if res is None:
        return None
    ops = json.loads(res.operand_values or '{}')
    if not ops.get('installer_days'):
        return None
    inst, days, with_data = int(ops.get('installer_count') or 0), int(ops['installer_days']), int(ops.get('working_days') or 0)
    last = min(month_end(month), date.today())
    cal = wdays(month, last) if last >= month else 0   # Monday to Saturday up to today
    mi = float(ops.get('valid_mi') or 0)
    full = inst * with_data
    return {'installers': inst, 'installer_days': days, 'days_with_installs': with_data, 'calendar_days': cal,
            'full_attendance_days': full, 'absent_days': max(full - days, 0),
            'attendance_pct': round(days * 100 / full, 1) if full else None, 'mi': mi,
            'productivity': round(mi / days, 2) if days else None,
            'productivity_if_all_present': round(mi / full, 2) if full else None,
            'to': last.isoformat()}


@router.get('/my')
async def my_targets(period: str | None = None, period_type: str = 'MONTH', db: AsyncSession = Depends(get_db),
                     p: Principal = Depends(current_principal)):
    month, per = await pick_period(db, period, period_type)
    acc = await load(db)
    me = acc.emps.get(p.employee.id) or p.employee
    mgr = acc.emps.get(me.manager_id) if me.manager_id else None
    # My plan lists only the KPIs the person's designation (or a manager's grant) gives them in KPI Access Master.
    rows = (await people_rows(db, acc, [me], month, per))[0]
    locked = bool(await db.scalar(select(func.count()).select_from(KpiPeriodLock)
                                  .where(KpiPeriodLock.period_start == month)))
    return {'period': f'{month:%Y-%m}', 'period_info': public_period(per), 'manager': tg.employee_brief(mgr) if mgr else None,
            'locked': locked, 'can_edit': not locked and per['type'] == 'MONTH', 'can_plan': can_plan(p), **rows,
            'installer_days': await _installer_days(db, me.id, month) if per['type'] == 'MONTH' else None}


class PlanItem(BaseModel):
    kpi_code: str
    plan_value: float | None = None
    remarks: str | None = Field(None, max_length=500)


class PlanSave(BaseModel):
    period: str
    items: list[PlanItem] = Field(default_factory=list, max_length=200)


@router.put('/my-plan')
async def save_my_plan(body: PlanSave, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The signed-in person enters their own plan for each of their KPIs (against the target their manager gave)."""
    if not can_plan(p):
        raise HTTPException(403, 'You do not have access to My plan.')
    month = parse_month(body.period)
    if await db.scalar(select(func.count()).select_from(KpiPeriodLock).where(KpiPeriodLock.period_start == month)):
        raise HTTPException(409, f'{month:%B %Y} is locked; plans can no longer change.')
    acc = await load(db)
    me = acc.emps.get(p.employee.id) or p.employee
    mine = {k.code: k for k in kpis_for(acc, me)}
    errors, saved = {}, 0
    for i, it in enumerate(body.items):
        kpi = mine.get(it.kpi_code)
        if not kpi:
            errors[f'items.{i}'] = f'{it.kpi_code} is not one of your KPIs.'
        elif it.plan_value is not None and it.plan_value < 0:
            errors[f'items.{i}'] = 'Plan cannot be negative.'
        else:
            await tg.set_plan(db, kpi, me.id, month, it.plan_value, 'USER', it.remarks)
            saved += 1
    if errors:
        await db.rollback()
        raise HTTPException(422, {'message': 'Some plans could not be saved.', 'errors': errors})
    await db.commit()
    return {'saved': saved}


@router.get('/managers')
async def managers(q: str = '', db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    if not KpiAccess.is_full(p.roles, p.permissions):
        raise HTTPException(403, 'Only admin and leadership can pick another manager.')
    acc = await load(db)
    ql = q.strip().lower()
    out = []
    for mid, kids in acc.children.items():
        m = acc.emps.get(mid) if mid else None
        if not m or not m.is_active:
            continue
        if ql and ql not in f'{m.full_name} {m.employee_code} {m.designation_code or ""}'.lower():
            continue
        out.append({**tg.employee_brief(m), 'reports': len(kids)})
    out.sort(key=lambda x: (-x['reports'], x['name']))
    return out[:50]


@router.get('/team')
async def team(period: str | None = None, manager_id: str | None = None, period_type: str = 'MONTH',
               db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can_read_team(p)
    writable = _has(p, 'target:set')
    month, per = await pick_period(db, period, period_type)
    acc = await load(db)
    full = KpiAccess.is_full(p.roles, p.permissions)
    mid = manager_id or p.employee.id
    if mid != p.employee.id and not full:
        raise HTTPException(403, 'You can only set targets for your own team.')
    if mid == NO_MANAGER:  # people with no reporting manager: their targets come from admin / leadership
        mgr_brief = {'id': NO_MANAGER, 'name': 'No reporting manager (set by admin)', 'employee_code': '',
                     'designation': None, 'project': None}
        ids = [e.id for e in acc.emps.values() if e.is_active and e.id != p.employee.id
               and (not e.manager_id or e.manager_id not in acc.emps or not acc.emps[e.manager_id].is_active)]
    else:
        mgr = acc.emps.get(mid)
        if not mgr:
            raise HTTPException(404, 'Manager not found')
        mgr_brief = tg.employee_brief(mgr)
        ids = acc.children.get(mid, [])
    people = sorted([acc.emps[i] for i in ids if i in acc.emps], key=lambda e: (e.designation_code or '', e.full_name))
    people = [e for e in people if kpis_for(acc, e)] + [e for e in people if not kpis_for(acc, e)]
    locked = bool(await db.scalar(select(func.count()).select_from(KpiPeriodLock)
                                  .where(KpiPeriodLock.period_start == month)))
    return {'period': f'{month:%Y-%m}', 'period_info': public_period(per), 'manager': mgr_brief,
            'can_edit': writable and not locked and per['type'] == 'MONTH', 'read_only': not writable,
            'can_pick_manager': full,
            'locked': locked, 'people': await people_rows(db, acc, people, month, per)}


class TargetItem(BaseModel):
    employee_id: str
    kpi_code: str
    target_value: float | None = None
    remarks: str | None = Field(None, max_length=500)


class TargetSave(BaseModel):
    period: str
    manager_id: str | None = None
    items: list[TargetItem] = Field(default_factory=list, max_length=2000)


@router.put('/team')
async def save_team(body: TargetSave, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can_set(p)
    month = parse_month(body.period)
    if await db.scalar(select(func.count()).select_from(KpiPeriodLock).where(KpiPeriodLock.period_start == month)):
        raise HTTPException(409, f'{month:%B %Y} is locked; targets can no longer change.')
    acc = await load(db)
    full = KpiAccess.is_full(p.roles, p.permissions)
    errors = {}
    saved = 0
    for i, it in enumerate(body.items):
        emp = acc.emps.get(it.employee_id)
        if not emp:
            errors[f'items.{i}'] = 'Employee not found.'
            continue
        if emp.id == p.employee.id:
            errors[f'items.{i}'] = 'You cannot set your own target.'
            continue
        if emp.manager_id != p.employee.id and not full:
            errors[f'items.{i}'] = f'{emp.full_name} does not report to you.'
            continue
        kpi = next((k for k in kpis_for(acc, emp) if k.code == it.kpi_code), None) if it.kpi_code else None
        if not kpi:
            errors[f'items.{i}'] = f'{it.kpi_code} is not one of {emp.full_name}\'s KPIs.'
            continue
        if it.target_value is not None and it.target_value < 0:
            errors[f'items.{i}'] = 'Target cannot be negative.'
            continue
        source = 'MANAGER' if emp.manager_id == p.employee.id else 'ADMIN'
        await tg.set_target(db, kpi, emp.id, month, it.target_value, p.employee.id, source, it.remarks)
        saved += 1
    if errors:
        await db.rollback()
        raise HTTPException(422, {'message': 'Some targets could not be saved.', 'errors': errors})
    await db.commit()
    from app.api.v1.endpoints.dk import clear_answers   # Plan and target setting and the scorecards read these targets
    clear_answers()
    return {'saved': saved}


# ---------------------------------------------------------------- project summary (My KPIs > Summary)
SUMMARY_TYPES = ('DAY', 'WEEK', 'MONTH', 'QUARTER', 'HALF', 'YEAR')


@router.get('/summary')
async def summary(project: str = 'ALL', types: str = 'MONTH', on: str | None = None,
                  db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """KPI-wise Plan / Actual / % Ach of one project (or all of the viewer's projects) for up to four period types,
    each period being the one that contains the chosen date. EH / admin see every project (read from the project's
    CPM); a CPM sees the projects he owns; anyone else sees their own figures."""
    from app.models.meter_installation import InstallAreaOwner
    from app.models.kpi_library import KpiVersion
    from app.services.scorecard import _score
    acc = await load(db)
    me = acc.emps.get(p.employee.id) or p.employee
    full = KpiAccess.is_full(p.roles, p.permissions) or (me.designation_code or '') == 'EH'
    admin_all = KpiAccess.is_full(p.roles, p.permissions)
    my_codes = acc.codes_for(me)
    owners = (await db.scalars(select(InstallAreaOwner))).all() if full else \
        (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id == me.id))).all()
    tenders = sorted({o.tender_no for o in owners}, key=lambda t: (len(t), t))
    projects = [{'id': 'ALL', 'label': 'All my projects' if not full else 'All projects'}] + [{'id': t, 'label': f'TN-{t}'} for t in tenders]
    if project != 'ALL' and project not in tenders:
        raise HTTPException(403, 'You do not have this project.')
    try:
        day = date.fromisoformat(on) if on else date.today()
    except ValueError:
        raise HTTPException(422, 'on must be YYYY-MM-DD')
    tlist = [t for t in dict.fromkeys(x.strip().upper() for x in types.split(',')) if t in SUMMARY_TYPES][:4] or ['MONTH']

    person, note = me, None
    if project != 'ALL' and full:
        pool = [o for o in owners if o.tender_no == project and o.level == 'PROJECT']
        cands = sorted((acc.emps[o.employee_id] for o in pool if o.employee_id in acc.emps),
                       key=lambda e: 0 if (e.designation_code or '') == 'CPM' else 1)
        if cands:
            person = cands[0]
        else:
            note = f'TN-{project} has no project owner (CPM) yet, so there are no project figures.'
            person = None
    freq = {v.kpi_code: v.frequency for v in (await db.scalars(select(KpiVersion).where(KpiVersion.status == 'PUBLISHED'))).all()}

    cols, per_type = [], {}
    kpis: dict[str, dict] = {}
    for t in tlist:
        per = await Periods(db).resolve(t, None, on=day)
        cols.append({'type': t, 'label': per['label'], 'start': per['start'].isoformat(), 'end': per['end'].isoformat(),
                     'working_days': per['working_days']})
        if person is None:
            continue
        month = per['parts'][0]['month']
        rows = (await people_rows(db, acc, [person], month, per, extra_codes=kpi_rules.REPORT_CODES))[0]['kpis']
        if not admin_all:   # only the KPIs the viewer's designation (or a grant) gives them in KPI Access Master
            rows = [r for r in rows if r['kpi_code'] in my_codes]
        scored = []
        for r in rows:
            plan = r.get('plan') if r.get('plan') is not None else r.get('target')
            ach = r.get('achievement') if r.get('achievement') is not None else r.get('plan_achievement')
            if r['kpi_code'] == 'GEN_001' and r.get('plan') and r.get('actual') is not None:
                ach = round(r['actual'] * 100.0 / r['plan'], 1)   # meter installation: actual against the PLAN shown beside it (not capped)
            k = kpis.setdefault(r['kpi_code'], {'code': r['kpi_code'], 'name': r['kpi_name'], 'unit': r.get('unit'),
                                                'frequency': freq.get(r['kpi_code']), 'weight': r.get('weight'), 'cells': {}})
            k['cells'][t] = {'plan': plan, 'actual': r.get('actual'), 'ach': ach}
            k['target_id'] = k.get('target_id') or r.get('target_id')   # for the B2B (Better than Before) chart
            scored.append({'scored': ach is not None, 'achievement_pct': ach or 0, 'weight': r.get('weight') if not r.get('extra') else None})
        per_type[t] = _score(scored)
    # B2B needs one kpi_target row of the person per KPI (any month: the chart shows the KPI's month-by-month history);
    # rows of a non-month period carry none, so take the person's latest target row of that KPI.
    missing = [c for c, k in kpis.items() if not k.get('target_id')]
    if person is not None and missing:
        kid = {k.id: k.code for k in acc.kpis.values() if k.code in missing}
        for tid, kpi_id in (await db.execute(select(KPITarget.id, KPITarget.kpi_id).where(
                KPITarget.employee_id == person.id, KPITarget.kpi_id.in_(list(kid)))
                .order_by(KPITarget.period_start))).all():
            kpis[kid[kpi_id]]['target_id'] = tid
    order = {c: i for i, c in enumerate(kpi_rules.REPORT_CODES)}
    return {'projects': projects, 'project': project, 'person': tg.employee_brief(person) if person else None, 'note': note,
            'on': day.isoformat(), 'columns': cols, 'overall': per_type,
            'kpis': sorted(kpis.values(), key=lambda k: (order.get(k['code'], 99), k['code']))}

