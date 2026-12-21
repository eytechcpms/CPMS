import logging, time, uuid
from starlette.middleware.base import BaseHTTPMiddleware

SLOW_MS = 200  # every API answer should be under 200 ms; slower ones are logged with their path
log = logging.getLogger('app.slow')


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = request.headers.get('X-Request-ID', str(uuid.uuid4()))
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            from app.services.kpi_access import KpiAccess
            KpiAccess.invalidate()   # a write may have changed employees / KPIs / access
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Process-Time-ms'] = f'{ms:.2f}'
        if ms > SLOW_MS:
            log.warning('SLOW %s %s %.0f ms', request.method, request.url.path, ms)
        return response
