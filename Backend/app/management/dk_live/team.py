"""My team, Month end and Action tracker extras of the DK pages, from this database only.

Names built here (GET /api/v1/dk/<name>):
  team[/<period>]      the person's own level and the seats one level below for Today / WTD / MTD (default) / QTD /
                       YTD (period stepper: team/<period>/at-YYYY-MM-DD); figures as the Today page (T.scoreboard)
  people               the area owners in the person's scope, from the employee master, with their month plan/actual
  close-status         month close: KPI cycle locks (kl_period_lock + kl_audit) and checks on real data
  figures              KPI engine results (kl_calc_result) of the month, per KPI category, for people in scope
  figures-outstanding  the KPI results of the month that the engine could not produce (NO_RESULT / ERROR)
  work, actions        Action Tracker tasks (action_task) of the person, and of the people in scope

Not built (no table holds the data, so the pages say "not connected"): money, money-history/*, scoring (no score
bands or KPI weights are stored), hindrances* (red_item is empty and has no meters/area link), wall, points, quests,
recognition, practices.

Rules: actual = installed meters (every WFM row, wfm_mi_day_area.rows) in the person's areas; plan = the person's
GEN_001 target for the month (kpi_target). The month is the month of the newest day with installations in scope.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select

from app.management.dk_live import route
from app.management.dk_live.ctx import (
    LEVEL_RANK, LEVEL_WORD, Ctx, area_names, daily, empty, latest_day, owners_in_scope, projects)
from app.management.installations.today import wdays, working
from app.management.kpi_library.datasets import month_end, month_start
from app.models.action_tracker import ActionFunction, ActionTask, ActionTaskPerson
from app.models.entities import KPI, Designation, Employee, KPITarget
from app.models.kpi_library import KpiCalcResult, KpiLibraryAudit, KpiPeriodLock, KpiVersion
from app.models.location import LocationMaster
from app.services.installed import KPI_MI, installed_of, rescaled
from app.models.meter_installation import InstallAreaOwner, MeterInstallInstallerDay as D
from app.models.meter_sources import WfmDayArea as W  # every WFM row per day and area

ROLE_RANK = {'EH': 0, 'CPM': 1, 'CI': 2, 'DI': 3, 'SDI': 4}
ROLE_ORDER = ['EH', 'CPM', 'CI', 'DI', 'SDI']
CHILD_OF = {'PROJECT': 'CIRCLE', 'CIRCLE': 'DIVISION', 'DIVISION': 'SUBDIVISION'}
COL = {'CIRCLE': 'circle_code', 'DIVISION': 'division_code', 'SUBDIVISION': 'subdivision_code'}
OPEN_TASK = ('TODO', 'IN_PROGRESS', 'SUBMITTED')
CLOSED_TASK = ('COMPLETED', 'CANCELLED')
NOT_RECORDED = 'Not recorded in the system'
NOLOCK = 'WITH (NOLOCK)'  # read-only dashboards: never wait on (or deadlock with) writers


# ---------------------------------------------------------------------------------------------- shared helpers
def _ym(d: date | None) -> str | None:
    return f'{d:%Y-%m}' if d else None


def _rank(code: str | None) -> int:
    return ROLE_RANK.get((code or '').upper(), 9)


def _pct(actual, plan):
    return round(actual / plan * 100, 1) if plan else None


def _r1(v):
    return None if v is None else round(v, 1)


async def _stored(ctx: Ctx, name: str) -> dict:
    """The page's payload kept in dk_page_data (samples / uploads) for the person's project, for the sections that
    have no real table; {} when there is none."""
    try:
        from app.management.dk_live.store import stored_with_source
    except ImportError:
        return {}
    try:
        v, src = await stored_with_source(ctx, name)
    except Exception:  # the store is optional: a missing table must not break the live answer
        return {}
    if not isinstance(v, dict):
        return {}
    getattr(ctx, '__dict__', {}).setdefault('_dk_sources', {})[name] = src
    return v


def _src_word(ctx: Ctx, name: str) -> str:
    """'sample' or 'uploaded', for the message of a section filled from stored page data."""
    src = getattr(ctx, '_dk_sources', {}).get(name)
    return 'sample' if src == 'SAMPLE' else 'uploaded'


async def _asof(ctx: Ctx) -> date:
    return await latest_day(ctx) or ctx.today


async def _people(ctx: Ctx) -> list[tuple[Employee, list]]:
    """Area owners in scope, one entry per person with their owned areas. Seat holders see themselves and the
    people at their level or below (a CPM does not see the head above him); 'all' sees everyone.
    Kept on the ctx for the rest of the request."""
    cached = getattr(ctx, '_dk_team_people', None)
    if cached is not None:
        return cached
    rows = await owners_in_scope(ctx)
    me_rank = _rank(ctx.emp.designation_code) if ctx.basis == 'seat' else -1
    by: dict[str, tuple[Employee, list]] = {}
    for o, e in rows:
        if e.id != ctx.emp.id and _rank(e.designation_code) < me_rank:
            continue
        by.setdefault(e.id, (e, []))[1].append(o)
    if ctx.basis == 'seat' and ctx.emp.id not in by:
        by[ctx.emp.id] = (ctx.emp, list(ctx.owned))
    out = sorted(by.values(), key=lambda x: (_rank(x[0].designation_code), x[0].full_name or ''))
    ctx._dk_team_people = out
    return out


async def _line_scope(ctx: Ctx) -> set | None:
    """The viewer and everyone below them in the reporting line (Employee.manager_id) - what the Org Chart shows.
    None for 'all' (admin): no restriction."""
    if ctx.basis != 'seat':
        return None
    emps = {e.id: e for e in (await ctx.db.scalars(select(Employee).where(Employee.is_active == True))).all()}  # noqa: E712
    kids = defaultdict(list)
    for e in emps.values():
        if e.manager_id in emps:
            kids[e.manager_id].append(e.id)
    scope, stack = set(), [ctx.emp.id]
    while stack:
        i = stack.pop()
        if i in scope:
            continue
        scope.add(i)
        stack.extend(kids.get(i, []))
    return scope


async def _role_seats(ctx: Ctx, role: str, people: list) -> list[tuple[Employee, list]]:
    """Every seat of a role in the viewer's reporting line (as the Org Chart shows it; everyone, for 'all'): the people
    of the role who own areas in the viewer's scope, plus those with no area owner row yet - so a CI or SDI with no
    area row is still on the Team scorecard (with no area shown). Someone who owns an area in the viewer's scope but
    does not report to the viewer is not listed."""
    scope = await _line_scope(ctx)
    seats = [(e, o) for e, o in people if (e.designation_code or '').upper() == role and (scope is None or e.id in scope)]
    have = {e.id for e, _ in seats}
    emps = {e.id: e for e in (await ctx.db.scalars(select(Employee).where(Employee.is_active == True))).all()}  # noqa: E712
    for i in (set(emps) if scope is None else scope):
        e = emps.get(i)
        if e and e.id not in have and (e.designation_code or '').upper() == role:
            seats.append((e, []))
    return sorted(seats, key=lambda x: x[0].full_name or '')


async def _groups(ctx: Ctx, lo: date, hi: date) -> list[tuple]:
    """Installed meters (every WFM row) per (tender, circle, division, subdivision) between two days, in the person's areas."""
    q = select(W.tender_no, W.circle_code, W.division_code, W.subdivision_code, func.sum(W.rows)).where(
        W.work_date >= lo, W.work_date <= hi).group_by(W.tender_no, W.circle_code, W.division_code, W.subdivision_code).with_hint(W, NOLOCK, 'mssql')
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    return [(t, c or '', dv or '', s or '', int(n or 0)) for t, c, dv, s, n in (await ctx.db.execute(q)).all()]


def _inside(level: str, tender: str, code: str, g: tuple) -> bool:
    if g[0] != tender:
        return False
    if level == 'PROJECT':
        return True
    return g[{'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}[level]] == code


def _sum_areas(areas: list[tuple[str, str, str]], groups: list[tuple]) -> int:
    """Installations in a set of (level, tender, code) areas, each group counted once."""
    return sum(g[4] for g in groups if any(_inside(lv, t, c, g) for lv, t, c in areas))


async def _targets(ctx: Ctx, emp_ids: list[str], m0: date) -> dict[str, float]:
    """GEN_001 (installation) target of each person for the month."""
    kpi = await ctx.db.scalar(select(KPI.id).where(KPI.code == 'GEN_001'))
    if not kpi or not emp_ids:
        return {}
    out = {}
    for i in range(0, len(emp_ids), 500):
        part = emp_ids[i:i + 500]
        rows = (await ctx.db.execute(select(KPITarget.employee_id, KPITarget.target_value).where(
            KPITarget.kpi_id == kpi, KPITarget.employee_id.in_(part), KPITarget.period_start >= m0,
            KPITarget.period_start <= month_end(m0), KPITarget.target_value.is_not(None)).with_hint(KPITarget, NOLOCK, 'mssql'))).all()
        for eid, v in rows:
            if v is not None and float(v) > 0:
                out[eid] = out.get(eid, 0.0) + float(v)
    return out


async def _reports(ctx: Ctx, codes: list[str]) -> dict[str, int]:
    """Active employees whose reporting manager (employee code) is each of these people."""
    out = {}
    for i in range(0, len(codes), 500):
        part = [c for c in codes[i:i + 500] if c]
        if not part:
            continue
        rows = (await ctx.db.execute(select(Employee.reporting_manager_id, func.count()).where(
            Employee.reporting_manager_id.in_(part), Employee.is_active == True).group_by(
            Employee.reporting_manager_id))).all()
        out.update({c: int(n) for c, n in rows})
    return out


async def _titles(ctx: Ctx) -> dict[str, str]:
    rows = (await ctx.db.execute(select(Designation.code, Designation.title, Designation.name))).all()
    return {c: (t or n or c) for c, t, n in rows}


async def _loc(ctx: Ctx):
    """Location master codes of the person's projects: [(tender, circle, division, subdivision)]."""
    if not ctx.tenders:
        return []
    return [tuple(x or '' for x in r) for r in (await ctx.db.execute(select(
        LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.division_code,
        LocationMaster.subdivision_code).where(LocationMaster.tender_no.in_(ctx.tenders)).distinct())).all()]


def _pace(actual: int, plan, m0: date, upto: date) -> tuple[dict, dict]:
    m1 = month_end(m0)
    done = wdays(m0, upto)
    left = wdays(upto + timedelta(days=1), m1)
    cur = {'perDay': _r1(actual / done) if done else None, 'days': done}
    if plan is None:
        req = {'perDay': None, 'daysLeft': left}
    else:
        req = {'perDay': _r1(max(plan - actual, 0) / left) if left else None, 'daysLeft': left}
    return cur, req


def _scope_name(ctx: Ctx, projs: list[dict], names: dict) -> str:
    if ctx.basis == 'all':
        return 'All projects'
    tops = [o for o in ctx.owned if o.level == ctx.top_level]
    if ctx.top_level == 'PROJECT':
        by = {p['tender_no']: p for p in projs}
        if len(tops) == 1:
            p = by.get(tops[0].tender_no, {})
            return f"{p.get('code') or 'TN-' + tops[0].tender_no}{' ' + p['name'] if p.get('name') else ''}"
        return f'{len(tops)} projects'
    first = tops[0]
    nm = names.get((first.tender_no, first.level, first.area_code)) or first.area_name or first.area_code
    return nm + (f' and {len(tops) - 1} more' if len(tops) > 1 else '')


# ---------------------------------------------------------------------------------------------- team
async def _day_groups(ctx: Ctx, lo: date, hi: date) -> list[tuple]:
    """Installed meters (every WFM row) per (tender, circle, division, subdivision, day) between two days, in the person's areas."""
    q = select(W.tender_no, W.circle_code, W.division_code, W.subdivision_code, W.work_date, func.sum(W.rows)).where(
        W.work_date >= lo, W.work_date <= hi).group_by(
        W.tender_no, W.circle_code, W.division_code, W.subdivision_code, W.work_date).with_hint(W, NOLOCK, 'mssql')
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    return [(t, c or '', dv or '', s or '', d, int(n or 0)) for t, c, dv, s, d, n in (await ctx.db.execute(q)).all() if d]


def _days_of(owned, rows) -> dict:
    """{day: installed meters} in a person's owned areas (every area they own, each row counted once), as the Today
    page reads them (T.daily over T.where_areas)."""
    out: dict = defaultdict(int)
    for r in rows:
        if any(_inside(o.level, o.tender_no, o.area_code, r) for o in owned):
            out[r[4]] += r[5]
    return dict(out)


async def _plans_targets(ctx: Ctx, people: list[tuple[Employee, list]]) -> dict[str, tuple[dict, dict]]:
    """{employee id: ({month: GEN_001 plan}, {month: GEN_001 target})} exactly as the Today page reads a person
    (T.month_plans): the plan = their own uploaded plan only (never the target); own targets but no uploaded plan =
    no plan; no row of their own at all = the roll-up of the owners below them (T.month_plans). The target apart."""
    from app.management.installations import today as T
    kpi = await ctx.db.scalar(select(KPI.id).where(KPI.code == T.KPI_MI))
    ids = [e.id for e, _ in people]
    plans: dict = defaultdict(lambda: defaultdict(float))
    targets: dict = defaultdict(lambda: defaultdict(float))
    if kpi:
        for i in range(0, len(ids), 500):
            rows = (await ctx.db.execute(select(
                KPITarget.employee_id, KPITarget.period_start, KPITarget.target_value, KPITarget.plan_value,
                KPITarget.plan_source).where(KPITarget.kpi_id == kpi, KPITarget.employee_id.in_(ids[i:i + 500]))
                .with_hint(KPITarget, NOLOCK, 'mssql'))).all()
            for eid, m, tv, pv, ps in rows:
                pl = T.plan_value_of(tv, pv, ps)
                if pl is not None:
                    plans[eid][month_start(m)] += pl
                if tv is not None and float(tv) > 0:
                    targets[eid][month_start(m)] += float(tv)
    out = {}
    for e, owned in people:
        p, t = dict(plans.get(e.id) or {}), dict(targets.get(e.id) or {})
        if (e.designation_code or '').upper() == 'EH' or (not p and not t and owned):   # State Head / nothing of their own: the roll-up below, as the Today page
            p, _ = await T.month_plans(ctx.db, e, 'seat', owned)
            t, _ = await T.month_plans(ctx.db, e, 'seat', owned, which='target')
        out[e.id] = (p, t)
    return out


def _figures(period: str, day: date, days: dict, plans: dict, targets: dict) -> dict:
    """A person's figures for the period read to `day` (today, or the day picked with the period stepper), the way
    the Today page's scoreboard works them out (T.scoreboard): plan = the uploaded GEN_001 plan only, target apart;
    Today = the day's share of the month plan / target; WTD / MTD / QTD / YTD = T.period_block. The pace (current /
    required per day) is the month's for Today and WTD (staying on the plan once it is met), else the period's."""
    from app.management.installations import today as T
    days = {d: v for d, v in days.items() if d <= day}
    month_rates = T.period_block('month', day, days, plans, targets, reading_day=day, plan_met_to_target=False)
    if period == 'today':
        ppd = T.plan_per_day(plans, day) if T.working(day) else None
        tpd = T.plan_per_day(targets, day) if T.working(day) and targets else None
        plan, target = (round(ppd) if ppd else None), (round(tpd) if tpd else None)
        done = days.get(day, 0)
        blk = {'id': 'today', 'label': 'Today', 'from': day.isoformat(), 'to': day.isoformat(), 'end': day.isoformat(),
               'plan': plan, 'actual': done, 'reported': day in days, 'gap': (plan - done) if plan else None,
               'pct': round(done * 100 / plan, 1) if plan else None, 'target': target,
               'targetPct': round(done * 100 / target, 1) if target else None,
               'targetGap': None if target is None else target - done}
        rates = month_rates
    else:
        blk = T.period_block(period, day, days, plans, targets, reading_day=day, plan_met_to_target=period != 'week')
        rates = month_rates if period == 'week' else blk
    blk = dict(blk)
    blk['current'], blk['required'] = rates.get('current'), rates.get('required')
    blk['ratesOf'] = 'month' if rates is month_rates else period
    return blk


def _fig_fields(f: dict) -> dict:
    cur, req = f.get('current') or {}, f.get('required') or {}
    return {'plan': f.get('plan'), 'actual': f.get('actual'), 'gap': f.get('gap'), 'pct': f.get('pct'),
            'target': f.get('target'), 'targetPct': f.get('targetPct'), 'targetGap': f.get('targetGap'),
            'planPeriod': f.get('planPeriod'), 'targetPeriod': f.get('targetPeriod'), 'basis': f.get('basis'),
            'installs': f.get('actual'), 'good': None, 'reported': f.get('reported'),
            'current': {'perDay': cur.get('perDay'), 'days': cur.get('days')},
            'required': {'perDay': req.get('perDay'), 'daysLeft': req.get('daysLeft'), 'basis': req.get('basis'),
                         'note': req.get('note'), 'met': req.get('met')} if req else {'perDay': None, 'daysLeft': None},
            'ratesOf': f.get('ratesOf')}


@route(r'team(?:/(?P<period>today|week|month|quarter|year))?')
async def team(ctx: Ctx, period: str | None = None):
    """My team > Team performance for a period (Today / WTD / MTD / QTD / YTD) read to today, or to the day picked
    with the period stepper (`team/<period>/at-YYYY-MM-DD`, dk.py sets ctx.today). Each person's plan, actual, target
    and % are those the Today page shows when that person opens it for the same period and day (T.scoreboard)."""
    from app.management.installations import today as T
    from app.services import workdays
    period = period or 'month'
    day = ctx.today
    lo_p, hi_p, plabel = T.range_of(period, day)
    shape = dict(period=period, periodLabel=plabel, date=day.isoformat(), month=_ym(day), months=[_ym(day)],
                 path=[], node={}, childLabel='Teams', children=[])
    if ctx.none:
        return empty(ctx, **shape)
    lo = min(lo_p, month_start(day))
    rows = await _day_groups(ctx, lo, day)
    people = await _people(ctx)
    titles = await _titles(ctx)
    projs = await projects(ctx)
    names = await area_names(ctx)
    pname = {p['tender_no']: f"{p['code']}{' ' + p['name'] if p.get('name') else ''}" for p in projs}
    me_rank = _rank(ctx.emp.designation_code) if ctx.basis == 'seat' else -1

    # which level is below me: projects for an admin / EH, else the next area level under my top level that has
    # seat holders (a project may skip divisions); with no holder anywhere, the next level with its empty seats
    if ctx.basis == 'all' or (ctx.top_level == 'PROJECT' and me_rank < ROLE_RANK['CPM']):
        levels = ['PROJECT']
    else:
        levels, lv = [], CHILD_OF.get(ctx.top_level)
        while lv:
            levels.append(lv)
            lv = CHILD_OF.get(lv)
    loc = await _loc(ctx) if levels and levels[0] != 'PROJECT' else []
    idx = {'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}

    def areas_at(level):
        if level == 'PROJECT':
            return [(t, '') for t in ctx.tenders]
        out, seen = [], set()
        for r in loc:
            code = r[idx[level]]
            if not code or (r[0], code) in seen:
                continue
            for a in ctx.owned:
                if a.level == ctx.top_level and a.tender_no == r[0] and (
                        a.level == 'PROJECT' or r[idx[a.level]] == a.area_code):
                    seen.add((r[0], code))
                    out.append((r[0], code))
                    break
        return out

    def holders_at(level, wanted):
        found: dict[str, tuple[Employee, list, list]] = {}
        for e, owned in people:
            if e.id == ctx.emp.id or _rank(e.designation_code) <= me_rank:
                continue
            if level == 'PROJECT' and _rank(e.designation_code) < ROLE_RANK['CPM']:
                continue  # a project's holder is its project manager, not a head above
            hits = [(o.tender_no, o.area_code if level != 'PROJECT' else '') for o in owned
                    if o.level == level and (o.tender_no, o.area_code if level != 'PROJECT' else '') in wanted]
            if hits:
                found[e.id] = (e, hits, owned)
        return found

    child_level, child_areas, holders = (levels[0] if levels else None), [], {}
    for lv in levels:
        ar = areas_at(lv)
        hd = holders_at(lv, set(ar))
        if lv == levels[0]:
            child_areas, holders = ar, hd
        if hd:
            child_level, child_areas, holders = lv, ar, hd
            break

    def area_name(t, code):
        if child_level == 'PROJECT':
            return pname.get(t, f'TN-{t}')
        return names.get((t, child_level, code)) or code

    held = {a for _, hits, _ in holders.values() for a in hits}
    pt = await _plans_targets(ctx, [(e, owned) for e, _, owned in holders.values()])
    reports = await _reports(ctx, [e.employee_code for e, _, _ in holders.values()])

    kids = []
    saved_scope = workdays.scope.get()
    try:
        for e, hits, owned in holders.values():
            # working days / holidays of the person's own project(s), as the Today page counts them for that person
            T.set_scope([o.tender_no for o in owned])
            plans, targets = pt.get(e.id, ({}, {}))
            f = _figures(period, day, _days_of(owned, rows), plans, targets)
            nm = area_name(*hits[0]) + (f' and {len(hits) - 1} more' if len(hits) > 1 else '')
            kids.append({'id': f'{child_level}|{e.employee_code}', 'level': e.designation_code,
                         'levelLabel': LEVEL_WORD.get(child_level, child_level), 'name': nm, 'holder': e.full_name,
                         'holderCode': e.employee_code, 'holderId': e.id, 'offRole': None, 'charge': 'main',
                         'leaf': child_level == 'SUBDIVISION', **_fig_fields(f),
                         'reports': reports.get(e.employee_code, 0)})
    finally:
        workdays.scope.set(saved_scope)
    for t, c in child_areas:
        if (t, c) in held:
            continue
        g = [r for r in rows if _inside(child_level, t, c, r)]
        days: dict = defaultdict(int)
        for r in g:
            days[r[4]] += r[5]
        f = _figures(period, day, dict(days), {}, {})
        kids.append({'id': f'{child_level}|{t}|{c}', 'level': None, 'levelLabel': LEVEL_WORD.get(child_level),
                     'name': area_name(t, c), 'holder': None, 'offRole': None, 'charge': None,
                     'leaf': child_level == 'SUBDIVISION', **_fig_fields(f), 'reports': None})

    # my own node: the Today page's figures of the signed-in person (own plan, else the roll-up below)
    basis = 'all' if ctx.basis == 'all' else 'seat'
    my_plans, plan_from = await T.month_plans(ctx.db, ctx.emp, basis, ctx.owned)
    my_targets, _ = await T.month_plans(ctx.db, ctx.emp, basis, ctx.owned, which='target')
    my_days: dict = defaultdict(int)
    for r in rows:
        my_days[r[4]] += r[5]
    mine = _figures(period, day, dict(my_days), my_plans, my_targets)
    days_all = await daily(ctx)
    best_day = max(((d, n) for d, n in days_all.items() if d <= day), key=lambda x: x[1], default=None)
    by_month = defaultdict(int)
    for d, n in days_all.items():
        if d <= day:
            by_month[d.replace(day=1)] += n
    best_month = max(by_month.items(), key=lambda x: x[1]) if by_month else None
    scope = _scope_name(ctx, projs, names)
    level_label = titles.get(ctx.emp.designation_code) if ctx.basis == 'seat' else 'All projects'
    node = {'id': f'{ctx.emp.designation_code or "ALL"}|{ctx.emp.employee_code}', 'level': ctx.emp.designation_code,
            'levelLabel': level_label or LEVEL_WORD.get(ctx.top_level or '', 'Your level'), 'name': scope,
            'holder': ctx.emp.full_name, 'offRole': None, 'charge': 'main', 'mine': True,
            'planFrom': {'targets': 'own', 'rollup': 'children'}.get(plan_from, 'none'), **_fig_fields(mine),
            'people': len([1 for e, _ in people if e.id != ctx.emp.id]),
            'best': {'day': {'date': best_day[0].isoformat(), 'value': best_day[1]} if best_day else {},
                     'month': {'month': _ym(best_month[0]), 'value': best_month[1]} if best_month else {}}}
    latest = max((d for d, n in my_days.items() if n), default=None)
    msgs = []
    if plan_from == 'rollup':
        msgs.append('You have no installation plan (GEN_001) of your own; the plan shown is that of the people '
                    'below you.')
    elif not my_plans:
        msgs.append('No installation plan (GEN_001) is uploaded for you for this period; the target is shown '
                    'apart and % of plan stays empty.')
    msgs.append(f'{plabel}: plan = the uploaded installation plan, actual = installed meters'
                + (f' up to {latest:%d %b %Y}' if latest else '') + ', as each person sees them on the Today page.'
                ' Installed = every WFM row, valid or not.')
    child_label = {'PROJECT': 'Projects', 'CIRCLE': 'Circles', 'DIVISION': 'Divisions',
                   'SUBDIVISION': 'Sub-divisions'}.get(child_level, 'Teams')
    return {**shape, 'from': lo_p.isoformat(), 'to': min(day, hi_p).isoformat(), 'end': hi_p.isoformat(),
            'asOf': (latest or day).isoformat(), 'root': node['id'],
            'path': [{'id': node['id'], 'level': node['level'], 'levelLabel': node['levelLabel'], 'name': scope}],
            'node': node, 'childLabel': child_label, 'children': kids, 'message': ' '.join(msgs)}


# ---------------------------------------------------------------------------------------------- scorecard card
def _points(rows: list[dict]) -> dict:
    """Score points of each scored KPI (its capped achievement x its share of the scored weight; equal shares when no
    weightage is set) - the points add up to the person's score (scorecard._score)."""
    sc = [r for r in rows if r['scored']]
    weighted = any(r.get('weight') is not None for r in rows)
    wsum = sum((r['weight'] or 0) for r in sc) if weighted else len(sc)
    out = {}
    for r in sc:
        w = (r['weight'] or 0) if weighted else 1
        out[r['kpi_code']] = round(min(r['achievement_pct'], 100.0) * w / wsum, 1) if wsum else 0.0
    return out


@route(r'scorecard-card/(?P<role>EH|CPM|CI|DI|SDI)/(?P<month>\d{4}-\d{2})(?:/(?P<emp>[0-9a-fA-F-]{36}))?')
async def scorecard_card(ctx: Ctx, role: str, month: str, emp: str | None = None):
    """One person's monthly scorecard: score, KPIs achieved / at risk, KPI-wise performance (weight, target, actual,
    achievement, score points), the 3 KPIs needing attention, the last 6 months' score and the person's open actions.
    The seats of the role in the viewer's scope are listed so the page can switch person."""
    from app.services import scorecard as sc
    from app.services.kpi_access import KpiAccess
    m0 = date(int(month[:4]), int(month[5:7]), 1)
    shape = dict(role=role, month=month, monthLabel=sc.month_label(m0), seats=[], card=None)
    if ctx.none:
        return empty(ctx, **shape)
    people = await _people(ctx)
    titles = await _titles(ctx)
    names = await area_names(ctx)
    projs = await projects(ctx)
    pname = {p['tender_no']: p['code'] for p in projs}

    def where(owned):
        o = owned[0] if owned else None
        if not o:
            return None
        nm = pname.get(o.tender_no, f'TN-{o.tender_no}') if o.level == 'PROJECT' else (
            names.get((o.tender_no, o.level, o.area_code)) or o.area_name or o.area_code)
        return nm + (f' and {len(owned) - 1} more' if len(owned) > 1 else '')
    seats = await _role_seats(ctx, role, people)
    seat_list = [{'id': e.id, 'name': e.full_name, 'code': e.employee_code, 'area': where(o)} for e, o in seats]
    shape['seats'] = seat_list
    # the roles the page offers: the viewer's own level and those below it that have people in scope (a CPM sees CPM, CI,
    # DI, SDI - not SH, who is above them)
    order = ['EH', 'CPM', 'CI', 'DI', 'SDI']
    mine = (ctx.emp.designation_code or '').upper()
    line = await _line_scope(ctx)
    present = {(e.designation_code or '').upper() for e, _ in people if line is None or e.id in line}
    start = order.index(mine) if mine in order else 0
    shape['roles'] = [r for i, r in enumerate(order) if i >= start and (r in present or r == mine)]
    if not seats:
        return {**shape, 'message': f'No {titles.get(role, role)} is in your reporting scope.'}
    pick = next(((e, o) for e, o in seats if e.id == emp), None) or next(((e, o) for e, o in seats if e.id == ctx.emp.id), seats[0])
    e, owned = pick
    acc = await KpiAccess(ctx.db).load()
    allowed = acc.codes_for(e)

    async def month_rows(m):
        return (await sc.dk_scores(ctx.db, [e], m, acc))[e.id]

    rows = await month_rows(m0)
    pts = sc.dk_points(rows)
    score = sc.dk_score(rows)
    trend = []   # the last 6 months to the chosen one
    for i in range(5, -1, -1):
        y, mo = m0.year, m0.month - i
        while mo <= 0:
            y, mo = y - 1, mo + 12
        mm = date(y, mo, 1)
        r_ = rows if i == 0 else await month_rows(mm)
        trend.append({'month': f'{mm:%Y-%m}', 'label': f'{mm:%b %Y}', 'score': sc.dk_score(r_)})
    prev = trend[-2]['score'] if len(trend) > 1 else None
    meta = {}   # category / frequency / polarity / definition of each KPI, for the grouped card (My card)
    if rows:
        codes = [r['kpi_code'] for r in rows]
        for c, fr, pol, de, ll, ul in (await ctx.db.execute(select(KPI.code, KPI.frequency, KPI.polarity_type, KPI.description, KPI.lower_limit, KPI.upper_limit).where(KPI.code.in_(codes)))).all():
            meta[c] = {'frequency': str(getattr(fr, 'value', fr) or '').title(), 'polarity': pol, 'definition': de,
                       'lowerLimit': float(ll) if ll is not None else None, 'upperLimit': float(ul) if ul is not None else None}
        for c, cat, vdef in (await ctx.db.execute(select(KpiVersion.kpi_code, KpiVersion.category, KpiVersion.definition).where(
                KpiVersion.kpi_code.in_(codes), KpiVersion.status == 'PUBLISHED'))).all():
            meta.setdefault(c, {})['category'] = cat
            if not meta[c].get('definition') and vdef:   # the library's published definition when the KPI has no description
                meta[c]['definition'] = vdef
    kp = [{'code': r['kpi_code'], 'name': r['kpi_name'], 'unit': r['unit'], 'weight': r['weight'], 'target': r['target'],
           'actual': r['actual'], 'achievement': r['achievement_pct'], 'points': pts.get(r['kpi_code']),
           'scored': r['scored'], 'flag': r['flag'], 'category': meta.get(r['kpi_code'], {}).get('category') or 'Other',
           'targetLabel': r.get('target_label'), 'plan': r.get('plan'),
           'frequency': meta.get(r['kpi_code'], {}).get('frequency'), 'polarity': meta.get(r['kpi_code'], {}).get('polarity'),
           'definition': meta.get(r['kpi_code'], {}).get('definition'),
           'lowerLimit': meta.get(r['kpi_code'], {}).get('lowerLimit'), 'upperLimit': meta.get(r['kpi_code'], {}).get('upperLimit')} for r in rows]
    scored = [k for k in kp if k['scored']]
    achieved = sum(1 for k in scored if k['achievement'] >= 90)
    at_risk = sum(1 for k in scored if k['achievement'] < 75)
    attention = sorted((k for k in scored if k['achievement'] < 90), key=lambda k: k['achievement'])[:3]
    att = [{'priority': 'High' if k['achievement'] < 75 else 'Medium', 'code': k['code'], 'kpi': k['name'],
            'gap': round(100 - min(k['achievement'], 100), 1),
            'action': (f"Review {k['name']} against its target of {k['target']:g}"
                       + (f" (actual {k['actual']:g})" if k['actual'] is not None else '')) if k['target'] is not None
            else f"Review {k['name']}"} for k in attention]
    open_ = (await ctx.db.execute(select(ActionTask.name, ActionTask.target_date, ActionTask.status, ActionTask.task_code).where(
        ActionTask.accountable_id == e.id, ActionTask.status.not_in(CLOSED_TASK), ActionTask.is_archived == False  # noqa: E712
    ).order_by(func.coalesce(ActionTask.target_date, date(9999, 12, 31))).limit(50))).all()
    live = (m0.year, m0.month) >= (ctx.today.year, ctx.today.month)
    card = {'id': e.id, 'name': e.full_name, 'empCode': e.employee_code, 'role': role,
            'roleTitle': titles.get(role, role), 'area': where(owned), 'project': pname.get(owned[0].tender_no) if owned else None,
            'month': month, 'monthLabel': sc.month_label(m0), 'status': 'Live' if live else 'Month ended',
            'score': score, 'achieved': achieved, 'atRisk': at_risk, 'scoredKpis': len(scored), 'kpiCount': len(kp),
            'change': round(score - prev, 1) if score is not None and prev is not None else None,
            'kpis': kp, 'attention': att, 'trend': trend,
            'pending': {'count': len(open_), 'items': [{'code': c, 'name': n, 'due': d.isoformat() if d else None, 'status': s}
                                                      for n, d, s, c in open_[:3]]},
            'weighted': any(k['weight'] is not None for k in kp)}
    return {**shape, 'card': card, 'message': None if kp else 'No KPI targets are set for this person for the month.'}


@route(r'scorecard-list/(?P<role>EH|CPM|CI|DI|SDI)/(?P<month>\d{4}-\d{2})')
async def scorecard_list(ctx: Ctx, role: str, month: str):
    """Every seat of a role in the viewer's scope with its score and band for the month, grouped under the seat above
    (DK's Scorecards list): each group has the number scored, the median and the best score; the page opens a card from it."""
    from statistics import median
    from app.services import scorecard as sc
    from app.services.kpi_access import KpiAccess
    m0 = date(int(month[:4]), int(month[5:7]), 1)
    shape = dict(role=role, month=month, monthLabel=sc.month_label(m0), groups=[], summary=dict(cards=0, scored=0, green=0, amber=0, red=0))
    if ctx.none:
        return empty(ctx, **shape)
    people = await _people(ctx)
    titles = await _titles(ctx)
    names = await area_names(ctx)
    projs = await projects(ctx)
    pname = {p['tender_no']: p['code'] for p in projs}

    def where(owned):
        o = owned[0] if owned else None
        if not o:
            return None
        nm = pname.get(o.tender_no, f'TN-{o.tender_no}') if o.level == 'PROJECT' else (
            names.get((o.tender_no, o.level, o.area_code)) or o.area_name or o.area_code)
        return nm + (f' and {len(owned) - 1} more' if len(owned) > 1 else '')
    seats = await _role_seats(ctx, role, people)
    if not seats:
        return {**shape, 'message': f'No {titles.get(role, role)} is in your reporting scope.'}
    acc = await KpiAccess(ctx.db).load()
    scores = await sc.dk_scores(ctx.db, [e for e, _ in seats], m0, acc)
    by_id = {e.id: (e, o) for e, o in people}
    groups: dict = {}
    for e, owned in seats:
        s = sc.dk_score(scores.get(e.id, []))
        band = None if s is None else 'green' if s >= 90 else 'amber' if s >= 75 else 'red'
        pe = by_id.get(e.manager_id)
        if pe:
            key, parent = pe[0].id, {'name': pe[0].full_name, 'role': (pe[0].designation_code or '').upper(),
                                     'title': titles.get((pe[0].designation_code or '').upper()), 'area': where(pe[1])}
        else:
            # a manager outside the viewer's scope: one group per manager (not one lump named after the first person's manager)
            key, parent = f'mgr:{e.manager_id or e.reporting_manager_name or ""}', {'name': e.reporting_manager_name, 'role': None, 'title': None, 'area': None}
        g = groups.setdefault(key, {'parent': parent, 'cards': []})
        g['cards'].append({'id': e.id, 'name': e.full_name, 'code': e.employee_code, 'area': where(owned), 'score': s, 'band': band})
    out, tot = [], dict(cards=0, scored=0, green=0, amber=0, red=0)
    for g in groups.values():
        g['cards'].sort(key=lambda c: (c['score'] is None, -(c['score'] or 0), c['name'] or ''))
        sv = [c['score'] for c in g['cards'] if c['score'] is not None]
        g['scored'] = len(sv)
        g['median'] = round(median(sv), 1) if sv else None
        g['best'] = max(sv) if sv else None
        out.append(g)
        for c in g['cards']:
            tot['cards'] += 1
            if c['score'] is not None:
                tot['scored'] += 1
                tot[c['band']] += 1
    out.sort(key=lambda g: (g['parent'].get('name') or '~'))
    return {**shape, 'groups': out, 'summary': tot}


# ---------------------------------------------------------------------------------------------- wall
@route(r'wall')
async def wall(ctx: Ctx):
    """Engagement > Wall from the real installations and plans: every area owner (seat) in the person's scope is
    judged on the week to date, as the Today page reads them (plan = uploaded GEN_001 plan, actual = valid installs).
    Top teams = the best seat against plan at each level; streak = most working days in a row on the day's plan;
    daily updates = seat-days with installations reported / seat-days due; on target / improving = seats at or above
    plan / above last week. Recognitions are not recorded in the system (empty)."""
    from app.management.installations import today as T
    from app.services import workdays
    day = ctx.today
    lo_w, hi_w, _ = T.range_of('week', day)
    empty_shape = dict(on=True, week={'from': lo_w.isoformat(), 'to': hi_w.isoformat(), 'through': None}, adoption={},
                       topTeams=[], streak={}, improved={'groups': []}, recognitions=[], recognitionCount=0)
    if ctx.none:
        return empty(ctx, **empty_shape)
    people = await _people(ctx)
    rows = await _day_groups(ctx, day - timedelta(days=90), day)
    if not rows or not people:
        return {**empty_shape, 'message': 'No installations have been reported in your areas yet.'}
    titles = await _titles(ctx)
    projs = await projects(ctx)
    names = await area_names(ctx)
    pname = {p['tender_no']: p['code'] for p in projs}
    pt = await _plans_targets(ctx, people)
    last_reported = max(r[4] for r in rows)
    through = min(day, last_reported)
    lo_w, hi_w, _ = T.range_of('week', through)   # the week of the newest reported day
    prev_end = lo_w - timedelta(days=1)
    seats, saved = [], workdays.scope.get()
    try:
        for e, owned in people:
            if not owned:
                continue
            T.set_scope([o.tender_no for o in owned])
            plans, targets = pt.get(e.id, ({}, {}))
            days = _days_of(owned, rows)
            if not days and not plans:
                continue
            cur = _figures('week', through, days, plans, targets)
            prv = _figures('week', prev_end, days, plans, targets)
            # longest run of working days on the day's plan, ending at the newest day read
            run, best, d = 0, 0, through
            while d > through - timedelta(days=90):
                if T.working(d):
                    p = T.plan_per_day(plans, d)
                    if p and days.get(d, 0) >= round(p):
                        run += 1
                        best = max(best, run)
                    else:
                        run = 0
                d -= timedelta(days=1)
            due = T.wdays(lo_w, through)
            given = sum(1 for dd in days if lo_w <= dd <= through and T.working(dd))
            first = owned[0]
            lvl = first.level
            nm = (pname.get(first.tender_no, f'TN-{first.tender_no}') if lvl == 'PROJECT'
                  else names.get((first.tender_no, lvl, first.area_code)) or first.area_name or first.area_code)
            seats.append({'e': e, 'level': lvl, 'name': nm + (f' and {len(owned) - 1} more' if len(owned) > 1 else ''),
                          'where': pname.get(first.tender_no, ''), 'cur': cur, 'prv': prv, 'streak': best,
                          'run_to': through, 'due': due, 'given': min(given, due)})
    finally:
        workdays.scope.set(saved)
    if not seats:
        return {**empty_shape, 'message': 'No area owner in your scope has installations or a plan yet.'}

    # top teams: the best seat against plan at each level
    top = []
    for lv in ('PROJECT', 'CIRCLE', 'DIVISION', 'SUBDIVISION'):
        pool = [s for s in seats if s['level'] == lv and s['cur'].get('plan') and s['cur'].get('pct') is not None]
        if pool:
            b = max(pool, key=lambda s: s['cur']['pct'])
            top.append({'level': lv, 'levelLabel': LEVEL_WORD[lv], 'name': b['name'], 'holder': b['e'].full_name,
                        'where': b['where'], 'pct': b['cur']['pct'], 'good': b['cur']['actual'], 'plan': b['cur']['plan'],
                        'of': len(pool)})
    # longest streak
    sb = max(seats, key=lambda s: s['streak'])
    reached = [s for s in seats if s['streak'] >= 3]
    streak = ({'days': sb['streak'], 'name': sb['name'], 'level': sb['level'], 'levelLabel': LEVEL_WORD[sb['level']],
               'holder': sb['e'].full_name, 'where': sb['where'], 'from': None, 'through': sb['run_to'].isoformat(),
               'checked': len(seats), 'onStreak': len(reached), 'step': 3} if sb['streak'] else {})
    # adoption
    due = sum(s['due'] for s in seats)
    given = sum(s['given'] for s in seats)
    judged = [s for s in seats if s['cur'].get('plan') and s['cur'].get('pct') is not None]
    met = sum(1 for s in judged if s['cur']['pct'] >= 100)
    both = [s for s in judged if s['prv'].get('pct') is not None]
    up = sum(1 for s in both if s['cur']['pct'] > s['prv']['pct'])
    pa = sum(s['cur']['actual'] or 0 for s in both)
    pp = sum(s['cur']['plan'] or 0 for s in both)
    qa = sum(s['prv']['actual'] or 0 for s in both)
    qp = sum(s['prv']['plan'] or 0 for s in both)
    now_pct, before = (round(pa * 100 / pp, 1) if pp else None), (round(qa * 100 / qp, 1) if qp else None)
    adoption = {'updates': {'pct': round(given * 100 / due, 1) if due else None, 'given': given, 'due': due},
                'onTarget': {'levelLabel': 'Areas', 'pct': round(met * 100 / len(judged), 1) if judged else None,
                             'met': met, 'judged': len(judged)},
                'improvement': {'levelLabel': 'Areas', 'up': up, 'both': len(both), 'pctNow': now_pct,
                                'change': round(now_pct - before, 1) if now_pct is not None and before is not None else None}}
    return {'on': True, 'week': {'from': lo_w.isoformat(), 'to': hi_w.isoformat(), 'through': through.isoformat()},
            'adoption': adoption, 'topTeams': top, 'streak': streak, 'improved': {'groups': []},
            'recognitions': [], 'recognitionCount': 0,
            'message': 'Worked out from the installations and plans in the system. Recognitions and most-improved '
                       'groups are not recorded yet.'}


# ---------------------------------------------------------------------------------------------- people
@route(r'people')
async def people(ctx: Ctx):
    if ctx.none:
        return empty(ctx, people=[], roles=[], types=[], summary={})
    asof = await _asof(ctx)
    m0, m1 = month_start(asof), month_end(month_start(asof))
    rows = await _people(ctx)
    if ctx.basis == 'seat':  # the directory lists the level directly below (Team hierarchy drills further down)
        rows = [(e, o) for e, o in rows if e.id == ctx.emp.id or e.manager_id == ctx.emp.id]
    groups = await _groups(ctx, m0, m1)
    projs = {p['tender_no']: p for p in await projects(ctx)}
    names = await area_names(ctx)
    loc = await _loc(ctx)
    up_div, up_circ = {}, {}  # (tender, sd) -> division ; (tender, div|sd) -> circle
    for t, c, dv, sd in loc:
        if sd and dv:
            up_div[(t, sd)] = dv
        if sd and c:
            up_circ[(t, sd)] = c
        if dv and c:
            up_circ[(t, dv)] = c
    plans = await _targets(ctx, [e.id for e, _ in rows], m0)
    reports = await _reports(ctx, [e.employee_code for e, _ in rows])

    def nm(t, lv, c):
        return names.get((t, lv, c)) or c

    out = []
    for e, owned in rows:
        tenders = sorted({o.tender_no for o in owned}, key=lambda t: (0, int(t)) if t.isdigit() else (1, t))
        circ, div, sub = [], [], []
        for o in owned:
            t, c = o.tender_no, o.area_code
            if o.level == 'SUBDIVISION':
                sub.append(o.area_name or nm(t, 'SUBDIVISION', c))
                if (t, c) in up_div:
                    div.append(nm(t, 'DIVISION', up_div[(t, c)]))
                if (t, c) in up_circ:
                    circ.append(nm(t, 'CIRCLE', up_circ[(t, c)]))
            elif o.level == 'DIVISION':
                div.append(o.area_name or nm(t, 'DIVISION', c))
                if (t, c) in up_circ:
                    circ.append(nm(t, 'CIRCLE', up_circ[(t, c)]))
            elif o.level == 'CIRCLE':
                circ.append(o.area_name or nm(t, 'CIRCLE', c))
        uniq = lambda xs: ', '.join(dict.fromkeys(x for x in xs if x))
        if len(tenders) == 1:
            p = projs.get(tenders[0], {})
            project, pname = tenders[0], f"{p.get('code') or 'TN-' + tenders[0]}{' ' + p['name'] if p.get('name') else ''}"
        else:
            project, pname = ','.join(tenders), f"{len(tenders)} projects ({', '.join('TN-' + t for t in tenders)})"
        states = uniq(projs.get(t, {}).get('state') for t in tenders)
        areas = [(o.level, o.tender_no, o.area_code) for o in owned]
        actual = _sum_areas(areas, groups) if owned else None
        plan = plans.get(e.id)
        top = min(owned, key=lambda o: LEVEL_RANK[o.level]) if owned else None
        out.append({'empId': e.employee_code, 'name': e.full_name, 'role': e.designation_code, 'type': None,
                    'project': project, 'projectName': pname, 'state': states, 'circle': uniq(circ),
                    'division': uniq(div), 'subdivision': uniq(sub), 'reportsTo': e.reporting_manager_id or '',
                    'managerName': e.reporting_manager_name or '',
                    'seat': f'{top.level}|{top.tender_no}|{top.area_code}' if top else None, 'areas': len(owned),
                    'current': bool(e.is_active), 'from': None, 'to': None, 'reports': reports.get(e.employee_code, 0),
                    'plan': plan, 'actual': actual, 'pct': _pct(actual or 0, plan) if plan else None})
    roles = [r for r in ROLE_ORDER if any(p['role'] == r for p in out)]
    roles += sorted({p['role'] for p in out if p['role'] and p['role'] not in roles})
    by_role = defaultdict(int)
    for p in out:
        by_role[p['role']] += 1
    # on-role / off-role and seat dates have no table: take them from the stored page data, matched by employee code
    st = {str(r.get('empId')): r for r in (await _stored(ctx, 'people')).get('people') or []
          if isinstance(r, dict) and r.get('empId')}
    for p in out:
        s = st.get(p['empId'])
        if s:
            p.update({k: s[k] for k in ('type', 'from', 'to') if s.get(k)})
    known = [p for p in out if p['type']]
    type_known = bool(known)
    off = sum(1 for p in known if p['type'] == 'off-role')
    return {'month': _ym(m0), 'asOf': asof.isoformat(), 'people': out, 'roles': roles,
            'types': sorted({p['type'] for p in known}), 'typeKnown': type_known,
            'summary': {'total': len(out), 'current': sum(1 for p in out if p['current']),
                        'onRole': len(known) - off if type_known else None, 'offRole': off if type_known else None,
                        'byRole': dict(by_role)},
            'message': 'People are the area owners in your scope (Setup > Installation Data > Area owners) with the '
                       'employee master. ' + (
                           f'On-role / off-role and seat dates come from {_src_word(ctx, "people")} page data.'
                           if type_known else
                           'On-role / off-role and the date a seat was taken are not recorded in the system.')}


# ---------------------------------------------------------------------------------------------- hierarchy
def _rating(pct, score):
    """The one number a person is judged on here: installs against target, else the KPI score."""
    if pct is not None and score is not None:   # installs (capped at 100) and KPI score count equally
        return round((min(pct, 100.0) + score) / 2, 1)
    return min(pct, 100.0) if pct is not None else score


def _band(v):
    if v is None:
        return 'none'
    return 'good' if v >= 90 else 'warn' if v >= 60 else 'bad'


@route(r'hierarchy')
async def hierarchy(ctx: Ctx):
    """Everyone below the viewer in the reporting line (Employee.manager_id) with this month's installs against
    target and KPI score, so the page can open CPM -> CI -> DI -> SDI and show who is not doing well."""
    if ctx.none:
        return empty(ctx, month=None, roots=[], people=[], summary={})
    asof = await _asof(ctx)
    m0, m1 = month_start(asof), month_end(month_start(asof))
    emps = {e.id: e for e in (await ctx.db.scalars(select(Employee).where(Employee.is_active == True))).all()}  # noqa: E712
    kids = defaultdict(list)
    for e in emps.values():
        if e.manager_id in emps:
            kids[e.manager_id].append(e.id)
    if ctx.basis == 'all':
        roots = [e.id for e in emps.values() if (e.manager_id not in emps) and e.designation_code in ROLE_RANK]
    else:
        roots = [ctx.emp.id]
    order, depth, stack = [], {}, [(r, 1) for r in roots]
    while stack:
        i, dpt = stack.pop(0)
        if i in depth:
            continue
        depth[i] = dpt
        order.append(i)
        stack.extend((c, dpt + 1) for c in kids.get(i, []))
    ids = order
    above, cur, seen = [], emps.get(ctx.emp.id), set()
    while ctx.basis != 'all' and cur is not None and cur.manager_id in emps and cur.manager_id not in seen:
        seen.add(cur.manager_id)
        cur = emps[cur.manager_id]
        above.append(cur)   # nearest first

    owned = {e.id: o for e, o in await _people(ctx)}
    groups = await _groups(ctx, m0, m1)
    plans = await _targets(ctx, ids, m0)
    # KPI score: mean achievement of the person's KPI results of the month, each capped at 100
    km = await _figures_month(ctx)
    score, nk, weak = {}, {}, {}
    by_kpi: dict[str, dict] = defaultdict(dict)   # employee -> KPI code -> [actual, plan, achievement] (the KPI drop-down)
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        rows = (await ctx.db.execute(select(KpiCalcResult.employee_id, KpiCalcResult.achievement_pct, KpiCalcResult.kpi_code,
                                            KpiCalcResult.actual_value, KpiCalcResult.plan_value).where(
            KpiCalcResult.employee_id.in_(part), KpiCalcResult.period_start == km, KpiCalcResult.status == 'OK',
            KpiCalcResult.achievement_pct.is_not(None)).with_hint(KpiCalcResult, NOLOCK, 'mssql'))).all()
        inst = await installed_of(ctx.db, part, km)   # GEN_001 is shown and scored on the installed count
        acc = defaultdict(list)
        for eid, p, code, av, pv in rows:
            if code == KPI_MI and (eid, km) in inst:
                p, av = rescaled(p, av, inst[(eid, km)]), inst[(eid, km)]
            acc[eid].append(min(max(float(p), 0.0), 100.0))
            by_kpi[eid][code] = [None if av is None else float(av), None if pv is None else float(pv), float(p)]
        for eid, v in acc.items():
            score[eid] = round(sum(v) / len(v), 1)
            nk[eid] = len(v)
            weak[eid] = sum(1 for x in v if x < 60)
    titles = await _titles(ctx)
    names = await area_names(ctx)

    out = {}
    for i in ids:
        e = emps[i]
        areas = [(o.level, o.tender_no, o.area_code) for o in owned.get(i, [])]
        actual = _sum_areas(areas, groups) if areas else None
        plan = plans.get(i)
        pct = _pct(actual, plan) if (plan and actual is not None) else None
        top = min(owned[i], key=lambda o: LEVEL_RANK[o.level]) if owned.get(i) else None
        area = None
        if top:
            area = (f'TN-{top.tender_no}' if top.level == 'PROJECT' else
                    names.get((top.tender_no, top.level, top.area_code)) or top.area_name or top.area_code)
            if len(owned[i]) > 1:
                area += f' and {len(owned[i]) - 1} more'
        rt = _rating(pct, score.get(i))
        out[i] = {'id': e.employee_code, 'name': e.full_name, 'role': e.designation_code,
                  'roleLabel': titles.get(e.designation_code, e.designation_code), 'area': area,
                  'parent': emps[e.manager_id].employee_code if e.manager_id in depth else None,
                  'plan': plan, 'actual': actual, 'pct': pct, 'score': score.get(i), 'kpis': nk.get(i, 0),
                  'weakKpis': weak.get(i, 0), 'rating': rt, 'band': _band(rt), 'kpiValues': by_kpi.get(i, {}),
                  'phone': e.contact_no, 'reports': len(kids.get(i, [])), 'depth': depth[i]}
    # team below each person: how many people there are and how many are off track
    below, bad = {}, {}

    def walk(i):
        n = b = 0
        for c in kids.get(i, []):
            if c not in out:
                continue
            cn, cb = walk(c)
            n += 1 + cn
            b += (1 if out[c]['band'] == 'bad' else 0) + cb
        below[i], bad[i] = n, b
        return n, b
    for r in roots:
        walk(r)
    for i, row in out.items():
        row['teamSize'], row['teamOffTrack'] = below.get(i, 0), bad.get(i, 0)
    people = [out[i] for i in ids]
    bands = defaultdict(int)
    for p in people:
        if p['id'] != ctx.emp.employee_code or ctx.basis == 'all':   # the viewer is not counted among "people below you"
            bands[p['band']] += 1
    total = len(people) - (0 if ctx.basis == 'all' else 1)
    # the people above the viewer are drawn (name, role) but never scored: no installs, no KPI score, no band
    for k, e in enumerate(above):
        child = ctx.emp if k == 0 else above[k - 1]
        top = k == len(above) - 1
        people.append({'id': e.employee_code, 'name': e.full_name, 'role': e.designation_code,
                       'roleLabel': titles.get(e.designation_code, e.designation_code), 'area': None,
                       'parent': None if top else emps[e.manager_id].employee_code, 'plan': None, 'actual': None, 'pct': None,
                       'score': None, 'kpis': 0, 'weakKpis': 0, 'rating': None, 'band': 'none', 'phone': None, 'reports': 1,
                       'depth': 0, 'masked': True, 'teamSize': 0, 'teamOffTrack': 0})
    if above:
        out[ctx.emp.id]['parent'] = above[0].employee_code
        for p in people:
            if p['id'] == ctx.emp.employee_code:
                p['parent'] = above[0].employee_code
        roots = [above[-1].id]
    msg = (f'Installs are all WFM installations in each person\'s areas against their GEN_001 target for {_ym(m0)}. '
           f'KPI score is the average achievement (each KPI capped at 100%) of their KPI results for {_ym(km)}. '
           'The colour uses the average of the two (installs capped at 100%), or whichever exists. Green is 90% or more, amber 60-90%, red under 60%; a person with neither a target nor a result is grey.')
    codes = sorted({c for v in by_kpi.values() for c in v})
    kn = {k.code: k for k in (await ctx.db.scalars(select(KPI).where(KPI.code.in_(codes)))).all()} if codes else {}
    kpi_list = [{'code': c, 'name': getattr(kn.get(c), 'name', None) or c, 'unit': getattr(kn.get(c), 'unit', None)} for c in codes]
    return {'month': _ym(m0), 'scoreMonth': _ym(km), 'asOf': asof.isoformat(), 'roots': [emps[r].employee_code for r in roots],
            'kpiList': kpi_list, 'people': people, 'summary': {'total': total, 'good': bands['good'], 'warn': bands['warn'],
                                          'bad': bands['bad'], 'none': bands['none']}, 'message': msg}


# ---------------------------------------------------------------------------------------------- month close
async def _scope_emp_ids(ctx: Ctx) -> list[str] | None:
    """Employees whose KPI results are in scope; None = everyone (admin)."""
    if ctx.basis == 'all':
        return None
    return [e.id for e, _ in await _people(ctx)]


def _emp_filter(col, ids):
    if ids is None:
        return None
    if not ids:
        return col == '__none__'
    return or_(*[col.in_(ids[i:i + 500]) for i in range(0, len(ids), 500)])


async def _result_counts(ctx: Ctx, ids, m0: date) -> dict[str, int]:
    q = select(KpiCalcResult.status, func.count()).where(KpiCalcResult.period_start == m0).group_by(
        KpiCalcResult.status).with_hint(KpiCalcResult, NOLOCK, 'mssql')
    w = _emp_filter(KpiCalcResult.employee_id, ids)
    if w is not None:
        q = q.where(w)
    return {s: int(n) for s, n in (await ctx.db.execute(q)).all()}


@route(r'close-status')
async def close_status(ctx: Ctx):
    if ctx.none:
        return empty(ctx, month=None, months=[], checks={'items': []}, closed=False, versions=[], held=None)
    asof = await _asof(ctx)
    m0 = month_start(asof)
    # the month to close: the newest month that has ended, or the current one when nothing has ended yet
    if month_end(m0) >= ctx.today and m0 > date(2000, 1, 1):
        prev = month_start(m0 - timedelta(days=1))
        m0 = prev if (await _result_counts(ctx, await _scope_emp_ids(ctx), prev)) else m0
    m1 = month_end(m0)
    ids = await _scope_emp_ids(ctx)

    locks = {r.period_start: r for r in (await ctx.db.scalars(select(KpiPeriodLock))).all()}
    audit = (await ctx.db.execute(select(KpiLibraryAudit.action, KpiLibraryAudit.detail, KpiLibraryAudit.actor,
                                         KpiLibraryAudit.created_at).where(
        KpiLibraryAudit.action.in_(('CYCLE_LOCKED', 'CYCLE_UNLOCKED'))).order_by(KpiLibraryAudit.created_at))).all()
    hist = defaultdict(list)
    for a, det, actor, at in audit:
        hist[(det or '').strip()].append((a, actor, at))

    # months with KPI results in scope (newest 12)
    q = select(KpiCalcResult.period_start).distinct()
    w = _emp_filter(KpiCalcResult.employee_id, ids)
    if w is not None:
        q = q.where(w)
    mlist = sorted({d for d in (await ctx.db.scalars(q)).all()} | set(locks) | {m0}, reverse=True)[:12]

    def state_of(m):
        if m in locks:
            return 'closed'
        return 'reopened' if any(a == 'CYCLE_UNLOCKED' for a, _, _ in hist.get(_ym(m), [])) else 'open'

    def versions_of(m):
        vs = [x for x in hist.get(_ym(m), []) if x[0] == 'CYCLE_LOCKED']
        out = [{'v': i + 1, 'closedBy': actor, 'closedAt': at.date().isoformat() if at else None, 'baseline': False}
               for i, (_, actor, at) in enumerate(vs)]
        if m in locks and not out:
            lk = locks[m]
            out = [{'v': 1, 'closedBy': lk.locked_by, 'closedAt': lk.created_at.date().isoformat()
                    if lk.created_at else None, 'baseline': False}]
        return out

    # rows held back (late corrections) have no table: from the stored page data, per month, else null
    sd = await _stored(ctx, 'close-status')
    s_held = {str(x.get('month')): x.get('held') for x in sd.get('months') or [] if isinstance(x, dict)}
    held = sd.get('held') if sd.get('month') == _ym(m0) else s_held.get(_ym(m0))
    months = [{'month': _ym(m), 'state': state_of(m), 'v': len(versions_of(m)) or None, 'baseline': False,
               'held': s_held.get(_ym(m))} for m in mlist]

    items = []
    ended = m1 < ctx.today
    items.append({'id': 'ended', 'label': 'The month has ended', 'status': 'pass' if ended else 'fail',
                  'reason': f'The last day, {m1.isoformat()}, is over.' if ended
                  else f'The month runs to {m1.isoformat()}.'})
    # plans: every person in scope has a GEN_001 target for the month
    people = await _people(ctx)
    plans = await _targets(ctx, [e.id for e, _ in people], m0)
    missing = [e for e, _ in people if e.id not in plans]
    items.append({'id': 'plan', 'label': 'An installation target for every area owner',
                  'status': 'pass' if not missing else 'warn' if len(missing) < len(people) else 'fail',
                  'reason': (f'All {len(people)} area owners have a GEN_001 target for {_ym(m0)}.' if not missing else
                             f'{len(missing)} of {len(people)} area owners have no GEN_001 target for {_ym(m0)}: '
                             + ', '.join(e.full_name for e in missing[:8]) + (' ...' if len(missing) > 8 else '') + '.'),
                  'detail': [e.employee_code for e in missing],
                  'next': {'who': 'Each manager sets the targets of the people reporting to them in Targets.'}})
    # KPI results
    rc = await _result_counts(ctx, ids, m0)
    ok, nores, err = rc.get('OK', 0), rc.get('NO_RESULT', 0), rc.get('ERROR', 0)
    total = sum(rc.values())
    items.append({'id': 'results', 'label': 'KPI results calculated',
                  'status': 'fail' if not total or err else 'warn' if nores else 'pass',
                  'reason': (f'No KPI results are calculated for {_ym(m0)}.' if not total else
                             f'{ok} of {total} KPI results calculated for {_ym(m0)}; {nores} without a result'
                             f'{f", {err} with an error" if err else ""}.'),
                  'next': {'who': 'A KPI administrator runs the engine for the month in the KPI Library.'}})
    # feed: installation rows on every working day in scope
    days = await daily(ctx, m0, min(m1, ctx.today))
    wd = [m0 + timedelta(days=i) for i in range((min(m1, ctx.today) - m0).days + 1)]
    wd = [d for d in wd if working(d)]   # weekly offs (Week calendar) and holidays (Month calendar) out
    gaps = [d for d in wd if not days.get(d)]
    items.append({'id': 'feed', 'label': 'Installations recorded for every working day',
                  'status': 'pass' if not gaps else 'warn',
                  'reason': (f'Every working day up to {min(m1, ctx.today).isoformat()} has installations.' if not gaps
                             else f'{len(gaps)} of {len(wd)} working days have no installations in your areas'
                                  f' (latest {gaps[-1].isoformat()}).'),
                  'detail': [d.isoformat() for d in gaps]})
    closed = m0 in locks
    ok_all = all(c['status'] != 'fail' for c in items)
    return {'month': _ym(m0), 'months': months,
            'checks': {'month': _ym(m0), 'ok': ok_all, 'forceable': True, 'items': items},
            'closed': closed, 'versions': versions_of(m0), 'held': held, 'canClose': None,
            'scoped': ctx.basis != 'all',
            'area': _scope_name(ctx, await projects(ctx), await area_names(ctx))
            if ctx.basis == 'seat' else 'every project',
            'closer': 'a KPI administrator, by locking the cycle in the KPI Library (the lock applies to every '
                      'project)',
            'message': 'Closing a month is the KPI cycle lock. ' + (
                f'Rows held back (late corrections) come from {_src_word(ctx, "close-status")} page data, not from '
                f'a system table.' if sd else 'Late corrections held back are not recorded in the system.')}


# ---------------------------------------------------------------------------------------------- figures
async def _kpi_info(ctx: Ctx) -> dict[str, dict]:
    """Latest published (else latest) KPI Library version per KPI: name, unit, category."""
    rows = (await ctx.db.execute(select(KpiVersion.kpi_code, KpiVersion.version_no, KpiVersion.status,
                                        KpiVersion.name, KpiVersion.unit, KpiVersion.category))).all()
    out = {}
    for code, vno, st, name, unit, cat in sorted(rows, key=lambda r: ((r[2] == 'PUBLISHED'), r[1])):
        out[code] = {'name': name, 'unit': None if unit in (None, '#') else unit, 'category': cat or 'Other'}
    return out


def _fn(cat: str) -> str:
    return (cat or 'other').lower().replace(' ', '-')


async def _figures_rows(ctx: Ctx, m0: date, only_open: bool):
    ids = await _scope_emp_ids(ctx)
    q = select(KpiCalcResult.kpi_code, KpiCalcResult.employee_id, KpiCalcResult.status, KpiCalcResult.actual_value,
               KpiCalcResult.message, KpiCalcResult.updated_at).where(KpiCalcResult.period_start == m0).with_hint(
        KpiCalcResult, NOLOCK, 'mssql')
    w = _emp_filter(KpiCalcResult.employee_id, ids)
    if w is not None:
        q = q.where(w)
    if only_open:
        q = q.where(KpiCalcResult.status != 'OK')
    rows = (await ctx.db.execute(q)).all()
    mi = [r[1] for r in rows if r[0] == KPI_MI]
    inst = await installed_of(ctx.db, mi, m0) if mi else {}
    return [tuple(r[:3]) + (inst[(r[1], m0)],) + tuple(r[4:]) if r[0] == KPI_MI and (r[1], m0) in inst else r for r in rows]


async def _figures_month(ctx: Ctx) -> date:
    asof = await _asof(ctx)
    m0 = month_start(asof)
    ids = await _scope_emp_ids(ctx)
    if not await _result_counts(ctx, ids, m0):
        prev = month_start(m0 - timedelta(days=1))
        if await _result_counts(ctx, ids, prev):
            return prev
    return m0


STATUS_MAP = {'OK': 'approved', 'NO_RESULT': 'missing', 'ERROR': 'rejected'}
FIG_MSG = ('These are the KPI engine results of the month for the people in your scope: "Approved" means the '
           'engine calculated the figure, "Not reported" means it had no data for it, "Sent back" means the '
           'calculation failed. Manual figure reporting and approval by functions is not recorded in the system.')


@route(r'figures')
async def figures(ctx: Ctx):
    if ctx.none:
        return empty(ctx, month=None, closed=False, summary=[], awaiting=[], rejected=[], waitingMine=[],
                     due={'due': None, 'overdue': False, 'dueText': 'No date set'})
    m0 = await _figures_month(ctx)
    info = await _kpi_info(ctx)
    rows = await _figures_rows(ctx, m0, False)
    locked = bool(await ctx.db.scalar(select(func.count()).select_from(KpiPeriodLock).where(
        KpiPeriodLock.period_start == m0)))
    summ: dict[str, dict] = {}
    for code, eid, st, val, msg, at in rows:
        cat = info.get(code, {}).get('category', 'Other')
        s = summ.setdefault(_fn(cat), {'fn': _fn(cat), 'label': cat, 'total': 0, 'missing': 0, 'submitted': 0,
                                       'approved': 0, 'rejected': 0, 'due': None, 'overdue': False,
                                       'dueText': 'No date set'})
        s['total'] += 1
        s[STATUS_MAP.get(st, 'missing')] += 1
    errs = [r for r in rows if r[2] == 'ERROR']
    mine = [r for r in rows if r[1] == ctx.emp.id and r[2] != 'OK']
    who = await _names(ctx, {r[1] for r in errs + mine})

    def item(r):
        code, eid, st, val, msg, at = r
        k = info.get(code, {})
        return {'id': f'{_ym(m0)}|{eid}|{code}', 'kpi': code, 'kpiName': k.get('name') or code, 'unit': k.get('unit'),
                'fn': _fn(k.get('category')), 'status': STATUS_MAP.get(st, 'missing'), 'area': who.get(eid),
                'actual': float(val) if val is not None else None, 'reason': msg}
    return {'month': _ym(m0), 'closed': locked, 'due': {'due': None, 'overdue': False, 'dueText': 'No date set'},
            'summary': sorted(summ.values(), key=lambda s: s['label']),
            'awaiting': [], 'awaitingTotal': 0, 'rejected': [item(r) for r in errs[:50]],
            'waitingMine': [item(r) for r in mine], 'waitingMineTotal': len(mine), 'message': FIG_MSG}


async def _names(ctx: Ctx, ids) -> dict[str, str]:
    ids = [i for i in ids if i]
    out = {}
    for i in range(0, len(ids), 500):
        rows = (await ctx.db.execute(select(Employee.id, Employee.full_name).where(
            Employee.id.in_(ids[i:i + 500])))).all()
        out.update(dict(rows))
    return out


@route(r'figures-outstanding')
async def figures_outstanding(ctx: Ctx):
    if ctx.none:
        return empty(ctx, month=None, total=0, items=[])
    m0 = await _figures_month(ctx)
    info = await _kpi_info(ctx)
    rows = await _figures_rows(ctx, m0, True)
    ppl = {e.id: (e, owned) for e, owned in await _people(ctx)} if ctx.basis == 'seat' else {}
    names = await area_names(ctx)
    emps = {}
    if ctx.basis == 'all':
        ids = list({r[1] for r in rows})
        for i in range(0, len(ids), 500):
            for e in (await ctx.db.scalars(select(Employee).where(Employee.id.in_(ids[i:i + 500])))).all():
                emps[e.id] = e
        own = defaultdict(list)
        for i in range(0, len(ids), 500):
            for o in (await ctx.db.scalars(select(InstallAreaOwner).where(
                    InstallAreaOwner.employee_id.in_(ids[i:i + 500])))).all():
                own[o.employee_id].append(o)
        ppl = {k: (e, own.get(k, [])) for k, e in emps.items()}

    def area_of(owned):
        if not owned:
            return None
        o = min(owned, key=lambda x: LEVEL_RANK[x.level])
        nm = f'TN-{o.tender_no}' if o.level == 'PROJECT' else (
            names.get((o.tender_no, o.level, o.area_code)) or o.area_name or o.area_code)
        return nm + (f' and {len(owned) - 1} more' if len(owned) > 1 else '')

    items = []
    for code, eid, st, val, msg, at in rows:
        e, owned = ppl.get(eid, (None, []))
        k = info.get(code, {})
        items.append({'id': f'{_ym(m0)}|{eid}|{code}', 'month': _ym(m0), 'role': e.designation_code if e else None,
                      'key': e.employee_code if e else eid, 'area': area_of(owned) or (e.full_name if e else None),
                      'where': e.full_name if e else None, 'kpi': code, 'kpiName': k.get('name') or code,
                      'unit': k.get('unit'), 'fn': _fn(k.get('category')), 'status': STATUS_MAP.get(st, 'missing'),
                      'actual': None, 'sourceRef': None, 'submittedBy': None, 'reason': msg})
    items.sort(key=lambda i: (_rank(i['role']), i['area'] or '', i['kpi']))
    return {'month': _ym(m0), 'total': len(items), 'truncated': False, 'items': items, 'message': FIG_MSG}


# ---------------------------------------------------------------------------------------------- work / actions
SEVERITY = {'CRITICAL': 'now', 'HIGH': 'now', 'MEDIUM': 'soon', 'LOW': 'later'}
SEV = {'CRITICAL': 'critical', 'HIGH': 'high', 'MEDIUM': 'medium', 'LOW': 'low'}


async def _fn_names(ctx: Ctx) -> dict[str, str]:
    return dict((await ctx.db.execute(select(ActionFunction.code, ActionFunction.name))).all())


def _d(v) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


@route(r'work')
async def work(ctx: Ctx):
    me, today = ctx.emp.id, ctx.today
    involved = select(ActionTaskPerson.task_id).where(ActionTaskPerson.employee_id == me)
    tasks = (await ctx.db.scalars(select(ActionTask).where(ActionTask.is_archived == False, or_(
        ActionTask.accountable_id == me, ActionTask.created_by_id == me, ActionTask.id.in_(involved))))).all()
    resp = set((await ctx.db.scalars(involved)).all())
    fns = await _fn_names(ctx)
    recent = 14

    def row(t):
        due = t.target_date
        open_ = t.status not in CLOSED_TASK
        return {'id': t.task_code, 'kind': fns.get(t.function_code, t.function_code), 'title': t.name,
                'detail': (t.description or '')[:240] or None, 'due': due.isoformat() if due else None,
                'overdue': bool(open_ and due and due < today), 'age': (today - _d(t.created_at)).days
                if t.created_at else None, 'severity': SEVERITY.get(t.priority or '', 'later'),
                'status': t.status, 'project': None}
    mine = [row(t) for t in tasks if t.status in OPEN_TASK and (t.accountable_id == me or t.id in resp)]
    waiting = [row(t) for t in tasks if t.status in OPEN_TASK and t.created_by_id == me
               and t.accountable_id != me and t.id not in resp]
    done = [row(t) for t in tasks if t.status == 'COMPLETED' and t.completed_at
            and (today - _d(t.completed_at)).days <= recent]
    # the month workflow and escalations have no table: from the stored page data, else empty
    sd = await _stored(ctx, 'work') if not ctx.none else {}
    flow = sd.get('flow') if isinstance(sd.get('flow'), dict) else {}
    escalated = sd.get('escalated')
    return {'asOf': today.isoformat(), 'recentDays': recent, 'escalated': escalated,
            'counts': {'todo': len(mine), 'overdue': sum(1 for t in mine if t['overdue']), 'waiting': len(waiting),
                       'done': len(done)},
            'mine': mine, 'waiting': waiting, 'done': done, 'flow': flow,
            'message': 'Tasks come from the Action Tracker.' + (
                f' The month workflow and escalations come from {_src_word(ctx, "work")} page data, not from a '
                f'system table.' if flow or escalated is not None else
                ' A month workflow and escalations are not recorded in the system.')}


@route(r'actions')
async def actions(ctx: Ctx):
    if ctx.none:
        return empty(ctx, items=[], counts={'total': 0, 'unowned': 0, 'overdue': 0, 'closed': 0}, today=None)
    today = ctx.today
    q = select(ActionTask).where(ActionTask.is_archived == False)
    if ctx.basis == 'seat':
        ids = [e.id for e, _ in await _people(ctx)]
        resp = select(ActionTaskPerson.task_id).where(ActionTaskPerson.employee_id.in_(ids))
        q = q.where(or_(ActionTask.accountable_id.in_(ids), ActionTask.id.in_(resp)))
    tasks = (await ctx.db.scalars(q.order_by(ActionTask.seq.desc()).limit(1000))).all()
    fns = await _fn_names(ctx)
    who = await _names(ctx, {t.accountable_id for t in tasks})
    items = []
    for t in tasks:
        closed = t.status in CLOSED_TASK
        due = t.target_date
        first = _d(t.created_at)
        items.append({'id': t.task_code, 'kind': fns.get(t.function_code, t.function_code), 'title': t.name,
                      'detail': (t.description or '')[:240] or None, 'where': None, 'area': {},
                      'sev': SEV.get(t.priority or ''), 'firstSeen': first.isoformat() if first else None,
                      'daysOpen': ((_d(t.completed_at) if closed and t.completed_at else today) - first).days
                      if first else None, 'owner': who.get(t.accountable_id),
                      'action': t.status.replace('_', ' ').title(), 'due': due.isoformat() if due else None,
                      'status': 'closed' if closed else 'open', 'overdue': bool(not closed and due and due < today),
                      'closed': closed, 'closedAt': t.completed_at.isoformat() if t.completed_at else None})
    return {'today': today.isoformat(), 'items': items,
            'counts': {'total': len(items), 'unowned': sum(1 for i in items if not i['owner']),
                       'overdue': sum(1 for i in items if i['overdue']), 'closed': sum(1 for i in items if i['closed'])}}




# ---------------------------------------------------------------------------------------------- plan and target setting
@route(r'target-setting/(?P<month>\d{4}-\d{2})')
async def target_setting(ctx: Ctx, month: str):
    """Plan and target setting for a manager (a CPM): the meter-installation target (GEN_001) given to them for the month,
    and each direct report's target, plan (uploaded installation plan) and actual, so the target can be shared out.
    Saving goes through PUT /targets/team."""
    from app.management.targets import service as tg
    from app.services import scorecard as sc
    from app.services.kpi_access import KpiAccess
    m0 = date(int(month[:4]), int(month[5:7]), 1)
    shape = dict(month=month, monthLabel=sc.month_label(m0), mine=None, people=[], canEdit=False, locked=False,
                 allocated=0, remaining=None, kpi={'code': 'GEN_001', 'name': 'Meter Installation', 'unit': '#'})
    if ctx.none:
        return empty(ctx, **shape)
    kpi = await ctx.db.scalar(select(KPI).where(KPI.code == 'GEN_001'))
    acc = await KpiAccess(ctx.db).load()
    names = {e.id: e.full_name for e in acc.emps.values()}
    top = await tg.get_target(ctx.db, kpi.id, ctx.emp.id, m0)
    child = {'EH': 'CPM', 'CPM': 'CI', 'CI': 'DI', 'DI': 'SDI'}.get((ctx.emp.designation_code or '').upper(), 'CI')   # the level below, which the target is shared out to
    shape['childRole'] = child
    people_ids = [i for i in acc.children.get(ctx.emp.id, []) if i in acc.emps and acc.emps[i].is_active
                  and kpi.code in acc.codes_for(acc.emps[i]) and (acc.emps[i].designation_code or '').upper() == child]
    pe = [acc.emps[i] for i in people_ids]
    tmap = await tg.targets_of(ctx.db, people_ids, m0)
    amap = await tg.actuals(ctx.db, people_ids, m0)
    names_area = await area_names(ctx)
    owned = {e.id: o for e, o in await _people(ctx)}

    def area(e):
        o = owned.get(e.id) or []
        if not o:
            return None
        a = o[0]
        return names_area.get((a.tender_no, a.level, a.area_code)) or a.area_name or a.area_code
    rows = []
    for e in sorted(pe, key=lambda e: e.full_name):
        t = tmap.get((e.id, kpi.code))
        rows.append({'id': e.id, 'name': e.full_name, 'code': e.employee_code, 'role': e.designation_code, 'area': area(e),
                     'target': tg.fl(t.target_value) if t is not None else None,
                     'plan': tg.fl(t.plan_value) if t is not None and t.plan_value is not None and t.plan_source == 'UPLOAD' else None,
                     'actual': amap.get((e.id, kpi.code)),
                     'setBy': names.get(t.set_by_id) if t is not None and t.target_value is not None else None,
                     'source': t.set_source if t is not None and t.target_value is not None else None})
    locked = bool(await ctx.db.scalar(select(func.count()).select_from(KpiPeriodLock).where(KpiPeriodLock.period_start == m0)))
    p = ctx.p
    can_set = ('target:set' in p.permissions) or ('*' in p.permissions) or KpiAccess.is_full(p.roles, p.permissions)
    mine = None
    # the SH is at the top: no manager gives them a target (a leftover dummy one is not shown); they set each CPM's target
    if top is not None and top.target_value is not None and not (child == 'CPM' and top.set_source == 'DUMMY'):
        mine = {'target': tg.fl(top.target_value), 'setBy': names.get(top.set_by_id), 'source': top.set_source,
                'plan': tg.fl(top.plan_value) if top.plan_value is not None and top.plan_source == 'UPLOAD' else None}
    allocated = sum(r['target'] or 0 for r in rows)
    return {**shape, 'mine': mine, 'people': rows, 'canEdit': bool(rows) and can_set and not locked, 'locked': locked,
            'allocated': allocated, 'remaining': (mine['target'] - allocated) if mine else None,
            'message': None if rows else f'Nobody who reports to you as a {child} has the Meter Installation KPI.'}



