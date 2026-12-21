"""Meter installations from the WFM exports, and the two installation KPIs built on them.

Import (one project folder, e.g. TN-60): the DT, HTCT and LTCT "... Installation ....csv" files. Columns are read by
name (they differ a little between projects). A row is a VALID installation when:
  * it has a Response ID that has not been seen before (in this file, or in another project for the same category),
  * its Installation Date & Time can be read,
  * an installer ID can be read from Created By ("Name - 12345" -> 12345),
  * it was not Rejected at L1 or L2 approval.
Invalid rows are stored too, with the reason, so the counts can be checked.

GEN_001  Meter installation              = count of valid Response IDs, dated by Installation Date & Time
GEN_009  MI productivity per man per day = valid installations / distinct (installer, date) pairs
GEN_006B Daily run rate                  = valid installations / GEN_006BA
GEN_006BA Working days                   = distinct installation dates in the month with >= 1 valid meter
GEN_008A Meters in WFM                   = distinct Response IDs dated in the month (valid or not)
GEN_009A Installer count                 = distinct installers (Created By) with >= 1 valid meter in the month
GEN_011A Total check meters installed    = valid Response IDs whose 'Is OLD Meter as Check Meter?' / 'Meter
                                           Category' is Check Meter or Yes
GEN_011  Check meter installation %      = GEN_011A / GEN_004B (valid installations) * 100

Results are written per person for each month, from the areas they own (install_area_owner):
CPM -> project (Tender No), CI -> circle code, DI -> division code, SDI -> sub-division code.
"""
import csv
import json
import os
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, insert, select, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import KPI, KPITarget, KPIAchievement, Employee
from app.models.kpi_library import KpiCalcResult, KpiVersion, KpiPeriodLock
from app.models.meter_installation import (MeterInstallation, MeterInstallBatch, MeterInstallInstallerDay,
                                           InstallAreaOwner, MeterInstallProjectDay, MeterInstallProjectMonth)
from app.management.kpi_library.datasets import month_start, month_end
from app.services.scorecard import achievement_pct

csv.field_size_limit(10 ** 9)

CATEGORIES = {'DT': 'dt meter installation', 'HTCT': 'htct consumer installation', 'LTCT': 'ltct consumer installation',
              'WC': 'wc consumer installation'}
# WFM sheets that are not meter installations and are never imported
SKIP_SHEETS = ('gateway installation', 'smart nic')
INACTIVE_VALUES = {'0', 'false', 'no', 'n', 'inactive'}
LEVELS = {'PROJECT': None, 'CIRCLE': 'circle_code', 'DIVISION': 'division_code', 'SUBDIVISION': 'subdivision_code'}
LEVEL_OF_DESIGNATION = {'CPM': 'PROJECT', 'CI': 'CIRCLE', 'DI': 'DIVISION', 'SDI': 'SUBDIVISION'}
KPI_MI, KPI_DAYS, KPI_PROD = 'GEN_001', 'GEN_009A', 'GEN_009'
KPI_RUN_RATE, KPI_WORK_DAYS, KPI_WFM = 'GEN_006B', 'GEN_006BA', 'GEN_008A'
KPI_CHECK, KPI_CHECK_PCT = 'GEN_011A', 'GEN_011'
# KPI code -> key of figures() written for it, per person and month
KPI_FIGURE = {KPI_MI: 'mi', KPI_DAYS: 'installers', KPI_PROD: 'productivity', KPI_RUN_RATE: 'run_rate',
              KPI_WORK_DAYS: 'working_days', KPI_WFM: 'meters_in_wfm', KPI_CHECK: 'check',
              KPI_CHECK_PCT: 'check_pct'}
CHECK_VALUES = {'check meter', 'yes'}
SOURCE = 'WFM_INSTALL'
INSTALLER_RE = re.compile(r'-\s*(\d{3,})\s*$')
METER_RE = re.compile(r'^[A-Z0-9][A-Z0-9\-/]{3,39}$')


def meter_key(v) -> str | None:
    """A meter number as HES / MDM store it: trimmed, upper case, a trailing '.0' (Excel read as a number) dropped."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip().upper()
    if s.endswith('.0') and s[:-2].isdigit():
        s = s[:-2]
    return s if METER_RE.match(s) else None


def norm(s: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()


def find_files(folder: str) -> dict[str, str]:
    """{'DT': path, 'HTCT': path, 'LTCT': path} for the CSVs present in a project folder."""
    out = {}
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith('.csv'):
            continue
        n = norm(name)
        if any(s in n for s in SKIP_SHEETS):
            continue
        for cat, key in CATEGORIES.items():
            if key in n and cat not in out:
                out[cat] = os.path.join(folder, name)
    return out


def parse_dt(s: str) -> datetime | None:
    s = (s or '').strip()
    for fmt in ('%d-%m-%Y, %H:%M', '%d-%m-%Y, %I:%M %p', '%d-%m-%Y %I:%M %p', '%d-%m-%Y, %I:%M:%S %p', '%d-%m-%Y %H:%M', '%d-%m-%Y, %H:%M:%S', '%d-%m-%Y %H:%M:%S', '%d-%m-%Y',
                '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def split_installer(created_by: str) -> tuple[str | None, str | None]:
    s = (created_by or '').strip()
    m = INSTALLER_RE.search(s)
    if not m:
        return None, s or None
    return m.group(1), s[:m.start()].strip(' -') or None


def cut(v, n):
    v = (v or '').strip()
    return v[:n] or None


BATCH_ROWS = 1000  # rows parsed, checked and inserted per database round (keeps memory flat for large files)


def category_from_name(name: str) -> str | None:
    n = norm(os.path.basename(name))
    if any(s in n for s in SKIP_SHEETS):
        return None
    for cat, key in CATEGORIES.items():
        if n.startswith(key) or key in n:
            return cat
    return None


def cell(v) -> str:
    if v is None:
        return ''
    if isinstance(v, datetime):
        return v.strftime('%d-%m-%Y %H:%M:%S')
    if isinstance(v, date):
        return v.strftime('%d-%m-%Y')
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def iter_records(path: str):
    """Rows of a .csv or .xlsx file as {header: text}, read one at a time (the file is never loaded whole)."""
    if path.lower().endswith('.xlsx'):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            rows = wb.worksheets[0].iter_rows(values_only=True)
            header = [cell(h).strip() for h in next(rows, [])]
            for r in rows:
                if r is None or all(v in (None, '') for v in r):
                    continue
                yield {h: cell(v) for h, v in zip(header, r) if h}
        finally:
            wb.close()
    else:
        with open(path, encoding='utf-8-sig', errors='replace', newline='') as fh:
            for r in csv.DictReader(fh):
                yield r


def install_row(r: dict, col: dict, category: str, fallback_project: str | None, file_name: str, batch_id: str):
    """One CSV/XLSX row -> (row dict for wfm_meter_installation or None, reason it is not valid or None)."""
    def g(*names):
        for nm in names:
            h = col.get(norm(nm))
            if h is not None and r.get(h) not in (None, ''):
                return str(r[h])
        return ''

    rid = g('Response ID').strip()
    if not rid:
        return None, 'No Response ID'
    at = parse_dt(g('Installation Date & Time'))
    if at is not None and at.year < 2015:   # blank dates arrive as 1970-01-01 (epoch): not a real installation date
        at = None
    created = g('Created By', 'Installer ID')
    inst_id, inst_name = split_installer(created)
    l1, l2 = cut(g('L1 Approval Status'), 30), cut(g('L2 Approval Status'), 30)
    tender = g('Tender No').strip()
    if tender.endswith('.0'):
        tender = tender[:-2]
    if not tender and fallback_project:
        tender = fallback_project.split('-')[-1]
    tender = tender[:20]
    check = norm(g('Is OLD Meter as Check Meter?')) in CHECK_VALUES or norm(g('Meter Category')) in CHECK_VALUES
    active_txt = norm(g('Is Active'))
    active = None if not active_txt else active_txt not in INACTIVE_VALUES
    serial = g('New Meter Serial No', 'Scan New Meter Serial No').strip().upper()
    reason = None
    if not tender:
        reason = 'No Tender No'
    elif active is False:
        reason = 'Not active (Is Active = 0)'
    elif at is None:
        reason = 'No installation date'
    elif not inst_id:
        reason = 'No installer ID in Created By'
    elif (l1 or '').lower() == 'rejected':
        reason = 'Rejected at L1'
    elif (l2 or '').lower() == 'rejected':
        reason = 'Rejected at L2'
    return {
        'category': category, 'response_id': rid[:60], 'tender_no': tender or '?',
        'project_code': f'TN-{tender}' if tender else (fallback_project or 'UNKNOWN'),
        'installed_at': at, 'work_date': at.date() if at else None,
        'discom': cut(g('Discom Name'), 100), 'zone_code': cut(g('Zone Code'), 40), 'zone_name': cut(g('Zone Name'), 150),
        'circle_code': cut(g('Circle Code'), 40), 'circle_name': cut(g('Circle Name'), 150),
        'division_code': cut(g('Division Code'), 40), 'division_name': cut(g('Division Name'), 150),
        'subdivision_code': cut(g('Sub-Division Code', 'Subdivision Code'), 40),
        'subdivision_name': cut(g('Sub-Division Name', 'Subdivision Name'), 150),
        'installer_id': inst_id, 'installer_name': (inst_name or '')[:150] or None,
        'created_by': cut(created, 200), 'agency_name': cut(g('Agency Name'), 150),
        'install_type': cut(g('Meter Installation Type'), 60),
        'new_meter_serial': cut(g('New Meter Serial No', 'Scan New Meter Serial No'), 60),
        'l1_status': l1, 'l2_status': l2, 'is_check_meter': check, 'is_active': active, 'meter_no': serial[:60] or None,
        'is_valid': reason is None, 'invalid_reason': reason,
        'source_file': file_name[:255], 'batch_id': batch_id,
    }, reason


async def import_file(db: AsyncSession, path: str, category: str, actor: str, file_name: str | None = None,
                      fallback_project: str | None = None, progress=None, scope: dict | None = None) -> dict:
    """Stream one DT / HTCT / LTCT file into wfm_meter_installation, BATCH_ROWS rows at a time.

    Each project (Tender No) in the file replaces that project's rows for this category; the old rows are deleted the
    first time the project appears. A Response ID already stored for this category in another project, or repeated
    in the file, is a duplicate and is not stored. `progress(stats)` is awaited after every batch.

    scope (chosen before the upload): {'tenders': {Tender No, ...} or None (a state or one project), 'state': code,
    'circle', 'division', 'subdivision': code or None}. Rows outside it are skipped (counted in 'skipped'), a row
    without a Tender No takes the project when only one is allowed, and only the earlier rows of this category inside
    the scope (project, and circle / division / sub-division when chosen) are replaced.
    Returns {'rows', 'valid', 'invalid': {reason: n}, 'skipped': {reason: n}, 'projects': [...], 'tenders': [...]}.
    """
    scope = scope or {}
    tenders_ok = {t.lstrip('0') for t in scope['tenders']} if scope.get('tenders') is not None else None
    area = [(f, scope.get(f)) for f in ('circle', 'division', 'subdivision') if scope.get(f)]
    col_of = {'circle': MeterInstallation.circle_code, 'division': MeterInstallation.division_code,
              'subdivision': MeterInstallation.subdivision_code}
    if tenders_ok is not None and len(tenders_ok) == 1 and not fallback_project:
        fallback_project = f'TN-{next(iter(scope["tenders"]))}'
    file_name = file_name or os.path.basename(path)
    batch = MeterInstallBatch(project_code=fallback_project or '?', category=category, file_name=file_name[:255],
                              imported_by=actor)
    db.add(batch)
    await db.flush()
    stats = {'rows': 0, 'valid': 0, 'invalid': defaultdict(int), 'skipped': defaultdict(int), 'projects': set(),
             'tenders': set()}
    seen: set[str] = set()      # Response IDs of this file (one short string per row)
    replaced: set[str] = set()  # projects whose old rows were deleted
    lo = hi = None
    col = None
    pending: list[dict] = []

    async def flush():
        nonlocal lo, hi
        if not pending:
            return
        for proj in {p['project_code'] for p in pending} - replaced:
            q = delete(MeterInstallation).where(MeterInstallation.project_code == proj,
                                                MeterInstallation.category == category)
            for f, code in area:  # replace only the chosen circle's / division's / sub-division's rows
                q = q.where(col_of[f] == code)
            await db.execute(q)
            replaced.add(proj)
        ids = [p['response_id'] for p in pending]
        taken = set()
        for i in range(0, len(ids), 900):  # SQL Server allows ~2100 parameters per statement
            taken |= set((await db.scalars(select(MeterInstallation.response_id).where(
                MeterInstallation.category == category, MeterInstallation.response_id.in_(ids[i:i + 900])))).all())
        now = datetime.now(timezone.utc)
        out = []
        for p in pending:
            if p['response_id'] in taken:
                stats['invalid']['Duplicate Response ID'] += 1
                continue
            out.append({**p, 'id': str(uuid.uuid4()), 'created_at': now, 'updated_at': now})
            if p['is_valid']:
                stats['valid'] += 1
                if p['work_date']:
                    lo = min(lo, p['work_date']) if lo else p['work_date']
                    hi = max(hi, p['work_date']) if hi else p['work_date']
            else:
                stats['invalid'][p['invalid_reason']] += 1
            stats['projects'].add(p['project_code'])
            stats['tenders'].add(p['tender_no'])
        if out:
            await db.execute(insert(MeterInstallation), out)
        await db.commit()
        pending.clear()
        if progress:
            await progress(stats)

    for r in iter_records(path):
        if col is None:
            col = {norm(h): h for h in r.keys()}
            if 'response id' not in col:
                raise ValueError('This file has no "Response ID" column. Upload the WFM DT, HTCT or LTCT installation export.')
        stats['rows'] += 1
        row, reason = install_row(r, col, category, fallback_project, file_name, batch.id)
        if row is None:
            stats['invalid'][reason] += 1
            continue
        if tenders_ok is not None and row['tender_no'].lstrip('0') not in tenders_ok:
            what = 'project outside the state' if scope.get('state') and len(tenders_ok) > 1 else 'project'
            stats['skipped'][f'Other {what} (TN-{row["tender_no"]})'] += 1
            continue
        miss = next(((f, row[f'{f}_code'], row[f'{f}_name']) for f, code in area if (row[f'{f}_code'] or '') != code), None)
        if miss:
            stats['skipped'][f'Other {miss[0]} ({miss[2] or miss[1] or "blank"})'] += 1
            continue
        if row['response_id'] in seen:
            stats['invalid']['Duplicate Response ID'] += 1
            continue
        seen.add(row['response_id'])
        pending.append(row)
        if len(pending) >= BATCH_ROWS:
            await flush()
    await flush()
    batch = await db.get(MeterInstallBatch, batch.id)
    batch.project_code = ', '.join(sorted(stats['projects']))[:20] or (fallback_project or '?')
    batch.total_rows, batch.valid_rows = stats['rows'], stats['valid']
    batch.invalid_rows = stats['rows'] - stats['valid']
    batch.first_date, batch.last_date = lo, hi
    await db.commit()
    return {'rows': stats['rows'], 'valid': stats['valid'], 'invalid': dict(stats['invalid']),
            'skipped': dict(stats['skipped']), 'projects': sorted(stats['projects']), 'tenders': sorted(stats['tenders']),
            'first_date': lo, 'last_date': hi}


async def import_project(db: AsyncSession, folder: str, actor: str, log=print) -> list[dict]:
    """Replace one project's installations with the DT / HTCT / LTCT CSVs in its folder."""
    project_code = os.path.basename(os.path.normpath(folder)).upper()
    summaries, tenders = [], set()
    for category, path in find_files(folder).items():
        s = await import_file(db, path, category, actor, fallback_project=project_code)
        tenders |= set(s['tenders'])
        log(f"  {project_code} {category}: {s['rows']} rows, {s['valid']} valid, invalid {s['invalid'] or 0}")
        summaries.append({'project': project_code, 'category': category, 'file': os.path.basename(path), **s})
    for t in sorted(tenders):
        await rebuild_installer_days(db, t)
    return summaries


async def rebuild_installer_days(db: AsyncSession, tender_no: str):
    """One row per (day, area, installer) with that installer's valid installations that day, by category."""
    M = MeterInstallation
    q = select(M.work_date, M.project_code, M.circle_code, M.division_code, M.subdivision_code, M.installer_id,
               M.category, M.is_check_meter, func.count()).where(
        M.tender_no == tender_no, M.is_valid == True).group_by(  # noqa: E712
        M.work_date, M.project_code, M.circle_code, M.division_code, M.subdivision_code, M.installer_id,
        M.category, M.is_check_meter)
    acc: dict[tuple, dict] = {}
    for d, proj, c, dv, sd, inst, cat, chk, n in (await db.execute(q)).all():
        key = (d, c or '', dv or '', sd or '', inst)
        row = acc.setdefault(key, {'work_date': d, 'tender_no': tender_no, 'project_code': proj, 'circle_code': c or '',
                                   'division_code': dv or '', 'subdivision_code': sd or '', 'installer_id': inst,
                                   'dt_mi': 0, 'htct_mi': 0, 'ltct_mi': 0, 'wc_mi': 0, 'valid_mi': 0, 'check_mi': 0})
        row[f'{cat.lower()}_mi'] += n
        row['valid_mi'] += n
        if chk:
            row['check_mi'] += n
    await db.execute(delete(MeterInstallInstallerDay).where(MeterInstallInstallerDay.tender_no == tender_no))
    now = datetime.now(timezone.utc)
    rows = [{**r, 'id': str(uuid.uuid4()), 'created_at': now, 'updated_at': now} for r in acc.values()]
    for i in range(0, len(rows), 2000):
        await db.execute(insert(MeterInstallInstallerDay), rows[i:i + 2000])
    # Project level: one row per (day, installer), so COUNT of rows is the exact distinct installer-days.
    proj: dict[tuple, dict] = {}
    for r in acc.values():
        p = proj.setdefault((r['work_date'], r['installer_id']), {
            'work_date': r['work_date'], 'tender_no': tender_no, 'project_code': r['project_code'],
            'installer_id': r['installer_id'], 'dt_mi': 0, 'htct_mi': 0, 'ltct_mi': 0, 'wc_mi': 0, 'valid_mi': 0})
        for k in ('dt_mi', 'htct_mi', 'ltct_mi', 'wc_mi', 'valid_mi'):
            p[k] += r[k]
    await db.execute(delete(MeterInstallProjectDay).where(MeterInstallProjectDay.tender_no == tender_no))
    prow = [{**r, 'id': str(uuid.uuid4()), 'created_at': now, 'updated_at': now} for r in proj.values()]
    for i in range(0, len(prow), 2000):
        await db.execute(insert(MeterInstallProjectDay), prow[i:i + 2000])
    await rebuild_project_months(db, tender_no, list(acc.values()))
    await rebuild_day_area(db, tender_no)
    await db.commit()


async def rebuild_day_area(db: AsyncSession, tender_no: str):
    """wfm_mi_day_area (WFM rows per day, area, agency, validity and reason: what the dashboards read for installs and
    acceptance) is rebuilt for the project from its raw rows, so a new upload shows there at once."""
    from app.models.meter_sources import WfmDayArea as W
    M = MeterInstallation
    q = select(M.work_date, M.category, M.circle_code, M.division_code, M.subdivision_code, M.agency_name, M.is_valid,
               M.invalid_reason, func.count()).where(M.tender_no == tender_no, M.work_date.is_not(None)).group_by(
        M.work_date, M.category, M.circle_code, M.division_code, M.subdivision_code, M.agency_name, M.is_valid,
        M.invalid_reason)
    rows = [{'work_date': d, 'tender_no': tender_no, 'category': cat, 'circle_code': c, 'division_code': dv,
             'subdivision_code': sd, 'agency_name': ag, 'is_valid': bool(v), 'invalid_reason': r, 'rows': n}
            for d, cat, c, dv, sd, ag, v, r, n in (await db.execute(q)).all()]
    await db.execute(delete(W).where(W.tender_no == tender_no))
    for i in range(0, len(rows), 2000):
        await db.execute(insert(W), rows[i:i + 2000])


async def rebuild_project_months(db: AsyncSession, tender_no: str, day_rows: list[dict]):
    """wfm_install_project_month for one project: distinct counts per month (see MeterInstallProjectMonth)."""
    M = MeterInstallation
    months: dict[date, dict] = {}

    def month(d):
        m = month_start(d)
        return months.setdefault(m, {'month_start': m, 'tender_no': tender_no, 'project_code': f'TN-{tender_no}',
                                     'meters_in_wfm': 0, 'valid_mi': 0, 'check_mi': 0, 'dt_mi': 0, 'htct_mi': 0,
                                     'ltct_mi': 0, 'wc_mi': 0, '_dates': set(), '_inst': set(), '_days': set()})
    # Meters in WFM: every stored Response ID dated in the month, valid or not (duplicates are never stored).
    q = select(M.work_date, func.count()).where(M.tender_no == tender_no, M.work_date.is_not(None)).group_by(M.work_date)
    for d, n in (await db.execute(q)).all():
        month(d)['meters_in_wfm'] += n
    for r in day_rows:
        m = month(r['work_date'])
        for k in ('valid_mi', 'check_mi', 'dt_mi', 'htct_mi', 'ltct_mi', 'wc_mi'):
            m[k] += r[k]
        m['_dates'].add(r['work_date'])
        m['_inst'].add(r['installer_id'])
        m['_days'].add((r['installer_id'], r['work_date']))
    now = datetime.now(timezone.utc)
    rows = []
    for m in months.values():
        dates, inst, days = m.pop('_dates'), m.pop('_inst'), m.pop('_days')
        rows.append({**m, 'working_days': len(dates), 'installer_count': len(inst), 'installer_days': len(days),
                     'id': str(uuid.uuid4()), 'created_at': now, 'updated_at': now})
    await db.execute(delete(MeterInstallProjectMonth).where(MeterInstallProjectMonth.tender_no == tender_no))
    if rows:
        await db.execute(insert(MeterInstallProjectMonth), rows)


COMM_AREA_SQL = text("""
DECLARE @tender varchar(20) = :tender;
DECLARE @rd date = (SELECT MAX(report_date) FROM hes_meter WHERE tender_no = @tender);
DECLARE @mrd date = (SELECT MAX(report_date) FROM mdm_meter WHERE tender_no = @tender);

IF OBJECT_ID('tempdb..#w') IS NOT NULL DROP TABLE #w;
SELECT ISNULL(w.circle_code, '') c, ISNULL(w.division_code, '') d, ISNULL(w.subdivision_code, '') s,
       w.work_date, w.meter_no, h.meter_no hm, h.activation act, h.last_comm_at lc,
       CASE WHEN md.meter_no IS NULL THEN 0 ELSE 1 END in_mdm
INTO #w
FROM wfm_meter_installation w
LEFT JOIN hes_meter h ON h.tender_no = @tender AND h.meter_no = w.meter_no
LEFT JOIN mdm_meter md ON md.tender_no = @tender AND md.meter_no = w.meter_no
WHERE w.is_valid = 1 AND w.tender_no = @tender;

IF OBJECT_ID('tempdb..#a') IS NOT NULL DROP TABLE #a;
SELECT c, d, s,
  SUM(CASE WHEN work_date <= @rd THEN 1 ELSE 0 END) total_mi,
  SUM(CASE WHEN work_date <= DATEADD(day, -3, @rd) THEN 1 ELSE 0 END) total_mi_n3,
  SUM(CASE WHEN work_date <= @rd AND (hm IS NULL OR act IS NULL OR act = 0 OR lc IS NULL) THEN 1 ELSE 0 END) never_comm,
  SUM(CASE WHEN work_date <= @rd AND hm IS NULL THEN 1 ELSE 0 END) nc_not_in_hes,
  SUM(CASE WHEN work_date <= @rd AND hm IS NOT NULL AND act IS NULL THEN 1 ELSE 0 END) nc_not_registered,
  SUM(CASE WHEN work_date <= @rd AND act = 0 THEN 1 ELSE 0 END) nc_inactive,
  SUM(CASE WHEN work_date <= @rd AND act = 1 AND lc IS NULL THEN 1 ELSE 0 END) nc_no_date,
  SUM(CASE WHEN work_date <= @rd AND act = 1 AND lc IS NOT NULL THEN 1 ELSE 0 END) comm_ever,
  SUM(CASE WHEN work_date <= @rd AND act = 1 AND lc IS NOT NULL AND DATEDIFF(day, lc, @rd) <= 3 THEN 1 ELSE 0 END) live,
  SUM(CASE WHEN work_date <= @rd AND act = 1 AND lc IS NOT NULL AND DATEDIFF(day, lc, @rd) > 3 THEN 1 ELSE 0 END) non_comm,
  COUNT(DISTINCT CASE WHEN act IS NOT NULL THEN hm END) hes_installed,
  SUM(CASE WHEN work_date <= @rd AND (hm IS NULL OR act IS NULL) THEN 1 ELSE 0 END) missing_in_hes,
  COUNT(*) wfm_meters,
  SUM(CASE WHEN work_date <= @mrd THEN 1 ELSE 0 END) wfm_meters_mdm,
  COUNT(DISTINCT CASE WHEN in_mdm = 1 THEN meter_no END) mdm_meters,
  SUM(CASE WHEN work_date <= @mrd AND in_mdm = 1 THEN 1 ELSE 0 END) mdm_matched,
  SUM(CASE WHEN work_date <= @mrd AND in_mdm = 0 THEN 1 ELSE 0 END) missing_in_mdm,
  SUM(CASE WHEN meter_no IS NULL THEN 1 ELSE 0 END) no_meter_no
INTO #a FROM #w GROUP BY c, d, s;

IF OBJECT_ID('tempdb..#p') IS NOT NULL DROP TABLE #p;
SELECT
  (SELECT COUNT(*) FROM hes_meter h WHERE h.tender_no = @tender AND h.activation IS NOT NULL AND NOT EXISTS (
     SELECT 1 FROM wfm_meter_installation w WHERE w.tender_no = @tender AND w.meter_no = h.meter_no AND w.is_valid = 1)) hes_only,
  (SELECT COUNT(*) FROM mdm_meter m WHERE m.tender_no = @tender AND (m.installed_on IS NULL OR m.installed_on <= @mrd)
     AND NOT EXISTS (SELECT 1 FROM wfm_meter_installation w WHERE w.tender_no = @tender AND w.meter_no = m.meter_no
                     AND w.is_valid = 1)) mdm_only
INTO #p;

BEGIN TRAN;
DELETE FROM meter_comm_area WHERE tender_no = @tender;
INSERT INTO meter_comm_area (tender_no, circle_code, division_code, subdivision_code, report_date, mdm_report_date,
  total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive, nc_no_date, comm_ever, live,
  non_comm, hes_installed, missing_in_hes, missing_in_wfm_hes, wfm_meters, wfm_meters_mdm, mdm_meters, mdm_matched,
  missing_in_mdm, missing_in_wfm_mdm, no_meter_no, sat_count)
SELECT @tender, c, d, s, @rd, @mrd, total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive,
  nc_no_date, comm_ever, live, non_comm, hes_installed, missing_in_hes, 0, wfm_meters, wfm_meters_mdm, mdm_meters,
  mdm_matched, missing_in_mdm, 0, no_meter_no, 0
FROM #a
UNION ALL
SELECT @tender, '', '', '', @rd, @mrd, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, p.hes_only, 0, p.hes_only, 0, 0, p.mdm_only, 0, 0,
  p.mdm_only, 0, 0
FROM #p p;

-- SATs conducted (GEN_002): the number of METERS in the SAT list (every meter under SAT-1, SAT-2 ... counts, the SAT
-- number itself is not counted). Each meter is put in the area of its valid WFM row (none matched = the project row),
-- so the areas add up to the project's total.
IF OBJECT_ID('tempdb..#sat') IS NOT NULL DROP TABLE #sat;
SELECT m.meter_no,
       MIN(CONCAT(ISNULL(w.circle_code, ''), '|', ISNULL(w.division_code, ''), '|', ISNULL(w.subdivision_code, ''))) area
INTO #sat
FROM mdm_meter m
LEFT JOIN wfm_meter_installation w ON w.tender_no = @tender AND w.meter_no = m.meter_no AND w.is_valid = 1
WHERE m.tender_no = @tender AND NULLIF(LTRIM(RTRIM(m.sat_no)), '') IS NOT NULL AND m.sat_no NOT IN ('#', '#N/A', 'NULL', '0')
GROUP BY m.meter_no;
IF OBJECT_ID('tempdb..#sa') IS NOT NULL DROP TABLE #sa;
SELECT area, COUNT(*) n INTO #sa FROM #sat GROUP BY area;
UPDATE a SET sat_count = s.n
FROM meter_comm_area a JOIN #sa s ON s.area = CONCAT(a.circle_code, '|', a.division_code, '|', a.subdivision_code)
WHERE a.tender_no = @tender;
INSERT INTO meter_comm_area (tender_no, circle_code, division_code, subdivision_code, report_date, mdm_report_date,
  total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive, nc_no_date, comm_ever, live, non_comm,
  hes_installed, missing_in_hes, missing_in_wfm_hes, wfm_meters, wfm_meters_mdm, mdm_meters, mdm_matched, missing_in_mdm,
  missing_in_wfm_mdm, no_meter_no, sat_count)
SELECT @tender, ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 3), ''), ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 2), ''),
       ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 1), ''), @rd, @mrd, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, s.n
FROM #sa s
WHERE NOT EXISTS (SELECT 1 FROM meter_comm_area a WHERE a.tender_no = @tender
                  AND s.area = CONCAT(a.circle_code, '|', a.division_code, '|', a.subdivision_code));
COMMIT;
""")


async def rebuild_comm_area(db: AsyncSession, tender_no: str):
    """meter_comm_area for ONE project: WFM x HES x MDM communication / gap figures, per circle / division /
    sub-division (plus a project-level row for HES / MDM meters with no matching valid WFM row).

    Scoped to `tender_no` only - safe to call after an HES or MDM file for one project is loaded, without touching
    any other project's rows. (The one-shot, every-project version this mirrors is scripts/load_meter_sources.py's
    DERIVE_SQL / `derive()`, used for the offline bulk load.)
    """
    await db.execute(COMM_AREA_SQL, {'tender': tender_no})


# ---------------------------------------------------------------------------------------------- figures
def figures(rows, meters_in_wfm: int | None = None) -> dict:
    """The WFM installation KPIs from installer-day rows (one month, one person's areas).

    mi            GEN_001 / GEN_004B  valid Response IDs
    installer_days                    distinct (installer, date) pairs
    productivity  GEN_009             mi / installer_days
    working_days  GEN_006BA           distinct dates with >= 1 valid meter
    run_rate      GEN_006B            mi / working_days
    installers    GEN_009A            distinct installers (Created By) with >= 1 valid meter
    check         GEN_011A            valid check meters
    check_pct     GEN_011             check / mi * 100
    meters_in_wfm GEN_008A            all Response IDs dated in the month (valid or not), counted by the caller
    """
    mi = sum(r.valid_mi for r in rows)
    # Installer IDs are per project (each project's WFM has its own users), so an installer-day is per project.
    days = len({(r.tender_no, r.installer_id, r.work_date) for r in rows})
    work = len({r.work_date for r in rows})
    check = sum(r.check_mi or 0 for r in rows)
    return {'mi': mi, 'installer_days': days, 'productivity': round(mi / days, 2) if days else None,
            'dt': sum(r.dt_mi for r in rows), 'htct': sum(r.htct_mi for r in rows), 'ltct': sum(r.ltct_mi for r in rows),
            'installers': len({(r.tender_no, r.installer_id) for r in rows}),
            'working_days': work, 'run_rate': round(mi / work, 2) if work else None,
            'check': check, 'check_pct': round(check * 100 / mi, 2) if mi else None,
            'meters_in_wfm': meters_in_wfm}


async def wfm_counts(db: AsyncSession, month: date, tenders: set[str] | None = None) -> list[tuple]:
    """(tender, circle, division, subdivision, rows) for every stored Response ID dated in the month, valid or not.

    Read from the per-day summary (wfm_mi_day_area), not the millions of raw installation rows."""
    from app.models.meter_sources import WfmDayArea as M
    q = select(M.tender_no, M.circle_code, M.division_code, M.subdivision_code, func.sum(M.rows)).where(
        M.work_date >= month, M.work_date <= month_end(month)).group_by(
        M.tender_no, M.circle_code, M.division_code, M.subdivision_code)
    if tenders is not None:
        q = q.where(M.tender_no.in_(tenders or {''}))
    return [(t, c or '', d or '', s or '', int(n or 0)) for t, c, d, s, n in (await db.execute(q)).all()]


def wfm_in_areas(counts: list[tuple], areas: list[tuple[str, str, str]]) -> int:
    """Rows of wfm_counts() inside any of the (level, tender, code) areas."""
    idx = {'CIRCLE': 1, 'DIVISION': 2, 'SUBDIVISION': 3}
    return sum(row[4] for row in counts
               if any(row[0] == t and (lvl == 'PROJECT' or row[idx[lvl]] == code) for lvl, t, code in areas))


def in_area(r, level: str, tender: str, code: str) -> bool:
    if r.tender_no != tender:
        return False
    field = LEVELS.get(level)
    return True if field is None else getattr(r, field) == code


async def month_rows(db: AsyncSession, month: date, tenders: set[str] | None = None):
    # Plain rows (attribute access like the model), not ORM objects, and only what figures() / in_area() read:
    # a month is ~70k installer-day rows, all in the covering index ix_wfm_iid_date_cover.
    T = MeterInstallInstallerDay
    q = select(T.tender_no, T.circle_code, T.division_code, T.subdivision_code, T.installer_id, T.work_date,
               T.valid_mi, T.check_mi, T.dt_mi, T.htct_mi, T.ltct_mi, T.wc_mi).where(
        T.work_date >= month, T.work_date <= month_end(month))
    if tenders is not None:
        q = q.where(MeterInstallInstallerDay.tender_no.in_(tenders or {''}))
    return (await db.execute(q)).all()


async def auto_assign_projects(db: AsyncSession, actor: str = 'system') -> int:
    """Give every CPM the project in their Employee Master 'project' (e.g. 'AVVNL (GAV-60)' -> Tender No 60), when
    that Tender No has installations. Manual assignments are left alone."""
    tenders = set((await db.scalars(select(MeterInstallInstallerDay.tender_no).distinct())).all())
    added = 0
    for e in (await db.scalars(select(Employee).where(Employee.designation_code == 'CPM', Employee.is_active == True))).all():  # noqa: E712
        m = re.search(r'-(\d+)\)?\s*$', e.project or '')
        if not m or m.group(1) not in tenders:
            continue
        t = m.group(1)
        if not await db.scalar(select(InstallAreaOwner.id).where(
                InstallAreaOwner.employee_id == e.id, InstallAreaOwner.level == 'PROJECT', InstallAreaOwner.tender_no == t)):
            db.add(InstallAreaOwner(employee_id=e.id, level='PROJECT', tender_no=t, area_code='', area_name=f'TN-{t}',
                                    source='AUTO', updated_by=actor))
            added += 1
    await db.commit()
    return added


async def compute_kpis(db: AsyncSession, months: list[date] | None = None, run_ref: str | None = None) -> dict:
    """Write GEN_001 / GEN_009A / GEN_009 for every area owner and month (skips locked months)."""
    run_ref = run_ref or f'WFM-{uuid.uuid4().hex[:8].upper()}'
    if months is None:
        lo, hi = (await db.execute(select(func.min(MeterInstallInstallerDay.work_date),
                                          func.max(MeterInstallInstallerDay.work_date))
                                   .where(MeterInstallInstallerDay.work_date >= date(2015, 1, 1)))).one()
        months = []
        if lo:
            m = month_start(lo)
            while m <= hi:
                months.append(m)
                m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    locked = {r.period_start for r in (await db.scalars(select(KpiPeriodLock))).all()}
    kpis = {k.code: k for k in (await db.scalars(select(KPI).where(KPI.code.in_(list(KPI_FIGURE))))).all()}
    versions = {}
    for v in (await db.scalars(select(KpiVersion).where(KpiVersion.kpi_code.in_(list(kpis)),
                                                        KpiVersion.status.in_(('PUBLISHED', 'SUPERSEDED')))
                               .order_by(KpiVersion.version_no))).all():
        versions[v.kpi_code] = v
    owners = defaultdict(list)
    for o in (await db.scalars(select(InstallAreaOwner))).all():
        owners[o.employee_id].append(o)
    stats = {'run_ref': run_ref, 'months': len(months), 'people': len(owners), 'written': 0, 'skipped_locked': 0}
    for month in months:
        if month in locked:
            stats['skipped_locked'] += 1
            continue
        tenders = {o.tender_no for lst in owners.values() for o in lst}
        rows = await month_rows(db, month, tenders)
        counts = await wfm_counts(db, month, tenders)
        # rows grouped once per (level, tender, area): an owner's rows are then looked up, not searched for in every row
        by_tender = defaultdict(list)
        for r in rows:
            by_tender[r.tender_no].append(r)
        area_rows: dict[tuple, list] = {}

        def rows_of(level, tender, code):
            key = (level, tender, code)
            if key not in area_rows:
                field = LEVELS.get(level)
                area_rows[key] = (by_tender.get(tender, []) if field is None
                                  else [r for r in by_tender.get(tender, []) if getattr(r, field) == code])
            return area_rows[key]

        # this month's existing results / targets read once (the old code ran three queries per KPI per person)
        kpi_ids = [k.id for k in kpis.values()]
        maps = {
            'res': {(r.kpi_code, r.employee_id): r for r in (await db.scalars(select(KpiCalcResult).where(
                KpiCalcResult.period_start == month, KpiCalcResult.kpi_code.in_(list(kpis))))).all()},
            'tgt': {(t.kpi_id, t.employee_id): t for t in (await db.scalars(select(KPITarget).where(
                KPITarget.period_start == month, KPITarget.period_end == month_end(month),
                KPITarget.kpi_id.in_(kpi_ids)))).all()},
        }
        await db.execute(delete(KPIAchievement).where(
            KPIAchievement.source == SOURCE,
            KPIAchievement.target_id.in_(select(KPITarget.id).where(
                KPITarget.period_start == month, KPITarget.period_end == month_end(month), KPITarget.kpi_id.in_(kpi_ids)))))
        for emp_id, areas in owners.items():
            if len(areas) == 1:
                mine = rows_of(areas[0].level, areas[0].tender_no, areas[0].area_code)
            else:  # several areas: each row once, even if the areas overlap
                mine = list({id(r): r for a in areas for r in rows_of(a.level, a.tender_no, a.area_code)}.values())
            fig = figures(mine, wfm_in_areas(counts, [(a.level, a.tender_no, a.area_code) for a in areas]))
            ops = {'valid_mi': fig['mi'], 'installer_days': fig['installer_days'], 'working_days': fig['working_days'],
                   'installer_count': fig['installers'], 'check_mi': fig['check'],
                   'meters_in_wfm': fig['meters_in_wfm'], 'dt_mi': fig['dt'], 'htct_mi': fig['htct'],
                   'ltct_mi': fig['ltct'], 'areas': [f'{a.level}:{a.tender_no}:{a.area_code}' for a in areas]}
            for code, key in KPI_FIGURE.items():
                val = fig[key]
                if key in ('mi', 'installers', 'working_days', 'check') and not mine:
                    val = None  # nothing installed in these areas this month
                if key == 'meters_in_wfm' and not val:
                    val = None
                if code in kpis and code in versions:
                    await _write(db, kpis[code], versions[code], emp_id, month, val, ops, run_ref, maps=maps)
                    stats['written'] += 1
        await db.commit()
    return stats


async def _write(db, kpi: KPI, v: KpiVersion, emp_id: str, month: date, value, ops: dict, run_ref: str,
                 msg: str | None = None, maps: dict | None = None):
    """maps = this month's existing {'res': {(code, employee): result}, 'tgt': {(kpi_id, employee): target}}, read once by
    the caller (its old achievements already deleted); without it each row is looked up on its own."""
    if maps is None:
        res = await db.scalar(select(KpiCalcResult).where(KpiCalcResult.kpi_code == kpi.code,
                                                          KpiCalcResult.employee_id == emp_id,
                                                          KpiCalcResult.period_start == month))
        t = await db.scalar(select(KPITarget).where(KPITarget.kpi_id == kpi.id, KPITarget.employee_id == emp_id,
                                                    KPITarget.period_start == month, KPITarget.period_end == month_end(month)))
    else:
        res, t = maps['res'].get((kpi.code, emp_id)), maps['tgt'].get((kpi.id, emp_id))
    res = res or KpiCalcResult(kpi_code=kpi.code, employee_id=emp_id, period_start=month)
    if maps is not None:
        maps['res'][(kpi.code, emp_id)] = res
    # The plan is the person's individual target (set by their manager), when one is set.
    plan = float(t.target_value) if t is not None and t.set_by_id and t.target_value is not None else None
    res.version_id, res.run_ref = v.id, run_ref
    res.status = 'OK' if value is not None else 'NO_RESULT'
    res.message = None if value is not None else (
        msg or 'No valid installations in this person\'s areas this month')
    res.plan_value = None if plan is None else Decimal(str(plan))
    pct = achievement_pct(kpi, plan, float(value)) if plan is not None and value is not None else None
    res.achievement_pct = None if pct is None else Decimal(str(round(pct, 4)))
    res.actual_value = None if value is None else Decimal(str(value))
    res.operand_values = json.dumps(ops, default=str)
    db.add(res)
    if value is None:
        if t and maps is None:
            await db.execute(delete(KPIAchievement).where(KPIAchievement.target_id == t.id, KPIAchievement.source == SOURCE))
        return
    if not t:
        t = KPITarget(id=str(uuid.uuid4()), kpi_id=kpi.id, employee_id=emp_id, period_start=month,
                      period_end=month_end(month), target_value=None)
        db.add(t)
        if maps is None:
            await db.flush()
        else:
            maps['tgt'][(kpi.id, emp_id)] = t
    if maps is None:
        await db.execute(delete(KPIAchievement).where(KPIAchievement.target_id == t.id, KPIAchievement.source == SOURCE))
    db.add(KPIAchievement(target_id=t.id, achievement_date=month_end(month), actual_value=Decimal(str(value)),
                          source=SOURCE, remarks=f'{kpi.code} from WFM installations · {run_ref}'))
