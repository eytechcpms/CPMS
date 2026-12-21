"""Master Data (Setup › Master Data): the HR lists employee details are picked from.

GET    /master-data                     the lists (tabs) with their counts, and the system roles a Job Role can take
GET    /master-data/{kind}              one list's values, with how many employees use each, and the parent values
POST   /master-data/{kind}              add a value
PUT    /master-data/{kind}/{id}         edit, deactivate or reactivate a value (a rename is carried to the employees)
DELETE /master-data/{kind}/{id}         delete a value nobody uses and nothing sits under

Reading needs master_data:read (or :manage); changes need master_data:manage.
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.masters import service as svc
from app.models.entities import Designation
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/master-data', tags=['Master Data'])


def can(p: Principal, write=False) -> None:
    perms = set(p.permissions)
    if {'master_data:manage', '*'} & perms or (not write and 'master_data:read' in perms):
        return
    raise HTTPException(403, 'You do not have access to change Master Data.' if write else 'You do not have access to Master Data.')


def who(p: Principal) -> str:
    return p.employee.full_name or p.employee.username


class ValueIn(BaseModel):
    name: str
    code: str | None = None
    parent_id: str | None = None
    system_role: str | None = None
    description: str | None = None
    sort_order: int | None = 0
    is_active: bool = True


@router.get('')
async def lists(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    roles = (await db.scalars(select(Designation).where(Designation.is_active == True)  # noqa: E712
                              .order_by(Designation.hierarchy_level, Designation.sort_order))).all()
    return {'lists': await svc.summary(db), 'can_manage': bool({'master_data:manage', '*'} & set(p.permissions)),
            'system_roles': [{'code': d.code, 'name': d.name} for d in roles]}


@router.get('/{kind}')
async def values(kind: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    return await svc.list_kind(db, kind)


@router.post('/{kind}', status_code=201)
async def add(kind: str, body: ValueIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, True)
    return await svc.create(db, kind, body.model_dump(), who(p))


@router.put('/{kind}/{item_id}')
async def edit(kind: str, item_id: str, body: ValueIn, db: AsyncSession = Depends(get_db),
               p: Principal = Depends(current_principal)):
    can(p, True)
    return await svc.update_value(db, kind, item_id, body.model_dump(), who(p))


@router.delete('/{kind}/{item_id}', status_code=204)
async def remove(kind: str, item_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, True)
    await svc.delete_value(db, kind, item_id)
    return Response(status_code=204)
