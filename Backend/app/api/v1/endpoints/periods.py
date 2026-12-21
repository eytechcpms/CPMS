"""Reporting periods for the period picker used across the app (Day, Week, Month, Quarter, Half-yearly, Yearly).

GET /periods/resolve?type=WEEK[&key=2026-12-W2][&date=2026-12-07]   the period, its label, dates and prev / next
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.services.access_control import Principal, current_principal
from app.services.periods import TYPES, Periods, public

router = APIRouter(prefix='/periods', tags=['Periods'])


@router.get('/resolve')
async def resolve(type: str = 'MONTH', key: str | None = None, on: str | None = Query(None, alias='date'),
                  db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """`key` picks a period; without it, the period of `date` (default today). Weeks come from the Week calendar."""
    try:
        d = date.fromisoformat(on) if on else None
    except ValueError:
        raise HTTPException(422, 'date must be YYYY-MM-DD')
    return {'types': TYPES, 'period': public(await Periods(db).resolve(type, key, d))}


@router.get('/list')
async def list_periods(type: str = 'MONTH', n: int = Query(12, ge=1, le=60), db: AsyncSession = Depends(get_db),
                       p: Principal = Depends(current_principal)):
    """The current period of the type and the n - 1 before it, newest first (the DK period stepper's drop-down)."""
    from datetime import timedelta
    svc = Periods(db)
    ptype = (type or 'MONTH').upper()
    if ptype not in {t['id'] for t in TYPES}:
        raise HTTPException(422, 'Unknown period type.')
    out, key = [], await svc.key_of(ptype, date.today())
    for _ in range(n):
        a, b, label = await svc._range(ptype, key)
        out.append({'key': key, 'label': label, 'start': a.isoformat(), 'end': b.isoformat(),
                    'current': a <= date.today() <= b})
        key = await svc.key_of(ptype, a - timedelta(days=1))
    return out
