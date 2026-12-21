from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.admin import PermissionCreate
from app.management.permissions.service import PermissionManagementService
from app.services.access_control import require,Principal
router=APIRouter(prefix='/permissions',tags=['Permission Management'])
@router.post('')
async def create(body:PermissionCreate,db:AsyncSession=Depends(get_db),_:Principal=Depends(require('permission:manage','ADMIN'))):
 o=await PermissionManagementService(db).create(body.model_dump()); return {'id':o.id,**body.model_dump()}
