from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.module_access.service import ModuleAccessService
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/module-access', tags=['Module Access Master'])


class RoleAccessIn(BaseModel):
    modules: dict[str, list[str]] = Field(default_factory=dict)


def svc(db, p: Principal) -> ModuleAccessService:
    return ModuleAccessService(db, p.employee, p.permissions)


@router.get('')
async def overview(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).overview()


@router.put('/roles/{role_code}')
async def save_role(role_code: str, body: RoleAccessIn, db: AsyncSession = Depends(get_db),
                    p: Principal = Depends(current_principal)):
    return await svc(db, p).save_role(role_code, body.modules)


@router.get('/people')
async def people(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).people()


@router.get('/people/{emp_id}')
async def person(emp_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).person(emp_id)


class PersonAccessIn(BaseModel):
    # {module code: {'grant': [capabilities], 'deny': [capabilities]}}; an empty entry resets that module to the roles
    modules: dict[str, dict[str, list[str]]] = Field(default_factory=dict)


@router.put('/people/{emp_id}')
async def save_person(emp_id: str, body: PersonAccessIn, db: AsyncSession = Depends(get_db),
                      p: Principal = Depends(current_principal)):
    return await svc(db, p).save_person(emp_id, body.modules)


@router.get('/audit')
async def audit(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    return await svc(db, p).audit()
