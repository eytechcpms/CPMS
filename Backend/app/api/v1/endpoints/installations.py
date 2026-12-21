"""Meter installations (WFM exports): import status, KPI figures by area, and who owns which area.

Reading needs install_data:read (or :manage); changing area owners and recalculating needs install_data:manage.
"""
import asyncio
import time
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.entities import Employee, Designation
from app.models.meter_installation import (MeterInstallation, MeterInstallBatch, MeterInstallInstallerDay,
                                           InstallAreaOwner, BulkUploadJob)
from app.models.location import LocationMaster, ProjectMaster
from app.models.meter_sources import WfmDayArea as W, MeterCommArea, StockInventoryMonth, MeterSourceLoad
from app.management.installations import uploads
from app.management.installations import today as today_mod
from app.management.installations.service import (
    LEVELS, LEVEL_OF_DESIGNATION, figures, month_rows, compute_kpis, auto_assign_projects, wfm_counts, month_end,
)
from app.services.access_control import Principal, current_principal

from app.core.offload import run_in_worker
router = APIRouter(prefix='/installations', tags=['Meter installations'])

# Read hint for the big tables: the page answers from what is committed or being loaded, instead of waiting
# behind a bulk reload (which can hold table locks for many minutes). Answers are cached for a minute.
NOLOCK = 'WITH (NOLOCK)'
_CACHE_TTL = 60
_cache: dict[str, tuple[float, dict]] = {}


def clear_cache() -> None:
    _cache.clear()
    from app.management.installations import kpi_call
    kpi_call.clear_cache()


def can(p: Principal, write=False) -> None:
    perms = p.permissions
    if 'install_data:manage' in perms or (not write and 'install_data:read' in perms):
        return
    raise HTTPException(403, 'You do not have access to installation data.')


def parse_month(period: str | None) -> date:
    t = date.today()
    try:
        y, m = (int(x) for x in (period or f'{t:%Y-%m}').split('-')[:2])
        return date(y, m, 1)
    except ValueError:
        raise HTTPException(422, 'period must be YYYY-MM')


@router.get('/meter-sources')
async def meter_sources(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Per project: HES / MDM / stock-ledger loads and the communication and gap KPIs at the report date
    (meter_comm_area; see app/management/installations/meter_kpis.py for the definitions)."""
    can(p)
    A = MeterCommArea
    cols = ['total_mi', 'total_mi_n3', 'never_comm', 'nc_not_in_hes', 'nc_not_registered', 'nc_inactive', 'nc_no_date',
            'comm_ever', 'live', 'non_comm', 'hes_installed', 'missing_in_hes', 'missing_in_wfm_hes', 'wfm_meters',
            'wfm_meters_mdm', 'mdm_meters', 'mdm_matched', 'missing_in_mdm', 'missing_in_wfm_mdm', 'no_meter_no']
    hit = _cache.get('meter-sources')
    if hit and time.monotonic() - hit[0] < _CACHE_TTL:
        return hit[1]
    q = select(A.tender_no, func.max(A.report_date), func.max(A.mdm_report_date),
               *[func.sum(getattr(A, c)) for c in cols]).group_by(A.tender_no).with_hint(A, NOLOCK, 'mssql')
    # Only the small per-area table is read here (the raw HES / MDM tables hold millions of rows).
    inv = {}
    for r in (await db.scalars(select(StockInventoryMonth).order_by(StockInventoryMonth.month_start))).all():
        inv[r.tender_no] = r  # latest month per project

    def pct(a, b):
        return round(a * 100.0 / b, 2) if b else None
    out = []
    for row in (await db.execute(q)).all():
        t, rd, mrd, *vals = row
        f = dict(zip(cols, (int(v or 0) for v in vals)))
        i = inv.get(t)
        out.append({
            'tender_no': t, 'project': f'TN-{t}', 'report_date': rd.isoformat() if rd else None,
            'mdm_report_date': mrd.isoformat() if mrd else None, **f,
            'never_comm_pct': pct(f['never_comm'], f['total_mi']), 'non_comm_pct': pct(f['non_comm'], f['total_mi']),
            'live_pct': pct(f['live'], f['total_mi']), 'wfm_hes_gap_pct': pct(f['missing_in_hes'], f['total_mi']),
            'wfm_mdm_gap': f['missing_in_mdm'] + f['missing_in_wfm_mdm'],
            'wfm_mdm_gap_pct': pct(f['missing_in_mdm'] + f['missing_in_wfm_mdm'], f['wfm_meters_mdm']),
            'check_ok': f['never_comm'] + f['comm_ever'] == f['total_mi'],
            'inventory': None if i is None else {
                'month': i.month_start.isoformat(), 'opening': float(i.opening_value), 'closing': float(i.closing_value),
                'consumption': float(i.consumption_value), 'days': i.days,
                'inventory_days': float(i.inventory_days) if i.inventory_days is not None else None},
        })
    out.sort(key=lambda r: int(r['tender_no']) if r['tender_no'].isdigit() else 999)
    loads = defaultdict(dict)
    for r in (await db.scalars(select(MeterSourceLoad))).all():
        loads[r.tender_no][r.source.lower()] = {
            'file': r.file_name, 'file_rows': r.file_rows, 'meters': r.meters, 'unreadable': r.unreadable,
            'no_date': r.no_date, 'registered': r.registered,
            'report_date': r.report_date.isoformat() if r.report_date else None, 'loaded_at': r.loaded_at.isoformat()}
    # State / discom / name of each project (Project master), for the page's filters.
    info = {pm.tender_no: {'state_name': pm.state_name, 'discom': pm.discom, 'name': pm.name}
            for pm in (await db.scalars(select(ProjectMaster).where(ProjectMaster.is_active == True))).all()}  # noqa: E712
    blank = {'state_name': None, 'discom': None, 'name': None}
    for r in out:
        r.update(info.get(r['tender_no'], blank))
    res = {'projects': out,
           'loads': sorted(({'tender_no': t, 'project': f'TN-{t}', **info.get(t, blank), **v} for t, v in loads.items()),
                           key=lambda r: int(r['tender_no']) if r['tender_no'].isdigit() else 999),
           'states': sorted({i['state_name'] for i in info.values() if i['state_name']})}
    _cache['meter-sources'] = (time.monotonic(), res)
    return res


DATA_SOURCES = [
    ('WFM_DT', 'WFM · DT', 'WFM'), ('WFM_HTCT', 'WFM · HTCT', 'WFM'), ('WFM_LTCT', 'WFM · LTCT', 'WFM'),
    ('WFM_WC', 'WFM · WC Consumer', 'WFM'), ('HES', 'HES (Communication)', 'Meter data'), ('MDM', 'MDM (SAT Meters)', 'Meter data'),
    ('PLAN', 'MI Target & SAT Plan', 'Plan'), ('DEVOLUTION', 'Devolution', 'Devolution'), ('HINDRANCE', 'Hindrances (WC Exception)', 'Hindrances'),
    ('STOCK', 'Stock Ledger (Inventory Days)', 'Inventory'), ('WAREHOUSE', 'Warehouse Material', 'Inventory'),
    ('CONTRACTOR', 'Material at Contractor', 'Inventory'), ('INSTALLER_MAT', 'Material at Installer', 'Inventory'),
]


@router.get('/data-sources')
async def data_sources(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Every data source for every project: loaded or missing, records, the latest date in the data, when and from
    which file it was loaded. One row per project, one entry per source (see DATA_SOURCES)."""
    can(p)
    hit = _cache.get('data-sources')
    if hit and time.monotonic() - hit[0] < _CACHE_TTL:
        return hit[1]
    from sqlalchemy import text

    async def rows(sql: str):
        return (await db.execute(text(sql))).all()

    got: dict[tuple[str, str], dict] = {}

    def put(t, key, records, latest=None, loaded_at=None, file=None, note=None):
        if t is None:
            return
        got[(str(t), key)] = {
            'records': int(records or 0), 'latest': latest.isoformat() if hasattr(latest, 'isoformat') else latest,
            'loaded_at': loaded_at.isoformat() if hasattr(loaded_at, 'isoformat') else loaded_at, 'file': file, 'note': note}

    for t, cat, n, last in await rows(f'SELECT tender_no, category, SUM([rows]), MAX(work_date) FROM wfm_mi_day_area {NOLOCK} GROUP BY tender_no, category'):
        put(t, f'WFM_{cat}', n, last)
    # when the WFM files of a project were last loaded (Uploads screen jobs)
    for kind_cat, t_list, done in await rows(
            "SELECT category, ',' + REPLACE(ISNULL(projects, ''), ' ', '') + ',' + ISNULL(scope_tender, '') + ',', MAX(finished_at) "
            "FROM bulk_upload_job WHERE kind = 'WFM' AND status = 'DONE' GROUP BY category, projects, scope_tender"):
        for (t, key), v in got.items():
            if key == f'WFM_{kind_cat}' and (f',TN-{t},' in t_list or f',{t},' in t_list) and done:
                if not v['loaded_at'] or done.isoformat() > v['loaded_at']:
                    v['loaded_at'] = done.isoformat()
    for r in (await db.scalars(select(MeterSourceLoad))).all():
        put(r.tender_no, r.source.upper(), r.meters, r.report_date, r.loaded_at, r.file_name,
            f'{r.registered:,} registered in HES' if r.source.upper() == 'HES' and r.registered is not None else None)
    for t, n, mn, last, ld, f in await rows('SELECT tender_no, COUNT(*), MIN(month_start), MAX(month_start), MAX(loaded_at), MAX(source_file) FROM project_plan GROUP BY tender_no'):
        put(t, 'PLAN', n, last, ld, f, f'{mn:%b %Y} – {last:%b %Y}' if mn and last else None)
    for t, n, mi, dev, ld, f in await rows('SELECT tender_no, COUNT(*), SUM(mi), SUM(devolution), MAX(loaded_at), MAX(source_file) FROM devolution_area GROUP BY tender_no'):
        put(t, 'DEVOLUTION', n, None, ld, f, f'{int(mi or 0):,} MI · {int(dev or 0):,} devolved ({n} sub-divisions)')
    for t, n, last, ld, f in await rows('SELECT tender_no, SUM(meters), MAX(last_on), MAX(loaded_at), MAX(source_file) FROM wc_exception_group GROUP BY tender_no'):
        put(t, 'HINDRANCE', n, last, ld, f)
    for t, n, last in await rows('SELECT tender_no, COUNT(*), MAX(month_start) FROM stock_inventory_month GROUP BY tender_no'):
        put(t, 'STOCK', n, last, None, None, f'{n} months')
    for key, tbl in (('WAREHOUSE', 'warehouse_material'), ('CONTRACTOR', 'material_at_contractor'), ('INSTALLER_MAT', 'material_at_installer')):
        for t, n in await rows(f'SELECT tender_no, COUNT(*) FROM {tbl} {NOLOCK} GROUP BY tender_no'):
            put(t, key, n)
    pms = (await db.scalars(select(ProjectMaster).where(ProjectMaster.is_active == True))).all()  # noqa: E712
    tenders = {pm.tender_no for pm in pms} | {t for t, _ in got}
    info = {pm.tender_no: pm for pm in pms}
    out = []
    for t in sorted(tenders, key=lambda x: int(x) if x.isdigit() else 999):
        pm = info.get(t)
        srcs = [{'key': k, 'label': lab, 'group': grp, 'loaded': (t, k) in got, **got.get((t, k), {})} for k, lab, grp in DATA_SOURCES]
        out.append({'tender_no': t, 'project': f'TN-{t}', 'name': pm.name if pm else None, 'discom': pm.discom if pm else None,
                    'state_name': pm.state_name if pm else None, 'sources': srcs,
                    'loaded_count': sum(1 for s in srcs if s['loaded'])})
    res = {'sources': [{'key': k, 'label': lab, 'group': grp} for k, lab, grp in DATA_SOURCES], 'projects': out}
    _cache['data-sources'] = (time.monotonic(), res)
    return res


@router.get('/summary')
async def summary(state: str | None = None, db: AsyncSession = Depends(get_db),
                  p: Principal = Depends(current_principal)):
    """Per project and category: rows stored, valid installations, invalid rows by reason, dates, last import.

    One state at a time: `state` is a state name from the Project master; without it, the first state with
    installation data is returned. `state=ALL` returns every project. `states` lists the choices."""
    can(p)
    masters = (await db.scalars(select(ProjectMaster).where(ProjectMaster.is_active == True))).all()  # noqa: E712
    states = sorted({pm.state_name for pm in masters if pm.state_name})
    if not state:
        with_data = {t for (t,) in (await db.execute(select(W.tender_no).distinct()
                                                      .with_hint(W, NOLOCK, 'mssql'))).all()}
        state = next((s for s in states if any(pm.state_name == s and pm.tender_no in with_data for pm in masters)),
                     states[0] if states else 'ALL')
    key = f'summary:{state}'
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_TTL:
        return hit[1]
    tenders = None if state == 'ALL' else {pm.tender_no for pm in masters if pm.state_name == state}
    masters = [pm for pm in masters if tenders is None or pm.tender_no in tenders]
    # From the per-day table (millions of raw rows are summed there), plus the few rows without a date.
    q = select(W.tender_no, W.category, W.invalid_reason, func.sum(W.rows), func.min(W.work_date),
               func.max(W.work_date)).group_by(W.tender_no, W.category, W.invalid_reason).with_hint(W, NOLOCK, 'mssql')
    nq = select(MeterInstallation.tender_no, MeterInstallation.category, MeterInstallation.invalid_reason, func.count(),
                func.min(MeterInstallation.work_date), func.max(MeterInstallation.work_date)).where(
        MeterInstallation.work_date.is_(None)).group_by(MeterInstallation.tender_no, MeterInstallation.category,
                                                         MeterInstallation.invalid_reason) \
        .with_hint(MeterInstallation, NOLOCK, 'mssql')
    if tenders is not None:
        q = q.where(W.tender_no.in_(tenders))
        nq = nq.where(MeterInstallation.tender_no.in_(tenders))
    agg = [(f'TN-{t}', t, c, r, int(n or 0), lo, hi) for t, c, r, n, lo, hi in
           (await db.execute(q)).all() + (await db.execute(nq)).all()]
    projects: dict[str, dict] = {}
    for proj, tender, cat, reason, n, lo, hi in agg:
        pr = projects.setdefault(proj, {'project': proj, 'tender_no': tender, 'categories': {}, 'rows': 0, 'valid': 0,
                                        'first_date': None, 'last_date': None})
        c = pr['categories'].setdefault(cat, {'rows': 0, 'valid': 0, 'invalid': {}})
        c['rows'] += n
        pr['rows'] += n
        if reason:
            c['invalid'][reason] = c['invalid'].get(reason, 0) + n
        else:
            c['valid'] += n
            pr['valid'] += n
            pr['first_date'] = min(x for x in (pr['first_date'], lo) if x) if lo else pr['first_date']
            pr['last_date'] = max(x for x in (pr['last_date'], hi) if x) if hi else pr['last_date']
    last = {}
    for b in (await db.scalars(select(MeterInstallBatch).order_by(MeterInstallBatch.created_at))).all():
        last[(b.project_code, b.category)] = b
    for pr in projects.values():
        for cat, c in pr['categories'].items():
            b = last.get((pr['project'], cat))
            c['file'] = b.file_name if b else None
            c['skipped'] = (b.total_rows - c['rows']) if b else 0  # blank / duplicate Response IDs (not stored)
            c['imported_at'] = b.created_at.isoformat() if b else None
        pr['first_date'] = pr['first_date'].isoformat() if pr['first_date'] else None
        pr['last_date'] = pr['last_date'].isoformat() if pr['last_date'] else None

    # Every active project of the Location Master (also those with no installations yet), with its details and
    # circles; installations per circle from the stored rows.
    per_circle = defaultdict(lambda: {'rows': 0, 'valid': 0})
    cq = select(W.tender_no, W.circle_code, W.is_valid, func.sum(W.rows)).group_by(W.tender_no, W.circle_code, W.is_valid) \
        .with_hint(W, NOLOCK, 'mssql')
    if tenders is not None:
        cq = cq.where(W.tender_no.in_(tenders))
    for t, cc, ok, n in (await db.execute(cq)).all():
        c = per_circle[(t, cc or '')]
        c['rows'] += int(n or 0)
        c['valid'] += int(n or 0) if ok else 0
    by_tender = {pr['tender_no']: pr for pr in projects.values()}
    lq = select(LocationMaster).where(LocationMaster.is_active == True)  # noqa: E712
    if tenders is not None:
        lq = lq.where(LocationMaster.tender_no.in_(tenders))
    circles = defaultdict(dict)
    for r in (await db.scalars(lq)).all():
        c = circles[r.tender_no].setdefault(r.circle_code, {'code': r.circle_code, 'name': r.circle_name,
                                                             'zone': r.zone_name, 'divisions': set(), 'subdivisions': set()})
        if r.division_code:
            c['divisions'].add(r.division_code)
        if r.subdivision_code:
            c['subdivisions'].add(r.subdivision_code)
    for pm in masters:
        pr = by_tender.get(pm.tender_no)
        if pr is None:
            pr = projects[pm.code] = by_tender[pm.tender_no] = {
                'project': pm.code, 'tender_no': pm.tender_no, 'categories': {}, 'rows': 0, 'valid': 0,
                'first_date': None, 'last_date': None}
        pr.update({'name': pm.name, 'discom': pm.discom, 'state_code': pm.state_code, 'state_name': pm.state_name,
                   'employee_project': pm.employee_project, 'circle_count': pm.circles,
                   'division_count': pm.divisions, 'subdivision_count': pm.subdivisions, 'in_master': True})
    for pr in projects.values():
        cs = circles.get(pr['tender_no'], {})
        known = set(cs)
        pr['circles'] = sorted(
            [{'code': c['code'], 'name': c['name'], 'zone': c['zone'], 'divisions': len(c['divisions']),
              'subdivisions': len(c['subdivisions']), **per_circle.get((pr['tender_no'], c['code']), {'rows': 0, 'valid': 0})}
             for c in cs.values()]
            + [{'code': cc, 'name': None, 'zone': None, 'divisions': 0, 'subdivisions': 0, 'not_in_master': True, **v}
               for (t, cc), v in per_circle.items() if t == pr['tender_no'] and cc not in known],
            key=lambda c: (c['name'] is None, c['name'] or c['code']))
        pr.setdefault('in_master', False)
    owners = (await db.execute(select(InstallAreaOwner.level, func.count()).group_by(InstallAreaOwner.level))).all()
    res = {'projects': sorted(projects.values(), key=lambda x: x['project']),
           'owners': {lv: n for lv, n in owners}, 'state': state, 'states': states}
    _cache[key] = (time.monotonic(), res)
    # The KPI by area tab opens on the latest month with data: work it out now, in the background.
    last = max((pr['last_date'] for pr in projects.values() if pr.get('last_date')), default=None)
    if last:
        m = date.fromisoformat(last).replace(day=1)
        if f'figures:{m}:PROJECT:' not in _cache:
            asyncio.create_task(warm_latest_figures(m))
    return res


@router.get('/figures')
async def area_figures(period: str | None = None, level: str = 'PROJECT', tender: str | None = None,
                       db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """KPI1 (valid installations) and KPI2 (installations / distinct installer-days) for the month, per area."""
    can(p)
    level = level.upper()
    if level not in LEVELS:
        raise HTTPException(422, 'level must be PROJECT, CIRCLE, DIVISION or SUBDIVISION')
    return await _figures(db, parse_month(period), level, tender)


_FIG_TTL = 300  # 5 min: the data changes only on a reload / recalculate (both clear the cache)


async def _month_rows_cached(db, month, tender):
    """The month's installer-day rows, shared by every level (fetching ~70k rows takes about a second)."""
    key = f'rows:{month}:{tender or ""}'
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _FIG_TTL:
        return hit[1]
    rows = await month_rows(db, month, {tender} if tender else None)
    _cache[key] = (time.monotonic(), rows)
    return rows


async def warm_latest_figures(month: date) -> None:
    """Background: work out KPI by area for the latest month, so the tab opens at once."""
    from app.db.session import SessionLocal
    try:
        async with SessionLocal() as db:
            await _figures(db, month, 'PROJECT', None)
    except Exception:  # noqa: BLE001 - warming is best effort
        pass


async def _figures(db, month: date, level: str, tender: str | None) -> dict:
    key = f'figures:{month}:{level}:{tender or ""}'
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _FIG_TTL:
        return hit[1]
    names = await area_names(db, tender) if level != 'PROJECT' else {}
    field = LEVELS[level]
    # The month's installer-day rows (read from a covering index as plain rows) grouped here: faster than
    # SQL Server's plan for several COUNT DISTINCTs.
    rows = await _month_rows_cached(db, month, tender)
    groups = defaultdict(list)
    for r in rows:
        groups[(r.tender_no, (getattr(r, field) if field else '') or '')].append(r)
    # Meters in WFM counts every stored Response ID (valid or not), from the per-day summary.
    wfm, wfm_total = defaultdict(int), 0
    pos = {'PROJECT': None, 'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}[level]
    for row in await wfm_counts(db, month, {tender} if tender else None):
        wfm[(row[0], row[pos] if pos else '')] += row[4]
        wfm_total += row[4]
    for k in wfm:
        groups.setdefault(k, [])
    owners = defaultdict(list)
    os_ = (await db.execute(select(InstallAreaOwner.tender_no, InstallAreaOwner.area_code, Employee.full_name)
                            .join(Employee, Employee.id == InstallAreaOwner.employee_id)
                            .where(InstallAreaOwner.level == level))).all()
    for t, code, name in os_:
        owners[(t, code)].append(name)
    out = []
    for (t, code), lst in groups.items():
        out.append({'tender_no': t, 'project': f'TN-{t}', 'code': code,
                    'name': f'TN-{t}' if level == 'PROJECT' else names.get((level, t, code)) or code,
                    'owners': owners.get((t, code), []), **figures(lst, wfm.get((t, code), 0))})
    res = {'period': f'{month:%Y-%m}', 'level': level, 'rows': sorted(out, key=lambda x: (x['tender_no'], x['name'])),
           'total': figures(rows, wfm_total)}
    _cache[key] = (time.monotonic(), res)
    return res


async def area_names(db, tender: str | None = None) -> dict:
    key = f'area_names:{tender or ""}'
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_TTL:
        return hit[1]
    out = await _area_names(db, tender)
    _cache[key] = (time.monotonic(), out)
    return out


async def _area_names(db, tender: str | None = None) -> dict:
    out = {}
    # Location master first (every area in the WFM files), then names from the installations themselves.
    lq = select(LocationMaster).where(LocationMaster.is_active == True)  # noqa: E712
    if tender:
        lq = lq.where(LocationMaster.tender_no == tender)
    for r in (await db.scalars(lq)).all():
        out[('CIRCLE', r.tender_no, r.circle_code)] = r.circle_name
        out[('DIVISION', r.tender_no, r.division_code)] = r.division_name
        out[('SUBDIVISION', r.tender_no, r.subdivision_code)] = r.subdivision_name
    # Codes with installations but missing from the master show as their code (callers fall back to it), and
    # add_owner checks such a code against the installations itself.
    return out


async def area_in_installations(db, level: str, tender: str, code: str) -> bool:
    col = {'CIRCLE': W.circle_code, 'DIVISION': W.division_code, 'SUBDIVISION': W.subdivision_code}[level]
    return bool(await db.scalar(select(W.id).where(W.tender_no == tender, col == code).limit(1)
                                .with_hint(W, NOLOCK, 'mssql')))


@router.get('/areas')
async def areas(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Every project, circle, division and sub-division, with its parent codes (for the owner picker).

    From the location master (scripts/import_location_master.py) when it is loaded; otherwise from the installations.
    rows = meter installation rows (DT + HTCT + LTCT) in that sub-division."""
    can(p)
    loc = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True)  # noqa: E712
                            .order_by(LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.division_code,
                                      LocationMaster.subdivision_code))).all()
    if loc:
        return [{'state_code': r.state_code, 'state_name': r.state_name, 'project_code': r.project_code,
                 'project_name': r.project_name, 'tender_no': r.tender_no, 'circle_code': r.circle_code, 'circle_name': r.circle_name,
                 'division_code': r.division_code, 'division_name': r.division_name,
                 'subdivision_code': r.subdivision_code, 'subdivision_name': r.subdivision_name,
                 'rows': r.dt_rows + r.htct_rows + r.ltct_rows} for r in loc]
    q = select(MeterInstallation.tender_no, MeterInstallation.circle_code, func.max(MeterInstallation.circle_name),
               MeterInstallation.division_code, func.max(MeterInstallation.division_name),
               MeterInstallation.subdivision_code, func.max(MeterInstallation.subdivision_name), func.count()).group_by(
        MeterInstallation.tender_no, MeterInstallation.circle_code, MeterInstallation.division_code,
        MeterInstallation.subdivision_code)
    return [{'tender_no': t, 'circle_code': cc or '', 'circle_name': cn, 'division_code': dc or '', 'division_name': dn,
             'subdivision_code': sc or '', 'subdivision_name': sn, 'rows': n}
            for t, cc, cn, dc, dn, sc, sn, n in (await db.execute(q)).all()]


@router.get('/locations')
async def locations(state: str | None = None, discom: str | None = None, tender: str | None = None,
                    db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The location master: projects, distinct counts per level, and every project x sub-division with its parents.

    Filtered on the server so only what is shown is sent: `state` (state name; blank or ALL = every state),
    `discom` and `tender`. `states`, `discoms` and `project_options` list the choices for the filters."""
    can(p)
    all_projects = (await db.scalars(select(ProjectMaster).where(ProjectMaster.is_active == True)  # noqa: E712
                                     .order_by(ProjectMaster.tender_no))).all()
    states = sorted({x.state_name for x in all_projects if x.state_name})
    state = None if not state or state == 'ALL' else state
    in_state = [x for x in all_projects if not state or x.state_name == state]
    discoms = sorted({x.discom for x in in_state if x.discom})
    project_options = [x for x in in_state if not discom or x.discom == discom]
    projects = [x for x in project_options if not tender or x.tender_no == tender]
    q = select(LocationMaster).where(LocationMaster.is_active == True,  # noqa: E712
                                     LocationMaster.tender_no.in_([x.tender_no for x in projects]))
    rows = (await db.scalars(q.order_by(LocationMaster.tender_no, LocationMaster.circle_code,
                                        LocationMaster.division_code, LocationMaster.subdivision_code))).all()

    def n(code_attr, name_attr=None):
        rs = [r for r in rows if getattr(r, code_attr)]
        return {'codes': len({getattr(r, code_attr) for r in rs}),
                'names': len({getattr(r, name_attr) for r in rs if getattr(r, name_attr)}) if name_attr else None}

    totals = {'state': n('state_code', 'state_name'), 'discom': n('discom'), 'zone': n('zone_code', 'zone_name'),
              'project': {'codes': len(projects), 'names': len({x.name for x in projects if x.name})},
              'circle': n('circle_code', 'circle_name'), 'division': n('division_code', 'division_name'),
              'subdivision': n('subdivision_code', 'subdivision_name'), 'rows': len(rows),
              'updated_at': max((r.updated_at for r in rows), default=None)}
    cols = ('state_code', 'state_name', 'discom', 'zone_code', 'zone_name', 'tender_no', 'project_code', 'project_name',
            'circle_code', 'circle_name', 'division_code', 'division_name', 'subdivision_code', 'subdivision_name',
            'substations', 'feeders', 'dts', 'dt_rows', 'htct_rows', 'ltct_rows', 'gateway_rows', 'nic_rows', 'wc_rows',
            'first_date', 'last_date', 'name_variants')
    state_counts = defaultdict(int)
    for x in all_projects:
        if x.state_name:
            state_counts[x.state_name] += 1
    return {'totals': totals, 'states': states, 'discoms': discoms, 'state': state or 'ALL',
            'state_counts': [{'name': s, 'projects': state_counts[s]} for s in states],
            'project_options': [{'tender_no': x.tender_no, 'code': x.code, 'name': x.name} for x in project_options],
            'projects': [{'code': x.code, 'tender_no': x.tender_no, 'name': x.name, 'discom': x.discom,
                          'state_code': x.state_code, 'state_name': x.state_name, 'employee_project': x.employee_project,
                          'circles': x.circles, 'divisions': x.divisions, 'subdivisions': x.subdivisions}
                         for x in projects],
            'rows': [{c: getattr(r, c) for c in cols} for r in rows]}


@router.get('/owners')
async def owners(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    owners_ = (await db.scalars(select(InstallAreaOwner).order_by(InstallAreaOwner.tender_no, InstallAreaOwner.level))).all()
    ids = list({o.employee_id for o in owners_})
    emp = {}
    for i in range(0, len(ids), 1000):  # only the owners, in chunks (SQL Server parameter limit)
        emp.update({r.id: r for r in (await db.execute(
            select(Employee.id, Employee.full_name, Employee.employee_code, Employee.designation_code)
            .where(Employee.id.in_(ids[i:i + 1000])))).all()})
    names = await area_names(db) if any(not o.area_name for o in owners_) else {}
    out = []
    for o in owners_:
        e = emp.get(o.employee_id)
        out.append({'id': o.id, 'employee_id': o.employee_id, 'employee_name': e.full_name if e else None,
                    'employee_code': e.employee_code if e else None, 'designation': e.designation_code if e else None,
                    'level': o.level, 'tender_no': o.tender_no, 'area_code': o.area_code,
                    'area_name': o.area_name or names.get((o.level, o.tender_no, o.area_code)) or f'TN-{o.tender_no}',
                    'source': o.source, 'updated_by': o.updated_by})
    return out


@router.get('/people')
async def people(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Active CPM, CI, DI and SDI employees, with the area level their designation owns."""
    can(p)
    q = select(Employee).where(Employee.is_active == True, Employee.designation_code.in_(list(LEVEL_OF_DESIGNATION)))  # noqa: E712
    return [{'id': e.id, 'name': e.full_name, 'code': e.employee_code, 'designation': e.designation_code,
             'level': LEVEL_OF_DESIGNATION[e.designation_code], 'project': e.project}
            for e in sorted((await db.scalars(q)).all(), key=lambda e: e.full_name)]


class OwnerIn(BaseModel):
    employee_id: str
    tender_no: str
    area_code: str = ''
    level: str | None = None


@router.post('/owners')
async def add_owner(body: OwnerIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, write=True)
    e = await db.get(Employee, body.employee_id)
    if not e:
        raise HTTPException(404, 'Employee not found')
    level = (body.level or LEVEL_OF_DESIGNATION.get(e.designation_code or '') or '').upper()
    if level not in LEVELS:
        raise HTTPException(422, {'message': 'Only CPM, CI, DI and SDI own installation areas.',
                                  'errors': [{'field': 'employee_id', 'message': 'Pick a CPM, CI, DI or SDI.'}]})
    code = '' if level == 'PROJECT' else (body.area_code or '').strip()
    if level != 'PROJECT' and not code:
        raise HTTPException(422, {'message': 'Pick the area.', 'errors': [{'field': 'area_code', 'message': 'Required.'}]})
    names = await area_names(db, body.tender_no)
    if level != 'PROJECT' and (level, body.tender_no, code) not in names \
            and not await area_in_installations(db, level, body.tender_no, code):
        raise HTTPException(422, {'message': 'That area is not in this project\'s installation data.',
                                  'errors': [{'field': 'area_code', 'message': 'Unknown area for this project.'}]})
    if await db.scalar(select(InstallAreaOwner.id).where(InstallAreaOwner.employee_id == e.id, InstallAreaOwner.level == level,
                                                         InstallAreaOwner.tender_no == body.tender_no,
                                                         InstallAreaOwner.area_code == code)):
        raise HTTPException(409, f'{e.full_name} already owns this area.')
    db.add(InstallAreaOwner(employee_id=e.id, level=level, tender_no=body.tender_no, area_code=code,
                            area_name=f'TN-{body.tender_no}' if level == 'PROJECT' else names.get((level, body.tender_no, code)),
                            source='MANUAL', updated_by=p.employee.username))
    await db.commit()
    clear_cache()
    return {'ok': True}


@router.delete('/owners/{owner_id}')
async def remove_owner(owner_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, write=True)
    o = await db.get(InstallAreaOwner, owner_id)
    if not o:
        raise HTTPException(404, 'Not found')
    await db.delete(o)
    await db.commit()
    clear_cache()
    return {'ok': True}


# ------------------------------------------------------------------------------------------- bulk upload
class UploadIn(BaseModel):
    file_name: str
    size: int
    kind: str = 'WFM'  # WFM | DEVOLUTION | HES | MDM | PLAN | STOCK | WAREHOUSE | MAT_INSTALLER | MAT_VENDOR
    category: str | None = None  # DT | HTCT | LTCT | WC (WFM); blank = from the file name
    year: int | None = None  # DEVOLUTION
    # WFM scope (all optional, each needs the one above it): only rows inside it are saved / replaced
    state_code: str | None = None  # only the projects of this state
    tender_no: str | None = None
    circle_code: str | None = None
    division_code: str | None = None
    subdivision_code: str | None = None


@router.post('/uploads')
async def start_upload(body: UploadIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Start a chunked upload (.csv / .xlsx, up to 100 MB; 500 MB for stock / material files). Then PUT each 1 MB
    chunk and POST /complete."""
    can(p, write=True)
    return await uploads.create(db, body.model_dump(), p.employee.username)


@router.put('/uploads/{job_id}/chunks/{index}')
async def put_chunk(job_id: str, index: int, request: Request, db: AsyncSession = Depends(get_db),
                    p: Principal = Depends(current_principal)):
    """One chunk as the raw request body (application/octet-stream), at most 1 MB."""
    can(p, write=True)
    if int(request.headers.get('content-length') or 0) > uploads.CHUNK_BYTES:
        raise HTTPException(413, 'A chunk can be at most 1 MB.')
    data = await request.body()
    if len(data) > uploads.CHUNK_BYTES:
        raise HTTPException(413, 'A chunk can be at most 1 MB.')
    return await uploads.put_chunk(db, job_id, index, data)


@router.post('/uploads/{job_id}/complete')
async def complete_upload(job_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, write=True)
    clear_cache()
    return await uploads.complete(db, job_id)


@router.delete('/uploads/{job_id}')
async def cancel_upload(job_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, write=True)
    return await uploads.cancel(db, job_id)


@router.post('/uploads/{job_id}/remove')
async def remove_upload(job_id: str, with_data: bool = False, db: AsyncSession = Depends(get_db),
                        p: Principal = Depends(current_principal)):
    """Delete a job from the list (a waiting one is cancelled). with_data=true also deletes the installations it saved."""
    can(p, write=True)
    clear_cache()
    out = await uploads.delete_job(db, job_id, with_data)
    if with_data:
        drop_caches()
    return out


def _csv_download(gen, name: str):
    from fastapi.responses import StreamingResponse
    return StreamingResponse(gen, media_type='text/csv; charset=utf-8',
                             headers={'Content-Disposition': f'attachment; filename="{name}"'})


# What each non-WFM upload saved: (table, columns, filter). Rows are matched to the file by source_file (and project).
_SAVED = {
    'MDM': ('mdm_meter', ['tender_no', 'meter_no', 'sat_no', 'meter_type', 'installed_on', 'circle', 'division', 'subdivision',
                          'comm_type', 'report_date', 'source_file'], 'tender'),
    'HES': ('hes_meter', ['tender_no', 'meter_no', 'activation', 'last_comm_at', 'comm_sessions', 'circle', 'division',
                          'report_date', 'source_file'], 'tender'),
    'TARGETS': ('project_plan', ['tender_no', 'project_code', 'month_start', 'mi_target', 'sat_plan', 'source_file', 'loaded_at'], 'file'),
    'DEVOLUTION': ('devolution_area', ['tender_no', 'circle_name', 'division_name', 'subdivision_name', 'mi', 'nsc', 'l2_approved',
                                       'devolution', 'gap', 'pct', 'remark', 'storage_issue', 'source_file', 'loaded_at'], 'file'),
    'HINDRANCE': ('wc_exception_group', ['tender_no', 'discom', 'circle_name', 'division_name', 'subdivision_name', 'reason', 'etype',
                                         'meters', 'first_on', 'last_on', 'source_file', 'loaded_at'], 'file'),
}


@router.get('/uploads/{job_id}/success.csv')
async def upload_success_csv(job_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The records this file saved (streamed, CSV). WFM: the installations of this job; HES / MDM: the project's meters
    from this file; plan, devolution and hindrances: the rows loaded from this file."""
    can(p)
    j = await db.get(BulkUploadJob, job_id)
    if not j or j.kind not in ('WFM', *_SAVED):
        raise HTTPException(404, 'No saved records for this upload')
    from app.management.installations import fast_load as fl
    name = f'{j.file_name.rsplit(".", 1)[0]}_saved_records.csv'
    if j.kind == 'WFM':
        return _csv_download(fl.stream_success(job_id), name)
    table, cols, by = _SAVED[j.kind]
    src = j.file_name[:200]
    if by == 'tender':
        if not j.scope_tender:
            raise HTTPException(404, 'This upload has no project')
        sql, param = f'SELECT {",".join(cols)} FROM {table} WHERE tender_no = ? AND source_file = ? ORDER BY meter_no', (j.scope_tender, src)
    else:
        sql, param = f'SELECT {",".join(cols)} FROM {table} WHERE source_file = ? ORDER BY tender_no', src
    return _csv_download(fl.stream_csv(sql, param, cols), name)


@router.get('/uploads/{job_id}/errors.csv')
async def upload_errors_csv(job_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The rows that were not saved. WFM: row number, Response ID, reason. Other files keep only the reason and the
    count of rows left out (not each row), so this is the reason summary."""
    can(p)
    j = await db.get(BulkUploadJob, job_id)
    if not j:
        raise HTTPException(404, 'No error records for this upload')
    from app.management.installations import fast_load as fl
    name = f'{j.file_name.rsplit(".", 1)[0]}_error_records.csv'
    if j.kind == 'WFM':
        await __import__('asyncio').to_thread(fl.ensure_once)
        return _csv_download(fl.stream_errors(job_id), name)
    import csv
    import io
    import json
    try:
        summary = json.loads(j.invalid_summary or '{}')
    except ValueError:
        summary = {}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['File', 'Project', 'Reason', 'Rows left out'])
    if summary:
        for reason, n in summary.items():
            w.writerow([j.file_name, j.scope_tender or j.projects or '', reason, n])
    elif j.rows_invalid:
        w.writerow([j.file_name, j.scope_tender or j.projects or '', (j.message or 'Not valid')[:300], j.rows_invalid])
    elif j.status == 'FAILED':
        w.writerow([j.file_name, j.scope_tender or j.projects or '', (j.message or 'Failed')[:300], ''])
    return _csv_download(iter(['﻿' + buf.getvalue()]), name)


@router.get('/uploads/templates')
async def upload_templates(p: Principal = Depends(current_principal)):
    """Column layout of each inventory upload kind (the page offers each as a header-only .csv template)."""
    can(p)
    from app.management.installations import inventory
    from app.management.installations import wfm_templates
    names = {'DT': 'DT meter installation', 'HTCT': 'HTCT consumer installation', 'LTCT': 'LTCT consumer installation',
             'WC': 'WC consumer installation'}
    required = ['Response ID', 'Installation Date & Time', 'Created By', 'Tender No']
    wfm = [{'name': names[k], 'file_name': f'WFM_{k}_Installation_Template.csv', 'columns': cols, 'required': required,
            'source': 'WFM export (Installer Pulse)', 'category': k} for k, cols in wfm_templates.HEADERS.items()]
    return {'templates': {**inventory.TEMPLATES, 'WFM': wfm},
            'max_mb': {k: uploads.max_bytes(k) // 1048576 for k in uploads.KINDS}}


@router.get('/uploads/templates/plan-targets.xlsx')
async def plan_targets_template(year: int | None = None, p: Principal = Depends(current_principal)):
    """The MI target & SAT plan workbook layout, a zero in every project-month. year = the year the FY starts (April)."""
    can(p)
    from fastapi.responses import Response
    from app.management.installations import plan_targets
    y = year if year and 2000 <= year <= 2100 else plan_targets.fy_start()
    return Response(plan_targets.build_template(y),
                    media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': f'attachment; filename="MI_Target_SAT_Plan_FY{str(y)[2:]}-{str(y + 1)[2:]}_Template.xlsx"'})


def drop_caches() -> None:
    """A background worker finished a file: forget every in-memory answer built from the old data."""
    clear_cache()
    try:
        from app.management.installations import kpi_call
        from app.management.dk_live import store as dk_store
        from app.api.v1.endpoints import dk as dk_ep
        kpi_call.clear_cache()
        dk_store.clear_cache()
        dk_ep.clear_answers()
    except Exception:  # noqa: BLE001 - a cache that cannot be cleared simply expires
        pass


@router.get('/uploads/{job_id}')
async def upload_status(job_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    j = await db.get(BulkUploadJob, job_id)
    if not j:
        raise HTTPException(404, 'Upload not found')
    if uploads.first_seen_finished(j):
        drop_caches()
    return uploads.out(j)


@router.get('/uploads')
async def list_uploads(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    rows = (await db.scalars(select(BulkUploadJob).order_by(BulkUploadJob.created_at.desc()).limit(1000))).all()
    return [uploads.out(j) for j in rows]


@router.post('/recalculate')
async def recalculate(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Link CPMs to their project, then rewrite GEN_001 / GEN_009A / GEN_009 for every area owner and month."""
    can(p, write=True)
    clear_cache()
    out = await run_in_worker('installations-recalc', actor=p.employee.username)   # in its own process
    drop_caches()
    return out


def _reads_all(p: Principal) -> bool:
    return bool({'install_data:read', 'install_data:manage', '*'} & set(p.permissions))


@router.get('/today/scoreboard')
async def today_scoreboard(period: str = 'today', on: date | None = None, db: AsyncSession = Depends(get_db),
                           p: Principal = Depends(current_principal)):
    """Today's scoreboard (DK shape) from the WFM installations of the signed-in person's own areas. Every signed-in
    person may ask; they only ever read their own areas (every project for someone with installation access)."""
    return await today_mod.scoreboard(db, p.employee, period, _reads_all(p), on)


@router.get('/today/nudges')
async def today_nudges(period: str = 'month', on: date | None = None, db: AsyncSession = Depends(get_db),
                       p: Principal = Depends(current_principal)):
    """'Next for you' (DK shape), worked out from the same figures, period and "As of" day as the scoreboard."""
    return await today_mod.nudges(db, p.employee, _reads_all(p), period, on)
