"""The upload queue runner: ONE operating-system process (separate from the web server) that works through the
queued files, UPLOAD_WORKERS (default 3) at a time.

    python -m app.management.installations.upload_worker

The web server starts this whenever a file finishes uploading (uploads.kick_queue). Only one runner can exist
(`queue.lock`); a second one exits at once. Each file is claimed atomically (QUEUED -> PROCESSING in one UPDATE) and
read / staged in its own thread with its own database connection, 20,000 rows in memory at a time, so memory stays
flat however big the files are. The summary tables and KPIs are rebuilt once, when the queue runs dry. The runner
touches the lock every 20 seconds (liveness) and exits when nothing is left waiting.
"""
import asyncio
import os
import sys
import threading
import traceback

from sqlalchemy import text

from app.management.installations import uploads

WORKERS = max(1, int(os.environ.get('UPLOAD_WORKERS', '3')))


def _heartbeat(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            os.utime(uploads.QUEUE_LOCK)   # never re-creates a lock that was let go
        except OSError:
            pass
        stop.wait(20)


async def claim_next() -> str | None:
    """Take the oldest QUEUED file; the UPDATE only succeeds for one worker."""
    from app.db.session import SessionLocal
    async with SessionLocal() as db:
        for _ in range(5):
            job_id = await uploads.next_queued()
            if job_id is None:
                return None
            r = await db.execute(text("UPDATE bulk_upload_job SET status='PROCESSING', started_at=SYSDATETIMEOFFSET(), "
                                      "updated_at=SYSDATETIMEOFFSET() WHERE id=:i AND status='QUEUED'"), {'i': job_id})
            await db.commit()
            if r.rowcount:
                return job_id
        return None


async def one(job_id: str) -> None:
    uploads.heartbeat_of(job_id).touch()
    try:
        await uploads.process(job_id)
    except Exception:  # noqa: BLE001 - process() records its own failures; this is the last resort
        traceback.print_exc()
        await uploads.mark_failed(job_id, 'The processing worker stopped unexpectedly. Upload the file again.')
    finally:
        uploads.heartbeat_of(job_id).unlink(missing_ok=True)


async def drain() -> None:
    running: set[asyncio.Task] = set()
    while True:
        while len(running) < WORKERS:
            job_id = await claim_next()
            if job_id is None:
                break
            t = asyncio.create_task(one(job_id))
            running.add(t)
            t.add_done_callback(running.discard)
        if running:
            await asyncio.wait(running, timeout=2, return_when=asyncio.FIRST_COMPLETED)
            continue
        try:
            await uploads.rebuild_dirty()   # once, after the last file
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        # let go of the lock, then look once more: a file completed meanwhile saw the lock and started no runner
        uploads.release_queue()
        if await uploads.next_queued() is None or not uploads.acquire_queue():
            return


async def run() -> None:
    from app.db.session import engine
    try:
        await drain()
    finally:
        await engine.dispose()


def main() -> int:
    if not uploads.acquire_queue():
        return 0   # another runner is already working through the queue
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(stop,), daemon=True).start()
    try:
        asyncio.run(run())
        return 0
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1
    finally:
        stop.set()
        uploads.release_queue()


if __name__ == '__main__':
    sys.exit(main())
