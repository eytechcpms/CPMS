"""Bulk-load every "WC Consumer Installation" CSV found under a folder into the database the Backend .env (or the
MSSQL_* environment variables) points to - with the same fast, duplicate-safe loader as the Upload screen.

    cd Backend
    python scripts/load_wfm_folder.py --root "<folder>" [--workers 3] [--category WC] [--dry-run]

* Skips *_split folders (parts of files that already exist whole), "Smart NIC" files, zips and ".1/.2" copies.
* A Response ID that is already stored is never inserted twice (skipped and listed as an error row).
* Every file gets an entry on the Installation Data > Uploads screen (Saved records / Error records downloads work).
* Re-running skips files that are already DONE (same name and size), so it can be stopped and resumed.
* The installer-day summary and KPIs are rebuilt once at the end.
"""
import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NAME_RE = re.compile(r'WC[ _]Consumer[ _]Installation', re.I)


def find_files(root: str, category: str):
    out = []
    if os.name == 'nt' and not root.startswith('\\\\?\\'):
        root = '\\\\?\\' + os.path.abspath(root)   # paths longer than 260 characters
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.lower().endswith('_split')]
        for f in fn:
            low = f.lower()
            if not low.endswith('.csv') or 'smart nic' in low:
                continue
            if category == 'WC' and NAME_RE.search(os.path.relpath(os.path.join(dp, f), root)):
                out.append(os.path.join(dp, f))
    return sorted(set(out))


def work(args):
    path, category, actor = args
    from app.management.installations import fast_load as fl
    from app.management.installations.uploads import dumps_capped
    name, size = os.path.basename(path), os.path.getsize(path)
    conn = fl.connect()
    cur = conn.cursor()
    done = cur.execute("SELECT 1 FROM bulk_upload_job WHERE kind='WFM' AND category=? AND file_name=? AND size_bytes=? AND status='DONE'",
                       category, name[:255], size).fetchone()
    if done:
        conn.close()
        return name, 'skipped (already loaded)', None
    job = str(uuid.uuid4())
    cur.execute("INSERT INTO bulk_upload_job (id,kind,category,file_name,size_bytes,chunk_size,total_chunks,chunks,status,rows_read,"
                "rows_valid,rows_invalid,uploaded_by,started_at,message,created_at,updated_at) VALUES (?, 'WFM', ?, ?, ?, 1, 1, '1', "
                "'PROCESSING', 0,0,0, ?, SYSDATETIMEOFFSET(), 'Loading…', SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET())",
                job, category, name[:255], size, actor)
    conn.commit()
    t = time.time()

    def progress(c, st):
        c.execute("UPDATE bulk_upload_job SET rows_read=?, rows_valid=?, rows_invalid=?, invalid_summary=?, message=?, "
                  "updated_at=SYSDATETIMEOFFSET() WHERE id=?", st['rows'], st['valid'], st['rows'] - st['valid'],
                  dumps_capped(dict(st['invalid'])), f"{st['rows']:,} rows read, {st['valid']:,} saved…", job)

    try:
        fl.ensure_once()
        res = fl.load_wfm(path, category, job, actor, file_name=name, progress=progress)
        fl.mark_dirty(conn, res['tenders'], res['first_date'], res['last_date'])
        dups = res['invalid'].get('Duplicate Response ID', 0)
        other = res['rows'] - res['valid'] - dups
        msg = (f"{res['valid']:,} new installations saved for {', '.join(res['projects']) or 'no project'} ({category}). "
               + (f'{dups:,} already stored (duplicate Response ID) skipped. ' if dups else '')
               + (f'{other:,} rows not valid (see the error file). ' if other else ''))
        cur.execute("UPDATE bulk_upload_job SET status='DONE', rows_read=?, rows_valid=?, rows_invalid=?, invalid_summary=?, projects=?, "
                    "message=?, finished_at=SYSDATETIMEOFFSET(), updated_at=SYSDATETIMEOFFSET() WHERE id=?",
                    res['rows'], res['valid'], res['rows'] - res['valid'], dumps_capped(res['invalid']),
                    ', '.join(res['projects'])[:200], msg[:1000], job)
        conn.commit()
        return name, f"{res['rows']:,} rows | saved {res['valid']:,} | duplicates {dups:,} | other invalid {other:,} | {time.time() - t:.0f}s", res
    except Exception as exc:  # noqa: BLE001
        try:
            cur.execute("UPDATE bulk_upload_job SET status='FAILED', message=?, finished_at=SYSDATETIMEOFFSET(), "
                        "updated_at=SYSDATETIMEOFFSET() WHERE id=?", str(exc)[:900], job)
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        return name, f'FAILED: {exc}', None
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--category', default='WC')
    ap.add_argument('--actor', default='admin')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    files = find_files(a.root, a.category)
    print(f'{len(files)} files, {sum(os.path.getsize(f) for f in files) / 1e9:.1f} GB', flush=True)
    if a.dry_run:
        for f in files:
            print(f)
        return
    t0 = time.time()
    ok = failed = 0
    from app.management.installations import fast_load as fl
    SECONDARY = ('ix_wfm_meter_installation_tender_no', 'ix_wfm_mi_tender_date', 'ix_wfm_meter_installation_installer_id',
                 'ix_lookup_wfm_resp', 'ix_lookup_wfm_proj', 'ix_wfm_mi_installer_installed', 'ix_wfm_mi_batch')

    def alter(action):
        c = fl.connect()
        c.autocommit = True
        for ix in SECONDARY:
            c.cursor().execute(f"IF EXISTS (SELECT 1 FROM sys.indexes WHERE name='{ix}' AND object_id=OBJECT_ID('wfm_meter_installation')) "
                               f"ALTER INDEX {ix} ON wfm_meter_installation {action}")
        c.close()
    # Bulk loading is several times faster without the secondary indexes (the PK and the unique
    # (category, response_id) index that guards against duplicates stay on); they are rebuilt once at the end.
    alter('DISABLE')
    print('secondary indexes disabled for the load', flush=True)
    try:
        with Pool(a.workers) as pool:
            for name, msg, _res in pool.imap_unordered(work, [(f, a.category, a.actor) for f in files]):
                failed += msg.startswith('FAILED')
                ok += not msg.startswith('FAILED')
                print(f'[{ok + failed}/{len(files)}] {name}: {msg}', flush=True)
    finally:
        t1 = time.time()
        alter('REBUILD')
        print(f'secondary indexes rebuilt in {time.time() - t1:.0f}s', flush=True)
    print(f'loaded in {time.time() - t0:.0f}s; failed {failed}. Rebuilding installer-days and KPIs…', flush=True)
    from app.management.installations import uploads
    from app.db.session import engine

    async def rebuild():
        k = await uploads.rebuild_dirty()
        await engine.dispose()
        return k
    print('rebuilt:', json.dumps(asyncio.run(rebuild()), default=str)[:300], flush=True)


if __name__ == '__main__':
    main()
