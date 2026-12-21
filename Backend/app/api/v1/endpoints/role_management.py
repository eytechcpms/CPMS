from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.admin import RoleCreate, RolePermissionAssign, ScopeCreate
from app.management.roles.service import RoleManagementService
from app.services.access_control import require, current_principal, Principal

router = APIRouter(prefix='/roles', tags=['Roles Management'])


@router.get('')
async def list_roles(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:read', 'KPI'))
):
    return await RoleManagementService(db).list_roles_full()


@router.get('/designations')
async def list_designations(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('kpi:read', 'KPI'))
):
    return await RoleManagementService(db).list_designations_full()


@router.get('/modules/me')
async def my_modules(
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(current_principal)
):
    return await RoleManagementService(db).my_modules(p.employee)


@router.post('')
async def create(
    body: RoleCreate,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('role:manage', 'ADMIN'))
):
    o = await RoleManagementService(db).create(body.model_dump())
    return {'id': o.id, **body.model_dump()}


@router.put('/{role_id}/permissions')
async def assign(
    role_id: str,
    body: RolePermissionAssign,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('role:manage', 'ADMIN'))
):
    await RoleManagementService(db).assign_permissions(role_id, body.permission_ids)
    return {'message': 'Permissions assigned'}


@router.post('/{role_id}/scopes')
async def scope(
    role_id: str,
    body: ScopeCreate,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require('role:manage', 'ADMIN'))
):
    o = await RoleManagementService(db).add_scope(role_id, body.model_dump())
    return {'id': o.id}
