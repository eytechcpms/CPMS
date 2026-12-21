"""Heavy tasks run outside the web server (see app/core/offload.py).

    python -m app.management.job_runner <task> '<json args>'

Prints one JSON line: the task's answer, or {"error": "..."} with exit code 1.
"""
import asyncio
import json
import sys


async def run(task: str, args: dict) -> dict:
    from sqlalchemy import select
    from app.db.session import SessionLocal
    from app.models.entities import Employee

    async with SessionLocal() as db:
        if task == 'installations-recalc':
            from app.management.installations.service import auto_assign_projects, compute_kpis
            linked = await auto_assign_projects(db, args.get('actor') or 'system')
            return {'linked_cpms': linked, **await compute_kpis(db)}
        if task == 'kpi-library-recalc':
            from app.management.kpi_library.service import KpiLibraryService
            me = await db.get(Employee, args['employee_id'])
            if me is None:
                raise ValueError('Signed-in user not found.')
            return await KpiLibraryService(db, me, set(args.get('permissions') or []), set(args.get('roles') or [])).recalculate(args.get('code'))
    raise ValueError(f'Unknown task {task!r}')


def main() -> int:
    try:
        result = asyncio.run(run(sys.argv[1], json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}))
        print(json.dumps(result, default=str))
        return 0
    except Exception as exc:  # noqa: BLE001 - the web server shows this message
        detail = getattr(exc, 'detail', None) or str(exc) or exc.__class__.__name__
        print(json.dumps({'error': str(detail)[:500]}))
        return 1


if __name__ == '__main__':
    sys.exit(main())
