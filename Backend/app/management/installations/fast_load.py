"""Fast WFM installation loader: stream a .csv / .xlsx, stage it in big batches, and save it with set-based SQL.

Why it is fast (the old loader did a round trip per 1,000 rows and rebuilt the project after every file):
  * one reader thread parses rows into tuples while the main thread writes the previous batch (bounded memory);
  * each batch (BATCH_ROWS) goes into the staging table `wfm_mi_stage` with pyodbc `fast_executemany`;
  * duplicates (a Response ID repeated in the file, or already saved for this category) are found with two UPDATEs and
    are NEVER inserted; everything else is saved with one INSERT ... SELECT, ids are time ordered so the clustered
    index only appends;
  * rows that are not saved (duplicate, no Response ID) and rows saved but not valid are written to
    `bulk_upload_error`, so the page can show the reason and offer them as a download;
  * progress, totals and the cancel check are one small statement per batch.
Nothing is replaced or deleted: a Response ID that is already stored is skipped as a duplicate.
"""
import csv
import os
import queue
import random
import re
import threading
import time
from datetime import datetime, timezone
from functools import lru_cache

import pyodbc

from app.core.config import settings
from app.management.installations.service import (CHECK_VALUES, INACTIVE_VALUES, INSTALLER_RE, cell, norm, parse_dt)

BATCH_ROWS = 20000
csv.field_size_limit(50_000_000)

STAGE_COLS = ['category', 'response_id', 'tender_no', 'project_code', 'installed_at', 'work_date', 'discom', 'zone_code',
              'zone_name', 'circle_code', 'circle_name', 'division_code', 'division_name', 'subdivision_code',
              'subdivision_name', 'installer_id', 'installer_name', 'created_by', 'agency_name', 'install_type',
              'new_meter_serial', 'l1_status', 'l2_status', 'is_check_meter', 'is_active', 'meter_no', 'is_valid',
              'invalid_reason']
# (sql type, size) per bound column: job_id, row_no, id, then STAGE_COLS
_V = pyodbc.SQL_WVARCHAR
INPUT_SIZES = ([(_V, 36, 0), (pyodbc.SQL_INTEGER, 0, 0), (_V, 36, 0)] + [
    (_V, 10, 0), (_V, 60, 0), (_V, 20, 0), (_V, 20, 0), (pyodbc.SQL_TYPE_TIMESTAMP, 23, 3), (pyodbc.SQL_TYPE_DATE, 10, 0),
    (_V, 100, 0), (_V, 40, 0), (_V, 150, 0), (_V, 40, 0), (_V, 150, 0), (_V, 40, 0), (_V, 150, 0), (_V, 40, 0), (_V, 150, 0),
    (_V, 40, 0), (_V, 150, 0), (_V, 200, 0), (_V, 150, 0), (_V, 60, 0), (_V, 60, 0), (_V, 30, 0), (_V, 30, 0),
    (pyodbc.SQL_BIT, 1, 0), (pyodbc.SQL_BIT, 1, 0), (_V, 60, 0), (pyodbc.SQL_BIT, 1, 0), (_V, 120, 0)])

DDL = [
    """IF OBJECT_ID('wfm_mi_stage') IS NULL CREATE TABLE wfm_mi_stage (
        job_id varchar(36) NOT NULL, row_no int NOT NULL, dup bit NOT NULL DEFAULT 0, id varchar(36) NOT NULL,
        category varchar(10), response_id varchar(60), tender_no varchar(20), project_code varchar(20),
        installed_at datetime, work_date date, discom varchar(100), zone_code varchar(40), zone_name varchar(150),
        circle_code varchar(40), circle_name varchar(150), division_code varchar(40), division_name varchar(150),
        subdivision_code varchar(40), subdivision_name varchar(150), installer_id varchar(40), installer_name varchar(150),
        created_by varchar(200), agency_name varchar(150), install_type varchar(60), new_meter_serial varchar(60),
        l1_status varchar(30), l2_status varchar(30), is_check_meter bit, is_active bit NULL, meter_no varchar(60),
        is_valid bit, invalid_reason varchar(120),
        CONSTRAINT pk_wfm_mi_stage PRIMARY KEY (job_id, row_no))""",
    """IF OBJECT_ID('bulk_upload_error') IS NULL CREATE TABLE bulk_upload_error (
        job_id varchar(36) NOT NULL, row_no int NOT NULL, response_id varchar(60) NULL, reason varchar(120) NULL,
        info varchar(400) NULL, CONSTRAINT pk_bulk_upload_error PRIMARY KEY (job_id, row_no))""",
    """IF OBJECT_ID('wfm_dirty_tender') IS NULL CREATE TABLE wfm_dirty_tender (
        tender_no varchar(20) NOT NULL PRIMARY KEY, first_date date NULL, last_date date NULL,
        marked_at datetimeoffset NOT NULL DEFAULT SYSDATETIMEOFFSET())""",
]


def connect() -> pyodbc.Connection:
    return pyodbc.connect(settings.odbc_connect, autocommit=False)


def ensure_tables(conn: pyodbc.Connection) -> None:
    cur = conn.cursor()
    for stmt in DDL:
        cur.execute(stmt)
    conn.commit()


_id_lock = threading.Lock()
_id_ctr = [0]


def seq_id(job_tag: int) -> str:
    """A 36-character id that sorts in time order (the clustered key only ever appends)."""
    with _id_lock:
        _id_ctr[0] += 1
        c = _id_ctr[0]
    sec = int(time.time())
    return f'{sec:08x}-{job_tag:04x}-{(c >> 32) & 0xffff:04x}-{(c >> 16) & 0xffff:04x}-{c & 0xffff:012x}'


@lru_cache(maxsize=200000)
def _dt(s: str):
    d = parse_dt(s)
    return d if d is None or d.year >= 2015 else None   # blank dates arrive as 1970-01-01


def rows_of(path: str):
    """Rows of a .csv / .xlsx as lists of text; the file is never loaded whole."""
    if path.lower().endswith('.xlsx'):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for r in wb.worksheets[0].iter_rows(values_only=True):
                if r is None or all(v in (None, '') for v in r):
                    continue
                yield [cell(v) for v in r]
        finally:
            wb.close()
    else:
        with open(path, encoding='utf-8-sig', errors='replace', newline='', buffering=1 << 20) as fh:
            yield from csv.reader(fh)


def _split_installer(created_by: str):
    s = (created_by or '').strip()
    m = INSTALLER_RE.search(s)
    if not m:
        return None, s or None
    return m.group(1), s[:m.start()].strip(' -') or None


def _cut(v, n):
    v = (v or '').strip()
    return v[:n] or None


def make_parser(header: list[str], category: str, fallback_project: str | None, file_name: str, job_id: str, tag: int):
    col = {}
    for i, h in enumerate(header):
        col.setdefault(norm(h), i)
    if 'response id' not in col:
        raise ValueError('This file has no "Response ID" column. Upload the WFM DT, HTCT, LTCT or WC installation export.')

    def ix(*names):
        return [col[norm(n)] for n in names if norm(n) in col]

    I = {k: ix(*v) for k, v in {
        'rid': ('Response ID',), 'at': ('Installation Date & Time',), 'created': ('Created By', 'Installer ID'),
        'l1': ('L1 Approval Status',), 'l2': ('L2 Approval Status',), 'tender': ('Tender No',),
        'check1': ('Is OLD Meter as Check Meter?',), 'check2': ('Meter Category',), 'active': ('Is Active',),
        'serial': ('New Meter Serial No', 'Scan New Meter Serial No'), 'discom': ('Discom Name',),
        'zc': ('Zone Code',), 'zn': ('Zone Name',), 'cc': ('Circle Code',), 'cn': ('Circle Name',),
        'dc': ('Division Code',), 'dn': ('Division Name',), 'sc': ('Sub-Division Code', 'Subdivision Code'),
        'sn': ('Sub-Division Name', 'Subdivision Name'), 'agency': ('Agency Name',), 'itype': ('Meter Installation Type',),
    }.items()}

    def g(r, key):
        n = len(r)
        for i in I[key]:
            if i < n:
                v = r[i]
                if v not in (None, ''):
                    return str(v)
        return ''

    fb_tender = fallback_project.split('-')[-1] if fallback_project else ''
    fname = file_name[:255]

    def parse(r, row_no):
        """-> (stage tuple, None) or (None, (reason, info)) for a row that cannot be stored at all."""
        rid = g(r, 'rid').strip()
        if not rid:
            return None, ('No Response ID', '')
        at = _dt(g(r, 'at').strip())
        created = g(r, 'created')
        inst_id, inst_name = _split_installer(created)
        l1, l2 = _cut(g(r, 'l1'), 30), _cut(g(r, 'l2'), 30)
        tender = g(r, 'tender').strip()
        if tender.endswith('.0'):
            tender = tender[:-2]
        if not tender and fb_tender:
            tender = fb_tender
        tender = tender[:20]
        check = norm(g(r, 'check1')) in CHECK_VALUES or norm(g(r, 'check2')) in CHECK_VALUES
        active_txt = norm(g(r, 'active'))
        active = None if not active_txt else (0 if active_txt in INACTIVE_VALUES else 1)
        serial = g(r, 'serial').strip().upper()
        reason = None
        if not tender:
            reason = 'No Tender No'
        elif active == 0:
            reason = 'Not active (Is Active = 0)'
        elif at is None:
            reason = 'No installation date'
        elif not inst_id:
            reason = 'No installer ID in Created By'
        elif (l1 or '').lower() == 'rejected':
            reason = 'Rejected at L1'
        elif (l2 or '').lower() == 'rejected':
            reason = 'Rejected at L2'
        return (job_id, row_no, seq_id(tag), category, rid[:60], tender or '?',
                f'TN-{tender}' if tender else (fallback_project or 'UNKNOWN'), at, at.date() if at else None,
                _cut(g(r, 'discom'), 100), _cut(g(r, 'zc'), 40), _cut(g(r, 'zn'), 150), _cut(g(r, 'cc'), 40),
                _cut(g(r, 'cn'), 150), _cut(g(r, 'dc'), 40), _cut(g(r, 'dn'), 150), _cut(g(r, 'sc'), 40),
                _cut(g(r, 'sn'), 150), inst_id, (inst_name or '')[:150] or None, _cut(created, 200),
                _cut(g(r, 'agency'), 150), _cut(g(r, 'itype'), 60), _cut(g(r, 'serial'), 60), l1, l2,
                1 if check else 0, active, serial[:60] or None, 0 if reason else 1, reason), None

    return parse


STAGE_INS = ('INSERT INTO #wfm_mi_stage (job_id,row_no,id,' + ','.join(STAGE_COLS) + ') VALUES ('
             + ','.join(['?'] * (3 + len(STAGE_COLS))) + ')')
DUP_IN_FILE = """WITH d AS (SELECT dup, ROW_NUMBER() OVER (PARTITION BY response_id ORDER BY row_no) rn
                  FROM #wfm_mi_stage WHERE job_id = ?) UPDATE d SET dup = 1 WHERE rn > 1"""
DUP_STORED = """UPDATE s SET dup = 1 FROM #wfm_mi_stage s WHERE s.job_id = ? AND s.dup = 0 AND EXISTS (
                  SELECT 1 FROM wfm_meter_installation m WHERE m.category = s.category AND m.response_id = s.response_id)"""
STATS = """SELECT dup, is_valid, invalid_reason, COUNT(*), MIN(work_date), MAX(work_date), MIN(project_code)
           FROM #wfm_mi_stage WHERE job_id = ? GROUP BY dup, is_valid, invalid_reason"""
ERR_INS = """INSERT INTO bulk_upload_error (job_id,row_no,response_id,reason,info)
             SELECT job_id, row_no, response_id, CASE WHEN dup = 1 THEN 'Duplicate Response ID' ELSE invalid_reason END,
                    LEFT(CONCAT('TN-', tender_no, ' | installer ', installer_id, ' | ', CONVERT(varchar(10), work_date, 105),
                                ' | ', circle_name), 400)
             FROM #wfm_mi_stage WHERE job_id = ? AND (dup = 1 OR is_valid = 0)"""
MAIN_INS = ('INSERT INTO wfm_meter_installation (id,' + ','.join(STAGE_COLS)
            + ',source_file,batch_id,created_at,updated_at) SELECT s.id,' + ','.join('s.' + c for c in STAGE_COLS)
            + ',?,?,SYSDATETIMEOFFSET(),SYSDATETIMEOFFSET() FROM #wfm_mi_stage s WHERE s.job_id = ? AND s.dup = 0')


def load_wfm(path: str, category: str, job_id: str, actor: str, file_name: str | None = None, scope: dict | None = None,
             fallback_project: str | None = None, progress=None, should_cancel=None, batch_rows: int = BATCH_ROWS) -> dict:
    """Load one file. Returns {'rows','valid','invalid':{reason:n},'skipped':{reason:n},'projects','tenders',
    'first_date','last_date','cancelled'}. progress(stats) is called after every batch; should_cancel() -> bool."""
    scope = scope or {}
    tenders_ok = {t.lstrip('0') for t in scope['tenders']} if scope.get('tenders') is not None else None
    area = [(f, scope.get(f)) for f in ('circle', 'division', 'subdivision') if scope.get(f)]
    if tenders_ok is not None and len(tenders_ok) == 1 and not fallback_project:
        fallback_project = f'TN-{next(iter(scope["tenders"]))}'
    file_name = file_name or os.path.basename(path)
    tag = int(job_id.replace('-', '')[:4], 16) if job_id else 0
    conn = connect()
    ensure_tables(conn)
    cur = conn.cursor()
    cur.execute('SELECT * INTO #wfm_mi_stage FROM wfm_mi_stage WHERE 1 = 0')   # per-connection temp table: no durable logging
    cur.execute('ALTER TABLE #wfm_mi_stage ADD DEFAULT 0 FOR dup')
    cur.fast_executemany = True
    cur.execute("IF NOT EXISTS (SELECT 1 FROM wfm_install_batch WHERE id = ?) INSERT INTO wfm_install_batch "
                "(id,project_code,category,file_name,total_rows,valid_rows,invalid_rows,imported_by,created_at,updated_at) "
                "VALUES (?,?,?,?,0,0,0,?,SYSDATETIMEOFFSET(),SYSDATETIMEOFFSET())",
                job_id, job_id, fallback_project or '?', category, file_name[:255], actor[:100])
    conn.commit()

    q: queue.Queue = queue.Queue(maxsize=2)
    stop = threading.Event()
    stats = {'rows': 0, 'valid': 0, 'invalid': {}, 'skipped': {}, 'projects': set(), 'tenders': set(),
             'first_date': None, 'last_date': None}
    total_stored_invalid = [0]

    def reader():
        try:
            it = rows_of(path)
            header = next(it, None)
            if header is None:
                raise ValueError('The file is empty.')
            parse = make_parser([cell(h).strip() for h in header], category, fallback_project, file_name, job_id, tag)
            batch, errs, skipped, rows, projects, tenders = [], [], {}, 0, set(), set()
            row_no = 0
            for r in it:
                if stop.is_set():
                    return
                row_no += 1
                rows += 1
                row, bad = parse(r, row_no)
                if row is None:
                    errs.append((job_id, row_no, None, bad[0], bad[1]))
                    continue
                if tenders_ok is not None and row[5].lstrip('0') not in tenders_ok:
                    k = f'Other project (TN-{row[5]})'
                    skipped[k] = skipped.get(k, 0) + 1
                    continue
                if area:
                    names = {'circle': (row[12], row[13]), 'division': (row[14], row[15]), 'subdivision': (row[16], row[17])}
                    miss = next(((f, names[f][1] or names[f][0]) for f, code in area if (names[f][0] or '') != code), None)
                    if miss:
                        k = f'Other {miss[0]} ({miss[1] or "blank"})'
                        skipped[k] = skipped.get(k, 0) + 1
                        continue
                projects.add(row[6])
                tenders.add(row[5])
                batch.append(row)
                if len(batch) >= batch_rows:
                    q.put((batch, errs, skipped, rows, projects, tenders))
                    batch, errs, skipped, rows, projects, tenders = [], [], {}, 0, set(), set()
            q.put((batch, errs, skipped, rows, projects, tenders))
            q.put(None)
        except Exception as exc:  # noqa: BLE001 - handed to the main thread
            q.put(exc)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    cancelled = False
    try:
        while True:
            item = q.get()
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            batch, errs, skipped, rows, projects, tenders = item
            if should_cancel and should_cancel():
                cancelled = True
                stop.set()
                break
            snap = (stats["rows"], stats["valid"], dict(stats["invalid"]), dict(stats["skipped"]), set(stats["projects"]),
                    set(stats["tenders"]), stats["first_date"], stats["last_date"])
            for attempt in range(8):   # parallel loads can deadlock on the shared indexes: redo the batch
                try:
                    stats['rows'] += rows
                    stats['projects'] |= projects
                    stats['tenders'] |= tenders
                    for k, n in skipped.items():
                        stats['skipped'][k] = stats['skipped'].get(k, 0) + n
                    for e in errs:
                        stats['invalid'][e[3]] = stats['invalid'].get(e[3], 0) + 1
                    if errs:
                        cur.setinputsizes([(_V, 36, 0), (pyodbc.SQL_INTEGER, 0, 0), (_V, 60, 0), (_V, 120, 0), (_V, 400, 0)])
                        cur.executemany("INSERT INTO bulk_upload_error (job_id,row_no,response_id,reason,info) VALUES (?,?,?,?,?)", errs)
                        cur.setinputsizes(None)
                    if batch:
                        _t0 = time.time()
                        cur.setinputsizes(INPUT_SIZES)
                        cur.executemany(STAGE_INS, batch)
                        cur.setinputsizes(None)
                        _t1 = time.time()
                        cur.execute(DUP_IN_FILE, job_id)
                        cur.execute(DUP_STORED, job_id)
                        _t2 = time.time()
                        for dup, valid, reason, n, lo, hi, _proj in cur.execute(STATS, job_id).fetchall():
                            if dup:
                                stats['invalid']['Duplicate Response ID'] = stats['invalid'].get('Duplicate Response ID', 0) + n
                            elif valid:
                                stats['valid'] += n
                                if lo and (stats['first_date'] is None or lo < stats['first_date']):
                                    stats['first_date'] = lo
                                if hi and (stats['last_date'] is None or hi > stats['last_date']):
                                    stats['last_date'] = hi
                            else:
                                stats['invalid'][reason] = stats['invalid'].get(reason, 0) + n
                        cur.execute(ERR_INS, job_id)
                        _t3 = time.time()
                        cur.execute(MAIN_INS, file_name[:255], job_id, job_id)
                        if os.environ.get('FASTLOAD_DEBUG'):
                            print('stage %.1f dup %.1f err+stats %.1f main %.1f' % (_t1 - _t0, _t2 - _t1, _t3 - _t2, time.time() - _t3), flush=True)
                        cur.execute('DELETE FROM #wfm_mi_stage WHERE job_id = ?', job_id)
                    if progress:
                        progress(cur, stats)
                    conn.commit()
                    break
                except pyodbc.Error as exc:
                    if attempt == 7 or not any(c in str(exc) for c in ("1205", "2627", "2601")):
                        raise
                    conn.rollback()
                    time.sleep(0.5 + attempt * random.random())
                    (stats["rows"], stats["valid"], stats["invalid"], stats["skipped"], stats["projects"],
                     stats["tenders"], stats["first_date"], stats["last_date"]) = (snap[0], snap[1], dict(snap[2]), dict(snap[3]), set(snap[4]), set(snap[5]), snap[6], snap[7])
        if cancelled:
            cur.execute('DELETE FROM wfm_meter_installation WHERE batch_id = ?', job_id)
            cur.execute('DELETE FROM bulk_upload_error WHERE job_id = ?', job_id)
            cur.execute('DELETE FROM wfm_install_batch WHERE id = ?', job_id)
        else:
            skipped_n = sum(stats['skipped'].values())
            cur.execute("UPDATE wfm_install_batch SET project_code=?, total_rows=?, valid_rows=?, invalid_rows=?, first_date=?, "
                        "last_date=?, updated_at=SYSDATETIMEOFFSET() WHERE id=?",
                        (', '.join(sorted(stats['projects']))[:20] or (fallback_project or '?')), stats['rows'],
                        stats['valid'], stats['rows'] - stats['valid'] - skipped_n, stats['first_date'], stats['last_date'], job_id)
        cur.execute('DELETE FROM #wfm_mi_stage WHERE job_id = ?', job_id)
        conn.commit()
    except Exception:
        stop.set()
        try:
            conn.rollback()
            cur.execute('DELETE FROM #wfm_mi_stage WHERE job_id = ?', job_id)
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        stop.set()
        try:
            while not q.empty():
                q.get_nowait()
        except queue.Empty:
            pass
        conn.close()
    return {'rows': stats['rows'], 'valid': stats['valid'], 'invalid': dict(stats['invalid']),
            'skipped': dict(stats['skipped']), 'projects': sorted(stats['projects']), 'tenders': sorted(stats['tenders']),
            'first_date': stats['first_date'], 'last_date': stats['last_date'], 'cancelled': cancelled}



_ready = False


def ensure_once() -> None:
    """Create the helper tables once per process (idempotent)."""
    global _ready
    if not _ready:
        conn = connect()
        try:
            ensure_tables(conn)
        finally:
            conn.close()
        _ready = True


def mark_dirty(conn: pyodbc.Connection, tenders, first, last) -> None:
    """Remember tenders whose installer-day summary / KPIs must be rebuilt (done once by the queue worker)."""
    cur = conn.cursor()
    for t in tenders:
        cur.execute("UPDATE wfm_dirty_tender SET first_date = CASE WHEN first_date IS NULL OR ? < first_date THEN ? ELSE first_date END,"
                    " last_date = CASE WHEN last_date IS NULL OR ? > last_date THEN ? ELSE last_date END WHERE tender_no = ?",
                    first, first, last, last, t)
        if cur.rowcount == 0:
            cur.execute("INSERT INTO wfm_dirty_tender (tender_no, first_date, last_date) VALUES (?,?,?)", t, first, last)
    conn.commit()


SUCCESS_COLS = ['response_id', 'project_code', 'tender_no', 'installed_at', 'work_date', 'circle_name', 'division_name',
                'subdivision_name', 'installer_id', 'installer_name', 'new_meter_serial', 'meter_no', 'install_type',
                'agency_name', 'l1_status', 'l2_status']


def stream_csv(sql: str, param: str, header: list[str]):
    """Yield CSV text for a query, 5,000 rows at a time (never the whole result in memory)."""
    import io
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(sql, *(param if isinstance(param, tuple) else (param,)))
        buf = io.StringIO()
        csv.writer(buf).writerow(header)
        yield '\ufeff' + buf.getvalue()
        while True:
            rows = cur.fetchmany(5000)
            if not rows:
                break
            buf = io.StringIO()
            csv.writer(buf).writerows([['' if v is None else v for v in r] for r in rows])
            yield buf.getvalue()
    finally:
        conn.close()


def stream_success(job_id: str):
    return stream_csv('SELECT ' + ','.join(SUCCESS_COLS) + ' FROM wfm_meter_installation WHERE batch_id = ? ORDER BY response_id',
                      job_id, SUCCESS_COLS)


def stream_errors(job_id: str):
    return stream_csv('SELECT row_no, response_id, reason, info FROM bulk_upload_error WHERE job_id = ? ORDER BY row_no',
                      job_id, ['Row in file', 'Response ID', 'Reason', 'Details'])


def purge_batch(job_id: str) -> set:
    """Delete everything a job saved (in 50,000-row steps); returns the tenders it touched."""
    conn = connect()
    try:
        cur = conn.cursor()
        tenders = {r[0] for r in cur.execute('SELECT DISTINCT tender_no FROM wfm_meter_installation WHERE batch_id = ?', job_id)}
        while True:
            cur.execute('DELETE TOP (50000) FROM wfm_meter_installation WHERE batch_id = ?', job_id)
            n = cur.rowcount
            conn.commit()
            if n < 50000:
                break
        cur.execute('DELETE FROM wfm_install_batch WHERE id = ?', job_id)
        cur.execute('DELETE FROM bulk_upload_error WHERE job_id = ?', job_id)
        conn.commit()
        if tenders:
            mark_dirty(conn, tenders, None, None)
        return tenders
    finally:
        conn.close()
