import enum, uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, Boolean, ForeignKey, Numeric, Date, DateTime, UniqueConstraint, Text, Enum, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin

def uid(): return str(uuid.uuid4())
class Frequency(str, enum.Enum): DAILY='DAILY'; WEEKLY='WEEKLY'; MONTHLY='MONTHLY'; QUARTERLY='QUARTERLY'; YEARLY='YEARLY'
class Polarity(str, enum.Enum): POSITIVE='POSITIVE'; NEGATIVE='NEGATIVE'

class State(Base, TimestampMixin):
    __tablename__='state_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(10), unique=True, index=True); name: Mapped[str]=mapped_column(String(100)); is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class Site(Base, TimestampMixin):
    __tablename__='site_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(30), unique=True); name: Mapped[str]=mapped_column(String(150)); state_id: Mapped[str]=mapped_column(ForeignKey('state_master.id')); is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class Customer(Base, TimestampMixin):
    __tablename__='customer_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(50), unique=True); name: Mapped[str]=mapped_column(String(200)); state_id: Mapped[str|None]=mapped_column(ForeignKey('state_master.id')); site_id: Mapped[str|None]=mapped_column(ForeignKey('site_master.id')); is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class Designation(Base, TimestampMixin):
    """Job designation (CPM, CI, DI, SDI, EH, HR, ...). Drives dashboards, KPIs and hierarchy level."""
    __tablename__='designation_master'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(20), unique=True, index=True)
    name: Mapped[str]=mapped_column(String(100))
    title: Mapped[str]=mapped_column(String(150))
    aliases: Mapped[str|None]=mapped_column(String(500))  # comma-separated names accepted on import
    hierarchy_level: Mapped[int]=mapped_column(Integer, default=0)
    default_view: Mapped[str|None]=mapped_column(String(50))
    allowed_views: Mapped[str]=mapped_column(String(255), default='')  # comma-separated view codes
    badge_color: Mapped[str]=mapped_column(String(50), default='bg-indigo-600')
    default_role_code: Mapped[str]=mapped_column(String(50), default='USER')
    sort_order: Mapped[int]=mapped_column(Integer, default=0)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class Employee(Base, TimestampMixin):
    __tablename__='employee_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    employee_code: Mapped[str]=mapped_column(String(50), unique=True, index=True); username: Mapped[str]=mapped_column(String(100), unique=True, index=True)
    email: Mapped[str]=mapped_column(String(255), unique=True, index=True); full_name: Mapped[str]=mapped_column(String(150)); password_hash: Mapped[str]=mapped_column(String(255))
    designation_code: Mapped[str|None]=mapped_column(ForeignKey('designation_master.code'), index=True)
    manager_id: Mapped[str|None]=mapped_column(ForeignKey('employee_master.id')); state_id: Mapped[str|None]=mapped_column(ForeignKey('state_master.id')); site_id: Mapped[str|None]=mapped_column(ForeignKey('site_master.id')); hierarchy_level: Mapped[int]=mapped_column(default=0); is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    title: Mapped[str|None]=mapped_column(String(20)); gender: Mapped[str|None]=mapped_column(String(20))
    # reporting_manager_id holds the manager's employee code; manager_id is the resolved FK.
    reporting_manager_id: Mapped[str|None]=mapped_column(String(50)); reporting_manager_name: Mapped[str|None]=mapped_column(String(150))
    functional_manager_code: Mapped[str|None]=mapped_column(String(50)); functional_manager_name: Mapped[str|None]=mapped_column(String(150))
    company: Mapped[str|None]=mapped_column(String(150)); business_unit: Mapped[str|None]=mapped_column(String(100))
    function_name: Mapped[str|None]=mapped_column(String(100)); department: Mapped[str|None]=mapped_column(String(100)); sub_department: Mapped[str|None]=mapped_column(String(100)); section: Mapped[str|None]=mapped_column(String(100))
    branch_name: Mapped[str|None]=mapped_column(String(100)); sub_branch_name: Mapped[str|None]=mapped_column(String(100)); region: Mapped[str|None]=mapped_column(String(50))
    project: Mapped[str|None]=mapped_column(String(100)); location: Mapped[str|None]=mapped_column(String(100))
    doj: Mapped[date|None]=mapped_column(Date); dob: Mapped[date|None]=mapped_column(Date); contact_no: Mapped[str|None]=mapped_column(String(30))
    band: Mapped[str|None]=mapped_column(String(50)); grade: Mapped[str|None]=mapped_column(String(50)); position_id: Mapped[str|None]=mapped_column(String(50)); position_status: Mapped[str|None]=mapped_column(String(50))
    last_modified_by: Mapped[str|None]=mapped_column(String(100))
    # HR details from the employee upload (Setup › Master Data lists). function_name holds the Job Role;
    # designation_name the HR designation (Junior Engineer, Manager ...); designation_code stays the system role.
    designation_name: Mapped[str|None]=mapped_column(String(100)); job_description: Mapped[str|None]=mapped_column(String(200))
    nationality: Mapped[str|None]=mapped_column(String(50)); blood_group: Mapped[str|None]=mapped_column(String(10)); country: Mapped[str|None]=mapped_column(String(60))
    employment_type: Mapped[str|None]=mapped_column(String(40)); employment_status: Mapped[str|None]=mapped_column(String(40))

class EmployeeImportBatch(Base, TimestampMixin):
    __tablename__='employee_import_batch'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    file_name: Mapped[str]=mapped_column(String(255))
    mode: Mapped[str]=mapped_column(String(20))
    total_rows: Mapped[int]=mapped_column(Integer, default=0)
    created_count: Mapped[int]=mapped_column(Integer, default=0)
    updated_count: Mapped[int]=mapped_column(Integer, default=0)
    failed_count: Mapped[int]=mapped_column(Integer, default=0)
    warning_count: Mapped[int]=mapped_column(Integer, default=0)
    imported_by: Mapped[str]=mapped_column(String(100))

class Role(Base, TimestampMixin):
    """Access role (ADMIN, FUNCTIONAL_ADMIN, LEADERSHIP, APPROVER, MANAGER, USER). Drives permissions and admin modules."""
    __tablename__='role_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); code: Mapped[str]=mapped_column(String(50), unique=True); name: Mapped[str]=mapped_column(String(100)); description: Mapped[str|None]=mapped_column(String(500)); is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    rank: Mapped[int]=mapped_column(Integer, default=100, server_default='100')  # lower = more privileged; picks the primary role

class ModuleMaster(Base, TimestampMixin):
    __tablename__='module_master'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(80), unique=True, index=True)
    name: Mapped[str]=mapped_column(String(120))
    category: Mapped[str]=mapped_column(String(80))
    view_code: Mapped[str|None]=mapped_column(String(50))
    anchor: Mapped[str|None]=mapped_column(String(80))
    action_type: Mapped[str|None]=mapped_column(String(50))  # e.g. 'open_feed_modal', 'open_add_modal'
    icon: Mapped[str]=mapped_column(String(50), default='LayoutDashboard')
    badge_text: Mapped[str|None]=mapped_column(String(40))
    badge_color: Mapped[str|None]=mapped_column(String(80))
    sort_order: Mapped[int]=mapped_column(Integer, default=0)
    requires_direct_reports: Mapped[bool]=mapped_column(Boolean, default=False)
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class RoleModule(Base):
    __tablename__='role_module'
    role_id: Mapped[str]=mapped_column(ForeignKey('role_master.id'), primary_key=True)
    module_id: Mapped[str]=mapped_column(ForeignKey('module_master.id'), primary_key=True)
    can_view: Mapped[bool]=mapped_column(Boolean, default=True)

class Permission(Base, TimestampMixin):
    __tablename__='permission_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); code: Mapped[str]=mapped_column(String(100), unique=True); module_code: Mapped[str]=mapped_column(String(50)); action: Mapped[str]=mapped_column(String(30)); description: Mapped[str|None]=mapped_column(String(500))

class DesignationModule(Base):
    __tablename__='designation_module'
    designation_id: Mapped[str]=mapped_column(ForeignKey('designation_master.id'), primary_key=True)
    module_id: Mapped[str]=mapped_column(ForeignKey('module_master.id'), primary_key=True)

class RolePermission(Base):
    __tablename__='role_permission'; role_id: Mapped[str]=mapped_column(ForeignKey('role_master.id'), primary_key=True); permission_id: Mapped[str]=mapped_column(ForeignKey('permission_master.id'), primary_key=True)

class RoleScope(Base, TimestampMixin):
    __tablename__='role_scope'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); role_id: Mapped[str]=mapped_column(ForeignKey('role_master.id'))
    module_code: Mapped[str]=mapped_column(String(50), default='*'); state_id: Mapped[str|None]=mapped_column(ForeignKey('state_master.id')); max_hierarchy_level: Mapped[int|None]=mapped_column(); include_subordinates: Mapped[bool]=mapped_column(Boolean, default=False)

class EmployeeRole(Base):
    __tablename__='employee_role'; employee_id: Mapped[str]=mapped_column(ForeignKey('employee_master.id'), primary_key=True); role_id: Mapped[str]=mapped_column(ForeignKey('role_master.id'), primary_key=True)

class KPI(Base, TimestampMixin):
    __tablename__='kpi_master'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); code: Mapped[str]=mapped_column(String(50), unique=True); name: Mapped[str]=mapped_column(String(200)); description: Mapped[str|None]=mapped_column(Text); unit: Mapped[str]=mapped_column(String(30)); frequency: Mapped[Frequency]=mapped_column(Enum(Frequency)); polarity: Mapped[Polarity]=mapped_column(Enum(Polarity)); module_code: Mapped[str]=mapped_column(String(50)); is_active: Mapped[bool]=mapped_column(Boolean, default=True)
    formula: Mapped[str|None]=mapped_column(Text); accountability: Mapped[str|None]=mapped_column(String(100)); scope: Mapped[str|None]=mapped_column(String(10)); parent_code: Mapped[str|None]=mapped_column(String(50))
    horizontal_aggregation: Mapped[str|None]=mapped_column(String(30)); vertical_aggregation: Mapped[str|None]=mapped_column(String(30)); polarity_type: Mapped[str|None]=mapped_column(String(30))
    lower_limit: Mapped[Decimal|None]=mapped_column(Numeric(8,4)); upper_limit: Mapped[Decimal|None]=mapped_column(Numeric(8,4)); in_scorecard: Mapped[bool]=mapped_column(Boolean, default=True)

class KPIDesignation(Base):
    __tablename__='kpi_designation'; kpi_id: Mapped[str]=mapped_column(ForeignKey('kpi_master.id'), primary_key=True); designation_id: Mapped[str]=mapped_column(ForeignKey('designation_master.id'), primary_key=True)

class KPITarget(Base, TimestampMixin):
    __tablename__='kpi_target'; __table_args__=(UniqueConstraint('kpi_id','employee_id','period_start','period_end'),)
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); kpi_id: Mapped[str]=mapped_column(ForeignKey('kpi_master.id')); employee_id: Mapped[str]=mapped_column(ForeignKey('employee_master.id')); target_value: Mapped[Decimal|None]=mapped_column(Numeric(18,4), nullable=True); period_start: Mapped[date]=mapped_column(Date); period_end: Mapped[date]=mapped_column(Date)
    # Individual target: who set it (the person's reporting manager, or an admin) and how. NULL = calculated plan.
    set_by_id: Mapped[str|None]=mapped_column(String(36), nullable=True); set_source: Mapped[str|None]=mapped_column(String(20), nullable=True)  # MANAGER | ADMIN | DUMMY
    set_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True), nullable=True); remarks: Mapped[str|None]=mapped_column(String(500), nullable=True)
    # The person's own plan for the month against that target (entered by the person themself in My plan).
    plan_value: Mapped[Decimal|None]=mapped_column(Numeric(18,4), nullable=True); plan_source: Mapped[str|None]=mapped_column(String(20), nullable=True)  # USER | DUMMY
    plan_set_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True), nullable=True); plan_remarks: Mapped[str|None]=mapped_column(String(500), nullable=True)

class KPIAchievement(Base, TimestampMixin):
    __tablename__='kpi_achievement'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); target_id: Mapped[str]=mapped_column(ForeignKey('kpi_target.id')); achievement_date: Mapped[date]=mapped_column(Date); actual_value: Mapped[Decimal]=mapped_column(Numeric(18,4)); source: Mapped[str]=mapped_column(String(100), default='MANUAL'); remarks: Mapped[str|None]=mapped_column(String(500))

class CircleMaster(Base, TimestampMixin):
    __tablename__='circle_master'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(30), unique=True)
    name: Mapped[str]=mapped_column(String(150))
    state_id: Mapped[str]=mapped_column(ForeignKey('state_master.id'))
    lead_employee_id: Mapped[str|None]=mapped_column(ForeignKey('employee_master.id'))
    target_daily: Mapped[int]=mapped_column(Integer, default=0)
    actual_daily: Mapped[int]=mapped_column(Integer, default=0)
    target_mtd: Mapped[int]=mapped_column(Integer, default=0)
    actual_mtd: Mapped[int]=mapped_column(Integer, default=0)
    run_rate_percent: Mapped[Decimal]=mapped_column(Numeric(6,2), default=Decimal('0'))
    latched_percent: Mapped[Decimal]=mapped_column(Numeric(6,2), default=Decimal('0'))
    old_meters_returned: Mapped[int]=mapped_column(Integer, default=0)
    stations_count: Mapped[int]=mapped_column(Integer, default=0)
    active_installers: Mapped[int]=mapped_column(Integer, default=0)
    status: Mapped[str]=mapped_column(String(30), default='on_track')
    is_active: Mapped[bool]=mapped_column(Boolean, default=True)

class StationGang(Base, TimestampMixin):
    __tablename__='station_gang'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(30), unique=True)
    name: Mapped[str]=mapped_column(String(100))
    site_id: Mapped[str]=mapped_column(ForeignKey('site_master.id'))
    lead_name: Mapped[str]=mapped_column(String(100))
    team_size: Mapped[int]=mapped_column(Integer, default=4)
    today_target: Mapped[int]=mapped_column(Integer, default=35)
    installed: Mapped[int]=mapped_column(Integer, default=0)
    latched: Mapped[int]=mapped_column(Integer, default=0)
    speed: Mapped[str]=mapped_column(String(30), default='6.0 m/hr')
    status: Mapped[str]=mapped_column(String(30), default='active')

class WorkOrder(Base, TimestampMixin):
    __tablename__='work_order'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    order_code: Mapped[str]=mapped_column(String(30), unique=True)
    site_id: Mapped[str]=mapped_column(ForeignKey('site_master.id'))
    employee_id: Mapped[str|None]=mapped_column(ForeignKey('employee_master.id'))
    consumer_id: Mapped[str]=mapped_column(String(50))
    consumer_name: Mapped[str]=mapped_column(String(150))
    address: Mapped[str]=mapped_column(String(300))
    category: Mapped[str]=mapped_column(String(80))
    old_meter_no: Mapped[str]=mapped_column(String(60))
    old_reading: Mapped[str]=mapped_column(String(40))
    new_meter_no: Mapped[str]=mapped_column(String(60))
    new_reading: Mapped[str]=mapped_column(String(40), default='0.0 kWh')
    installer: Mapped[str]=mapped_column(String(120))
    feeder: Mapped[str]=mapped_column(String(80))
    dtr: Mapped[str]=mapped_column(String(80))
    latched: Mapped[bool]=mapped_column(Boolean, default=True)
    signal_strength: Mapped[str]=mapped_column(String(60), default='Strong (-74 dBm)')
    installation_time: Mapped[str]=mapped_column(String(50), default='Just Now')
    status: Mapped[str]=mapped_column(String(80), default='Completed & Latched')
    voltage: Mapped[str]=mapped_column(String(30), default='238.0 V')
    current: Mapped[str]=mapped_column(String(30), default='11.2 A')
    power_factor: Mapped[str]=mapped_column(String(20), default='0.97')
    last_ping: Mapped[str]=mapped_column(String(50), default='2 mins ago')

class RedItem(Base, TimestampMixin):
    __tablename__='red_item'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str]=mapped_column(String(30), unique=True)
    circle_id: Mapped[str|None]=mapped_column(ForeignKey('circle_master.id'))
    site_id: Mapped[str|None]=mapped_column(ForeignKey('site_master.id'))
    owner_employee_id: Mapped[str|None]=mapped_column(ForeignKey('employee_master.id'))
    owner_label: Mapped[str]=mapped_column(String(120))
    title: Mapped[str]=mapped_column(String(255))
    age: Mapped[str]=mapped_column(String(40), default='1 day')
    status: Mapped[str]=mapped_column(String(40), default='In Progress')
    action_note: Mapped[str]=mapped_column(String(400))
    severity: Mapped[str]=mapped_column(String(30), default='high')
    resolved: Mapped[bool]=mapped_column(Boolean, default=False)

class MonthlyFYProgress(Base, TimestampMixin):
    __tablename__='monthly_fy_progress'
    id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid)
    fy_label: Mapped[str]=mapped_column(String(20), default='FY 2026-27')
    month_name: Mapped[str]=mapped_column(String(15))
    month_order: Mapped[int]=mapped_column(Integer)
    target_k: Mapped[int]=mapped_column(Integer)
    actual_k: Mapped[int]=mapped_column(Integer)

class RefreshToken(Base, TimestampMixin):
    __tablename__='refresh_token'; id: Mapped[str]=mapped_column(String(36), primary_key=True, default=uid); employee_id: Mapped[str]=mapped_column(ForeignKey('employee_master.id')); token_hash: Mapped[str]=mapped_column(String(64), unique=True); expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True)); revoked: Mapped[bool]=mapped_column(Boolean, default=False)
