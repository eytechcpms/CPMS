from dataclasses import dataclass
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from jwt import InvalidTokenError
from app.core.security import decode_token
from app.db.session import get_db
from app.models.entities import Employee, EmployeeRole, RolePermission, Permission, RoleScope, Role
bearer=HTTPBearer(auto_error=True)

# A person with an admin role gets that role's module access only: their baseline User role is ignored.
OVERRIDING_ROLES={'ADMIN','FUNCTIONAL_ADMIN'}
BASE_ROLE='USER'

def effective_roles(roles:list)->list:
    """Roles (objects with .code) that count for permissions and modules."""
    if any(r.code in OVERRIDING_ROLES for r in roles):
        return [r for r in roles if r.code!=BASE_ROLE]
    return list(roles)

@dataclass
class Principal:
    employee:Employee; permissions:set[str]; scopes:list[RoleScope]; roles:set[str]|None=None
    def has_scope(self,module_code:str,state_id:str|None=None,target_level:int|None=None)->bool:
        for s in self.scopes:
            if s.module_code not in ('*',module_code): continue
            if s.state_id and s.state_id!=state_id: continue
            if s.max_hierarchy_level is not None and target_level is not None and target_level>s.max_hierarchy_level: continue
            return True
        return False

async def current_principal(credentials:HTTPAuthorizationCredentials=Depends(bearer),db:AsyncSession=Depends(get_db)):
    try: user_id=decode_token(credentials.credentials)['sub']
    except (InvalidTokenError,KeyError): raise HTTPException(status.HTTP_401_UNAUTHORIZED,'Invalid or expired token')
    employee=await db.get(Employee,user_id)
    if not employee or not employee.is_active: raise HTTPException(status.HTTP_401_UNAUTHORIZED,'Inactive or missing user')
    active=effective_roles(list((await db.scalars(select(Role).join(EmployeeRole,EmployeeRole.role_id==Role.id)
                                                  .where(EmployeeRole.employee_id==user_id,Role.is_active==True))).all()))
    role_ids=[r.id for r in active]
    permissions=set((await db.scalars(select(Permission.code).join(RolePermission).where(RolePermission.role_id.in_(role_ids)))).all())
    scopes=list((await db.scalars(select(RoleScope).where(RoleScope.role_id.in_(role_ids)))).all())
    roles={r.code for r in active}
    if 'ADMIN' not in roles:  # Admin always keeps everything
        from app.services.user_access import load_overrides, apply_permissions
        permissions=apply_permissions(permissions,await load_overrides(db,user_id))
    return Principal(employee,permissions,scopes,roles)

def require(permission:str,module_code:str):
    async def dependency(p:Principal=Depends(current_principal)):
        if permission not in p.permissions: raise HTTPException(status.HTTP_403_FORBIDDEN,f'Missing permission: {permission}')
        if not p.has_scope(module_code,p.employee.state_id,p.employee.hierarchy_level): raise HTTPException(status.HTTP_403_FORBIDDEN,'Scope denied')
        return p
    return dependency
