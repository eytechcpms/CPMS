"""Month calendar (Setup > Month Calendar): holidays and working days of each month, for every project or one.

GET    /month-calendar?year=&tender=           the year's months with their working days
GET    /month-calendar/months/{ym}?tender=     one month: days (offs / holidays marked), holidays, working days
POST   /month-calendar/holidays                add (or rename) a holiday {date, name, tender}
DELETE /month-calendar/holidays/{id}           remove a holiday
PUT    /month-calendar/months/{ym}             set / clear the month's working days {tender, working_days, remarks}
POST   /month-calendar/months/{ym}/copy        copy the month's holidays {tender, to_months[], to_tenders[]}
GET    /month-calendar/audit
"""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.month_calendar.service import MonthCalendarService
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/month-calendar', tags=['Month Calendar'])


class HolidayIn(BaseModel):
    date: str
    name: str = Field(..., max_length=120)
    tender: str | None = 'ALL'


class DaysIn(BaseModel):
    tender: str | None = 'ALL'
    working_days: int | None = None
    remarks: str | None = Field(None, max_length=300)


class CopyIn(BaseModel):
    tender: str | None = 'ALL'
    to_months: list[str] = Field(default_factory=list, max_length=24)
    to_tenders: list[str] = Field(default_factory=list, max_length=200)


def _fresh(answer):
    """After a change the DK pages' cached answers are stale: drop them (they are rebuilt with the new days)."""
    from app.api.v1.endpoints.dk import clear_answers
    clear_answers()
    return answer


def svc(db, p: Principal) -> MonthCalendarService:
    return MonthCalendarService(db, p.employee, p.permissions)


@router.get('')
async def year_view(year: int | None = None, tender: str | None = None, db: AsyncSession = Depends(get_db),
                    p: Principal = Depends(current_principal)):
    return await svc(db, p).year(year or date.today().year, tender)


@router.get('/months/{ym}')
async def month(ym: str, tender: str | None = None, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).month(ym, tender)


@router.post('/holidays')
async def add_holiday(body: HolidayIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return _fresh(await svc(db, p).add_holiday(body.tender, body.date, body.name))


@router.delete('/holidays/{hid}')
async def remove_holiday(hid: str, tender: str | None = None, db: AsyncSession = Depends(get_db),
                         p: Principal = Depends(current_principal)):
    return _fresh(await svc(db, p).remove_holiday(hid, tender))


@router.put('/months/{ym}')
async def set_days(ym: str, body: DaysIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return _fresh(await svc(db, p).set_days(ym, body.tender, body.working_days, body.remarks))


@router.post('/months/{ym}/copy')
async def copy(ym: str, body: CopyIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return _fresh(await svc(db, p).copy(ym, body.tender, body.to_months, body.to_tenders))


@router.get('/audit')
async def audit(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).audit()
