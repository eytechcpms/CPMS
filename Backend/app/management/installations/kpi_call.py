"""Call any KPI on demand: pick a KPI, a place (State > Zone > Project > CI > DI > SDI, as deep as chosen) and a period
(day, week, month, quarter, half-year, year). The KPI's own formula from the KPI Library is evaluated on the operand
values taken from the source data of that place and period, with the version's missing-data / zero-denominator rules,
precision and rounding. Nothing is stored; every call reads the data as it is now.

Operand sources (the Data API of each operand):
  meter-comm            HES / MDM / SAT snapshot per area, as on the latest report date on or before the period end
  wfm-meter-installation  WFM installations of the dates in the period (installer-days etc. counted distinct)
  stock-inventory       stock ledger by month for the project (opening = first month, closing = last month)
  meter-devolution      devolution tracker, latest month on or before the period end (project level)
"""
import asyncio
import time
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import and_, func, or_, select, text

from app.management.installations.meter_kpis import calculate, jload, measure_value
from app.management.kpi_library.datasets import month_end
from app.models.kpi_data import MeterDevolution
from app.models.kpi_library import DataApi, KpiVersion
from app.models.location import LocationMaster, ProjectMaster
from app.models.meter_installation import MeterInstallInstallerDay
from app.models.meter_sources import MeterCommArea, StockInventoryMonth, WfmDayArea

NOLOCK = 'WITH (NOLOCK)'
APIS = ('meter-comm', 'wfm-meter-installation', 'stock-inventory', 'meter-devolution')
PERIODS = {'DAY': 'Day', 'WEEK': 'Week', 'MONTH': 'Month', 'QUARTER': 'Quarter', 'HALF': 'Half year',
           'YEAR': 'Calendar year', 'FY': 'Financial year (Apr-Mar)'}
LEVELS = ['state', 'zone', 'tender', 'circle', 'division', 'subdivision']
CHILD = {'state': 'tender', 'zone': 'tender', 'tender': 'circle', 'circle': 'division', 'division': 'subdivision',
         'subdivision': None}
CHILD_NAME = {'tender': 'Project', 'circle': 'Circle (CI)', 'division': 'Division (DI)', 'subdivision': 'Sub-division (SDI)'}
COLS = {'tender': 'tender_no', 'circle': 'circle_code', 'division': 'division_code', 'subdivision': 'subdivision_code'}

_cache: dict[str, tuple[float, dict]] = {}
TTL = 120
_geo: dict | None = None


def clear_cache() -> None:
    global _geo
    _cache.clear()
    _geo = None


# ---------------------------------------------------------------- period
def period_range(kind: str, d: date, week: dict | None = None) -> tuple[date, date, str]:
    if kind == 'DAY':
        return d, d, f'{d:%d %b %Y}'
    if kind == 'WEEK':
        if week:
            s, e = date.fromisoformat(week['start']), date.fromisoformat(week['end'])
            return s, e, f'{week["label"]} of {d:%b %Y} ({s:%d %b} to {e:%d %b})'
        s = d - timedelta(days=d.weekday())
        return s, s + timedelta(days=6), f'Week {s:%d %b} to {s + timedelta(days=6):%d %b %Y}'
    if kind == 'MONTH':
        return date(d.year, d.month, 1), month_end(d), f'{d:%B %Y}'
    if kind == 'QUARTER':
        q = (d.month - 1) // 3
        s = date(d.year, q * 3 + 1, 1)
        return s, month_end(date(d.year, q * 3 + 3, 1)), f'Q{q + 1} {d.year} ({s:%b} to {date(d.year, q * 3 + 3, 1):%b})'
    if kind == 'HALF':
        h = 0 if d.month <= 6 else 1
        return date(d.year, h * 6 + 1, 1), month_end(date(d.year, h * 6 + 6, 1)), f'H{h + 1} {d.year} ({"Jan to Jun" if h == 0 else "Jul to Dec"})'
    if kind == 'FY':
        y = d.year if d.month >= 4 else d.year - 1
        return date(y, 4, 1), date(y + 1, 3, 31), f'FY {y}-{str(y + 1)[2:]} (Apr {y} to Mar {y + 1})'
    return date(d.year, 1, 1), date(d.year, 12, 31), f'Year {d.year}'


# ---------------------------------------------------------------- places
async def geography(db) -> dict:
    """Location master (633 rows) in the shape the page's selectors need, plus the scope lookups."""
    global _geo
    if _geo:
        return _geo
    rows = (await db.execute(select(
        LocationMaster.state_code, LocationMaster.state_name, LocationMaster.zone_code, LocationMaster.zone_name,
        LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.circle_name, LocationMaster.division_code,
        LocationMaster.division_name, LocationMaster.subdivision_code, LocationMaster.subdivision_name,
    ).where(LocationMaster.is_active == True).with_hint(LocationMaster, NOLOCK, 'mssql'))).all()
    projects = {p.tender_no: p for p in (await db.scalars(select(ProjectMaster))).all()}
    _geo = {'rows': rows, 'projects': projects}
    return _geo


def place_options(geo: dict) -> dict:
    rows, projects = geo['rows'], geo['projects']
    states = sorted({(r.state_code, r.state_name or r.state_code) for r in rows if r.state_code})
    zones = sorted({(r.state_code, r.zone_code, r.zone_name or r.zone_code) for r in rows if r.zone_code})
    ptn = sorted({(r.state_code, r.zone_code, r.tender_no) for r in rows if r.tender_no})
    circles = sorted({(r.tender_no, r.zone_code, r.circle_code, r.circle_name or r.circle_code) for r in rows if r.circle_code})
    divisions = sorted({(r.tender_no, r.circle_code, r.division_code, r.division_name or r.division_code)
                        for r in rows if r.division_code})
    subs = sorted({(r.tender_no, r.circle_code, r.division_code, r.subdivision_code, r.subdivision_name or r.subdivision_code)
                   for r in rows if r.subdivision_code})

    def pname(t):
        p = projects.get(t)
        return f'{p.code} · {p.discom}' if p and p.discom else (p.code if p else f'Project {t}')
    return {
        'states': [{'code': a, 'name': b} for a, b in states],
        'zones': [{'state': a, 'code': b, 'name': c} for a, b, c in zones],
        'projects': [{'state': a, 'zone': b, 'code': t, 'name': pname(t)} for a, b, t in ptn],
        'circles': [{'tender': a, 'zone': b, 'code': c, 'name': n} for a, b, c, n in circles],
        'divisions': [{'tender': a, 'circle': b, 'code': c, 'name': n} for a, b, c, n in divisions],
        'subdivisions': [{'tender': a, 'circle': b, 'division': c, 'code': d, 'name': n} for a, b, c, d, n in subs],
    }


def build_scope(geo: dict, sel: dict) -> dict:
    """Selected place -> the tenders and the area codes to read, and its label."""
    rows = geo['rows']
    pick = [r for r in rows if (not sel.get('state') or r.state_code == sel['state'])
            and (not sel.get('zone') or r.zone_code == sel['zone'])
            and (not sel.get('tender') or r.tender_no == sel['tender'])
            and (not sel.get('circle') or r.circle_code == sel['circle'])
            and (not sel.get('division') or r.division_code == sel['division'])
            and (not sel.get('subdivision') or r.subdivision_code == sel['subdivision'])]
    tenders = sorted({r.tender_no for r in pick if r.tender_no})
    depth = max((i for i, k in enumerate(LEVELS) if sel.get(k)), default=-1)
    level = LEVELS[depth] if depth >= 0 else 'all'
    where = {}  # exact area filters, only when they narrow below the project
    if sel.get('zone') and not sel.get('circle'):
        where['circle_code'] = sorted({r.circle_code for r in pick if r.circle_code})
    if sel.get('circle'):
        where['circle_code'] = [sel['circle']]
    if sel.get('division'):
        where['division_code'] = [sel['division']]
    if sel.get('subdivision'):
        where['subdivision_code'] = [sel['subdivision']]
    names = {}
    for r in pick:
        names.setdefault(('state', r.state_code), r.state_name)
        names.setdefault(('zone', r.zone_code), r.zone_name)
        names.setdefault(('circle', r.circle_code), r.circle_name)
        names.setdefault(('division', r.division_code), r.division_name)
        names.setdefault(('subdivision', r.subdivision_code), r.subdivision_name)
    parts = []
    if sel.get('state'):
        parts.append(names.get(('state', sel['state'])) or sel['state'])
    if sel.get('zone'):
        parts.append(names.get(('zone', sel['zone'])) or sel['zone'])
    if sel.get('tender'):
        p = geo['projects'].get(sel['tender'])
        parts.append(p.code if p else f'Project {sel["tender"]}')
    for k in ('circle', 'division', 'subdivision'):
        if sel.get(k):
            parts.append(names.get((k, sel[k])) or sel[k])
    return {'tenders': tenders, 'where': where, 'level': level, 'label': ' › '.join(parts) or 'All states',
            'project_level': level in ('all', 'state', 'zone', 'tender'), 'names': names,
            'child': CHILD.get(level, 'tender') if level != 'all' else 'tender'}


# ---------------------------------------------------------------- operand data
def area_pred(model, sc: dict):
    c = [model.tender_no.in_(sc['tenders'])]
    for col, vals in sc['where'].items():
        c.append(getattr(model, col).in_(vals))
    return and_(*c)


def comm_fields():
    return [c for c in ('total_mi', 'total_mi_n3', 'never_comm', 'nc_not_in_hes', 'nc_not_registered', 'nc_inactive',
                        'nc_no_date', 'comm_ever', 'live', 'non_comm', 'hes_installed', 'missing_in_hes',
                        'missing_in_wfm_hes', 'wfm_meters', 'wfm_meters_mdm', 'mdm_meters', 'mdm_matched',
                        'missing_in_mdm', 'missing_in_wfm_mdm', 'no_meter_no', 'sat_count')]


async def comm_sums(db, sc, start, end, by: str | None):
    """meter_comm_area rows of the place with a report date on or before the period end, summed (per child area)."""
    q = select(MeterCommArea).where(area_pred(MeterCommArea, sc), MeterCommArea.report_date <= end) \
        .with_hint(MeterCommArea, NOLOCK, 'mssql')
    rows = (await db.scalars(q)).all()
    out: dict = defaultdict(lambda: {k: 0 for k in comm_fields()})
    dates = set()
    for r in rows:
        key = getattr(r, COLS[by]) if by else None
        for k in comm_fields():
            out[key][k] += getattr(r, k) or 0
        dates.add(r.report_date)
    return dict(out), {'as_on': max(dates).isoformat() if dates else None, 'rows': len(rows)}


async def wfm_sums(db, sc, start, end, by: str | None):
    """WFM installations of the period: sums plus distinct counts (installer-days = distinct project/installer/date)."""
    M = MeterInstallInstallerDay
    dim = getattr(M, COLS[by]) if by else None
    out = {}
    if not sc.get('heavy'):
        # plain sums only (valid / check / DT / HTCT / LTCT / WC): no distinct counts, so no per-installer grouping
        cols = [dim] if by else []
        q = select(*cols, func.sum(M.valid_mi), func.sum(M.check_mi), func.sum(M.dt_mi), func.sum(M.htct_mi),
                   func.sum(M.ltct_mi), func.sum(M.wc_mi)) \
            .where(area_pred(M, sc), M.work_date >= start, M.work_date <= end).with_hint(M, NOLOCK, 'mssql')
        if by:
            q = q.group_by(dim)
        for r in (await db.execute(q)).all():
            key, vals = (r[0], r[1:]) if by else (None, r)
            v, c, d, h, l, w = [float(x or 0) for x in vals]
            out[key] = {'valid_mi': v, 'check_mi': c, 'dt_mi': d, 'htct_mi': h, 'ltct_mi': l, 'wc_mi': w}
        return await _wfm_all_ids(db, sc, start, end, by, out)
    inner_cols = [M.tender_no, M.installer_id, M.work_date] + ([dim.label('dim')] if by else [])
    inner = select(*inner_cols, func.sum(M.valid_mi).label('v'), func.sum(M.check_mi).label('c'),
                   func.sum(M.dt_mi).label('d'), func.sum(M.htct_mi).label('h'), func.sum(M.ltct_mi).label('l'),
                   func.sum(M.wc_mi).label('w')) \
        .where(area_pred(M, sc), M.work_date >= start, M.work_date <= end) \
        .with_hint(M, NOLOCK, 'mssql').group_by(*inner_cols).subquery()
    outer_cols = ([inner.c.dim] if by else [])
    q = select(*outer_cols, func.sum(inner.c.v), func.sum(inner.c.c), func.sum(inner.c.d), func.sum(inner.c.h),
               func.sum(inner.c.l), func.sum(inner.c.w), func.count(),
               func.count(func.distinct(inner.c.work_date)),
               func.count(func.distinct(func.concat(inner.c.tender_no, '|', inner.c.installer_id))))
    if by:
        q = q.group_by(inner.c.dim)
    for r in (await db.execute(q)).all():
        key, vals = (r[0], r[1:]) if by else (None, r)
        v, c, d, h, l, w, days, work, inst = [float(x or 0) for x in vals]
        out[key] = {'valid_mi': v, 'check_mi': c, 'dt_mi': d, 'htct_mi': h, 'ltct_mi': l, 'wc_mi': w,
                    'installer_days': days, 'working_days': work, 'installer_count': inst}
    return await _wfm_all_ids(db, sc, start, end, by, out)


async def _wfm_all_ids(db, sc, start, end, by, out):
    """Add meters_in_wfm: every Response ID dated in the period (valid or not), from wfm_mi_day_area."""
    W = WfmDayArea
    wcol = [getattr(W, COLS[by])] if by else []
    wq = select(*wcol, func.sum(W.rows)).where(area_pred(W, sc), W.work_date >= start, W.work_date <= end) \
        .with_hint(W, NOLOCK, 'mssql')
    if by:
        wq = wq.group_by(*wcol)
    for r in (await db.execute(wq)).all():
        key, n = (r[0], r[1]) if by else (None, r[0])
        out.setdefault(key, {'valid_mi': 0.0, 'check_mi': 0.0, 'dt_mi': 0.0, 'htct_mi': 0.0, 'ltct_mi': 0.0, 'wc_mi': 0.0,
                             'installer_days': 0.0, 'working_days': 0.0, 'installer_count': 0.0})['meters_in_wfm'] = float(n or 0)
    for v in out.values():
        v.setdefault('meters_in_wfm', 0.0)
    return out, {}


HEAVY = {'installer_days', 'working_days', 'installer_count', 'mi_per_man_day'}  # need distinct installer-day counts


async def stock_sums(db, sc, start, end, by: str | None):
    """Monthly stock rows overlapping the period: opening of the first month, closing of the last, consumption and days
    summed. Project level only (the ledger has no area)."""
    if not sc['project_level']:
        return None, {'note': 'Inventory is kept per project; choose a project or higher.'}
    q = select(StockInventoryMonth).where(StockInventoryMonth.tender_no.in_(sc['tenders']),
                                          StockInventoryMonth.month_start >= date(start.year, start.month, 1),
                                          StockInventoryMonth.month_start <= end) \
        .with_hint(StockInventoryMonth, NOLOCK, 'mssql').order_by(StockInventoryMonth.month_start)
    per = defaultdict(list)
    for r in (await db.scalars(q)).all():
        per[r.tender_no].append(r)
    out: dict = defaultdict(lambda: {'opening_value': 0.0, 'closing_value': 0.0, 'consumption_value': 0.0, 'days': 0.0})
    for t, rs in per.items():
        key = t if by == 'tender' else None
        o = out[key]
        o['opening_value'] += float(rs[0].opening_value)
        o['closing_value'] += float(rs[-1].closing_value)
        o['consumption_value'] += sum(float(r.consumption_value) for r in rs)
        o['days'] = max(o['days'], float(sum(r.days for r in rs)))
    return (dict(out) or None), {'note': None if out else 'No stock ledger for this project and period.'}


async def devo_sums(db, sc, start, end, by: str | None):
    if not sc['project_level']:
        return None, {'note': 'The devolution tracker is kept per project; choose a project or higher.'}
    names = ['TN' + t for t in sc['tenders']] + sc['tenders']
    q = select(MeterDevolution).where(MeterDevolution.project.in_(names), MeterDevolution.meter_type == 'Total',
                                      MeterDevolution.month_start <= end)
    latest: dict = {}
    for r in (await db.scalars(q)).all():
        if r.project not in latest or r.month_start > latest[r.project].month_start:
            latest[r.project] = r
    out: dict = defaultdict(lambda: {'cumulative_mi': 0.0, 'devolved': 0.0})
    for p, r in latest.items():
        key = p[2:] if by == 'tender' and p.startswith('TN') else (p if by == 'tender' else None)
        out[key]['cumulative_mi'] += float(r.cumulative_mi or 0)
        out[key]['devolved'] += float(r.devolved or 0)
    return (dict(out) or None), {'note': None if out else 'No devolution data for this project.'}


READERS = {'meter-comm': comm_sums, 'wfm-meter-installation': wfm_sums, 'stock-inventory': stock_sums,
           'meter-devolution': devo_sums}


# ---------------------------------------------------------------- KPI list and evaluation
def usable(v: KpiVersion) -> bool:
    ops = jload(v.operands, {})
    return bool(v.actual_formula and ops and all(o.get('api') in APIS for o in ops.values()))


async def kpi_versions(db) -> dict[str, KpiVersion]:
    """Per KPI code: its published version, else the newest unpublished one (shown as a draft)."""
    out: dict[str, list[KpiVersion]] = defaultdict(list)
    for v in (await db.scalars(select(KpiVersion).where(KpiVersion.status.in_(
            ('PUBLISHED', 'DRAFT', 'RETURNED', 'SUBMITTED', 'APPROVED'))))).all():
        if usable(v):
            out[v.kpi_code].append(v)
    pick = {}
    for code, vs in out.items():
        vs.sort(key=lambda v: v.version_no)
        pub = [v for v in vs if v.status == 'PUBLISHED']
        pick[code] = (pub or vs)[-1]
    return pick


async def kpi_options(db) -> list[dict]:
    return [{'code': c, 'name': v.name, 'unit': v.unit, 'formula': v.actual_formula,
             'version': f'v{v.version_no} {v.status}' + ('' if v.status == 'PUBLISHED' else ' (awaiting approval)'),
             'category': v.category}
            for c, v in sorted((await kpi_versions(db)).items())]


async def operand_tables(db, v: KpiVersion, sc, start, end, by):
    """{api: (per-key sums | None, info)} for the APIs the formula reads, read once each, in parallel-free order."""
    apis = {o['api'] for o in jload(v.operands, {}).values()}
    res = {}
    for a in sorted(apis):
        res[a] = await READERS[a](db, sc, start, end, by)
    return res


def evaluate_kpi(v: KpiVersion, measures: dict, tables: dict, key):
    """Formula value for one key (None = the whole place) from the operand tables."""
    ok = True
    sums_by_api = {}
    notes = []
    for a, (table, info) in tables.items():
        s = (table or {}).get(key)
        if s is None:
            ok = False
            if info.get('note'):
                notes.append(info['note'])
        sums_by_api[a] = s
    operands_in = {}
    for name, op in jload(v.operands, {}).items():
        m = measures.get(op.get('api'), {}).get(op.get('measure'))
        s = sums_by_api.get(op.get('api'))
        operands_in[name] = None if (m is None or s is None) else measure_value(m, s)
    # calculate() works on one sums dict; give it an operand pre-evaluated view
    val, operands, msg = _calc(v, operands_in)
    if not ok and val is None and notes:
        msg = notes[0]
    return val, operands, msg


def _calc(v, operand_values: dict):
    """calculate() on already-evaluated operand values (each operand is its own measure value)."""
    fake_measures = {'_': {n: {'field': n} for n in operand_values}}
    shadow = type('V', (), {})()
    shadow.operands = __import__('json').dumps({n: {'api': '_', 'measure': n} for n in operand_values})
    for k in ('actual_formula', 'missing_data_rule', 'zero_denominator_rule', 'precision', 'rounding'):
        setattr(shadow, k, getattr(v, k))
    return calculate(shadow, fake_measures, operand_values)


async def call_kpi(db, kpi: str, sel: dict, kind: str, on: date, week: dict | None, by_child: bool = True) -> dict:
    start, end, plabel = period_range(kind, on, week)
    key = f'{kpi}|{sorted(sel.items())}|{kind}|{start}|{end}'
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return {**hit[1], 'cached': True}
    t0 = time.time()
    geo = await geography(db)
    sc = build_scope(geo, sel)
    if not sc['tenders']:
        return {'error': 'No project matches the selected place.'}
    v = (await kpi_versions(db)).get(kpi)
    if not v:
        return {'error': f'{kpi} has no formula that reads the source data yet.'}
    measures = {a.code: {m['name']: m for m in jload(a.measures, [])}
                for a in (await db.scalars(select(DataApi).where(DataApi.code.in_(list(APIS))))).all()}
    sc['heavy'] = any(o.get('measure') in HEAVY for o in jload(v.operands, {}).values())
    child = sc['child'] if by_child else None
    project_only = {o['api'] for o in jload(v.operands, {}).values()} & {'stock-inventory', 'meter-devolution'}
    if project_only and child != 'tender':
        child = None  # inventory / devolution exist per project only: no split below a project
    # whole-place figure first, then the split one level down (same reads, grouped)
    total_t = await operand_tables(db, v, sc, start, end, None)
    value, operands, msg = evaluate_kpi(v, measures, total_t, None)
    breakdown = []
    if child:
        parts_t = await operand_tables(db, v, sc, start, end, child)
        keys = set()
        for table, _ in parts_t.values():
            keys |= set((table or {}).keys())
        names = {}
        if child == 'tender':
            names = {t: (geo['projects'][t].code if t in geo['projects'] else t) for t in sc['tenders']}
        else:
            lvl = {'circle': 'circle', 'division': 'division', 'subdivision': 'subdivision'}[child]
            names = {k[1]: n for k, n in sc['names'].items() if k[0] == lvl}
        for k in sorted((k for k in keys if k is not None), key=str):
            val, ops, m = evaluate_kpi(v, measures, parts_t, k)
            breakdown.append({'code': k, 'name': names.get(k) or k, 'value': val, 'message': m, 'operands': ops})
    infos = {a: i for a, (_, i) in total_t.items()}
    notes = [i['note'] for i in infos.values() if i.get('note')]
    if infos.get('meter-comm', {}).get('as_on') and infos['meter-comm']['as_on'] != end.isoformat():
        notes.append(f'HES / MDM figures are as on {infos["meter-comm"]["as_on"]} (latest extract on or before the period end).')
    if 'stock-inventory' in infos:
        notes.append('Inventory is monthly: the months the period touches are used.')
    out = {'kpi': kpi, 'name': v.name, 'unit': v.unit, 'formula': v.actual_formula, 'operands': operands,
           'version': f'v{v.version_no} {v.status}' + ('' if v.status == 'PUBLISHED' else ' (awaiting approval)'),
           'value': value, 'message': msg, 'place': sc['label'], 'level': sc['level'], 'projects': sc['tenders'],
           'period': {'kind': kind, 'label': plabel, 'start': start.isoformat(), 'end': end.isoformat()},
           'as_on': infos.get('meter-comm', {}).get('as_on'), 'notes': notes,
           'breakdown_by': CHILD_NAME.get(child), 'breakdown': breakdown,
           'seconds': round(time.time() - t0, 2)}
    _cache[key] = (time.time(), out)
    return out
