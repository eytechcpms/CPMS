from app.models.entities import Employee
from app.repositories.users import UserRepository
from app.core.security import hash_password
class UserManagementService:
    def __init__(self,db): self.repo=UserRepository(db)
    async def create(self,data:dict,password:str,role_ids:list[str]):
        return await self.repo.create(Employee(**data,password_hash=hash_password(password)),role_ids)
