from datetime import date
from decimal import Decimal
from pydantic import BaseModel, ConfigDict
from app.models.entities import Frequency, Polarity
from app.schemas.auth import ModuleItem


class KPICreate(BaseModel):
    code: str
    name: str
    description: str | None = None
    unit: str
    frequency: Frequency
    polarity: Polarity
    module_code: str
    designation_codes: list[str] = []


class KPIOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    code: str
    name: str
    description: str | None
    unit: str
    frequency: Frequency
    polarity: Polarity
    module_code: str
    is_active: bool
    formula: str | None = None
    accountability: str | None = None
    scope: str | None = None
    parent_code: str | None = None
    horizontal_aggregation: str | None = None
    vertical_aggregation: str | None = None
    polarity_type: str | None = None
    lower_limit: Decimal | None = None
    upper_limit: Decimal | None = None
    in_scorecard: bool = True


class KPIMasterWithRolesOut(KPIOut):
    designations: list[str] = []


class TargetCreate(BaseModel):
    kpi_id: str
    employee_id: str
    target_value: Decimal
    period_start: date
    period_end: date


class AchievementCreate(BaseModel):
    target_id: str
    achievement_date: date
    actual_value: Decimal
    source: str = 'MANUAL'
    remarks: str | None = None


class DashboardItem(BaseModel):
    target_id: str
    kpi_id: str
    kpi_code: str
    kpi_name: str
    description: str | None = None
    unit: str
    frequency: Frequency
    target: Decimal | None = None
    actual: Decimal
    achievement_percent: Decimal | None = None
    polarity: Polarity
    period_start: date
    period_end: date


class HierarchyNode(BaseModel):
    id: str
    employee_code: str
    username: str
    full_name: str
    employee_type: str
    hierarchy_level: int
    role_code: str
    role_title: str
    badge_color: str
    section: str | None = None
    manager_id: str | None = None
    reporting_manager_id: str | None = None
    reporting_manager_name: str | None = None
    direct_reports: list[str] = []
    allowed_views: list[str]
    allowed_modules: list[str]
    modules: list[ModuleItem] = []
    kpis: list[DashboardItem]
