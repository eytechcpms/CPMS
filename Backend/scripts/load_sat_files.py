"""Load the MDM SAT meter lists (polars + calamine, 3 files at a time) and the MI target / SAT plan workbook into the
database the Backend .env (or MSSQL_* environment variables) points to.

    python scripts/load_sat_files.py --mdm-root "<folder>" --plan "<file.xlsx>" [--workers 3] [--dry-run]

* MDM: one project per file (TN number from the folder / file name). The project's earlier rows are replaced and
  one row is kept per meter number (the earliest installation date), so nothing is duplicated on any re-run.
* Plan: every project-month in the file replaces what was stored for it (same code as the Upload screen).
* Each file gets an entry on Installation Data > Uploads.
"""
import argparse
import asyncio
import os
import re
import sys
import time
import uuid
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BATCH = 50_000
FIELDS = {
    'meter': ('meter id', 'sat meter', 'scan new meter serial no', 'meter no', 'meter number'),
    'date': ('installation date', 'installation'),
    'circle': ('circle', 'circle new', 'circle name'),
    'division': ('division',),
    'subdivision': ('sub division', 'subdivision', 'sub division new', 'sub division name'),
    'type': ('meter type', 'installation type', 'type'),
    'sat': ('sat no', 'sat'),
    'comm': ('communication type', 'communication mode'),
}


def tender_of(path: str) -> str | None:
    m = re.search(r'TN[-_ ]?(\d+)', path, re.I)
    return m.group(1) if m else None


def norm(s) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()


def load_one(args):
    path, tender = args
    import polars as pl
    from app.management.installations import fast_load as fl
    name = os.path.basename(path)
    t0 = time.time()
    conn = fl.connect()
    cur = conn.cursor()
    job = str(uuid.uuid4())
    cur.execute("INSERT INTO bulk_upload_job (id,kind,file_name,size_bytes,chunk_size,total_chunks,chunks,status,rows_read,rows_valid,"
                "rows_invalid,uploaded_by,scope_tender,started_at,message,created_at,updated_at) VALUES (?, 'MDM', ?, ?, 1, 1, '1', "
                "'PROCESSING', 0,0,0, 'bulk-script', ?, SYSDATETIMEOFFSET(), 'Reading rows…', SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET())",
                job, name[:255], os.path.getsize(path), tender)
    conn.commit()
    try:
        df = pl.read_excel(path, engine='calamine', infer_schema_length=0)
        n = df.height
        normed = {norm(c): c for c in df.columns}
        pos = {k: next((normed[x] for x in names if x in normed), None) for k, names in FIELDS.items()}
        if not pos['meter']:
            raise RuntimeError('No meter number column found (expected "Meter ID").')

        def col(k, maxlen):
            if not pos[k]:
                return pl.lit(None, dtype=pl.Utf8).alias(k)
            e = pl.col(pos[k]).cast(pl.Utf8).str.strip_chars()
            e = pl.when(e.is_in(['', '#N/A', 'NULL'])).then(None).otherwise(e)
            return e.str.slice(0, maxlen).alias(k)

        meter = (pl.col(pos['meter']).cast(pl.Utf8).str.strip_chars().str.to_uppercase()
                 .str.replace(r'^(\d+)\.0$', '${1}'))
        d = pl.col(pos['date']).cast(pl.Utf8).str.slice(0, 10) if pos['date'] else pl.lit(None, dtype=pl.Utf8)
        date = pl.coalesce(d.str.to_date('%Y-%m-%d', strict=False), d.str.to_date('%d-%m-%Y', strict=False),
                           d.str.to_date('%d/%m/%Y', strict=False)).alias('date')
        x = df.select(meter.alias('meter'), date, col('type', 60), col('sat', 40), col('circle', 100),
                      col('division', 100), col('subdivision', 100), col('comm', 40))
        ok = x.filter(pl.col('meter').str.contains(r'^[A-Z0-9][A-Z0-9\-/]{3,39}$'))
        junk = n - ok.height
        best = (ok.sort('date', nulls_last=True, maintain_order=True)
                  .unique(subset='meter', keep='first', maintain_order=True))
        dates = best['date'].drop_nulls()
        rd = dates.max() if dates.len() else None
        if rd is None:
            from datetime import date as _d
            rd = _d.today()
        meters, no_date = best.height, best.height - dates.len()
        # one project writes at a time (parse is parallel, the write is serialised): parallel DELETE / INSERT on the
        # same table deadlock; the lock is released at commit
        cur.execute("DECLARE @r int; EXEC @r = sp_getapplock @Resource='mdm_meter_load', @LockMode='Exclusive', "
                    "@LockOwner='Transaction', @LockTimeout=3600000; SELECT @r")
        if cur.fetchone()[0] < 0:
            raise RuntimeError('Could not get the load lock.')
        cur.execute('DELETE FROM mdm_meter WHERE tender_no = ?', tender)
        cur.fast_executemany = True
        sql = ('INSERT INTO mdm_meter (tender_no, meter_no, meter_type, sat_no, installed_on, circle, division, subdivision, '
               'comm_type, report_date, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?)')
        src = name[:200]
        for i in range(0, meters, BATCH):
            part = best.slice(i, BATCH)
            cur.executemany(sql, [(tender, r[0], r[2], r[3], r[1], r[4], r[5], r[6], r[7], rd, src) for r in part.iter_rows()])
        conn.commit()
        msg = (f'{meters:,} meters loaded for TN-{tender} (report date {rd}). {dates.len():,} with an installation date'
               + (f'; {junk:,} rows had no usable meter number' if junk else '') + '.')
        cur.execute("UPDATE bulk_upload_job SET status='DONE', rows_read=?, rows_valid=?, rows_invalid=?, projects=?, message=?, "
                    "finished_at=SYSDATETIMEOFFSET(), updated_at=SYSDATETIMEOFFSET() WHERE id=?",
                    n, meters, junk, tender, msg[:1000], job)
        conn.commit()
        print(f'TN-{tender} {name}: {n:,} rows -> {meters:,} meters in {time.time() - t0:.0f}s', flush=True)
        return {'tender': tender, 'name': name, 'rows': n, 'meters': meters, 'junk': junk, 'no_date': no_date, 'rd': rd, 'ok': True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        cur.execute("UPDATE bulk_upload_job SET status='FAILED', message=?, finished_at=SYSDATETIMEOFFSET() WHERE id=?",
                    str(exc)[:900], job)
        conn.commit()
        print(f'TN-{tender} {name}: FAILED {exc}', flush=True)
        return {'tender': tender, 'name': name, 'ok': False}
    finally:
        conn.close()


async def finish(results):
    from app.db.session import SessionLocal
    from app.management.installations import uploads
    from app.management.installations.service import rebuild_comm_area
    for r in results:
        if not r['ok']:
            continue
        async with SessionLocal() as db:
            await uploads._upsert_source_load(db, 'MDM', r['tender'], r['name'], r['rows'], r['meters'], r['junk'],
                                              r['no_date'], None, r['rd'])
            await db.commit()
            await rebuild_comm_area(db, r['tender'])
            await db.commit()
        print(f'TN-{r["tender"]} communication figures rebuilt', flush=True)


async def plan(path):
    from app.db.session import SessionLocal
    from app.management.installations import uploads
    from app.models.meter_installation import BulkUploadJob
    async with SessionLocal() as db:
        j = BulkUploadJob(kind='TARGETS', file_name=os.path.basename(path)[:255], size_bytes=os.path.getsize(path), chunk_size=1,
                          total_chunks=1, chunks='1', status='PROCESSING', rows_read=0, rows_valid=0, rows_invalid=0,
                          uploaded_by='bulk-script')
        db.add(j)
        await db.commit()
        await uploads._process_targets(db, j, path)
        j = await db.get(BulkUploadJob, j.id)
        j.status, j.finished_at = 'DONE', uploads.now()
        await db.commit()
        print('PLAN:', j.message, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdm-root')
    ap.add_argument('--plan')
    ap.add_argument('--only', help='comma separated project numbers, e.g. 34,59')
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    files = []
    if a.mdm_root:
        root = a.mdm_root
        if os.name == 'nt' and not root.startswith('\\\\?\\'):
            root = '\\\\?\\' + os.path.abspath(root)
        for dp, _, fn in os.walk(root):
            for f in fn:
                if f.lower().endswith('.xlsx') and not f.startswith('~$'):
                    p = os.path.join(dp, f)
                    files.append((p, tender_of(os.path.relpath(p, root))))
        files.sort(key=lambda x: int(x[1] or 0))
        if a.only:
            keep = set(a.only.split(','))
            files = [x for x in files if x[1] in keep]
        bad = [p for p, t in files if not t]
        if bad:
            sys.exit(f'Cannot tell the project of: {bad}')
    for p, t in files:
        print(f'MDM TN-{t} {os.path.basename(p)} ({os.path.getsize(p) / 1048576:.1f} MB)', flush=True)
    if a.dry_run:
        return
    results = []
    if files:
        with Pool(a.workers) as pool:
            results = pool.map(load_one, files, chunksize=1)
        asyncio.run(finish(results))
    if a.plan:
        asyncio.run(plan(a.plan))


if __name__ == '__main__':
    main()
