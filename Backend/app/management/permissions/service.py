from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import Permission
class PermissionManagementService:
    def __init__(self,db:AsyncSession): self.db=db
    async def create(self,data:dict):
        obj=Permission(**data); self.db.add(obj); await self.db.commit(); await self.db.refresh(obj); return obj
