from pydantic import BaseModel
from typing import Optional, List, Dict, Any

class LoginRequest(BaseModel):
    username: str
    password: str

class ModuleItem(BaseModel):
    code: str
    name: str
    category: str
    view_code: Optional[str] = None
    anchor: Optional[str] = None
    action_type: Optional[str] = None
    icon: str = 'LayoutDashboard'
    badge_text: Optional[str] = None
    badge_color: Optional[str] = None
    sort_order: int = 0

class UserProfile(BaseModel):
    id: str
    employee_code: str
    username: str
    full_name: str
    email: str
    employee_type: str
    designation_code: Optional[str] = None
    designation_name: Optional[str] = None
    hierarchy_level: int
    role_code: str = ''
    roles: List[Dict[str, str]] = []
    role_title: str
    badge_color: str = 'bg-indigo-600'
    default_view: str
    allowed_views: List[str]
    allowed_modules: List[str]
    modules: List[ModuleItem] = []
    permissions: List[str] = []
    direct_reports: List[str] = []
    reporting_manager_id: Optional[str] = None
    reporting_manager_name: Optional[str] = None
    function_name: Optional[str] = None
    department: Optional[str] = None
    section: Optional[str] = None
    target_summary: Optional[Dict[str, Any]] = None

class DirectoryEmployeeItem(BaseModel):
    id: str
    employee_code: str
    username: str
    full_name: str
    email: str
    employee_type: str
    hierarchy_level: int
    role_code: str
    role_title: str
    badge_color: str
    default_view: str
    allowed_views: List[str]
    section: Optional[str] = None
    reporting_manager_id: Optional[str] = None
    reporting_manager_name: Optional[str] = None
    direct_reports: List[str] = []
    kpi_codes: List[str] = []
    kpi_count: int = 0
    allowed_modules: List[str] = []
    modules: List[ModuleItem] = []
    target_summary: Optional[Dict[str, Any]] = None

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    expires_in: int
    refresh_token: Optional[str] = None
    user: Optional[UserProfile] = None


class RefreshRequest(BaseModel):
    refresh_token: str
