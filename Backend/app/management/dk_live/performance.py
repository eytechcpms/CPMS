"""Live answers for the DK Performance pages: scoreboard, centre, overview (view/...), briefing, scorecards, league.

Everything is read from this database, for the signed-in person's areas only (see ctx.py):
  * actual  = valid meter installations (wfm_install_installer_day.valid_mi) in the areas; all WFM rows (valid or
              not) come from wfm_meter_installation where a page shows installs, acceptance or data flags.
  * plan    = the GEN_001 monthly targets (kpi_target) of the area owners, spread over the month's working days
              (Monday to Saturday) exactly as the Today scoreboard does (app/management/installations/today.py).
  * seats   = the area owners in scope (install_area_owner), one seat per person, role = their designation.
Sections the live tables do not record (decisions, workflow, money, hindrances, next-week plans, capacity losses,
attendance / go-live / SLA ...) are taken from the stored page data (dk_live/store.py: uploaded, else seeded sample)
under the same field names, and the answer lists them in `fromStore` / `storeSource` and in a note; with nothing
stored they stay null with a message. Contract scope / end dates and first-time acceptance stay null.
All reads of the busy tables use WITH (NOLOCK) so uploads running at the same time cannot deadlock a page.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
import math
import re
import statistics

from sqlalchemy import and_, case, func, select

from app.management.dk_live import route
from app.management.dk_live import ctx as C
from app.management.installations import today as T
from app.management.kpi_library.datasets import month_start, month_end
from app.models.entities import KPI, KPITarget, Designation
from app.models.kpi_library import KpiCalcResult, KpiPeriodLock
from app.models.meter_installation import MeterInstallInstallerDay as D, MeterInstallation as MI
from app.services.installed import installed_of, rescaled
from app.models.meter_sources import WfmDayArea as W  # WFM rows per day and area (dashboards read this)

ROLES = ['EH', 'CPM', 'CI', 'DI', 'SDI']
ROLE_TITLE = {'EH': 'State Head', 'CPM': 'Chief Project Manager', 'CI': 'Circle Incharge',
              'DI': 'Division Incharge', 'SDI': 'Sub-Division Incharge'}
ROLE_AREA = {'EH': 'Projects', 'CPM': 'Project', 'CI': 'Circle', 'DI': 'Division', 'SDI': 'Sub-division'}
ROLE_OF_LEVEL = {'PROJECT': 'CPM', 'CIRCLE': 'CI', 'DIVISION': 'DI', 'SUBDIVISION': 'SDI'}
GREEN, AMBER = 90, 75          # DK's default bands for % of plan (kit.toneOfPct)
MIN_RANKED = 3                 # fewer scored seats than this in a cohort: listed, not ranked
TOP_SHARE = BOTTOM_SHARE = 0.25
MEDIAN_GAP = 15
NO_DATA = 'No valid installations have been reported in your areas yet.'


def nr(what: str) -> str:
    return f'{what} not recorded in the system yet.'


async def stored_of(ctx, *names) -> dict | None:
    """The page's stored payload (uploaded for the person's project, else the seeded one), for the sections that
    have no source in the live tables. None when nothing is stored (or the store is not installed)."""
    try:
        from app.management.dk_live.store import stored_with_source
    except ImportError:
        return None
    for n in names:
        d, src = await stored_with_source(ctx, n)
        if isinstance(d, dict) and d and src == 'UPLOAD':   # seeded sample figures are never shown as the person's own
            return {'__src': src, **d}   # a new top-level dict; the stored payload itself is never changed
    return None


def _get(d, path):
    for k in path.split('.'):
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def fill_from_store(out: dict, st: dict | None, paths, only_if_none=False) -> list:
    """Copy `paths` (dotted) from the stored payload into the answer; returns the paths filled."""
    used = []
    if not st:
        return used
    for p in paths:
        v = _get(st, p)
        if v is None:
            continue
        *head, last = p.split('.')
        tgt = out
        for k in head:
            if not isinstance(tgt.get(k), dict):
                tgt[k] = {}
            tgt = tgt[k]
        if only_if_none and tgt.get(last) is not None:
            continue
        tgt[last] = v
        used.append(p)
    return used


def note_gaps(out: dict, items, note_path) -> dict:
    """Add one line naming the figures that neither the live tables nor the stored data have."""
    filled = set(out.get('fromStore') or [])
    gaps = [w for w, p in items if p not in filled]
    if gaps:
        tgt = out
        for k in note_path[:-1]:
            tgt = tgt.setdefault(k, {})
        words = ', '.join(gaps[:-1]) + (' and ' if len(gaps) > 1 else '') + gaps[-1]
        tgt[note_path[-1]] = list(tgt.get(note_path[-1]) or []) + [nr(words[0].upper() + words[1:] + ' are')]
    return out

STORE_NOTE = 'From stored page data (not the live tables): '
VIEW_NO_SOURCE = ('attendance', 'present', 'rostered', 'goLive', 'visitSuccess', 'sla', 'pending', 'revisits', 'target')


def with_store(out: dict, st, paths, used=None, note_path=('notes',)) -> dict:
    """Fill the sections with no live source from the stored payload and say which ones came from it."""
    used = list(used or []) + fill_from_store(out, st, paths)
    out['fromStore'] = used
    out['storeSource'] = (st or {}).get('__src') if used else None
    if used:
        src = 'uploaded' if out['storeSource'] == 'UPLOAD' else 'sample'
        note = f'From stored {src} page data, not the live tables: '
        tgt = out
        for k in note_path[:-1]:
            tgt = tgt.setdefault(k, {})
        tgt.setdefault(note_path[-1], [])
        tgt[note_path[-1]] = list(tgt[note_path[-1]]) + [note + ', '.join(sorted({'KPI ' + u.split('.')[1] if u.startswith(('kpis.', 'prev.')) else u for u in used})) + '.']
    return out


# ---------------------------------------------------------------- small helpers

def pct_of(a, p):
    return round(a * 100 / p, 1) if p else None


def band(p):
    return None if p is None else 'green' if p >= GREEN else 'amber' if p >= AMBER else 'red'


def status_of(p):
    if p is None:
        return {'state': None, 'label': 'No plan'}
    if p >= GREEN:
        return {'state': 'on-track', 'label': 'On plan'}
    if p >= AMBER:
        return {'state': 'at-risk', 'label': 'Watch'}
    return {'state': 'behind', 'label': 'Behind'}


def ym(d: date) -> str:
    return f'{d:%Y-%m}'


def prev_month(m: date) -> date:
    return month_start(m - timedelta(days=1))


def slug(s) -> str:
    return re.sub(r'[^a-z0-9]+', '-', str(s or '').lower()).strip('-')


def fmt(n) -> str:
    return '–' if n is None else f'{int(round(n)):,}'


def merge_plans(seats) -> dict:
    out = defaultdict(float)
    for s in seats:
        for m, v in s.plans.items():
            out[m] += v
    return dict(out)


def merge_targets(seats) -> dict:
    out = defaultdict(float)
    for s in seats:
        for m, v in s.targets.items():
            out[m] += v
    return dict(out)


async def role_titles(ctx) -> dict:
    rows = (await ctx.db.execute(select(Designation.code, Designation.name).where(Designation.code.in_(ROLES)))).all()
    return {**ROLE_TITLE, **{c: n for c, n in rows if n}}


def viewer_role(ctx) -> str | None:
    if ctx.basis == 'all':
        return 'ADMIN'
    dc = ctx.emp.designation_code
    if dc in ROLES:
        return dc
    return ROLE_OF_LEVEL.get(ctx.top_level)


def rank_of(role) -> int:
    return -1 if role == 'ADMIN' else ROLES.index(role) if role in ROLES else len(ROLES)


def nl(q, table):
    """Read without waiting on (or deadlocking with) WFM uploads that are writing the same table."""
    return q.with_hint(table, 'WITH (NOLOCK)', 'mssql')


async def daily(ctx, lo=None, hi=None, extra=None, valid=False) -> dict:
    """Installed meters (every WFM row) per day in the person's areas; valid=True: the good (valid) ones only, as the
    Overview's Good column shows. `extra` is a condition on the table read (D when valid, else W)."""
    X, n = (D, D.valid_mi) if valid else (W, W.rows)
    q = select(X.work_date, func.sum(n)).group_by(X.work_date)
    for cond in (ctx.area_filter(X), extra, X.work_date >= lo if lo else None, X.work_date <= hi if hi else None):
        if cond is not None:
            q = q.where(cond)
    return {d: int(n or 0) for d, n in (await ctx.db.execute(nl(q, X))).all() if d}


async def latest_day(ctx):
    q = select(func.max(D.work_date)).where(D.valid_mi > 0)
    w = ctx.area_filter()
    if w is not None:
        q = q.where(w)
    d = await ctx.db.scalar(nl(q, D))
    return min(d, ctx.today) if d else None


def pblock(ctx, kind, days, plans, targets=None, to_target=None) -> dict:
    """T.period_block for the period containing the day read (ctx.today: today, or the day picked with the period
    stepper), read as at that day the way the Today page reads it (a picked day counts as "today", so a month still
    running on that day still has a rate needed). Older today.py without reading_day: the real today."""
    import inspect
    # Once the plan is met the rate needed switches to the target for MTD / QTD / YTD only; Today and WTD stay on
    # the plan (as the Today page).
    if to_target is None:
        to_target = kind != 'week'
    params = inspect.signature(T.period_block).parameters
    if 'plan_met_to_target' in params:
        return T.period_block(kind, ctx.today, days, plans, targets, reading_day=ctx.today, plan_met_to_target=to_target)
    if 'reading_day' in params:
        return T.period_block(kind, ctx.today, days, plans, targets, reading_day=ctx.today)
    return T.period_block(kind, ctx.today, days, plans, targets)


# ---------------------------------------------------------------- seats

@dataclass
class Seat:
    emp_id: str
    name: str
    code: str
    role: str
    areas: list = field(default_factory=list)   # (tender, level, code, label)
    plans: dict = field(default_factory=dict)   # month -> GEN_001 plan (uploaded plan, else target: T.plan_value_of)
    own: dict = field(default_factory=dict)     # month -> the holder's own plan (My plan)
    targets: dict = field(default_factory=dict)  # month -> GEN_001 target (My KPIs "Target")

    @property
    def tenders(self):
        return sorted({a[0] for a in self.areas}, key=C._tkey)

    @property
    def area(self) -> str:
        more = len(self.areas) - 1
        return f'{self.areas[0][3]}{f" and {more} more" if more > 0 else ""}' if self.areas else '–'


async def load_seats(ctx) -> tuple[list[Seat], dict]:
    """The area owners in scope as seats (one per person), with their GEN_001 targets. Also returns project info."""
    projs = {p['tender_no']: p for p in await C.projects(ctx)}
    rows = await C.owners_in_scope(ctx)
    if ctx.tenders:
        await C._fill_under(ctx)
    names = await C.area_names(ctx)
    by = {}
    for o, e in rows:
        s = by.get(e.id)
        if s is None:
            s = by[e.id] = Seat(e.id, e.full_name, e.employee_code, e.designation_code if e.designation_code in ROLES else None)
            s.desig = (e.designation_code or '').upper()   # the league lists only people whose own designation is the level
        if o.level == 'PROJECT':
            p = projs.get(o.tender_no) or {}
            label = project_label(p, o.tender_no)
        else:
            label = names.get((o.tender_no, o.level, o.area_code)) or o.area_name or o.area_code
        s.areas.append((o.tender_no, o.level, o.area_code, label))
    for s in by.values():
        if s.role is None:
            s.role = ROLE_OF_LEVEL[min((a[1] for a in s.areas), key=lambda l: C.LEVEL_RANK[l])]
        s.areas.sort(key=lambda a: (C.LEVEL_RANK[a[1]], C._tkey(a[0]), a[3] or ''))
    ids = list(by)
    kpi = await ctx.db.scalar(select(KPI.id).where(KPI.code == T.KPI_MI))
    if kpi and ids:
        for i in range(0, len(ids), 800):
            q = select(KPITarget.employee_id, KPITarget.period_start, KPITarget.target_value, KPITarget.plan_value,
                       KPITarget.plan_source).where(KPITarget.kpi_id == kpi, KPITarget.employee_id.in_(ids[i:i + 800]))
            for eid, m, tv, pv, ps in (await ctx.db.execute(nl(q, KPITarget))).all():
                pl = T.plan_value_of(tv, pv, ps)   # the plan as My KPIs shows it (uploaded plan only, never the target)
                if pl is not None:
                    by[eid].plans[month_start(m)] = pl
                if tv is not None and float(tv) > 0:
                    by[eid].targets[month_start(m)] = float(tv)
                if pv is not None:
                    by[eid].own[month_start(m)] = float(pv)
    seats = sorted(by.values(), key=lambda s: (rank_of(s.role), C._tkey(s.tenders[0]) if s.tenders else (9, ''), s.area))
    # State Head / admin: plan and target = the sum of all projects built from the bottom (T.project_rollup), see viewer_plans
    ctx._eh_roll = None
    if kpi and ((ctx.emp.designation_code or '').upper() == 'EH' or ctx.basis == 'all'):
        tset = set(ctx.tenders)
        ctx._eh_roll = (await T.project_rollup(ctx.db, kpi, 'plan', tset), await T.project_rollup(ctx.db, kpi, 'target', tset), tset)
    return seats, projs


def project_label(p: dict, tender: str) -> str:
    code = p.get('code') or f'TN-{tender}'
    nm = p.get('name') if p.get('name') and p.get('name') != code else None
    return f'{code} {nm}' if nm else code


def inside(ctx, area, tender, circle=None, division=None) -> bool:
    t, level, code = area[:3]
    if t != tender:
        return False
    if circle is None and division is None:
        return True
    under = ctx.under or set()
    if division is not None:
        if level == 'DIVISION':
            return code == division
        return level == 'SUBDIVISION' and (t, 'DIVISION', division, 'SUBDIVISION', code) in under
    if level == 'CIRCLE':
        return code == circle
    return level in ('DIVISION', 'SUBDIVISION') and (t, 'CIRCLE', circle, level, code) in under


def node_seats(ctx, seats, tender, circle=None, division=None) -> list[Seat]:
    """The highest seats (EH aside) inside an area node: their targets together are the node's plan."""
    cands = [s for s in seats if s.role != 'EH' and any(inside(ctx, a, tender, circle, division) for a in s.areas)]
    if not cands:
        return []
    top = min(rank_of(s.role) for s in cands)
    return [s for s in cands if rank_of(s.role) == top]


def scope_plans(ctx, seats, tenders) -> dict:
    out = defaultdict(float)
    for t in tenders:
        for m, v in merge_plans(node_seats(ctx, seats, t)).items():
            out[m] += v
    return dict(out)


def viewer_plans(ctx, seats, tenders=None) -> dict:
    """The person's own GEN_001 targets when set (as on the Today scoreboard), otherwise the plans of the top seats
    of each project in scope (an admin, or someone with no target)."""
    roll = getattr(ctx, '_eh_roll', None)
    if roll and (tenders is None or set(tenders) == roll[2]):
        return roll[0]
    mine = next((s for s in seats if s.emp_id == ctx.emp.id), None)
    if ctx.basis == 'seat' and mine and (mine.plans or mine.targets):   # own targets but no uploaded plan: no plan
        return mine.plans
    return scope_plans(ctx, seats, tenders or ctx.tenders)


def viewer_targets(ctx, seats, tenders=None) -> dict:
    """The GEN_001 targets (My KPIs "Target") behind viewer_plans: the person's own, else the top seats' added up."""
    roll = getattr(ctx, '_eh_roll', None)
    if roll and (tenders is None or set(tenders) == roll[2]):
        return roll[1]
    mine = next((s for s in seats if s.emp_id == ctx.emp.id), None)
    if ctx.basis == 'seat' and mine and (mine.plans or mine.targets):
        return mine.targets
    out = defaultdict(float)
    for t in tenders or ctx.tenders:
        for s in node_seats(ctx, seats, t):
            for m, v in s.targets.items():
                out[m] += v
    return dict(out)


def pick_day(ctx, on: str | None) -> None:
    """A picked day (e.g. the end of a week chosen in the week picker) is read as if it were today."""
    if on:
        try:
            ctx.today = min(date.fromisoformat(on), date.today())
        except ValueError:
            pass


def child_seats(ctx, seats) -> tuple[str | None, list[Seat]]:
    vr = viewer_role(ctx)
    start = 1 if vr in ('ADMIN', 'EH') else (ROLES.index(vr) + 1 if vr in ROLES else 0)
    for r in ROLES[start:]:
        kids = [s for s in seats if s.role == r and s.emp_id != ctx.emp.id]
        if kids:
            return r, kids
    mine = [s for s in seats if s.emp_id == ctx.emp.id]
    return (mine[0].role, mine) if mine else (None, [])


# ---------------------------------------------------------------- installation sums

def match(area, row) -> bool:
    t, level, code = area[:3]
    if row[0] != t:
        return False
    return level == 'PROJECT' or row[{'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}[level]] == code


async def area_rows(ctx, lo: date, hi: date, by_day=False) -> list[tuple]:
    """(tender, circle, division, sub-division, [day], installed meters, installer-days) in the person's areas.
    Installed = every WFM row; an installer-day has at least one valid installation."""
    out = defaultdict(lambda: [0, 0])
    for i, (X, n, cond) in enumerate(((W, func.sum(W.rows), None), (D, func.count(), D.valid_mi > 0))):
        cols = [X.tender_no, X.circle_code, X.division_code, X.subdivision_code] + ([X.work_date] if by_day else [])
        q = select(*cols, n).where(X.work_date >= lo, X.work_date <= hi).group_by(*cols)
        for c in (ctx.area_filter(X), cond):
            if c is not None:
                q = q.where(c)
        for r in (await ctx.db.execute(nl(q, X))).all():
            out[tuple(r[:-1])][i] += int(r[-1] or 0)
    return [k + tuple(v) for k, v in out.items()]


def seat_rows(seat, rows):
    return [r for r in rows if any(match(a, r) for a in seat.areas)]


async def project_latest(ctx) -> dict:
    q = select(D.tender_no, func.max(D.work_date)).where(D.valid_mi > 0).group_by(D.tender_no)
    w = ctx.area_filter()
    if w is not None:
        q = q.where(w)
    return {t: min(d, ctx.today) for t, d in (await ctx.db.execute(nl(q, D))).all() if d}


async def as_of_of(ctx, alldays=None):
    if alldays is None:
        return await latest_day(ctx)
    return max((d for d in alldays if d <= ctx.today), default=None)


async def kpi_results(ctx, emp_ids, month: date) -> dict:
    """{employee: {kpi_code: (plan, actual, achievement %)}} from the KPI engine for the month."""
    out = defaultdict(dict)
    ids = list(emp_ids)
    for i in range(0, len(ids), 800):
        q = select(KpiCalcResult.employee_id, KpiCalcResult.kpi_code, KpiCalcResult.plan_value, KpiCalcResult.actual_value,
                   KpiCalcResult.achievement_pct).where(KpiCalcResult.employee_id.in_(ids[i:i + 800]),
                                                        KpiCalcResult.period_start == month, KpiCalcResult.status == 'OK')
        for eid, code, p, a, ach in (await ctx.db.execute(nl(q, KpiCalcResult))).all():
            out[eid][code] = (None if p is None else float(p), None if a is None else float(a),
                              None if ach is None else round(float(ach), 1))
    # GEN_001 is shown on the installed count (every WFM row), as every other figure of these pages
    for (eid, _), n in (await installed_of(ctx.db, [e for e in out if T.KPI_MI in out[e]], month)).items():
        p, a, ach = out[eid][T.KPI_MI]
        out[eid][T.KPI_MI] = (p, n, None if ach is None else round(rescaled(ach, a, n), 1))
    return out


async def kpi_names(ctx, codes) -> dict:
    if not codes:
        return {}
    rows = (await ctx.db.execute(select(KPI.code, KPI.name, KPI.unit, KPI.polarity).where(KPI.code.in_(list(codes))))).all()
    return {c: {'name': n, 'unit': u, 'polarity': str(getattr(p, 'value', p) or '')} for c, n, u, p in rows}


async def kpi_weights(ctx, emp_ids) -> dict:
    """{employee: {kpi_code: weight as set}} from kpi_person_weight, the KPI weightage set with the KPI access
    (Team KPI access / My KPIs read the same table through scorecard.person_weights)."""
    from app.services.scorecard import person_weights
    ids, pw = list(emp_ids), {}
    for i in range(0, len(ids), 800):
        pw.update(await person_weights(ctx.db, ids[i:i + 800]))
    kids = {k for w in pw.values() for k in w}
    code = dict((await ctx.db.execute(select(KPI.id, KPI.code).where(KPI.id.in_(list(kids))))).all()) if kids else {}
    return {e: {code[k]: v for k, v in w.items() if k in code and v} for e, w in pw.items()}


def common_weights(per_emp: dict) -> dict:
    """The weightage of a role: the set of weights most of its people carry (the same for everyone of a designation)."""
    from collections import Counter
    sets = Counter(frozenset(w.items()) for w in per_emp.values() if w)
    return dict(sets.most_common(1)[0][0]) if sets else {}


async def role_weights(ctx, role, emp_ids=()) -> dict:
    """{kpi_code: weight} for a designation: the most common weightage of the people of that designation,
    else of the given seats."""
    from app.models.entities import Employee
    ids = (await ctx.db.scalars(select(Employee.id).where(Employee.designation_code == role))).all()
    w = common_weights(await kpi_weights(ctx, ids)) if ids else {}
    if not w and emp_ids:
        w = common_weights(await kpi_weights(ctx, emp_ids))
    return w


def weight_rows(w: dict, meta: dict) -> list:
    """The KPIs that carry a weight, each as a share of 100 % (weight / sum of the weights shown, 1 decimal);
    the last one takes the rounding so the shares print a total of 100."""
    items = sorted((c, float(v)) for c, v in (w or {}).items() if v and float(v) > 0)
    tot = sum(v for _, v in items)
    out, acc = [], 0.0
    for i, (c, v) in enumerate(items):
        share = round(100 - acc, 1) if i == len(items) - 1 else round(v / tot * 100, 1)
        acc = round(acc + share, 1)
        out.append({'id': c, 'name': (meta.get(c) or {}).get('name', c), 'weight': share, 'set': round(v, 2)})
    return out


async def locked(ctx, months) -> set:
    rows = (await ctx.db.scalars(select(KpiPeriodLock.period_start).where(KpiPeriodLock.period_start.in_(list(months))))).all()
    return {month_start(m) for m in rows}


# ================================================================= scoreboard/<period>

def week_master(blk: dict | None, plans: dict, targets: dict | None) -> dict | None:
    """A week block (T.period_block('week', ...)) held to the Week calendar master: the week's plan is the month plan
    x the week's working days / the month's working days. period_block spreads the month plan over the counted
    working days of the week; when an admin set the week's working days by hand in the master (Setup > Week
    calendar) and they differ, the plan, target and the rate needed are worked out again on the master's number."""
    if not blk or blk.get('id') != 'week':
        return blk
    lo, hi = date.fromisoformat(blk['from']), date.fromisoformat(blk['end'])
    w = next((x for x in T.month_weeks(lo) if x['start'] <= lo <= x['end']), None)
    counted = T.wdays(lo, hi)
    if not w or w.get('source') != 'calendar' or w.get('workingDays') in (None, counted):
        return blk
    mwd = T.month_wdays(lo)

    def share(vals):
        v = (vals or {}).get(month_start(lo))
        return round(v * w['workingDays'] / mwd) if v is not None and mwd else None
    out = dict(blk)
    plan, target = share(plans), share(targets)
    act = blk.get('actual') or 0
    out.update(plan=plan, planPeriod=plan, gap=None if plan is None else plan - act, pct=pct_of(act, plan),
               target=target, targetPeriod=target, targetPct=pct_of(act, target),
               targetGap=None if target is None else target - act,
               ringPct=pct_of(act, plan) if plan is not None else pct_of(act, target))
    rq = blk.get('required')
    aim = plan if (rq or {}).get('basis') == 'plan' else target
    if rq and aim is not None and rq.get('daysLeft'):
        out['required'] = {**rq, 'periodPlan': aim, 'perDay': round(max(aim - act, 0) / rq['daysLeft'], 1)}
    out['weekWorkingDays'] = w['workingDays']
    return out


@route(r'scoreboard/(?P<period>today|week|month|quarter|year)(?:/(?P<on>\d{4}-\d{2}-\d{2}))?')
async def scoreboard(ctx, period, on=None):
    # Same answer as GET /installations/today/scoreboard (today.py), whose shape is the DK scoreboard's.
    # scoreboard/week/2026-12-07 reads to that day (the week picker sends the chosen week's end); so does
    # scoreboard/<period>/at-2026-12-07 (the period stepper, dk.py sets ctx.today), which was ignored before.
    picked = date.fromisoformat(on) if on else (ctx.today if ctx.today < date.today() else None)
    out = await T.scoreboard(ctx.db, ctx.emp, period, ctx.basis == 'all' or C.reads_all(ctx.p), picked)
    if week_master(out.get('week'), None, None) is not out.get('week'):
        # the week figures on the Week calendar master (see week_master); the plans as the Today page reads them
        basis, owned = await T.areas_of(ctx.db, ctx.emp, ctx.basis == 'all' or C.reads_all(ctx.p))
        plans, _ = await T.month_plans(ctx.db, ctx.emp, basis, owned)
        targets, _ = await T.month_plans(ctx.db, ctx.emp, basis, owned, which='target')
        out['week'] = week_master(out.get('week'), plans, targets)
        if (out.get('summary') or {}).get('id') == 'week':
            out['summary'] = week_master(out['summary'], plans, targets)
    # KPI weightage of the person (kpi_person_weight), else of their designation; shares of 100 %
    own = (await kpi_weights(ctx, [ctx.emp.id])).get(ctx.emp.id) or {}
    dc = ctx.emp.designation_code
    w = own or (await role_weights(ctx, dc) if dc else {})
    rows = weight_rows(w, await kpi_names(ctx, w.keys()))
    out['weights'] = {'rows': rows, 'total': 100 if rows else None, 'basis': 'own' if own else 'role' if rows else None,
                      'role': dc, 'note': 'KPI weightage set with the KPI access, as a share of 100 % over the KPIs shown. '
                                          'The installation figures on this page are not weighted.'}
    return out


# ================================================================= centre

WORKFLOW_EMPTY = {'summary': nr('Workflow stages for the day are'), 'counts': {}, 'processes': []}
DECISIONS_EMPTY = {'count': None, 'overdue': None, 'message': nr('Decisions are')}


@route(r'centre(?:/(?P<period>today|week|month|quarter|year))?(?:/(?P<on>\d{4}-\d{2}-\d{2}))?')
async def centre(ctx, period=None, on=None):
    # centre/week/2026-12-07: read to that day (the week picker sends the chosen week's end)
    pick_day(ctx, on)
    period = period or 'month'
    shape = dict(period=period, date=ctx.today.isoformat(), through=None, dateWords=None, node=None, rates={}, covered=0, hits=[],
                 misses=[], call=[], chart={'label': 'Areas', 'children': []}, kpis={}, workflow=WORKFLOW_EMPTY,
                 decisions=DECISIONS_EMPTY, notes=[], sample=False, weeks=T.weeks_list(ctx.today))
    if ctx.none:
        return C.empty(ctx, **shape)
    alldays = {d: v for d, v in (await daily(ctx)).items() if d <= ctx.today}
    latest = await as_of_of(ctx, alldays)   # the newest day with figures (said in the notes)
    if latest is None:
        return {**shape, 'message': NO_DATA, 'notes': [NO_DATA]}
    # Every period is read to today, or to the day picked with the period stepper / date (ctx.today), as the Today
    # page reads it: "Today" is that day itself (its plan, target and installs), WTD / MTD / QTD / YTD its periods.
    anchor = as_of = ctx.today
    seats, _ = await load_seats(ctx)
    plans = viewer_plans(ctx, seats)
    targets = viewer_targets(ctx, seats)
    month = pblock(ctx, 'month', alldays, plans, targets)
    blk = month if period == 'month' else pblock(ctx, period, alldays, plans, targets)
    if period == 'week':
        blk = week_master(blk, plans, targets)
    # Today and WTD read the month's rates; MTD, QTD and YTD read their own period's (as the Today page)
    rates = pblock(ctx, 'month', alldays, plans, targets, to_target=False) if period in ('today', 'week') else blk
    p_lo, p_hi = (T.range_of(period, anchor)[:2]) if period != 'today' else (as_of, as_of)
    p_to = as_of if period == 'today' else min(anchor, p_hi)
    thr = T.done_through(p_to, alldays)
    ppd = T.plan_per_day(plans, as_of) if T.working(as_of) else None
    ppd_r = round(ppd) if ppd else None
    tpd = T.plan_per_day(targets, as_of) if targets and T.working(as_of) else None
    tpd_r = round(tpd) if tpd else None
    done = alldays.get(as_of, 0)
    q = select(func.sum(W.rows)).where(W.work_date >= p_lo, W.work_date <= p_to)
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    rows_day = int(await ctx.db.scalar(nl(q, W)) or 0)
    area = await T.area_words(ctx.db, ctx.basis, ctx.owned)
    if period == 'today':
        n_plan, n_act = ppd_r, done
    else:
        n_plan, n_act = blk['plan'], (blk['actual'] or 0)
    node = {'id': ctx.basis, 'name': area['name'], 'level': area['level'], 'plan': n_plan, 'actual': n_act,
            'gap': (n_plan - n_act) if n_plan else None, 'pct': pct_of(n_act, n_plan), 'installs': rows_day, 'good': n_act,
            'target': tpd_r if period == 'today' else blk.get('target'),
            'targetPct': pct_of(n_act, tpd_r) if period == 'today' else blk.get('targetPct'),
            'planToDate': None if period == 'today' else blk.get('planToDate'),
            'pctToDate': None if period == 'today' else blk.get('pctToDate'),
            'label': None if period == 'today' else blk.get('label'),
            'basis': None if period == 'today' else blk.get('basis'),
            'ringPct': None if period == 'today' else blk.get('ringPct'),
            'targetPeriod': None if period == 'today' else blk.get('targetPeriod'),
            'from': p_lo.isoformat(), 'to': p_to.isoformat(),
            'current': rates['current'], 'required': rates['required']}

    role, kids = child_seats(ctx, seats)
    titles = await role_titles(ctx)
    m_lo = month_start(p_to)
    rows = await area_rows(ctx, min(m_lo, p_lo), p_to, by_day=True)
    hits, misses, chart = [], [], []
    for s in kids:
        sr = seat_rows(s, rows)
        d_k = as_of   # the day read (today or the picked day), the same for every seat
        per_day = defaultdict(int)
        for r in sr:
            per_day[r[4]] += r[5]
        act = per_day.get(d_k, 0)
        p = T.plan_per_day(s.plans, d_k) if T.working(d_k) else None
        plan = round(p) if p else None
        pc = pct_of(act, plan)
        m_end_k = d_k if period == 'today' else p_to
        m_plan = s.plans.get(month_start(m_end_k))
        m_plan = round(m_plan) if m_plan is not None else None
        m_act = sum(v for k, v in per_day.items() if month_start(m_end_k) <= k <= m_end_k)
        base = {'seat': s.emp_id, 'name': s.area, 'level': s.role, 'levelLabel': ROLE_AREA.get(s.role, s.role),
                'holder': s.name, 'plan': plan, 'actual': act, 'pct': pc, 'day': d_k.isoformat(),
                'figures': (f'{fmt(act)} of {fmt(plan)}, ' + ('on plan' if act >= plan else f'{fmt(plan - act)} behind'))
                if plan else f'{fmt(act)} installed, no plan uploaded',
                'month': {'plan': m_plan, 'actual': m_act, 'gap': (m_plan - m_act) if m_plan is not None else None,
                          'pct': pct_of(m_act, m_plan)}}
        if period != 'today':
            # WTD / MTD / QTD / YTD: the seat's period plan (as My KPIs adds it up) against its installs from the
            # period's first day to the day read; hit or miss is judged on the pace (the plan to date).
            d_k = p_to
            act = sum(v for k, v in per_day.items() if p_lo <= k <= p_to)
            full = T.period_plan(s.plans, period, p_lo, p_hi, p_to)
            plan = T.plan_between(s.plans, p_lo, thr) if thr >= p_lo else (0 if s.plans else None)
            pc = pct_of(act, plan)
            base.update({'plan': full, 'actual': act, 'pct': pct_of(act, full), 'planToDate': plan, 'pctToDate': pc,
                         'day': p_to.isoformat(),
                         'figures': (f'{fmt(act)} of {fmt(full)} ({pct_of(act, full)}% of the period plan); plan to date {fmt(plan)}, '
                                     + ('on pace' if act >= (plan or 0) else f'{fmt((plan or 0) - act)} behind'))
                         if full else f'{fmt(act)} installed, no plan uploaded'})
            plan = plan if full else None
        best = period == 'today' and bool(per_day) and act > 0 and act == max(per_day.values()) and len(per_day) > 1
        good_r, bad_r, good_k, bad_k = [], [], [], []
        span = 'the day' if period == 'today' else 'the period to date'
        if best:
            good_r.append(f'Best day of the month: {fmt(act)} installed on {d_k:%d %b}')
            good_k.append('best')
        if plan and act >= plan:
            good_r.append(f"On target for {d_k:%d %b}: {pct_of(act, plan)}% of the day's plan" if period == 'today'
                          else f'On target to {d_k:%d %b}: {pct_of(act, plan)}% of the plan to date')
            good_k.append('target')
        if plan and act < plan:
            bad_r.append(f"{pc}% of the day's plan on {d_k:%d %b}, short by {fmt(plan - act)}" if period == 'today'
                         else f'{pc}% of the plan to {d_k:%d %b}, short by {fmt(plan - act)}')
            bad_k.append('short')
        if plan is None and period == 'today' and not T.working(d_k):
            pass   # a weekly off or holiday (Week / Month calendar): nothing is planned for the day
        elif plan is None:
            bad_r.append(f'No installation plan is uploaded for {d_k:%B %Y}, so {span} has no plan')
            bad_k.append('no-target')
        if good_k:
            hits.append({**base, 'reason': good_r[0], 'reasons': good_r, 'kinds': good_k})
        if bad_k:
            misses.append({**base, 'reason': bad_r[0], 'reasons': bad_r, 'kinds': bad_k,
                           'gapDay': (plan - act) if plan else None})
        chart.append({'name': s.area, 'holder': s.name, 'plan': plan, 'actual': act, 'pct': pc,
                      'word': status_of(pc)['label'] if plan else 'No target', 'tone': band(pc) or 'none'})
    misses.sort(key=lambda r: (r['gapDay'] is None, -(r['gapDay'] or 0)))
    hits.sort(key=lambda r: -(r['pct'] or 0))
    short = [m for m in misses if m['gapDay']]
    call = []
    for i, m in enumerate(short[:10]):
        mm = m['month']
        call.append({'seat': m['seat'], 'ranked': i + 1, 'name': m['name'], 'levelLabel': m['levelLabel'],
                     'holder': m['holder'], 'vacant': False, 'reasons': m['reasons'],
                     'figures': {'day': {'actual': m['actual'], 'plan': m['plan'], 'pct': m['pct'], 'gap': m['gapDay']},
                                 'month': {'label': 'Month to date', 'plan': mm['plan'], 'gap': mm['gap'], 'pct': mm['pct'], 'actual': mm['actual']}}})

    # KPIs: the KPI engine's results for the person for the month
    res = (await kpi_results(ctx, [ctx.emp.id], m_lo)).get(ctx.emp.id, {})
    meta = await kpi_names(ctx, res.keys())
    # Achievement as My KPIs / the scorecards read it: the Plan module's targets (GEN_004 <= 2 %, GEN_010 >= 2 %, no target
    # for GEN_006 ...), the manager's target where given; not the engine's stored percentage.
    from app.services.scorecard import _employee_scores
    sc = [r for r in (await _employee_scores(ctx.db, [ctx.emp.id], as_of)).get(ctx.emp.id, [])
          if r['period'] == f'{m_lo:%Y-%m}' and r['scored']]
    scored = [{'id': r['kpi_code'], 'name': meta.get(r['kpi_code'], {}).get('name', r['kpi_code']),
               'performance': round(min(r['achievement_pct'], 100.0), 1)} for r in sc]
    scored.sort(key=lambda k: k['performance'])
    kpis = {'period': {'label': f'{m_lo:%B %Y}', 'short': 'KPI engine'}, 'count': len(res),
            'best': scored[-1] if scored else None, 'worst': scored[:3], 'top': scored[::-1][:3]}
    notes = [f'Figures {"of " + format(as_of, "%d %b %Y") if period == "today" else "of " + (blk.get("label") or "") + ", read to " + format(p_to, "%d %b %Y")}: '
             'installed meters (every WFM row) against the GEN_001 plan as My KPIs shows it (the uploaded installation plan, else the '
             'target); working days and weeks from the Week calendar.',
             (f'Hits and misses are the {titles.get(role, role or "")} seats in your scope, '
              + (f"each on {as_of:%d %b %Y}." if period == 'today' else 'judged on their plan to date.')) if role else 'No seats below you in your scope.',
             'Installed = every WFM row, valid or not; communication and acceptance checks are not recorded in the system yet.']
    if latest < p_lo:
        notes.insert(0, f'No installations are reported for {"this day" if period == "today" else "this period"} yet; '
                        f'the newest figures are from {latest:%d %b %Y}.')
    if not res:
        notes.append(f'No KPI engine results are stored for you for {m_lo:%B %Y}.')
    if not plans:
        notes.append('No GEN_001 target is set for your area, so there is no plan to measure against.')
    through = as_of if period == 'today' else p_to
    out = {**shape, 'through': through.isoformat(), 'dateWords': f'{through.day} {through:%B %Y}', 'node': node,
            'rates': {'current': rates['current'], 'required': rates['required']}, 'covered': len(kids),
            'hits': hits, 'misses': misses, 'call': call, 'callMore': max(len(short) - 10, 0),
            'chart': {'label': f'{titles.get(role, role)}s' if role else 'Areas', 'children': chart}, 'kpis': kpis,
            'notes': notes}
    out = with_store(out, await stored_of(ctx, 'centre'), ['workflow', 'decisions'])
    return note_gaps(out, (('decisions', 'decisions'), ('workflow stages', 'workflow')), ('notes',))


# ================================================================= league/<role>, scorecards/<role>

async def month_figures(ctx, role, month: date | None = None):
    """Seats of a role in scope with their month figures (month of the latest day with figures) and last month's."""
    seats, projs = await load_seats(ctx)
    vr = viewer_role(ctx)
    as_of = await latest_day(ctx)
    if as_of is None:
        return None
    m = month_start(month) if month else month_start(as_of)
    pm = prev_month(m)
    cur = await area_rows(ctx, m, month_end(m))
    prv = await area_rows(ctx, pm, month_end(pm))
    mine = [s for s in seats if s.role == role]
    # a seat above the person reaches outside the person's areas: its figures cannot be read here
    hidden = [s for s in mine if rank_of(s.role) < rank_of(vr) and s.emp_id != ctx.emp.id]
    mine = [s for s in mine if s not in hidden]
    out = []
    for s in mine:
        rows = seat_rows(s, cur)
        a = sum(r[4] for r in rows)
        idays = sum(r[5] for r in rows)
        p = s.plans.get(m)
        pa = sum(r[4] for r in seat_rows(s, prv))
        pp = s.plans.get(pm)
        out.append({'seat': s, 'actual': a, 'plan': p, 'ach': pct_of(a, p), 'idays': idays,
                    'prevActual': pa, 'prevPlan': pp, 'prevAch': pct_of(pa, pp)})
    return {'as_of': as_of, 'month': m, 'prev': pm, 'rows': out, 'hidden': hidden, 'projs': projs, 'seats': seats}


def cohort_key(ctx, f, projs):
    s = f['seat']
    if s.role in ('EH', 'CPM'):
        return 'all', 'All seats in your scope', 'Every seat of this role in your areas, measured the same way.'
    t = s.tenders[0] if s.tenders else ''
    lbl = project_label(projs.get(t) or {}, t)
    return t, f'{lbl}', f'{ROLE_AREA.get(s.role, "Area")} seats in project {lbl}.'


def quart(vals):
    if not vals:
        return {}
    v = sorted(vals)
    q = statistics.quantiles(v, n=4, method='inclusive') if len(v) >= 2 else [v[0], v[0], v[0]]
    return {'median': round(statistics.median(v), 1), 'q1': round(q[0], 1), 'q3': round(q[2], 1),
            'min': round(v[0], 1), 'max': round(v[-1], 1)}


def ranks(rows, key):
    scored = sorted([r for r in rows if r[key] is not None], key=lambda r: -r[key])
    return {id(r['seat']): i + 1 for i, r in enumerate(scored)}


async def _overall_scores(ctx, mf):
    """The league ranks on the same overall KPI score as the scorecard (every weighted KPI, re-based on those scored),
    not on GEN_001 alone: f['ach'] and f['prevAch'] are replaced by it; f['gen1'] keeps the GEN_001 achievement."""
    from app.services import scorecard as sc
    from app.services.kpi_access import KpiAccess
    from app.models.entities import Employee
    ids = [f['seat'].emp_id for f in mf['rows']]
    if not ids:
        return
    acc = await KpiAccess(ctx.db).load()
    emps = {e.id: e for e in (await ctx.db.scalars(select(Employee).where(Employee.id.in_(ids)))).all()}
    for key, month in (('ach', mf['month']), ('prevAch', mf['prev'])):
        res = await sc.dk_scores(ctx.db, list(emps.values()), month, acc)
        for f in mf['rows']:
            f.setdefault('gen1' if key == 'ach' else 'prevGen1', f.get(key))
            f[key] = sc.dk_score(res.get(f['seat'].emp_id, []))

@route(r'league/(?P<role>EH|CPM|CI|DI|SDI)(?:/(?P<month>\d{4}-\d{2}))?')
async def league(ctx, role, month=None):
    titles = await role_titles(ctx)
    vr = viewer_role(ctx)
    roles = [{'id': r, 'label': {'EH': 'SH'}.get(r, r), 'title': titles.get(r, r)} for r in ROLES if vr not in ROLES or rank_of(r) >= rank_of(vr)]
    shape = dict(role=role, roles=roles, title=titles.get(role), month=None, status=None, cohorts=[], notRanked=[], fairness={},
                 rules={}, defs=[], drawn=False, sample=False)
    if ctx.none:
        return C.empty(ctx, **shape)
    # Peers: a person sees every seat of their OWN designation in the league (CPMs see all CPMs, CIs all CIs), whatever the
    # project; the seats below them stay limited to their own areas. Wider reading uses an organisation-wide scope.
    own_des = (ctx.emp.designation_code or '').upper()
    lctx = ctx
    if role == own_des and role in ROLES and ctx.basis == 'seat':
        import dataclasses
        from app.models.location import ProjectMaster
        alltn = (await ctx.db.scalars(select(ProjectMaster.tender_no).where(ProjectMaster.is_active == True))).all()
        lctx = dataclasses.replace(ctx, basis='all', owned=[], tenders=sorted(set(alltn), key=C._tkey), under=None)
    mf = await month_figures(lctx, role, date(int(month[:4]), int(month[5:7]), 1) if month else None)
    if mf is None:
        return {**shape, 'reason': NO_DATA, 'message': NO_DATA}
    # The league is on Meter Installation only: MI Achievement = actual MI / planned MI x 100 (GEN_001); the classes and
    # the counts come from the admin's league settings (league_config).
    from app.management.dk_live import league_config as LC
    cfg = await LC.load(ctx.db)
    m, pm, as_of = mf['month'], mf['prev'], mf['as_of']
    groups = defaultdict(list)
    meta = {}
    # a level's league holds the people of that designation only (CPMs among CPMs): an EVP/SH owning the same project is not a CPM
    mf['rows'] = [f for f in mf['rows'] if not getattr(f['seat'], 'desig', None) or f['seat'].desig == role]
    for f in mf['rows']:
        k, name, desc = cohort_key(ctx, f, mf['projs'])
        groups[k].append(f)
        meta[k] = (name, desc)
    all_scores = [f['ach'] for f in mf['rows'] if f['ach'] is not None]
    overall = round(statistics.median(all_scores), 1) if all_scores else None
    # KPI weightage of the role (kpi_person_weight, shares of 100 %); a seat with other weights is flagged
    seat_w = await kpi_weights(ctx, [f['seat'].emp_id for f in mf['rows']])
    role_w = await role_weights(ctx, role, list(seat_w))
    w_rows = weight_rows(role_w, await kpi_names(ctx, role_w.keys()))
    cohorts, not_ranked, fair, defs, warnings = [], [], [], [], []
    for k in sorted(groups, key=lambda x: C._tkey(x) if x != 'all' else (-1, '')):
        fs = groups[k]
        name, desc = meta[k]
        scored = [f for f in fs if f['ach'] is not None]
        ranked = len(scored) >= MIN_RANKED
        rk = ranks(fs, 'ach')
        prk = ranks([f for f in fs if f['ach'] is not None], 'prevAch')
        n = len(scored)
        top = math.ceil(n * TOP_SHARE) if ranked else 0
        bottom = math.ceil(n * BOTTOM_SHARE) if ranked else 0
        out_rows = []
        for f in fs:
            s = f['seat']
            pos = rk.get(id(s)) if ranked else None
            mv = None
            if pos is not None:
                was = prk.get(id(s))
                if was is None:
                    mv = {'kind': 'new', 'by': None, 'symbol': '•', 'text': f'No achievement for {pm:%B %Y} to compare'}
                else:
                    by = was - pos
                    mv = {'kind': 'up' if by > 0 else 'down' if by < 0 else 'same', 'by': abs(by) if by else None,
                          'symbol': '▲' if by > 0 else '▼' if by < 0 else '=',
                          'text': f'Position {was} in {pm:%B %Y} on the same measure'}
            zone = None
            if pos is not None:
                zone = 'leading' if pos <= top else 'support' if pos > n - bottom else 'steady'
            note = None
            if f['plan'] is None:
                note = f'No GEN_001 target for {m:%B %Y}'
            else:
                note = f"{fmt(f['actual'])} of {fmt(f['plan'])} installed"
            row = {'position': pos, 'movement': mv, 'id': s.emp_id, 'name': s.name, 'empId': s.code, 'area': s.area,
                   'where': ', '.join(project_label(mf['projs'].get(t) or {}, t).split(' ')[0] for t in s.tenders),
                   'masked': False, 'own': s.emp_id == ctx.emp.id, 'score': f['ach'], 'band': band(f['ach']),
                   'zone': zone, 'zoneLabel': {'leading': 'Leading', 'steady': 'Steady', 'support': 'Needs support'}.get(zone),
                   'cls': LC.classify(f['ach'], cfg), 'cohort': name, 'cohortId': k,
                   'plan': f['plan'], 'actual': f['actual'], 'note': note,
                   'ownWeights': bool(seat_w.get(s.emp_id)) and bool(role_w) and seat_w[s.emp_id] != role_w}
            out_rows.append(row)
            if f['ach'] is None:
                not_ranked.append({**row, 'cohortName': name, 'reason': f'No KPI is scored for {m:%B %Y}.'})
            elif not ranked:
                not_ranked.append({**row, 'cohortName': name,
                                   'reason': f'Only {n} seat{"" if n == 1 else "s"} with a score in this cohort; at least {MIN_RANKED} are needed to rank.'})
        out_rows.sort(key=lambda r: (r['position'] is None, r['position'] or 0, -(r['score'] or -1)))
        cohorts.append({'id': k, 'name': name, 'description': desc, 'seats': len(fs), 'scored': n, 'ranked': ranked,
                        'reason': None if ranked else f'Not ranked: {n} seat{"" if n == 1 else "s"} with a target, {MIN_RANKED} needed.',
                        'rows': out_rows})
        q = quart([f['ach'] for f in scored])
        gap = round(q['median'] - overall, 1) if q and overall is not None else None
        warn = f'Median {abs(gap)} points {"above" if gap > 0 else "below"} the overall median' if gap is not None and abs(gap) >= MEDIAN_GAP else None
        if warn:
            warnings.append(f'{name}: {warn}.')
        fair.append({'name': name, 'n': n, 'seats': len(fs), **q, 'gap': gap, 'warning': warn})
        defs.append({'id': k, 'name': name, 'description': desc})
    reason = (f'{titles.get(role, role)} seats in your scope, ranked inside each cohort by their overall KPI score for {m:%B %Y} (the same score as the scorecard: every weighted KPI, '
              f're-based on those scored). Figures through {as_of:%d %b %Y}.')
    if mf['hidden']:
        reason += f' {len(mf["hidden"])} seat(s) of this role cover areas beyond yours and are not shown.'
    if not mf['rows']:
        reason = f'No {titles.get(role, role)} seat is in your scope.' + (' Seats above you are not shown.' if mf['hidden'] else '')
    status = 'in-progress' if month_end(m) >= ctx.today else 'month-ended'
    # league summary over every seat of the role in scope, ranked on MI Achievement
    flat = [r for c in cohorts for r in c['rows']]
    scored_rows = sorted((r for r in flat if r['score'] is not None), key=lambda r: -r['score'])
    for i, r in enumerate(scored_rows, 1):
        r['rank'] = i
    n_sc = len(scored_rows)
    cnt = {k: sum(1 for r in scored_rows if r['cls'] == k) for k in ('leading', 'steady', 'lagging')}
    mine = next((r for r in scored_rows if r['own']), None)
    can_edit = bool({'ADMIN', 'FUNCTIONAL_ADMIN'} & set(getattr(ctx.p, 'roles', None) or ()))
    league = {'seats': len(flat), 'scored': n_sc, 'counts': cnt,
              'shares': {k: (round(v * 100 / n_sc) if n_sc else 0) for k, v in cnt.items()},
              'standing': ({'rank': mine['rank'], 'of': n_sc, 'score': mine['score'], 'cls': mine['cls']} if mine else None),
              'top': [{'id': r['id'], 'name': r['name'], 'score': r['score'], 'area': r['area']} for r in scored_rows[:cfg['top_n']]],
              'config': cfg, 'canEdit': can_edit}
    return {**shape, 'league': league, 'month': ym(m), 'status': status, 'asOf': as_of.isoformat(), 'cohorts': cohorts,
            'notRanked': not_ranked, 'drawn': bool(cohorts), 'reason': reason,
            'appraisal': 'Positions are worked out from live figures each time; no league is stored or confirmed in the system.',
            'fairness': {'overallMedian': overall, 'cohorts': fair, 'warnings': warnings},
            'rules': {'minRanked': MIN_RANKED, 'topShare': TOP_SHARE, 'bottomShare': BOTTOM_SHARE, 'medianGap': MEDIAN_GAP},
            'weights': {'rows': w_rows, 'total': 100 if w_rows else None,
                        'note': 'KPI weightage of the role (KPI access), as a share of 100 %. Positions are on GEN_001 '
                                'achievement only; the weights do not change them.'},
            'previous': {'month': ym(pm)}, 'confirmed': None, 'weightsConfirmed': None, 'viewer': {'peerNames': True},
            'months': [{'month': ym(m), 'status': status}, {'month': ym(pm), 'status': 'month-ended'}], 'defs': defs}


@route(r'scorecards/(?P<role>EH|CPM|CI|DI|SDI)')
async def scorecards(ctx, role):
    titles = await role_titles(ctx)
    vr = viewer_role(ctx)  # a viewer never sees a role above their own (a CPM does not see EH)
    roles = [{'id': r, 'label': {'EH': 'SH'}.get(r, r), 'title': titles.get(r, r), 'area': ROLE_AREA[r]} for r in ROLES if vr not in ROLES or rank_of(r) >= rank_of(vr)]
    shape = dict(role=role, roles=roles, groups=[], kpis=[], summary={'cards': 0, 'scored': 0}, constants={},
                 period=None, sample=False)
    if ctx.none:
        return C.empty(ctx, **shape)
    mf = await month_figures(ctx, role)
    if mf is None:
        return {**shape, 'message': NO_DATA}
    m, as_of, projs = mf['month'], mf['as_of'], mf['projs']
    res = await kpi_results(ctx, [f['seat'].emp_id for f in mf['rows']], m)
    codes = {c for r in res.values() for c in r} | {T.KPI_MI}
    from app.models.entities import Employee
    from app.services.kpi_access import KpiAccess
    if not KpiAccess.is_full(getattr(ctx.p, 'roles', None), None):
        # a card lists only the KPIs assigned to the person it belongs to (KPI Access Master), not every KPI the engine holds
        acc = await KpiAccess(ctx.db).load()
        holders = (await ctx.db.scalars(select(Employee).where(Employee.id.in_([f['seat'].emp_id for f in mf['rows']])))).all()
        assigned = set().union(*(acc.codes_for(e) for e in holders)) if holders else set()
        codes = {c for c in codes if c in assigned or c == T.KPI_MI}
    # KPI weightage (kpi_person_weight): per seat, and the role's (most common among its people); each as a share of 100 %
    seat_w = await kpi_weights(ctx, [f['seat'].emp_id for f in mf['rows']])
    role_w = await role_weights(ctx, role, list(seat_w))
    codes |= set(role_w) | {c for w in seat_w.values() for c in w}
    codes = sorted(codes)
    meta = await kpi_names(ctx, codes)
    role_rows = weight_rows(role_w, meta)
    role_share = {r['id']: r['weight'] for r in role_rows}
    kpis = [{'id': c, 'kra': 'Project execution', 'name': meta.get(c, {}).get('name', c),
             'def': ('Installed meters (every WFM row) in the seat\'s areas against the GEN_001 target for the month. '
                     'This is the score.') if c == T.KPI_MI else 'Shown from the KPI engine; not part of the score.',
             'unit': meta.get(c, {}).get('unit'), 'weight': role_share.get(c),
             'better': 'low' if meta.get(c, {}).get('polarity', '').upper().startswith('NEG') else 'high',
             'freq': 'Monthly', 'type': 'Scored' if c == T.KPI_MI else 'Supporting',
             'source': 'WFM installations and KPI targets' if c == T.KPI_MI else 'KPI engine results',
             'live': c == T.KPI_MI or any(c in r for r in res.values())} for c in codes]
    # peer groups: by project for CI / DI / SDI, one group for CPM / EH
    cpm_of = {}
    for s in mf['seats']:
        if s.role == 'CPM':
            for t in s.tenders:
                cpm_of.setdefault(t, s.name)
    groups = defaultdict(list)
    for f in mf['rows']:
        k = 'all' if role in ('EH', 'CPM') else (f['seat'].tenders[0] if f['seat'].tenders else '')
        groups[k].append(f)
    out_groups = []
    counts = defaultdict(int)
    for k in sorted(groups, key=lambda x: C._tkey(x) if x != 'all' else (-1, '')):
        fs = groups[k]
        scored = [f for f in fs if f['ach'] is not None]
        rk = ranks(fs, 'ach')
        med = round(statistics.median([f['ach'] for f in scored]), 1) if scored else None
        bestv = max((f['ach'] for f in scored), default=None)
        ranked = len(scored) >= MIN_RANKED
        peer = {'n': len(scored), 'median': med, 'best': bestv, 'ranked': ranked,
                'reason': None if ranked else f'{len(scored)} seat(s) with a target; {MIN_RANKED} needed to rank.'}
        parent = None
        if k != 'all':
            p = projs.get(k) or {}
            parent = {'id': k, 'role': 'CPM', 'key': k, 'area': project_label(p, k), 'where': p.get('state') or '',
                      'name': cpm_of.get(k)}
        cards = []
        for f in fs:
            s = f['seat']
            r = res.get(s.emp_id, {})
            wfm = r.get('GEN_008A')
            state = 'scored' if f['ach'] is not None else 'no-target'
            counts[state] += 1
            b = band(f['ach'])
            if b:
                counts[b] += 1
            own = s.own.get(m)
            cards.append({
                'id': s.emp_id, 'role': s.role, 'key': s.code, 'parent': k, 'area': s.area,
                'where': ', '.join(project_label(projs.get(t) or {}, t) for t in s.tenders),
                'scope': {'projects': [project_label(projs.get(t) or {}, t) for t in s.tenders],
                          'areas': [a[3] for a in s.areas]},
                'month': ym(m), 'kind': 'live', 'name': s.name,
                'holder': {'name': s.name, 'empId': s.code, 'days': None, 'named': True},
                'state': state, 'scored': f['ach'] is not None,
                'reason': None if f['ach'] is not None else f'No GEN_001 target is set for {m:%B %Y}, so the card has no score.',
                'score': f['ach'], 'band': b,
                'gate': {'applied': False, 'fta': None, 'effect': 'none', 'band': b,
                         'reason': nr('First-time acceptance is') + ' No quality gate is applied.'},
                'progress': None,
                'mi': {'good': f['actual'], 'installs': int(wfm[1]) if wfm and wfm[1] is not None else None,
                       'target': f['plan'], 'ach': f['ach'], 'measuredAgainst': 'target',
                       'basis': f"Installed meters through {as_of:%d %b %Y} against the GEN_001 target for {m:%B %Y}."
                                + (' Installs = all rows in WFM (KPI engine, GEN_008A).' if wfm else '')},
                'plan': {'planned': own, 'share': None, 'v': None, 'late': None, 'source': 'my-plan' if own is not None else None},
                'bands': {'green': GREEN, 'amber': AMBER},
                'peer': {**peer, 'rank': rk.get(id(s)) if ranked else None, 'of': len(scored) if ranked else None},
                'weights': (wr := weight_rows(seat_w.get(s.emp_id) or role_w, meta)),
                'weightsBasis': 'own' if seat_w.get(s.emp_id) else 'role' if wr else None,
                'ownWeights': bool(seat_w.get(s.emp_id)) and bool(role_w) and seat_w[s.emp_id] != role_w,
                'weightTotal': 100 if wr else None, 'constantsVersion': None,
            })
        out_groups.append({'parent': parent, 'peer': peer, 'cards': cards})
    lock = await locked(ctx, [m, prev_month(m)])
    days_with = len({r for r in (await daily(ctx, m, month_end(m)))})
    msg = None
    if not mf['rows']:
        msg = f'No {titles.get(role, role)} seat is in your scope.'
    return {**shape, 'today': ctx.today.isoformat(), 'asOf': as_of.isoformat(), 'message': msg,
            'period': {'key': ym(m), 'month': ym(m), 'status': 'closed' if m in lock else 'open', 'from': m.isoformat(),
                       'to': month_end(m).isoformat(), 'label': 'KPI period locked' if m in lock else 'Live, not closed'},
            'months': [{'month': ym(m), 'status': 'closed' if m in lock else 'open'},
                       {'month': ym(prev_month(m)), 'status': 'closed' if prev_month(m) in lock else 'open'}],
            'close': {'month': ym(m), 'from': m.isoformat(), 'to': month_end(m).isoformat(),
                      'partial': as_of < month_end(m), 'daysWithRows': days_with,
                      'workingDays': T.month_wdays(m),
                      'note': f'Figures through {as_of:%d %b %Y}. ' + ('The KPI period is locked.' if m in lock else 'No month close is stored; the cards are worked out from live figures.')},
            'constants': {'GREEN': GREEN, 'AMBER': AMBER, 'MIN_RANKED': MIN_RANKED},
            'weightsConfirmed': None, 'labels': {}, 'kpis': kpis, 'groups': out_groups,
            'weights': {'rows': role_rows, 'total': 100 if role_rows else None},
            'summary': {'cards': sum(len(g['cards']) for g in out_groups), 'scored': counts['scored'],
                        'green': counts['green'], 'amber': counts['amber'], 'red': counts['red'],
                        'states': {k: v for k, v in counts.items() if k in ('scored', 'no-target')}}}


# ================================================================= view/<period>/<area>  (Overview)

VIEW_KIND = {'day': 'today', 'week': 'week', 'month': 'month', 'quarter': 'quarter', 'ytd': 'year'}
VIEW_LABEL = {'day': 'Day', 'week': 'Week', 'month': 'Month', 'quarter': 'Quarter', 'ytd': 'Year to date'}


async def parallel_reads(ctx, *jobs):
    """Run read-only jobs (each `job(ctx) -> awaitable`) at the same time, each on its own database session (one
    AsyncSession cannot run two queries at once). Answers come back in the order of the jobs."""
    import asyncio
    from dataclasses import replace
    from app.db.session import SessionLocal

    async def one(job):
        async with SessionLocal() as db:
            return await job(replace(ctx, db=db))
    return await asyncio.gather(*(one(j) for j in jobs))


async def wfm_scan(ctx, plo, lo, hi, key_col, extra=None) -> list[tuple]:
    """WFM rows from plo to hi in the person's areas, one pass:
    (child key, agency, invalid reason, valid, in the current period (>= lo), rows, last day)."""
    inner = select(key_col.label('k'), W.agency_name.label('ag'), W.invalid_reason.label('r'),
                   W.is_valid.label('v'), case((W.work_date >= lo, 1), else_=0).label('cur'),
                   W.work_date.label('d'), W.rows.label('n')).where(W.work_date >= plo, W.work_date <= hi)
    w = ctx.area_filter(W)
    if w is not None:
        inner = inner.where(w)
    if extra is not None:
        inner = inner.where(extra)
    s = nl(inner, W).subquery()
    q = select(s.c.k, s.c.ag, s.c.r, s.c.v, s.c.cur, func.sum(s.c.n), func.max(s.c.d)).group_by(
        s.c.k, s.c.ag, s.c.r, s.c.v, s.c.cur)
    return [(k, ag, r, bool(v), bool(c), int(n or 0), last) for k, ag, r, v, c, n, last in (await ctx.db.execute(q)).all()]


async def installer_counts(ctx, plo, lo, hi, key_col=None, extra=None) -> dict:
    """Distinct installers with valid installations, from plo to hi, split at lo: {(key, current?): n}, and the
    totals over all keys as {(None, current?): n}. One pass over the installer-day table."""
    cols = [D.installer_id.label('i'), case((D.work_date >= lo, 1), else_=0).label('cur')]
    if key_col is not None:
        cols.append(key_col.label('k'))
    inner = select(*cols).where(D.work_date >= plo, D.work_date <= hi, D.valid_mi > 0)
    w = ctx.area_filter()
    if w is not None:
        inner = inner.where(w)
    if extra is not None:
        inner = inner.where(extra)
    s = nl(inner, D).subquery()
    out = {}
    for c, n in (await ctx.db.execute(select(s.c.cur, func.count(func.distinct(s.c.i))).group_by(s.c.cur))).all():
        out[(None, bool(c))] = int(n or 0)
    if key_col is not None:
        q = select(s.c.k, s.c.cur, func.count(func.distinct(s.c.i))).group_by(s.c.k, s.c.cur)
        for k, c, n in (await ctx.db.execute(q)).all():
            out[(k, bool(c))] = int(n or 0)
    return out


@route(r'view/(?P<period>day|week|month|quarter|ytd)(?:/(?P<a>[^/]+))?(?:/(?P<b>[^/]+))?')
async def view(ctx, period, a=None, b=None):
    shape = dict(kpis={}, prev={}, rag=None, children=[], childLevel=None, trend=[], agencies=[], projects=[],
                 amisp={'totals': {'termsMessage': nr('AMISP contract terms are')}, 'projects': []}, highlights=[],
                 exceptions=[], exceptionCounts={}, dataQuality={}, run={}, stars=[], completeness={}, waterfall={},
                 sample=False)
    if ctx.none:
        return C.empty(ctx, **shape)
    alldays = await daily(ctx, valid=True)   # the Overview shows Good beside Installed
    as_of = await as_of_of(ctx, alldays)
    if as_of is None:
        return {**shape, 'message': NO_DATA, 'completeness': {'banners': [NO_DATA]}}
    seats, projs = await load_seats(ctx)
    names = await C.area_names(ctx)
    # the node: everything in scope, a project, or a circle of a project
    tender = circle = None
    if a and a not in ('all', 'india'):
        for t in ctx.tenders:
            code = slug((projs.get(t) or {}).get('code') or f'TN-{t}')
            if a == code or a.startswith(code + '-') or a == slug(project_label(projs.get(t) or {}, t)):
                tender = t
                break
        if tender is None:
            return {**shape, 'message': 'That project is not in your areas.', 'completeness': {'banners': ['That project is not in your areas.']}}
        if b:
            for (t, lv, code), nm in names.items():
                if t == tender and lv == 'CIRCLE' and (slug(nm) == b or slug(code) == b):
                    circle = code
                    break
            if circle is None:
                return {**shape, 'message': 'That circle is not in your areas.', 'completeness': {'banners': ['That circle is not in your areas.']}}
    own_level = False
    if not a or a in ('all', 'india'):
        # Open on the person's own level so the highlights name the best part of it: a CPM sees the best circle of the
        # project, a CI the best division of the circle (a project head with several projects keeps the best project).
        mine = next((s for s in seats if s.emp_id == ctx.emp.id), None)
        if mine and mine.role == 'CPM' and len(mine.tenders) == 1:
            tender = mine.tenders[0]
        elif mine and mine.role == 'CI':
            ca = [x for x in mine.areas if x[1] == 'CIRCLE']
            if len(ca) == 1:
                tender, circle = ca[0][0], ca[0][2]
    own_level = bool(tender) and not a or (bool(tender) and a in ('all', 'india'))
    if circle:
        extra, key_col, key_mi, child_level = and_(D.tender_no == tender, D.circle_code == circle), D.division_code, W.division_code, 'division'
        extra_mi = and_(W.tender_no == tender, W.circle_code == circle)
        node_name = names.get((tender, 'CIRCLE', circle), circle)
    elif tender:
        extra, key_col, key_mi, child_level = D.tender_no == tender, D.circle_code, W.circle_code, 'circle'
        extra_mi = W.tender_no == tender
        node_name = project_label(projs.get(tender) or {}, tender)
    else:
        extra, key_col, key_mi, child_level = None, D.tender_no, W.tender_no, 'project'
        extra_mi = None
        node_name = 'All your areas'
    node_days = await daily(ctx, extra=extra, valid=True) if extra is not None else alldays
    kind = VIEW_KIND[period]
    # Today (the day itself), week / month / quarter / year to date are those of today or of the day picked with the
    # period stepper (ctx.today), as the Today page and My KPIs read them - not of the newest day with figures, which
    # can lie in a period that has ended (and made a picked day show the same old day).
    n_as_of = ctx.today
    lo, hi, label = T.range_of(kind, n_as_of)
    thr = T.done_through(n_as_of, node_days)
    if kind == 'today':
        lo = hi = n_as_of
        before = [d for d in node_days if d < lo]
        plo = phi = max(before) if before else lo - timedelta(days=1)
        label = f'{n_as_of:%d %b %Y}'
    else:
        span = (n_as_of - lo).days + 1
        phi = lo - timedelta(days=1)
        plo = phi - timedelta(days=span - 1)

    def plans_of(key) -> dict:
        if child_level == 'project':
            return merge_plans(node_seats(ctx, seats, key))
        if child_level == 'circle':
            return merge_plans(node_seats(ctx, seats, tender, circle=key))
        return merge_plans(node_seats(ctx, seats, tender, division=key))

    if circle:
        node_plans = merge_plans(node_seats(ctx, seats, tender, circle=circle))
        node_targets = merge_targets(node_seats(ctx, seats, tender, circle=circle))
    elif tender:
        node_plans = merge_plans(node_seats(ctx, seats, tender))
        node_targets = merge_targets(node_seats(ctx, seats, tender))
    else:
        # everything in scope: the person's own GEN_001 plan and target (else the top seats'), as the Today page
        node_plans = viewer_plans(ctx, seats)
        node_targets = viewer_targets(ctx, seats)

    # installations by child and day (valid) and installer counts
    q = select(key_col, D.work_date, func.sum(D.valid_mi), func.count(func.distinct(D.installer_id))).where(
        D.work_date >= plo, D.work_date <= n_as_of, D.valid_mi > 0).group_by(key_col, D.work_date)
    w = ctx.area_filter()
    if w is not None:
        q = q.where(w)
    if extra is not None:
        q = q.where(extra)
    # The three heavy reads are independent: run them at the same time, each on its own connection.
    async def _byday(c):
        return [(k, d, int(v or 0), int(n or 0)) for k, d, v, n in (await c.db.execute(nl(q, D))).all()]
    # every WFM row (valid or not) of both periods in one pass: installs, acceptance, data flags, agencies
    # (the previous period's WFM rows only for periods up to a month: a year of raw rows twice is too slow)
    async def _rows_day(c):   # every WFM row (valid or not) a day: the Trend's installed count
        rq = select(W.work_date, func.sum(W.rows)).where(W.work_date >= lo, W.work_date <= n_as_of).group_by(W.work_date)
        aw = c.area_filter(W)
        if aw is not None:
            rq = rq.where(aw)
        if extra_mi is not None:
            rq = rq.where(extra_mi)
        return {d: int(n or 0) for d, n in (await c.db.execute(nl(rq, W))).all()}
    byday, inst_day, ic, scan = await parallel_reads(
        ctx, _byday, _rows_day,
        lambda c: installer_counts(c, plo, lo, n_as_of, key_col, extra),
        lambda c: wfm_scan(c, plo if (n_as_of - lo).days <= 31 else lo, lo, n_as_of, key_mi, extra_mi))
    techs_now = {k: n for (k, c), n in ic.items() if c and k is not None}
    wfm_now, wfm_prev = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    dq_acc, ag_acc = defaultdict(lambda: [0, None]), defaultdict(lambda: [0, 0])
    for k, ag, reason, valid, cur, n, last in scan:
        tgt = wfm_now if cur else wfm_prev
        tgt[k][0] += n
        tgt[k][1] += n if valid else 0
        if cur:
            ag_acc[ag][0] += n
            ag_acc[ag][1] += n if valid else 0
            if not valid:
                dq_acc[reason][0] += n
                dq_acc[reason][1] = max(filter(None, [dq_acc[reason][1], last]), default=None)
    wfm_now = {k: tuple(v) for k, v in wfm_now.items()}
    wfm_prev = {k: tuple(v) for k, v in wfm_prev.items()}

    def figs(keys, a_lo, a_hi, techs, wfm, plans, now=False):
        rows = [r for r in byday if r[0] in keys and a_lo <= r[1] <= a_hi]
        good = sum(r[2] for r in rows)
        idays = sum(r[3] for r in rows)
        days = len({r[1] for r in rows})
        allrows = sum(wfm.get(k, (0, 0))[0] for k in keys)
        valid = sum(wfm.get(k, (0, 0))[1] for k in keys)
        if now and kind != 'today':   # the period plan as My KPIs adds it up (not pro-rated); the pace is secondary
            plan = T.period_plan(plans, kind, lo, hi, n_as_of) if plans else None
            ptd = (T.plan_between(plans, lo, thr) if thr >= lo else 0) if plans else None
        else:
            plan = T.plan_between(plans, a_lo, a_hi) if plans else None
            ptd = plan
        return {'good': good, 'installs': allrows or None, 'gpt': round(good / idays, 2) if idays else None,
                'ipt': round(allrows / idays, 2) if allrows and idays else None,   # installed per technician a day
                'goodPerDay': round(good / days) if days else None, 'acceptance': pct_of(valid, allrows),
                'techs': sum(techs.get(k, 0) for k in keys) if len(keys) == 1 else None, 'days': days,
                'installerDays': idays, 'plan': plan, 'pct': pct_of(good, plan), 'planToDate': ptd,
                'pctToDate': pct_of(good, ptd), 'target': None,
                'attendance': None, 'present': None, 'rostered': None, 'goLive': None, 'visitSuccess': None,
                'sla': None, 'pending': None, 'revisits': None, **attend(idays, techs.get(next(iter(keys)), 0) if len(keys) == 1 else 0, days)}

    def attend(idays, techs, days):
        """Attendance as technician-days worked (a technician with at least one WFM installation that day) out of
        technician-days available (distinct technicians x days with figures); there is no attendance register."""
        if not (idays and techs and days):
            return {}
        rost = techs * days
        return {'present': idays, 'rostered': rost, 'attendance': round(min(100.0, idays * 100 / rost), 1)}

    child_keys = sorted({r[0] for r in byday} | set(wfm_now), key=lambda x: C._tkey(x) if x else (9, ''))
    if child_level == 'project':
        child_keys = [t for t in ctx.tenders if t in set(child_keys) or node_seats(ctx, seats, t)]
    all_keys = set(child_keys) | {r[0] for r in byday}
    k_now = figs(all_keys, lo, n_as_of, {}, wfm_now, node_plans, now=True)
    k_prev = figs(all_keys, plo, phi, {}, wfm_prev, node_plans)
    # distinct technicians over the whole node
    k_now['techs'] = ic.get((None, True), 0)
    k_prev['techs'] = ic.get((None, False), 0)
    k_now.update(attend(k_now['installerDays'], k_now['techs'], k_now['days']))
    k_prev.update(attend(k_prev['installerDays'], k_prev['techs'], k_prev['days']))
    # GEN_001 target of the period (kpi_target.target_value, summed over the node's seats; a week or day takes its
    # share of the month by working days, a quarter / year the months to date) - the Today page's period_block
    blk = pblock(ctx, kind, {d: v for d, v in node_days.items() if d <= n_as_of}, node_plans, node_targets)
    if kind == 'week':
        blk = week_master(blk, node_plans, node_targets)
        k_now['plan'], k_now['pct'] = blk.get('plan'), pct_of(k_now['good'], blk.get('plan'))
    k_now['periodTarget'] = blk.get('target')
    k_now['periodTargetPct'] = pct_of(k_now['good'], blk.get('target'))
    k_now['current'], k_now['required'] = blk.get('current'), blk.get('required')

    def child_name(k):
        if child_level == 'project':
            return project_label(projs.get(k) or {}, k)
        lv = 'CIRCLE' if child_level == 'circle' else 'DIVISION'
        return names.get((tender, lv, k)) or k or '(no code)'

    children = []
    for k in child_keys:
        pl = plans_of(k)
        f = figs({k}, lo, n_as_of, techs_now, wfm_now, pl, now=True)
        children.append({'key': k, 'name': child_name(k), 'kpis': f, 'rag': band(f['pctToDate']),
                         'holder': ', '.join(s.name for s in (node_seats(ctx, seats, k) if child_level == 'project' else
                                                              node_seats(ctx, seats, tender, circle=k) if child_level == 'circle' else
                                                              node_seats(ctx, seats, tender, division=k)))})
    trend_rows = defaultdict(lambda: [0, 0])
    for k, d, v, n in byday:
        if lo <= d <= n_as_of:
            trend_rows[d][0] += v
            trend_rows[d][1] += n
    for d, n in inst_day.items():
        if n:
            trend_rows[d]   # a day whose rows were all rejected still shows its installed count
    trend = [{'d': d.isoformat(), 'good': v, 'installs': inst_day.get(d, v), 'present': n,
              'ipt': round(inst_day.get(d, v) / n, 2) if n else None, 'gpt': round(v / n, 2) if n else None,
              'attendance': round(min(100.0, n * 100 / k_now['techs']), 1) if n and k_now['techs'] else None}
             for d, (v, n) in sorted(trend_rows.items())]

    # projects in the node: plan vs actual for the period, run rate and the rate needed to the period's end
    projects = []
    for t in ([tender] if tender else ctx.tenders):
        pl = merge_plans(node_seats(ctx, seats, t)) if not circle else node_plans
        rows = [r for r in byday if lo <= r[1] <= n_as_of and (r[0] == t if child_level == 'project' else True)]
        done = sum(r[2] for r in rows)
        p_thr = n_as_of if kind == 'today' else thr
        plan = (T.period_plan(pl, kind, lo, hi, n_as_of) if kind != 'today' else T.plan_between(pl, lo, n_as_of)) if pl else None
        plan_td = (T.plan_between(pl, lo, p_thr) if p_thr >= lo else 0) if pl else None
        plan_all = T.plan_between(pl, lo, hi) if pl else None
        tg_node = (merge_targets(node_seats(ctx, seats, t)) if not circle else
                   merge_targets(node_seats(ctx, seats, tender, circle=circle)))
        if plan_all is None and tg_node:   # no uploaded plan: the rate needed is towards the target
            plan_all = T.plan_between(tg_node, lo, hi)
        t_full = (T.period_plan(tg_node, kind, lo, hi, n_as_of) if kind != 'today' else T.plan_between(tg_node, lo, n_as_of)) if tg_node else None
        wd = T.wdays(lo, p_thr)
        left = T.wdays(p_thr + timedelta(days=1), hi)
        p = pct_of(done, plan)
        st = status_of(pct_of(done, plan_td))   # the status is the pace: installs against the plan to date
        projects.append({'name': project_label(projs.get(t) or {}, t), 'scope': plan, 'done': done, 'pct': p,
                         'planToDate': plan_td, 'pctToDate': pct_of(done, plan_td),
                         'target': t_full, 'targetPct': pct_of(done, t_full),
                         'requiredBasis': 'plan' if plan is not None else ('target' if t_full else None),
                         'runRate': round(done / wd, 1) if wd else None,
                         'required': round(max(plan_all - done, 0) / left, 1) if plan_all is not None and left and hi >= ctx.today else None,
                         'forecast': None, 'end': None, 'daysLate': None, 'status': st,
                         'note': (f'Plan for {label}: {fmt(plan)}; to date {fmt(plan_td)} (GEN_001 plan as on My KPIs). ' if plan else
                                  (f'No installation plan uploaded; target {fmt(t_full)}, the rate needed is to reach the target. ' if t_full else 'No GEN_001 plan or target set. '))
                         + nr('Contract scope and end date are'), 'partial': circle is not None})

    # data flags: why WFM rows were not counted
    dq_rows = [(r, n, l) for r, (n, l) in dq_acc.items()]
    flags = [{'rule': slug(r or 'unknown'), 'label': r or 'No reason given', 'level': 'review', 'area': node_name,
              'last': l.isoformat() if l else None, 'reason': f'{n:,} WFM rows not counted as valid', 'count': int(n)}
             for r, n, l in sorted(dq_rows, key=lambda x: -x[1])]
    data_quality = {'total': sum(f['count'] for f in flags), 'from': lo.isoformat(),
                    'byRule': [{'rule': f['rule'], 'label': f['label'], 'count': f['count']} for f in flags],
                    'flags': flags, 'note': 'Rows of the WFM export that were not counted as valid installations, by reason.'}

    # agencies (from the WFM rows)
    agencies = []
    for nm, (n, v) in ag_acc.items():
        agencies.append({'name': nm or 'Not named in WFM', 'techs': None, 'good': v, 'installs': n,
                         'gpt': None, 'attendance': None, 'acceptance': pct_of(v, int(n or 0)), 'sla': None,
                         'pending': None, 'rag': None})

    # top technicians: installed (every WFM row) a working day, over enough days. The installer-day table (valid rows
    # only) gives a shortlist fast; the installed count is then read from the raw rows of the shortlisted people.
    min_days = 1 if kind == 'today' else min(5, max(T.wdays(lo, n_as_of) // 2, 1))
    st_q = select(D.installer_id, func.sum(D.valid_mi), func.count(func.distinct(D.work_date))).where(
        D.work_date >= lo, D.work_date <= n_as_of, D.valid_mi > 0).group_by(D.installer_id)
    w = ctx.area_filter()
    if w is not None:
        st_q = st_q.where(w)
    if extra is not None:
        st_q = st_q.where(extra)
    st_rows = [(i, int(g or 0), int(dd or 0)) for i, g, dd in (await ctx.db.execute(nl(st_q, D))).all()]
    st_rows = sorted([r for r in st_rows if r[2] >= min_days], key=lambda r: (-(r[1] / r[2]), -r[1]))[:60]
    stars = []
    if st_rows:
        nq = select(MI.installer_id, func.max(MI.installer_name), func.max(MI.agency_name), func.max(MI.circle_name),
                    func.count()).where(
            MI.installer_id.in_([r[0] for r in st_rows]), MI.work_date >= lo, MI.work_date <= n_as_of).group_by(MI.installer_id)
        w = ctx.area_filter(MI)
        if w is not None:
            nq = nq.where(w)
        if tender:
            nq = nq.where(MI.tender_no == tender)
        if circle:
            nq = nq.where(MI.circle_code == circle)
        nm = {i: (n, ag, c, int(cnt or 0)) for i, n, ag, c, cnt in (await ctx.db.execute(nl(nq, MI))).all()}
        for i, g, dd in st_rows:
            n, ag, c, inst = nm.get(i, (None, None, None, g))
            stars.append({'id': i, 'name': n or i, 'agency': ag, 'state': None, 'circle': c, 'zone': None, 'good': g,
                          'installs': inst, 'ipd': round(inst / dd, 2), 'gpt': round(g / dd, 2), 'attendance': None, 'acceptance': None, 'days': dd})
        stars = sorted(stars, key=lambda s: (-s['ipd'], -s['installs']))[:10]

    # highlights from the figures
    highlights = []
    withp = [c for c in children if c['kpis']['pct'] is not None]
    if k_now['pct'] is not None and not own_level:   # a CPM / CI opens on their own area: the highlights are about its circles / divisions
        highlights.append({'tone': 'good' if k_now['pct'] >= GREEN else 'warn' if k_now['pct'] >= AMBER else 'bad',
                           'text': f"{node_name}: {fmt(k_now['good'])} installed against a plan of {fmt(k_now['plan'])} for {label} ({k_now['pct']}%)"
                                   + (f"; plan to date {fmt(k_now['planToDate'])} ({k_now['pctToDate']}%)." if kind != 'today' else '.')})
    if withp:
        bst = max(withp, key=lambda c: c['kpis']['pct'])
        wst = min(withp, key=lambda c: c['kpis']['pct'])
        highlights.append({'tone': 'good', 'text': f"Best {child_level}: {bst['name']} at {bst['kpis']['pct']}% of plan."})
        if wst is not bst:
            highlights.append({'tone': 'bad' if wst['kpis']['pct'] < AMBER else 'warn',
                               'text': f"Weakest {child_level}: {wst['name']} at {wst['kpis']['pct']}% of plan."})
    nop = [c['name'] for c in children if c['kpis']['plan'] is None]
    if nop:
        highlights.append({'tone': 'info', 'text': f"No GEN_001 target behind {len(nop)} {child_level}{'s' if len(nop) != 1 else ''}: {', '.join(nop[:5])}{' ...' if len(nop) > 5 else ''}."})
    n_latest = max((d for d in node_days if d <= ctx.today), default=n_as_of)
    behind = (ctx.today - n_latest).days
    if behind >= 2:
        highlights.append({'tone': 'warn', 'text': f'The newest figures are from {n_latest:%d %b %Y}, {behind} days ago.'})
    out = {**shape, 'period': {'id': period, 'label': f'{VIEW_LABEL[period]}: {label}', 'from': lo.isoformat(),
                                'to': n_as_of.isoformat()},
            'asOf': n_as_of.isoformat(), 'latest': n_latest.isoformat() if n_latest else None,
            'node': {'name': node_name, 'tender': tender, 'circle': circle},
            'kpis': k_now, 'prev': k_prev, 'rag': band(k_now['pctToDate']), 'children': children, 'childLevel': child_level,
            'trend': trend, 'agencies': agencies, 'projects': projects, 'highlights': highlights,
            'exceptionCounts': {'total': None}, 'dataQuality': data_quality,
            'run': {'nextWeek': {}, 'hindrances': {}, 'money': {}, 'league': {}},
            'stars': stars, 'starsRule': {'days': min_days}, 'projectsScopeLabel': 'Period plan',
            'starsNote': 'No technician has enough working days in this period yet.',
            'completeness': {'sentences': [
                'Good meters = valid installations in WFM. Installs = every WFM row (valid or not); acceptance = valid share of those rows.',
                'Plan = the GEN_001 plan of the area owners as My KPIs shows it (the uploaded installation plan, else the target) '
                'for the whole period; a week takes its share of the month by working days (Week calendar), a quarter or '
                'year the months to date. Plan to date = the same spread over the working days elapsed.',
                ]}}
    names_st = [f'view/{period}/{a}' + (f'/{b}' if b else ''), f'view/{period}/all', f'view/{period}/india']
    if not a or a in ('all', 'india'):
        names_st = [f'view/{period}/all', f'view/{period}/india']
    st = await stored_of(ctx, *names_st)
    used = fill_from_store(out, st, [f'{k}.{x}' for k in ('kpis', 'prev') for x in VIEW_NO_SOURCE], only_if_none=True)
    out = with_store(out, st, ['waterfall', 'amisp', 'exceptions', 'exceptionCounts', 'run.nextWeek', 'run.hindrances',
                               'run.money', 'run.league'], used, note_path=('completeness', 'sentences'))
    return note_gaps(out, (('attendance', 'kpis.attendance'), ('go-live', 'kpis.goLive'), ('visit success', 'kpis.visitSuccess'),
                           ('SLA', 'kpis.sla'), ('pending work', 'kpis.pending'), ('exceptions', 'exceptions'),
                           ('capacity', 'waterfall'), ('money', 'run.money'), ('hindrances', 'run.hindrances'),
                           ('next-week figures', 'run.nextWeek')), ('completeness', 'sentences'))


# ================================================================= briefing

@route(r'briefing(?:/(?P<period>today|week|month|quarter|year))?')
async def briefing(ctx, period=None):
    period = period or 'month'
    shape = dict(period_id=period, headline={'text': None}, position={}, change={}, points=[], decisions=DECISIONS_EMPTY, projects=[],
                 levers={}, areas={}, heads={}, cash={'hasMoney': False}, ahead={}, trajectory={}, trust={}, notes=[],
                 sample=False)
    if ctx.none:
        return C.empty(ctx, **shape)
    # installed meters (every WFM row), the same rows the per-project and per-seat figures below are summed from
    alldays = await daily(ctx)
    as_of = await as_of_of(ctx, alldays)
    if as_of is None:
        return {**shape, 'message': NO_DATA, 'headline': {'text': NO_DATA}}
    seats, projs = await load_seats(ctx)
    titles = await role_titles(ctx)
    plans = viewer_plans(ctx, seats)
    targets = viewer_targets(ctx, seats)
    area = await T.area_words(ctx.db, ctx.basis, ctx.owned)
    latest = as_of   # the newest day with figures (the last-7-days comparison, staleness)
    # Every period is read to today, or to the day picked with the period stepper (ctx.today), as the Today page and
    # My KPIs read it: "Today" is that day itself, WTD / MTD / QTD / YTD its periods (not the newest day with figures,
    # which made Today and a picked day show the same old day).
    as_of = ctx.today
    thr = T.done_through(as_of, alldays)
    m = month_start(as_of)
    pm = prev_month(m)
    month = pblock(ctx, 'month', alldays, plans, targets)
    # the window the briefing reads: today, the week, month, quarter or year to date
    if period == 'today':
        lo, p_hi = as_of, as_of
        pword = as_of.strftime('%d %b %Y')
        plan_d = T.plan_between(plans, as_of, as_of)
        tgt_d = T.plan_between(targets, as_of, as_of) if targets else None
        a_d = alldays.get(as_of, 0)
        blk = {**month, 'plan': plan_d, 'actual': a_d, 'target': tgt_d, 'targetPct': pct_of(a_d, tgt_d)}
        m_plan_full = plan_d
        m_plan_td = plan_d
    else:
        lo, p_hi, _ = T.range_of(period, as_of)
        pword = {'week': 'this week', 'month': f'{m:%B}', 'quarter': 'this quarter', 'year': 'this financial year'}[period]
        blk = month if period == 'month' else pblock(ctx, period, alldays, plans, targets)
        if period == 'week':
            blk = week_master(blk, plans, targets)
        m_plan_full = blk['plan']          # the period plan as My KPIs adds it up (not pro-rated)
        m_plan_td = blk['planToDate']      # the pace: the plan spread over the working days elapsed
    m_act = blk['actual'] or 0
    p_td = pct_of(m_act, m_plan_td)
    last_act = sum(v for d, v in alldays.items() if pm <= d <= month_end(pm))
    last_plan = round(plans[pm]) if plans.get(pm) is not None else None
    # current / required rates: the month's for Today and WTD, the period's own for MTD, QTD, YTD (as the Today page)
    rates = pblock(ctx, 'month', alldays, plans, targets, to_target=False) if period in ('today', 'week') else blk
    rq = rates.get('required') or {}

    # headline. Once the plan of a month / quarter / year is met, the figure follows the TARGET (as the Today and Command
    # Centre pages do): a plan that covers only some months would otherwise read as 800 % of plan.
    t_full = blk.get('target')
    plan_met = (period in ('month', 'quarter', 'year') and bool(m_plan_full) and m_act >= (m_plan_td or 0)
                and bool(t_full) and t_full > 0)
    if plan_met:
        tpct = pct_of(m_act, t_full)
        tone = 'green' if tpct is not None and tpct >= GREEN else 'amber' if tpct is not None and tpct >= AMBER else 'red'
        text = (f"{area['name']}: {fmt(m_act)} of {fmt(t_full)} meters installed in {pword} ({tpct}% of the target), "
                f"{fmt(max(t_full - m_act, 0))} to go for the target.")
        sub = (f"Plan {fmt(m_plan_td)} met ({pct_of(m_act, m_plan_td)}%), {fmt(m_act - (m_plan_td or 0))} ahead. "
               + (f"Needed now to reach the target: {rq['perDay']:,} a working day for {rq['daysLeft']} days." if rq.get('perDay') is not None else ''))
    elif m_plan_full:
        tone = 'green' if p_td is not None and p_td >= GREEN else 'amber' if p_td is not None and p_td >= AMBER else 'red'
        gap = (m_plan_td or 0) - m_act
        text = (f"{area['name']}: {fmt(m_act)} of {fmt(m_plan_full)} meters installed {'on' if period == 'today' else 'in'} {pword} "
                f"({pct_of(m_act, m_plan_full)}% of the {'day' if period == 'today' else 'period'}'s plan), "
                + (f'{fmt(gap)} behind the plan to date.' if gap > 0 else f'{fmt(-gap)} ahead of the plan to date.'))
        sub = (f"Plan to {as_of:%d %b}: {fmt(m_plan_td)} ({p_td}% met). "
               + (f"Needed now: {rq['perDay']:,} a working day for {rq['daysLeft']} days." if rq.get('perDay') is not None else ''))
    else:
        tone, text = 'info', f"{area['name']}: {fmt(m_act)} meters installed {'on' if period == 'today' else 'in'} {pword} so far."
        sub = ('No installation plan is uploaded for this period yet. '
               + (f"Target {fmt(blk['target'])}: {blk.get('targetPct') or 0}% met. " if blk.get('target') else '')
               + (f"Needed now to reach the target: {rq['perDay']:,} a working day for {rq['daysLeft']} days." if rq.get('perDay') is not None else ''))

    # projects in scope
    # one pass over the installer-day rows: three months back to the latest day, by day
    hist_lo = month_start(prev_month(prev_month(m)))
    w_hi = latest
    w_lo = latest - timedelta(days=6)
    b_hi, b_lo = w_lo - timedelta(days=1), w_lo - timedelta(days=7)
    allr = await area_rows(ctx, min(hist_lo, b_lo, lo), as_of, by_day=True)

    def rng(lo, hi):  # rows of a date range without the day: (t, c, d, s, valid, installer-days)
        return [r[:4] + r[5:] for r in allr if lo <= r[4] <= hi]
    cur_rows = rng(lo, as_of)
    hist = rng(hist_lo, month_end(pm))
    prj = []
    counts = defaultdict(int)
    for t in ctx.tenders:
        pl = merge_plans(node_seats(ctx, seats, t))
        t_as = as_of if period == 'today' else thr
        a = sum(r[4] for r in cur_rows if r[0] == t)
        plan_full = T.plan_between(pl, lo, p_hi) if period == 'today' else T.period_plan(pl, period, lo, p_hi, as_of)
        plan_all = T.plan_between(pl, lo, p_hi) if pl else None
        tg_p = merge_targets(node_seats(ctx, seats, t))
        if plan_all is None and tg_p:   # no uploaded plan: the rate needed is towards the target
            plan_all = T.plan_between(tg_p, lo, p_hi)
        plan_td = (T.plan_between(pl, lo, t_as) if t_as >= lo else 0) if pl else None
        p = pct_of(a, plan_td)
        wd = T.wdays(lo, t_as)
        left = T.wdays(t_as + timedelta(days=1), p_hi) if p_hi >= ctx.today else 0
        hd = T.wdays(hist_lo, pm)
        h = sum(r[4] for r in hist if r[0] == t)
        st = status_of(p)
        counts[st['state'] or 'unknown'] += 1
        prj.append({'name': project_label(projs.get(t) or {}, t), 'plan': plan_full, 'actual': a,
                    'pct': pct_of(a, plan_full), 'planToDate': plan_td, 'pctToDate': p,
                    'current': {'perDay': round(a / wd, 1) if wd else None, 'days': wd},
                    'typical': {'perDay': round(h / hd) if hd else None, 'days': hd},
                    'required': {'perDay': round(max(plan_all - a, 0) / left, 1) if plan_all and left else None, 'daysLeft': left},
                    'forecast': None, 'end': None, 'daysLate': None, 'status': st,
                    'note': (f'{p}% of the plan to {t_as:%d %b} ({fmt(plan_td)}). ' if p is not None else 'No GEN_001 target set for the month. ')
                    + 'Typical = average a working day over the two months before.'})

    # the cards count the parts of the person's own area: projects for a project head with several (SH), the circles of the
    # project for a CPM
    unit_label, unit_n, unit_counts = 'Projects', len(ctx.tenders), counts
    if viewer_role(ctx) == 'CPM' and len(ctx.tenders) == 1:
        t0 = ctx.tenders[0]
        nm = await C.area_names(ctx)
        circles = {r[1] for r in cur_rows if r[0] == t0 and r[1]} | {c for (tt, lv, c) in nm if tt == t0 and lv == 'CIRCLE'}
        unit_label, unit_n, unit_counts = 'Circles', len(circles), defaultdict(int)
        t_as0 = as_of if period == 'today' else thr
        for c in circles:
            pl = merge_plans(node_seats(ctx, seats, t0, circle=c))
            a = sum(r[4] for r in cur_rows if r[0] == t0 and r[1] == c)
            td = (T.plan_between(pl, lo, t_as0) if t_as0 >= lo else 0) if pl else None
            unit_counts[status_of(pct_of(a, td))['state'] or 'unknown'] += 1

    # heads: the seats below the person
    role, kids = child_seats(ctx, seats)
    prev_rows = rng(pm, month_end(pm))
    heads_rows, area_list = [], []
    for s in kids:
        sr = seat_rows(s, cur_rows)
        a = sum(r[4] for r in sr)
        idays = sum(r[5] for r in sr)
        t_as = as_of if period == 'today' else thr
        td = (T.plan_between(s.plans, lo, t_as) if t_as >= lo else 0) if s.plans else None
        p_full = T.plan_between(s.plans, lo, p_hi) if period == 'today' else T.period_plan(s.plans, period, lo, p_hi, as_of)
        la = sum(r[4] for r in seat_rows(s, prev_rows))
        lp = s.plans.get(pm)
        p = pct_of(a, td)
        heads_rows.append({'name': s.area, 'holder': s.name, 'month': {'actual': a, 'plan': p_full, 'pct': pct_of(a, p_full),
                                                                      'planToDate': td, 'pctToDate': p},
                           'last': {'actual': la, 'plan': lp, 'pct': pct_of(la, lp)}, 'status': status_of(p),
                           'daysLate': None})
        area_list.append({'name': s.area, 'perTech': round(a / idays, 2) if idays else None, 'target': None, 'good': a,
                          'attendance': None, 'rag': band(p), 'pct': p})
    heads_rows.sort(key=lambda r: (r['month']['pctToDate'] is None, r['month']['pctToDate'] or 0))
    ranked_areas = sorted([x for x in area_list if x['perTech'] is not None], key=lambda x: -x['perTech'])

    # what changed: the latest 7 days against the 7 before
    def wsum(lo, hi, i):
        return sum(r[i] for r in allr if lo <= r[4] <= hi)
    now_g, bef_g = wsum(w_lo, w_hi, 5), wsum(b_lo, b_hi, 5)
    now_d, bef_d = wsum(w_lo, w_hi, 6), wsum(b_lo, b_hi, 6)
    ic = await installer_counts(ctx, b_lo, w_lo, w_hi)
    now_t, bef_t = ic.get((None, True), 0), ic.get((None, False), 0)
    wdn, wdb = T.wdays(w_lo, w_hi), T.wdays(b_lo, b_hi)
    items = [
        {'id': 'good', 'label': 'Meters installed', 'now': now_g, 'before': bef_g, 'delta': now_g - bef_g},
        {'id': 'perDay', 'label': 'Installed a working day', 'now': round(now_g / wdn, 1) if wdn else None,
         'before': round(bef_g / wdb, 1) if wdb else None},
        {'id': 'techs', 'label': 'Installers at work', 'now': now_t, 'before': bef_t, 'delta': now_t - bef_t},
        {'id': 'perTech', 'label': 'Meters per installer-day', 'now': round(now_g / now_d, 2) if now_d else None,
         'before': round(bef_g / bef_d, 2) if bef_d else None},
    ]
    for it in items:
        if it.get('delta') is None and it['now'] is not None and it['before'] is not None:
            it['delta'] = round(it['now'] - it['before'], 2)

    # points to know
    points = []
    if m_plan_td:
        gap = m_plan_td - m_act
        points.append({'id': 'month', 'topic': {'today': 'Today', 'week': 'Week', 'month': 'Month', 'quarter': 'Quarter', 'year': 'Year'}[period], 'tone': 'good' if gap <= 0 else 'bad' if (p_td or 0) < AMBER else 'warn',
                       'text': f'{p_td}% of the plan to {as_of:%d %b}: {fmt(m_act)} of {fmt(m_plan_td)}' + (f', {fmt(gap)} behind.' if gap > 0 else '.')})
    ppd = T.plan_per_day(plans, latest)
    if ppd:
        d = alldays.get(latest, 0)
        points.append({'id': 'day', 'topic': 'Latest day', 'tone': 'good' if d >= round(ppd) else 'warn',
                       'text': f'{latest:%d %b}: {fmt(d)} installed against a day plan of {fmt(ppd)}.'})
    lag = [h for h in heads_rows if h['month']['pctToDate'] is not None and h['month']['pctToDate'] < AMBER]
    if kids:
        t_role = titles.get(role, role)
        if lag:
            points.append({'id': 'behind', 'topic': 'Behind', 'tone': 'bad',
                           'text': f"{len(lag)} of {len(kids)} {t_role} seats are below {AMBER}% of their plan to date: "
                                   + ', '.join(f"{h['name']} ({h['holder']}, {h['month']['pctToDate']}%)" for h in lag[:4])
                                   + (' ...' if len(lag) > 4 else '.')})
        top = [h for h in heads_rows if h['month']['pctToDate'] is not None]
        if top:
            b = max(top, key=lambda h: h['month']['pctToDate'])
            points.append({'id': 'best', 'topic': 'Best', 'tone': 'good',
                           'text': f"Best {t_role}: {b['name']} ({b['holder']}) at {b['month']['pctToDate']}% of plan to date."})
        notgt = [h for h in heads_rows if h['month']['plan'] is None]
        if notgt:
            points.append({'id': 'notarget', 'topic': 'Targets', 'tone': 'warn',
                           'text': f"{len(notgt)} {t_role} seat{'s have' if len(notgt) != 1 else ' has'} no GEN_001 target for {m:%B}: "
                                   + ', '.join(h['holder'] for h in notgt[:5]) + ('...' if len(notgt) > 5 else '.')})
    stale = (ctx.today - latest).days
    if stale >= 2:
        points.append({'id': 'stale', 'topic': 'Data', 'tone': 'warn',
                       'text': f'The newest installation figures are from {latest:%d %b %Y}, {stale} days ago. Upload the latest WFM files.'})
    if items[0]['before']:
        ch = round((now_g - bef_g) * 100 / bef_g, 1)
        points.append({'id': 'week', 'topic': 'Week', 'tone': 'good' if ch >= 0 else 'warn',
                       'text': f'Last 7 days: {fmt(now_g)} installed, {"+" if ch >= 0 else ""}{ch}% against the 7 days before.'})

    # the year (financial year from April)
    fy = m.year if m.month >= 4 else m.year - 1
    fy_lo, fy_hi = date(fy, 4, 1), date(fy + 1, 3, 31)
    months_fy = []
    d = fy_lo
    while d <= fy_hi:
        months_fy.append(d)
        d = month_start(month_end(d) + timedelta(days=1))
    lk = await locked(ctx, months_fy)
    by_month = defaultdict(int)
    for dd, v in alldays.items():
        if fy_lo <= dd <= as_of:
            by_month[month_start(dd)] += v
    traj = []
    for mm in months_fy:
        if mm > m:
            break
        pl = plans.get(mm)
        traj.append({'month': ym(mm), 'name': f'{mm:%b %Y}', 'plan': pl, 'actual': by_month.get(mm, 0),
                     'pct': pct_of(by_month.get(mm, 0), pl), 'running': mm == m, 'closed': mm in lk})
    done_traj = [t for t in traj if t['pct'] is not None and not t['running']]
    target_fy = sum(plans.get(mm, 0) for mm in months_fy) or None
    act_fy = sum(by_month.values())
    ptd = T.plan_between(plans, fy_lo, as_of)
    months_left = len([mm for mm in months_fy if mm >= m])
    best_m = max(traj, key=lambda t: t['actual']) if traj else None
    year = {'label': f'FY {fy}-{str(fy + 1)[2:]}', 'targetKind': 'GEN_001 monthly', 'target': target_fy, 'actual': act_fy,
            'planToDate': ptd, 'gap': (ptd - act_fy) if ptd is not None else None,
            'perMonth': round((target_fy - act_fy) / months_left) if target_fy and months_left else None,
            'remainingMonths': months_left, 'bestMonth': {'month': best_m['month'], 'name': best_m['name'], 'actual': best_m['actual']} if best_m else None}

    me_role = viewer_role(ctx)
    plan_word = {'today': 'today', 'week': 'week', 'month': f'{m:%B}', 'quarter': 'quarter', 'year': 'year'}[period]
    out = {**shape, 'period': {'from': lo.isoformat(), 'to': as_of.isoformat()}, 'asOf': as_of.isoformat(),
            'me': {'name': ctx.emp.full_name, 'role': me_role, 'roleLabel': titles.get(me_role) if me_role in ROLES else 'Administrator'},
            'headline': {'text': text, 'sub': sub, 'tone': tone},
            'position': {'planLabel': f'Plan, {plan_word}', 'plan': m_plan_full, 'actual': m_act, 'pct': pct_of(m_act, m_plan_full),
                         'target': blk.get('target'), 'targetPct': blk.get('targetPct'),
                         'planToDate': m_plan_td, 'pctToDate': p_td,
                         'planMet': plan_met,
                         'left': (max(t_full - m_act, 0) if plan_met else max(m_plan_full - m_act, 0) if m_plan_full else None),
                         'projects': unit_n, 'unitLabel': unit_label,
                         'onTrack': unit_counts['on-track'], 'atRisk': unit_counts['at-risk'], 'late': unit_counts['behind'],
                         'unknown': unit_counts['unknown'],
                         'labels': {'onTrack': f'On plan (>= {GREEN}%)', 'atRisk': f'Watch ({AMBER}-{GREEN}%)', 'late': f'Behind (< {AMBER}%)'}},
            'projectsPlanLabel': f'Plan, {plan_word}',
            'change': {'period': {'from': w_lo.isoformat(), 'to': w_hi.isoformat()}, 'target': None, 'items': items},
            'points': points, 'pointsLead': 3, 'projects': prj,
            'levers': {'message': nr('Capacity, attendance and acceptance (where meters were lost) are'),
                       'period': {'from': m.isoformat(), 'to': as_of.isoformat()}},
            'areas': {'level': ROLE_AREA.get(role, 'area').lower() if role else None, 'count': len(ranked_areas),
                      'best': ranked_areas[:3], 'weakest': list(reversed(ranked_areas[-3:])) if len(ranked_areas) > 3 else []},
            'heads': {'childLabel': f'{titles.get(role, role)}s' if role else 'Heads', 'month': ym(m),
                      'periodWord': {'today': f'on {as_of:%d %b %Y}', 'week': 'this week', 'month': 'this month',
                                     'quarter': 'this quarter', 'year': 'this financial year'}[period],
                      'from': lo.isoformat(), 'to': as_of.isoformat(),
                      'days': T.wdays(lo, thr if period != 'today' else as_of), 'lastMonth': ym(pm),
                      'node': {'name': area['name'], 'month': {'actual': m_act, 'plan': m_plan_full, 'pct': pct_of(m_act, m_plan_full)},
                               'last': {'actual': last_act, 'plan': last_plan, 'pct': pct_of(last_act, last_plan)},
                               'current': rates.get('current'), 'required': rates.get('required')},
                      'rows': heads_rows},
            'cash': {'hasMoney': False, 'message': nr('Billing, collection and cost figures are')},
            'ahead': {'nextWeek': {'message': nr('A next-week plan by area is')},
                      'hindrances': {'message': nr('Hindrances are')}, 'year': year},
            'trajectory': {'label': year['label'], 'months': traj,
                           'average': round(sum(t['pct'] for t in done_traj) / len(done_traj), 1) if done_traj else None},
            'trust': {'asOf': ctx.today.isoformat(), 'completeThrough': latest.isoformat(), 'behindDays': stale,
                      'complete': stale <= 1, 'toCheck': None, 'exceptions': None,
                      'close': {'month': ym(pm), 'closed': pm in lk},
                      'banners': ([f'Installation figures stop at {latest:%d %b %Y}.'] if stale >= 2 else [])
                      + ['Month close here = the KPI period lock in the KPI Library.']},
            'notes': ['Plan = the GEN_001 plan as My KPIs shows it (the uploaded installation plan, else the target) for the '
                      'whole period; plan to date = the same spread over the working days elapsed (Week calendar); '
                      'actual = valid WFM installations in your areas.',
                      nr('Contract scope and end dates are')]}
    out = with_store(out, await stored_of(ctx, 'briefing'), ['decisions', 'levers', 'cash', 'ahead.nextWeek',
                                                          'ahead.hindrances', 'trust.toCheck', 'trust.exceptions'])
    return note_gaps(out, (('decisions', 'decisions'), ('capacity losses', 'levers'), ('money', 'cash'),
                           ('next-week plans', 'ahead.nextWeek'), ('hindrances', 'ahead.hindrances')), ('notes',))




