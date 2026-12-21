from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.week_calendar.service import WeekCalendarService
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/week-calendar', tags=['Week Calendar'])


class RuleIn(BaseModel):
    week_start: str = 'DAY1'
    block_days: int = 7
    short_week: str = 'MERGE'
    min_days: int = 4
    weekly_off: list[str] = Field(default_factory=list)


class WeekIn(BaseModel):
    start: str
    end: str
    working_days: int | None = None
    label: str | None = None


class MonthIn(BaseModel):
    weeks: list[WeekIn]


def svc(db, p: Principal) -> WeekCalendarService:
    return WeekCalendarService(db, p.employee, p.permissions)


@router.get('')
async def year_view(year: int | None = None, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Every month of the year with its weeks (custom, or built by the company rule). Readable by every user."""
    return await svc(db, p).year(year or date.today().year)


@router.get('/week-of')
async def week_of(d: str | None = None, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """The reporting week a date falls in (default today), for other modules."""
    try:
        day = date.fromisoformat(d) if d else date.today()
    except ValueError:
        raise HTTPException(422, 'd must be YYYY-MM-DD')
    return await svc(db, p).week_of(day)


@router.get('/months/{ym}')
async def month(ym: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).month(ym)


@router.put('/rule')
async def save_rule(body: RuleIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).save_rule(body.model_dump())


@router.put('/months/{ym}')
async def save_month(ym: str, body: MonthIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).save_month(ym, [w.model_dump() for w in body.weeks])


@router.delete('/months/{ym}')
async def reset_month(ym: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).reset_month(ym)


@router.get('/audit')
async def audit(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).audit()
