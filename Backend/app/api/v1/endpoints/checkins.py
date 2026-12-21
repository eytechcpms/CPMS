from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.checkins.service import CheckinService, InboxService
from app.services.access_control import Principal, current_principal, require

router = APIRouter(prefix='/check-ins', tags=['Check-in Management'])
inbox_router = APIRouter(prefix='/inbox', tags=['In-app Notifications'])


class CheckinIn(BaseModel):
    type_code: str | None = None
    checkin_date: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    assignee_ids: list[str] = Field(default_factory=list)
    accepting: bool | None = None
    request_key: str | None = Field(default=None, description='Client idempotency key to prevent duplicate creation')


class AcceptingIn(BaseModel):
    accepting: bool


class CardIn(BaseModel):
    category: str | None = None
    body: str | None = None


class KpiValueIn(BaseModel):
    actual_value: float | str | None = None


def svc(db: AsyncSession, p: Principal) -> CheckinService:
    return CheckinService(db, p.employee, p.permissions)


READ = Depends(require('checkin:read', 'CHECKINS'))


@router.get('/lookups')
async def lookups(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).lookups()


@router.get('')
async def list_checkins(tab: str = Query('created', pattern='^(created|assigned)$'), q: str | None = None,
                        type_code: str | None = None, status: str | None = Query(None, pattern='^(ACCEPTING|CLOSED)$'),
                        db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).list(tab=tab, q=q, type_code=type_code, status=status)


@router.post('', status_code=201)
async def create(body: CheckinIn, db: AsyncSession = Depends(get_db),
                 p: Principal = Depends(require('checkin:create', 'CHECKINS'))):
    return await svc(db, p).create(body.model_dump())


@router.get('/{checkin_id}')
async def detail(checkin_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).detail(checkin_id)


@router.put('/{checkin_id}')
async def update(checkin_id: str, body: CheckinIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).update(checkin_id, body.model_dump(exclude={'request_key'}))


@router.patch('/{checkin_id}/accepting')
async def set_accepting(checkin_id: str, body: AcceptingIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).set_accepting(checkin_id, body.accepting)


@router.delete('/{checkin_id}', status_code=204)
async def delete(checkin_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    await svc(db, p).delete(checkin_id)
    return Response(status_code=204)


@router.post('/{checkin_id}/notifications/retry')
async def retry(checkin_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).retry_notifications(checkin_id)


@router.get('/{checkin_id}/responses/{employee_id}')
async def response(checkin_id: str, employee_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).response(checkin_id, employee_id)


@router.post('/{checkin_id}/responses/{employee_id}/cards', status_code=201)
async def add_card(checkin_id: str, employee_id: str, body: CardIn, db: AsyncSession = Depends(get_db),
                   p: Principal = READ):
    return await svc(db, p).add_card(checkin_id, employee_id, body.model_dump())


@router.put('/cards/{card_id}')
async def update_card(card_id: str, body: CardIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).update_card(card_id, body.model_dump())


@router.delete('/cards/{card_id}')
async def delete_card(card_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).delete_card(card_id)


@router.put('/{checkin_id}/responses/{employee_id}/kpis/{kpi_id}')
async def set_kpi(checkin_id: str, employee_id: str, kpi_id: str, body: KpiValueIn,
                  db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).set_kpi_actual(checkin_id, employee_id, kpi_id, body.actual_value)


@router.post('/{checkin_id}/responses/{employee_id}/submit')
async def submit(checkin_id: str, employee_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).submit(checkin_id, employee_id)


@router.post('/{checkin_id}/responses/{employee_id}/withdraw')
async def withdraw(checkin_id: str, employee_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).withdraw(checkin_id, employee_id)


@inbox_router.get('')
async def inbox(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await InboxService(db, p.employee).list()


@inbox_router.post('/read-all')
async def read_all(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await InboxService(db, p.employee).mark_read()


@inbox_router.post('/{notification_id}/read')
async def read_one(notification_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await InboxService(db, p.employee).mark_read(notification_id)
