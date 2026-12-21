"""Run a heavy task in its own operating-system process and wait for its answer without blocking the web server.

    result = await run_in_worker('installations-recalc', actor='admin')

The task runs in `app.management.job_runner` (a fresh Python process with its own database connections), so its
processing never competes with sign-ins and page requests for the web server's CPU. The caller's request still waits
for the answer (the pages that call these endpoints show the result), but only as an idle `await`.
Set JOB_IN_PROCESS=1 to run the task inside the web server instead (development).
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parents[2]
TIMEOUT_S = 3600


async def run_in_worker(task: str, **args) -> dict:
    if os.environ.get('JOB_IN_PROCESS') == '1':
        from app.management import job_runner
        return await job_runner.run(task, args)
    proc = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'app.management.job_runner', task, json.dumps(args),
        cwd=str(BACKEND_DIR), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(504, 'The task took too long and was stopped.')
    lines = [ln for ln in out.decode('utf-8', 'replace').splitlines() if ln.strip()]
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if proc.returncode != 0 or not isinstance(answer, dict):
        detail = (answer or {}).get('error') if isinstance(answer, dict) else None
        raise HTTPException(500, detail or (err.decode('utf-8', 'replace').strip().splitlines() or ['The task failed.'])[-1][:300])
    return answer
