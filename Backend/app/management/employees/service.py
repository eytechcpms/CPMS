"""Employee Master: validation, CRUD and bulk import."""
import re
from dataclasses import dataclass, field
from datetime import date
from fastapi import HTTPException
from sqlalchemy import select, func, or_, and_, delete, case, cast, String
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.models.entities import (
    Employee, EmployeeRole, Role, Designation, State, KPITarget, WorkOrder, RedItem, CircleMaster,
    RefreshToken, EmployeeImportBatch,
)
from app.management.employees.fields import (
    FIELDS, REQUIRED_KEYS, UPLOAD_REQUIRED_KEYS, PREFIXES, REGIONS, STATUSES, CODE_RE, NAME_RE, EMAIL_RE, MOBILE_RE,
    clean, norm_code, norm_prefix, norm_mobile, norm_choice, parse_date,
)
from app.management.masters.kinds import BY_UPLOAD
from app.management.masters.service import MasterIndex, key as mkey

FALLBACK_SYSTEM_ROLE = 'STAFF'   # a new employee whose Job Role has no system role yet
# employee columns set from the upload format's HR fields (key -> Employee attribute)
HR_COLUMNS = {'job_role': 'function_name', 'job_description': 'job_description', 'country': 'country',
              'gender': 'gender', 'blood_group': 'blood_group', 'nationality': 'nationality',
              'employment_type': 'employment_type', 'employment_status': 'employment_status'}

ADMIN_ROLE = 'ADMIN'
MAX_IMPORT_ROWS = 5000
SORTABLE = {
    'employee_code': Employee.employee_code, 'full_name': Employee.full_name, 'designation': Employee.designation_code,
    'department': Employee.department, 'project': Employee.project, 'updated_at': Employee.updated_at,
    'location': Employee.location, 'reporting_manager': Employee.reporting_manager_name, 'status': Employee.is_active,
}


def _key(s: str | None) -> str:
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


@dataclass
class Issue:
    field: str
    message: str

    def as_dict(self):
        return {'field': self.field, 'message': self.message}


@dataclass
class RowResult:
    data: dict = field(default_factory=dict)
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    def err(self, f, m): self.errors.append(Issue(f, m))
    def warn(self, f, m): self.warnings.append(Issue(f, m))


class Lookups:
    """Reference data loaded once per request/import."""

    def __init__(self):
        self.designations: dict[str, Designation] = {}
        self.designation_by_code: dict[str, Designation] = {}
        self.states: dict[str, State] = {}
        self.state_by_id: dict[str, State] = {}
        self.roles: dict[str, Role] = {}
        self.emp_by_code: dict[str, Employee] = {}
        self.emp_by_email: dict[str, Employee] = {}
        self.emp_by_mobile: dict[str, Employee] = {}
        self.emp_by_username: dict[str, Employee] = {}
        self.masters: MasterIndex = MasterIndex()

    @classmethod
    async def load(cls, db: AsyncSession) -> 'Lookups':
        lk = cls()
        lk.masters = await MasterIndex.load(db)
        for d in (await db.scalars(select(Designation).where(Designation.is_active == True))).all():
            lk.designation_by_code[d.code] = d
            for name in [d.code, d.name, *(d.aliases or '').split(',')]:
                if name.strip():
                    lk.designations[_key(name)] = d
        for s in (await db.scalars(select(State).where(State.is_active == True))).all():
            lk.state_by_id[s.id] = s
            for name in (s.code, s.name):
                lk.states[_key(name)] = s
        for r in (await db.scalars(select(Role).where(Role.is_active == True))).all():
            lk.roles[_key(r.code)] = r
            lk.roles[_key(r.name)] = r
        for e in (await db.scalars(select(Employee))).all():
            lk.index(e)
        return lk

    def index(self, e: Employee):
        self.emp_by_code[e.employee_code.upper()] = e
        self.emp_by_email[e.email.lower()] = e
        if e.contact_no:
            self.emp_by_mobile[e.contact_no] = e
        self.emp_by_username[e.username.lower()] = e


def normalise(raw: dict) -> dict:
    """Normalise raw input values (strings, numbers, Excel dates) to canonical form."""
    d = {f.key: clean(raw.get(f.key)) for f in FIELDS}
    # the keys the input carries: only these are saved, so a file without a column (or the Employee Master form,
    # which does not send the HR fields) leaves what is stored alone
    d['_present'] = set(raw)
    d['employee_code'] = norm_code(raw.get('employee_code'))
    d['reporting_manager_code'] = norm_code(raw.get('reporting_manager_code'))
    d['functional_manager_code'] = norm_code(raw.get('functional_manager_code'))
    d['prefix'] = norm_prefix(raw.get('prefix'))
    d['mobile_number'] = norm_mobile(raw.get('mobile_number'))
    d['status'] = norm_choice(raw.get('status'), STATUSES) or 'Active'
    d['date_of_birth'] = raw.get('date_of_birth')
    d['hr_designation'] = clean(raw.get('hr_designation'))   # the Employee Master form sends it apart from the system role
    if d['work_email']:
        d['work_email'] = d['work_email'].lower()
    roles = raw.get('roles')
    if isinstance(roles, (list, tuple)):
        d['roles'] = [str(r).strip() for r in roles if str(r).strip()]
    else:
        d['roles'] = [r.strip() for r in (clean(roles) or '').split(',') if r.strip()]
    d['date_of_joining'] = raw.get('date_of_joining')
    return d


def validate_structure(d: dict, res: RowResult, required: list[str] | None = None):
    """Field-level (structural) validation: presence, format, length, allowed values."""
    for k in (REQUIRED_KEYS if required is None else required):
        if not d.get(k):
            res.err(k, f'{next(f.header for f in FIELDS if f.key == k)} is required')
    for f in FIELDS:
        v = d.get(f.key)
        if isinstance(v, str) and len(v) > f.max_len:
            res.err(f.key, f'{f.header} must be at most {f.max_len} characters')
    if d['employee_code'] and not CODE_RE.match(d['employee_code']):
        res.err('employee_code', 'Employee Code must be 3-20 characters: letters, digits, - _ /')
    for k in ('reporting_manager_code', 'functional_manager_code'):
        if d[k] and not CODE_RE.match(d[k]):
            res.err(k, 'Manager code must be 3-20 characters: letters, digits, - _ /')
    if d['full_name'] and not NAME_RE.match(d['full_name']):
        res.err('full_name', "Full name may contain only letters, spaces, . ' -")
    for k in ('reporting_manager', 'functional_manager'):
        if d[k] and not NAME_RE.match(d[k]):
            res.err(k, "Manager name may contain only letters, spaces, . ' -")
    if d['work_email'] and not EMAIL_RE.match(d['work_email']):
        res.err('work_email', 'Work email is not a valid email address')
    if d['mobile_number'] and not MOBILE_RE.match(d['mobile_number']):
        res.err('mobile_number', 'Mobile number must be a 10-digit Indian mobile starting with 6-9')
    # Prefix and Regions are checked against their Master Data lists in validate_business
    if d['status'] not in STATUSES:
        res.err('status', 'Status must be Active or Inactive')
    try:
        doj = parse_date(d['date_of_joining'])
        if doj and doj > date.today():
            res.err('date_of_joining', 'Date of joining cannot be in the future')
        elif doj and doj.year < 1950:
            res.err('date_of_joining', 'Date of joining looks invalid')
        d['date_of_joining'] = doj
    except ValueError:
        res.err('date_of_joining', 'Date of joining must be YYYY-MM-DD or DD-MM-YYYY')
        d['date_of_joining'] = None
    try:
        dob = parse_date(d['date_of_birth'])
        if dob and (dob > date.today() or dob.year < 1930):
            res.err('date_of_birth', 'Date of birth looks invalid')
        d['date_of_birth'] = dob
    except ValueError:
        res.err('date_of_birth', 'Date of birth must be YYYY-MM-DD or DD-MM-YYYY')
        d['date_of_birth'] = None
    if d['employee_code'] and d['reporting_manager_code'] == d['employee_code']:
        res.err('reporting_manager_code', 'An employee cannot report to themselves')


def check_masters(d: dict, res: RowResult, lk: Lookups, *, strict: bool):
    """Values picked from Setup › Master Data lists: put in the list's spelling, refuse (strict: the upload file) or
    flag (the Employee Master form, which may hold older values) a value the list does not have, and check that a
    sub-department / sub-branch / region sits under the department / branch / sub-branch given with it.
    A list that is still empty is not checked."""
    ix = lk.masters
    for up_key, kind in BY_UPLOAD.items():
        if kind.key in ('state', 'designation') or not d.get(up_key) or not ix.names.get(kind.key):
            continue
        canon = ix.names[kind.key].get(mkey(d[up_key]))
        if canon:
            d[up_key] = canon
            continue
        why = 'is inactive in' if mkey(d[up_key]) in ix.inactive.get(kind.key, ()) else 'is not in'
        msg = f"{kind.label} '{d[up_key]}' {why} the {kind.label} list (Setup › Master Data)"
        (res.err if strict else res.warn)(up_key, msg)
    for child, parent in (('sub_department', 'department'), ('sub_branch_name', 'branch_name'), ('region', 'sub_branch_name')):
        ck, pk = BY_UPLOAD[child].key, BY_UPLOAD[parent].key
        if d.get(child) and d.get(parent) and mkey(d[child]) in ix.parent_of.get(ck, {}):
            under = ix.parent_of[ck][mkey(d[child])]
            if under and mkey(under) != mkey(d[parent]):
                res.warn(child, f"{BY_UPLOAD[child].label} '{d[child]}' belongs to {BY_UPLOAD[parent].label} '{under}', not '{d[parent]}'")
    if not ix.names.get('prefix') and d.get('prefix') and d['prefix'] not in PREFIXES:
        res.err('prefix', f'Prefix must be one of {", ".join(PREFIXES)}')


def resolve_designation(d: dict, res: RowResult, lk: Lookups, *, existing: Employee | None, strict: bool):
    """Two things come from Designation and Job Role:
    - the HR designation (Junior Engineer, Manager ...), from the Designation list, kept in designation_name;
    - the system role (designation_master: CPM, CI, DI ...) that drives dashboards, KPIs and the hierarchy level:
      the Designation when it is a system role itself (Chief General Manager, or a code such as CPM from the form),
      else the Job Role's system role (Master Data › Job Role), else a system role whose name or alias is the Job
      Role. An existing employee with none keeps theirs; a new one gets STAFF, with a warning."""
    ix = lk.masters
    raw, jr = d.get('designation'), d.get('job_role')
    hr = ix.names['designation'].get(mkey(raw)) if raw else None
    sysd = lk.designations.get(_key(raw)) if raw else None
    if raw and not hr and not sysd:
        if ix.names.get('designation'):
            (res.err if strict else res.warn)('designation', f"Designation '{raw}' is not in the Designation list (Setup › Master Data)")
        else:
            res.err('designation', f"Designation '{raw}' does not exist in Designation master")
    if hr:
        d['designation'] = hr
    d['_hr_designation'] = hr
    if 'hr_designation' in d.get('_present', ()):   # the form: HR designation in its own field
        h = d.get('hr_designation')
        canon = ix.names['designation'].get(mkey(h)) if h else None
        if h and not canon and ix.names.get('designation'):
            (res.err if strict else res.warn)('hr_designation', f"Designation '{h}' is not in the Designation list (Setup › Master Data)")
        d['_hr_designation'] = canon or h
    if not sysd and jr:
        code = ix.system_role.get(mkey(jr))
        sysd = lk.designation_by_code.get(code) if code else lk.designations.get(_key(jr))
    if not sysd and existing and existing.designation_code:
        sysd = lk.designation_by_code.get(existing.designation_code)
    if not sysd and (raw or jr):
        sysd = lk.designation_by_code.get(FALLBACK_SYSTEM_ROLE)
        res.warn('job_role', f"Job Role '{jr or raw}' has no system role, so {FALLBACK_SYSTEM_ROLE} is used. "
                             'Set it in Setup › Master Data › Job Role.')
    d['_designation'] = sysd
    return sysd


def validate_business(d: dict, res: RowResult, lk: Lookups, *, existing: Employee | None,
                      batch_codes: dict[str, dict] | None = None, actor_is_admin: bool = True, strict: bool = False):
    """Business validation against master data and other employees. strict: the upload file (a value not in a
    Master Data list is an error); otherwise the Employee Master form (a warning)."""
    batch_codes = batch_codes or {}
    me_id = existing.id if existing else None

    check_masters(d, res, lk, strict=strict)
    desig = resolve_designation(d, res, lk, existing=existing, strict=strict)

    state = lk.states.get(_key(d['state'])) if d['state'] else None
    if d['state'] and not state:
        res.err('state', f"State '{d['state']}' does not exist in State master")
    d['_state'] = state

    roles = []
    for r in d['roles']:
        role = lk.roles.get(_key(r))
        if not role:
            res.err('roles', f"Role '{r}' does not exist")
        else:
            roles.append(role)
    if any(r.code == ADMIN_ROLE for r in roles) and not actor_is_admin:
        res.err('roles', 'Only an Administrator can grant the ADMIN role')
    d['_roles'] = roles

    for key, index, label in (('work_email', lk.emp_by_email, 'Work email'),
                              ('mobile_number', lk.emp_by_mobile, 'Mobile number')):
        other = index.get(d[key]) if d[key] else None
        if other and other.id != me_id and other.employee_code != d['employee_code']:
            res.err(key, f'{label} is already used by employee {other.employee_code} ({other.full_name})')

    if existing and d['status'] == 'Inactive' and existing.is_active:
        if any(e.manager_id == existing.id and e.is_active for e in lk.emp_by_code.values()):
            res.err('status', 'Cannot deactivate: employee has active direct reports. Reassign them first.')

    for code_key, name_key, label in (('reporting_manager_code', 'reporting_manager', 'Reporting manager'),
                                      ('functional_manager_code', 'functional_manager', 'Functional manager')):
        code = d[code_key]
        if not code:
            if d[name_key]:
                res.warn(code_key, f'{label} name given without a code; hierarchy link will not be created')
            continue
        mgr = lk.emp_by_code.get(code)
        batch_mgr = batch_codes.get(code)
        if not mgr and not batch_mgr:
            res.warn(code_key, f"{label} code '{code}' not found in Employee master; stored as reference only")
            continue
        mgr_name = mgr.full_name if mgr else batch_mgr.get('full_name')
        if d[name_key] and mgr_name and _key(d[name_key]) != _key(mgr_name):
            res.warn(name_key, f"{label} name '{d[name_key]}' does not match master name '{mgr_name}' for {code}")
        if not d[name_key]:
            d[name_key] = mgr_name
        if code_key != 'reporting_manager_code':
            continue
        if mgr and not mgr.is_active and not (batch_mgr and batch_mgr.get('status') == 'Active'):
            res.err(code_key, f'Reporting manager {code} is inactive')
        mgr_desig_name = batch_mgr.get('designation') if batch_mgr else None
        mgr_desig = (lk.designations.get(_key(mgr_desig_name)) if mgr_desig_name
                     else lk.designation_by_code.get(mgr.designation_code) if mgr and mgr.designation_code else None)
        if desig and mgr_desig and mgr_desig.hierarchy_level > desig.hierarchy_level:
            res.warn(code_key, f'Reporting manager designation {mgr_desig.code} (L{mgr_desig.hierarchy_level}) '
                               f'is junior to {desig.code} (L{desig.hierarchy_level})')


def detect_cycle(code: str, manager_code: str | None, graph: dict[str, str | None]) -> bool:
    """True if following the manager chain from manager_code leads back to code."""
    seen, cur = set(), manager_code
    while cur and cur not in seen:
        if cur == code:
            return True
        seen.add(cur)
        cur = graph.get(cur)
    return False


def serialize(e: Employee, lk: Lookups, roles: list[str], reports: int = 0) -> dict:
    d = lk.designation_by_code.get(e.designation_code) if e.designation_code else None
    s = lk.state_by_id.get(e.state_id) if e.state_id else None
    return {
        'id': e.id, 'employee_code': e.employee_code, 'prefix': e.title, 'full_name': e.full_name,
        'state_id': e.state_id, 'state': s.name if s else None, 'work_email': e.email, 'mobile_number': e.contact_no,
        'company': e.company, 'business_unit': e.business_unit, 'department': e.department,
        'sub_department': e.sub_department, 'designation_code': e.designation_code,
        'designation': d.name if d else None, 'branch_name': e.branch_name, 'sub_branch_name': e.sub_branch_name,
        'region': e.region, 'grade': e.grade, 'project': e.project,
        'reporting_manager_code': e.reporting_manager_id, 'reporting_manager': e.reporting_manager_name,
        'reporting_manager_linked': bool(e.manager_id),
        'functional_manager_code': e.functional_manager_code, 'functional_manager': e.functional_manager_name,
        'location': e.location, 'date_of_joining': e.doj.isoformat() if e.doj else None,
        'status': 'Active' if e.is_active else 'Inactive', 'is_active': e.is_active, 'roles': roles,
        'username': e.username, 'hierarchy_level': e.hierarchy_level, 'direct_reports_count': reports,
        'created_at': e.created_at, 'updated_at': e.updated_at, 'last_modified_by': e.last_modified_by,
        'job_role': e.function_name, 'hr_designation': e.designation_name, 'job_description': e.job_description,
        'country': e.country, 'gender': e.gender, 'blood_group': e.blood_group, 'nationality': e.nationality,
        'employment_type': e.employment_type, 'employment_status': e.employment_status,
        'date_of_birth': e.dob.isoformat() if e.dob else None,
    }


class EmployeeMasterService:
    def __init__(self, db: AsyncSession, actor: Employee | None = None, actor_roles: set[str] | None = None):
        self.db = db
        self.actor = actor
        self.actor_is_admin = ADMIN_ROLE in (actor_roles or set())

    # ------------------------------------------------------------------ helpers
    # SQL Server takes at most 2100 parameters per statement, so long id lists go in batches
    IN_BATCH = 1000

    async def _roles_of(self, ids: list[str]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {i: [] for i in ids}
        for i in range(0, len(ids), self.IN_BATCH):
            rows = (await self.db.execute(
                select(EmployeeRole.employee_id, Role.code).join(Role, Role.id == EmployeeRole.role_id)
                .where(EmployeeRole.employee_id.in_(ids[i:i + self.IN_BATCH])).order_by(Role.rank.asc())
            )).all()
            for eid, code in rows:
                out[eid].append(code)
        return out

    async def _report_counts(self, ids: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for i in range(0, len(ids), self.IN_BATCH):
            rows = (await self.db.execute(
                select(Employee.manager_id, func.count())
                .where(Employee.manager_id.in_(ids[i:i + self.IN_BATCH]), Employee.is_active == True)
                .group_by(Employee.manager_id)
            )).all()
            out.update({m: int(c) for m, c in rows})
        return out

    @staticmethod
    def _username(email: str, code: str, lk: Lookups, me_id: str | None) -> str:
        base = re.sub(r'[^a-z0-9._-]', '', email.split('@')[0].lower())[:80] or code.lower()
        for candidate in (base, f'{base}.{code.lower()}'):
            other = lk.emp_by_username.get(candidate)
            if not other or other.id == me_id:
                return candidate
        return f'{base}.{code.lower()}.{len(lk.emp_by_username)}'

    async def _active_admin_count(self, exclude_id: str | None = None) -> int:
        q = (select(func.count()).select_from(EmployeeRole)
             .join(Role, Role.id == EmployeeRole.role_id).join(Employee, Employee.id == EmployeeRole.employee_id)
             .where(Role.code == ADMIN_ROLE, Employee.is_active == True))
        if exclude_id:
            q = q.where(Employee.id != exclude_id)
        return int(await self.db.scalar(q) or 0)

    async def _guard_admin_account(self, e: Employee, removing_admin: bool):
        """Only Administrators may modify Administrator accounts; never remove the last active one."""
        if ADMIN_ROLE not in (await self._roles_of([e.id]))[e.id]:
            return None
        if not self.actor_is_admin:
            return 'Only an Administrator can modify an Administrator account'
        if removing_admin and await self._active_admin_count(exclude_id=e.id) == 0:
            return 'At least one active Administrator must remain'
        return None

    def _apply(self, e: Employee, d: dict, lk: Lookups):
        """Copy the validated values onto the employee. Only the keys the input carried are written (see
        normalise), so an upload without a column, or the form (which has no HR fields), keeps what is stored."""
        desig: Designation | None = d['_designation']
        has = d.get('_present', set()).__contains__
        e.employee_code = d['employee_code']
        simple = {'prefix': 'title', 'full_name': 'full_name', 'work_email': 'email', 'mobile_number': 'contact_no',
                  'company': 'company', 'business_unit': 'business_unit', 'department': 'department',
                  'sub_department': 'sub_department', 'branch_name': 'branch_name', 'sub_branch_name': 'sub_branch_name',
                  'region': 'region', 'grade': 'grade', 'project': 'project',
                  'reporting_manager_code': 'reporting_manager_id', 'reporting_manager': 'reporting_manager_name',
                  'functional_manager_code': 'functional_manager_code', 'functional_manager': 'functional_manager_name',
                  'location': 'location', 'date_of_joining': 'doj', 'date_of_birth': 'dob', **HR_COLUMNS}
        for k, col in simple.items():
            if has(k):
                setattr(e, col, d[k])
        if has('state'):
            e.state_id = d['_state'].id if d['_state'] else None
        if has('designation') or has('job_role'):
            e.designation_code = desig.code if desig else None
            e.hierarchy_level = desig.hierarchy_level if desig else 0
            if d.get('_hr_designation'):
                e.designation_name = d['_hr_designation']
        if has('hr_designation'):
            e.designation_name = d.get('_hr_designation')
        if has('job_description') and not d['job_description'] and d.get('job_role'):
            e.job_description = d['job_role']
        if not e.section and d['project']:
            e.section = d['project']
        if has('status') or not e.id:
            e.is_active = d['status'] == 'Active'
        if has('work_email') or not e.username:
            e.username = self._username(e.email, d['employee_code'], lk, e.id)
        e.last_modified_by = self.actor.username if self.actor else 'system'

    async def _set_roles(self, e: Employee, roles: list[Role], lk: Lookups, *, replace: bool):
        if not roles:
            if not replace:
                current = await self.db.scalar(select(func.count()).select_from(EmployeeRole)
                                               .where(EmployeeRole.employee_id == e.id))
                if current:
                    return
            desig = lk.designation_by_code.get(e.designation_code or '')
            default_code = desig.default_role_code if desig else 'USER'
            roles = [lk.roles[_key(default_code)]] if _key(default_code) in lk.roles else []
        await self.db.execute(delete(EmployeeRole).where(EmployeeRole.employee_id == e.id))
        for r in {r.id: r for r in roles}.values():
            self.db.add(EmployeeRole(employee_id=e.id, role_id=r.id))

    async def _link_managers(self, codes: set[str]):
        """Resolve manager_id from reporting manager codes for touched employees and anyone reporting to them."""
        emps = list((await self.db.scalars(select(Employee))).all())
        by_code = {e.employee_code.upper(): e for e in emps}
        for e in emps:
            rm = (e.reporting_manager_id or '').upper()
            if e.employee_code not in codes and rm not in codes:
                continue
            mgr = by_code.get(rm)
            e.manager_id = mgr.id if mgr and mgr.id != e.id else None

    @staticmethod
    def _raise(res: RowResult, status: int = 422):
        raise HTTPException(status, {'message': 'Validation failed', 'errors': [i.as_dict() for i in res.errors]})

    # ------------------------------------------------------------------ queries
    async def lookups(self):
        lk = await Lookups.load(self.db)
        designations = sorted({d.id: d for d in lk.designations.values()}.values(), key=lambda d: d.sort_order)
        roles = sorted({r.id: r for r in lk.roles.values()}.values(), key=lambda r: r.rank)
        managers = sorted([e for e in lk.emp_by_code.values() if e.is_active], key=lambda e: e.full_name)
        distinct = {
            col: sorted({getattr(e, col) for e in lk.emp_by_code.values() if getattr(e, col)})
            for col in ('company', 'business_unit', 'department', 'sub_department', 'project', 'location')
        }
        return {
            'designations': [{'code': d.code, 'name': d.name, 'hierarchy_level': d.hierarchy_level,
                              'default_role_code': d.default_role_code} for d in designations],
            'states': [{'id': s.id, 'code': s.code, 'name': s.name} for s in lk.state_by_id.values()],
            'roles': [{'code': r.code, 'name': r.name, 'description': r.description} for r in roles],
            'managers': [{'employee_code': e.employee_code, 'full_name': e.full_name,
                          'designation_code': e.designation_code} for e in managers],
            # Prefix and Regions come from Setup › Master Data once those lists have values
            'prefixes': lk.masters.options('prefix') or PREFIXES, 'regions': lk.masters.options('region') or REGIONS,
            'statuses': STATUSES,
            'masters': {k: lk.masters.options(k) for k in lk.masters.names},
            # for the form: a Job Role's system role, and which department / branch / sub-branch a value sits under
            'job_role_system': {n: lk.masters.system_role.get(k) for k, n in lk.masters.names['job_role'].items()},
            'master_parents': {k: {lk.masters.names[k][x]: p for x, p in lk.masters.parent_of[k].items()}
                               for k in ('sub_department', 'sub_branch', 'region')},
            'fields': [{'key': f.key, 'header': f.header, 'required': f.required, 'rule': f.rule} for f in FIELDS],
            'distinct': distinct,
            'can_grant_admin': self.actor_is_admin,
        }

    async def list(self, *, q: str | None, designation: str | None, state_id: str | None, status: str,
                   department: str | None, project: str | None, page: int, page_size: int,
                   sort_by: str, sort_dir: str):
        base = select(Employee)
        if q:
            like = f'%{q.strip()}%'
            base = base.where(or_(Employee.employee_code.ilike(like), Employee.full_name.ilike(like),
                                  Employee.email.ilike(like), Employee.contact_no.ilike(like),
                                  Employee.reporting_manager_name.ilike(like)))
        if designation:
            base = base.where(Employee.designation_code == designation)
        if state_id:
            base = base.where(Employee.state_id == state_id)
        if department:
            base = base.where(Employee.department == department)
        if project:
            base = base.where(Employee.project == project)
        if status == 'active':
            base = base.where(Employee.is_active == True)
        elif status == 'inactive':
            base = base.where(Employee.is_active == False)
        total = int(await self.db.scalar(select(func.count()).select_from(base.subquery())) or 0)
        col = SORTABLE.get(sort_by, Employee.employee_code)
        order = col.desc() if sort_dir == 'desc' else col.asc()
        orders = [order] if col is Employee.employee_code else [order, Employee.employee_code.asc()]
        if col is not Employee.employee_code:
            # SQL Server sorts NULL/blank first; keep empty values at the end in both directions.
            orders.insert(0, case((func.coalesce(cast(col, String), '') == '', 1), else_=0))
        rows = list((await self.db.scalars(
            base.order_by(*orders).offset((page - 1) * page_size).limit(page_size)
        )).all())
        lk = await Lookups.load(self.db)
        ids = [e.id for e in rows]
        roles, reports = await self._roles_of(ids), await self._report_counts(ids)

        all_emps = list(lk.emp_by_code.values())
        by_desig: dict[str, int] = {}
        for e in all_emps:
            if e.is_active:
                k = e.designation_code or 'NONE'
                by_desig[k] = by_desig.get(k, 0) + 1
        summary = {
            'total': len(all_emps), 'active': sum(e.is_active for e in all_emps),
            'inactive': sum(not e.is_active for e in all_emps),
            'unlinked_managers': sum(1 for e in all_emps if e.is_active and e.reporting_manager_id and not e.manager_id),
            'by_designation': by_desig,
        }
        areas = await self._areas_of(ids)
        items = [serialize(e, lk, roles[e.id], reports.get(e.id, 0)) for e in rows]
        for it in items:
            it['areas'] = areas.get(it['id'], [])
        return {'items': items, 'total': total, 'page': page, 'page_size': page_size, 'summary': summary}

    async def _areas_of(self, ids: list[str]) -> dict[str, list[dict]]:
        """What each person owns, named from the Location Master: [{level, project, circle, division, subdivision}]."""
        from app.models.location import LocationMaster, ProjectMaster
        from app.models.meter_installation import InstallAreaOwner
        out: dict[str, list[dict]] = {i: [] for i in ids}
        if not ids:
            return out
        owned = (await self.db.execute(select(InstallAreaOwner.employee_id, InstallAreaOwner.level,
                                              InstallAreaOwner.tender_no, InstallAreaOwner.area_code)
                                       .where(InstallAreaOwner.employee_id.in_(ids)))).all()
        if not owned:
            return out
        tenders = {t for _, _, t, _ in owned}
        loc = (await self.db.execute(select(
            LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.circle_name,
            LocationMaster.division_code, LocationMaster.division_name, LocationMaster.subdivision_code,
            LocationMaster.subdivision_name).where(LocationMaster.tender_no.in_(tenders)))).all()
        circle, division, sub = {}, {}, {}
        for t, cc, cn, dc, dn, sc, sn in loc:
            if cc:
                circle[(t, cc)] = cn
            if dc:
                division[(t, dc)] = (dn, cc, cn)
            if sc:
                sub[(t, sc)] = (sn, dc, dn, cc, cn)
        proj = {p.tender_no: p.code for p in (await self.db.scalars(select(ProjectMaster))).all()}
        for emp, level, t, code in owned:
            a = {'level': level, 'project': proj.get(t, f'TN-{t}'), 'circle': None, 'division': None, 'subdivision': None}
            if level == 'CIRCLE':
                a['circle'] = circle.get((t, code))
            elif level == 'DIVISION':
                dn, cc, cn = division.get((t, code), (None, None, None))
                a['division'], a['circle'] = dn, cn
            elif level == 'SUBDIVISION':
                sn, dc, dn, cc, cn = sub.get((t, code), (None, None, None, None, None))
                a['subdivision'], a['division'], a['circle'] = sn, dn, cn
            out[emp].append(a)
        return out

    async def summary(self):
        """Same figures as list()['summary'], counted in SQL in one round trip (no rows loaded)."""
        unlinked = case((and_(Employee.is_active == True, Employee.reporting_manager_id.is_not(None),
                              Employee.reporting_manager_id != '', Employee.manager_id.is_(None)), 1), else_=0)
        rows = (await self.db.execute(
            select(Employee.designation_code, Employee.is_active, func.count(), func.sum(unlinked))
            .group_by(Employee.designation_code, Employee.is_active)
        )).all()
        by_desig: dict[str, int] = {}
        total = active = unlinked_count = 0
        for code, is_active, count, unl in rows:
            total += count
            unlinked_count += int(unl or 0)
            if is_active:
                active += count
                k = code or 'NONE'
                by_desig[k] = by_desig.get(k, 0) + count
        return {'total': total, 'active': active, 'inactive': total - active,
                'unlinked_managers': unlinked_count, 'by_designation': by_desig}

    async def get(self, employee_id: str):
        e = await self.db.get(Employee, employee_id)
        if not e:
            raise HTTPException(404, 'Employee not found')
        lk = await Lookups.load(self.db)
        out = serialize(e, lk, (await self._roles_of([e.id]))[e.id], (await self._report_counts([e.id])).get(e.id, 0))
        reports = (await self.db.scalars(
            select(Employee).where(Employee.manager_id == e.id, Employee.is_active == True).order_by(Employee.full_name)
        )).all()
        out['direct_reports'] = [{'id': r.id, 'employee_code': r.employee_code, 'full_name': r.full_name,
                                  'designation_code': r.designation_code} for r in reports]
        return out

    # ------------------------------------------------------------------ commands
    async def _validated(self, raw: dict, existing: Employee | None, lk: Lookups) -> RowResult:
        res = RowResult(data=normalise(raw))
        d = res.data
        validate_structure(d, res)
        if existing and d['employee_code'] and d['employee_code'] != existing.employee_code:
            res.err('employee_code', 'Employee Code cannot be changed once created')
        if not existing and d['employee_code'] and d['employee_code'] in lk.emp_by_code:
            res.err('employee_code', f"Employee Code {d['employee_code']} already exists")
        validate_business(d, res, lk, existing=existing, actor_is_admin=self.actor_is_admin)
        if d['employee_code'] and d['reporting_manager_code'] and d['reporting_manager_code'] != d['employee_code']:
            graph = {c: (e.reporting_manager_id or None) for c, e in lk.emp_by_code.items()}
            if detect_cycle(d['employee_code'], d['reporting_manager_code'], graph):
                res.err('reporting_manager_code', 'Reporting line would create a cycle in the hierarchy')
        return res

    async def create(self, raw: dict, password: str | None):
        lk = await Lookups.load(self.db)
        res = await self._validated(raw, None, lk)
        if password and len(password) < 8:
            res.err('password', 'Password must be at least 8 characters')
        if res.errors:
            self._raise(res)
        e = Employee(password_hash=hash_password(password or settings.employee_default_password))
        self._apply(e, res.data, lk)
        self.db.add(e)
        await self.db.flush()
        await self._set_roles(e, res.data['_roles'], lk, replace=True)
        await self._link_managers({e.employee_code})
        await self.db.commit()
        return {**(await self.get(e.id)), 'warnings': [w.as_dict() for w in res.warnings]}

    async def update(self, employee_id: str, raw: dict, password: str | None):
        e = await self.db.get(Employee, employee_id)
        if not e:
            raise HTTPException(404, 'Employee not found')
        lk = await Lookups.load(self.db)
        raw = {**raw, 'employee_code': raw.get('employee_code') or e.employee_code}
        res = await self._validated(raw, e, lk)
        d = res.data
        if self.actor and e.id == self.actor.id and d['status'] == 'Inactive':
            res.err('status', 'You cannot deactivate your own account')
        new_roles = [r.code for r in d['_roles']]
        if not new_roles:
            res.err('roles', 'At least one role is required')
        guard = await self._guard_admin_account(e, ADMIN_ROLE not in new_roles or d['status'] == 'Inactive')
        if guard:
            res.err('roles', guard)
        if password and len(password) < 8:
            res.err('password', 'Password must be at least 8 characters')
        if res.errors:
            self._raise(res)
        self._apply(e, d, lk)
        if password:
            e.password_hash = hash_password(password)
        await self._set_roles(e, d['_roles'], lk, replace=True)
        await self._link_managers({e.employee_code})
        await self.db.commit()
        return {**(await self.get(e.id)), 'warnings': [w.as_dict() for w in res.warnings]}

    async def set_status(self, employee_id: str, active: bool):
        e = await self.db.get(Employee, employee_id)
        if not e:
            raise HTTPException(404, 'Employee not found')
        if not active:
            if self.actor and e.id == self.actor.id:
                raise HTTPException(409, 'You cannot deactivate your own account')
            reports = await self.db.scalar(select(func.count()).select_from(Employee)
                                           .where(Employee.manager_id == e.id, Employee.is_active == True))
            if reports:
                raise HTTPException(409, f'Cannot deactivate: {reports} active direct report(s). Reassign them first.')
        elif e.reporting_manager_id:
            mgr = await self.db.scalar(select(Employee).where(Employee.employee_code == e.reporting_manager_id))
            if mgr and not mgr.is_active:
                raise HTTPException(409, f'Cannot activate: reporting manager {mgr.employee_code} is inactive')
        guard = await self._guard_admin_account(e, not active)
        if guard:
            raise HTTPException(409, guard)
        e.is_active = active
        e.last_modified_by = self.actor.username if self.actor else 'system'
        if not active:
            await self.db.execute(delete(RefreshToken).where(RefreshToken.employee_id == e.id))
        await self.db.commit()
        return await self.get(e.id)

    async def delete(self, employee_id: str):
        e = await self.db.get(Employee, employee_id)
        if not e:
            raise HTTPException(404, 'Employee not found')
        if self.actor and e.id == self.actor.id:
            raise HTTPException(409, 'You cannot delete your own account')
        deps = {
            'KPI targets': select(func.count()).select_from(KPITarget).where(KPITarget.employee_id == e.id),
            'work orders': select(func.count()).select_from(WorkOrder).where(WorkOrder.employee_id == e.id),
            'red items': select(func.count()).select_from(RedItem).where(RedItem.owner_employee_id == e.id),
            'circles': select(func.count()).select_from(CircleMaster).where(CircleMaster.lead_employee_id == e.id),
            'reportees': select(func.count()).select_from(Employee).where(Employee.manager_id == e.id),
        }
        linked = []
        for label, q in deps.items():
            n = int(await self.db.scalar(q) or 0)
            if n:
                linked.append(f'{n} {label}')
        if linked:
            raise HTTPException(409, f"Cannot delete: employee has linked records ({', '.join(linked)}). Deactivate instead.")
        guard = await self._guard_admin_account(e, True)
        if guard:
            raise HTTPException(409, guard)
        await self.db.execute(delete(EmployeeRole).where(EmployeeRole.employee_id == e.id))
        await self.db.execute(delete(RefreshToken).where(RefreshToken.employee_id == e.id))
        await self.db.delete(e)
        await self.db.commit()

    # ------------------------------------------------------------------ import
    async def import_rows(self, file_name: str, rows: list[tuple[int, dict]], file_errors: list[str],
                          file_warnings: list[str], *, mode: str, commit: bool,
                          required: list[str] | None = None, strict: bool = True):
        """An upload file: by default every column HR marked Required must be filled and master-list values must be
        in their lists. A one-off data load may pass a shorter `required` and strict=False (values outside a list
        are then warnings)."""
        required = UPLOAD_REQUIRED_KEYS if required is None else required
        lk = await Lookups.load(self.db)
        if len(rows) > MAX_IMPORT_ROWS:
            file_errors.append(f'File has {len(rows)} rows; the maximum per import is {MAX_IMPORT_ROWS}')
        if not rows and not file_errors:
            file_errors.append('No employee rows found in the file')

        batch: dict[str, dict] = {}
        for _, raw in rows:
            d = normalise(raw)
            if d['employee_code'] and d['employee_code'] not in batch:
                batch[d['employee_code']] = d
        graph = {c: (e.reporting_manager_id or None) for c, e in lk.emp_by_code.items()}
        graph.update({c: d['reporting_manager_code'] for c, d in batch.items()})

        results = []
        seen: dict[str, dict[str, int]] = {'employee_code': {}, 'work_email': {}, 'mobile_number': {}}
        if not file_errors:
            for row_no, raw in rows:
                res = RowResult(data=normalise(raw))
                d = res.data
                validate_structure(d, res, required)
                existing = lk.emp_by_code.get(d['employee_code']) if d['employee_code'] else None
                if existing and mode == 'create_only':
                    res.err('employee_code', f"Employee Code {d['employee_code']} already exists (mode: create only)")
                for k, label in (('employee_code', 'Employee Code'), ('work_email', 'Work email'),
                                 ('mobile_number', 'Mobile number')):
                    if d[k]:
                        if d[k] in seen[k]:
                            res.err(k, f'Duplicate {label} in file (also on row {seen[k][d[k]]})')
                        else:
                            seen[k][d[k]] = row_no
                validate_business(d, res, lk, existing=existing, batch_codes=batch, actor_is_admin=self.actor_is_admin,
                                  strict=strict)
                if not existing and not d.get('work_email') and not res.errors:
                    res.err('work_email', 'Work email is required for a new employee (it is the login)')
                if existing:
                    guard = await self._guard_admin_account(existing, d['status'] == 'Inactive' or (
                        bool(d['_roles']) and ADMIN_ROLE not in [r.code for r in d['_roles']]))
                    if guard:
                        res.err('roles', guard)
                if d['employee_code'] and d['reporting_manager_code'] and \
                        d['reporting_manager_code'] != d['employee_code'] and \
                        detect_cycle(d['employee_code'], d['reporting_manager_code'], graph):
                    res.err('reporting_manager_code', 'Reporting line creates a cycle in the hierarchy')
                results.append((row_no, res, existing))

        out_rows = [{
            'row_number': row_no, 'employee_code': res.data['employee_code'], 'full_name': res.data['full_name'],
            'designation': res.data['designation'], 'action': 'update' if existing else 'create',
            'status': 'error' if res.errors else 'warning' if res.warnings else 'valid',
            'errors': [i.as_dict() for i in res.errors], 'warnings': [i.as_dict() for i in res.warnings],
        } for row_no, res, existing in results]
        valid = [(r, res, ex) for r, res, ex in results if not res.errors]
        summary = {
            'file_name': file_name, 'mode': mode, 'total_rows': len(rows), 'valid_rows': len(valid),
            'error_rows': len(results) - len(valid), 'warning_rows': sum(1 for _, res, _ in results if res.warnings),
            'to_create': sum(1 for _, _, ex in valid if not ex), 'to_update': sum(1 for _, _, ex in valid if ex),
            'file_errors': file_errors, 'file_warnings': file_warnings, 'rows': out_rows,
            'committed': False, 'created': 0, 'updated': 0, 'batch_id': None,
        }
        if not commit or file_errors or not valid:
            return summary

        created = updated = 0
        touched: set[str] = set()
        default_hash = hash_password(settings.employee_default_password)
        try:
            for _, res, existing in valid:
                e = existing or Employee(password_hash=default_hash)
                self._apply(e, res.data, lk)
                if not existing:
                    self.db.add(e)
                await self.db.flush()
                lk.index(e)
                await self._set_roles(e, res.data['_roles'], lk, replace=bool(res.data['_roles']))
                touched.add(e.employee_code)
                if existing:
                    updated += 1
                else:
                    created += 1
            await self.db.flush()
            await self._link_managers(touched)
            batch_row = EmployeeImportBatch(
                file_name=file_name[:255], mode=mode, total_rows=len(rows), created_count=created,
                updated_count=updated, failed_count=summary['error_rows'], warning_count=summary['warning_rows'],
                imported_by=self.actor.username if self.actor else 'system',
            )
            self.db.add(batch_row)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        summary.update(committed=True, created=created, updated=updated, batch_id=batch_row.id)
        return summary

    async def import_history(self, limit: int = 10):
        rows = (await self.db.scalars(
            select(EmployeeImportBatch).order_by(EmployeeImportBatch.created_at.desc()).limit(limit)
        )).all()
        return [{'id': b.id, 'file_name': b.file_name, 'mode': b.mode, 'total_rows': b.total_rows,
                 'created': b.created_count, 'updated': b.updated_count, 'failed': b.failed_count,
                 'warnings': b.warning_count, 'imported_by': b.imported_by, 'imported_at': b.created_at} for b in rows]

    async def export_rows(self, status: str = 'all') -> list[dict]:
        lk = await Lookups.load(self.db)
        emps = sorted(lk.emp_by_code.values(), key=lambda e: e.employee_code)
        if status == 'active':
            emps = [e for e in emps if e.is_active]
        elif status == 'inactive':
            emps = [e for e in emps if not e.is_active]
        roles = await self._roles_of([e.id for e in emps])
        return [serialize(e, lk, roles[e.id]) for e in emps]
