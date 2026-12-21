import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1.router import api_router,health_router
from app.core.config import settings
from app.middleware.request_context import RequestContextMiddleware


async def _follow_up_scheduler():
    """Hourly check that sends Action Tracker follow-up reminders that are due (idempotent per day)."""
    from app.db.session import SessionLocal
    from app.management.action_tracker.service import run_follow_ups
    while True:
        try:
            async with SessionLocal() as db:
                result = await run_follow_ups(db)
                if result['due']:
                    logging.getLogger(__name__).info('Action Tracker follow-ups: %s', result)
        except Exception:
            logging.getLogger(__name__).exception('Action Tracker follow-up run failed')
        try:
            # KPI Library: publish approved versions whose effective date has arrived; apply approved retirements.
            from sqlalchemy import select
            from app.models.entities import Employee
            from app.management.kpi_library.service import KpiLibraryService
            async with SessionLocal() as db:
                system = await db.scalar(select(Employee).where(Employee.username == 'admin'))
                if system:
                    await KpiLibraryService(db, system, {'kpi_library:manage'}, {'ADMIN'}).publish_due()
        except Exception:
            logging.getLogger(__name__).exception('KPI Library scheduled publication failed')
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app:FastAPI):
    task = asyncio.create_task(_follow_up_scheduler()) if settings.action_follow_up_scheduler else None
    from app.management import dk_live
    dk_live.load_modules()  # import the DK page builders now, not on the first page request
    yield
    if task:
        task.cancel()
app=FastAPI(title=settings.app_name,version='1.0.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origin_list,allow_credentials=True,allow_methods=['*'],allow_headers=['*'],expose_headers=['X-Process-Time-ms','Server-Timing','X-Request-ID'])
app.add_middleware(RequestContextMiddleware)


@app.exception_handler(DBAPIError)
async def db_busy(request: Request, exc: DBAPIError):
    """A read that waited LOCK_TIMEOUT on a table being bulk-reloaded: answer at once with a clear message
    (SQL Server error 1222) instead of holding the request and its connection."""
    if '1222' in str(exc.orig) or 'Lock request time out' in str(exc.orig):
        return JSONResponse({'detail': 'This data is being reloaded right now. Please try again in a few minutes.'},
                            status_code=503, headers={'Retry-After': '120'})
    logging.getLogger('app').exception('Database error on %s', request.url.path)
    return JSONResponse({'detail': 'Database error.'}, status_code=500)
app.include_router(health_router)
app.include_router(api_router,prefix=settings.api_v1_prefix)
