from pydantic import BaseModel,ConfigDict,EmailStr
class CustomerCreate(BaseModel): code:str; name:str; state_id:str|None=None; site_id:str|None=None
class CustomerOut(CustomerCreate):
    model_config=ConfigDict(from_attributes=True)
    id:str; is_active:bool
class StateCreate(BaseModel): code:str; name:str
class SiteCreate(BaseModel): code:str; name:str; state_id:str
class EmailRequest(BaseModel): to_email:EmailStr; subject:str; html_content:str
