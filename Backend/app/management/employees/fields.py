"""Employee Master field dictionary and value normalisers.

Single source of truth shared by the Excel template, import parser, export and validation.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime

PREFIXES = ['Mr.', 'Ms.', 'Mrs.', 'Dr.']
REGIONS = ['North', 'South', 'East', 'West', 'Central', 'North-East']
STATUSES = ['Active', 'Inactive']

CODE_RE = re.compile(r'^[A-Z0-9][A-Z0-9_\-/]{2,19}$')
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,149}$")
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')
MOBILE_RE = re.compile(r'^[6-9]\d{9}$')


@dataclass(frozen=True)
class Field:
    key: str
    header: str
    required: bool = False          # required when saving from the Employee Master form
    max_len: int = 100
    example: str = ''
    rule: str = ''
    aliases: tuple = field(default_factory=tuple)
    width: int = 18
    upload_required: bool = False   # required in the employee upload file (the 24 columns HR marked Required)


M = 'Pick from the list (Setup › Master Data › {})'
# The employee upload format: the 24 required columns first, in HR's order, then the optional ones.
FIELDS: list[Field] = [
    Field('employee_code', 'Employee Code', True, 20, '102112', '3-20 chars: letters, digits, - _ /. Unique.', ('empcode', 'employeeid', 'empid'), 15, True),
    Field('full_name', 'Full name', True, 150, 'Chitter Mal Gurjar', "Letters, spaces, . ' - (2-150 chars)", ('name', 'employeename'), 24, True),
    Field('date_of_joining', 'Date of joining', False, 10, '2006-10-03', 'YYYY-MM-DD (or DD-MM-YYYY). Not in the future.', ('doj', 'joiningdate'), 14, True),
    Field('job_role', 'Job Role', False, 100, 'Store Incharge', M.format('Job Role') + '. Its system role (CPM, CI ...) sets dashboards and KPIs.', ('jobrole', 'role_name'), 22, True),
    Field('department', 'Department', True, 100, 'Stores', M.format('Department'), ('dept',), 22, True),
    Field('sub_department', 'Sub department', False, 100, 'Stores', M.format('Sub-department') + '; must belong to the Department', ('subdept', 'subdepartment'), 22, True),
    Field('designation', 'Designation', True, 100, 'Assistant Manager', M.format('Designation'), (), 20, True),
    Field('grade', 'Grade', False, 20, 'MS 2 Level 1', M.format('Grade'), (), 14, True),
    Field('project', 'Project', False, 100, 'JVVNL (GJV-95)', M.format('Project'), (), 18, True),
    Field('state', 'State', True, 100, 'Rajasthan', M.format('State'), (), 14, True),
    Field('work_email', 'Work email', True, 255, 'chittermal.gurjar@genus.in', 'Valid email. Unique. Used as login.', ('email', 'emailid', 'officialemail'), 30, True),
    Field('prefix', 'Prefix', False, 10, 'Mr.', M.format('Prefix'), ('title', 'salutation'), 9, True),
    Field('mobile_number', 'Mobile number', True, 10, '8003329882', '10-digit Indian mobile starting 6-9. Unique.', ('mobile', 'mobileno', 'contactno', 'phone'), 15, True),
    Field('company', 'Company', True, 150, 'Genus Power Infrastructures Limited', M.format('Company'), (), 32, True),
    Field('business_unit', 'Business Unit', False, 100, 'GMISP - GPIL', M.format('Business Unit'), ('bu',), 16, True),
    Field('branch_name', 'Branch name', False, 100, 'HEAD OFFICE', M.format('Branch'), ('branch',), 16, True),
    Field('sub_branch_name', 'Sub Branch name', False, 100, 'HEAD OFFICE - Rajasthan', M.format('Sub Branch') + '; must belong to the Branch', ('subbranch',), 26, True),
    Field('region', 'Regions', False, 50, 'HEAD OFFICE - Rajasthan.', M.format('Region') + '; must belong to the Sub Branch', ('region',), 26, True),
    Field('reporting_manager_code', 'Reporting manager code', False, 20, '108145', 'Employee Code of the reporting manager. Cannot be self.', ('rmcode', 'managercode'), 18, True),
    Field('reporting_manager', 'Reporting manager', False, 150, 'Banit Paul', 'Should match the manager\'s name in master', ('rmname', 'reportingmanagername', 'managername'), 22, True),
    Field('functional_manager_code', 'Functional manager code', False, 20, '103952', 'Employee Code of the functional manager', ('fmcode',), 18, True),
    Field('functional_manager', 'Functional Manager', False, 150, 'Praveen Kumar', '', ('fmname', 'functionalmanagername'), 22, True),
    Field('country', 'Country', False, 60, 'India', M.format('Country'), (), 12, True),
    Field('job_description', 'Job description', False, 200, 'Store Incharge', 'What the person does (blank = the Job Role)', ('jobdesc',), 26, True),
    # optional
    Field('date_of_birth', 'Date of birth', False, 10, '1979-06-30', 'YYYY-MM-DD (or DD-MM-YYYY)', ('dob', 'birthdate'), 14),
    Field('gender', 'Gender', False, 20, 'Male', M.format('Gender'), (), 10),
    Field('blood_group', 'Blood group', False, 10, 'B+', M.format('Blood Group'), ('bloodgroup',), 10),
    Field('nationality', 'Nationality', False, 50, 'Indian', M.format('Nationality'), (), 12),
    Field('employment_type', 'Employment type', False, 40, 'Permanent', M.format('Employment Type'), (), 14),
    Field('employment_status', 'Employment status', False, 40, 'Confirmed', M.format('Employment Status'), (), 14),
    Field('location', 'Location', False, 100, 'Jaipur', '', (), 14),
    Field('roles', 'Roles', False, 200, 'USER', 'Comma-separated access role codes. Blank = the role\'s default.', ('role', 'accessrole'), 18),
    Field('status', 'Status', False, 10, 'Active', 'Active or Inactive (default Active)', (), 10),
]
FIELD_BY_KEY = {f.key: f for f in FIELDS}
REQUIRED_KEYS = [f.key for f in FIELDS if f.required]
UPLOAD_REQUIRED_KEYS = [f.key for f in FIELDS if f.upload_required]
# keys added with the upload format: saved only when the input carries them (the Employee Master form does not
# send them yet, so saving from the form must not blank them)
HR_KEYS = ('job_role', 'job_description', 'country', 'date_of_birth', 'gender', 'blood_group', 'nationality',
           'employment_type', 'employment_status')


def norm_header(h) -> str:
    return re.sub(r'[^a-z0-9]', '', str(h or '').lower())


HEADER_LOOKUP: dict[str, str] = {}
for _f in FIELDS:
    HEADER_LOOKUP[norm_header(_f.header)] = _f.key
    HEADER_LOOKUP[norm_header(_f.key)] = _f.key
    for _a in _f.aliases:
        HEADER_LOOKUP[_a] = _f.key


def clean(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        return (v.date() if isinstance(v, datetime) else v).isoformat()
    s = re.sub(r'\s+', ' ', str(v)).strip()
    return s or None


def norm_code(v) -> str | None:
    s = clean(v)
    return s.upper() if s else None


def norm_prefix(v) -> str | None:
    s = clean(v)
    if not s:
        return None
    key = s.lower().rstrip('.')
    return next((p for p in PREFIXES if p.lower().rstrip('.') == key), s)


def norm_mobile(v) -> str | None:
    s = clean(v)
    if not s:
        return None
    digits = re.sub(r'\D', '', s)
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    return digits


def norm_choice(v, options: list[str]) -> str | None:
    s = clean(v)
    if not s:
        return None
    return next((o for o in options if o.lower() == s.lower()), s)


def parse_date(v) -> date | None:
    if v is None or v == '':
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = clean(v)
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%d-%b-%Y', '%d %b %Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(s)
