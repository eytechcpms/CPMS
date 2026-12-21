from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.approvals.service import Approvals
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/approvals', tags=['Approvals'])


class RaiseIn(BaseModel):
    type: str = 'GENERAL'
    title: str = Field(min_length=3, max_length=200)
    details: str | None = Field(default=None, max_length=4000)
    payload: dict = Field(default_factory=dict)
    priority: str = 'NORMAL'


class ResubmitIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    details: str | None = Field(default=None, max_length=4000)
    payload: dict | None = None


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class ReassignIn(NoteIn):
    employee_code: str


def svc(db, p: Principal) -> Approvals:
    return Approvals(db, p.employee, p.permissions)


@router.get('/options')
async def options(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).options()


@router.get('/counts')
async def counts(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).counts()


@router.get('/people')
async def people(q: str = '', db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return {'people': await svc(db, p).find_people(q)}


@router.get('')
async def list_(scope: str = 'mine', status: str | None = None, type: str | None = None, q: str | None = None,
                db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return {'requests': await svc(db, p).list(scope, status, type, q)}


@router.post('')
async def raise_request(body: RaiseIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).raise_(body.type, body.title, body.details, body.payload, body.priority)


@router.get('/{rid}')
async def detail(rid: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).detail(rid)


@router.post('/{rid}/approve')
async def approve(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).decide(rid, 'approve', body.note)


@router.post('/{rid}/reject')
async def reject(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).decide(rid, 'reject', body.note)


@router.post('/{rid}/return')
async def send_back(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).decide(rid, 'return', body.note)


@router.post('/{rid}/apply')
async def retry_apply(rid: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).retry_apply(rid)


@router.post('/{rid}/resubmit')
async def resubmit(rid: str, body: ResubmitIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).resubmit(rid, body.title, body.details, body.payload, 'NORMAL')


@router.post('/{rid}/cancel')
async def cancel(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).cancel(rid, body.note)


@router.post('/{rid}/comment')
async def comment(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).comment(rid, body.note)


@router.post('/{rid}/reassign')
async def reassign(rid: str, body: ReassignIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).reassign(rid, body.employee_code, body.note)


@router.post('/{rid}/escalate')
async def escalate(rid: str, body: NoteIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).escalate(rid, body.note)
