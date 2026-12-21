from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import Employee, EmployeeRole
class UserRepository:
    def __init__(self, db:AsyncSession): self.db=db
    async def by_username(self, identifier:str):
        clean_id = (identifier or '').strip()
        return await self.db.scalar(
            select(Employee).where(
                (Employee.username == clean_id) | 
                (Employee.employee_code == clean_id) | 
                (Employee.email == clean_id)
            )
        )
    async def by_id(self, user_id:str): return await self.db.get(Employee,user_id)
    async def create(self, employee:Employee, role_ids:list[str]):
        self.db.add(employee); await self.db.flush()
        self.db.add_all([EmployeeRole(employee_id=employee.id,role_id=r) for r in role_ids]); await self.db.commit(); await self.db.refresh(employee); return employee
    async def list(self, state_id=None, designation_code=None, limit=100, offset=0):
        q=select(Employee); cq=select(func.count()).select_from(Employee)
        if state_id: q=q.where(Employee.state_id==state_id); cq=cq.where(Employee.state_id==state_id)
        if designation_code: q=q.where(Employee.designation_code==designation_code); cq=cq.where(Employee.designation_code==designation_code)
        return list((await self.db.scalars(q.limit(limit).offset(offset))).all()), int(await self.db.scalar(cq) or 0)
