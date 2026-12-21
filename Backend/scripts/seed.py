import sys
from pathlib import Path

# Ensure backend root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from app.db.session import SessionLocal
from app.core.security import hash_password
from load_kpi_data import load as load_kpi_data
from app.models.entities import (
    Role, Designation, DesignationModule, ModuleMaster, RoleModule,
    Permission, RolePermission, RoleScope, Employee, EmployeeRole,
    State, Site, KPI, KPITarget, KPIAchievement, Frequency, Polarity,
    CircleMaster, StationGang, WorkOrder, RedItem, MonthlyFYProgress
)
from sqlalchemy import delete
from app.core.config import settings

PERMS = [
    ('user:read', 'USERS', 'read'),
    ('user:manage', 'USERS', 'manage'),
    ('role:manage', 'ADMIN', 'manage'),
    ('permission:manage', 'ADMIN', 'manage'),
    ('kpi:read', 'KPI', 'read'),
    ('kpi:manage', 'KPI', 'manage'),
    ('kpi:assign', 'KPI', 'assign'),
    ('kpi:update', 'KPI', 'update'),
    ('blob:upload', 'DOCUMENTS', 'upload'),
    ('keyvault:read', 'ADMIN', 'read'),
    ('customer:read', 'CUSTOMERS', 'read'),
    ('customer:manage', 'CUSTOMERS', 'manage'),
    ('notification:send', 'NOTIFICATIONS', 'send'),
    ('employee:read', 'EMPLOYEES', 'read'),
    ('employee:manage', 'EMPLOYEES', 'manage'),
    ('employee:import', 'EMPLOYEES', 'import'),
    ('kpi:approve', 'KPI', 'approve'),
    ('action:read', 'ACTIONS', 'read'),
    ('action:create', 'ACTIONS', 'create'),
    ('action:update', 'ACTIONS', 'update'),
    ('action:manage', 'ACTIONS', 'manage'),
    ('checkin:read', 'CHECKINS', 'read'),
    ('checkin:create', 'CHECKINS', 'create'),
    ('checkin:manage', 'CHECKINS', 'manage'),
    ('kpi_library:read', 'KPI_LIBRARY', 'read'),
    ('kpi_library:manage', 'KPI_LIBRARY', 'manage'),
    ('kpi_library:approve', 'KPI_LIBRARY', 'approve'),
    ('kpi_library:export', 'KPI_LIBRARY', 'export'),
    ('kpi_library:request_change', 'KPI_LIBRARY', 'request_change'),
    ('data_api:read', 'KPI_LIBRARY', 'read'),
    ('data_api:manage', 'KPI_LIBRARY', 'manage'),
    ('kpi_access:manage', 'KPI_ACCESS', 'manage'),
    ('kpi_access:delegate', 'KPI_ACCESS', 'delegate'),
    ('kpi_access:delegate_read', 'KPI_ACCESS', 'delegate_read'),
    ('target:set', 'TARGETS', 'set'),
    ('target:read', 'TARGETS', 'read'),
    ('plan:enter', 'TARGETS', 'enter'),
    ('plan:read', 'TARGETS', 'read'),
    ('calendar:manage', 'CALENDAR', 'manage'),
    ('month_calendar:manage', 'CALENDAR', 'manage'),
    ('install_data:read', 'INSTALL', 'read'),
    ('install_data:manage', 'INSTALL', 'manage'),
    ('kpi_call:run', 'KPI_CALL', 'run'),
    ('location:read', 'LOCATION', 'read'),
    ('location:manage', 'LOCATION', 'manage'),
]
ACTION_WORK = ['action:read', 'action:create', 'action:update', 'checkin:read', 'checkin:create', 'kpi_access:delegate', 'target:set', 'plan:enter',
               'kpi_access:delegate_read', 'target:read', 'plan:read']
KL_MAKER = ['kpi_library:read', 'kpi_library:manage', 'kpi_library:export', 'data_api:read', 'data_api:manage', 'kpi_access:manage']
KL_CHECKER = ['kpi_library:read', 'kpi_library:approve', 'kpi_library:export', 'data_api:read']
KL_USER = ['kpi_library:read', 'kpi_library:request_change']

# Access roles: (code, name, description, rank, permission codes ('*' = all))
ROLES_DEF = [
    ('ADMIN', 'Admin', 'Full system administration incl. roles, permissions and Employee Master', 10, ['*']),
    ('FUNCTIONAL_ADMIN', 'Functional Admin', 'Maintains master data (Employee Master) and KPI configuration', 20,
     ['employee:read', 'employee:manage', 'employee:import', 'kpi:read', 'kpi:manage', 'kpi:assign',
      'user:read', 'customer:read', 'location:read', 'location:manage'] + ACTION_WORK + KL_MAKER),
    ('LEADERSHIP', 'Leadership', 'Read-only visibility across all KPIs, dashboards and employees', 30,
     ['kpi:read', 'user:read', 'employee:read', 'customer:read'] + ACTION_WORK + ['action:manage', 'checkin:manage'] + KL_CHECKER),
    ('APPROVER', 'Approver', 'Reviews and approves KPI achievements and targets', 40,
     ['kpi:read', 'kpi:update', 'kpi:approve', 'user:read', 'customer:read'] + ACTION_WORK + KL_CHECKER),
    ('MANAGER', 'Manager', 'Manages team KPIs, targets and customers', 50,
     ['kpi:read', 'kpi:assign', 'kpi:update', 'user:read', 'customer:read', 'customer:manage', 'notification:send']
     + ACTION_WORK + KL_USER),
    ('USER', 'User', 'Standard user (CPM, CI, DI, ...) - own and team dashboards & KPI updates', 60,
     ['kpi:read', 'kpi:update', 'user:read', 'customer:read'] + ACTION_WORK + KL_USER),
]
LEGACY_ROLE_CODES = ('CPM', 'CI_CIRCLE_HEAD', 'SI_STATE_HEAD', 'DI_STATION_HEAD')

# Designations: (code, name, title, aliases, level, default_view, allowed_views, badge, sort)
DESIGNATIONS_DEF = [
    # code stays EH; shown as SH - State Head
    ('EH', 'State Head', 'SH - State Head', 'State Head,SH,Cluster/State Head,Cluster Head,Executive Head,Business Head,EH,Execution Head', 0, 'executive', 'executive,region,station', 'bg-violet-700', 5),
    ('CPM', 'Chief Project Manager', 'CPM - Project Manager', 'Project Manager,Chief Project Manager,Cluster Project Manager,Project Head', 0, 'executive', 'executive,region,station', 'bg-indigo-600', 10),
    ('CI', 'Circle Incharge', 'CI - Circle Incharge Lead', 'Circle In-Charge,Circle Incharge,Circle Head', 1, 'region', 'region,station', 'bg-sky-600', 30),
    ('DI', 'Division Incharge', 'DI - Division Incharge', 'Division In-Charge,Division Incharge,Station Head', 2, 'station', 'station', 'bg-emerald-600', 40),
    ('SDI', 'Sub-Division Incharge', 'SDI - Sub-Division Incharge', 'Sub Division Incharge,Sub-Division In-Charge,SDI', 3, 'station', 'station', 'bg-teal-600', 50),
    ('TECHNICIAN', 'Technician', 'Technician / Installer', 'Installer,Field Technician,Field Engineer', 4, 'station', 'station', 'bg-slate-600', 60),
    ('HR', 'HR Executive', 'HR - Human Resources', 'HR,HR Manager,Human Resources', 2, 'executive', 'executive', 'bg-pink-600', 70),
    ('MIS', 'MIS Executive', 'MIS - MIS & Analytics', 'MIS,MIS Analyst,Data Analyst', 2, 'executive', 'executive', 'bg-cyan-700', 80),
    # Functional job roles (from the GMISP Employee Master "Job Role" column)
    ('OM', 'O&M Incharge', 'O&M - Operation & Maintenance', 'O&M,O&M Incharge,O&M Manager,DI (O&M)', 2, 'executive', 'executive', 'bg-emerald-700', 90),
    ('NOMC', 'NOMC Executive', 'NOMC - Network Operations & Monitoring', 'NOMC,NOMC Executive,NOMC Incharge,NOMC Lead', 2, 'executive', 'executive', 'bg-blue-700', 100),
    ('TECH', 'Technical Expert', 'TECH - Technical Expert (HES/MDM/WFM/RF/IT)', 'Technical Expert,Technical Manager,HES Engineer,MDM Engineer,RF Expert,IT Expert', 2, 'executive', 'executive', 'bg-blue-800', 110),
    ('QA', 'Quality Engineer', 'QA - Quality', 'Quality,Quality Engineer,Quality Incharge,Quality Technician', 2, 'executive', 'executive', 'bg-lime-700', 120),
    ('STORE', 'Store Incharge', 'STORE - Stores', 'Store Executive,Store-In-Charge,Store Incharge,Center Store Manager', 2, 'executive', 'executive', 'bg-yellow-700', 130),
    ('COMM', 'Commercial Executive', 'COMM - Commercial & Billing', 'HO Commercial,Commercial In-charge,Commercial Executive,Billing Engineer,Account Executive', 2, 'executive', 'executive', 'bg-orange-700', 140),
    ('PMG', 'PMG Service Engineer', 'PMG - Project Management Group Service', 'Engineer-PMG-Service,Manager-PMG Service', 2, 'executive', 'executive', 'bg-purple-700', 150),
    ('PMO', 'PMO Executive', 'PMO - Project Management Office', 'PMO,Manager PMO,Executive PMO,HOD-PMO,Project Coordinator', 2, 'executive', 'executive', 'bg-purple-800', 160),
    ('FMS', 'FMS Incharge', 'FMS - Facility Management Services', 'FMS Circle In-charge,FMS Lead,FMS Head', 2, 'executive', 'executive', 'bg-teal-700', 170),
    ('SCM', 'SCM & Contracts', 'SCM - Supply Chain & Contracts', 'Engineer-SCM,Manager-SCM,Contract Executive,Contracts Specialist', 2, 'executive', 'executive', 'bg-stone-600', 180),
    ('SUP', 'Field Supervisor', 'SUP - Field Supervisor', 'Supervisor,Field Supervisor,Field Compliance Officer', 3, 'station', 'station', 'bg-slate-500', 190),
    ('STAFF', 'Staff', 'STAFF - Other Staff', 'Staff,Other', 3, 'executive', 'executive', 'bg-gray-600', 200),
]

# Modules stored in module_master & mapped via role_module
MODULES_DEF = [
    # CPM modules
    ('executive_overview', '12-Month HQ Overview', 'CPM EXECUTIVE HQ', 'executive', None, None, 'LayoutDashboard', 'CPM', 'bg-indigo-500/20 text-indigo-300', 10, False),
    ('national_targets', 'State Targets & Plan', 'CPM EXECUTIVE HQ', 'executive', 'fy-targets', None, 'TrendingUp', 'Plan vs Act', 'bg-emerald-500/20 text-emerald-300', 20, False),
    ('subordinate_management_cpm', 'CPM > CI > DI Hierarchy', 'CPM EXECUTIVE HQ', 'executive', 'hierarchy-section', None, 'GitBranch', 'Hierarchy', 'bg-amber-500/20 text-amber-300', 30, True),
    ('all_si_monitoring', 'Circle Incharges (CI)', 'CIRCLE & KPI GOVERNANCE', 'region', None, None, 'Building2', 'Circles', 'bg-sky-500/20 text-sky-300', 40, False),
    ('kpi_executive', 'CPM KPIs', 'CIRCLE & KPI GOVERNANCE', 'executive', 'cpm-kpi-table', None, 'Activity', '9 KPIs', 'bg-emerald-500/20 text-emerald-300', 50, False),
    ('red_escalation', 'Red Item Escalations', 'CIRCLE & KPI GOVERNANCE', 'region', 'red-items', None, 'AlertTriangle', 'Escalate', 'bg-rose-500 text-white', 60, False),
    ('sub_division_drilldown_cpm', 'Station 04 Cockpit (DI)', 'DIVISION DRILL-DOWN', 'station', None, None, 'Radio', 'Inspect', 'bg-amber-500/20 text-amber-300', 70, False),
    ('daily_feed', 'Daily .DAT Feed Engine', 'SYSTEM INTEGRATION', None, None, 'open_feed_modal', 'Database', '06:15 AM', 'bg-emerald-500/20 text-emerald-300', 80, False),

    # CI modules
    ('regional_targets', 'Circle Scorecard', 'CIRCLE OPERATIONS (CI)', 'region', None, None, 'LayoutDashboard', 'CI', 'bg-sky-500/20 text-sky-300', 110, False),
    ('circle_monitoring', 'Sub-Divisions & Circles', 'CIRCLE OPERATIONS (CI)', 'region', 'stations-list', None, 'Building2', 'Active', 'bg-slate-500/20 text-slate-300', 120, False),
    ('subordinate_management', 'Direct DI Reports', 'CIRCLE OPERATIONS (CI)', 'region', 'ci-subordinates', None, 'Users', 'Team', 'bg-emerald-500/20 text-emerald-300', 130, True),
    ('kpi_regional', 'Circle KPIs', 'KPI & QA GOVERNANCE', 'region', 'ci-kpi-table', None, 'Activity', '4 KPIs', 'bg-emerald-500/20 text-emerald-300', 140, False),
    ('red_ownership', 'Circle Red Bottlenecks', 'KPI & QA GOVERNANCE', 'region', 'red-items', None, 'AlertTriangle', 'Owner', 'bg-rose-500 text-white', 150, False),
    ('sub_division_drilldown', 'Station Drill-Down (DI)', 'DIVISION DISPATCH (DI)', 'station', None, None, 'Radio', 'Station', 'bg-emerald-500/20 text-emerald-300', 160, False),
    ('feed_sync', 'Daily Feed Ingestion', 'DATA SYNC', None, None, 'open_feed_modal', 'RefreshCw', 'Synced', 'bg-emerald-500/20 text-emerald-300', 170, False),

    # DI modules
    ('station_targets', 'Station 04 Overview', 'STATION COCKPIT (DI)', 'station', None, None, 'LayoutDashboard', 'DI', 'bg-emerald-500/20 text-emerald-300', 210, False),
    ('technician_gangs', 'Field Gangs Alpha-Echo', 'STATION COCKPIT (DI)', 'station', 'gangs-section', None, 'Users', '5 Gangs', 'bg-sky-500/20 text-sky-300', 220, False),
    ('work_orders', 'Consumer Work Orders', 'FIELD WORK ORDERS', 'station', 'work-orders', None, 'FileCheck', 'Orders', 'bg-indigo-500/20 text-indigo-300', 230, False),
    ('log_installation', 'Log Meter Installation', 'FIELD WORK ORDERS', None, None, 'open_add_modal', 'PlusCircle', 'Action', 'bg-[#f26522] text-white font-bold', 240, False),
    ('sim_latching', 'Cellular NIC Latching', 'AUDIT & STATION KPIS', 'station', None, None, 'Wifi', '-74 dBm', 'bg-emerald-500/20 text-emerald-300', 250, False),
    ('technician_kpis', 'Assigned KPIs', 'AUDIT & STATION KPIS', 'station', 'station-kpi-table', None, 'ShieldCheck', 'KPIs', 'bg-emerald-500/20 text-emerald-300', 260, False),

    # Workspace modules (granted by role to everyone)
    ('action_tracker', 'Action Tracker', 'WORKSPACE', 'action_tracker', None, None, 'ListChecks', 'Tasks', 'bg-orange-500/20 text-orange-300', 5, False),
    ('check_in', 'Check-in', 'WORKSPACE', 'check_in', None, None, None, 'CalendarCheck', 'Reviews', 'bg-sky-500/20 text-sky-300', 6, False),

    # Administration modules (granted by role)
    ('employee_master', 'Employee Master', 'ADMINISTRATION', 'employee_master', None, None, 'UserCog', 'Master', 'bg-amber-500/20 text-amber-300', 900, False),
    ('kpi_library', 'KPI Library', 'ADMINISTRATION', 'kpi_library', None, None, 'BookOpen', 'Library', 'bg-sky-500/20 text-sky-300', 910, False),
    ('data_apis', 'Data APIs & Formulas', 'ADMINISTRATION', 'data_apis', None, None, 'Plug', 'Engine', 'bg-emerald-500/20 text-emerald-300', 920, False),
    ('kpi_access', 'KPI Access Master', 'ADMINISTRATION', 'kpi_access', None, None, 'KeyRound', 'Access', 'bg-violet-500/20 text-violet-300', 930, False),
    ('week_calendar', 'Week Calendar', 'ADMINISTRATION', 'week_calendar', None, None, 'CalendarDays', 'Weeks', 'bg-teal-500/20 text-teal-300', 935, False),
    ('month_calendar', 'Month Calendar', 'ADMINISTRATION', 'month_calendar', None, None, 'CalendarCheck', 'Holidays', 'bg-teal-500/20 text-teal-300', 936, False),
    ('install_data', 'Installation Data', 'ADMINISTRATION', 'install_data', None, None, 'Database', 'WFM', 'bg-cyan-500/20 text-cyan-300', 925, False),
    ('kpi_call', 'Call KPI', 'ADMINISTRATION', 'kpi_call', None, None, 'PlayCircle', 'KPI', 'bg-orange-500/20 text-orange-300', 927, False),
    ('approvals', 'Approvals', 'WORKSPACE', 'approvals', None, None, 'UserCheck', 'Approve', 'bg-orange-500/20 text-orange-300', 9, False),
    ('role_assignment', 'Role Assignment', 'ADMINISTRATION', 'role_assignment', None, None, 'UserCheck', 'Roles', 'bg-orange-500/20 text-orange-300', 929, False),
    ('role_master', 'Role Master', 'ADMINISTRATION', 'role_master', None, None, 'UserCog', 'Roles', 'bg-orange-500/20 text-orange-300', 928, False),
    ('location_master', 'Location Master', 'ADMINISTRATION', 'location_master', None, None, 'MapPin', 'Masters', 'bg-amber-500/20 text-amber-300', 905, False),
    # Admin only: which modules each role sees and what it may do there
    ('module_access', 'Module Access Master', 'ADMINISTRATION', 'module_access', None, None, 'ShieldCheck', 'Roles', 'bg-rose-500/20 text-rose-300', 940, False),
    # Managers only (requires direct reports): delegate KPI / team visibility to their reporting tree
    ('team_kpi_access', 'Team KPI Access', 'WORKSPACE', 'team_kpi_access', None, None, 'UserCheck', 'Team', 'bg-violet-500/20 text-violet-300', 7, True),
    ('my_plan', 'My Plan', 'WORKSPACE', 'my_plan', None, None, 'ClipboardList', 'Plan', 'bg-orange-500/20 text-orange-300', 4, False),
    ('team_targets', 'Team Targets', 'WORKSPACE', 'team_targets', None, None, 'Crosshair', 'Team', 'bg-violet-500/20 text-violet-300', 8, True),
]

# DK dashboard modules (pages of Genus_dk "Installer Pulse", drawn by the DK UI; data from JSON files in
# Frontend/public/dk-data for now). Code = view code. (code, name, category, sort order). The frontend list is
# Frontend/src/dk/modules/registry.js; keep the two in step.
DK_MODULES = [
    ('dk_centre', 'Command centre', 'DK PERFORMANCE', 300), ('dk_overview', 'Overview', 'DK PERFORMANCE', 301),
    ('dk_briefing', 'Briefing', 'DK PERFORMANCE', 302), ('dk_scoreboard', 'Scoreboard', 'DK PERFORMANCE', 303),
    ('dk_scorecards', 'Scorecards', 'DK PERFORMANCE', 304), ('dk_league', 'League', 'DK PERFORMANCE', 305),
    ('dk_kpi_tree', 'KPI tree', 'DK PERFORMANCE', 306),
    ('dk_mine', 'My performance', 'DK PERFORMANCE', 297), ('dk_mycard', 'My card', 'DK PERFORMANCE', 298),
    ('dk_profile', 'My profile', 'DK PERFORMANCE', 299),
    ('dk_year', 'Year', 'DK PLAN', 310), ('dk_month_plan', 'Month plan', 'DK PLAN', 311), ('dk_next_week', 'Next week', 'DK PLAN', 312),
    ('dk_hindrances', 'Hindrances', 'DK ACTIONS', 320), ('dk_work', 'Work queue', 'DK ACTIONS', 321),
    ('dk_questions', 'Questions', 'DK ACTIONS', 322),
    ('dk_team', 'Team performance', 'DK TEAM', 330), ('dk_people', 'People', 'DK TEAM', 331),
    ('dk_hierarchy', 'Team hierarchy', 'DK TEAM', 332),
    ('dk_quests', 'Quests', 'DK ENGAGEMENT', 340), ('dk_wall', 'Wall', 'DK ENGAGEMENT', 341),
    ('dk_recognition', 'Recognition', 'DK ENGAGEMENT', 342), ('dk_points', 'Points', 'DK ENGAGEMENT', 343),
    ('dk_practices', 'Best practices', 'DK ENGAGEMENT', 344),
    ('dk_figures', 'Figures', 'DK MONTH END', 350), ('dk_money', 'Money', 'DK MONTH END', 351),
    ('dk_scoring', 'Scoring', 'DK MONTH END', 352), ('dk_close', 'Month close', 'DK MONTH END', 353),
]
MODULES_DEF += [(code, name, cat, code, None, None, 'LayoutDashboard', 'DK', 'bg-orange-500/20 text-orange-300', order, False)
                for code, name, cat, order in DK_MODULES]
DK_ALL = [m[0] for m in DK_MODULES]
DK_LINE = [m[0] for m in DK_MODULES if m[2] != 'DK MONTH END']  # month end (money, figures, close) stays with leadership and admins

# Action Tracker configuration: functions and references (function_code None = applies to all functions)
ACTION_FUNCTIONS = [('OPERATIONS', 'Operations'), ('PROJECTS', 'Projects'), ('QUALITY', 'Quality'),
                    ('SALES', 'Sales'), ('PROCUREMENT', 'Procurement'), ('FINANCE', 'Finance'),
                    ('HR', 'HR'), ('MARKETING', 'Marketing'), ('IT', 'IT')]
ACTION_REFERENCES = [('DAY_WISE', 'Day-wise', None), ('WEEKLY', 'Weekly', None), ('MONTHLY', 'Monthly', None),
                     ('QUARTERLY', 'Quarterly', None), ('HALF_YEARLY', 'Half-yearly', None), ('YEARLY', 'Yearly', None),
                     ('MD_REVIEW', 'MD Review', None), ('DISCOM_REVIEW', 'Discom Review', None),
                     ('SITE_AUDIT', 'Site Audit', None), ('VENDOR_REVIEW', 'Vendor Review', None),
                     ('BILLING_REVIEW', 'Billing Review', None)]
# Retired duplicates -> replacement; existing tasks are moved across when the seed runs.
ACTION_REFERENCE_MERGES = {'WEEKLY_REVIEW': 'WEEKLY', 'MONTHLY_REVIEW': 'MONTHLY'}

CPM_MODULES = ['executive_overview', 'national_targets', 'subordinate_management_cpm', 'all_si_monitoring',
               'kpi_executive', 'red_escalation', 'sub_division_drilldown_cpm', 'daily_feed']
CI_MODULES = ['regional_targets', 'circle_monitoring', 'subordinate_management', 'kpi_regional',
              'red_ownership', 'sub_division_drilldown', 'feed_sync']
DI_MODULES = ['station_targets', 'technician_gangs', 'work_orders', 'log_installation', 'sim_latching', 'technician_kpis']

# Dashboards follow the designation
DESIGNATION_MODULE_MAP = {
    'EH': CPM_MODULES, 'CPM': CPM_MODULES, 'CI': CI_MODULES,
    'DI': DI_MODULES, 'SDI': DI_MODULES, 'TECHNICIAN': DI_MODULES,
    'HR': ['executive_overview', 'national_targets'], 'MIS': ['executive_overview', 'national_targets'],
    'SUP': DI_MODULES,
    **{c: ['executive_overview', 'national_targets']
       for c in ('OM', 'NOMC', 'TECH', 'QA', 'STORE', 'COMM', 'PMG', 'PMO', 'FMS', 'SCM', 'STAFF')},
}

# Administration modules follow the access role
ROLE_MODULE_MAP = {
    'ADMIN': ['action_tracker', 'check_in', 'approvals', 'employee_master', 'location_master', 'kpi_library', 'data_apis', 'kpi_access', 'install_data', 'kpi_call', 'week_calendar', 'month_calendar', 'module_access', 'role_master', 'role_assignment', 'team_targets', 'my_plan', *DK_ALL],
    'FUNCTIONAL_ADMIN': ['action_tracker', 'check_in', 'approvals', 'employee_master', 'location_master', 'kpi_library', 'data_apis', 'kpi_access', *DK_ALL],
    'LEADERSHIP': ['action_tracker', 'check_in', 'approvals', 'employee_master', 'kpi_library', 'data_apis', 'team_kpi_access', 'team_targets', 'my_plan', *DK_ALL],
    'APPROVER': ['action_tracker', 'check_in', 'approvals', 'kpi_library', 'data_apis', 'team_kpi_access', 'team_targets', 'my_plan', *DK_LINE],
    'MANAGER': ['action_tracker', 'check_in', 'approvals', 'kpi_library', 'team_kpi_access', 'team_targets', 'my_plan', *DK_LINE],
    'USER': ['action_tracker', 'check_in', 'approvals', 'kpi_library', 'team_kpi_access', 'team_targets', 'my_plan', *DK_LINE],
}

# Check-in types: (code, name, period)
CHECKIN_TYPES = [('WEEKLY_CHECKIN', 'Weekly Check-in', 'WEEKLY'), ('MONTHLY_CHECKIN', 'Monthly Check-in', 'MONTHLY'),
                 ('QUARTERLY_REVIEW', 'Quarterly Business Review', 'QUARTERLY'),
                 ('HALF_YEARLY_REVIEW', 'Half-yearly Review', 'HALF_YEARLY'),
                 ('ANNUAL_REVIEW', 'Annual Performance Review', 'YEARLY'), ('ADHOC_CHECKIN', 'Ad-hoc Check-in', 'ADHOC')]

# K001 - K017 (CPM - Kapil Kulhari, 106034)
CPM_KPIS = [
    ('K001', 'Achieve the monthly meter installation (MI) target as per plan.', 'Monthly smart meter installation plan adherence', 'meters', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('4350000'), Decimal('2640000')),
    ('K002', 'Complete SAT for all installed meters on time.', 'Site Acceptance Test completion within timeline', '%', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('100'), Decimal('96.4')),
    ('K003', 'Ensure timely devolution of installed meters.', 'Handover and devolution of commissioned meters', '%', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('100'), Decimal('94.8')),
    ('K004', 'Keep never-communicating meters below 2%.', 'Percentage of installed meters never communicating', '%', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('2.0'), Decimal('1.4')),
    ('K005', 'Maintain meter uptime SLA as per RFP.', 'Operational meter uptime against RFP benchmark', '%', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('99.0'), Decimal('99.2')),
    ('K006', 'Keep SLA penalties within the allowed limit.', 'SLA penalty exposure percentage', '%', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('1.0'), Decimal('0.45')),
    ('K007', 'Keep inventory days within norms.', 'Average meter inventory holding days', 'days', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('30'), Decimal('26')),
    ('K008', 'Control installation cost per meter within budget.', 'Blended field installation cost per smart meter', 'INR', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('350'), Decimal('332')),
    ('K009', 'Ensure zero gap between WFM and MDM meter counts.', 'Reconciliation gap between WFM and MDM systems', 'meters', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('0'), Decimal('0')),
    ('K010', 'Improve team productivity (MI per person).', 'Average monthly meter installations per technician', 'MI/person', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('120'), Decimal('128')),
    ('K011', 'Submit OPEX & Auxliary invoices on time and follow up on collections.', 'Timely submission and collection tracking of OPEX & Auxiliary invoices', '%', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('100'), Decimal('95.0')),
    ('K012', 'Maintain the project quality index and minimise critical faults.', 'Composite quality index across installations', 'score', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('98.0'), Decimal('97.4')),
    ('K013', 'Ensure zero safety incidents on site.', 'Count of lost-time or reportable site safety incidents', 'incidents', Frequency.MONTHLY, Polarity.NEGATIVE, Decimal('0'), Decimal('0')),
    ('K014', 'Attend monthly progress review with the MD (Discom)', 'Monthly executive progress review attendance with Discom MD', 'reviews', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('1'), Decimal('1')),
    ('K015', 'Attend Weekly/ fortnightly reviews with SEs and close action points.', 'SE review attendance and action-point closure rate', '%', Frequency.WEEKLY, Polarity.POSITIVE, Decimal('100'), Decimal('92.5')),
    ('K016', 'Resolve escalations at AEn level on time.', 'Timely resolution of AEn-level escalations', '%', Frequency.WEEKLY, Polarity.POSITIVE, Decimal('100'), Decimal('95.0')),
    ('K017', 'Submit monthly progress reports to Discom on time.', 'On-time submission of Discom MPR', '%', Frequency.MONTHLY, Polarity.POSITIVE, Decimal('100'), Decimal('100')),
]

# K018 - K032 (CI - Pankaj Pathak 109339, Sampat Ram 108987, Dhan Singh Rajput 109103)
CI_KPIS = [
    ('K018', "Achieve the circle's monthly MI target.", 'Circle / Division monthly meter installation target', 'meters', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K019', 'Complete SAT and devolution within timelines.', 'Timely SAT and devolution closure', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K020', 'Keep never-communicating meters below 2%.', 'Never-communicating meters kept under 2% threshold', '%', Frequency.MONTHLY, Polarity.NEGATIVE),
    ('K021', 'Maintain meter uptime SLA and close non-comm cases on time.', 'Uptime SLA adherence and non-comm ticket closure', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K022', 'Map unmapped meters', 'GIS/consumer mapping of unmapped smart meters', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K023', 'Close NSC, load change and net-meter conversion requests within 3 days.', 'Service request turnaround within 3-day SLA', '%', Frequency.WEEKLY, Polarity.POSITIVE),
    ('K024', 'Close O&M tickets (Non Comm, Never Comm, Unmapped)', 'Closure rate of O&M field tickets', '%', Frequency.WEEKLY, Polarity.POSITIVE),
    ('K025', 'Ensure quality installations with minimal critical faults.', 'Quality installation compliance rate', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K026', 'Ensure safety compliance and PPE use in the field.', 'Field safety and PPE audit compliance', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K027', 'Conduct one training session every month.', 'Monthly field team safety & technical training sessions', 'sessions', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K028', 'Return old meters to Discom stores on time.', 'Legacy dismantled meters returned to Discom stores', '%', Frequency.MONTHLY, Polarity.POSITIVE),
    ('K029', 'Attend weekly reviews with XENs/AEns to resolve field issues.', 'Weekly review attendance and field bottleneck resolution', 'reviews', Frequency.WEEKLY, Polarity.POSITIVE),
    ('K030', 'Coordinate with AROs on billing, consumer data and RC/DC.', 'Billing, consumer master, and RC/DC coordination with AROs', '%', Frequency.WEEKLY, Polarity.POSITIVE),
    ('K031', 'Coordinate daily with JEns for site access, Meter installation and shutdowns.', 'Daily JEn coordination for site access and shutdowns', '%', Frequency.DAILY, Polarity.POSITIVE),
    ('K032', 'Get JMC, Invoices and devolution sign-offs from the Discom on time.', 'Timely JMC, invoice, and devolution sign-off from Discom', '%', Frequency.MONTHLY, Polarity.POSITIVE),
]

CI_ACTUALS = {
    '109339': {
        'K018': (Decimal('120000'), Decimal('94500'), 'Circle 01 MTD Meter Installations'),
        'K019': (Decimal('100'), Decimal('95.2'), 'Circle 01 SAT & Devolution'),
        'K020': (Decimal('2.0'), Decimal('1.6'), 'Circle 01 Never-Comm %'),
        'K021': (Decimal('99.0'), Decimal('98.4'), 'Circle 01 Uptime & Non-Comm SLA'),
        'K022': (Decimal('100'), Decimal('96.0'), 'Circle 01 Unmapped Meters Mapped'),
        'K023': (Decimal('100'), Decimal('93.5'), 'NSC / Load Change / Net-Meter <=3d'),
        'K024': (Decimal('100'), Decimal('91.8'), 'O&M Tickets Closed'),
        'K025': (Decimal('98.0'), Decimal('97.9'), 'Installation Quality Compliance'),
        'K026': (Decimal('100'), Decimal('100'), 'PPE & Safety Audit'),
        'K027': (Decimal('1'), Decimal('1'), 'Monthly Field Training Completed'),
        'K028': (Decimal('100'), Decimal('94.6'), 'Old Meters Returned to Discom'),
        'K029': (Decimal('4'), Decimal('4'), 'Weekly XEN/AEn Reviews Attended'),
        'K030': (Decimal('100'), Decimal('97.0'), 'ARO Billing & RC/DC Coordination'),
        'K031': (Decimal('100'), Decimal('98.0'), 'Daily JEn Coordination'),
        'K032': (Decimal('100'), Decimal('95.0'), 'JMC & Devolution Sign-offs'),
    },
    '108987': {
        'K018': (Decimal('95000'), Decimal('78200'), 'Circle 02 MTD Meter Installations'),
        'K019': (Decimal('100'), Decimal('91.8'), 'Circle 02 SAT & Devolution'),
        'K020': (Decimal('2.0'), Decimal('1.85'), 'Circle 02 Never-Comm %'),
        'K021': (Decimal('99.0'), Decimal('97.5'), 'Circle 02 Uptime & Non-Comm SLA'),
        'K022': (Decimal('100'), Decimal('94.2'), 'Circle 02 Unmapped Meters Mapped'),
        'K023': (Decimal('100'), Decimal('90.0'), 'NSC / Load Change / Net-Meter <=3d'),
        'K024': (Decimal('100'), Decimal('88.5'), 'O&M Tickets Closed'),
        'K025': (Decimal('98.0'), Decimal('96.8'), 'Installation Quality Compliance'),
        'K026': (Decimal('100'), Decimal('100'), 'PPE & Safety Audit'),
        'K027': (Decimal('1'), Decimal('1'), 'Monthly Field Training Completed'),
        'K028': (Decimal('100'), Decimal('92.4'), 'Old Meters Returned to Discom'),
        'K029': (Decimal('4'), Decimal('4'), 'Weekly XEN/AEn Reviews Attended'),
        'K030': (Decimal('100'), Decimal('95.5'), 'ARO Billing & RC/DC Coordination'),
        'K031': (Decimal('100'), Decimal('96.0'), 'Daily JEn Coordination'),
        'K032': (Decimal('100'), Decimal('93.0'), 'JMC & Devolution Sign-offs'),
    },
    '109103': {
        'K018': (Decimal('15000'), Decimal('12450'), 'Station 04 MTD Meter Installations'),
        'K019': (Decimal('100'), Decimal('94.0'), 'Station 04 SAT & Devolution'),
        'K020': (Decimal('2.0'), Decimal('1.3'), 'Station 04 Never-Comm %'),
        'K021': (Decimal('99.0'), Decimal('98.9'), 'Station 04 Uptime & Non-Comm SLA'),
        'K022': (Decimal('100'), Decimal('97.5'), 'Station 04 Unmapped Meters Mapped'),
        'K023': (Decimal('100'), Decimal('96.2'), 'NSC / Load Change / Net-Meter <=3d'),
        'K024': (Decimal('100'), Decimal('94.0'), 'O&M Tickets Closed'),
        'K025': (Decimal('98.0'), Decimal('98.5'), 'Installation Quality Compliance'),
        'K026': (Decimal('100'), Decimal('100'), 'PPE & Safety Audit'),
        'K027': (Decimal('1'), Decimal('1'), 'Monthly Field Training Completed'),
        'K028': (Decimal('100'), Decimal('96.5'), 'Old Meters Returned to Discom'),
        'K029': (Decimal('4'), Decimal('4'), 'Weekly XEN/AEn Reviews Attended'),
        'K030': (Decimal('100'), Decimal('98.0'), 'ARO Billing & RC/DC Coordination'),
        'K031': (Decimal('100'), Decimal('99.0'), 'Daily JEn Coordination'),
        'K032': (Decimal('100'), Decimal('96.0'), 'JMC & Devolution Sign-offs'),
    },
}


async def ensure_role(db, code: str, name: str, description: str, rank: int) -> Role:
    role = await db.scalar(select(Role).where(Role.code == code))
    if not role:
        role = Role(code=code, name=name, description=description, rank=rank)
        db.add(role)
    else:
        role.name, role.description, role.rank, role.is_active = name, description, rank, True
    await db.flush()
    return role


async def ensure_designation(db, code, name, title, aliases, level, default_view, allowed_views, badge, sort) -> Designation:
    d = await db.scalar(select(Designation).where(Designation.code == code))
    if not d:
        d = Designation(code=code)
        db.add(d)
    d.name, d.title, d.aliases, d.hierarchy_level = name, title, aliases, level
    d.default_view, d.allowed_views, d.badge_color, d.sort_order = default_view, allowed_views, badge, sort
    d.default_role_code, d.is_active = 'USER', True
    await db.flush()
    return d


async def upsert_employee(db, *, employee_code: str, username: str, email: str, full_name: str,
                          password: str, designation_code: str | None, hierarchy_level: int,
                          state_id: str, site_id: str | None = None, manager_id: str | None = None,
                          reporting_manager_id: str | None = None, reporting_manager_name: str | None = None,
                          section: str = 'HEAD OFFICE - Rajasthan', department: str = 'Project Operations',
                          position_id: str = 'P001', role_ids: list[str], contact_no: str | None = None,
                          project: str | None = None) -> Employee:
    emp = await db.scalar(select(Employee).where(Employee.employee_code == employee_code))
    pw_hash = hash_password(password)
    if not emp:
        emp = Employee(
            employee_code=employee_code,
            username=username,
            email=email,
            full_name=full_name,
            password_hash=pw_hash,
            designation_code=designation_code,
            manager_id=manager_id,
            state_id=state_id,
            site_id=site_id,
            hierarchy_level=hierarchy_level,
            is_active=True,
            title='Mr.',
            gender='Male',
            reporting_manager_id=reporting_manager_id,
            reporting_manager_name=reporting_manager_name,
            function_name='GMISP - GPIL',
            department=department,
            section=section,
            band='MS 3 Level 1',
            grade='MS 3 Level 1',
            position_id=position_id,
            position_status='Filled',
        )
        db.add(emp)
        await db.flush()
    else:
        emp.username = username
        emp.email = email
        emp.full_name = full_name
        emp.password_hash = pw_hash
        emp.designation_code = designation_code
        emp.manager_id = manager_id
        emp.state_id = state_id
        emp.site_id = site_id
        emp.hierarchy_level = hierarchy_level
        emp.is_active = True
        emp.reporting_manager_id = reporting_manager_id
        emp.reporting_manager_name = reporting_manager_name
        emp.function_name = 'GMISP - GPIL'
        emp.department = department
        emp.section = section
        emp.position_id = position_id
        emp.position_status = 'Filled'
    emp.company = 'Genus Power Infrastructures Ltd.'
    emp.business_unit = 'Smart Metering'
    emp.contact_no = contact_no
    emp.project = project
    emp.region = 'North'
    emp.last_modified_by = 'seed'
    await db.flush()

    await db.execute(delete(EmployeeRole).where(EmployeeRole.employee_id == emp.id))
    for rid in role_ids:
        db.add(EmployeeRole(employee_id=emp.id, role_id=rid))
    await db.flush()
    return emp


async def ensure_target_and_achievement(db, kpi_id: str, employee_id: str, target_value: Decimal,
                                        actual_value: Decimal, period_start: date, period_end: date,
                                        source: str, remarks: str):
    t = await db.scalar(
        select(KPITarget).where(
            KPITarget.employee_id == employee_id,
            KPITarget.kpi_id == kpi_id,
            KPITarget.period_start == period_start,
            KPITarget.period_end == period_end,
        )
    )
    if not t:
        t = KPITarget(
            kpi_id=kpi_id,
            employee_id=employee_id,
            target_value=target_value,
            period_start=period_start,
            period_end=period_end,
        )
        db.add(t)
        await db.flush()
        db.add(KPIAchievement(
            target_id=t.id,
            achievement_date=date.today(),
            actual_value=actual_value,
            source=source,
            remarks=remarks,
        ))
        await db.flush()


async def seed():
    async with SessionLocal() as db:
        # 1. State & Site
        rj_state = await db.scalar(select(State).where(State.code == 'RJ'))
        if not rj_state:
            rj_state = await db.scalar(select(State).where(State.code == 'NR'))
        if not rj_state:
            rj_state = State(code='RJ', name='Rajasthan')
            db.add(rj_state)
        rj_state.name = 'Rajasthan'
        await db.flush()
        from app.management.locations.service import ensure_states
        await ensure_states(db)  # every Indian state / UT for the Location Master

        st04_site = await db.scalar(select(Site).where(Site.code == 'ST-04-MN'))
        if not st04_site:
            st04_site = Site(code='ST-04-MN', name='Station 04 - Metro North Sub-Division', state_id=rj_state.id)
            db.add(st04_site)
            await db.flush()

        # 2. Permissions
        perm_map = {}
        for code, module, action in PERMS:
            p = await db.scalar(select(Permission).where(Permission.code == code))
            if not p:
                p = Permission(code=code, module_code=module, action=action)
                db.add(p)
                await db.flush()
            perm_map[code] = p

        # 3. Remove legacy designation-as-role records (CPM, CI_CIRCLE_HEAD, ...)
        legacy_ids = list((await db.scalars(select(Role.id).where(Role.code.in_(LEGACY_ROLE_CODES)))).all())
        if legacy_ids:
            for model in (RoleModule, RolePermission, RoleScope, EmployeeRole):
                await db.execute(delete(model).where(model.role_id.in_(legacy_ids)))
            await db.execute(delete(Role).where(Role.id.in_(legacy_ids)))
            await db.flush()

        # 4. Access roles + permissions + scopes (hierarchy visibility: own record + reporting tree)
        # Once an admin has changed module access (Module Access Master), keep those choices on re-seed.
        from app.models.module_access import ModuleAccessAudit
        from app.management.module_access.service import MANAGED_PERMS
        customised = bool(await db.scalar(select(ModuleAccessAudit.id).limit(1)))
        role_by_code = {}
        for code, name, desc, rank, perm_codes in ROLES_DEF:
            role = await ensure_role(db, code, name, desc, rank)
            role_by_code[code] = role
            wanted = set(perm_map) if perm_codes == ['*'] else set(perm_codes)
            keep_managed = customised and code != 'ADMIN'
            if keep_managed:
                managed_ids = [perm_map[p].id for p in MANAGED_PERMS if p in perm_map]
                await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id,
                                                              RolePermission.permission_id.notin_(managed_ids)))
                wanted -= MANAGED_PERMS
            else:
                await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
            for pc in wanted:
                db.add(RolePermission(role_id=role.id, permission_id=perm_map[pc].id))
            await db.execute(delete(RoleScope).where(RoleScope.role_id == role.id))
            db.add(RoleScope(role_id=role.id, module_code='*', state_id=None, include_subordinates=True, max_hierarchy_level=None))
        await db.flush()

        # 5. Designations
        desig_by_code = {}
        for row in DESIGNATIONS_DEF:
            desig_by_code[row[0]] = await ensure_designation(db, *row)

        # 6. Module master + designation/role mappings
        mod_map = {}
        for code, name, cat, view_code, anchor, action_type, icon, b_text, b_color, s_order, req_sub in MODULES_DEF:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            if not m:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name = name; m.category = cat; m.view_code = view_code; m.anchor = anchor
            m.action_type = action_type; m.icon = icon; m.badge_text = b_text; m.is_active = True
            m.badge_color = b_color; m.sort_order = s_order; m.requires_direct_reports = req_sub
            await db.flush()
            mod_map[code] = m

        for d_code, mod_codes in DESIGNATION_MODULE_MAP.items():
            d_obj = desig_by_code[d_code]
            await db.execute(delete(DesignationModule).where(DesignationModule.designation_id == d_obj.id))
            for m_code in mod_codes:
                db.add(DesignationModule(designation_id=d_obj.id, module_id=mod_map[m_code].id))
        for r_code, mod_codes in ROLE_MODULE_MAP.items():
            if customised and r_code != 'ADMIN':
                continue
            r_obj = role_by_code[r_code]
            await db.execute(delete(RoleModule).where(RoleModule.role_id == r_obj.id))
            for m_code in mod_codes:
                db.add(RoleModule(role_id=r_obj.id, module_id=mod_map[m_code].id, can_view=True))
        await db.flush()

        # Deactivate legacy demo seed users if present so only real employees show in directory
        for legacy_code in ('CPM-001', 'SI-001', 'DI-001'):
            leg = await db.scalar(select(Employee).where(Employee.employee_code == legacy_code))
            if leg:
                leg.is_active = False

        # 7. Employees. CPM / CI / DI are designations; their access role is USER.
        user_role = role_by_code['USER'].id
        admin = await upsert_employee(
            db, employee_code='ADMIN001', username='admin', email='admin@genuspower.com',
            full_name='System Administrator', password=settings.initial_admin_password, designation_code=None,
            hierarchy_level=0, state_id=rj_state.id, section='Administration', department='IT',
            position_id='P-ADMIN', role_ids=[role_by_code['ADMIN'].id], contact_no='9000000001',
        )
        await upsert_employee(
            db, employee_code='HR0001', username='hr.admin', email='hr.admin@genuspower.com',
            full_name='Neha Sharma', password='HrAdmin@2026', designation_code='HR',
            hierarchy_level=2, state_id=rj_state.id, section='Human Resources', department='Human Resources',
            position_id='P-HR-0001', role_ids=[role_by_code['FUNCTIONAL_ADMIN'].id, user_role], contact_no='9000000002',
        )
        kapil = await upsert_employee(
            db, employee_code='106034', username='kapil.kulhari',
            email='kapil.kulhari@genuspower.com', full_name='Kapil Kulhari',
            password='Kapil@2026', designation_code='CPM',
            hierarchy_level=0, state_id=rj_state.id,
            section='HEAD OFFICE - Rajasthan (All Circles)', position_id='P-CPM-106034',
            role_ids=[user_role], contact_no='9000000010', project='TN95',
        )
        pankaj = await upsert_employee(
            db, employee_code='109339', username='pankaj.pathak',
            email='pankaj.pathak@genuspower.com', full_name='Pankaj Pathak',
            password='Pankaj@2026', designation_code='CI',
            hierarchy_level=1, state_id=rj_state.id,
            manager_id=kapil.id, reporting_manager_id='106034', reporting_manager_name='Kapil Kulhari',
            section='Circle 01 - Jaipur / North Zone', position_id='P-CI-109339',
            role_ids=[user_role], contact_no='9000000011', project='DAUSA',
        )
        sampat = await upsert_employee(
            db, employee_code='108987', username='sampat.ram',
            email='sampat.ram@genuspower.com', full_name='Sampat Ram',
            password='Sampat@2026', designation_code='CI',
            hierarchy_level=1, state_id=rj_state.id,
            manager_id=kapil.id, reporting_manager_id='106034', reporting_manager_name='Kapil Kulhari',
            section='Circle 02 - Ajmer / Central Zone', position_id='P-CI-108987',
            role_ids=[user_role], contact_no='9000000012', project='JCC-SOUTH',
        )
        dhan = await upsert_employee(
            db, employee_code='109103', username='dhan.rajput',
            email='dhan.rajput@genuspower.com', full_name='Dhan Singh Rajput',
            password='Dhan@2026', designation_code='CI',
            hierarchy_level=1, state_id=rj_state.id, site_id=st04_site.id,
            manager_id=kapil.id, reporting_manager_id='106034', reporting_manager_name='Kapil Kulhari',
            section='Circle 03 - Metro North Zone', position_id='P-CI-109103',
            role_ids=[user_role], contact_no='9000000013', project='JCC-NORTH',
        )
        admin.department = 'IT'
        # Independent KPI Library checker (maker-checker): approves KPI versions created by hr.admin / admin.
        await upsert_employee(
            db, employee_code='QA0001', username='kpi.checker', email='kpi.checker@genuspower.com',
            full_name='Rohit Verma', password='Checker@2026', designation_code='MIS',
            hierarchy_level=2, state_id=rj_state.id, section='KPI Governance', department='MIS',
            position_id='P-QA-0001', role_ids=[role_by_code['APPROVER'].id, user_role], contact_no='9000000003',
        )

        # 6. KPI library + source datasets are loaded by scripts/load_kpi_data.py (after commit below)
        await db.flush()

        # 7. Seed Operational Data in DB (Circles, Gangs, Work Orders, Red Items, Monthly FY Progress)
        c1 = await db.scalar(select(CircleMaster).where(CircleMaster.code == 'CI-01'))
        if not c1:
            c1 = CircleMaster(
                code='CI-01', name='Circle 01 - Jaipur / North Zone', state_id=rj_state.id,
                lead_employee_id=pankaj.id, target_daily=850, actual_daily=810,
                target_mtd=120000, actual_mtd=94500, run_rate_percent=Decimal('78.80'),
                latched_percent=Decimal('94.20'), old_meters_returned=3180,
                stations_count=24, active_installers=180, status='on_track'
            )
            db.add(c1); await db.flush()
        c2 = await db.scalar(select(CircleMaster).where(CircleMaster.code == 'CI-02'))
        if not c2:
            c2 = CircleMaster(
                code='CI-02', name='Circle 02 - Ajmer / Central Zone', state_id=rj_state.id,
                lead_employee_id=sampat.id, target_daily=720, actual_daily=695,
                target_mtd=95000, actual_mtd=78200, run_rate_percent=Decimal('82.30'),
                latched_percent=Decimal('92.80'), old_meters_returned=2740,
                stations_count=18, active_installers=145, status='warning'
            )
            db.add(c2); await db.flush()
        c3 = await db.scalar(select(CircleMaster).where(CircleMaster.code == 'CI-03'))
        if not c3:
            c3 = CircleMaster(
                code='CI-03', name='Circle 03 - Metro North Zone', state_id=rj_state.id,
                lead_employee_id=dhan.id, target_daily=0, actual_daily=0,
                target_mtd=15000, actual_mtd=12450, run_rate_percent=Decimal('83.00'),
                latched_percent=Decimal('0'), old_meters_returned=0,
                stations_count=1, active_installers=0, status='on_track'
            )
            db.add(c3)
            await db.flush()
        else:
            c3.name = 'Circle 03 - Metro North Zone'
            c3.lead_employee_id = dhan.id
            c3.target_daily = 0
            c3.actual_daily = 0
            c3.target_mtd = 15000
            c3.actual_mtd = 12450
            c3.run_rate_percent = Decimal('83.00')
            c3.latched_percent = Decimal('0')
            c3.old_meters_returned = 0
            c3.stations_count = 1
            c3.active_installers = 0
            c3.status = 'on_track'

        for g_code, g_name, g_lead, t_size, t_tgt, inst, lat, spd, st in [
            ('G-ALPHA', 'Gang Alpha', 'Ramesh Patel', 5, 40, 38, 37, '7.6 m/hr', 'active'),
            ('G-BRAVO', 'Gang Bravo', 'Sunil Kumar', 4, 35, 34, 33, '6.8 m/hr', 'active'),
            ('G-CHARLIE', 'Gang Charlie', 'Deepak Rao', 4, 35, 31, 28, '5.2 m/hr', 'warning'),
            ('G-DELTA', 'Gang Delta', 'Mohd. Imran', 5, 40, 39, 39, '7.8 m/hr', 'active'),
            ('G-ECHO', 'Gang Echo', 'Karan Joshi', 3, 30, 22, 20, '4.4 m/hr', 'critical_lag'),
        ]:
            if not await db.scalar(select(StationGang).where(StationGang.code == g_code)):
                db.add(StationGang(
                    code=g_code, name=g_name, site_id=st04_site.id, lead_name=g_lead,
                    team_size=t_size, today_target=t_tgt, installed=inst, latched=lat,
                    speed=spd, status=st
                ))

        for wo_code, c_id, c_name, addr, cat, old_m, old_r, new_m, new_r, inst, fdr, dtr, lat, sig, itime, st, v, cur, pf, ping in [
            ('WO-9821', 'CA-2009841', 'Amitabh Sen', 'Plot 42, Pocket B-4, Sector 15, Metro North', 'Domestic (1-Phase)', 'GEN-784912', '4892.4 kWh', 'SM-2026-99410', '0.2 kWh', 'Ramesh Patel (Gang Alpha)', '11kV Feeder 9A', 'DTR-104 (250 kVA)', True, 'Strong (-72 dBm)', '10:42 AM Today', 'Completed & Latched', '238.4 V', '12.8 A', '0.98', '2 mins ago'),
            ('WO-9822', 'CA-2009842', 'Meenakshi Sundaram', 'B-12, Green Residency, Metro North', 'Domestic (1-Phase)', 'LNT-341904', '12410.8 kWh', 'SM-2026-99411', '0.1 kWh', 'Sunil Kumar (Gang Bravo)', '11kV Feeder 9A', 'DTR-104 (250 kVA)', True, 'Good (-81 dBm)', '11:15 AM Today', 'Completed & Latched', '236.1 V', '9.4 A', '0.96', '4 mins ago'),
            ('WO-9823', 'CA-2009843', 'Apex Health Diagnostics', 'SCO 19, Commercial Complex, Sector 15', 'Commercial (3-Phase LT)', 'SEC-908122', '45190.0 kWh', 'SM-3PH-4401', '0.0 kWh', 'Deepak Rao (Gang Charlie)', '11kV Feeder 9A', 'DTR-105 (400 kVA)', False, 'Weak (-108 dBm) - Retrying', '11:50 AM Today', 'Latching In Progress (Red Item)', '412.0 V', '28.5 A', '0.92', 'Failed (No HES Ack)'),
            ('WO-9824', 'CA-2009844', 'Raj Kumar Gupta', 'House No. 341, Main Market Road', 'Domestic (1-Phase)', 'GEN-449102', '8712.3 kWh', 'SM-2026-99412', '0.0 kWh', 'Mohd. Imran (Gang Delta)', '11kV Feeder 9B', 'DTR-108 (250 kVA)', True, 'Excellent (-65 dBm)', '12:30 PM Today', 'Completed & Latched', '240.2 V', '15.1 A', '0.99', '1 min ago'),
            ('WO-9825', 'CA-2009845', 'Simranjeet Kaur', 'Flat 302, Royal Palms, Sector 15', 'Domestic (1-Phase)', 'HPL-551980', '3120.9 kWh', 'Pending Assignment', '-', 'Karan Joshi (Gang Echo)', '11kV Feeder 9B', 'DTR-108 (250 kVA)', False, 'N/A', 'Scheduled 02:30 PM', 'Consumer Premise Locked', '0 V', '0 A', '0.00', 'Never'),
        ]:
            if not await db.scalar(select(WorkOrder).where(WorkOrder.order_code == wo_code)):
                db.add(WorkOrder(
                    order_code=wo_code, site_id=st04_site.id, employee_id=dhan.id,
                    consumer_id=c_id, consumer_name=c_name, address=addr, category=cat,
                    old_meter_no=old_m, old_reading=old_r, new_meter_no=new_m, new_reading=new_r,
                    installer=inst, feeder=fdr, dtr=dtr, latched=lat, signal_strength=sig,
                    installation_time=itime, status=st, voltage=v, current=cur,
                    power_factor=pf, last_ping=ping
                ))

        for r_code, c_obj, s_obj, own_emp, own_lbl, title, age, st, note, sev in [
            ('RED-C1-01', c3.id, st04_site.id, dhan.id, 'Dhan Singh Rajput (Circle 03)', 'Cellular Latching Delay in Ward 12 (Feeder 9A)', '2 days', 'In Progress', 'Deploying high-gain directional antenna & RF repeater booster.', 'high'),
            ('RED-C1-02', c3.id, st04_site.id, dhan.id, 'Dhan Singh Rajput (Circle 03)', 'Consumer Refusal / Locked Premises (4 Sites on Street 4)', '1 day', 'Escalated', 'Official Discom notice served; joint visit planned with JEn.', 'medium'),
            ('RED-C2-01', c2.id, None, sampat.id, 'Sampat Ram (Circle 02)', 'O&M Non-Comm & Unmapped Meter Backlog (K022/K024)', '3 days', 'In Progress', 'Coordinating with ARO & JEn for consumer indexing reconciliation.', 'high'),
        ]:
            existing_red_item = await db.scalar(select(RedItem).where(RedItem.code == r_code))
            if not existing_red_item:
                db.add(RedItem(
                    code=r_code, circle_id=c_obj, site_id=s_obj, owner_employee_id=own_emp,
                    owner_label=own_lbl, title=title, age=age, status=st, action_note=note, severity=sev
                ))
            elif r_code in ('RED-C1-01', 'RED-C1-02'):
                existing_red_item.circle_id = c_obj
                existing_red_item.owner_employee_id = own_emp
                existing_red_item.owner_label = own_lbl

        for m_ord, m_name, tgt_k, act_k in [
            (1, 'Apr', 250, 248), (2, 'May', 280, 282), (3, 'Jun', 310, 305),
            (4, 'Jul', 330, 315), (5, 'Aug', 350, 352), (6, 'Sep', 360, 364),
            (7, 'Oct', 380, 379), (8, 'Nov', 390, 358), (9, 'Dec', 400, 0),
            (10, 'Jan', 420, 0), (11, 'Feb', 430, 0), (12, 'Mar', 450, 0),
        ]:
            if not await db.scalar(select(MonthlyFYProgress).where(MonthlyFYProgress.month_order == m_ord)):
                db.add(MonthlyFYProgress(fy_label='FY 2026-27', month_name=m_name, month_order=m_ord, target_k=tgt_k, actual_k=act_k))

        await db.commit()
        summary = await load_kpi_data(db)
        tasks = await seed_action_tracker(db)
        checkins = await seed_checkins(db)
        library = await seed_kpi_library(db)
        from app.models.kpi_access import DesignationTeamView
        from app.services.kpi_access import DEFAULT_TEAM_VIEW
        for d_code in desig_by_code:
            if not await db.scalar(select(DesignationTeamView).where(DesignationTeamView.designation_code == d_code)):
                db.add(DesignationTeamView(designation_code=d_code, scope=DEFAULT_TEAM_VIEW.get(d_code, 'NONE')))
        await db.commit()
        print('Full DB seed (roles, modules, UI configs, employees, circles, gangs, work orders, red items, FY progress) completed!')
        print('KPI library + source data loaded:', summary)
        print('Action Tracker seeded:', tasks)
        print('Check-ins seeded:', checkins)
        print('KPI Library / Data APIs seeded:', library)


# Data APIs: (code, name, dataset, group_by, filters, measures)
DATA_APIS = [
    ('mi-plan-actual', 'MI plan vs actual by circle', 'mi_plan_actual', 'circle_code', [],
     [{'name': 'plan', 'agg': 'SUM', 'field': 'plan'}, {'name': 'actual', 'agg': 'SUM', 'field': 'actual'}]),
    ('sat-progress', 'SAT plan vs actual', 'sat_progress', None, [],
     [{'name': 'plan', 'agg': 'SUM', 'field': 'plan'}, {'name': 'actual', 'agg': 'SUM', 'field': 'actual'},
      {'name': 'cumulative', 'agg': 'LAST', 'field': 'cumulative'}]),
    ('meter-devolution', 'Old meter devolution (total)', 'meter_devolution', None,
     [{'field': 'meter_type', 'op': 'eq', 'value': 'Total'}],
     [{'name': 'scope', 'agg': 'SUM', 'field': 'scope'}, {'name': 'devolved', 'agg': 'SUM', 'field': 'devolved'},
      {'name': 'gap', 'agg': 'SUM', 'field': 'gap'}]),
    ('never-comm', 'Never-communicating meters', 'never_comm', None, [],
     [{'name': 'cases', 'agg': 'SUM', 'field': 'total_cases'}, {'name': 'total_mi', 'agg': 'SUM', 'field': 'cumulative_mi'},
      {'name': 'percent', 'expr': 'safe_div(cases, total_mi) * 100'}]),
    ('sla-penalty-by-circle', 'SLA penalty % by circle', 'sla_penalty', 'circle_code', [],
     [{'name': 'penalty', 'agg': 'SUM', 'field': 'penalty_pct'}]),
    ('wfm-mdm-sync', 'WFM vs MDM meter counts (all meters)', 'wfm_mdm_sync', None,
     [{'field': 'meter_type', 'op': 'eq', 'value': 'All Meters'}],
     [{'name': 'wfm', 'agg': 'LAST', 'field': 'meters_wfm'}, {'name': 'mdm', 'agg': 'LAST', 'field': 'meters_mdm'},
      {'name': 'gap_l2', 'agg': 'LAST', 'field': 'gap_l2'}]),
    ('installer-productivity', 'Installer productivity by scope', 'installer_productivity_monthly', 'scope', [],
     [{'name': 'valid_mi', 'agg': 'SUM', 'field': 'valid_mi'},
      {'name': 'avg_installers', 'agg': 'LAST', 'field': 'avg_active_installers'},
      {'name': 'mi_per_person', 'agg': 'LAST', 'field': 'mi_per_person'}]),
]
MI_OPS = lambda circle: {'mi_plan': {'api': 'mi-plan-actual', 'measure': 'plan', 'group': circle},  # noqa: E731
                         'mi_actual': {'api': 'mi-plan-actual', 'measure': 'actual', 'group': circle}}
PROD_OPS = lambda scope: {'valid_mi': {'api': 'installer-productivity', 'measure': 'valid_mi', 'group': scope},  # noqa: E731
                          'avg_installers': {'api': 'installer-productivity', 'measure': 'avg_installers', 'group': scope, 'rollup': 'LAST'}}
COUNT_TESTS = lambda p, a, pv, av: [  # noqa: E731
    ('Normal month', 'NORMAL', {p: pv, a: av}, av, False), ('Zero activity', 'BOUNDARY', {p: 0, a: 0}, 0, False),
    ('Actual missing', 'MISSING', {p: pv, a: None}, None, True)]
PROD_TESTS = [('Oct 2026 productivity', 'NORMAL', {'valid_mi': 27519, 'avg_installers': 142.6129}, 192.9629, False),
              ('No installations', 'BOUNDARY', {'valid_mi': 0, 'avg_installers': 10}, 0, False),
              ('Installer count missing', 'MISSING', {'valid_mi': 100, 'avg_installers': None}, None, True),
              ('No active installers', 'ZERO_DEN', {'valid_mi': 5, 'avg_installers': 0}, None, True)]
# code: (category, source_mode, operands, plan_mode, plan_constant, plan_formula, actual_formula, precision, h_agg, v_agg, tests)
KPI_CONFIG = {
    **{f'GEN_001.{i}': ('Installation', 'FORMULA', MI_OPS(c), 'FORMULA', None, 'mi_plan', 'mi_actual', 0, 'SUM', 'NONE',
                        COUNT_TESTS('mi_plan', 'mi_actual', 13671, 6807))
       for i, c in ((1, 'DAUSA'), (2, 'JCC-SOUTH'), (3, 'JCC-NORTH'))},
    'GEN_001': ('Installation', 'ROLLUP', {}, 'FORMULA', None, None, None, 0, 'SUM', 'SUM', []),
    'GEN_002': ('Quality', 'FORMULA', {'sat_plan': {'api': 'sat-progress', 'measure': 'plan'},
                                       'sat_actual': {'api': 'sat-progress', 'measure': 'actual'}},
                'FORMULA', None, 'sat_plan', 'sat_actual', 0, 'SUM', 'NONE', COUNT_TESTS('sat_plan', 'sat_actual', 35000, 30863)),
    'GEN_003': ('Operations', 'FORMULA', {'dev_scope': {'api': 'meter-devolution', 'measure': 'scope'},
                                          'dev_done': {'api': 'meter-devolution', 'measure': 'devolved'}},
                'FORMULA', None, 'dev_scope', 'dev_done', 0, 'LAST', 'NONE', COUNT_TESTS('dev_scope', 'dev_done', 452539, 317753)),
    'GEN_004': ('Quality', 'FORMULA', {'nc_cases': {'api': 'never-comm', 'measure': 'cases'},
                                       'total_mi': {'api': 'never-comm', 'measure': 'total_mi'}},
                'CONSTANT', 2, None, 'nc_cases / total_mi * 100', 4, 'LAST', 'NONE',
                [('80 of 100 meters', 'NORMAL', {'nc_cases': 80, 'total_mi': 100}, 80, False),
                 ('No never-comm cases', 'BOUNDARY', {'nc_cases': 0, 'total_mi': 519503}, 0, False),
                 ('Cases missing', 'MISSING', {'nc_cases': None, 'total_mi': 100}, None, True),
                 ('No meters installed', 'ZERO_DEN', {'nc_cases': 5, 'total_mi': 0}, None, True)]),
    'GEN_005': ('Compliance', 'FORMULA', {'sla_penalty': {'api': 'sla-penalty-by-circle', 'measure': 'penalty', 'rollup': 'AVG'}},
                'CONSTANT', 3, None, 'sla_penalty', 4, 'LAST', 'NONE',
                [('Aug 2026 average', 'NORMAL', {'sla_penalty': 3.3167}, 3.3167, False),
                 ('No penalty', 'BOUNDARY', {'sla_penalty': 0}, 0, False),
                 ('Penalty missing', 'MISSING', {'sla_penalty': None}, None, True)]),
    'GEN_008': ('Operations', 'FORMULA', {'wfm': {'api': 'wfm-mdm-sync', 'measure': 'wfm'},
                                          'mdm': {'api': 'wfm-mdm-sync', 'measure': 'mdm'}},
                'CONSTANT', 0, None, 'wfm - mdm', 0, 'LAST', 'NONE',
                [('Sep 2026 snapshot', 'NORMAL', {'wfm': 481771, 'mdm': 476921}, 4850, False),
                 ('Fully synced', 'BOUNDARY', {'wfm': 100, 'mdm': 100}, 0, False),
                 ('WFM count missing', 'MISSING', {'wfm': None, 'mdm': 5}, None, True)]),
    'GEN_009': ('Productivity', 'FORMULA', PROD_OPS('TN95'), 'NONE', None, None, 'safe_div(valid_mi, avg_installers)', 4,
                'RATIO_OF_SUMS', 'NONE', PROD_TESTS),
    **{f'GEN_009.{i}': ('Productivity', 'FORMULA', PROD_OPS(c), 'NONE', None, None, 'safe_div(valid_mi, avg_installers)', 4,
                        'RATIO_OF_SUMS', 'NONE', PROD_TESTS)
       for i, c in ((1, 'DAUSA'), (2, 'JCC-SOUTH'), (3, 'JCC-NORTH'))},
}


async def seed_kpi_library(db):
    """Data APIs + published v1 of the scorecard KPIs (migrated from the KPI library sheet), then run the engine."""
    import json as _json
    from datetime import datetime, timezone
    from app.models.entities import KPI
    from app.models.kpi_library import DataApi, KpiVersion, KpiTestCase, KpiLibraryAudit
    from app.management.kpi_library.service import config_hash
    from app.management.kpi_library.engine import Engine, rounded
    from app.management.kpi_library.formula import evaluate, MissingOperand, ZeroDenominator
    for code, name, dataset, group_by, filters, measures in DATA_APIS:
        a = await db.scalar(select(DataApi).where(DataApi.code == code)) or DataApi(code=code, created_by='seed')
        a.name, a.dataset, a.group_by = name, dataset, group_by
        a.filters, a.measures, a.is_active, a.updated_by = _json.dumps(filters), _json.dumps(measures), True, 'seed'
        db.add(a)
    await db.flush()
    if await db.scalar(select(KpiVersion.id).limit(1)):
        # The raw loader re-adds feed rows on every seed; the engine replaces them for library-managed KPIs.
        stats = await Engine(db).apply(run_ref='RUN-SEED')
        await db.commit()
        return f'{len(DATA_APIS)} data APIs refreshed (existing KPI versions kept); engine: {stats}'
    emp = {e.employee_code: e for e in (await db.scalars(select(Employee))).all()}
    owners = {'': emp['106034'], '.1': emp['109339'], '.2': emp['108987'], '.3': emp['109103']}
    admin, checker = emp['ADMIN001'], emp['QA0001']
    kpis = {k.code: k for k in (await db.scalars(select(KPI))).all()}
    now = datetime.now(timezone.utc)
    for code, (cat, mode, ops, pmode, pconst, pform, aform, prec, hagg, vagg, tests) in KPI_CONFIG.items():
        k = kpis.get(code)
        if not k:
            continue
        ptype = k.polarity_type or 'Achievement+'
        v = KpiVersion(
            kpi_code=code, version_no=1, status='PUBLISHED', name=k.name, definition=k.description, unit=k.unit,
            category=cat, owner_id=owners['.' + code.split('.')[1] if '.' in code else ''].id,
            frequency=k.frequency.value if k.frequency else 'MONTHLY', effective_from=date(2026, 1, 1),
            source_mode=mode, operands=_json.dumps(ops), plan_mode=pmode,
            plan_constant=Decimal(str(pconst)) if pconst is not None else None, plan_formula=pform, actual_formula=aform,
            precision=prec, rounding='HALF_UP', missing_data_rule='NO_RESULT',
            zero_denominator_rule='NO_RESULT', direction='LOWER' if ptype.endswith('-') else 'HIGHER', polarity_type=ptype,
            lower_limit=k.lower_limit, upper_limit=k.upper_limit, boundary_inclusive=True,
            horizontal_aggregation=hagg, vertical_aggregation=vagg,
            parent_code='GEN_001' if code.startswith('GEN_001.') else None, in_scorecard=k.in_scorecard,
            revision_reason=None, created_by_id=admin.id, submitted_by_id=admin.id, submitted_at=now,
            reviewer_id=checker.id, decided_at=now, decision_remarks='Migrated from KPI library sheet v1',
            published_at=now, publication_ref=f'PUB-{code}-V1-SEED', editors=_json.dumps([admin.id]),
        )
        v.config_hash = config_hash(v)
        v.snapshot = _json.dumps({'config_hash': v.config_hash})
        db.add(v)
        await db.flush()
        for tname, ttype, inputs, expected, none in tests:
            try:
                got = rounded(evaluate(aform, inputs), prec, 'HALF_UP')
            except (MissingOperand, ZeroDenominator):
                got = None
            ok = (got is None) if none else (got is not None and abs(got - expected) <= 10 ** -prec / 2 + 1e-9)
            db.add(KpiTestCase(version_id=v.id, name=tname, case_type=ttype, target='ACTUAL', inputs=_json.dumps(inputs),
                               expected_value=None if none else Decimal(str(expected)), expect_no_result=none,
                               actual_value=None if got is None else Decimal(str(got)), result='PASS' if ok else 'FAIL',
                               run_at=now, config_hash=v.config_hash))
        db.add(KpiLibraryAudit(kpi_code=code, version_id=v.id, actor='seed', action='PUBLISHED',
                               detail='v1 migrated from KPI library sheet; approved by Rohit Verma (checker)'))
    await db.flush()
    stats = await Engine(db).apply(run_ref='RUN-SEED')
    await db.commit()
    return f'{len(DATA_APIS)} data APIs, {len(KPI_CONFIG)} KPI versions; engine: {stats}'


async def seed_checkins(db):
    """Check-in types and two demo check-ins (only when none exist)."""
    from datetime import datetime, timezone
    from app.models.checkin import CheckinType, Checkin, CheckinAssignee, CheckinCard, CheckinActivity
    for i, (code, name, period) in enumerate(CHECKIN_TYPES):
        t = await db.scalar(select(CheckinType).where(CheckinType.code == code)) or CheckinType(code=code)
        t.name, t.period, t.sort_order, t.is_active = name, period, i, True
        db.add(t)
    await db.flush()
    if await db.scalar(select(Checkin.id).limit(1)):
        await db.commit()
        return 'types refreshed (existing check-ins kept)'
    emp = {e.employee_code: e for e in (await db.scalars(select(Employee))).all()}
    kapil, pankaj, sampat, dhan = emp['106034'], emp['109339'], emp['108987'], emp['109103']
    demo = [
        (1, 'MONTHLY_CHECKIN', 'Monthly Check-in · Oct 2026', date(2026, 11, 3), date(2026, 10, 1), date(2026, 10, 31), False),
        (2, 'MONTHLY_CHECKIN', 'Monthly Check-in · Nov 2026', date(2026, 12, 1), date(2026, 11, 1), date(2026, 11, 30), True),
    ]
    cards = {
        pankaj.id: [('HITS', 'Cleared 420 pending installations in DAUSA circle.'),
                    ('IMPROVEMENT', 'MI achievement only 49.8% of plan; gang productivity is low.'),
                    ('PRIORITY', 'Add two gangs in DAUSA and close never-comm backlog.'),
                    ('SUPPORT', 'Need faster meter material dispatch from central stores.')],
        sampat.id: [('HITS', 'Highest MI achievement among circles (66.4%).'),
                    ('PRIORITY', 'Close SAT backlog for JCC-NORTH.')],
    }
    for seq, type_code, name, cdate, ps, pe, accepting in demo:
        c = Checkin(seq=seq, code=f'CHK-{seq:05d}', type_code=type_code, name=name, checkin_date=cdate,
                    period_start=ps, period_end=pe, accepting=accepting, created_by_id=kapil.id, updated_by='seed',
                    closed_at=None if accepting else datetime.now(timezone.utc))
        db.add(c)
        await db.flush()
        for e in (pankaj, sampat, dhan, kapil):
            submitted = seq == 1 and e.id in cards
            db.add(CheckinAssignee(checkin_id=c.id, employee_id=e.id, status='SUBMITTED' if submitted else 'PENDING',
                                   submitted_at=datetime.now(timezone.utc) if submitted else None))
            if seq == 1:
                for cat, body in cards.get(e.id, []):
                    db.add(CheckinCard(checkin_id=c.id, employee_id=e.id, category=cat, body=body, author_id=e.id))
        db.add(CheckinActivity(checkin_id=c.id, actor='seed', action='CREATED', detail=f'{name}; 4 assignee(s)'))
    await db.commit()
    return f'{len(demo)} demo check-ins'


async def seed_action_tracker(db):
    """Functions/references master data and a few demo tasks (only when no tasks exist)."""
    from datetime import timedelta
    from app.models.action_tracker import ActionFunction, ActionReference, ActionTask, ActionTaskPerson, ActionTaskActivity
    for i, (code, name) in enumerate(ACTION_FUNCTIONS):
        f = await db.scalar(select(ActionFunction).where(ActionFunction.code == code)) or ActionFunction(code=code)
        f.name, f.sort_order, f.is_active = name, i, True
        db.add(f)
    for i, (code, name, fn) in enumerate(ACTION_REFERENCES):
        r = await db.scalar(select(ActionReference).where(ActionReference.code == code)) or ActionReference(code=code)
        r.name, r.function_code, r.sort_order, r.is_active = name, fn, i, True
        db.add(r)
    for old, new in ACTION_REFERENCE_MERGES.items():
        for t in (await db.scalars(select(ActionTask).where(ActionTask.reference_code == old))).all():
            t.reference_code = new
        await db.execute(delete(ActionReference).where(ActionReference.code == old))
    await db.flush()
    if await db.scalar(select(ActionTask.id).limit(1)):
        await db.commit()
        return 'master data refreshed (existing tasks kept)'
    emp = {e.employee_code: e for e in (await db.scalars(select(Employee))).all()}
    kapil, pankaj, sampat, dhan = emp['106034'], emp['109339'], emp['108987'], emp['109103']
    t0 = date.today()
    demo = [
        ('Close never-comm backlog in DAUSA', 'Resolve 120 never-communicating meters older than 30 days; coordinate with HES team.',
         'IN_PROGRESS', 'HIGH', 'OPERATIONS', 'WEEKLY', t0 + timedelta(days=5), 'WEEKLY', pankaj, kapil, [pankaj.id], [dhan.id]),
        ('Submit October SAT reports to Discom', 'Compile and submit SAT reports for all meters installed in October.',
         'TODO', 'MEDIUM', 'OPERATIONS', 'DISCOM_REVIEW', t0 + timedelta(days=10), 'BI_WEEKLY', kapil, kapil, [sampat.id, dhan.id], []),
        ('Reconcile WFM vs MDM gap', 'Investigate 4,850 meter gap between WFM and MDM and push missing records.',
         'TODO', 'CRITICAL', 'PROJECTS', 'MD_REVIEW', t0 - timedelta(days=3), 'DAILY', dhan, kapil, [dhan.id], [kapil.id]),
        ('Old meter return to Discom stores', 'Return dismantled meters for JCC-SOUTH and obtain store receipts.',
         'SUBMITTED', 'MEDIUM', 'OPERATIONS', 'MONTHLY', t0 + timedelta(days=2), 'WEEKLY', sampat, kapil, [sampat.id], []),
        ('PPE audit at Station 04', 'Conduct PPE and safety audit for all five gangs.',
         'COMPLETED', 'LOW', 'QUALITY', 'SITE_AUDIT', t0 - timedelta(days=4), 'NONE', dhan, pankaj, [dhan.id], []),
    ]
    for seq, (name, desc, status, pri, fn, ref, td, fu, acc, by, resp, co) in enumerate(demo, 1):
        from app.management.action_tracker.service import next_follow_up, OPEN
        from datetime import datetime, timezone
        t = ActionTask(seq=seq, task_code=f'AT-{seq:06d}', name=name, description=desc, status=status, priority=pri,
                       function_code=fn, reference_code=ref, target_date=td, follow_up=fu,
                       next_follow_up_date=next_follow_up(fu, t0) if status in OPEN else None,
                       accountable_id=acc.id, created_by_id=by.id, updated_by='seed',
                       completed_at=datetime.now(timezone.utc) if status == 'COMPLETED' else None)
        db.add(t)
        await db.flush()
        for e in resp:
            db.add(ActionTaskPerson(task_id=t.id, employee_id=e, role='RESPONSIBLE'))
        for e in co:
            db.add(ActionTaskPerson(task_id=t.id, employee_id=e, role='COOWNER'))
        db.add(ActionTaskActivity(task_id=t.id, actor='seed', action='CREATED', detail=f'Created as {status}'))
    await db.commit()
    return f'{len(demo)} demo tasks'

if __name__ == '__main__':
    asyncio.run(seed())

