from pydantic import BaseModel
class RoleCreate(BaseModel): code:str; name:str; description:str|None=None
class PermissionCreate(BaseModel): code:str; module_code:str; action:str; description:str|None=None
class RolePermissionAssign(BaseModel): permission_ids:list[str]
class ScopeCreate(BaseModel): module_code:str='*'; state_id:str|None=None; max_hierarchy_level:int|None=None; include_subordinates:bool=False
