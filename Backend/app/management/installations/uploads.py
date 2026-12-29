"""Bulk upload of WFM installation exports, the meter devolution sheet, HES / MDM extracts, the installation plan, and
the inventory files (stock ledger, warehouse report, material at installers / contractors), in chunks.

Upload: the browser sends the file in 1 MB chunks (PUT .../chunks/{n}); each chunk is written straight to its place in
a file on disk, so at most one chunk is held in memory. Up to 100 MB per file (500 MB for inventory), .csv or .xlsx.
Processing: after the last chunk, a background task reads the file row by row (csv module / openpyxl read-only) and
saves BATCH_ROWS rows per database round, updating the job's progress after every batch. The file is deleted after.
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, delete, insert, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.entities import Employee, KPI, KPITarget
from app.models.kpi_data import MeterDevolution
from app.models.location import LocationMaster
from app.models.meter_installation import BulkUploadJob, InstallAreaOwner
from app.models.meter_sources import DevolutionArea, HesMeter, MdmMeter, MeterSourceLoad, ProjectPlan, WcExceptionGroup
from app.management.installations.service import (
    import_file, rebuild_installer_days, auto_assign_projects, compute_kpis, category_from_name, cell,
    iter_records, meter_key, rebuild_comm_area, norm, parse_dt,
)
from app.management.installations import inventory, plan_targets
from app.management.kpi_library.datasets import month_end

MI_PLAN_HEADER_RE = re.compile(r'([A-Za-z]{3,9})\.?\s+(\d{2,4})\s*month', re.I)
AREA_TAB_RE = re.compile(r'^TN-?\d+D$', re.I)
MI_TARGET_NOTE = 'From the MI target upload'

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

MAX_BYTES = 2048 * 1024 * 1024   # 2 GB for every kind of file
CHUNK_BYTES = 1024 * 1024
BIG_CHUNK_BYTES = 4 * 1024 * 1024   # files over 900 MB go in 4 MB chunks (the chunks column holds at most 1000)
EXTENSIONS = ('.csv', '.xlsx')
KINDS = ('WFM', 'DEVOLUTION', 'HES', 'MDM', 'PLAN', 'TARGETS', 'HINDRANCE') + inventory.KINDS


WFM_MAX_BYTES = 2048 * 1024 * 1024
WFM_CATEGORIES = ('DT', 'HTCT', 'LTCT', 'WC')


def max_bytes(kind: str) -> int:
    """Inventory snapshots run larger (the warehouse report is ~260 MB) and so do the WFM exports (the WC consumer
    export of one project is ~730 MB); everything else stays at 100 MB."""
    if kind == 'WFM':
        return WFM_MAX_BYTES
    return inventory.MAX_BYTES if kind in inventory.KINDS else MAX_BYTES
UPLOAD_DIR = Path(settings.local_storage_path) / 'bulk_uploads'
_locks: dict[str, asyncio.Lock] = {}
_tasks: set[asyncio.Task] = set()
_procs: dict[str, subprocess.Popen] = {}   # worker processes started by this server
BACKEND_DIR = Path(__file__).resolve().parents[3]
HEARTBEAT_FRESH_S = 120


def heartbeat_of(job_id: str) -> Path:
    return UPLOAD_DIR / f'{job_id}.hb'


QUEUE_LOCK = UPLOAD_DIR / 'queue.lock'   # held (and touched every 20 s) by the ONE process that works through the queue
_fallback_lock = asyncio.Lock()           # same one-at-a-time rule when files are processed inside the web server


def _fresh(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime < HEARTBEAT_FRESH_S
    except OSError:
        return False


def queue_alive() -> bool:
    return _fresh(QUEUE_LOCK)


def _worker_alive(job_id: str) -> bool:
    p = _procs.get(job_id)
    if p is not None and p.poll() is None:
        return True
    return _fresh(heartbeat_of(job_id))


def acquire_queue() -> bool:
    """Become the queue runner. Exactly one process can hold the lock; a lock nobody has touched for two minutes
    belongs to a dead runner and is taken over."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            os.close(os.open(QUEUE_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            if _fresh(QUEUE_LOCK):
                return False
            QUEUE_LOCK.unlink(missing_ok=True)
        except OSError:
            return False
    return False


def release_queue() -> None:
    QUEUE_LOCK.unlink(missing_ok=True)


async def next_queued() -> str | None:
    """The file that was completed first and is still waiting."""
    async with SessionLocal() as db:
        return await db.scalar(select(BulkUploadJob.id).where(BulkUploadJob.status == 'QUEUED')
                               .order_by(BulkUploadJob.updated_at, BulkUploadJob.created_at).limit(1))


def kick_queue() -> bool:
    """Make sure a queue runner exists (a separate OS process, so no parsing or database work can slow the web
    server down). Files are processed strictly one after another, in the order their uploads finished. False if
    the runner could not be started; the caller then falls back to tasks inside this process.
    Set UPLOAD_IN_PROCESS=1 to always process inside the web server (development)."""
    if os.environ.get('UPLOAD_IN_PROCESS') == '1':
        return False
    if queue_alive():
        return True
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        log = open(UPLOAD_DIR / 'queue.log', 'ab')
        kw = {'cwd': str(BACKEND_DIR), 'stdin': subprocess.DEVNULL, 'stdout': log, 'stderr': subprocess.STDOUT}
        if os.name == 'nt':
            kw['creationflags'] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            kw['start_new_session'] = True                   # not stopped with the web server
        _procs['queue'] = subprocess.Popen([sys.executable, '-m', 'app.management.installations.upload_worker'], **kw)
        log.close()
        return True
    except Exception:  # noqa: BLE001
        return False


async def _process_in_server(job_id: str) -> None:
    async with _fallback_lock:   # one at a time here as well
        await process(job_id)


_finished_seen: set[str] = set()


def first_seen_finished(j) -> bool:
    """True once per finished job in this web process: the worker (another process) changed the data, so this
    server's in-memory answers (dashboards, KPI-by-area, DK pages) must be dropped."""
    if j.status in ('DONE', 'FAILED') and j.id not in _finished_seen:
        _finished_seen.add(j.id)
        return True
    return False


async def mark_failed(job_id: str, message: str) -> None:
    async with SessionLocal() as db:
        j = await db.get(BulkUploadJob, job_id)
        if j and j.status in ('QUEUED', 'PROCESSING'):
            j.status, j.finished_at, j.message = 'FAILED', now(), message[:1000]
            await db.commit()
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


def now():
    return datetime.now(timezone.utc)


def file_of(job_id: str) -> Path:
    return UPLOAD_DIR / f'{job_id}.part'


def dumps_capped(d: dict, limit: int = 2000) -> str:
    """json.dumps(d), dropping the least-frequent entries if needed to fit under limit - a blind string [:limit]
    slice can cut a JSON string literal in half and leave something json.loads() can't parse back."""
    s = json.dumps(d)
    if len(s) <= limit:
        return s
    items = sorted(d.items(), key=lambda kv: kv[1], reverse=True)
    kept: dict = {}
    for k, v in items:
        trial = json.dumps({**kept, k: v})
        if len(trial) > limit - 20:
            break
        kept[k] = v
    if len(kept) < len(d):
        kept[f'(+{len(d) - len(kept)} more reasons)'] = sum(v for k, v in items[len(kept):])
    return json.dumps(kept)[:limit]


def _load_invalid(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        return {'(unreadable - see job message)': 1}


def out(j: BulkUploadJob) -> dict:
    received = j.chunks.count('1')
    return {'id': j.id, 'kind': j.kind, 'category': j.category, 'year': j.year, 'file_name': j.file_name,
            'size_bytes': j.size_bytes, 'chunk_size': j.chunk_size, 'total_chunks': j.total_chunks,
            'received_chunks': received, 'missing_chunks': [i for i, c in enumerate(j.chunks) if c != '1'][:50],
            'status': j.status, 'rows_read': j.rows_read, 'rows_valid': j.rows_valid, 'rows_invalid': j.rows_invalid,
            'invalid': _load_invalid(j.invalid_summary), 'projects': j.projects,
            'message': j.message, 'uploaded_by': j.uploaded_by,
            'scope_tender': j.scope_tender, 'scope_circle': j.scope_circle, 'scope': scope_label(j),
            'created_at': j.created_at.isoformat() if j.created_at else None,
            'started_at': j.started_at.isoformat() if j.started_at else None,
            'finished_at': j.finished_at.isoformat() if j.finished_at else None}


async def cleanup(db: AsyncSession):
    """Abandoned uploads (no chunk for 24 hours) are cancelled and their partial files removed. A queued / processing
    job that is not running in this server process (it stopped when the server restarted) is marked failed once it
    has made no progress for 10 minutes - an inventory load writes its table in one transaction, so nothing of it
    was kept."""
    cutoff = now() - timedelta(hours=24)
    for j in (await db.scalars(select(BulkUploadJob).where(BulkUploadJob.status == 'UPLOADING',
                                                           BulkUploadJob.updated_at < cutoff))).all():
        j.status, j.message = 'CANCELLED', 'Upload not finished within 24 hours'
        file_of(j.id).unlink(missing_ok=True)
    running = {t.get_name().removeprefix('upload:') for t in _tasks if not t.done()}
    running |= {jid for jid in list(_procs) if jid != 'queue' and _worker_alive(jid)}
    runner_up = queue_alive()   # a waiting file is not stalled while the queue runner is alive
    stale = now() - timedelta(minutes=10)
    for j in (await db.scalars(select(BulkUploadJob).where(BulkUploadJob.status.in_(('QUEUED', 'PROCESSING')),
                                                           BulkUploadJob.updated_at < stale))).all():
        if j.id in running or runner_up or _worker_alive(j.id):
            continue
        j.status, j.finished_at = 'FAILED', now()
        j.message = ('Stopped when the server restarted. '
                     + ('The previous data is unchanged; ' if j.kind in inventory.KINDS else '')
                     + 'upload the file again.')
        for p in (file_of(j.id), Path(str(file_of(j.id)) + '.xlsx')):
            p.unlink(missing_ok=True)
    await db.commit()


async def check_scope(db: AsyncSession, sc: dict) -> list[dict]:
    """The chosen state > project > circle > division > sub-division must exist in the Location Master and each must
    sit under the one above it. A level may be chosen only when the one above it is."""
    from app.models.location import LocationMaster, ProjectMaster
    order = [('state_code', 'state'), ('tender_no', 'project'), ('circle_code', 'circle'),
             ('division_code', 'division'), ('subdivision_code', 'sub-division')]
    for i, (k, label) in enumerate(order[2:], 2):  # project may be chosen without a state
        if sc[k] and not sc[order[i - 1][0]]:
            return [{'field': k, 'message': f'Choose the {order[i - 1][1]} before the {label}.'}]
    if sc['state_code'] and not sc['tender_no']:
        if not await db.scalar(select(ProjectMaster.id).where(ProjectMaster.state_code == sc['state_code'],
                                                              ProjectMaster.is_active == True).limit(1)):  # noqa: E712
            return [{'field': 'state_code', 'message': 'That state has no projects in the Location Master.'}]
    if not sc['tender_no']:
        return []
    pm = await db.scalar(select(ProjectMaster).where(ProjectMaster.tender_no == sc['tender_no'],
                                                     ProjectMaster.is_active == True))  # noqa: E712
    if pm is None:
        return [{'field': 'tender_no', 'message': 'That project is not in the Location Master.'}]
    if sc['state_code'] and pm.state_code != sc['state_code']:
        return [{'field': 'tender_no', 'message': f'{pm.code} is not in the chosen state.'}]
    q = select(LocationMaster.id).where(LocationMaster.tender_no == sc['tender_no'], LocationMaster.is_active == True)  # noqa: E712
    for k, col in (('circle_code', LocationMaster.circle_code), ('division_code', LocationMaster.division_code),
                   ('subdivision_code', LocationMaster.subdivision_code)):
        if not sc[k]:
            break
        q = q.where(col == sc[k])
        if not await db.scalar(q.limit(1)):
            label = dict(order)[k]
            return [{'field': k, 'message': f'That {label} is not under the chosen '
                                            f'{order[[o[0] for o in order].index(k) - 1][1]}.'}]
    return []


async def scope_of(db: AsyncSession, j: BulkUploadJob) -> dict:
    """The import scope of a job: allowed Tender Nos (one project, a state's projects, or None = any)."""
    from app.models.location import ProjectMaster
    tenders = None
    if j.scope_tender:
        tenders = {j.scope_tender}
    elif j.scope_state:
        tenders = set((await db.scalars(select(ProjectMaster.tender_no).where(
            ProjectMaster.state_code == j.scope_state, ProjectMaster.is_active == True))).all())  # noqa: E712
    return {'tenders': tenders, 'state': j.scope_state, 'circle': j.scope_circle, 'division': j.scope_division,
            'subdivision': j.scope_subdivision}


def scope_label(j: BulkUploadJob) -> str | None:
    parts = [p for p in (j.scope_state and f'state {j.scope_state}', j.scope_tender and f'TN-{j.scope_tender}',
                         j.scope_circle and f'circle {j.scope_circle}', j.scope_division and f'division {j.scope_division}',
                         j.scope_subdivision and f'sub-division {j.scope_subdivision}') if p]
    return ' · '.join(parts) or None


async def create(db: AsyncSession, body: dict, actor: str) -> dict:
    await cleanup(db)
    name = os.path.basename(str(body.get('file_name') or '')).strip()
    kind = str(body.get('kind') or 'WFM').upper()
    size = int(body.get('size') or 0)
    errors = []
    if kind in ('MDM', 'TARGETS'):
        if not name.lower().endswith('.xlsx'):
            errors.append({'field': 'file', 'message': 'Upload a .xlsx file.'})
    elif not name.lower().endswith(EXTENSIONS):
        errors.append({'field': 'file', 'message': 'Upload a .csv or .xlsx file.'})
    if size <= 0:
        errors.append({'field': 'file', 'message': 'The file is empty.'})
    elif size > max_bytes(kind):
        errors.append({'field': 'file', 'message': f'The file is {size / 1048576:.1f} MB; the limit is '
                                                   f'{max_bytes(kind) // 1048576} MB.'})
    if kind not in KINDS:
        errors.append({'field': 'kind', 'message': 'Choose what the file is (installations, devolution, HES, MDM, '
                                                   'plan, MI target & SAT plan, stock ledger or a material report).'})
    if kind in inventory.KINDS:
        busy = await db.scalar(select(BulkUploadJob.id).where(BulkUploadJob.kind.in_(inventory.KINDS),
                                                              BulkUploadJob.status.in_(('QUEUED', 'PROCESSING'))).limit(1))
        if busy:
            errors.append({'field': 'kind', 'message': 'Another stock / material file is being processed; wait for it '
                                                       'to finish (each one replaces a whole table).'})
    category = (body.get('category') or '').upper() or None
    if kind == 'WFM':
        category = category or category_from_name(name)
        if category not in WFM_CATEGORIES:
            errors.append({'field': 'category', 'message': 'Could not tell DT, HTCT, LTCT or WC from the file name; choose one.'})
    else:
        category = None
    year = body.get('year')
    if kind == 'DEVOLUTION':
        try:
            year = int(year or date.today().year)
            if not 2000 <= year <= 2100:
                raise ValueError
        except (TypeError, ValueError):
            errors.append({'field': 'year', 'message': 'Enter the year of the month headings (e.g. 2026).'})
    else:
        year = None
    if kind in ('HES', 'MDM', 'HINDRANCE'):
        sc = {'state_code': None, 'tender_no': str(body.get('tender_no') or '').strip() or (tender_from_name(name) if kind == 'HINDRANCE' else None),
              'circle_code': None, 'division_code': None, 'subdivision_code': None}
        if not sc['tender_no']:
            errors.append({'field': 'tender_no', 'message': 'Could not tell the project from the file name (for example "... Form 32.csv" or "... TN-58.csv"); choose it.' if kind == 'HINDRANCE' else 'Choose the project this file is for.'})
    else:
        sc = {k: ((str(body.get(k) or '').strip() or None) if kind == 'WFM' else None)
              for k in ('state_code', 'tender_no', 'circle_code', 'division_code', 'subdivision_code')}
    errors += await check_scope(db, sc)
    if errors:
        raise HTTPException(422, {'message': errors[0]['message'], 'errors': errors})
    chunk = CHUNK_BYTES if size <= 900 * 1024 * 1024 else BIG_CHUNK_BYTES
    total = (size + chunk - 1) // chunk
    j = BulkUploadJob(kind=kind, category=category, year=year, file_name=name[:255], size_bytes=size,
                      chunk_size=chunk, total_chunks=total, chunks='0' * total, status='UPLOADING',
                      rows_read=0, rows_valid=0, rows_invalid=0, uploaded_by=actor, scope_state=sc['state_code'],
                      scope_tender=sc['tender_no'], scope_circle=sc['circle_code'],
                      scope_division=sc['division_code'], scope_subdivision=sc['subdivision_code'])
    db.add(j)
    await db.commit()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with open(file_of(j.id), 'wb') as fh:  # sparse file of the final size; chunks are written into place
        fh.truncate(size)
    return out(j)


async def put_chunk(db: AsyncSession, job_id: str, index: int, data: bytes) -> dict:
    lock = _locks.setdefault(job_id, asyncio.Lock())
    async with lock:
        j = await db.get(BulkUploadJob, job_id)
        if not j:
            raise HTTPException(404, 'Upload not found')
        if j.status != 'UPLOADING':
            raise HTTPException(409, f'This upload is {j.status.lower()}; start a new one.')
        if not 0 <= index < j.total_chunks:
            raise HTTPException(422, f'Chunk {index} is out of range (0-{j.total_chunks - 1}).')
        expected = j.chunk_size if index < j.total_chunks - 1 else j.size_bytes - j.chunk_size * (j.total_chunks - 1)
        if len(data) != expected:
            raise HTTPException(422, f'Chunk {index} has {len(data)} bytes; expected {expected}.')
        with open(file_of(j.id), 'r+b') as fh:
            fh.seek(index * j.chunk_size)
            fh.write(data)
        j.chunks = j.chunks[:index] + '1' + j.chunks[index + 1:]
        j.updated_at = now()
        await db.commit()
        return {'index': index, 'received_chunks': j.chunks.count('1'), 'total_chunks': j.total_chunks}


async def complete(db: AsyncSession, job_id: str) -> dict:
    j = await db.get(BulkUploadJob, job_id)
    if not j:
        raise HTTPException(404, 'Upload not found')
    if j.status != 'UPLOADING':
        return out(j)
    missing = [i for i, c in enumerate(j.chunks) if c != '1']
    if missing:
        raise HTTPException(409, {'message': f'{len(missing)} chunk(s) still missing.', 'missing_chunks': missing[:50]})
    if os.path.getsize(file_of(j.id)) != j.size_bytes:
        raise HTTPException(409, 'The stored file size does not match; upload again.')
    j.status, j.message = 'QUEUED', 'Waiting in the queue (files are processed one by one)'
    await db.commit()
    if not kick_queue():
        t = asyncio.create_task(_process_in_server(j.id), name=f'upload:{j.id}')
        _tasks.add(t)
        t.add_done_callback(_tasks.discard)
    _locks.pop(job_id, None)
    return out(j)


async def cancel(db: AsyncSession, job_id: str) -> dict:
    j = await db.get(BulkUploadJob, job_id)
    if not j:
        raise HTTPException(404, 'Upload not found')
    if j.status not in ('UPLOADING', 'QUEUED', 'PROCESSING'):
        raise HTTPException(409, 'Only an unfinished, queued or running upload can be cancelled.')
    running = j.status == 'PROCESSING'
    if running and j.kind != 'WFM':
        raise HTTPException(409, 'This kind of file cannot be stopped once it is being processed.')
    j.status = 'CANCELLED'
    j.message = ('Cancelling… the rows it saved so far are being removed.' if running and j.kind == 'WFM'
                 else 'Cancelled by the user')
    if not running:
        j.finished_at = now()
    await db.commit()
    if not running:
        file_of(j.id).unlink(missing_ok=True)
    return out(j)


async def delete_job(db: AsyncSession, job_id: str, with_data: bool = False) -> dict:
    """Remove a job from the list. A running / waiting one is cancelled first. with_data also deletes the
    installations it saved (the summary tables and KPIs are then rebuilt by the queue worker)."""
    j = await db.get(BulkUploadJob, job_id)
    if not j:
        raise HTTPException(404, 'Upload not found')
    if j.status == 'PROCESSING':
        raise HTTPException(409, 'This file is being processed; cancel it first and delete it once it has stopped.')
    if j.status in ('UPLOADING', 'QUEUED'):
        file_of(j.id).unlink(missing_ok=True)
    removed = False
    if j.kind == 'WFM':
        from app.management.installations import fast_load as fl
        await asyncio.to_thread(fl.ensure_once)
        if with_data:
            await asyncio.to_thread(fl.purge_batch, job_id)
            removed = True
        else:
            def drop_errors():
                c = fl.connect()
                try:
                    c.cursor().execute('DELETE FROM bulk_upload_error WHERE job_id = ?', job_id)
                    c.commit()
                finally:
                    c.close()
            await asyncio.to_thread(drop_errors)
    await db.delete(j)
    await db.commit()
    if removed:
        kick_queue()   # the worker rebuilds the summary tables / KPIs for the tenders that lost rows
    return {'deleted': True, 'data_removed': removed}


# ------------------------------------------------------------------------------------------- processing
async def process(job_id: str):
    """Runs in the background with its own session; one batch of rows at a time."""
    async with SessionLocal() as db:
        j = await db.get(BulkUploadJob, job_id)
        if j.status == 'CANCELLED':
            file_of(job_id).unlink(missing_ok=True)
            return
        j.status, j.started_at, j.message = 'PROCESSING', now(), 'Reading rows…'
        await db.commit()
        path = str(file_of(j.id))
        if j.file_name.lower().endswith('.xlsx'):  # openpyxl needs the extension
            os.replace(path, path + '.xlsx')
            path += '.xlsx'
        try:
            if j.kind == 'WFM':
                await _process_wfm(db, j, path)
            elif j.kind == 'HES':
                await _process_hes(db, j, path)
            elif j.kind == 'MDM':
                await _process_mdm(db, j, path)
            elif j.kind == 'PLAN':
                await _process_plan(db, j, path)
            elif j.kind == 'TARGETS':
                await _process_targets(db, j, path)
            elif j.kind == 'HINDRANCE':
                await _process_hindrance(db, j, path)
            elif j.kind in inventory.KINDS:
                await _process_inventory(db, j, path)
            elif j.kind == 'DEVOLUTION' and _area_tabs(path):
                await _process_devolution_area(db, j, path)
            else:
                await _process_devolution(db, j, path)
            j = await db.get(BulkUploadJob, job_id)
            await db.refresh(j)
            if j.status == 'CANCELLED':
                j.finished_at, j.message = now(), 'Cancelled by the user; what this file had saved was removed.'
            else:
                j.status, j.finished_at = 'DONE', now()
        except Exception as exc:  # noqa: BLE001 - shown to the user on the job
            await db.rollback()
            j = await db.get(BulkUploadJob, job_id)
            await db.refresh(j)
            if j.status != 'CANCELLED':
                j.status = 'FAILED'
            j.finished_at = now()
            if j.kind in inventory.KINDS:  # loaded in one transaction: a failure keeps the previous data
                msg = str(exc) or exc.__class__.__name__
                j.message = (msg if 'Nothing was changed' in msg else msg + ' The previous data is unchanged.')[:1000]
            else:
                j.message = ((str(exc) or exc.__class__.__name__)
                             + (f' — {j.rows_read:,} rows were saved before this; upload the file again to replace them.'
                                if j.rows_read else ''))[:1000]
        finally:
            await db.commit()
            for p in (path, str(file_of(job_id))):
                Path(p).unlink(missing_ok=True)


async def _progress(db, job_id, stats):
    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid = stats['rows'], stats['valid']
    j.rows_invalid = stats['rows'] - stats['valid'] - sum(stats.get('skipped', {}).values())
    j.invalid_summary = dumps_capped(dict(stats['invalid']))
    j.message = f"{stats['rows']:,} rows read…"
    await db.commit()


async def _process_wfm(db, j: BulkUploadJob, path: str):
    """Bulk path: the file is staged 20,000 rows at a time with fast_executemany and inserted set-based by
    fast_load.load_wfm (duplicates by Response ID are skipped, never replaced). The summary tables and KPIs are
    rebuilt once, after the last waiting file (rebuild_dirty), not after every file."""
    from app.management.installations import fast_load as fl
    job_id, category, actor, fname = j.id, j.category, j.uploaded_by, j.file_name
    scope = await scope_of(db, j)
    label = scope_label(j)
    await db.commit()

    def run():
        fl.ensure_once()
        cc = fl.connect()
        cc.autocommit = True

        def progress(cur, st):
            skipped_n = sum(st['skipped'].values())
            cur.execute("UPDATE bulk_upload_job SET rows_read=?, rows_valid=?, rows_invalid=?, invalid_summary=?, message=?, "
                        "updated_at=SYSDATETIMEOFFSET() WHERE id=? AND status='PROCESSING'",
                        st['rows'], st['valid'], st['rows'] - st['valid'] - skipped_n, dumps_capped(dict(st['invalid'])),
                        f"{st['rows']:,} rows read, {st['valid']:,} saved…", job_id)

        def cancelled():
            r = cc.cursor().execute('SELECT status FROM bulk_upload_job WHERE id=?', job_id).fetchone()
            return r is None or r[0] != 'PROCESSING'

        try:
            res = fl.load_wfm(path, category, job_id, actor, file_name=fname, scope=scope, progress=progress,
                              should_cancel=cancelled)
            if not res['cancelled'] and res['tenders']:
                c2 = fl.connect()
                try:
                    fl.mark_dirty(c2, res['tenders'], res['first_date'], res['last_date'])
                finally:
                    c2.close()
            return res
        finally:
            cc.close()

    s = await asyncio.to_thread(run)
    if s['cancelled']:
        return
    skipped = sum(s['skipped'].values())
    dups = s['invalid'].get('Duplicate Response ID', 0)
    j = await db.get(BulkUploadJob, job_id)
    await db.refresh(j)
    j.rows_read, j.rows_valid, j.rows_invalid = s['rows'], s['valid'], s['rows'] - s['valid'] - skipped
    j.invalid_summary, j.projects = dumps_capped(s['invalid']), ', '.join(s['projects'])[:200]
    where = ', '.join(s['projects']) or 'no project'
    if label:
        where += f' (only {label})'
    note = (f"{s['valid']:,} new installations saved for {where} ({category}). "
            + (f'{dups:,} already stored (duplicate Response ID) skipped. ' if dups else '')
            + (f"{skipped:,} rows outside the selection skipped. " if skipped else '')
            + (f"{s['rows'] - s['valid'] - skipped - dups:,} rows not valid (see the error file). "
               if s['rows'] - s['valid'] - skipped - dups else ''))
    active = await db.scalar(select(func.count()).select_from(BulkUploadJob).where(
        BulkUploadJob.kind == 'WFM', BulkUploadJob.status.in_(('QUEUED', 'PROCESSING')), BulkUploadJob.id != job_id))
    if active:
        j.message = (note + 'KPIs are refreshed once the waiting files are done.')[:1000]
        await db.commit()
        return
    j.message = (note + 'Rebuilding installer-days and KPIs…')[:1000]
    await db.commit()
    k = await rebuild_dirty()
    j = await db.get(BulkUploadJob, job_id)
    j.message = (note + (f"KPIs recalculated for {k['people']} people." if k else ''))[:1000]


_rebuild_lock = asyncio.Lock()


async def rebuild_dirty() -> dict | None:
    """Rebuild installer-days for every tender with new/removed rows, link CPMs and recompute KPIs for the months
    they touch - once for any number of files (one at a time inside this process)."""
    from sqlalchemy import text
    from app.management.installations import fast_load as fl
    await asyncio.to_thread(fl.ensure_once)
    async with _rebuild_lock:
        async with SessionLocal() as db:
            rows = (await db.execute(text('SELECT tender_no, first_date, last_date FROM wfm_dirty_tender'))).all()
            if not rows:
                return None
            for t, _a, _b in rows:
                await rebuild_installer_days(db, t)
            await auto_assign_projects(db, 'system')
            lo = min((r[1] for r in rows if r[1]), default=None)
            hi = max((r[2] for r in rows if r[2]), default=None)
            months = None
            if lo and hi and not any(r[1] is None for r in rows):
                months, m = [], lo.replace(day=1)
                while m <= hi:
                    months.append(m)
                    m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            k = await compute_kpis(db, months)
            for t, _a, _b in rows:
                await db.execute(text('DELETE FROM wfm_dirty_tender WHERE tender_no = :t'), {'t': t})
            await db.commit()
            return k


def _project_from(text: str) -> str | None:
    m = re.search(r'\(\s*TN[\s\-]*(\d+)\s*\)', text or '', re.I) or re.search(r'TN[\s\-]*(\d+)', text or '', re.I)
    return f'TN{m.group(1)}' if m else None


def _num(v):
    s = cell(v).replace(',', '').strip()
    if s in ('', '-'):
        return None
    return int(float(s))


def _rows(path: str):
    """Rows as lists of values; for a workbook, the sheet whose name mentions devolution (else the first)."""
    if path.lower().endswith('.xlsx'):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = next((w for w in wb.worksheets if 'devol' in w.title.lower()), wb.worksheets[0])
            for r in ws.iter_rows(values_only=True):
                yield list(r)
        finally:
            wb.close()
    else:
        import csv
        with open(path, encoding='utf-8-sig', errors='replace', newline='') as fh:
            for r in csv.reader(fh):
                yield r


async def _process_devolution(db, j: BulkUploadJob, path: str):
    """The Old Meter Devolution layout: a heading per month ("... (Aug Month)" or "... (Aug 2026 Month)"), then rows
    with Project (B), Particular (C: DT meter / Consumer meter / Total), D = actual MI, E = NSC installed,
    F = scope, G = actual devolution, H = gap. Each (project, month, meter type) is replaced."""
    job_id = j.id
    month, project = None, None
    read = saved = 0
    bad = defaultdict(int)
    projects = set()
    batch: list[dict] = []

    async def flush():
        for d in batch:
            await db.execute(delete(MeterDevolution).where(MeterDevolution.project == d['project'],
                                                           MeterDevolution.month_start == d['month_start'],
                                                           MeterDevolution.meter_type == d['meter_type']))
            db.add(MeterDevolution(**d))
        await db.commit()
        batch.clear()

    for r in _rows(path):
        r = (list(r) + [None] * 8)[:8]
        read += 1
        head = cell(r[0])
        m = re.search(r'\(\s*([A-Za-z]{3})[a-z]*\.?\s*[\'\-]?\s*(\d{2,4})?\s*Month\s*\)', head, re.I)
        if m and m.group(1).lower() in MONTHS:
            y = int(m.group(2)) if m.group(2) else j.year
            y = y + 2000 if y < 100 else y
            month, project = date(y, MONTHS[m.group(1).lower()], 1), None
            continue
        project = _project_from(cell(r[1])) or project
        kind = cell(r[2]).strip()
        if not month or kind.lower() not in ('dt meter', 'consumer meter', 'total'):
            continue
        try:
            d = dict(project=project or 'UNKNOWN', month_start=month, meter_type=kind, cumulative_mi=_num(r[3]),
                     nsc_installed=_num(r[4]), scope=_num(r[5]), devolved=_num(r[6]), gap=_num(r[7]))
            if d['cumulative_mi'] is None or d['devolved'] is None:
                raise ValueError
            d['scope'] = d['scope'] if d['scope'] is not None else d['cumulative_mi'] - (d['nsc_installed'] or 0)
            d['gap'] = d['gap'] if d['gap'] is not None else d['scope'] - d['devolved']
        except (ValueError, TypeError):
            bad['Missing MI (D) or devolution (G)'] += 1
            continue
        if not project:
            bad['No project (TN number) in column B'] += 1
        batch.append(d)
        projects.add(d['project'])
        saved += 1
        if len(batch) >= 200:
            await flush()
            jj = await db.get(BulkUploadJob, job_id)
            jj.rows_read, jj.rows_valid = read, saved
            await db.commit()
    await flush()
    jj = await db.get(BulkUploadJob, job_id)
    jj.rows_read, jj.rows_valid, jj.rows_invalid = read, saved, sum(bad.values())
    jj.invalid_summary, jj.projects = dumps_capped(dict(bad)), ', '.join(sorted(projects))[:200]
    if not saved:
        raise ValueError('No devolution rows found. Expected month headings like "(Aug Month)" and rows '
                         '"DT meter / Consumer meter / Total" with MI in column D and devolution in column G.')
    jj.message = f'{saved} devolution rows saved for {", ".join(sorted(projects))}. GEN_003 reads them through the meter-devolution Data API.'


async def _progress_src(db, job_id, read, valid):
    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid = read, valid
    j.message = f'{read:,} rows read…'
    await db.commit()


async def _upsert_source_load(db, source: str, tender: str, file_name: str, file_rows: int, meters: int,
                              unreadable: int, no_date: int | None, registered: int | None, rd):
    await db.execute(delete(MeterSourceLoad).where(MeterSourceLoad.source == source,
                                                   MeterSourceLoad.tender_no == tender))
    db.add(MeterSourceLoad(source=source, tender_no=tender, file_name=(file_name or '')[:200], file_rows=file_rows,
                           meters=meters, unreadable=unreadable, no_date=no_date, registered=registered,
                           report_date=rd, loaded_at=now()))


async def _process_inventory(db, j: BulkUploadJob, path: str):
    """Stock ledger / material reports (app.management.installations.inventory, shared with the admin script). The
    load runs in a worker thread on its own connection and replaces its table in one transaction, so a failure
    leaves the previous data in place. A stock ledger then rebuilds the monthly inventory and the stock KPIs."""
    job_id, kind = j.id, j.kind
    seen = {'read': 0, 'saved': 0}

    def progress(read, saved):
        seen['read'], seen['saved'] = read, saved

    work = asyncio.create_task(asyncio.to_thread(inventory.load, kind, iter_records(path), j.file_name, progress))
    while not work.done():
        await asyncio.wait({work}, timeout=3)
        if not work.done():
            jj = await db.get(BulkUploadJob, job_id)
            jj.rows_read, jj.rows_valid = seen['read'], seen['saved']
            jj.message = f"{seen['read']:,} rows read…" if seen['read'] else 'Reading rows…'
            await db.commit()
    try:
        stats = work.result()
    except inventory.InventoryFileError as exc:
        raise RuntimeError(f'{exc} Nothing was changed.') from None
    invalid = sum(stats['invalid'].values())
    jj = await db.get(BulkUploadJob, job_id)
    jj.rows_read, jj.rows_valid, jj.rows_invalid = stats['read'], stats['read'] - invalid, invalid
    jj.invalid_summary = dumps_capped(dict(stats['invalid']))
    jj.projects = ', '.join(sorted(t for t in stats['tenders'] if t))[:200] or None
    message = inventory.summary(stats)
    if kind == 'STOCK':
        jj.message = 'Rebuilding monthly inventory and stock KPIs…'
        await db.commit()
        from app.management.installations.meter_kpis import compute_meter_kpis
        k = await compute_meter_kpis()
        message += (f" Monthly inventory rebuilt; {k.get('written', 0):,} KPI values written for "
                    f"{k.get('people', 0):,} people.")
    from app.api.v1.endpoints.installations import clear_cache  # the meter-sources page answers from a cache
    clear_cache()
    jj = await db.get(BulkUploadJob, job_id)
    jj.message = message[:1000]


def _parse_hes_dt(s) -> datetime | None:
    """HES 'Last Communication Date': '01-01-1900' and the like mean no date."""
    s = str(s or '').strip()
    d = None
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%d-%m-%Y %H:%M:%S', '%d-%m-%Y %H:%M', '%d-%m-%Y'):
        try:
            d = datetime.strptime(s[:19], fmt)
            break
        except ValueError:
            continue
    return None if d is None or d.year <= 1900 else d


async def _process_hes(db, j: BulkUploadJob, path: str):
    """HES extract: one row per meter kept (the 'best' by activation / recency), replacing this project's rows."""
    job_id, tender = j.id, j.scope_tender
    best: dict[str, tuple] = {}
    n = junk = 0
    for r in iter_records(path):
        n += 1
        m = meter_key(r.get('Meter Number'))
        if not m:
            junk += 1
            continue
        a = str(r.get('Activation Status') or '').strip().lower()
        act = True if a == 'true' else False if a == 'false' else None
        lc = _parse_hes_dt(r.get('Last Communication Date'))
        rank = (act is True, act is not None, lc or datetime.min)
        try:
            sess = int(float(r.get('Communication Sessions') or 0))
        except (ValueError, TypeError):
            sess = None
        cur = best.get(m)
        if cur is None or rank > cur[0]:
            best[m] = (rank, act, lc, sess, (r.get('Circle') or '')[:100] or None, (r.get('Division') or '')[:100] or None)
        if n % 5000 == 0:
            await _progress_src(db, job_id, n, len(best))
    rd_dt = max((v[2] for v in best.values() if v[2]), default=None)
    rd = rd_dt.date() if rd_dt else None
    registered = sum(1 for v in best.values() if v[1] is not None)
    await db.execute(delete(HesMeter).where(HesMeter.tender_no == tender))
    if best:
        await db.execute(insert(HesMeter), [
            {'tender_no': tender, 'meter_no': m, 'activation': v[1], 'last_comm_at': v[2], 'comm_sessions': v[3],
             'circle': v[4], 'division': v[5], 'report_date': rd, 'source_file': j.file_name[:200]}
            for m, v in best.items()
        ])
    await _upsert_source_load(db, 'HES', tender, j.file_name, n, len(best), junk, None, registered, rd)
    await db.commit()
    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid, j.rows_invalid, j.projects = n, len(best), junk, tender
    j.message = 'Rebuilding communication figures…'
    await db.commit()
    await rebuild_comm_area(db, tender)
    await db.commit()
    j = await db.get(BulkUploadJob, job_id)
    j.message = (f'{len(best):,} meters loaded for TN-{tender} (report date {rd}). {registered:,} registered in HES'
                 + (f'; {junk:,} rows had no usable meter number' if junk else '') + '.')[:1000]


def _mdm_pos(r: dict) -> dict[str, str]:
    """Map our MDM_FIELDS keys to the actual header text present in one row dict from iter_records."""
    normed = {norm(h): h for h in r}
    pos = {}
    for key, names in MDM_FIELDS.items():
        for nm in names:
            if nm in normed:
                pos[key] = normed[nm]
                break
    return pos


async def _process_mdm(db, j: BulkUploadJob, path: str):
    """MDM SAT meter list (.xlsx): one row per meter kept (the earliest installation date), replacing this
    project's rows."""
    job_id, tender = j.id, j.scope_tender
    best: dict[str, tuple] = {}
    n = junk = 0
    pos: dict[str, str] | None = None
    for r in iter_records(path):
        if pos is None:
            pos = _mdm_pos(r)

        def g(key):
            v = r.get(pos.get(key)) if pos.get(key) else None
            return v if v not in (None, '') else None

        n += 1
        m = meter_key(g('meter'))
        if not m:
            junk += 1
            continue
        raw_d = g('date')
        pd = parse_dt(raw_d) if raw_d else None
        d = pd.date() if pd else None

        def sval(key, maxlen):
            v = g(key)
            return (str(v).strip()[:maxlen] or None) if v not in (None, '#N/A', 'NULL') else None

        cur = best.get(m)
        if cur is None or (d and (cur[0] is None or d < cur[0])):
            best[m] = (d, sval('type', 60), sval('sat', 40), sval('circle', 100), sval('division', 100),
                      sval('subdivision', 100), sval('comm', 40))
        if n % 5000 == 0:
            await _progress_src(db, job_id, n, len(best))
    dates = [v[0] for v in best.values() if v[0]]
    rd = max(dates) if dates else date.today()
    await db.execute(delete(MdmMeter).where(MdmMeter.tender_no == tender))
    if best:
        await db.execute(insert(MdmMeter), [
            {'tender_no': tender, 'meter_no': m, 'meter_type': v[1], 'sat_no': v[2], 'installed_on': v[0],
             'circle': v[3], 'division': v[4], 'subdivision': v[5], 'comm_type': v[6], 'report_date': rd,
             'source_file': j.file_name[:200]}
            for m, v in best.items()
        ])
    await _upsert_source_load(db, 'MDM', tender, j.file_name, n, len(best), junk, len(best) - len(dates), None, rd)
    await db.commit()
    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid, j.rows_invalid, j.projects = n, len(best), junk, tender
    j.message = 'Rebuilding communication figures…'
    await db.commit()
    await rebuild_comm_area(db, tender)
    await db.commit()
    j = await db.get(BulkUploadJob, job_id)
    j.message = (f'{len(best):,} meters loaded for TN-{tender} (report date {rd}). {len(dates):,} with an '
                 f'installation date' + (f'; {junk:,} rows had no usable meter number' if junk else '') + '.')[:1000]


def tender_from_name(name: str) -> str | None:
    """Project (tender) number from a file name: the last number in it, e.g. 'WC Consumer Exception Form - TN-58.csv' -> 58."""
    nums = re.findall(r'\d+', re.sub(r'\.[A-Za-z0-9]+$', '', name or ''))
    return nums[-1].lstrip('0') or None if nums else None


def _dmy_date(v) -> date | None:
    s = str(v or '').strip()
    try:
        d = date(int(s[6:10]), int(s[3:5]), int(s[0:2]))
    except (ValueError, IndexError):
        return None
    return d if d.year >= 2015 else None


async def _process_hindrance(db, j: BulkUploadJob, path: str):
    """WC Consumer Exception Form (WFM export, .csv): one row per consumer visit that could not be completed, with the
    reason (Exception Remark). Rows are counted per sub-division, reason and kind (Survey / Installation), a consumer
    once per group; the project's earlier rows are replaced. The Hindrances page reads wc_exception_group."""
    from app.db.session import engine
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: WcExceptionGroup.__table__.create(c, checkfirst=True))
    job_id, tender = j.id, j.scope_tender
    from app.management.installations import hindrance as hind
    groups: dict[tuple, dict] = {}
    hind_recs: list[dict] = []   # every active response, for the month-by-month hindrance KPIs (GEN_013 / GEN_014)
    n = junk = 0
    for r in iter_records(path):
        n += 1
        rec = hind.record(r, _dmy_date(r.get('Survey Date')))
        if rec:
            hind_recs.append(rec)
        reason = (r.get('Exception Remark') or '').strip()[:120] or 'Not stated'
        etype = (r.get('WC Consumer Exception Type') or '').strip()[:20] or 'Survey'
        d = _dmy_date(r.get('Created On')) or _dmy_date(r.get('Survey Date'))
        if (r.get('Is Active') or '1').strip() in ('0', 'false', 'False'):
            junk += 1
            continue
        key = ((r.get('Discom') or '').strip()[:30], (r.get('Circle Code') or '').strip()[:40], (r.get('Circle Name') or '').strip()[:150],
               (r.get('Division Code') or '').strip()[:40], (r.get('Division Name') or '').strip()[:150],
               (r.get('Sub-Division Code') or '').strip()[:40], (r.get('Sub-Division Name') or '').strip()[:150], reason, etype)
        g = groups.setdefault(key, {'ids': set(), 'first': None, 'last': None})
        g['ids'].add((r.get('Consumer Number') or '').strip() or (r.get('Response ID') or str(n)))
        if d:
            g['first'] = d if g['first'] is None or d < g['first'] else g['first']
            g['last'] = d if g['last'] is None or d > g['last'] else g['last']
        if n % 5000 == 0:
            await _progress_src(db, job_id, n, len(groups))
    await db.execute(delete(WcExceptionGroup).where(WcExceptionGroup.tender_no == tender))
    rows = [{'tender_no': tender, 'discom': k[0], 'circle_code': k[1], 'circle_name': k[2], 'division_code': k[3],
             'division_name': k[4], 'subdivision_code': k[5], 'subdivision_name': k[6], 'reason': k[7], 'etype': k[8],
             'meters': len(g['ids']), 'first_on': g['first'], 'last_on': g['last'], 'source_file': j.file_name[:200],
             'loaded_at': now()} for k, g in groups.items()]
    for i in range(0, len(rows), 1000):
        await db.execute(insert(WcExceptionGroup), rows[i:i + 1000])
    await db.commit()
    await hind.replace_snapshots(db, tender, hind_recs)
    j = await db.get(BulkUploadJob, job_id)
    total = sum(r['meters'] for r in rows)
    j.rows_read, j.rows_valid, j.rows_invalid, j.projects = n, n - junk, junk, tender
    j.message = (f'TN-{tender}: {n - junk:,} exception rows read; {total:,} consumer-reason counts in {len(rows):,} groups '
                 f'({len({r["reason"] for r in rows})} reasons, {len({r["circle_code"] for r in rows})} circles). The Hindrances page is updated.')[:1000]


def _covers(level: str, owner_tender: str, owner_area: str, key: tuple) -> bool:
    """Whether an install_area_owner row (level, its tender, its area code) covers a sub-division key
    (tender, circle_code, division_code, subdivision_code) - same rule as scripts/seed_install_plans.py."""
    tender, circle, division, subdiv = key
    if owner_tender != tender:
        return False
    return {'PROJECT': True, 'CIRCLE': circle == owner_area, 'DIVISION': division == owner_area,
            'SUBDIVISION': subdiv == owner_area}.get(level, False)


async def _process_plan(db, j: BulkUploadJob, path: str):
    """The SDI-level installation plan sheet: Project name / Circle Code / Division Code / Sub Division Code and a
    '<Month> <yy> Month MI Plan' total column (the daily columns are not stored - only the month total). Every
    employee who owns an area (install_area_owner) covering one or more of these sub-divisions has their
    kpi_target (GEN_001) for that month set to the sum of the sub-division plans inside their area - so CI, DI
    and CPM read the roll-up of what is uploaded here at SDI level, the same way scripts/seed_install_plans.py
    derives a person's plan from the areas they own."""
    job_id = j.id
    rows = list(iter_records(path))
    if not rows:
        raise ValueError('No rows found in the file.')
    header = list(rows[0].keys())
    plan_col = next((h for h in header if h and MI_PLAN_HEADER_RE.search(h)), None)
    if not plan_col:
        raise ValueError('Could not find a "<Month> <yy> Month MI Plan" column header.')
    mm = MI_PLAN_HEADER_RE.search(plan_col)
    mon = mm.group(1)[:3].lower()
    if mon not in MONTHS:
        raise ValueError(f'"{plan_col}" does not name a real month.')
    yr = int(mm.group(2))
    yr = yr + 2000 if yr < 100 else yr
    period_start = date(yr, MONTHS[mon], 1)
    period_end = month_end(period_start)

    def g(r, *names):
        for nm in names:
            for h in header:
                if h and norm(h) == norm(nm):
                    v = r.get(h)
                    if v not in (None, ''):
                        return v
        return None

    sub: dict[tuple, float] = {}
    direct: list[tuple] = []   # (tender, CI name, plan) of rows without a full area code
    bad = defaultdict(int)
    read = 0
    tenders = set()
    for r in rows:
        read += 1
        tender = re.sub(r'\D', '', str(g(r, 'Project name', 'Project') or ''))
        circle = str(g(r, 'Circle Code') or '').strip()
        division = str(g(r, 'Division Code') or '').strip()
        subdiv = str(g(r, 'Sub Division Code', 'Subdivision Code') or '').strip()
        try:
            plan = float(str(r.get(plan_col)).replace(',', '').strip())
        except (ValueError, TypeError):
            bad[f'Missing or unreadable "{plan_col}"'] += 1
            continue
        if tender and not (circle and division and subdiv):
            # no area to match: the plan is credited to the CI named on the row (resolved below), and so rolls up
            # to that CI's CPM and the EH; with no CI ("Vacant") it counts for the project's CPM and above only
            direct.append((tender, str(g(r, 'CI') or '').strip(), plan))
            tenders.add(tender)
            continue
        if not (tender and circle and division and subdiv):
            bad['Missing project / circle / division / sub-division code'] += 1
            continue
        key = (tender, circle, division, subdiv)
        sub[key] = sub.get(key, 0) + plan
        tenders.add(tender)
    if not sub and not direct:
        raise ValueError('No usable sub-division plan rows found.')

    kpi = await db.scalar(select(KPI).where(KPI.code == 'GEN_001'))
    if not kpi:
        raise ValueError('KPI GEN_001 (meter installations) is not set up.')
    setter = await db.scalar(select(Employee).where(Employee.username == j.uploaded_by))
    active_ids = set((await db.scalars(select(Employee.id).where(Employee.is_active == True))).all())  # noqa: E712
    owners = defaultdict(list)
    for o in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.tender_no.in_(tenders)))).all():
        if o.employee_id in active_ids:
            owners[o.employee_id].append(o)

    existing = {t.employee_id: t for t in (await db.scalars(select(KPITarget).where(
        KPITarget.kpi_id == kpi.id, KPITarget.period_start == period_start, KPITarget.period_end == period_end,
        KPITarget.employee_id.in_(owners.keys())))).all()} if owners else {}

    # the CI named on a row without area codes: an active CI of that name (the project decides between namesakes)
    cis = defaultdict(list)
    for e in (await db.scalars(select(Employee).where(Employee.is_active == True, Employee.designation_code == 'CI'))).all():  # noqa: E712
        cis[' '.join((e.full_name or '').lower().split())].append(e)
    credited, no_ci = defaultdict(float), 0.0   # employee id -> plan credited straight to them
    direct_rows = []   # (tender, employee id or None, plan)
    for tender, name, plan in direct:
        c = cis.get(' '.join(name.lower().split()), [])
        if len(c) > 1:
            c = [e for e in c if re.sub(r'\D', '', str(e.project or '')) == tender] or c
        eid = c[0].id if len(c) == 1 else None
        direct_rows.append((tender, eid, plan))
        if eid:
            credited[eid] += plan
        else:
            no_ci += plan
    for eid in credited:
        owners.setdefault(eid, [])
    if credited:
        for t in (await db.scalars(select(KPITarget).where(
                KPITarget.kpi_id == kpi.id, KPITarget.period_start == period_start, KPITarget.period_end == period_end,
                KPITarget.employee_id.in_([e for e in credited if e not in existing])))).all():
            existing[t.employee_id] = t

    now_ts = now()
    created = updated = kept_manager = 0
    for eid, own in owners.items():
        keys = {k for k in sub if any(_covers(o.level, o.tender_no, o.area_code, k) for o in own)}
        total = sum(sub[k] for k in keys)
        # rows without area codes: to the CI they name; a project owner (CPM, EH) gets every such row of the project
        total += sum(pl for (tn, ce, pl) in direct_rows
                     if ce == eid or any(o.level == 'PROJECT' and o.tender_no == tn for o in own))
        if not total:
            continue
        t = existing.get(eid)
        if t is not None and (t.set_source == 'MANAGER' or (t.remarks or '').startswith(MI_TARGET_NOTE)):
            kept_manager += 1   # set by a manager, or the CPM's project target from the MI target upload
            t.plan_value, t.plan_source, t.plan_set_at = Decimal(str(round(total, 2))), 'UPLOAD', now_ts   # the roll-up is their PLAN
            continue
        if t is None:
            t = KPITarget(kpi_id=kpi.id, employee_id=eid, period_start=period_start, period_end=period_end)
            db.add(t)
            created += 1
        else:
            updated += 1
        t.plan_value, t.plan_source, t.plan_set_at = Decimal(str(round(total, 2))), 'UPLOAD', now_ts
        t.target_value = Decimal(str(round(total, 2)))
        t.set_by_id = setter.id if setter else None
        t.set_source = 'ADMIN'
        t.set_at = now_ts
        t.remarks = f'From the installation plan upload ({j.file_name}): the total of the sub-division plans in your area.'

    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid, j.rows_invalid = read, len(sub), sum(bad.values())
    j.invalid_summary, j.projects = dumps_capped(dict(bad)), ', '.join(f'TN-{t}' for t in sorted(tenders))[:200]
    j.message = (f'{period_start:%b %Y}: {len(sub):,} sub-division plans read for {", ".join(sorted(tenders))}. '
                f'{created + updated:,} people\'s plans set ({created:,} new, {updated:,} updated)'
                + (f'; {len(direct):,} rows without area codes credited to their CI (rolls up to CPM and EH)'
                   + (f', {no_ci:,.0f} of it with no CI, counted for the project CPM and above only' if no_ci else '') if direct else '')
                + (f'; {kept_manager:,} kept their manager-set target' if kept_manager else '') + '.')[:1000]
    await db.commit()


async def _set_cpm_targets(db, j: BulkUploadJob, tenders: list[str], first: date, last: date):
    """The project MI target is the CPM's meter-installation (GEN_001) target for the month: every employee who owns a
    whole project (install_area_owner level PROJECT) and has the CPM designation gets the sum of the MI targets of the projects they own. The CPM
    then splits it among their CIs on the Team targets page. A target a manager already set is left alone.
    -> (cpms, created, updated, kept)"""
    kpi = await db.scalar(select(KPI).where(KPI.code == 'GEN_001'))
    if not kpi:
        return 0, 0, 0, 0
    active = set((await db.scalars(select(Employee.id).where(Employee.is_active == True,  # noqa: E712
                                                             Employee.designation_code == 'CPM'))).all())
    owned = defaultdict(set)
    for o in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.level == 'PROJECT',
                                                              InstallAreaOwner.tender_no.in_(tenders)))).all():
        if o.employee_id in active:
            owned[o.employee_id].add(o.tender_no)
    if not owned:
        return 0, 0, 0, 0
    # a CPM may own projects that are not in this file: their month total uses every project they own
    all_owned = defaultdict(set)
    for o in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.level == 'PROJECT',
                                                              InstallAreaOwner.employee_id.in_(owned.keys())))).all():
        all_owned[o.employee_id].add(o.tender_no)
    plan = defaultdict(int)   # (tender, month) -> MI target
    for pp in (await db.scalars(select(ProjectPlan).where(ProjectPlan.month_start >= first, ProjectPlan.month_start <= last))).all():
        plan[(pp.tender_no, pp.month_start)] += pp.mi_target
    months = sorted({m for (_, m) in plan})
    existing = {(t.employee_id, t.period_start): t for t in (await db.scalars(select(KPITarget).where(
        KPITarget.kpi_id == kpi.id, KPITarget.period_start >= first, KPITarget.period_start <= last,
        KPITarget.employee_id.in_(owned.keys())))).all()}
    setter = await db.scalar(select(Employee).where(Employee.username == j.uploaded_by))
    created = updated = kept = 0
    ts = now()
    for eid, ts_owned in all_owned.items():
        for m in months:
            total = sum(plan.get((t, m), 0) for t in ts_owned)
            t = existing.get((eid, m))
            if t is not None and t.set_source == 'MANAGER':
                kept += 1
                continue
            if t is None:
                if total <= 0:
                    continue
                t = KPITarget(kpi_id=kpi.id, employee_id=eid, period_start=m, period_end=month_end(m))
                db.add(t)
                created += 1
            else:
                updated += 1
            t.target_value = Decimal(total)
            t.set_by_id = setter.id if setter else None
            t.set_source = 'ADMIN'
            t.set_at = ts
            t.remarks = f'{MI_TARGET_NOTE} ({j.file_name}): the MI target of your project(s). Split it among your CIs.'
    return len(all_owned), created, updated, kept


async def _process_targets(db, j: BulkUploadJob, path: str):
    """MI target and SAT plan per project and month (see plan_targets for the layout). Every project-month in the
    file replaces what was stored for it; months with no figure are stored as 0."""
    job_id, file_name = j.id, j.file_name
    rows, stats = await asyncio.to_thread(plan_targets.parse, path)
    tenders, first, last = stats['projects'], stats['months'][0], stats['months'][-1]
    await db.execute(delete(ProjectPlan).where(ProjectPlan.tender_no.in_(tenders),
                                               ProjectPlan.month_start >= first, ProjectPlan.month_start <= last))
    ts = datetime.now()
    db.add_all(ProjectPlan(**r, source_file=file_name[:200], loaded_at=ts) for r in rows)
    await db.flush()
    cpms, new, upd, kept = await _set_cpm_targets(db, j, tenders, first, last)
    mi, sat = sum(r['mi_target'] for r in rows), sum(r['sat_plan'] for r in rows)
    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid, j.rows_invalid, j.invalid_summary = stats['rows'], len(rows), 0, '{}'
    j.projects = ', '.join(f'TN-{t}' for t in tenders)[:200]
    j.message = (f'{len(tenders)} projects x {len(stats["months"])} months ({first:%b %Y} - {last:%b %Y}) saved: '
                 f'MI target {mi:,}, SAT plan {sat:,}. Months with no figure are kept as 0. '
                 + (f'Meter installation targets set for {cpms} CPM(s): {new:,} new, {upd:,} updated'
                    + (f', {kept:,} kept (set by a manager)' if kept else '') + '.'
                    if cpms else 'No CPM owns these projects yet (Area Owners), so no personal targets were set.'))[:1000]
    await db.commit()


def _area_tabs(path: str) -> list[str] | None:
    """The 'Meter Devolution Details' workbook's per-project tabs (TN-58D, TN-95D, ...), if this file is that
    newer layout - one row per sub-division, no month. None for a .csv, or an .xlsx with no such tab (the old
    month-heading layout, handled by _process_devolution instead)."""
    if not path.lower().endswith('.xlsx'):
        return None
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        tabs = [ws.title for ws in wb.worksheets if AREA_TAB_RE.match(ws.title or '')]
    finally:
        wb.close()
    return tabs or None


def _fill_header_rows(rows: list[tuple]) -> list[list]:
    """Merge 1-2 raw header rows into a grid where every cell holds its real text: a vertical merge (blank cell
    under a header that spans two rows) inherits the cell above; a horizontal merge (a group heading like "WC
    METER" that spans several columns, blank to its right) inherits the cell to its left. A literal blank marker
    ('\\xa0' or '') is left alone - it is not a continuation, just an empty cell."""
    ncols = max(len(r) for r in rows)
    grid = [list(r) + [None] * (ncols - len(r)) for r in rows]
    for c in range(ncols):
        last = None
        for ri in range(len(grid)):
            if grid[ri][c] is None:
                grid[ri][c] = last
            else:
                last = grid[ri][c]
    for ri in range(len(grid)):
        last = None
        for c in range(ncols):
            if grid[ri][c] is None:
                grid[ri][c] = last
            else:
                last = grid[ri][c]
    return grid


def _combine_headers(grid: list[list]) -> list[str]:
    """One header string per column: the distinct, non-blank text seen in that column across the (filled)
    header rows, top to bottom (so a group heading like "WC METER" combines with its own column's label,
    e.g. "WC METER RFP Scope", while a column whose rows repeat the same text - a name merged across two rows -
    is not doubled)."""
    ncols = len(grid[0])
    out = []
    for c in range(ncols):
        seen = []
        for row in grid:
            v = row[c]
            if v not in (None, '', '\xa0') and v not in seen:
                seen.append(str(v).strip())
        out.append(' '.join(seen))
    return out


def _classify_devolution_col(h: str) -> str | None:
    """Which figure a devolution-tab column holds, from its combined header text. Checked in this order because
    several real headers contain more than one keyword (e.g. "Devolution (MI-Dev.)" contains 'mi', "Gap (MI-
    Dev.)" contains 'mi' and 'dev'; "MI (Remove NSC connection)" contains 'nsc') - the more specific category
    must win over a looser one."""
    s = norm(h)
    toks = s.split()
    if 'sub' in toks and 'division' in toks:
        return 'subdivision'
    if 'division' in toks:
        return 'division'
    if 'circle' in toks:
        return 'circle'
    if 'approv' in s or 'l2' in toks:
        return 'l2'
    if 'devolution' in s or 'devulation' in s:
        return 'devolution'
    if 'gap' in toks:
        return 'gap'
    if 'remark' in s:
        return 'remark'
    if 'storege' in s or 'storage' in s:
        return 'storage'
    if 'scope' in toks or 'percantage' in s or 'percentage' in s or 'percent' in s:
        return None  # not stored: scope isn't a figure we keep, and % is always recomputed from mi/devolution
    if 'mi' in s or 'install' in s:
        return 'mi'
    if 'nsc' in toks:
        return 'nsc'
    return None


def _area_rows(path: str, tab: str):
    """One project tab of the devolution workbook, as (header rows, data rows): up to 2 header rows (a project
    title row is skipped), then every row with some data below them."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(wb[tab].iter_rows(values_only=True))
    finally:
        wb.close()
    start = next((i for i, r in enumerate(rows[:5]) if any(norm(c) == 'circle' or norm(c).startswith('circle')
                                                           for c in r if c)), None)
    if start is None:
        return [], []
    header_rows = rows[start:start + 1]
    next_cats = set()
    if start + 1 < len(rows):
        next_cats = {_classify_devolution_col(c) for c in rows[start + 1] if c and not isinstance(c, (int, float))}
    # A genuine second header row carries several labels (RFP Scope, MI, NSC, L2 Approval, ...); a real data row
    # might accidentally match just one keyword (e.g. a remark that says "Devolution WIP"), so require several.
    if len(next_cats - {None}) >= 2:
        header_rows.append(rows[start + 1])
        data = rows[start + 2:]
    else:
        data = rows[start + 1:]
    return header_rows, [r for r in data if r and any(v not in (None, '') for v in r)]


async def _process_devolution_area(db, j: BulkUploadJob, path: str):
    """The newer "TN-nnD" per-project tabs: one row per sub-division, no month - replaces that project's rows in
    devolution_area. mi / devolution / gap are cross-checked against the workbook's own Summary tab (if present)
    so a column the classifier misread shows up as a mismatch instead of silently saving a wrong total."""
    job_id = j.id
    tabs = _area_tabs(path) or []
    read = saved = 0
    bad: dict[str, int] = defaultdict(int)
    tenders_done = []
    mismatches = []
    summary = _area_summary_totals(path)

    for tab in tabs:
        tender = re.sub(r'\D', '', tab)
        if not tender:
            continue
        header_rows, data_rows = _area_rows(path, tab)
        if not header_rows:
            bad[f'{tab}: no header row found'] += 1
            continue
        grid = _fill_header_rows([list(r) for r in header_rows])
        headers = _combine_headers(grid)
        cats = [_classify_devolution_col(h) for h in headers]

        # Matched on division + sub-division only, not circle: a circle's name in this workbook sometimes drops a
        # prefix the Location Master keeps (e.g. "Bikaner District" here vs "SUPERINTENDING ENGINEER-Bikaner
        # District" there), while division/sub-division names agree - and the combination is almost always unique
        # within a project (a bare sub-division name on its own collides across divisions more often).
        loc = {(norm(l.division_name), norm(l.subdivision_name)): l
              for l in (await db.scalars(select(LocationMaster).where(LocationMaster.tender_no == tender))).all()}

        out_rows = []
        mi_total = devo_total = 0
        tab_total = None  # (mi, devolution) from this tab's own "Total" / "Grand Total" row, if it has one
        for r in data_rows:
            read += 1
            vals = {'circle': '', 'division': '', 'subdivision': '', 'mi': None, 'nsc': None, 'l2': None,
                   'devolution': None, 'gap': None, 'remark': None, 'storage': None}
            for i, cat in enumerate(cats):
                if i >= len(r) or cat is None or vals[cat] not in (None, ''):
                    continue  # a column's first match wins - a repeated/duplicate-labeled column is ignored
                v = r[i]
                if cat in ('circle', 'division', 'subdivision', 'remark', 'storage'):
                    if v not in (None, '', '\xa0'):
                        vals[cat] = str(v).strip()
                else:
                    try:
                        if v not in (None, '', '\xa0'):
                            vals[cat] = float(v)
                    except (TypeError, ValueError):
                        pass
            for cat in ('mi', 'nsc', 'l2', 'devolution', 'gap'):
                if vals[cat] is None:
                    vals[cat] = 0
            if not (vals['circle'] and vals['division'] and vals['subdivision']):
                if tab_total is None and any(isinstance(v, str) and 'total' in norm(v) for v in r if v):
                    tab_total = (vals['mi'], vals['devolution'])
                continue  # a trailing "Total" row or a stray date/note row below the real data, not a sub-division
            if norm(vals['subdivision']) == 'total':
                continue
            l = loc.get((norm(vals['division']), norm(vals['subdivision'])))
            mi, devo = int(round(vals['mi'])), int(round(vals['devolution']))
            mi_total += mi
            devo_total += devo
            out_rows.append(dict(
                tender_no=tender, circle_code=l.circle_code if l else '', division_code=l.division_code if l else '',
                subdivision_code=l.subdivision_code if l else '', circle_name=vals['circle'][:150],
                division_name=vals['division'][:150], subdivision_name=vals['subdivision'][:150], mi=mi,
                nsc=int(round(vals['nsc'])) if vals['nsc'] else None,
                l2_approved=int(round(vals['l2'])) if vals['l2'] else None, devolution=devo, gap=mi - devo,
                pct=Decimal(str(round(devo / mi, 4))) if mi else None, remark=(vals['remark'] or '')[:300] or None,
                storage_issue=(vals['storage'] or '')[:10] or None, source_file=j.file_name[:200], loaded_at=now()))
            if not l:
                bad[f'{tab}: sub-division not in the Location Master ({vals["subdivision"]})'] += 1

        if out_rows:
            await db.execute(delete(DevolutionArea).where(DevolutionArea.tender_no == tender))
            await db.execute(insert(DevolutionArea), out_rows)
            saved += len(out_rows)
            tenders_done.append(tender)
        # This tab's own "Total" row (same columns, same author) is a stronger check than the separate Summary
        # tab, which can go stale; only fall back to Summary when the tab has no such row of its own.
        if tab_total and tab_total[0] is not None:
            if abs(mi_total - tab_total[0]) > max(5, tab_total[0] * 0.01):
                mismatches.append(f"TN-{tender}: rows sum to MI {mi_total:,}, this tab's own Total row says {tab_total[0]:,.0f}")
            if abs(devo_total - tab_total[1]) > max(5, (tab_total[1] or 0) * 0.01):
                mismatches.append(f"TN-{tender}: rows sum to Devolution {devo_total:,}, this tab's own Total row says {tab_total[1]:,.0f}")
        else:
            s = summary.get(tender)
            if s and s[0] and abs(mi_total - s[0]) > max(5, s[0] * 0.01):
                mismatches.append(f'TN-{tender}: file totals MI {mi_total:,} vs the Summary tab {s[0]:,.0f} (the '
                                  'Summary tab may be out of date - this project has no "Total" row of its own to '
                                  'check against)')
            if s and s[1] and abs(devo_total - s[1]) > max(5, s[1] * 0.01):
                mismatches.append(f'TN-{tender}: file totals Devolution {devo_total:,} vs the Summary tab {s[1]:,.0f}')

    j = await db.get(BulkUploadJob, job_id)
    j.rows_read, j.rows_valid, j.rows_invalid = read, saved, sum(bad.values())
    j.invalid_summary = dumps_capped(dict(bad))
    j.projects = ', '.join(f'TN-{t}' for t in sorted(tenders_done, key=lambda x: (len(x), x)))[:200]
    if not saved:
        raise ValueError('No usable sub-division rows found in the project tabs '
                         f'({", ".join(tabs) if tabs else "none"}).')
    j.message = (f'{saved:,} sub-division rows saved for {", ".join(sorted(tenders_done, key=lambda x: (len(x), x)))}.'
                + (f' Check against the Summary tab: {"; ".join(mismatches)}.' if mismatches else
                   ' Matches the Summary tab\'s own totals.'))[:1000]
    await db.commit()


def _area_summary_totals(path: str) -> dict[str, tuple[float, float]]:
    """{tender_no: (mi, devolution)} from the workbook's own 'Summary' tab, if it has one - used only to flag a
    mismatch, not as the source of the saved data (it has no sub-division breakdown)."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = next((w for w in wb.worksheets if norm(w.title) == 'summary'), None)
        if not ws:
            return {}
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    header = next((r for r in rows[:3] if r and any(norm(c) == 'pkg' for c in r if c)), None)
    if not header:
        return {}
    cols = {norm(c): i for i, c in enumerate(header) if c}
    pkg_i, mi_i = cols.get('pkg'), cols.get('mi')
    devo_i = next((i for c, i in cols.items() if 'devolution' in c), None)
    out = {}
    for r in rows:
        if not r or pkg_i is None or pkg_i >= len(r):
            continue
        tender = re.sub(r'\D', '', str(r[pkg_i] or ''))
        if not tender:
            continue
        try:
            mi = float(r[mi_i]) if mi_i is not None and mi_i < len(r) and r[mi_i] not in (None, '') else None
            devo = float(r[devo_i]) if devo_i is not None and devo_i < len(r) and r[devo_i] not in (None, '') else None
        except (TypeError, ValueError):
            continue
        if mi or devo:
            out[tender] = (mi, devo)
    return out

