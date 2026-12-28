"""Plan pages of DK (Plan > Year, Plan > Month plan, Plan > Next week) from this database, for the signed-in person.

Names served: meta, year, year-list, year-open, year-annual/<tender>, plan/<tender>-<YYYY-MM>, forward.

Where the figures come from:
  * Plan = GEN_001 individual targets (kpi_target), one per person and month. The person's own targets give their
    totals (an admin with no area has none: the total is then the sum of the project plans). A project's (or an
    area's) plan is the target of its owner in install_area_owner (the seat); where a project has no single-project
    owner, the plans of the top seats under it are added up (as scripts/seed_install_plans.py builds them bottom-up).
  * Actual = installed meters (every WFM row, wfm_mi_day_area) in the person's areas; installs = every WFM
    row (wfm_meter_installation, valid or not).
  * The GEN_001 month plan of a seat is the one My KPIs measures against: the uploaded installation plan
    (plan_source UPLOAD), else the target (today.plan_value_of).
  * Weeks and working days: the Week calendar master (Setup), the same as Today, the Command centre and My KPIs
    (today.month_weeks / today.wdays).
Nothing is generated. What the system does not record (contract scope and end date, approved annual plans, plan
versions and approvals) is left empty, and the answer says so in `message`. Next week's readiness parts (manpower,
material, sites, readiness reports) come from the stored page data (dk_live.store, table dk_page_data: an upload,
else a sample) for the areas it names, and stay empty for the others.
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, or_, select

from app.management.dk_live import route
from app.management.dk_live.ctx import (LEVEL_RANK, Ctx, area_names, daily, empty, latest_day, month_plans,
                                        owners_in_scope, projects)
from app.management.installations import today as T
from app.management.installations.today import KPI_MI, wdays
from app.management.kpi_library.datasets import month_end, month_start
from app.models.entities import KPI, KPITarget
from app.models.location import LocationMaster
from app.models.meter_installation import (InstallAreaOwner, MeterInstallBatch, MeterInstallation as MI,
                                           MeterInstallInstallerDay as D)
from app.models.week_calendar import WeekCalendarRule, WeekCalendarWeek

try:  # stored page data (uploaded by managers / admin, or seeded) for what the system does not record itself
    from app.management.dk_live.store import stored_with_source
except ModuleNotFoundError as _e:  # the store is not there yet: readiness parts stay empty
    if _e.name != 'app.management.dk_live.store':
        raise
    stored_with_source = None

ROLE = {'PROJECT': 'CPM', 'CIRCLE': 'CI', 'DIVISION': 'DI', 'SUBDIVISION': 'SDI'}
ROLE_LABEL = {'EH': 'State head', 'CPM': 'Chief project manager', 'CI': 'Circle incharge', 'DI': 'Division incharge',
              'SDI': 'Sub-division incharge'}
CHILD = {'PROJECT': 'CIRCLE', 'CIRCLE': 'DIVISION', 'DIVISION': 'SUBDIVISION', 'SUBDIVISION': 'SUBDIVISION'}
SETTINGS = {'green': 0.9, 'amber': 0.75, 'fyStartMonth': 4}
NOT_RECORDED_PLAN = ('Month plans are not entered, versioned or approved in this system, and no contract scope or end '
                     'date is recorded. The plan shown is the GEN_001 month plan of each seat as My KPIs shows it '
                     '(the uploaded installation plan, else the target).')


# ---------------------------------------------------------------- dates

def _add_months(m: date, n: int) -> date:
    k = m.year * 12 + m.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def _fy(d: date) -> int:
    return d.year if d.month >= 4 else d.year - 1


def _fy_id(fy: int) -> str:
    return f'FY{fy}-{str(fy + 1)[2:]}'


def _fy_label(fy: int) -> str:
    return f'FY {fy}-{str(fy + 1)[2:]}'


def _fy_months(fy: int) -> list[date]:
    return [_add_months(date(fy, 4, 1), i) for i in range(12)]


def _quarter(m: date) -> str:
    return f'Q{((m.month - 4) % 12) // 3 + 1}'


def _ym(m: date) -> str:
    return f'{m:%Y-%m}'


def _parse_ym(s: str) -> date | None:
    try:
        y, mo = s.split('-')
        return date(int(y), int(mo), 1)
    except (ValueError, TypeError):
        return None


def _r(v):
    return None if v is None else int(round(v))


async def _weeks(ctx: Ctx, m: date) -> list[dict]:
    """Reporting weeks of a month from the Week calendar master (the month's own weeks when Administration set them,
    else the calendar's rule), the same weeks Today, the Command centre and My KPIs use (today.month_weeks)."""
    await T.load_calendar(ctx.db)
    return [{'no': w['no'], 'from': w['start'], 'to': w['end'],
             'workingDays': wdays(w['start'], w['end']),
             'label': w['label'], 'source': w['source']} for w in T.month_weeks(m)]


async def _week_containing(ctx: Ctx, d: date) -> dict:
    for w in await _weeks(ctx, month_start(d)):
        if w['from'] <= d <= w['to']:
            return w
    # a hand-made calendar that leaves the day out: fall back to the fixed weeks
    first = 1 if d.day <= 7 else 8 if d.day <= 14 else 15 if d.day <= 21 else 22
    lo = d.replace(day=first)
    hi = d.replace(day=first + 6) if first < 22 else month_end(d)
    return {'no': (first - 1) // 7 + 1, 'from': lo, 'to': hi, 'workingDays': wdays(lo, hi),
            'label': f'Wk {(first - 1) // 7 + 1}', 'source': 'rule'}


# ---------------------------------------------------------------- targets, seats, actuals

_kpi_id: list = []


async def _all_targets(ctx: Ctx) -> dict:
    """Every GEN_001 target of the area owners of the person's projects, read once per answer (one query, the owner
    list as a sub-query rather than hundreds of parameters)."""
    cached = getattr(ctx, '_plan_targets', None)
    if cached is not None:
        return cached
    out = {}
    ctx._target_values = tv = {}   # (employee, month) -> target_value, also for months with no uploaded plan
    if not _kpi_id:
        _kpi_id.append(await ctx.db.scalar(select(KPI.id).where(KPI.code == KPI_MI)))
    if _kpi_id[0] and ctx.tenders:
        owners = select(InstallAreaOwner.employee_id).where(InstallAreaOwner.tender_no.in_(ctx.tenders))
        q = select(KPITarget.employee_id, KPITarget.period_start, KPITarget.target_value, KPITarget.set_source,
                   KPITarget.plan_value, KPITarget.plan_source).where(
            KPITarget.kpi_id == _kpi_id[0], or_(KPITarget.target_value > 0, KPITarget.plan_value > 0),
            KPITarget.employee_id.in_(owners.scalar_subquery()))
        for e, m, v, src, pv, ps in (await ctx.db.execute(q)).all():
            if v is not None and float(v) > 0:
                tv[(e, month_start(m))] = float(v)
            # the plan as My KPIs shows it: the uploaded installation plan only, never the target (T.plan_value_of)
            pl = T.plan_value_of(v, pv, ps)
            if pl is not None:
                out[(e, month_start(m))] = (pl, 'UPLOAD' if (ps == 'UPLOAD' and pv and float(pv) > 0) else src,
                                            float(v) if v is not None else None)
    ctx._plan_targets = out
    return out


async def _targets(ctx: Ctx, emp_ids, lo: date, hi: date) -> dict:
    """{(employee id, month start): (value, set_source)} of GEN_001 targets for months in [lo, hi]."""
    ids = set(emp_ids)
    if not ids:
        return {}
    return {k: v for k, v in (await _all_targets(ctx)).items() if k[0] in ids and lo <= k[1] <= hi}


async def _hierarchy(ctx: Ctx) -> dict:
    """(tender, 'DIVISION'|'SUBDIVISION', code) -> {'CIRCLE': c, 'DIVISION': d} from the Location Master."""
    if not ctx.tenders:
        return {}
    rows = (await ctx.db.execute(select(LocationMaster.tender_no, LocationMaster.circle_code,
                                        LocationMaster.division_code, LocationMaster.subdivision_code).where(
        LocationMaster.tender_no.in_(ctx.tenders)))).all()
    up = {}
    for t, c, d, sd in rows:
        if d:
            up[(t, 'DIVISION', d)] = {'CIRCLE': c}
        if sd:
            up[(t, 'SUBDIVISION', sd)] = {'CIRCLE': c, 'DIVISION': d}
    return up


def _covers(area: tuple, tender: str, circle: str, division: str, subdiv: str) -> bool:
    level, code = area
    return {'PROJECT': True, 'CIRCLE': circle == code, 'DIVISION': division == code,
            'SUBDIVISION': subdiv == code}.get(level, False)


async def _seats(ctx: Ctx) -> list[dict]:
    """The seats in the person's scope: one per area owner and project (owners of several projects, like an EH, are
    left out of the per-project lists since their target cannot be split by project). Each seat knows its parent."""
    cached = getattr(ctx, '_plan_seats', None)
    if cached is not None:
        return cached
    pairs = await owners_in_scope(ctx)
    names = await area_names(ctx)
    up = await _hierarchy(ctx)
    per_emp = defaultdict(list)
    for o, e in pairs:
        per_emp[e.id].append((o, e))
    # how many projects each owner holds in all (not only inside the person's scope); the table is small, so it is
    # read whole rather than with hundreds of parameters
    n_tenders = dict((await ctx.db.execute(select(
        InstallAreaOwner.employee_id, func.count(func.distinct(InstallAreaOwner.tender_no))).group_by(
        InstallAreaOwner.employee_id))).all())
    ctx._plan_pairs = pairs
    seats = []
    for eid, rows in per_emp.items():
        if n_tenders.get(eid, 1) != 1:
            continue
        e = rows[0][1]
        t = rows[0][0].tender_no
        areas = sorted({(o.level, o.area_code or '') for o, _ in rows}, key=lambda a: (LEVEL_RANK[a[0]], a[1]))
        level = areas[0][0]
        areas = [a for a in areas if a[0] == level]
        an = [f'TN-{t}' if lv == 'PROJECT' else names.get((t, lv, c)) or next(
            (o.area_name for o, _ in rows if o.level == lv and o.area_code == c and o.area_name), c) for lv, c in areas]
        area_txt = an[0] + (f' and {len(an) - 1} more' if len(an) > 1 else '')
        seats.append({'id': f'{ROLE[level]}|{t}|{e.employee_code}', 'role': ROLE[level], 'level': level,
                      'tender': t, 'emp': e, 'areas': areas, 'areaNames': an, 'area': area_txt,
                      'label': f'{e.full_name}, {area_txt}', 'parent': None})
    seats.sort(key=lambda s: (LEVEL_RANK[s['level']], s['tender'], s['area']))

    def contains(parent: dict, child: dict) -> bool:
        if parent['tender'] != child['tender'] or LEVEL_RANK[parent['level']] >= LEVEL_RANK[child['level']]:
            return False
        lv, code = child['areas'][0]
        anc = up.get((child['tender'], lv, code), {})
        for plv, pcode in parent['areas']:
            if plv == 'PROJECT' or anc.get(plv) == pcode:
                return True
        return False
    for s in seats:
        cands = [p for p in seats if contains(p, s)]
        if cands:
            s['parent'] = max(cands, key=lambda p: LEVEL_RANK[p['level']])['id']
    ctx._plan_seats = seats
    return seats


async def _area_actuals(ctx: Ctx, lo: date, hi: date, tender: str | None = None) -> list[tuple]:
    """Installed meters (every WFM row) per (tender, circle, division, sub-division) in the person's areas, lo to hi."""
    from app.models.meter_sources import WfmDayArea as W
    q = select(W.tender_no, W.circle_code, W.division_code, W.subdivision_code, func.sum(W.rows)).where(
        W.work_date >= lo, W.work_date <= hi).group_by(W.tender_no, W.circle_code, W.division_code, W.subdivision_code
                                                       ).with_hint(W, 'WITH (NOLOCK)', 'mssql')
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    if tender is not None:
        q = q.where(W.tender_no == tender)
    return [(t, c or '', d or '', sd or '', int(n or 0)) for t, c, d, sd, n in (await ctx.db.execute(q)).all()]


def _seat_sum(seat: dict, rows: list[tuple]) -> int:
    return sum(n for t, c, d, sd, n in rows if t == seat['tender'] and any(
        _covers(a, t, c, d, sd) for a in seat['areas']))


def _top(seats: list[dict], tender: str) -> list[dict]:
    """Seats of a project with no parent seat in the scope (the CPM; else the circle seats; or the person's own)."""
    ids = {s['id'] for s in seats if s['tender'] == tender}
    return [s for s in seats if s['tender'] == tender and (s['parent'] is None or s['parent'] not in ids)]


def _plan_of(seat_list: list[dict], tg: dict, m: date) -> float | None:
    vals = [tg[(s['emp'].id, m)][0] for s in seat_list if (s['emp'].id, m) in tg]
    return sum(vals) if vals else None


async def _installs_by_day(ctx: Ctx, lo: date, hi: date, tender: str | None = None) -> dict[date, int]:
    """Every WFM row (valid or not) per day in the person's areas."""
    from app.models.meter_sources import WfmDayArea as W  # rows per day and area (not the millions of raw rows)
    q = select(W.work_date, func.sum(W.rows)).where(W.work_date >= lo, W.work_date <= hi).group_by(
        W.work_date).with_hint(W, 'WITH (NOLOCK)', 'mssql')
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    if tender is not None:
        q = q.where(W.tender_no == tender)
    return {d: int(n or 0) for d, n in (await ctx.db.execute(q)).all() if d}


def _project_name(p: dict) -> str:
    return f"{p['code']} {p['name']}" if p.get('name') and p['name'] != p['code'] else p['code']


def _not_mine(name: str, shape: dict) -> dict:
    return {**shape, 'message': f'Project {name} is not one of your projects.'}


# ---------------------------------------------------------------- meta

@route(r'meta')
async def meta(ctx: Ctx) -> dict:
    e = ctx.emp
    role = e.designation_code or ('admin' if ctx.basis == 'all' else None)
    cur = month_start(ctx.today)
    months = [_add_months(cur, i) for i in range(-6, 2)]
    out = {'user': {'username': e.username, 'name': e.full_name, 'role': role,
                    'roleLabel': ROLE_LABEL.get(role or '', 'Administrator' if ctx.basis == 'all' else role or ''),
                    'scope': {'basis': ctx.basis, 'level': ctx.top_level,
                              'areas': [{'tender': o.tender_no, 'level': o.level, 'code': o.area_code,
                                         'name': o.area_name} for o in ctx.owned]}},
           'companyName': 'Genus', 'projects': [], 'states': [], 'asOf': None, 'mode': 'live', 'sample': False,
           'imported': None, 'lastImport': None, 'defaultPeriod': 'month', 'settings': SETTINGS, 'agent': False,
           'today': ctx.today.isoformat(), 'curMonth': _ym(cur),
           'months': [{'id': _ym(m), 'label': f'{m:%b %Y}'} for m in months]}
    if ctx.none:
        return empty(ctx, **out)
    ps = await projects(ctx)
    out['projects'] = [{'id': p['id'], 'name': _project_name(p), 'code': p['code'], 'tender': p['tender_no'],
                        'discom': p['discom'], 'state': p['state']} for p in ps]
    out['states'] = sorted({p['state'] for p in ps if p['state']})
    ld = await latest_day(ctx)
    out['asOf'] = ld.isoformat() if ld else None
    codes = [p['code'] for p in ps]
    last = await ctx.db.scalar(select(func.max(MeterInstallBatch.created_at)).where(
        MeterInstallBatch.project_code.in_(codes))) if codes else None
    out['lastImport'] = last.isoformat() if last else None
    return out


# ---------------------------------------------------------------- year

async def _year_data(ctx: Ctx, fy: int):
    """Plans and actuals per month for this and last financial year, for the person's scope and per project."""
    lo, hi = date(fy - 1, 4, 1), date(fy + 1, 3, 31)
    seats = await _seats(ctx)
    own = await month_plans(ctx) if ctx.basis == 'seat' else {}
    tg = await _targets(ctx, [s['emp'].id for s in seats], lo, hi)
    per_project = {t: {m: _plan_of(_top(seats, t), tg, m) for m in _fy_months(fy - 1) + _fy_months(fy)}
                   for t in ctx.tenders}
    if own:
        plans = {m: own.get(m) for m in _fy_months(fy - 1) + _fy_months(fy)}
        plan_src = 'your own GEN_001 month targets'
    else:
        plans = {}
        for m in _fy_months(fy - 1) + _fy_months(fy):
            vals = [per_project[t][m] for t in ctx.tenders if per_project[t][m] is not None]
            plans[m] = sum(vals) if vals else None
        plan_src = 'the GEN_001 month targets of the project seats, added up'
    days = await daily(ctx, lo, hi)
    inst = await _installs_by_day(ctx, date(fy, 4, 1), hi)  # this year only
    # confirmed = a target a manager or admin set (not a sample DUMMY value), per project top seat and month
    confirmed = {t: {m: any(tg.get((s['emp'].id, m), (0, None))[1] in ('MANAGER', 'ADMIN', 'UPLOAD') for s in _top(seats, t))
                     for m in _fy_months(fy)} for t in ctx.tenders}
    return seats, tg, plans, plan_src, per_project, days, inst, confirmed


def _sum_days(days: dict, a: date, b: date) -> int:
    return sum(n for d, n in days.items() if a <= d <= b)


@route(r'year')
async def year(ctx: Ctx) -> dict:
    today = ctx.today
    yday = today - timedelta(days=1)
    fy = _fy(today)
    cur = month_start(today)
    base = {'fy': _fy_id(fy), 'label': _fy_label(fy), 'start': 4, 'startName': 'April', 'currentFy': _fy_id(fy),
            'current': True, 'today': today.isoformat(), 'yesterday': yday.isoformat(), 'curMonth': _ym(cur),
            'quarter': _quarter(cur), 'monthOfYear': ((cur.month - 4) % 12) + 1, 'mode': 'live', 'sample': False,
            'full': True, 'projects': [], 'phasingKind': 'month targets', 'months': [], 'quarters': [], 'ytd': {},
            'toYesterday': {}, 'year': {}, 'last': {'available': False, 'text': 'No data for last year.'},
            'record': None, 'notes': [], 'years': []}
    if ctx.none:
        return empty(ctx, **base)
    seats, tg, plans, plan_src, per_project, days, inst, confirmed = await _year_data(ctx, fy)
    ps = await projects(ctx)
    months = []
    for i, m in enumerate(_fy_months(fy)):
        me = month_end(m)
        good = _sum_days(days, m, me)
        ndays = sum(1 for d, n in days.items() if m <= d <= me and n > 0)
        has = ndays > 0
        p = _r(plans.get(m))
        months.append({'month': _ym(m), 'name': f'{m:%B %Y}', 'short': f'{m:%b %Y}', 'position': i + 1,
                       'quarter': _quarter(m), 'state': 'future' if m > cur else 'open', 'ended': me < today,
                       'closed': False, 'closeV': None, 'phasing': p, 'plan': p,
                       'planLocked': sum(1 for t in ctx.tenders if confirmed[t][m]), 'planOf': len(ctx.tenders),
                       'actual': {'good': good, 'installs': _sum_days(inst, m, me), 'days': ndays,
                                  'source': 'rows', 'v': None} if has else None, 'scores': None})
    by = {x['month']: x for x in months}

    def block(ms: list[date], upto: date | None = None) -> dict:
        ph = [plans.get(m) for m in ms if plans.get(m) is not None]
        acts = [by[_ym(m)]['actual'] for m in ms if by[_ym(m)]['actual']]
        out = {'phasing': _r(sum(ph)) if ph else None, 'plan': _r(sum(ph)) if ph else None, 'planMonths': len(ph),
               'actual': sum(a['good'] for a in acts) if acts else None,
               'installs': sum(a['installs'] for a in acts) if acts else None, 'monthsWithData': len(acts)}
        out['gap'] = None if out['phasing'] is None else out['phasing'] - (out['actual'] or 0)
        return out
    quarters = []
    for q in range(4):
        ms = _fy_months(fy)[q * 3:q * 3 + 3]
        quarters.append({'q': f'Q{q + 1}', 'label': f'Q{q + 1} {_fy_label(fy)}', 'months': [_ym(m) for m in ms],
                         **block(ms)})
    ended = [m for m in _fy_months(fy) if m < cur]
    ytd = {'through': _ym(ended[-1]) if ended else None, 'months': len(ended), **block(ended)}
    # to yesterday: ended months in full, this month pro rata by working days to yesterday
    ty_ph = sum(plans[m] for m in ended if plans.get(m) is not None)
    any_ph = any(plans.get(m) is not None for m in ended)
    note = None
    if plans.get(cur) is not None and yday >= cur:
        done_wd, all_wd = wdays(cur, yday), T.month_wdays(cur)
        ty_ph += plans[cur] * done_wd / all_wd if all_wd else 0
        any_ph = True
        note = f"This month's plan is counted pro rata: {done_wd} of {all_wd} working days."
    ty_act = _sum_days(days, date(fy, 4, 1), yday)
    toy = {'through': yday.isoformat(), 'phasing': _r(ty_ph) if any_ph else None, 'phasingNote': note,
           'actual': ty_act, 'installs': _sum_days(inst, date(fy, 4, 1), yday)}
    toy['gap'] = None if toy['phasing'] is None else toy['phasing'] - ty_act
    whole = block(_fy_months(fy))
    left_months = len([m for m in _fy_months(fy) if m >= cur])
    target = whole['phasing']
    gap = None if target is None else target - (whole['actual'] or 0)
    yr = {'target': target, 'targetKind': 'month targets', 'phasing': target, 'plan': target,
          'actual': whole['actual'], 'installs': whole['installs'], 'monthsWithData': whole['monthsWithData'],
          'gap': gap, 'remainingMonths': left_months,
          'rateNeeded': _r(max(gap, 0) / left_months) if gap is not None and left_months else None,
          'rateNote': f'{left_months} month{"s" if left_months != 1 else ""} left, counting this one.'}
    # last year
    lfy = fy - 1
    l_act = _sum_days(days, date(lfy, 4, 1), date(fy, 3, 31))
    l_plan = [plans.get(m) for m in _fy_months(lfy) if plans.get(m) is not None]
    try:
        same_day = yday.replace(year=yday.year - 1)
    except ValueError:
        same_day = yday - timedelta(days=365)
    last = {'fy': _fy_id(lfy), 'label': _fy_label(lfy), 'available': l_act > 0,
            'text': 'No installations in your areas last year.' if not l_act else None,
            'ytd': _sum_days(days, date(lfy, 4, 1), _add_months(cur, -12) - timedelta(days=1)) if l_act else None,
            'toSameDay': _sum_days(days, date(lfy, 4, 1), same_day) if l_act else None,
            'target': _r(sum(l_plan)) if l_plan else None, 'whole': l_act or None}
    # best month ever in the data read (two years)
    per_month = defaultdict(int)
    for d, n in days.items():
        per_month[month_start(d)] += n
    best = max(per_month.items(), key=lambda x: x[1], default=None)
    record = {'good': best[1], 'month': _ym(best[0]),
              'text': f'Best month: {best[1]:,} installed in {best[0]:%B %Y}'} if best and best[1] else None
    projs = []
    for p in ps:
        t = p['id']
        tot = [per_project[t][m] for m in _fy_months(fy) if per_project[t][m] is not None]
        n_conf = sum(1 for m in _fy_months(fy) if confirmed[t][m])
        projs.append({'id': t, 'name': _project_name(p), 'status': 'none', 'approved': None, 'pending': None,
                      'derived': {'known': bool(tot), 'target': _r(sum(tot)) if tot else None,
                                  'label': 'the sum of the GEN_001 month targets of the project seat',
                                  'reason': f'{len(tot)} of 12 months have a target; {n_conf} set by a manager'
                                  if tot else 'No GEN_001 month target for this project in the year'},
                      'kind': 'month targets'})
    no_data = [m['short'] for m in months if m['ended'] and not m['actual']]
    notes = [f'Plan = {plan_src} (KPI GEN_001). No annual plan is entered or approved in this system, so the '
             'phasing is the month targets.',
             'Actual = installed meters: every row of the WFM data in your areas, valid or not; installs = '
             'every WFM row, valid or not.',
             'Months are not opened or closed in this system; every month reads as open.']
    if no_data:
        notes.append(f'{len(no_data)} ended month{"s" if len(no_data) > 1 else ""} of this year '
                     f'{"have" if len(no_data) > 1 else "has"} no data: {", ".join(no_data)}. Nothing is filled in.')
    ld = max((d for d, n in days.items() if n > 0), default=None)
    if ld:
        notes.append(f'Installations are read to {ld:%d %b %Y}, the newest day with data in your areas.')
    return {**base, 'projects': projs, 'months': months, 'quarters': quarters, 'ytd': ytd, 'toYesterday': toy,
            'year': yr, 'last': last, 'record': record, 'notes': notes,
            'years': (await year_list(ctx))['years']}


@route(r'year-list')
async def year_list(ctx: Ctx) -> dict:
    fy = _fy(ctx.today)
    base = {'start': 4, 'startName': 'April', 'current': _fy_id(fy), 'years': []}
    if ctx.none:
        return empty(ctx, **base)
    q = select(func.min(D.work_date), func.max(D.work_date)).where(D.valid_mi > 0)
    w = ctx.area_filter()
    if w is not None:
        q = q.where(w)
    first, last = (await ctx.db.execute(q)).one()
    seats = await _seats(ctx)
    ids = [s['emp'].id for s in seats] + ([ctx.emp.id] if ctx.basis == 'seat' else [])
    tg = await _targets(ctx, ids, date(2000, 1, 1), date(2100, 1, 1))
    fys = {fy}
    if first:
        fys |= set(range(_fy(first), _fy(last) + 1))
    fys |= {_fy(m) for _, m in tg}
    years = []
    for y in sorted(fys):
        a, b = date(y, 4, 1), date(y + 1, 3, 31)
        mine = [(k, v) for k, v in tg.items() if a <= k[1] <= b]
        years.append({'fy': _fy_id(y), 'label': _fy_label(y), 'current': y == fy,
                      'hasRows': bool(first and first <= b and last >= a), 'plans': len(mine),
                      'approved': sum(1 for _, v in mine if v[1] in ('MANAGER', 'ADMIN')),
                      'opened': None, 'closed': None})
    return {**base, 'years': years,
            'note': 'Plans = GEN_001 month targets in your areas; approved = set by a manager or admin (the others '
                    'are sample values). Years are not opened or closed in this system.'}


@route(r'year-open')
async def year_open(ctx: Ctx) -> dict:
    fy = _fy(ctx.today)
    base = {'fy': _fy_id(fy), 'label': _fy_label(fy), 'first': f'{fy}-04', 'items': [], 'ready': False, 'open': [],
            'record': None, 'scoped': ctx.basis == 'seat', 'can': {}, 'minReason': None}
    if ctx.none:
        return empty(ctx, **base)
    ms = _fy_months(fy)
    seats = await _seats(ctx)
    tg = await _targets(ctx, [s['emp'].id for s in seats], ms[0], ms[-1])
    ps = {p['id']: p for p in await projects(ctx)}
    items = []
    # 1. month targets for every month for each project
    det, missing = [], 0
    for t in ctx.tenders:
        n = sum(1 for m in ms if _plan_of(_top(seats, t), tg, m) is not None)
        missing += n < 12
        det.append(f"{ps[t]['code'] if t in ps else 'TN-' + t}: {n} of 12 months have a target")
    items.append({'id': 'targets', 'kind': 'decide', 'label': 'Month targets (GEN_001) set for every month of the year',
                  'status': 'done' if not missing else 'todo',
                  'reason': f'{missing} of {len(ctx.tenders)} projects without a target for every month.'
                  if missing else 'Every project has a target for each month.', 'detail': det})
    # 2. targets set by a manager, not sample values
    vals = [v for (e, m), v in tg.items()]
    dummy = sum(1 for v in vals if v[1] not in ('MANAGER', 'ADMIN'))
    items.append({'id': 'confirmed', 'kind': 'review', 'label': 'Targets set by managers (not sample values)',
                  'status': 'done' if vals and not dummy else 'review',
                  'reason': (f'{dummy} of {len(vals)} seat targets of the year are sample values until a manager '
                             'sets them.') if dummy else ('All seat targets were set by a manager or admin.' if vals
                                                          else 'No seat target for the year.'), 'detail': []})
    # 3. every area has an owner
    names = await area_names(ctx)
    owned = {(s['tender'], lv, c) for s in seats for lv, c in s['areas']}
    pairs = getattr(ctx, '_plan_pairs', None) or await owners_in_scope(ctx)
    owned |={(o.tender_no, o.level, o.area_code) for o, _ in pairs}
    in_scope = set()
    min_rank = LEVEL_RANK[ctx.top_level] if ctx.top_level else 1
    lm =(await ctx.db.execute(select(LocationMaster.tender_no, LocationMaster.circle_code,
                                      LocationMaster.division_code, LocationMaster.subdivision_code).where(
        LocationMaster.tender_no.in_(ctx.tenders), LocationMaster.is_active == True))).all()  # noqa: E712
    for t, c, d, sd in lm:
        if ctx.basis == 'seat' and not any(o.tender_no == t and _covers((o.level, o.area_code), t, c, d, sd)
                                           for o in ctx.owned):
            continue
        for lv, code in (('CIRCLE', c), ('DIVISION', d), ('SUBDIVISION', sd)):
            if code and LEVEL_RANK[lv] >= min_rank:
                in_scope.add((t, lv, code))
    free = sorted(a for a in in_scope if a not in owned)
    items.append({'id': 'holders', 'kind': 'review', 'label': 'Every area has an owner (seat holder)',
                  'status': 'done' if not free else 'review',
                  'reason': f'{len(free)} of {len(in_scope)} circles, divisions and sub-divisions in your areas have '
                            'no owner in Setup > Installation Data > Area owners.' if free else
                            'Every circle, division and sub-division in your areas has an owner.',
                  'detail': [f"TN-{t} {lv.title().replace('Subdivision', 'Sub-division')} {names.get((t, lv, c), c)}"
                             for t, lv, c in free]})
    # 4. week calendar
    rule = await ctx.db.scalar(select(func.count()).select_from(WeekCalendarRule))
    hand = await ctx.db.scalar(select(func.count()).select_from(WeekCalendarWeek).where(
        WeekCalendarWeek.month >= _ym(ms[0]), WeekCalendarWeek.month <= _ym(ms[-1])))
    items.append({'id': 'calendar', 'kind': 'decide', 'label': 'Week calendar for the year',
                  'status': 'done' if rule or hand else 'notset',
                  'reason': (f'Set in Administration{f"; {hand} weeks set by hand" if hand else ""}.') if rule or hand
                  else 'Not set: the default weeks apply (1-7, 8-14, 15-21, 22-end; Monday to Saturday).',
                  'detail': []})
    open_ = [i['id'] for i in items if i['status'] in ('todo', 'notset')]
    return {**base, 'items': items, 'ready': not open_, 'open': open_,
            'message': 'Scoring weights and bands, cohorts and hindrance day targets are not part of the year '
                       'opening in this system, so they are not listed. The year is not opened or closed here.'}


@route(r'year-annual/(?P<project>[^/]+)')
async def year_annual(ctx: Ctx, project: str) -> dict:
    fy = _fy(ctx.today)
    ms = _fy_months(fy)
    cur = month_start(ctx.today)
    base = {'fy': _fy_id(fy), 'label': _fy_label(fy), 'project': project, 'projectName': project, 'start': 4,
            'months': [{'month': _ym(m), 'name': f'{m:%B %Y}', 'quarter': _quarter(m), 'closed': False} for m in ms],
            'entry': None, 'staleEntry': None,
            'derived': {'known': False, 'label': None, 'reason': 'No month targets.', 'phasing': {}, 'target': None},
            'contract': {'known': False, 'messages': []}, 'closedYear': False, 'can': {'submit': False, 'approve': False},
            'rev': 0}
    if ctx.none:
        return empty(ctx, **base)
    if project not in ctx.tenders:
        return _not_mine(project, base)
    ps = {p['id']: p for p in await projects(ctx)}
    seats = await _seats(ctx)
    top = _top(seats, project)
    tg = await _targets(ctx, [s['emp'].id for s in top], ms[0], ms[-1])
    ph = {_ym(m): _r(_plan_of(top, tg, m)) for m in ms}
    ph = {k: v for k, v in ph.items() if v is not None}
    who = ', '.join(f"{s['emp'].full_name} ({s['role']})" for s in top) or 'no seat'
    from app.models.meter_sources import WfmDayArea as W
    days = await daily(ctx, ms[0], ms[-1], W.tender_no == project)
    actual = {}
    for d, n in days.items():
        actual[_ym(month_start(d))] = actual.get(_ym(month_start(d)), 0) + n
    return {**base, 'projectName': _project_name(ps[project]),
            'derived': {'known': bool(ph), 'label': f'GEN_001 month targets of {who}',
                        'reason': None if ph else f'No GEN_001 month target is set for {who} in {_fy_label(fy)}.',
                        'phasing': ph, 'target': sum(ph.values()) if ph else None},
            'actual': actual, 'curMonth': _ym(cur),
            'contract': {'known': False, 'messages': [], 'reason': 'No contract scope, delivered-before or end date '
                                                                   'is recorded in the system for this project.'},
            'scoped': ctx.basis == 'seat' and not any(o.level == 'PROJECT' and o.tender_no == project for o in ctx.owned),
            'message': 'No annual plan is entered or approved in this system: the months are the GEN_001 month '
                       'targets. Contract scope and end date are not recorded.'}


# ---------------------------------------------------------------- month plan

@route(r'plan/(?P<project>[^/]+?)-(?P<month>\d{4}-\d{2})')
async def month_plan(ctx: Ctx, project: str, month: str) -> dict:
    m = _parse_ym(month)
    today = ctx.today
    base = {'project': project, 'month': month, 'projectName': project, 'scoped': False,
            'requirement': {'known': False, 'required': None, 'scope': None, 'done': None, 'end': None,
                            'workingDaysInMonth': None, 'remainingWorkingDays': None, 'left': None,
                            'basis': None, 'reason': None, 'frozen': False},
            'floor': None, 'seats': [], 'versions': [], 'returned': [], 'sentBack': None, 'locked': None,
            'targets': None, 'pending': None, 'can': {}, 'readOnlyNote': None, 'mode': 'live',
            'today': today.isoformat(), 'rev': 0, 'live': True, 'summary': None, 'weeks': []}
    if ctx.none:
        return empty(ctx, **base)
    if m is None or project not in ctx.tenders:
        return _not_mine(project, base) if m else {**base, 'message': f'"{month}" is not a month.'}
    me = month_end(m)
    ps = {p['id']: p for p in await projects(ctx)}
    seats = [s for s in await _seats(ctx) if s['tender'] == project]
    tg = await _targets(ctx, [s['emp'].id for s in seats], m, m)
    hi = min(me, today)
    rows = await _area_actuals(ctx, m, hi, project) if hi >= m else []
    from app.models.meter_sources import WfmDayArea as W
    days = await daily(ctx, m, hi, W.tender_no == project) if hi >= m else {}
    as_of = max((d for d, n in days.items() if n > 0), default=None)
    wd_month = T.month_wdays(m)   # the Month calendar's total for the month (override, else counted)
    # read to today (a past month: its last day; a future month: nothing elapsed), as My KPIs and Today read it
    anchor = me if me < today else max(m, today)
    thr = T.done_through(anchor, days)
    td_wd = wdays(m, thr) if thr >= m else 0
    out_seats, trows = [], {}
    for s in seats:
        t = tg.get((s['emp'].id, m))
        act = _seat_sum(s, rows) if hi >= m else None
        if t:
            trows[s['id']] = _r(t[0])
        out_seats.append({'id': s['id'], 'role': s['role'], 'parent': s['parent'], 'label': s['label'],
                          'name': s['emp'].full_name, 'employeeCode': s['emp'].employee_code, 'area': s['area'],
                          'areaNames': list(s['areaNames']), 'share': None, 'target': _r(t[0]) if t else None,
                          'targetSource': (t[1] or 'calculated') if t else None, 'actual': act,
                          'targetValue': _r(t[2]) if t and len(t) > 2 and t[2] is not None else None,
                          'planToDate': _r(t[0] * td_wd / wd_month) if t and wd_month else None})
    top = _top(seats, project)
    plan = _plan_of(top, tg, m)
    tvs = getattr(ctx, '_target_values', {}) or {}
    tvals = [tvs[(s['emp'].id, m)] for s in top if (s['emp'].id, m) in tvs]
    target = sum(tvals) if tvals else None
    # the shared period figures (today.period_block): the same plan, actual, rates as Today and My KPIs
    blk = T.period_block('month', anchor, days, {m: plan} if plan else {}, {m: target} if target else None)
    actual = blk['actual'] if hi >= m else None
    done_wd = td_wd
    left_wd = wdays(thr + timedelta(days=1), me)
    before = await ctx.db.scalar(select(func.sum(W.rows)).where(
        W.tender_no == project, W.work_date < m, *([ctx.area_filter(W)] if ctx.area_filter(W) is not None else [])))
    summary = {'plan': _r(plan), 'planFrom': ', '.join(f"{s['emp'].full_name} ({s['role']})" for s in top) or None,
               'target': _r(target), 'pctOfTarget': blk['targetPct'] if actual is not None else None,
               'actual': actual, 'asOf': as_of.isoformat() if as_of else None, 'through': blk['through'],
               'planToDate': blk['planToDate'], 'pctToDate': blk['pctToDate'] if actual is not None else None,
               'pctOfMonth': blk['pct'] if actual is not None else None,
               'workingDays': wd_month, 'workingDaysDone': done_wd, 'workingDaysLeft': left_wd,
               'perDay': (blk['current'] or {}).get('perDay') if actual is not None else None,
               'askPerDay': (blk['required'] or {}).get('perDay'),
               'askBasis': blk.get('basis'),   # 'plan', or 'target' when no plan is uploaded for the month
               'deliveredBefore': int(before or 0)}
    weeks = []
    ws = await _weeks(ctx, m)
    for w in ws:
        wp = plan * w['workingDays'] / wd_month if plan and wd_month else None
        started = w['from'] <= hi
        wa = _sum_days(days, w['from'], w['to']) if started else None
        weeks.append({'no': w['no'], 'label': w['label'], 'from': w['from'].isoformat(), 'to': w['to'].isoformat(),
                      'workingDays': w['workingDays'], 'plan': _r(wp), 'actual': wa,
                      'pct': round(wa * 100 / wp, 1) if wp and wa is not None else None,
                      'state': 'future' if w['from'] > today else 'current' if w['to'] >= today else 'past'})
    n_dummy = sum(1 for s in out_seats if s['targetSource'] == 'DUMMY')
    scoped = ctx.basis == 'seat' and not any(o.level == 'PROJECT' and o.tender_no == project for o in ctx.owned)
    return {**base, 'projectName': _project_name(ps[project]), 'scoped': scoped,
            'requirement': {**base['requirement'], 'done': summary['deliveredBefore'],
                            'workingDaysInMonth': wd_month, 'remainingWorkingDays': left_wd,
                            'basis': {'kind': 'targets', 'text': 'Each seat\'s plan is its GEN_001 month target; the '
                                      'project plan is the target of its top seat in your view'
                                      f" ({summary['planFrom'] or 'none'})."},
                            'reason': 'No contract scope or end date is recorded in the system, so there is no '
                                      'contract requirement.'},
            'seats': out_seats,
            'targets': {'v': None, 'seats': len(trows), 'rows': trows, 'source': 'GEN_001'} if trows else None,
            'readOnlyNote': NOT_RECORDED_PLAN + (f' {n_dummy} of {len(out_seats)} seat targets are sample values '
                                                 'until a manager sets them.' if n_dummy else ''),
            'summary': summary, 'weeks': weeks,
            'weekRule': 'the week calendar set in Administration' if ws and ws[0]['source'] == 'calendar'
            else 'fixed weeks 1-7, 8-14, 15-21, 22-end',
            'message': None if seats else 'No seat of this project is in your area.'}


# ---------------------------------------------------------------- next week

CONSTRAINTS = ('manpower', 'material', 'sites')


def _num(v):
    if isinstance(v, dict):
        v = v.get('expected')
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def _roll(areas: list[dict]) -> dict:
    plans = [a['plan']['meters'] for a in areas if a['plan']['meters'] is not None]
    paces = [a['pace']['expected'] for a in areas if a['pace'] and a['pace']['expected'] is not None]
    out = {'areas': len(areas), 'plan': sum(plans) if plans else None, 'planAreas': len(plans), 'achievable': None,
           'reported': 0, 'unreported': len(areas), 'gap': None, 'onPlan': None, 'atRisk': None, 'short': None,
           'byConstraint': {}, 'manpower': None, 'material': None, 'materialAreas': 0, 'sites': None,
           'sitesAreas': 0, 'pace': sum(paces) if paces else None,
           'actualThisWeek': sum(a['actualThisWeek'] or 0 for a in areas)}
    given = [a for a in areas if a.get('stored')]
    if not given:
        return out
    ach = [a['achievable'] for a in given if a['achievable'] is not None]
    gaps = [a['gap'] for a in given if a['gap'] is not None]
    mps = [a['manpower'] for a in given if isinstance(a['manpower'], dict)]
    mp = {k: _r(sum(_num(m.get(k)) for m in mps)) if all(_num(m.get(k)) is not None for m in mps) else None
          for k in ('low', 'expected', 'high')} if mps else None
    if mp is not None:
        mp['areas'] = len(mps)
    mat = [_num(a['material']) for a in given if _num(a['material']) is not None]
    sit = [_num(a['sites']) for a in given if _num(a['sites']) is not None]
    rep = sum(1 for a in given if (a.get('readiness') or {}).get('reported'))
    gp = [a['plan']['meters'] for a in given if a['achievable'] is not None and a['plan']['meters'] is not None]
    out.update(achievable=_r(sum(ach)) if ach else None, gap=_r(sum(gaps)) if gaps else None,
               planGiven=sum(gp) if gp else None, areasGiven=len(ach),
               onPlan=sum(1 for a in given if a['status'] == 'on-plan'),
               atRisk=sum(1 for a in given if a['status'] == 'at-risk'),
               short=sum(1 for a in given if a['status'] == 'short'),
               byConstraint={k: sum(1 for a in given if a['binding'] == k) for k in CONSTRAINTS},
               manpower=mp, material=_r(sum(mat)) if mat else None, materialAreas=len(mat),
               sites=_r(sum(sit)) if sit else None, sitesAreas=len(sit), reported=rep, unreported=len(areas) - rep)
    return out


def _key(v) -> str:
    return ' '.join(str(v or '').lower().replace('_', ' ').replace('-', ' ').split())


def _stored_areas(payload) -> tuple[dict, dict]:
    """Stored readiness areas and reporting rows of the `forward` payload, by (project, area) key."""
    areas, reps = {}, {}
    if not isinstance(payload, dict):
        return areas, reps
    lst = list(payload.get('areas') or [])
    for p in payload.get('projects') or []:
        if isinstance(p, dict):
            lst += [{**a, 'project': a.get('project') or p.get('project')} for a in p.get('areas') or []
                    if isinstance(a, dict)]
    for a in lst:
        if isinstance(a, dict):
            for name in (a.get('seat'), a.get('circle'), a.get('area')):
                if name:
                    areas[(_key(a.get('project')).removeprefix('tn '), _key(name))] = a
    for r in (payload.get('reporting') or {}).get('list') or []:
        if isinstance(r, dict) and r.get('circle'):
            reps[(_key(r.get('project')).removeprefix('tn '), _key(r['circle']))] = r
    return areas, reps


def _apply_stored(area: dict, st: dict, rules: dict) -> None:
    """Fill an area's readiness parts (manpower, material, sites ...) from the stored payload and work out what it can
    achieve: the smallest of the constraints given, against the plan from the targets."""
    area.update(stored=True, manpower=st.get('manpower'), material=st.get('material'), sites=st.get('sites'),
                crewsReported=st.get('crewsReported'), readiness=st.get('readiness') or area['readiness'],
                message=st.get('message') or '')
    vals = {k: _num(st.get(k)) for k in CONSTRAINTS}
    vals = {k: v for k, v in vals.items() if v is not None}
    if not vals:
        return
    binding = min(vals, key=vals.get)
    ach = _r(vals[binding])
    plan = area['plan']['meters']
    area.update(achievable=ach, binding=binding if plan is None or ach < plan else None)
    if plan:
        r = ach / plan
        area['gap'] = max(plan - ach, 0)
        area['status'] = 'on-plan' if r >= rules['onPlan'] else 'at-risk' if r >= rules['atRisk'] else 'short'
        if area['gap'] > 0:
            area['todo'] = st.get('todo') or f"{binding.title()} short by {area['gap']:,} meters"


@route(r'forward')
async def forward(ctx: Ctx) -> dict:
    today = ctx.today
    cw = await _week_containing(ctx, today)
    nw = await _week_containing(ctx, cw['to'] + timedelta(days=1))
    ndays = [nw['from'] + timedelta(days=i) for i in range((nw['to'] - nw['from']).days + 1)]
    ndays = [d for d in ndays if T.working(d)]
    base = {'week': nw['from'].isoformat(), 'weekEnd': nw['to'].isoformat(), 'weekLabel': f"{nw['label']}, {nw['from']:%B %Y}",
            'days': [d.isoformat() for d in ndays], 'isNext': True,
            'weeks': {'current': cw['from'].isoformat(), 'next': nw['from'].isoformat()},
            'today': today.isoformat(), 'asOf': None, 'mode': 'live', 'sample': False, 'all': _roll([]),
            'projects': [], 'areaCount': 0,
            'reporting': {'areas': 0, 'complete': None, 'partial': None, 'none': None, 'list': []},
            'rules': {'onPlan': SETTINGS['green'], 'atRisk': SETTINGS['amber'], 'workingDays': nw['workingDays'],
                      'weeksUsed': 4, 'rosteredWithin': None},
            'me': {'username': ctx.emp.username, 'role': ctx.emp.designation_code, 'canReport': False, 'fields': []},
            'live': True, 'rev': 0}
    if ctx.none:
        return empty(ctx, **base)
    ld = await latest_day(ctx)
    base['asOf'] = ld.isoformat() if ld else None
    seats = await _seats(ctx)
    want = CHILD.get(ctx.top_level or 'PROJECT', 'CIRCLE')
    if ctx.top_level == 'SUBDIVISION':
        want = 'SUBDIVISION'
    areas_seats = []
    for t in ctx.tenders:
        mine = [s for s in seats if s['tender'] == t and s['level'] == want]
        areas_seats += mine or _top(seats, t)
    months = sorted({month_start(nw['from']), month_start(nw['to'])})
    tg = await _targets(ctx, [s['emp'].id for s in areas_seats], months[0], months[-1])
    # pace: valid installs per working day over the 4 weeks to the newest day with data
    pace_rows, p_lo = [], None
    if ld:
        p_lo = ld - timedelta(days=27)
        pace_rows = await _area_actuals(ctx, p_lo, ld)
    p_wd = wdays(p_lo, ld) if ld else 0
    cw_rows = await _area_actuals(ctx, cw['from'], min(cw['to'], today))
    ps = {p['id']: p for p in await projects(ctx)}
    payload, st_source = None, None
    if stored_with_source:  # last database read of this answer, so a failing store cannot break the rest
        try:
            payload, st_source = await stored_with_source(ctx, 'forward')
        except Exception:  # noqa: BLE001  (e.g. the dk_page_data table not created yet)
            await ctx.db.rollback()
    st_areas, st_reps = _stored_areas(payload)
    rules = base['rules']
    reporting = []
    by_project = defaultdict(list)
    for s in areas_seats:
        mm = []
        meters = 0.0
        has = False
        for m in months:
            a, b = max(nw['from'], m), min(nw['to'], month_end(m))
            dd, inm = wdays(a, b), T.month_wdays(m)
            t = tg.get((s['emp'].id, m))
            mm.append({'month': _ym(m), 'days': dd, 'inMonth': inm, 'target': _r(t[0]) if t else None})
            if t and inm:
                meters += t[0] * dd / inm
                has = True
        got = _seat_sum(s, pace_rows) if pace_rows else 0
        per_day = got / p_wd if p_wd else None
        p = ps.get(s['tender'], {})
        area = {'project': s['tender'], 'projectName': _project_name(p) if p else s['tender'],
                'state': p.get('state') or '–', 'circle': s['area'], 'owner': s['emp'].full_name, 'role': s['role'],
                'seat': s['id'], 'workingDays': nw['workingDays'],
                'plan': {'meters': _r(meters) if has else None, 'source': 'targets' if has else None,
                         'sourceText': f"GEN_001 month target of {s['emp'].full_name} over the month's working days"
                         if has else f"No GEN_001 target of {s['emp'].full_name} for {', '.join(f'{m:%b %Y}' for m in months)}",
                         'months': mm},
                'pace': {'perDay': round(per_day, 1), 'days': p_wd, 'from': p_lo.isoformat(), 'to': ld.isoformat(),
                         'expected': _r(per_day * nw['workingDays'])} if per_day is not None else None,
                'actualThisWeek': _seat_sum(s, cw_rows),
                'manpower': None, 'material': None, 'sites': None, 'crewsReported': None,
                'readiness': {'reported': False, 'note': 'Not recorded in the system'},
                'achievable': None, 'gap': None, 'binding': None, 'status': None, 'todo': None,
                'message': 'Manpower, material and site readiness are not recorded in the system.'}
        keys = [(t, _key(n)) for t in (_key(s['tender']), _key(p.get('code')).removeprefix('tn '))
                for n in [s['id'], s['area'], *s['areaNames']]]
        st = next((st_areas[k] for k in keys if k in st_areas), None)
        if st is not None:
            _apply_stored(area, st, rules)
        rep = next((st_reps[k] for k in keys if k in st_reps), None)
        if rep is not None:
            reporting.append({**rep, 'project': s['tender'], 'projectName': area['projectName'],
                              'state': area['state'], 'circle': s['area']})
        by_project[s['tender']].append(area)
    out_projects = []
    for t in ctx.tenders:
        ar = by_project.get(t, [])
        if not ar:
            continue
        p = ps.get(t, {})
        states = defaultdict(list)
        for a in ar:
            states[a['state']].append(a)
        out_projects.append({'project': t, 'name': _project_name(p) if p else t, 'rollup': _roll(ar),
                             'states': [{'state': k, 'rollup': _roll(v)} for k, v in sorted(states.items())]
                             if len(states) > 1 else [], 'areas': ar})
    all_areas = [a for p in out_projects for a in p['areas']]
    n_st = sum(1 for a in all_areas if a.get('stored'))
    how = ('The plan is each seat\'s GEN_001 month target spread over the working days; the pace is its valid '
           'installations per working day in the last 4 weeks with data.')
    if n_st:
        complete = sum(1 for r in reporting if r.get('complete'))
        rep = {'areas': len(all_areas), 'complete': complete,
               'partial': sum(1 for r in reporting if not r.get('complete') and any(r.get(k) for k in ('material', 'sites', 'crews'))),
               'none': len(all_areas) - sum(1 for r in reporting if any(r.get(k) for k in ('material', 'sites', 'crews'))),
               'list': reporting,
               'note': None if reporting else 'No readiness report is stored for these areas.'}
        src = {'UPLOAD': 'uploaded by a manager or admin', 'SAMPLE': 'sample values, until real ones are uploaded'
               }.get(st_source, st_source)
        msg = (f'Manpower, material and site readiness of {n_st} of {len(all_areas)} areas come from the readiness '
               f'data stored for this page{f" ({src})" if src else ""}; the system does not record them itself. '
               + ('The other areas have none. ' if n_st < len(all_areas) else '') + how)
    else:
        rep = {'areas': len(all_areas), 'complete': None, 'partial': None, 'none': None, 'list': [],
               'note': 'Readiness (material, sites, crews) is not reported in this system.'}
        msg = ('Manpower, material and site readiness are not recorded in the system, so what each area can achieve '
               'next week and which constraint binds cannot be worked out. ' + how)
    return {**base, 'all': _roll(all_areas), 'projects': out_projects, 'areaCount': len(all_areas),
            'reporting': rep, 'areaLevel': want, 'storedAreas': n_st, 'message': msg}
