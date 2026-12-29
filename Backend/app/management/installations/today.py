"""Today (the DK scoreboard and "Next for you") from the real WFM installations, for the signed-in person.

The answers have the same shape as Genus_dk's GET /api/cc/scoreboard and /api/cc/nudges (the files in
Frontend/public/dk-data are saved answers of those), so the Today page draws them unchanged.

Whose figures: the areas the person owns in install_area_owner (EH -> projects, CPM -> project, CI -> circle,
DI -> division, SDI -> sub-division). A person with no area but with installation access (an admin) reads every
project. Anyone else gets basis "none" and a message.

Rules, as DK words them:
  * WTD / MTD / QTD / YTD are the periods of the real today (or of the picked End Date), as My KPIs and the project
    summary read them: the week of the Week calendar master (Setup), the month, the financial-year quarter and the
    financial year. The "Today" figures and the game read the newest day with valid installations (asOf).
  * Actual = installed meters (every WFM row, wfm_mi_day_area.rows) in the areas, period start to the day read
    (0 when none are reported yet). Nothing is generated.
  * Plan = the GEN_001 month plan My KPIs measures against (plan_value_of: the uploaded installation plan, else the
    target); Target = the target alone. With none of their own, the sum of those of the people who own the areas
    under theirs, at the highest level that has any. A period's plan: period_plan (month = the month plan, week =
    its share by working days, quarter / year = the month plans to date), NOT pro-rated to date; the plan to date
    (the pace) is given beside it.
  * Working days: the Week calendar's weekly off days (the same rule as app/services/periods.py).
  * Current rate = actual / working days elapsed; required rate = (whole-period plan - actual) / working days left.
    The real today counts as a day left until its figures arrive (done_through).
period_block is the one place these figures are worked out; Today, the DK Command centre / Overview / Briefing /
Scoreboard (dk_live/performance.py) and the Month plan (dk_live/plan.py) all use it.
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.action_tracker import ActionTask
from app.models.checkin import Checkin, CheckinAssignee
from app.models.entities import KPI, KPITarget, Employee
from app.models.meter_installation import InstallAreaOwner, MeterInstallInstallerDay
from app.models.location import LocationMaster
from app.models.meter_sources import WfmDayArea as W  # every WFM row per day and area
from app.management.kpi_library.datasets import month_start, month_end
from app.services import workdays

KPI_MI = 'GEN_001'
CLOSED = ('COMPLETED', 'CANCELLED')
PERIODS = [{'id': 'today', 'label': 'Today'}, {'id': 'week', 'label': 'Week'}, {'id': 'month', 'label': 'Month'},
           {'id': 'quarter', 'label': 'Quarter'}, {'id': 'year', 'label': 'Year'}]
D = MeterInstallInstallerDay


# ---------------------------------------------------------------- the Week calendar (Setup > Week calendar)
# The same calendar the Periods service (app/services/periods.py) and My KPIs use: the admin's rule (week_calendar_rule,
# default: 7-day blocks from the 1st, a short last week merged, Sunday off) and any month whose weeks were set by hand
# (week_calendar_week). Read once into memory (both tables are tiny) and refreshed every minute by load_calendar(),
# which every async entry point calls; the helpers below stay synchronous because pages call them thousands of times.
_CAL: dict = {'at': -1e9, 'rule': None, 'custom': {}, 'off': {6}, 'months': {}}
_CAL_TTL = 60.0


def set_scope(tenders) -> None:
    """Whose holidays the working-day counts use in this request: a single project's (its own and the 'ALL' ones),
    else the 'ALL' Month calendar."""
    ts = sorted({t for t in tenders or () if t})
    workdays.scope.set(ts[0] if len(ts) == 1 else None)


async def load_calendar(db: AsyncSession, force: bool = False) -> None:
    import time
    from app.management.week_calendar.service import DAYS, WeekCalendarService
    from app.models.week_calendar import WeekCalendarWeek
    await workdays.load(db, force)   # holidays and month working days (Setup > Month Calendar)
    now = time.monotonic()
    if not force and now - _CAL['at'] < _CAL_TTL and _CAL['rule'] is not None:
        return
    try:
        rule = await WeekCalendarService(db, None, set()).rule()
        rows = (await db.scalars(select(WeekCalendarWeek).order_by(WeekCalendarWeek.month, WeekCalendarWeek.week_no))).all()
    except Exception:  # the calendar tables missing or unreadable: keep what we have (default rule)
        return
    custom: dict[str, list] = defaultdict(list)
    for w in rows:
        custom[w.month].append({'no': w.week_no, 'start': w.start_date, 'end': w.end_date,
                                'label': w.label or f'Week {w.week_no}', 'workingDays': w.working_days, 'source': 'calendar'})
    _CAL.update(at=now, rule=rule, custom=dict(custom), months={},
                off={DAYS.index(o) for o in (rule.get('weekly_off') or []) if o in DAYS})


def month_weeks(d: date) -> list[dict]:
    """The weeks of d's month from the Week calendar master: the month's own weeks when an admin set them, else the
    company rule. [{no, start, end, label, workingDays, source}]."""
    ym = f'{d:%Y-%m}'
    if ym in _CAL['months']:
        return _CAL['months'][ym]
    weeks = _CAL['custom'].get(ym)
    if not weeks:
        from app.management.week_calendar.service import DEFAULT_RULE, build_weeks
        rule = _CAL['rule'] or DEFAULT_RULE
        weeks = [{'no': w['week_no'], 'start': date.fromisoformat(w['start']), 'end': date.fromisoformat(w['end']),
                  'label': w['label'], 'workingDays': w['working_days'], 'source': 'rule'} for w in build_weeks(ym, rule)]
    _CAL['months'][ym] = weeks
    return weeks


def working(d: date) -> bool:
    """A working day: not a weekly off of the Week calendar, not a holiday of the Month calendar (app/services/workdays)."""
    return workdays.is_working(d)


def wdays(a: date, b: date) -> int:
    """Working days from a to b, both included: weekly offs (Week calendar) and holidays (Month calendar) skipped,
    as Periods and My KPIs count them (app/services/workdays.py)."""
    return workdays.working_days(a, b)


def month_wdays(d: date) -> int:
    """The month's working-day total: the Month calendar's number for the month when set, else the counted days."""
    return workdays.month_working_days(d)


def week_of(d: date):
    """(start, end, label) of the week containing d, from the Week calendar master; the fixed 1-7, 8-14, 15-21,
    22-end rule only when the master has no week for the day."""
    for w in month_weeks(d):
        if w['start'] <= d <= w['end']:
            return w['start'], w['end'], f"{w['label']}, {d:%B %Y}"
    first = 1 if d.day <= 7 else 8 if d.day <= 14 else 15 if d.day <= 21 else 22
    lo = d.replace(day=first)
    hi = d.replace(day=first + 6) if first < 22 else month_end(d)
    return lo, hi, f'Week {(first - 1) // 7 + 1}, {d:%B %Y}'


def weeks_list(d: date, real_today: date | None = None) -> list[dict]:
    """The weeks of d's month for a week picker: [{no, label, start, end, workingDays, current, future}]."""
    rt = real_today or date.today()
    return [{'no': w['no'], 'label': w['label'], 'start': w['start'].isoformat(), 'end': w['end'].isoformat(),
             'workingDays': wdays(w['start'], w['end']), 'selected': w['start'] <= d <= w['end'],
             'current': w['start'] <= rt <= w['end'], 'future': w['start'] > rt} for w in month_weeks(d)]


def done_through(anchor: date, days: dict, real_today: date | None = None) -> date:
    """The last day counted as elapsed when reading to `anchor`: the anchor itself, except the real today while it
    has no figures yet (today's installations arrive with the next upload, so today still counts as a day left)."""
    rt = real_today or date.today()
    if anchor >= rt and not days.get(anchor):
        return anchor - timedelta(days=1)
    return anchor


def range_of(kind: str, d: date):
    if kind == 'week':
        return week_of(d)
    if kind == 'month':
        return month_start(d), month_end(d), f'{d:%B %Y}'
    fy = d.year if d.month >= 4 else d.year - 1
    if kind == 'quarter':
        q = ((d.month - 4) % 12) // 3
        lo = date(fy + (4 + 3 * q > 12), (4 + 3 * q - 1) % 12 + 1, 1)
        hi_m = lo.month + 2
        hi = month_end(date(lo.year + (hi_m > 12), (hi_m - 1) % 12 + 1, 1))
        return lo, hi, f'Q{q + 1} FY {fy}-{str(fy + 1)[2:]}'
    if kind == 'year':
        return date(fy, 4, 1), date(fy + 1, 3, 31), f'FY {fy}-{str(fy + 1)[2:]} to date'
    return d, d, 'Today'


async def areas_of(db: AsyncSession, emp: Employee, can_all: bool):
    owned = (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id == emp.id))).all()
    if owned:
        return 'seat', owned
    return ('all', []) if can_all else ('none', [])


def where_areas(owned, D=D):
    if not owned:
        return None
    col = {'CIRCLE': D.circle_code, 'DIVISION': D.division_code, 'SUBDIVISION': D.subdivision_code}
    conds = []
    for a in owned:
        c = [D.tender_no == a.tender_no]
        if a.level in col:
            c.append(col[a.level] == a.area_code)
        conds.append(and_(*c))
    return or_(*conds)


async def daily(db: AsyncSession, owned, lo: date | None = None, hi: date | None = None) -> dict[date, int]:
    """Installed meters (every WFM row, valid or not) per day in the areas."""
    q = select(W.work_date, func.sum(W.rows)).group_by(W.work_date)
    w = where_areas(owned, W)
    if w is not None:
        q = q.where(w)
    if lo:
        q = q.where(W.work_date >= lo)
    if hi:
        q = q.where(W.work_date <= hi)
    return {d: int(n or 0) for d, n in (await db.execute(q)).all() if d}


async def area_words(db: AsyncSession, basis, owned) -> dict:
    if basis == 'all':
        return {'level': 'Your area', 'name': 'All projects'}
    if not owned:
        return {'level': 'Your area', 'name': ''}
    projects = sorted({o.tender_no for o in owned if o.level == 'PROJECT'}, key=lambda t: int(t) if t.isdigit() else 0)
    if len(projects) > 1 and len(projects) == len(owned):
        return {'level': 'Projects', 'name': f'{len(projects)} projects ({", ".join("TN-" + t for t in projects)})'}
    a = owned[0]
    name = a.area_name or (f'TN-{a.tender_no}' if a.level == 'PROJECT' else a.area_code)
    level = {'PROJECT': 'Project', 'CIRCLE': 'Circle', 'DIVISION': 'Division', 'SUBDIVISION': 'Sub-division'}[a.level]
    if a.level == 'PROJECT':
        pm = await db.scalar(select(LocationMaster.project_name).where(LocationMaster.tender_no == a.tender_no).limit(1))
        name = f'TN-{a.tender_no}' + (f' {pm}' if pm and len(pm) < 40 else '')
    more = len(owned) - 1
    return {'level': level, 'name': f'{name}{f" and {more} more" if more else ""}'}


LEVEL_RANK = {'EH': 0, 'PROJECT': 1, 'CIRCLE': 2, 'DIVISION': 3, 'SUBDIVISION': 4}


def plan_value_of(target_value, plan_value, plan_source):
    """One kpi_target row's GEN_001 month plan, exactly as My KPIs shows "Plan" (targets.py _period_rows): the
    uploaded installation plan (plan_source UPLOAD) only. Seeded placeholder plans (DUMMY) are not used and the
    target is NEVER used as the plan - a month without an uploaded plan has no plan (the target is shown apart)."""
    if plan_value is not None and float(plan_value) > 0 and (plan_source or '') == 'UPLOAD':
        return float(plan_value)
    return None


def _real_plan():
    return and_(KPITarget.plan_value.is_not(None), KPITarget.plan_value > 0, KPITarget.plan_source == 'UPLOAD')


async def _targets(db: AsyncSession, kpi, emp_ids, which: str = 'plan') -> dict[date, float]:
    """{month: sum} over the people. which='plan': the uploaded plan only (plan_value_of; no target fallback);
    which='target': the target alone (target_value, what My KPIs shows as "Target")."""
    if not emp_ids:
        return {}
    if which == 'target':
        value, cond = KPITarget.target_value, KPITarget.target_value.is_not(None)
    else:
        value, cond = KPITarget.plan_value, _real_plan()
    rows = (await db.execute(select(KPITarget.period_start, func.sum(value)).where(
        KPITarget.kpi_id == kpi, KPITarget.employee_id.in_(list(emp_ids)), cond)
        .group_by(KPITarget.period_start))).all()
    return {month_start(m): float(v) for m, v in rows if v is not None and float(v) > 0}


async def project_rollup(db: AsyncSession, kpi, which: str, tenders=None) -> dict[date, float]:
    """{month: plan or target} of the State Head, from the bottom up: for each project the project manager's own figure,
    and for a month where the manager has none, the circle incharges', else the division incharges', else the
    sub-division incharges' (each person counted once). The projects are then added up. The State Head's own stored
    row is never used, so EH = the sum of all projects, whatever was typed at that level."""
    rows = (await db.execute(select(InstallAreaOwner.employee_id, InstallAreaOwner.tender_no, InstallAreaOwner.level,
                                    Employee.designation_code).join(Employee, Employee.id == InstallAreaOwner.employee_id)
                             .where(Employee.is_active == True))).all()  # noqa: E712
    owners = [r for r in rows if (r[3] or '').upper() != 'EH']
    wanted = sorted(tenders or {r[1] for r in rows})
    total: dict[date, float] = defaultdict(float)
    used: set[str] = set()
    for t in wanted:
        covered: set[date] = set()
        for lvl in ('PROJECT', 'CIRCLE', 'DIVISION', 'SUBDIVISION'):
            ids = {e for e, tn, l, _ in owners if tn == t and l == lvl and e not in used}
            if not ids:
                continue
            m = {k: v for k, v in (await _targets(db, kpi, ids, which)).items() if k not in covered}
            if m:
                used |= ids
                for k, v in m.items():
                    total[k] += v
                    covered.add(k)
    return dict(total)


async def month_plans(db: AsyncSession, emp: Employee, basis: str = 'seat', owned=(), which: str = 'plan') -> tuple[dict[date, float], str | None]:
    """({month: GEN_001 plan}, where it came from: 'targets' = the person's own target, 'rollup' = the sum of the
    targets of the owners of the areas under theirs, None = no plan). which='target' reads the targets alone."""
    kpi = await db.scalar(select(KPI.id).where(KPI.code == KPI_MI))
    if not kpi:
        return {}, None
    if (emp.designation_code or '').upper() == 'EH' or basis == 'all':
        # The State Head (and an admin seeing everything) = the sum of all the projects, built from the bottom
        plans = await project_rollup(db, kpi, which, {o.tender_no for o in owned if o.level == 'PROJECT'} or None)
        return (plans, 'rollup') if plans else ({}, None)
    own = await _targets(db, kpi, [emp.id], which)
    if own:
        return own, 'targets'
    if which == 'plan' and await _targets(db, kpi, [emp.id], 'target'):
        return {}, None   # the person has their own targets but no uploaded plan: no plan (as My KPIs), not a roll-up
    others = [o for o in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id != emp.id))).all()]
    if basis != 'all':
        mine = list(owned)
        if not mine:
            return {}, None
        locs = (await db.execute(select(LocationMaster.tender_no, LocationMaster.circle_code,
                                        LocationMaster.division_code, LocationMaster.subdivision_code))).all()
        col = {'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}

        def covers(o, loc):
            return loc[0] == o.tender_no and (o.level not in col or loc[col[o.level]] == o.area_code)

        my_locs = [l for l in locs if any(covers(o, l) for o in mine)]
        top = min((LEVEL_RANK.get(o.level, 9) for o in mine), default=9)
        others = [o for o in others if LEVEL_RANK.get(o.level, 9) > top
                  and any(covers(o, l) for l in my_locs)]
    if not others:
        return {}, None
    best = min(LEVEL_RANK.get(o.level, 9) for o in others)
    ids = {o.employee_id for o in others if LEVEL_RANK.get(o.level, 9) == best}
    plans = await _targets(db, kpi, ids, which)
    return (plans, 'rollup') if plans else ({}, None)


def plan_per_day(plans, d: date):
    p = plans.get(month_start(d))
    if p is None:
        return None
    n = month_wdays(d)   # the month plan over the month's working days (Month calendar total, offs and holidays out)
    return p / n if n else None


def plan_between(plans, a: date, b: date):
    if not plans or b < a:
        return None
    tot, any_ = 0.0, False
    d = a
    while d <= b:
        if working(d):
            p = plan_per_day(plans, d)
            if p is not None:
                tot += p
                any_ = True
        d += timedelta(days=1)
    return round(tot) if any_ else None


def months_between(a: date, b: date) -> list[date]:
    out, m = [], month_start(a)
    while m <= b:
        out.append(m)
        m = month_start(month_end(m) + timedelta(days=1))
    return out


def period_plan(plans, kind: str, lo: date, hi: date, anchor: date):
    """The period's plan as the KPI engine (My KPIs, targets.py _period_rows) adds it up: a month = its month plan;
    a week or a day = the month plan's share of working days (Week calendar); a quarter or a year = the month plans
    of its months up to the anchor's month ("to date", whole months), so future months do not count."""
    if not plans:
        return None
    if kind == 'month':
        v = plans.get(month_start(lo))
        return round(v) if v is not None else None
    if kind in ('quarter', 'year'):
        vals = [plans[m] for m in months_between(lo, min(hi, anchor)) if plans.get(m) is not None]
        return round(sum(vals)) if vals else None
    return plan_between(plans, lo, hi)


def _pct(a, p):
    return round(a * 100 / p, 1) if p else None


def period_block(kind, as_of, days, plans, targets=None, real_today: date | None = None,
                 reading_day: date | None = None, plan_met_to_target: bool = True):
    """Figures of the period containing `as_of` (the day the page reads to: today, or the picked End Date), the same
    way My KPIs works them out:
      plan      the period plan (see period_plan): the month plan for MTD, NOT pro-rated to date
      actual    valid installations from the period's first day to as_of (0 when none are reported yet)
      pct       actual / plan (My KPIs "Vs Plan");  target / targetPct = the same against the target ("Vs Target")
      current   actual / working days elapsed (period start to the last day counted, see done_through)
      required  (whole-period plan - actual) / working days left; with no uploaded plan, or once the plan is met
                while the target is not, (target - actual) / days left (basis 'target', reason 'no-plan' /
                'plan-met'); met=True when nothing more is needed; none once the period has ended (as at
                reading_day when given, else the real today)
                plan_met_to_target=False keeps the rate on the plan once it is met (Today and WTD on the Today page)
      plan      only the uploaded plan (never the target); None = "no plan yet". ringPct = % of plan, else % of target
      planToDate / pctToDate  the plan spread over the working days elapsed (secondary: the pace)
    Working days and weeks come from the Week calendar master."""
    rt = real_today or date.today()
    lo, hi, label = range_of(kind, as_of)
    to = min(as_of, hi)
    thr = done_through(to, days, rt)
    have = [d for d in days if lo <= d <= to]
    actual = sum(days[d] for d in have)
    plan = period_plan(plans, kind, lo, hi, to)
    if kind in ('month', 'quarter', 'year') and plans:   # whole months: their month plans (exact, whatever the day count)
        vals = [plans[m] for m in months_between(lo, hi) if plans.get(m) is not None]
        plan_all = round(sum(vals)) if vals else None
    else:
        plan_all = plan_between(plans, lo, hi)
    plan_td =plan_between(plans, lo, thr) if thr >= lo else (0 if plans else None)
    target = period_plan(targets, kind, lo, hi, to) if targets else None
    if targets and kind in ('month', 'quarter', 'year'):
        tv = [targets[m] for m in months_between(lo, hi) if targets.get(m) is not None]
        target_all = round(sum(tv)) if tv else None
    else:
        target_all = plan_between(targets, lo, hi) if targets else None
    # what the period is measured against: the uploaded plan when there is one, else the target (said on the cards)
    basis = 'plan' if plan_all is not None else ('target' if target_all is not None else None)
    aim = plan_all if basis == 'plan' else target_all
    done_days = wdays(lo, thr)
    left = wdays(thr + timedelta(days=1), hi)
    cur = ({'perDay': round(actual / done_days, 1), 'days': done_days, 'from': lo.isoformat(), 'to': thr.isoformat()}
           if done_days else None)   # over the period's own working days, first day to the last day counted
    req = None
    # a period that has ended asks nothing more; "ended" is judged against the reading day (a picked End Date is
    # read as if it were today), so callers that pass reading_day get the rate as at that day
    open_ = hi >= (reading_day or rt)
    if aim is not None and open_ and left:
        # the uploaded plan is already reached (e.g. a quarter / year with one month's plan) but the target is not:
        # ask for the target rather than a bare 0
        r_basis, reason = basis, ('no-plan' if basis == 'target' else None)
        if plan_met_to_target and basis == 'plan' and actual >= aim and target_all is not None and actual < target_all:
            r_basis, aim, reason = 'target', target_all, 'plan-met'
        met = actual >= aim   # nothing more is needed (plan met with no target left to chase, or target met)
        ppd = plan_per_day(plans if r_basis == 'plan' else targets, max(thr + timedelta(days=1), lo))
        req = {'perDay': round(max(aim - actual, 0) / left, 1), 'daysLeft': left,
               'from': (thr + timedelta(days=1)).isoformat(), 'to': hi.isoformat(), 'by': hi.isoformat(),
               'planPerDay': round(ppd) if ppd else None, 'periodPlan': aim, 'basis': r_basis,
               'reason': reason, 'met': met, 'planMet': plan_all is not None and actual >= plan_all,
               'targetMet': target_all is not None and actual >= target_all,
               'note': ('plan met' if met and r_basis == 'plan' else 'target met' if met
                        else 'to reach the plan' if r_basis == 'plan'
                        else 'plan met; to reach the target' if reason == 'plan-met'
                        else 'to reach the target (no plan uploaded)')}
    gap = None if plan is None else plan - actual
    return {'id': kind, 'label': label, 'from': lo.isoformat(), 'to': to.isoformat(), 'end': hi.isoformat(),
            'through': thr.isoformat(), 'latest': max(have).isoformat() if have else None,
            'plan': plan, 'actual': actual, 'gap': gap, 'pct': _pct(actual, plan),
            'planPeriod': plan_all, 'planToDate': plan_td, 'pctToDate': _pct(actual, plan_td),
            'target': target, 'targetPct': _pct(actual, target), 'targetGap': None if target is None else target - actual,
            'targetPeriod': target_all, 'basis': basis,
            'ringPct': _pct(actual, plan) if plan is not None else _pct(actual, target),
            'installs': actual, 'good': actual, 'current': cur, 'required': req, 'sample': False}


async def to_close(db: AsyncSession, emp: Employee, today: date) -> dict:
    tasks = (await db.execute(select(ActionTask.target_date).where(
        ActionTask.accountable_id == emp.id, ActionTask.status.not_in(CLOSED), ActionTask.is_archived == False,  # noqa: E712
        ActionTask.target_date.is_not(None), ActionTask.target_date <= today))).all()
    overdue = sum(1 for (t,) in tasks if t < today)
    checks = await db.scalar(select(func.count()).select_from(CheckinAssignee).join(Checkin, Checkin.id == CheckinAssignee.checkin_id).where(
        CheckinAssignee.employee_id == emp.id, CheckinAssignee.status != 'SUBMITTED', Checkin.accepting == True,  # noqa: E712
        Checkin.is_deleted == False)) or 0  # noqa: E712
    items = [
        {'id': 'tasks', 'label': 'Tasks due today or overdue', 'open': len(tasks), 'overdue': overdue,
         'state': 'open' if tasks else 'closed', 'view': 'action_tracker',
         'text': (f'{len(tasks)} {"is" if len(tasks) == 1 else "are"} due today or overdue'
                  + (f', {overdue} of them overdue.' if overdue else '.')) if tasks else 'No task of yours is due today.'},
        {'id': 'checkins', 'label': 'Check-ins waiting for your answer', 'open': checks, 'overdue': 0,
         'state': 'open' if checks else 'closed', 'view': 'check_in',
         'text': f'{checks} check-in{"" if checks == 1 else "s"} to answer.' if checks else 'No check-in is waiting for you.'},
    ]
    closed = sum(1 for i in items if i['state'] == 'closed')
    return {'items': items, 'closed': closed, 'total': len(items), 'open': len(items) - closed, 'allClosed': closed == len(items)}


def _ring_today(d: date, done: int, plan, target) -> dict:
    aim = plan if plan else target
    return {'of': 'today', 'date': d.isoformat(), 'done': done, 'target': aim, 'basis': 'plan' if plan else 'target' if target else None,
            'pct': round(done * 100 / aim, 1) if aim else None, 'met': bool(aim and done >= aim)}


def _snapshot(today: date, alldays, plans, targets, real_today, day_plan) -> dict:
    """Plan and achievement cards of the Today page, as at the selected day whatever tab is chosen: the month plan,
    achieved till date (month to the day), plan till date, the day / week / quarter / financial-year plans and the
    AOP (the year's target = the approved annual target)."""
    blk = {k: period_block(k, today, alldays, plans, targets, real_today, reading_day=today, plan_met_to_target=False)
           for k in ('month', 'week', 'quarter', 'year')}
    m = blk['month']
    return {'asOf': today.isoformat(), 'monthLabel': m['label'], 'monthPlan': m['planPeriod'], 'achieved': m['actual'],
            'achievedFrom': m['from'], 'achievedTo': m['to'], 'planToDate': m['planToDate'], 'pctToDate': m['pctToDate'],
            'dayPlan': day_plan, 'weekPlan': blk['week']['planPeriod'], 'weekLabel': blk['week']['label'],
            'quarterPlan': blk['quarter']['planPeriod'], 'quarterLabel': blk['quarter']['label'],
            'yearPlan': blk['year']['planPeriod'], 'yearLabel': blk['year']['label'].replace(' to date', ''),
            'aop': blk['year']['targetPeriod'],
            # the Target card of Today: the month's target (Day, WTD, MTD), the quarter's (its three months added up) and
            # the financial year's (its twelve months added up), with what was installed in each to the day read to
            'monthTarget': m['targetPeriod'], 'quarterTarget': blk['quarter']['targetPeriod'],
            'yearTarget': blk['year']['targetPeriod'], 'quarterAchieved': blk['quarter']['actual'],
            'yearAchieved': blk['year']['actual']}


async def scoreboard(db: AsyncSession, emp: Employee, period: str, can_all: bool, on: date | None = None) -> dict:
    period = period if period in {'today', 'week', 'month', 'quarter', 'year'} else 'month'
    await load_calendar(db)
    real_today = date.today()
    today = min(on, real_today) if on else real_today  # a picked day is read as if it were today
    basis, owned = await areas_of(db, emp, can_all)
    set_scope([o.tender_no for o in owned])   # a single project's own holidays count for it
    out = {'period': period, 'periods': PERIODS, 'date': today.isoformat(), 'mode': 'feed', 'sample': False,
           'basis': 'area' if basis == 'all' else basis, 'countsOnly': True, 'source': 'WFM installations',
           'me': {'name': emp.full_name}, 'area': await area_words(db, basis, owned),
           'toClose': await to_close(db, emp, real_today), 'features': {'points': False}, 'seat': None, 'planFrom': None,
           'weeks': weeks_list(today, real_today)}
    if basis == 'none':
        out.update(basis='none', summary=None, day=None, game=None, asOf=None, reading={}, message=(
            'No installation area is linked to you yet. An admin links people to areas in '
            'Setup > Installation Data > Area owners.'))
        return out
    alldays = await daily(db, owned)
    latest_all = max((d for d in alldays if d <= real_today), default=None)
    alldays = {k: v for k, v in alldays.items() if k <= today}
    as_of = max(alldays, default=None)
    if as_of is None:
        out.update(summary=None, day=None, game=None, asOf=None, reading={},
                   message='No valid installations have been reported in your areas yet.' if not on else
                   f'No valid installations were reported in your areas up to {today:%d %b %Y}.')
        return out
    plans, plan_from = await month_plans(db, emp, basis, owned)
    targets, _ = await month_plans(db, emp, basis, owned, which='target')
    out['planFrom'] = plan_from
    ppd = plan_per_day(plans, as_of)
    ppd_r = round(ppd) if ppd else None
    # The periods are those of the day the page reads to (the real today, or the picked End Date), as My KPIs and the
    # project summary read them - not of the newest day with figures, which could put MTD in a month that has ended.
    month = period_block('month', today, alldays, plans, targets, real_today, reading_day=today)
    # The Today tab's rates stay on the plan (no switch to the target once the plan is met); MTD / QTD / YTD switch.
    month_plan = period_block('month', today, alldays, plans, targets, real_today, reading_day=today, plan_met_to_target=False)
    latest_done = alldays.get(as_of, 0)
    latest = {'d': as_of.isoformat(), 'plan': ppd_r, 'done': latest_done, 'installs': latest_done, 'good': latest_done,
              'gap': (ppd_r - latest_done) if ppd_r else None,
              'pct': round(latest_done * 100 / ppd_r, 1) if ppd_r else None, 'met': bool(ppd_r and latest_done >= ppd_r)}
    reported_today = today in alldays
    # the selected day's own plan (uploaded plan only) and target, per working day of its month
    sel_ppd = plan_per_day(plans, today) if working(today) else None
    sel_tpd = plan_per_day(targets, today) if working(today) and targets else None
    sel_plan = round(sel_ppd) if sel_ppd else None
    sel_target = round(sel_tpd) if sel_tpd else None
    day = {'date': today.isoformat(), 'working': working(today), 'reported': reported_today,
           'target': ppd_r if reported_today else None, 'done': alldays.get(today) if reported_today else None,
           'good': alldays.get(today) if reported_today else None, 'remaining': (max(ppd_r - alldays.get(today, 0), 0) if reported_today and ppd_r else None),
           'pct': (round(alldays.get(today, 0) * 100 / ppd_r, 1) if reported_today and ppd_r else None),
           'met': bool(reported_today and ppd_r and alldays.get(today, 0) >= ppd_r),
           'needed': month_plan['required']['perDay'] if month_plan['required'] else None, 'planPerDay': sel_plan,
           'targetPerDay': sel_target,
           'rates': {'current': month_plan['current'], 'required': month_plan['required']}, 'latest': latest, 'sample': False}
    if period == 'today':
        # Today's plan is known before any figures arrive (this month's target over its working days); the
        # actual stays empty (shown as 0) until today is reported.
        ppd_today = plan_per_day(plans, today) if working(today) else None
        plan_today = round(ppd_today) if ppd_today else None
        done_today = alldays.get(today, 0)
        summary = {'id': 'today', 'label': 'Today', 'from': today.isoformat(), 'to': today.isoformat(),
                   'plan': plan_today, 'actual': done_today if reported_today else None,
                   'gap': (plan_today - done_today) if plan_today else None,
                   'pct': round(done_today * 100 / plan_today, 1) if plan_today else None,
                   'installs': done_today if reported_today else None, 'good': done_today if reported_today else None,
                   'current': None, 'required': None, 'sample': False,
                   'target': sel_target, 'targetPct': round(done_today * 100 / sel_target, 1) if sel_target else None}
    else:
        summary = month if period == 'month' else period_block(period, today, alldays, plans, targets, real_today, reading_day=today,
                                                               plan_met_to_target=period != 'week')
    # game: everything as at the selected day (today, or the picked date) - never the newest day with figures
    streak, d = 0, today
    upto = {k: v for k, v in alldays.items() if k <= today}
    day_aim = sel_plan or sel_target
    day_met = bool(day_aim and alldays.get(today, 0) >= day_aim)
    if plan_per_day(plans, today) or ppd:
        while True:
            if working(d):
                p = plan_per_day(plans, d)
                if p is None or alldays.get(d, 0) < round(p):
                    break
                streak += 1
            d -= timedelta(days=1)
            if d < today - timedelta(days=400):
                break
    m_lo = month_start(today)
    month_days = {k: v for k, v in alldays.items() if m_lo <= k <= today}
    best_d = max(month_days, key=lambda k: month_days[k]) if month_days else None
    best_ever_d = max(upto or alldays, key=lambda k: (upto or alldays)[k])
    by_month = defaultdict(int)
    for k, v in (upto or alldays).items():
        by_month[k.strftime('%Y-%m')] += v
    best_m = max(by_month, key=lambda k: by_month[k])
    month_on_plan = bool(month['planToDate'] and month['actual'] >= month['planToDate'])
    markers = [
        {'id': 'target', 'label': f'Day plan met on {today:%d %b}', 'earned': day_met,
         'hint': f"Install the day's {'plan' if sel_plan else 'target'} ({day_aim:,}) or more." if day_aim else 'No plan or target for this day.'},
        {'id': 'streak', 'label': '3 day streak', 'earned': streak >= 3, 'hint': f"Meet the day's plan 3 working days running. You are on {streak}."},
        {'id': 'best', 'label': 'Best day of the month', 'earned': best_d == today and today in alldays, 'hint': f'Beat {month_days.get(best_d, 0)} installed in a day.' if best_d else 'Appears with the first figures.'},
        {'id': 'month', 'label': 'Month on plan', 'earned': month_on_plan, 'hint': "Keep the month's installs at or above the plan to date."},
        {'id': 'closed', 'label': 'All closed for the day', 'earned': out['toClose']['allClosed'], 'hint': 'Close every line under To close today.'},
    ]
    # Day by day (My performance): every day of the month read to, and the 7 days to the newest figures, newest first;
    # installs is empty for a day after the newest figures. planned is the day's plan, else its target, and
    # empty for a non-working day.
    days, d = [], today
    while d >= min(m_lo, month_start(as_of), as_of - timedelta(days=6)):
        p = (plan_per_day(plans, d) or (plan_per_day(targets, d) if targets else None)) if working(d) else None
        days.append({'d': d.isoformat(), 'working': working(d), 'installs': alldays.get(d, 0) if d <= as_of else None,
                     'planned': round(p) if p else None})
        d -= timedelta(days=1)
    stale = None
    if summary.get('id') != 'today' and as_of < date.fromisoformat(summary['from']):
        stale = (f'No installations are reported for {summary["label"]} yet; the newest figures in your areas are from '
                 f'{as_of:%d %b %Y}. Actual counts 0 until they are uploaded.')
    out.update({
        'asOf': as_of.isoformat(), 'message': stale if plans else (
            'No monthly installation target (GEN_001) is set for you or for the people under you, so there is no plan '
            'to measure against. Upload the Installation plan (Setup > Installation Data > Bulk Upload) or set targets '
            'in Team targets.'),
        'targetFrom': 'targets' if targets else None,
        'snapshot': _snapshot(today, alldays, plans, targets, real_today, sel_plan), 'days': days,
        'day': day, 'summary': summary, 'week': period_block('week', today, alldays, plans, targets, real_today, reading_day=today, plan_met_to_target=False),
        # ring = the selected day against its plan (else its target); the newest reported day stays in day.latest
        'game': {'ring': _ring_today(today, alldays.get(today, 0), sel_plan, sel_target),
                 'streak': {'days': streak, 'from': None, 'through': None, 'running': streak > 0, 'paused': 0},
                 'best': {'d': best_d.isoformat() if best_d else None, 'installs': month_days.get(best_d), 'good': month_days.get(best_d),
                          'isLatest': best_d == today},
                 'markers': markers,
                 'bestEver': {'self': {'day': {'date': best_ever_d.isoformat(), 'value': alldays[best_ever_d]},
                                       'month': {'month': best_m, 'value': by_month[best_m]}}, 'across': None},
                 'sample': False},
        'reading': {'picked': on.isoformat() if on else None, 'through': as_of.isoformat(),
                    'latest': (latest_all or as_of).isoformat()},
    })
    return out


async def nudges(db: AsyncSession, emp: Employee, can_all: bool, period: str = 'month',
                 on: date | None = None) -> dict:
    """What to do next, worked out when asked (nothing stored), from the same figures - the same period and the same
    "As of" day - as the scoreboard on the page."""
    b = await scoreboard(db, emp, period, can_all, on)
    real_today = date.today()
    out = []
    data_view = 'install_data' if can_all else 'dk_centre'  # Setup pages are not open to everyone: others land on the Command centre
    for i in b['toClose']['items']:
        if i['state'] == 'open':
            out.append({'id': f"due-{i['id']}", 'kind': 'close', 'tone': 'warn', 'text': i['text'], 'view': i['view']})
    s = b.get('summary')
    day = b.get('day') or {}
    label = (s or {}).get('label') or 'the period'
    words = 'today' if period == 'today' else ('this period' if not label else label)
    if period == 'today' and s and s.get('plan') is not None and s.get('actual') is None:
        out.append({'id': 'day-plan', 'kind': 'morning', 'tone': 'info', 'view': data_view,
                    'text': f"The plan for {'today' if not on else date.fromisoformat(b['date']).strftime('%d %b')} is "
                            f"{s['plan']:,}. Nothing has been reported for it yet."})
    elif s and s.get('plan') is not None and s.get('gap') is not None:
        req = s.get('required') or {}
        pct = s.get('pct')
        if s.get('planToDate') is not None and s.get('id') != 'today':   # behind / ahead = against the pace to date
            s = {**s, 'gap': s['planToDate'] - (s.get('actual') or 0)}
        ask = (f" Ask rate {req['perDay']:,} a working day over the {req['daysLeft']} working days left."
               if req.get('perDay') else '')
        if s['gap'] > 0:
            out.append({'id': 'period-behind', 'kind': 'risk', 'tone': 'warn', 'view': data_view,
                        'text': f"Behind the plan to date for {words} by {s['gap']:,}"
                                + (f" ({pct:,}% of the period plan)." if pct is not None else '.') + ask})
        else:
            out.append({'id': 'period-ahead', 'kind': 'good', 'tone': 'good', 'view': data_view,
                        'text': f"On the plan to date for {words}" +(f", {-s['gap']:,} ahead" if s['gap'] < 0 else '')
                                + (f" ({pct:,}% of the period plan)." if pct is not None else '.')})
    L = day.get('latest') or {}
    if L.get('plan'):
        when = date.fromisoformat(L['d']).strftime('%d %b')
        if L.get('met'):
            out.append({'id': 'latest-met', 'kind': 'good', 'tone': 'good', 'view': data_view,
                        'text': f"Day's target met on {when}: {L['done']:,} installed against {L['plan']:,}."})
        else:
            out.append({'id': 'latest-short', 'kind': 'morning', 'tone': 'info', 'view': data_view,
                        'text': f"{when}: {L['done']:,} installed against a day's plan of {L['plan']:,}, "
                                f"{L['gap']:,} short. Meet it to start a streak."})
    streak = ((b.get('game') or {}).get('streak') or {}).get('days') or 0
    if streak >= 3:
        out.append({'id': 'streak', 'kind': 'good', 'tone': 'good', 'text': f'{streak} working days in a row on target.'})
    latest = (b.get('reading') or {}).get('latest')
    if latest and not on:
        gap_days = (real_today - date.fromisoformat(latest)).days
        if gap_days >= 2:
            out.append({'id': 'stale', 'kind': 'close', 'tone': 'warn', 'view': data_view,
                        'text': f"The newest installation figures for your area are from {date.fromisoformat(latest):%d %b %Y}, {gap_days} days ago. Upload the latest WFM files."})
    if b.get('basis') == 'none':
        out.append({'id': 'no-area', 'kind': 'level', 'tone': 'info', 'text': b['message']})
    elif not b.get('planFrom') and b.get('asOf'):
        out.append({'id': 'no-plan', 'kind': 'level', 'tone': 'info', 'view': data_view,
                    'text': 'No monthly installation target (GEN_001) is set for you or the people under you. '
                            'Upload the Installation plan in Setup > Installation Data > Bulk Upload.'})
    # Most pressing first: at risk / due, then the rest; good news last.
    order = {'warn': 0, 'info': 1, 'good': 2}
    out.sort(key=lambda n: order.get(n.get('tone'), 1))
    return {'date': b['date'], 'mode': 'feed', 'sample': False, 'period': period,
            'on': on.isoformat() if on else None, 'nudges': out}
