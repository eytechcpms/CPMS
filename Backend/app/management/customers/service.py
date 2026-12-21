from sqlalchemy import select
from app.models.entities import Customer
class CustomerManagementService:
    def __init__(self,db): self.db=db
    async def create(self,data):
        obj=Customer(**data); self.db.add(obj); await self.db.commit(); await self.db.refresh(obj); return obj
    async def list(self): return list((await self.db.scalars(select(Customer).order_by(Customer.name))).all())
