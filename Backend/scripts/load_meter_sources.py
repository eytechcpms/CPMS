"""Load every meter data source into the database, then build the per-area figures and the KPI results.

    python scripts/load_meter_sources.py all   --root "<...\\Rajasthan Projects Data>" [--workers 4]
    python scripts/load_meter_sources.py wfm   --root ...   # WFM installations (DT, HTCT, LTCT, WC), replaces all rows
    python scripts/load_meter_sources.py hes   --root ...   # HES extracts (one per project)
    python scripts/load_meter_sources.py mdm   --root ...   # MDM SAT meter lists (one per project)
    python scripts/load_meter_sources.py stock --root ...   # Inventory\\Stock Ledger.xlsx
    python scripts/load_meter_sources.py material --root ...  # Inventory\\warehouse-report*.csv + the two Material Aging folders
    python scripts/load_meter_sources.py derive             # day / area tables and meter_comm_area from what is loaded
    python scripts/load_meter_sources.py kpis               # write the KPI results (GEN_004*, GEN_010*, GEN_012*, ...)

Sources (under --root):
  WFM Files - Done\\<project>\\**\\*.csv   every installation sheet except Gateway Installation and WC Smart NIC; zips are
                                         skipped (their extracted folders are read). Valid installation: Response ID,
                                         Tender No, Is Active = 1, Installation Date, installer ID, not Rejected at L1/L2;
                                         a Response ID is kept once per category (first file / row wins).
  HES Files - Done\\**\\*.csv and *.zip  one row per meter; 01-01-1900 = no date; report date = latest communication
  SAT Meters Details (MDM) - Done\\**\\*.xlsx   first sheet; report date = latest installation date
  Inventory\\Stock Ledger.xlsx           stock movements; signed value = value with the sign of QTY
  Inventory\\warehouse-report*.csv       one row per meter serial: invoice / GRN / MRF / MIN / MRN chain through to
                                         issue and installation (newest-named file wins if more than one)
  Inventory\\In-House Installer Material Aging\\at_installer*.csv   material issued to a named in-house installer
  Inventory\\Vendor Material Aging\\at_contractor*.csv              material received at a contractor's store, plus
                                         (from available_at_installer*.csv in the same folder) the installer it has
                                         since been passed to, when it has

Big files are parsed in worker processes and written with SQL Server bulk binding (pyodbc fast_executemany).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import csv
import io
import os
import re
import time
import uuid
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, datetime, timedelta

csv.field_size_limit(10 ** 9)

WFM_COLS = ['seq', 'category', 'response_id', 'tender_no', 'project_code', 'installed_at', 'work_date', 'discom',
            'zone_code', 'zone_name', 'circle_code', 'circle_name', 'division_code', 'division_name',
            'subdivision_code', 'subdivision_name', 'installer_id', 'installer_name', 'created_by', 'agency_name',
            'install_type', 'new_meter_serial', 'l1_status', 'l2_status', 'is_check_meter', 'is_active', 'meter_no',
            'is_valid', 'invalid_reason', 'source_file', 'batch_id']
CHUNK = 5000
METER_RE = re.compile(r'^[A-Z0-9][A-Z0-9\-/]{3,39}$')


def odbc():
    import pyodbc
    from app.core.config import settings
    cn = pyodbc.connect(settings.odbc_connect, autocommit=False)
    return cn


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def tender_of(text: str) -> str | None:
    m = re.findall(r'(?:TN[-_ ]?|HES)(\d{2,3})', text, re.I)
    return m[-1] if m else None


def norm(s) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()


def meter_key(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip().upper()
    if s.endswith('.0') and s[:-2].isdigit():
        s = s[:-2]
    return s if METER_RE.match(s) else None


def bulk(cur, sql, rows):
    for i in range(0, len(rows), CHUNK):
        cur.executemany(sql, rows[i:i + CHUNK])


# ============================================================================================== WFM
def wfm_files(root: str) -> list[tuple[str, str, str]]:
    """(project folder, category, path) for every installation sheet."""
    from app.management.installations.service import category_from_name
    base = os.path.join(root, 'WFM Files - Done')
    if os.name == 'nt' and not base.startswith('\\\\?\\'):
        base = '\\\\?\\' + os.path.abspath(base)  # extracted WC folders go past the 260-character path limit
    out = []
    for proj in sorted(os.listdir(base)):
        pdir = os.path.join(base, proj)
        if not os.path.isdir(pdir):
            continue
        for dp, _, files in os.walk(pdir):
            for f in sorted(files):
                if not f.lower().endswith('.csv'):
                    continue
                cat = category_from_name(f)
                if cat:
                    out.append((proj.upper(), cat, os.path.join(dp, f)))
    return out


def wfm_worker(idx: int, project: str, category: str, path: str) -> dict:
    """Parse one WFM file into wfm_mi_stage. seq orders rows so the first file / row of a Response ID wins."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.management.installations.service import install_row, norm as snorm
    cn = odbc()
    cur = cn.cursor()
    cur.fast_executemany = True
    sql = f"INSERT INTO wfm_mi_stage ({', '.join(WFM_COLS)}) VALUES ({', '.join('?' * len(WFM_COLS))})"
    name = os.path.relpath(path, os.path.dirname(os.path.dirname(path)))[-255:]
    batch_id = str(uuid.uuid4())
    stats = {'file': path, 'project': project, 'category': category, 'rows': 0, 'valid': 0, 'invalid': {},
             'lo': None, 'hi': None, 'batch_id': batch_id, 'name': os.path.basename(path)[:255]}
    col, buf, n = None, [], 0
    with open(path, 'rb') as raw:
        fh = io.TextIOWrapper(raw, encoding='utf-8-sig', errors='replace', newline='')
        for r in csv.DictReader(fh):
            if col is None:
                col = {snorm(h): h for h in r.keys() if h}
                if 'response id' not in col:
                    stats['error'] = 'no Response ID column'
                    break
            n += 1
            row, reason = install_row(r, col, category, project, name, batch_id)
            if row is None:
                stats['invalid'][reason] = stats['invalid'].get(reason, 0) + 1
                continue
            row['seq'] = idx * 10_000_000 + n
            if row['is_valid']:
                stats['valid'] += 1
                d = row['work_date']
                stats['lo'] = d if stats['lo'] is None or d < stats['lo'] else stats['lo']
                stats['hi'] = d if stats['hi'] is None or d > stats['hi'] else stats['hi']
            else:
                stats['invalid'][row['invalid_reason']] = stats['invalid'].get(row['invalid_reason'], 0) + 1
            buf.append(tuple(row[c] for c in WFM_COLS))
            if len(buf) >= CHUNK:
                cur.executemany(sql, buf)
                cn.commit()
                buf.clear()
        if buf:
            cur.executemany(sql, buf)
            cn.commit()
    stats['rows'] = n
    cn.close()
    return stats


WFM_STAGE_DDL = """
IF OBJECT_ID('wfm_mi_stage') IS NOT NULL DROP TABLE wfm_mi_stage;
CREATE TABLE wfm_mi_stage (
  seq BIGINT NOT NULL, category NVARCHAR(10), response_id NVARCHAR(60), tender_no NVARCHAR(20), project_code NVARCHAR(20),
  installed_at DATETIME2, work_date DATE, discom NVARCHAR(100), zone_code NVARCHAR(40), zone_name NVARCHAR(150),
  circle_code NVARCHAR(40), circle_name NVARCHAR(150), division_code NVARCHAR(40), division_name NVARCHAR(150),
  subdivision_code NVARCHAR(40), subdivision_name NVARCHAR(150), installer_id NVARCHAR(40), installer_name NVARCHAR(150),
  created_by NVARCHAR(200), agency_name NVARCHAR(150), install_type NVARCHAR(60), new_meter_serial NVARCHAR(60),
  l1_status NVARCHAR(30), l2_status NVARCHAR(30), is_check_meter BIT, is_active BIT, meter_no NVARCHAR(60),
  is_valid BIT, invalid_reason NVARCHAR(120), source_file NVARCHAR(255), batch_id NVARCHAR(36));
"""
WFM_NEW_COLS = [('wfm_meter_installation', 'is_active', 'BIT NULL'),
                ('wfm_meter_installation', 'meter_no', 'NVARCHAR(60) NULL'),
                ('wfm_install_installer_day', 'wc_mi', 'INT NOT NULL DEFAULT 0'),
                ('wfm_install_project_day', 'wc_mi', 'INT NOT NULL DEFAULT 0'),
                ('wfm_install_project_month', 'wc_mi', 'INT NOT NULL DEFAULT 0'),
                ('meter_comm_area', 'sat_count', 'INT NOT NULL DEFAULT 0')]

# KPI 16 (SATs conducted): DISTINCTCOUNT(SAT No) in the SAT (MDM) file where the SAT number is not blank. Each SAT is
# put in one area (the lowest area code among its meters matched to a valid WFM row; none matched = project row), so
# the areas of a project add up to the project's distinct count. Rows for areas not yet in meter_comm_area are added.
SATS_SQL = r"""
IF OBJECT_ID('tempdb..#sat') IS NOT NULL DROP TABLE #sat;
SELECT m.tender_no, m.meter_no,
       MIN(CONCAT(ISNULL(w.circle_code, ''), '|', ISNULL(w.division_code, ''), '|', ISNULL(w.subdivision_code, ''))) area
INTO #sat
FROM mdm_meter m
LEFT JOIN wfm_meter_installation w ON w.tender_no = m.tender_no AND w.meter_no = m.meter_no AND w.is_valid = 1
WHERE NULLIF(LTRIM(RTRIM(m.sat_no)), '') IS NOT NULL AND m.sat_no NOT IN ('#', '#N/A', 'NULL', '0')
GROUP BY m.tender_no, m.meter_no;
IF OBJECT_ID('tempdb..#sa') IS NOT NULL DROP TABLE #sa;
SELECT tender_no, area, COUNT(*) n INTO #sa FROM #sat GROUP BY tender_no, area;

BEGIN TRAN;
UPDATE meter_comm_area SET sat_count = 0;
UPDATE a SET sat_count = s.n
FROM meter_comm_area a JOIN #sa s ON s.tender_no = a.tender_no
  AND s.area = CONCAT(a.circle_code, '|', a.division_code, '|', a.subdivision_code);
INSERT INTO meter_comm_area (tender_no, circle_code, division_code, subdivision_code, report_date, mdm_report_date,
  total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive, nc_no_date, comm_ever, live, non_comm,
  hes_installed, missing_in_hes, missing_in_wfm_hes, wfm_meters, wfm_meters_mdm, mdm_meters, mdm_matched, missing_in_mdm,
  missing_in_wfm_mdm, no_meter_no, sat_count)
SELECT s.tender_no, ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 3), ''), ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 2), ''),
       ISNULL(PARSENAME(REPLACE(s.area, '|', '.'), 1), ''), r.rd, r.mrd, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, s.n
FROM #sa s
JOIN (SELECT tender_no, MAX(report_date) rd, MAX(mdm_report_date) mrd FROM meter_comm_area GROUP BY tender_no) r
  ON r.tender_no = s.tender_no
WHERE NOT EXISTS (SELECT 1 FROM meter_comm_area a WHERE a.tender_no = s.tender_no
                  AND s.area = CONCAT(a.circle_code, '|', a.division_code, '|', a.subdivision_code));
COMMIT;
"""


def sats():
    cn = odbc()
    cn.autocommit = True
    cur = cn.cursor()
    t = time.time()
    cur.execute(SATS_SQL)
    while cur.nextset():
        pass
    for r in cur.execute('SELECT tender_no, SUM(sat_count) FROM meter_comm_area GROUP BY tender_no ORDER BY 1').fetchall():
        log(f'  SATs TN-{r[0]}: {r[1]:,}')
    log(f'SAT counts per area ({time.time() - t:.0f} s)')
    cn.close()


def schema():
    """New tables and columns (the database is not Alembic-stamped)."""
    from sqlalchemy import create_engine
    from app.core.config import settings
    from app.db.base import Base
    from app.models import meter_sources as ms
    from urllib.parse import quote_plus
    eng = create_engine('mssql+pyodbc:///?odbc_connect=' + quote_plus(settings.odbc_connect))
    Base.metadata.create_all(eng, tables=[ms.HesMeter.__table__, ms.MdmMeter.__table__, ms.StockLedger.__table__,
                                          ms.MeterCommArea.__table__, ms.WfmDayArea.__table__,
                                          ms.StockInventoryMonth.__table__, ms.MeterSourceLoad.__table__,
                                          ms.WarehouseMaterial.__table__, ms.MaterialAtInstaller.__table__,
                                          ms.MaterialAtContractor.__table__])
    eng.dispose()
    cn = odbc()
    cur = cn.cursor()
    for t, c, ddl in WFM_NEW_COLS:
        cur.execute(f"IF COL_LENGTH('{t}', '{c}') IS NULL ALTER TABLE {t} ADD {c} {ddl}")
    cn.commit()
    cn.close()


def load_wfm(root: str, workers: int):
    files = wfm_files(root)
    log(f'WFM: {len(files)} sheets, {sum(os.path.getsize(p) for _, _, p in files) / 1e9:.1f} GB')
    for p, c, f in files:
        log(f'   {p} {c:4} {os.path.basename(f)[:90]}')
    cn = odbc()
    cur = cn.cursor()
    cur.execute(WFM_STAGE_DDL)
    cn.commit()
    results = []
    big_first = sorted(enumerate(files), key=lambda x: -os.path.getsize(x[1][2]))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(wfm_worker, i, p, c, f): f for i, (p, c, f) in big_first}
        for k, fut in enumerate(as_completed(futs), 1):
            s = fut.result()
            results.append(s)
            log(f"  [{k}/{len(files)}] {s['project']} {s['category']} {s['name'][:70]}: {s['rows']:,} rows, "
                f"{s['valid']:,} valid{' ERROR ' + s['error'] if s.get('error') else ''}")
    staged = cur.execute('SELECT COUNT(*) FROM wfm_mi_stage').fetchone()[0]
    log(f'WFM staged {staged:,} rows; replacing wfm_meter_installation (duplicate Response IDs kept once)')
    # Build the new table beside the live one (with all its indexes), then swap by renaming in one short
    # transaction: the app keeps reading the old rows until the swap, instead of waiting behind a long table lock.
    T, NEW, OLD = 'wfm_meter_installation', 'wfm_meter_installation_new', 'wfm_meter_installation_old'
    idx_defs = []
    for (name,) in cur.execute(f"""SELECT i.name FROM sys.indexes i WHERE i.object_id = OBJECT_ID('{T}')
                         AND i.type = 2 AND i.is_unique_constraint = 0 AND i.is_primary_key = 0""").fetchall():
        cols = cur.execute(f"""SELECT c.name, ic.is_included_column FROM sys.indexes i
            JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
            JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
            WHERE i.object_id = OBJECT_ID('{T}') AND i.name = ? ORDER BY ic.key_ordinal, c.name""", name).fetchall()
        idx_defs.append((name, [c for c, inc in cols if not inc], [c for c, inc in cols if inc]))
    if not any(n == 'ix_wfm_mi_tender_meter' for n, _, _ in idx_defs):
        idx_defs.append(('ix_wfm_mi_tender_meter', ['tender_no', 'meter_no'],
                         ['is_valid', 'work_date', 'circle_code', 'division_code', 'subdivision_code']))
    pk = cur.execute(f"""SELECT kc.name, STRING_AGG(c.name, ',') WITHIN GROUP (ORDER BY ic.key_ordinal)
        FROM sys.key_constraints kc JOIN sys.index_columns ic ON ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
        JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE kc.parent_object_id = OBJECT_ID('{T}') AND kc.type = 'PK' GROUP BY kc.name""").fetchone()
    cur.execute(f"IF OBJECT_ID('{NEW}') IS NOT NULL DROP TABLE {NEW}; IF OBJECT_ID('{OLD}') IS NOT NULL DROP TABLE {OLD};")
    cur.execute(f'SELECT TOP 0 * INTO {NEW} FROM {T}')
    cn.commit()
    cols = [c for c in WFM_COLS if c != 'seq']
    cur.execute(f"""
        INSERT INTO {NEW} WITH (TABLOCK) (id, created_at, updated_at, {', '.join(cols)})
        SELECT CONVERT(NVARCHAR(36), NEWID()), SYSUTCDATETIME(), SYSUTCDATETIME(), {', '.join(cols)}
        FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY category, response_id ORDER BY seq) rn FROM wfm_mi_stage) s
        WHERE rn = 1""")
    kept = cur.rowcount
    cn.commit()
    if pk:
        cur.execute(f'ALTER TABLE {NEW} ADD CONSTRAINT {pk[0]}_n PRIMARY KEY ({pk[1]})')
        cn.commit()
    for name, keys, inc in idx_defs:
        cur.execute(f"CREATE INDEX {name} ON {NEW} ({', '.join(keys)})" + (f" INCLUDE ({', '.join(inc)})" if inc else ''))
        cn.commit()
    log(f'WFM: new table built with {len(idx_defs)} indexes; swapping it in')
    cur.execute(f"SET LOCK_TIMEOUT -1; BEGIN TRAN; EXEC sp_rename '{T}', '{OLD}'; EXEC sp_rename '{NEW}', '{T}'; COMMIT;")
    cn.commit()
    cur.execute(f'DROP TABLE {OLD}')
    if pk:
        cur.execute(f"EXEC sp_rename '{pk[0]}_n', '{pk[0]}', 'OBJECT'")
    cn.commit()
    # one batch row per file
    cur.execute('DELETE FROM wfm_install_batch')
    now = datetime.utcnow()
    bulk(cur, 'INSERT INTO wfm_install_batch (id, project_code, category, file_name, total_rows, valid_rows, '
              'invalid_rows, first_date, last_date, imported_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
         [(s['batch_id'], s['project'], s['category'], s['name'], s['rows'], s['valid'], s['rows'] - s['valid'],
           s['lo'], s['hi'], 'load_meter_sources', now, now) for s in results])
    cur.execute('DROP TABLE wfm_mi_stage')
    cn.commit()
    cn.close()
    log(f'WFM: {kept:,} rows stored ({staged - kept:,} duplicate Response IDs dropped), '
        f'{sum(s["valid"] for s in results):,} valid before duplicates')


# ============================================================================================== HES
def hes_sources(root: str) -> list[tuple[str, str | None]]:
    """(path, zip member or None) for every HES CSV (the xlsx copies of a CSV are skipped)."""
    base = os.path.join(root, 'HES Files - Done')
    out = []
    for dp, _, files in os.walk(base):
        stems = {os.path.splitext(f)[0].lower() for f in files if f.lower().endswith('.csv')}
        for f in sorted(files):
            p = os.path.join(dp, f)
            low = f.lower()
            if low.endswith('.csv'):
                out.append((p, None))
            elif low.endswith('.zip'):
                with zipfile.ZipFile(p) as z:
                    out += [(p, m) for m in z.namelist() if m.lower().endswith('.csv')]
            elif low.endswith('.xlsx') and os.path.splitext(low)[0] not in stems:
                out.append((p, 'xlsx'))
    return out


def parse_hes_dt(s) -> datetime | None:
    if isinstance(s, datetime):
        d = s
    else:
        s = str(s or '').strip()
        d = None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%d-%m-%Y %H:%M:%S', '%d-%m-%Y %H:%M', '%d-%m-%Y'):
            try:
                d = datetime.strptime(s[:19], fmt)
                break
            except ValueError:
                continue
    return None if d is None or d.year <= 1900 else d


def hes_worker(path: str, member: str | None) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    label = member if member and member != 'xlsx' else os.path.basename(path)
    tender = tender_of(label) or tender_of(path)
    if member == 'xlsx':
        from app.management.installations.service import iter_records
        rows = iter_records(path)
    elif member:
        z = zipfile.ZipFile(path)
        rows = csv.DictReader(io.TextIOWrapper(z.open(member), encoding='utf-8-sig', errors='replace', newline=''))
    else:
        rows = csv.DictReader(open(path, encoding='utf-8-sig', errors='replace', newline=''))
    best: dict[str, tuple] = {}
    n = junk = 0
    for r in rows:
        n += 1
        m = meter_key(r.get('Meter Number'))
        if not m:
            junk += 1
            continue
        a = str(r.get('Activation Status') or '').strip().lower()
        act = True if a == 'true' else False if a == 'false' else None
        lc = parse_hes_dt(r.get('Last Communication Date'))
        try:
            sess = int(float(r.get('Communication Sessions') or 0))
        except ValueError:
            sess = None
        rank = (act is True, act is not None, lc or datetime.min)
        cur = best.get(m)
        if cur is None or rank > cur[0]:
            best[m] = (rank, act, lc, sess, (r.get('Circle') or '')[:100] or None, (r.get('Division') or '')[:100] or None)
    rd = max((v[2] for v in best.values() if v[2]), default=None)
    rd = rd.date() if rd else None
    cn = odbc()
    cur = cn.cursor()
    cur.fast_executemany = True
    cur.execute('DELETE FROM hes_meter WHERE tender_no = ?', tender)
    bulk(cur, 'INSERT INTO hes_meter (tender_no, meter_no, activation, last_comm_at, comm_sessions, circle, division, '
              'report_date, source_file) VALUES (?,?,?,?,?,?,?,?,?)',
         [(tender, m, v[1], v[2], v[3], v[4], v[5], rd, label[:200]) for m, v in best.items()])
    record_load(cur, 'HES', tender, label, n, len(best), junk, None,
                sum(1 for v in best.values() if v[1] is not None), rd)
    cn.commit()
    cn.close()
    return {'file': label, 'tender': tender, 'rows': n, 'junk': junk, 'meters': len(best), 'report_date': rd}


def record_load(cur, source, tender, file_name, file_rows, meters, unreadable, no_date, registered, rd):
    """One row per source and project in meter_source_load (the page reads this, not the raw tables)."""
    cur.execute('DELETE FROM meter_source_load WHERE source = ? AND tender_no = ?', source, tender)
    cur.execute('INSERT INTO meter_source_load (source, tender_no, file_name, file_rows, meters, unreadable, no_date, '
                'registered, report_date, loaded_at) VALUES (?,?,?,?,?,?,?,?,?,SYSDATETIME())',
                source, tender, (file_name or '')[:200], file_rows, meters, unreadable, no_date, registered, rd)


def backfill_loads():
    """Fill meter_source_load from what is already in hes_meter / mdm_meter (loads made before the table existed)."""
    cn = odbc()
    cur = cn.cursor()
    cur.execute("""
    DELETE FROM meter_source_load;
    INSERT INTO meter_source_load (source, tender_no, file_name, meters, registered, report_date, loaded_at)
    SELECT 'HES', tender_no, MAX(source_file), COUNT(*), SUM(CASE WHEN activation IS NULL THEN 0 ELSE 1 END),
           MAX(report_date), SYSDATETIME() FROM hes_meter GROUP BY tender_no;
    INSERT INTO meter_source_load (source, tender_no, file_name, meters, no_date, report_date, loaded_at)
    SELECT 'MDM', tender_no, MAX(source_file), COUNT(*), SUM(CASE WHEN installed_on IS NULL THEN 1 ELSE 0 END),
           MAX(report_date), SYSDATETIME() FROM mdm_meter GROUP BY tender_no;""")
    while cur.nextset():
        pass
    cn.commit()
    for r in cur.execute('SELECT source, tender_no, meters, report_date FROM meter_source_load ORDER BY 1, 2').fetchall():
        log(f'  {r[0]} TN-{r[1]}: {r[2]:,} meters, report date {r[3]}')
    cn.close()


def load_hes(root: str, workers: int):
    src = hes_sources(root)
    log(f'HES: {len(src)} files')
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for fut in as_completed([ex.submit(hes_worker, p, m) for p, m in src]):
            s = fut.result()
            log(f"  HES TN-{s['tender']} {s['file']}: {s['rows']:,} rows, {s['meters']:,} meters, "
                f"{s['junk']:,} unreadable meter numbers, report date {s['report_date']}")


# ============================================================================================== MDM
MDM_FIELDS = {
    'meter': ('meter id', 'sat meter', 'scan new meter serial no', 'meter no', 'meter number'),
    'date': ('installation date', 'installation'),
    'circle': ('circle', 'circle new', 'circle name'),
    'division': ('division',),
    'subdivision': ('sub division', 'subdivision', 'sub division new', 'sub division name'),
    'type': ('meter type', 'installation type', 'type'),
    'sat': ('sat no', 'sat'),
    'comm': ('communication type', 'communication mode'),
}


def mdm_worker(path: str) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import openpyxl
    from app.management.installations.service import parse_dt
    tender = tender_of(os.path.basename(path)) or tender_of(path)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    header = [norm(h) for h in next(it)]
    pos = {}
    for key, names in MDM_FIELDS.items():
        for nm in names:
            if nm in header:
                pos[key] = header.index(nm)
                break

    def g(r, k):
        i = pos.get(k)
        return r[i] if i is not None and i < len(r) else None

    best: dict[str, tuple] = {}
    n = junk = 0
    for r in it:
        if r is None or all(v in (None, '') for v in r):
            continue
        n += 1
        m = meter_key(g(r, 'meter'))
        if not m:
            junk += 1
            continue
        d = g(r, 'date')
        d = d.date() if isinstance(d, datetime) else d if isinstance(d, date) else (
            parse_dt(str(d)).date() if d not in (None, '') and parse_dt(str(d)) else None)
        s = lambda v, k: (str(v).strip()[:k] or None) if v not in (None, '', '#N/A', 'NULL') else None  # noqa: E731
        if m not in best or (d and (best[m][0] is None or d < best[m][0])):
            best[m] = (d, s(g(r, 'type'), 60), s(g(r, 'sat'), 40), s(g(r, 'circle'), 100), s(g(r, 'division'), 100),
                       s(g(r, 'subdivision'), 100), s(g(r, 'comm'), 40))
    wb.close()
    dates = [v[0] for v in best.values() if v[0]]
    rd = max(dates) if dates else datetime.fromtimestamp(os.path.getmtime(path)).date()
    cn = odbc()
    cur = cn.cursor()
    cur.fast_executemany = True
    cur.execute('DELETE FROM mdm_meter WHERE tender_no = ?', tender)
    bulk(cur, 'INSERT INTO mdm_meter (tender_no, meter_no, meter_type, sat_no, installed_on, circle, division, '
              'subdivision, comm_type, report_date, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
         [(tender, m, v[1], v[2], v[0], v[3], v[4], v[5], v[6], rd, os.path.basename(path)[:200]) for m, v in best.items()])
    record_load(cur, 'MDM', tender, os.path.basename(path), n, len(best), junk, len(best) - len(dates), None, rd)
    cn.commit()
    cn.close()
    return {'file': os.path.basename(path), 'tender': tender, 'rows': n, 'junk': junk, 'meters': len(best),
            'report_date': rd, 'no_date': len(best) - len(dates), 'columns': sorted(pos)}


def load_mdm(root: str, workers: int):
    base = os.path.join(root, 'SAT Meters Details (MDM) - Done')
    files = sorted(str(p) for p in Path(base).rglob('*.xlsx') if not p.name.startswith('~$'))
    log(f'MDM: {len(files)} workbooks')
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for fut in as_completed([ex.submit(mdm_worker, f) for f in files]):
            s = fut.result()
            log(f"  MDM TN-{s['tender']} {s['file']}: {s['rows']:,} rows, {s['meters']:,} meters "
                f"({s['no_date']:,} without a date), report date {s['report_date']}, columns {s['columns']}")


# ============================================================================================== inventory
# Stock ledger and material-aging files: read, matched to a project and stored by app.management.installations.inventory,
# the same code the Bulk Upload page runs, so a file loads the same way by either route.
def load_inventory_file(kind: str, path: str):
    from app.management.installations import inventory
    from app.management.installations.service import iter_records
    t0 = time.time()

    def progress(read, saved):
        if read % 100_000 < inventory.BATCH:
            log(f'  {os.path.basename(path)}: {read:,} rows read')
    stats = inventory.load(kind, iter_records(path), os.path.basename(path), progress)
    bad = ', '.join(f'{k} ({n:,})' for k, n in stats['invalid'].items())
    log(f'{os.path.basename(path)}: {inventory.summary(stats)}' + (f' Skipped: {bad}.' if bad else '')
        + f' [{time.time() - t0:,.0f}s]')
    return stats


def latest(folder: Path, pattern: str) -> str | None:
    files = sorted(folder.glob(pattern))
    if not files:
        log(f'{folder.name}: no {pattern} found - skipped')
    return str(files[-1]) if files else None


def load_stock(root: str):
    load_inventory_file('STOCK', os.path.join(root, 'Inventory', 'Stock Ledger.xlsx'))


def load_material(root: str):
    """Warehouse report, then in-house installer material, then contractor material and its handoff list (contractor
    stores take their project from the places the first two name)."""
    inv = Path(root, 'Inventory')
    vendor = inv / 'Vendor Material Aging'
    for kind, path in (('WAREHOUSE', latest(inv, 'warehouse-report*.csv')),
                       ('MAT_INSTALLER', latest(inv / 'In-House Installer Material Aging', 'at_installer*.csv')),
                       ('MAT_VENDOR', latest(vendor, 'at_contractor*.csv')),
                       ('MAT_VENDOR', latest(vendor, 'available_at_installer*.csv'))):
        if path:
            load_inventory_file(kind, path)


# ============================================================================================== derive
DERIVE_SQL = r"""
-- All heavy work goes into temp tables first; the two small live tables are replaced at the very end in one short
-- transaction, so dashboards never wait behind this script.
-- dashboards: WFM rows per day, area, agency, validity and reason
IF OBJECT_ID('tempdb..#d') IS NOT NULL DROP TABLE #d;
SELECT work_date, tender_no, category, circle_code, division_code, subdivision_code, agency_name, is_valid, invalid_reason,
       COUNT(*) rows
INTO #d
FROM wfm_meter_installation WHERE work_date IS NOT NULL
GROUP BY work_date, tender_no, category, circle_code, division_code, subdivision_code, agency_name, is_valid, invalid_reason;

-- communication and gap figures per area at the report date
IF OBJECT_ID('tempdb..#rd') IS NOT NULL DROP TABLE #rd;
SELECT t.tender_no, h.rd, m.mrd INTO #rd
FROM (SELECT DISTINCT tender_no FROM wfm_meter_installation) t
LEFT JOIN (SELECT tender_no, MAX(report_date) rd FROM hes_meter GROUP BY tender_no) h ON h.tender_no = t.tender_no
LEFT JOIN (SELECT tender_no, MAX(report_date) mrd FROM mdm_meter GROUP BY tender_no) m ON m.tender_no = t.tender_no;

IF OBJECT_ID('tempdb..#w') IS NOT NULL DROP TABLE #w;
SELECT w.tender_no, ISNULL(w.circle_code, '') c, ISNULL(w.division_code, '') d, ISNULL(w.subdivision_code, '') s,
       w.work_date, w.meter_no, r.rd, r.mrd, h.meter_no hm, h.activation act, h.last_comm_at lc,
       CASE WHEN md.meter_no IS NULL THEN 0 ELSE 1 END in_mdm
INTO #w
FROM wfm_meter_installation w
JOIN #rd r ON r.tender_no = w.tender_no
LEFT JOIN hes_meter h ON h.tender_no = w.tender_no AND h.meter_no = w.meter_no
LEFT JOIN mdm_meter md ON md.tender_no = w.tender_no AND md.meter_no = w.meter_no
WHERE w.is_valid = 1;

IF OBJECT_ID('tempdb..#a') IS NOT NULL DROP TABLE #a;
SELECT tender_no, c, d, s, MAX(rd) rd, MAX(mrd) mrd,
  SUM(CASE WHEN work_date <= rd THEN 1 ELSE 0 END) total_mi,
  SUM(CASE WHEN work_date <= DATEADD(day, -3, rd) THEN 1 ELSE 0 END) total_mi_n3,
  SUM(CASE WHEN work_date <= rd AND (hm IS NULL OR act IS NULL OR act = 0 OR lc IS NULL) THEN 1 ELSE 0 END) never_comm,
  SUM(CASE WHEN work_date <= rd AND hm IS NULL THEN 1 ELSE 0 END) nc_not_in_hes,
  SUM(CASE WHEN work_date <= rd AND hm IS NOT NULL AND act IS NULL THEN 1 ELSE 0 END) nc_not_registered,
  SUM(CASE WHEN work_date <= rd AND act = 0 THEN 1 ELSE 0 END) nc_inactive,
  SUM(CASE WHEN work_date <= rd AND act = 1 AND lc IS NULL THEN 1 ELSE 0 END) nc_no_date,
  SUM(CASE WHEN work_date <= rd AND act = 1 AND lc IS NOT NULL THEN 1 ELSE 0 END) comm_ever,
  SUM(CASE WHEN work_date <= rd AND act = 1 AND lc IS NOT NULL AND DATEDIFF(day, lc, rd) <= 3 THEN 1 ELSE 0 END) live,
  SUM(CASE WHEN work_date <= rd AND act = 1 AND lc IS NOT NULL AND DATEDIFF(day, lc, rd) > 3 THEN 1 ELSE 0 END) non_comm,
  COUNT(DISTINCT CASE WHEN act IS NOT NULL THEN hm END) hes_installed,
  SUM(CASE WHEN work_date <= rd AND (hm IS NULL OR act IS NULL) THEN 1 ELSE 0 END) missing_in_hes,
  COUNT(*) wfm_meters,
  SUM(CASE WHEN work_date <= mrd THEN 1 ELSE 0 END) wfm_meters_mdm,
  COUNT(DISTINCT CASE WHEN in_mdm = 1 THEN meter_no END) mdm_meters,
  SUM(CASE WHEN work_date <= mrd AND in_mdm = 1 THEN 1 ELSE 0 END) mdm_matched,
  SUM(CASE WHEN work_date <= mrd AND in_mdm = 0 THEN 1 ELSE 0 END) missing_in_mdm,
  SUM(CASE WHEN meter_no IS NULL THEN 1 ELSE 0 END) no_meter_no
INTO #a FROM #w GROUP BY tender_no, c, d, s;

-- meters in HES / MDM with no valid WFM row: on the project row (no area)
IF OBJECT_ID('tempdb..#p') IS NOT NULL DROP TABLE #p;
SELECT r.tender_no,
  (SELECT COUNT(*) FROM hes_meter h WHERE h.tender_no = r.tender_no AND h.activation IS NOT NULL AND NOT EXISTS (
     SELECT 1 FROM wfm_meter_installation w WHERE w.tender_no = h.tender_no AND w.meter_no = h.meter_no AND w.is_valid = 1)) hes_only,
  (SELECT COUNT(*) FROM mdm_meter m WHERE m.tender_no = r.tender_no AND (m.installed_on IS NULL OR m.installed_on <= r.mrd)
     AND NOT EXISTS (SELECT 1 FROM wfm_meter_installation w WHERE w.tender_no = m.tender_no AND w.meter_no = m.meter_no
                     AND w.is_valid = 1)) mdm_only
INTO #p FROM #rd r;

BEGIN TRAN;
DELETE FROM wfm_mi_day_area;
INSERT INTO wfm_mi_day_area (work_date, tender_no, category, circle_code, division_code, subdivision_code,
                             agency_name, is_valid, invalid_reason, rows)
SELECT work_date, tender_no, category, circle_code, division_code, subdivision_code, agency_name, is_valid,
       invalid_reason, rows FROM #d;
DELETE FROM meter_comm_area;
INSERT INTO meter_comm_area (tender_no, circle_code, division_code, subdivision_code, report_date, mdm_report_date,
  total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive, nc_no_date, comm_ever, live,
  non_comm, hes_installed, missing_in_hes, missing_in_wfm_hes, wfm_meters, wfm_meters_mdm, mdm_meters, mdm_matched,
  missing_in_mdm, missing_in_wfm_mdm, no_meter_no)
SELECT tender_no, c, d, s, MAX(rd), MAX(mrd), SUM(total_mi), SUM(total_mi_n3), SUM(never_comm), SUM(nc_not_in_hes),
  SUM(nc_not_registered), SUM(nc_inactive), SUM(nc_no_date), SUM(comm_ever), SUM(live), SUM(non_comm),
  SUM(hes_installed), SUM(missing_in_hes), SUM(missing_in_wfm_hes), SUM(wfm_meters), SUM(wfm_meters_mdm),
  SUM(mdm_meters), SUM(mdm_matched), SUM(missing_in_mdm), SUM(missing_in_wfm_mdm), SUM(no_meter_no)
FROM (
  SELECT tender_no, c, d, s, rd, mrd, total_mi, total_mi_n3, never_comm, nc_not_in_hes, nc_not_registered, nc_inactive,
         nc_no_date, comm_ever, live, non_comm, hes_installed, missing_in_hes, 0 missing_in_wfm_hes, wfm_meters,
         wfm_meters_mdm, mdm_meters, mdm_matched, missing_in_mdm, 0 missing_in_wfm_mdm, no_meter_no FROM #a
  UNION ALL
  SELECT p.tender_no, '', '', '', r.rd, r.mrd, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, p.hes_only, 0, p.hes_only, 0, 0,
         p.mdm_only, 0, 0, p.mdm_only, 0
  FROM #p p JOIN #rd r ON r.tender_no = p.tender_no
) u GROUP BY tender_no, c, d, s;
COMMIT;
"""


def derive():
    import asyncio
    cn = odbc()
    cn.autocommit = True  # the SQL holds its own short BEGIN TRAN ... COMMIT for the swap of the live tables
    cur = cn.cursor()
    t = time.time()
    cur.execute(DERIVE_SQL)
    while cur.nextset():
        pass
    cn.commit()
    n = cur.execute('SELECT COUNT(*), SUM(total_mi), SUM(never_comm), SUM(non_comm) FROM meter_comm_area').fetchone()
    log(f'meter_comm_area: {n[0]} areas, total MI {n[1]:,}, never-comm {n[2]:,}, non-comm {n[3]:,} '
        f'({time.time() - t:.0f} s)')
    tenders = [r[0] for r in cur.execute('SELECT DISTINCT tender_no FROM wfm_meter_installation').fetchall()]
    cn.close()
    sats()

    async def days():
        from app.db.session import SessionLocal, engine
        from app.management.installations.service import rebuild_installer_days
        async with SessionLocal() as db:
            for tn in tenders:
                t0 = time.time()
                await rebuild_installer_days(db, tn)
                log(f'  installer-days rebuilt for TN-{tn} ({time.time() - t0:.0f} s)')
        await engine.dispose()
    asyncio.run(days())


def main():
    p = argparse.ArgumentParser()
    p.add_argument('step', choices=['all', 'schema', 'wfm', 'hes', 'mdm', 'stock', 'material', 'derive', 'kpis',
                                    'loads', 'sats'])
    p.add_argument('--root', default=r'C:\Users\ey.tech\OneDrive - Genus Power Infrastructures Ltd\Rajasthan Projects Data')
    p.add_argument('--workers', type=int, default=4)
    a = p.parse_args()
    t = time.time()
    steps = ['schema', 'hes', 'mdm', 'stock', 'material', 'wfm', 'derive', 'kpis'] if a.step == 'all' else [a.step]
    for s in steps:
        log(f'== {s}')
        if s == 'schema':
            schema()
        elif s == 'wfm':
            schema()
            load_wfm(a.root, a.workers)
        elif s == 'hes':
            load_hes(a.root, a.workers)
        elif s == 'mdm':
            load_mdm(a.root, a.workers)
        elif s == 'stock':
            load_stock(a.root)
        elif s == 'material':
            schema()
            load_material(a.root)
        elif s == 'derive':
            derive()
        elif s == 'sats':
            schema()
            sats()
        elif s == 'loads':
            schema()
            backfill_loads()
        elif s == 'kpis':
            import asyncio
            from app.management.installations.meter_kpis import compute_meter_kpis
            from app.db.session import engine

            async def run():
                print(await compute_meter_kpis())
                await engine.dispose()
            asyncio.run(run())
    log(f'done in {(time.time() - t) / 60:.1f} min')


if __name__ == '__main__':
    main()
