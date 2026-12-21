from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.users import UserCreate,UserOut
from app.management.users.service import UserManagementService
from app.repositories.users import UserRepository
from app.services.access_control import require,Principal
router=APIRouter(prefix='/users',tags=['User Management'])
@router.post('',response_model=UserOut)
async def create(body:UserCreate,db:AsyncSession=Depends(get_db),_:Principal=Depends(require('user:manage','USERS'))): return await UserManagementService(db).create(body.model_dump(exclude={'password','role_ids'}),body.password,body.role_ids)
@router.get('')
async def list_users(state_id:str|None=None,designation_code:str|None=None,limit:int=100,offset:int=0,db:AsyncSession=Depends(get_db),_:Principal=Depends(require('user:read','USERS'))):
    items,total=await UserRepository(db).list(state_id,designation_code,limit,offset); return {'items':[UserOut.model_validate(x) for x in items],'total':total,'limit':limit,'offset':offset}
