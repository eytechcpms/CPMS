import re
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.installations import kpi_call as kc
from app.management.installations.kpi_call_excel import build_call_report
from app.management.week_calendar.service import WeekCalendarService
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/kpi-call', tags=['Call KPI'])
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def can(p: Principal) -> None:
    if not ({'kpi_call:run', 'install_data:read', 'install_data:manage'} & set(p.permissions)):
        raise HTTPException(403, 'You do not have access to Call KPI.')


@router.get('/options')
async def options(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """KPIs that can be called, the places (State > Zone > Project > CI > DI > SDI) and the period types."""
    can(p)
    return {'kpis': await kc.kpi_options(db), 'places': kc.place_options(await kc.geography(db)),
            'periods': [{'id': k, 'label': v} for k, v in kc.PERIODS.items()]}


async def _call(db, p: Principal, kpi, period, on, sel) -> dict:
    can(p)
    period = period.upper()
    if period not in kc.PERIODS:
        raise HTTPException(422, 'period must be one of ' + ', '.join(kc.PERIODS))
    try:
        d = date.fromisoformat(on) if on else date.today()
    except ValueError:
        raise HTTPException(422, 'on must be YYYY-MM-DD')
    week = await WeekCalendarService(db, p.employee, p.permissions).week_of(d) if period == 'WEEK' else None
    res = await kc.call_kpi(db, kpi, sel, period, d, week)
    if res.get('error'):
        raise HTTPException(404 if 'formula' in res['error'] else 422, res['error'])
    return res


def _sel(**kw) -> dict:
    return {k: v for k, v in kw.items() if v}


@router.get('/run')
async def run(kpi: str, period: str = 'MONTH', on: str | None = None, state: str | None = None,
              zone: str | None = None, tender: str | None = None, circle: str | None = None,
              division: str | None = None, subdivision: str | None = None,
              db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Call one KPI for the selected place and the period that contains the date `on` (default today)."""
    return await _call(db, p, kpi, period, on, _sel(state=state, zone=zone, tender=tender, circle=circle,
                                                    division=division, subdivision=subdivision))


@router.get('/export')
async def export(kpi: str, period: str = 'MONTH', on: str | None = None, state: str | None = None,
                 zone: str | None = None, tender: str | None = None, circle: str | None = None,
                 division: str | None = None, subdivision: str | None = None,
                 db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The same call as /run, as an Excel report: KPI, selected filters, result, inputs and the split one level down."""
    sel = _sel(state=state, zone=zone, tender=tender, circle=circle, division=division, subdivision=subdivision)
    res = await _call(db, p, kpi, period, on, sel)
    places = kc.place_options(await kc.geography(db))
    lists = {'state': places['states'], 'zone': places['zones'], 'tender': places['projects'],
             'circle': places['circles'], 'division': places['divisions'], 'subdivision': places['subdivisions']}
    filters = {}
    for k, v in sel.items():
        name = next((o['name'] for o in lists[k] if str(o['code']) == str(v)), None)
        filters[k] = f'{name} ({v})' if name and str(name) != str(v) else str(v)
    who = p.employee.full_name if p.employee else ''
    data = build_call_report(res, filters, who)
    stamp = res['period']['start'][:7] if res['period']['kind'] != 'DAY' else res['period']['start']
    place = re.sub(r'[^A-Za-z0-9_-]+', '_', res['place'])[:40].strip('_') or 'All'
    name = f"CallKPI_{res['kpi']}_{place}_{res['period']['kind'].title()}_{stamp}.xlsx"
    return Response(data, media_type=XLSX, headers={'Content-Disposition': f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
                                                        'Access-Control-Expose-Headers': 'Content-Disposition'})
