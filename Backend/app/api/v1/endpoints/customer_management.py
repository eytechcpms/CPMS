from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.master import CustomerCreate,CustomerOut
from app.management.customers.service import CustomerManagementService
from app.services.access_control import require,Principal
router=APIRouter(prefix='/customers',tags=['Customer Management'])
@router.post('',response_model=CustomerOut)
async def create(body:CustomerCreate,db:AsyncSession=Depends(get_db),_:Principal=Depends(require('customer:manage','CUSTOMERS'))): return await CustomerManagementService(db).create(body.model_dump())
@router.get('',response_model=list[CustomerOut])
async def list_all(db:AsyncSession=Depends(get_db),_:Principal=Depends(require('customer:read','CUSTOMERS'))): return await CustomerManagementService(db).list()
