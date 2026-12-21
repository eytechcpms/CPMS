from fastapi import APIRouter,Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
router=APIRouter(prefix='/health',tags=['Health'])
@router.get('/live')
async def live(): return {'status':'ok'}
@router.get('/ready')
async def ready(db:AsyncSession=Depends(get_db)):
    value=await db.scalar(text('SELECT 1')); return {'status':'ready','database_test':value}
