from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import Designation
from app.models.kpi_library import KpiCalcResult, KpiVersion
from app.management.installations import service as inst
from app.management.targets import service as tg
from app.db.session import get_db
from app.schemas.kpi import KPICreate, KPIOut, KPIMasterWithRolesOut, TargetCreate, AchievementCreate, DashboardItem, HierarchyNode
from app.management.kpi.service import KPIManagementService
from app.services.access_control import require, Principal, current_principal
from app.services.kpi_access import KpiAccess

router = APIRouter(prefix='/kpis', tags=['KPI Management'])


@router.get('', response_model=list[KPIMasterWithRolesOut])
async def list_all_kpis(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:read', 'KPI'))
):
    return await KPIManagementService(db).list_kpis_with_roles()


@router.get('/my-tree')
async def my_kpi_tree(
    period: str | None = None,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(current_principal),
):
    """The KPI tree of the signed-in user: the published KPIs in the KPI master that the KPI Access Master gives
    them (their designation's KPIs + KPIs shared with them - KPIs hidden from them). Admin and leadership see all.
    Figures are the KPI Library engine's results for the month (`period` = YYYY-MM, default this month): the user's
    own results, or every result for admin / leadership. No figures = the KPI has no calculated result yet."""
    acc = await KpiAccess(db).load()
    full = KpiAccess.is_full(p.roles, p.permissions)
    allowed = {k.code for k in acc.kpis.values()} if full else acc.codes_for(p.employee)
    kpis = [k for k in acc.kpis.values() if k.is_active and k.code in allowed and not k.parent_code]  # main KPIs only

    today = date.today()
    try:
        y, m = (int(x) for x in (period or f'{today:%Y-%m}').split('-')[:2])
        month = date(y, m, 1)
    except ValueError:
        raise HTTPException(422, 'period must be YYYY-MM')

    desig_names = {d.code: d.name for d in (await db.scalars(select(Designation))).all()}
    roles_of: dict[str, list[str]] = {}
    for code, ids in acc.by_designation.items():
        for i in ids:
            roles_of.setdefault(i, []).append(code)

    # current published version of each KPI (category, definition, formula as written)
    versions = {}
    for v in (await db.scalars(select(KpiVersion).where(KpiVersion.status == 'PUBLISHED',
                                                        KpiVersion.kpi_code.in_([k.code for k in kpis] or ['']))
                               .order_by(KpiVersion.version_no))).all():
        versions[v.kpi_code] = v

    q = select(KpiCalcResult.kpi_code, func.sum(KpiCalcResult.plan_value), func.sum(KpiCalcResult.actual_value),
               func.count()).where(KpiCalcResult.period_start == month, KpiCalcResult.status == 'OK',
                                   KpiCalcResult.kpi_code.in_([k.code for k in kpis] or ['']))
    if not full:
        q = q.where(KpiCalcResult.employee_id == p.employee.id)
    figs = {c: (pl, ac, n) for c, pl, ac, n in (await db.execute(q.group_by(KpiCalcResult.kpi_code))).all()}
    if full:
        # Installation KPIs: summing every owner's result would double count (CPM, CI, DI and SDI share installations)
        # and add up ratios, so admin / leadership see the company-wide figure from the WFM installations instead.
        rows = await inst.month_rows(db, month)
        if rows:
            fig = inst.figures(rows, sum(r[4] for r in await inst.wfm_counts(db, month)))
            for code, key in inst.KPI_FIGURE.items():
                figs[code] = (None, fig['meters_in_wfm' if code == inst.KPI_MI else key], 1)   # GEN_001 = installed

    set_by: dict[str, dict] = {}
    own_plan: dict[str, float] = {}
    if not full:
        # Target = what the manager gave (shown even before a result is calculated); plan = what the person entered.
        names = {e.id: e.full_name for e in acc.emps.values()}
        for (_, code), t in (await tg.targets_of(db, [p.employee.id], month)).items():
            if t.plan_value is not None and code in allowed:
                own_plan[code] = float(t.plan_value)
            if tg.is_individual(t) and code in allowed:
                _, ac, n = figs.get(code, (None, None, 0))
                figs[code] = (t.target_value, ac, n)
                set_by[code] = {'name': names.get(t.set_by_id), 'source': t.set_source,
                                'at': t.set_at.isoformat() if t.set_at else None}

    # KPI weightage the manager set for this person (kpi_person_weight), by KPI id; none = no weights set
    from app.services.scorecard import achievement_pct, person_weights
    my_w = (await person_weights(db, [p.employee.id])).get(p.employee.id, {})

    def parent_of(k):
        # nearest ancestor this person can see, so a KPI whose direct parent is hidden still hangs under its grandparent
        seen, c = {k.code}, k.parent_code
        while c and c not in seen:
            if c in allowed:
                return c
            seen.add(c)
            pid = acc.code_to_id.get(c)
            c = acc.kpis[pid].parent_code if pid in acc.kpis else None
        return None

    def f(x):
        return None if x is None else float(x)

    # Targets as the Plan module (My KPIs) reads them (targets/rules.py): none for GEN_002 / 003 / 005 / 006 / 007 / 009 ...,
    # the fixed value for GEN_004 / 010 / 011, else only the target a manager gave; GEN_003 is rated actual / plan.
    over: dict[str, tuple] = {}
    if not full:
        from app.management.targets import rules as R
        acts = await tg.actuals(db, [p.employee.id], month)   # the actual My KPIs shows
        rrows = [dict(kpi_code=c, target=f(figs.get(c, (None, None, 0))[0]), actual=acts.get((p.employee.id, c), f(figs.get(c, (None, None, 0))[1])),
                      plan=None, plan_source=None, remarks=None) for c in allowed if c in R.RULES]
        await R.apply(db, [], month, {p.employee.id: rrows})
        for rr in rrows:
            rule = R.RULES[rr['kpi_code']]
            ach = (rr.get('plan_achievement') if rr['kpi_code'] == 'GEN_003'
                   else rr.get('achievement') if rule['target'] == 'const' else 'calc')
            over[rr['kpi_code']] = (rr.get('target'), rr.get('actual'), ach)

    out = []
    for k in sorted(kpis, key=lambda k: k.code):
        v = versions.get(k.code)
        pl, ac, n = figs.get(k.code, (None, None, 0))
        pl, ac = f(pl), f(ac)
        perf = 'calc'
        if not full and k.code not in over and k.code not in set_by:
            pl = None   # no target given by a manager and none by the Plan rules: no target (not the engine's own figure)
        if k.code in over:
            pl, ac, perf = f(over[k.code][0]), f(over[k.code][1]), over[k.code][2]
        out.append({
            'code': k.code, 'name': k.name, 'definition': k.description, 'unit': k.unit,
            'category': v.category if v else None, 'frequency': k.frequency.value if k.frequency else None,
            'parent': parent_of(k), 'parent_code': k.parent_code, 'weight': my_w.get(k.id),
            'in_scorecard': bool(k.in_scorecard), 'polarity': k.polarity_type,
            'll': f(k.lower_limit), 'ul': f(k.upper_limit),
            'h_agg': k.horizontal_aggregation, 'v_agg': k.vertical_aggregation,
            'formula': (v.actual_formula if v else None), 'accountability': k.accountability,
            'roles': sorted(roles_of.get(k.id, [])),
            'plan': pl, 'actual': ac, 'results': n, 'target_set_by': set_by.get(k.code),
            'own_plan': own_plan.get(k.code),
            # the same achievement rule as the scorecards / My KPIs (polarity: lower-is-better KPIs, the KPI's own limits,
            # capped at its upper limit) - not a plain actual / target, which gave 25,67,475 % for Zero Gap
            'performance': (None if perf is None else round(perf, 1)) if perf != 'calc' else (
                (round(pct, 1) if (pct := achievement_pct(k, pl, ac)) is not None else None) if pl is not None and ac is not None else None),
        })
    return {
        'period': f'{month:%Y-%m}', 'scope': 'all' if full else 'mine',
        'viewer': {'name': p.employee.full_name, 'designation': p.employee.designation_code,
                   'designation_name': desig_names.get(p.employee.designation_code or '')},
        'role_names': desig_names, 'total_in_library': sum(1 for k in acc.kpis.values() if k.is_active),
        'kpis': out,
    }


@router.get('/designations/{designation_code}', response_model=list[KPIOut])
async def list_kpis_by_designation(
    designation_code: str,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:read', 'KPI'))
):
    return await KPIManagementService(db).kpis_by_designation(designation_code)


@router.post('', response_model=KPIOut)
async def create(
    body: KPICreate,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:manage', 'KPI'))
):
    return await KPIManagementService(db).create_kpi(body.model_dump(exclude={'designation_codes'}), body.designation_codes)


@router.post('/targets')
async def target(
    body: TargetCreate,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:assign', 'KPI'))
):
    o = await KPIManagementService(db).create_target(body.model_dump())
    return {'id': o.id}


@router.post('/achievements')
async def achievement(
    body: AchievementCreate,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:update', 'KPI'))
):
    o = await KPIManagementService(db).record_achievement(body.model_dump())
    return {'id': o.id}


@router.get('/hierarchy', response_model=list[HierarchyNode])
async def hierarchy_dashboard(
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI'))
):
    inc_sub = any(s.include_subordinates for s in p.scopes)
    from app.services.kpi_access import memo
    return await memo(('hier', p.employee.id, inc_sub), 120,
                      lambda: KPIManagementService(db).hierarchy_dashboard(p.employee, inc_sub, p.roles, p.permissions))


@router.get('/dashboard/{employee_id}', response_model=list[DashboardItem])
async def dashboard(
    employee_id: str,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI'))
):
    acc = await KpiAccess(db).load()
    full = KpiAccess.is_full(p.roles, p.permissions)
    if employee_id != p.employee.id and not full and not acc.can_view_person(p.employee, employee_id):
        raise HTTPException(403, 'Hierarchy scope denied')
    emp = acc.emps.get(employee_id)
    if not emp:
        raise HTTPException(404, 'Employee not found')
    codes = acc.codes_for(emp)
    return [r for r in await KPIManagementService(db).dashboard(employee_id) if r['kpi_code'] in codes]
