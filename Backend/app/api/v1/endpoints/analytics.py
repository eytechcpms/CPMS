from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.services import analytics, scorecard
from app.services.access_control import require, Principal
from app.services.kpi_access import KpiAccess

router = APIRouter(prefix='/analytics', tags=['Analytics'])


def _allowed_scope(p: Principal, requested: str) -> str:
    """CPM sees everything; other roles are pinned to their own circle."""
    if p.employee.designation_code == 'CPM':
        return requested
    section = (p.employee.section or '').upper()
    for c in analytics.CIRCLES:
        if section.startswith(c):
            return c
    return requested


def _check(granularity: str, scope: str):
    if granularity not in analytics.GRAINS:
        raise HTTPException(422, f'granularity must be one of {analytics.GRAINS}')
    if scope != 'ALL' and scope not in analytics.CIRCLES:
        raise HTTPException(422, f'scope must be ALL or one of {analytics.CIRCLES}')


@router.get('/scorecard')
async def get_scorecard(
    month: str | None = None,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI')),
):
    from app.services.kpi_access import memo
    return await memo(('score', p.employee.id, month), 120,
                      lambda: scorecard.scorecard(db, p.employee, month, p.roles, p.permissions))


@router.get('/kpi-monthly/{target_id}')
async def get_kpi_monthly(
    target_id: str,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI')),
):
    res = await scorecard.kpi_monthly(db, target_id, p.employee, p.roles, p.permissions)
    if res is None:
        raise HTTPException(404, 'KPI not found')
    return res


async def _visible_metrics(db: AsyncSession, p: Principal) -> set[str]:
    """Metrics whose KPI (or a circle variant like GEN_004.2) the user can access; non-KPI metrics stay visible."""
    acc = await KpiAccess(db).load()
    if KpiAccess.is_full(p.roles, p.permissions):
        return set(analytics.METRICS)
    codes = acc.codes_for(p.employee)
    return {k for k, m in analytics.METRICS.items()
            if not m['kpi_code'] or any(c == m['kpi_code'] or c.startswith(m['kpi_code'] + '.') for c in codes)}


@router.get('/catalog')
async def get_catalog(db: AsyncSession = Depends(get_db), p: Principal = Depends(require('kpi:read', 'KPI'))):
    allowed = _allowed_scope(p, 'ALL')
    visible = await _visible_metrics(db, p)
    return dict(
        granularities=analytics.GRAINS,
        scopes=['ALL', *analytics.CIRCLES] if allowed == 'ALL' else [allowed],
        default_scope=allowed,
        metrics=[m for m in analytics.catalog() if m['key'] in visible],
    )


@router.get('/series')
async def get_series(
    metric: str,
    granularity: str = 'month',
    scope: str = 'ALL',
    start: date | None = None,
    end: date | None = None,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI')),
):
    if metric not in analytics.METRICS:
        raise HTTPException(404, 'Unknown metric')
    if metric not in await _visible_metrics(db, p):
        raise HTTPException(403, 'You do not have access to this KPI')
    _check(granularity, scope)
    return await analytics.series(db, metric, _allowed_scope(p, scope), granularity, start, end)


@router.get('/overview')
async def get_overview(
    granularity: str = 'month',
    scope: str = 'ALL',
    start: date | None = None,
    end: date | None = None,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI')),
):
    _check(granularity, scope)
    sc = _allowed_scope(p, scope)
    visible = await _visible_metrics(db, p)
    return [await analytics.series(db, k, sc, granularity, start, end) for k in analytics.METRICS if k in visible]
