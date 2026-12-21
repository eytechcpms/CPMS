from pydantic import BaseModel, EmailStr, ConfigDict
class UserCreate(BaseModel):
    employee_code: str; username: str; email: EmailStr; full_name: str; password: str; designation_code: str|None=None
    manager_id: str|None=None; state_id: str|None=None; site_id: str|None=None; hierarchy_level: int=0; role_ids: list[str]=[]
class UserOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:str; employee_code:str; username:str; email:EmailStr; full_name:str; designation_code:str|None; manager_id:str|None; state_id:str|None; site_id:str|None; hierarchy_level:int; is_active:bool
