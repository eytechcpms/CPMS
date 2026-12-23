"""Module Access Master (Admin only): which modules each access role sees and what it may do in them.

Each module lists its capabilities (View / Create / Edit / Delete / Approve / Import / Export / Manage all + extras).
A capability maps onto the API permissions that already guard the endpoints, so ticking a box here is what the
backend enforces. View also controls whether the module appears in the role's menu (role_module).
"""
from fastapi import HTTPException
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee, EmployeeRole, ModuleMaster, Permission, Role, RoleModule, RolePermission
from app.models.module_access import ModuleAccessAudit, UserAccessOverride
from app.services.access_control import effective_roles, OVERRIDING_ROLES, BASE_ROLE
from app.services.user_access import load_overrides

COLUMNS = [
    ('view', 'View'), ('create', 'Create'), ('edit', 'Edit'), ('delete', 'Delete'),
    ('approve', 'Approve'), ('import', 'Import'), ('export', 'Export'), ('manage', 'Manage all'),
]
COL_LABEL = dict(COLUMNS)
EXTRA_LABEL = {'request_change': 'Change request'}

_EMP = 'Add, edit, activate / deactivate and delete employees'
_CHK = 'Create, edit and delete their own check-ins'
_KLM = 'Maker: add / edit / retire KPIs, bulk upload, run the engine'
_API = 'Create, edit and retire Data APIs and formulas'
_KAM = 'Designation ↔ KPI matrix, team defaults and per-person overrides'
_TKA = 'Share / hide KPIs and team visibility for people below them'
_TGT = 'See and set the monthly KPI targets of their direct reports'
_PLN = 'Enter their own monthly plan against the target their manager gave'
_LOC = 'Add, edit, deactivate and bulk upload states, projects, circles, divisions and sub-divisions'

# module code -> {capability: (permissions, hint)}. Capabilities sharing a permission always move together.
CAPS: dict[str, dict[str, tuple[list[str], str]]] = {
    'action_tracker': {
        'view': (['action:read'], 'Open the Action Tracker and see tasks they are involved in'),
        'create': (['action:create'], 'Add tasks'),
        'edit': (['action:update'], 'Update status, follow-ups, comments and attachments'),
        'manage': (['action:manage'], 'See and administer every task and the reference / function lists'),
    },
    'check_in': {
        'view': (['checkin:read'], 'See and respond to check-ins assigned to them'),
        'create': (['checkin:create'], _CHK), 'edit': (['checkin:create'], _CHK), 'delete': (['checkin:create'], _CHK),
        'manage': (['checkin:manage'], 'See and administer all check-ins'),
    },
    # View (read-only) and Edit are separate permissions; Edit still needs View (enforced in save_role / the UI).
    'team_kpi_access': {
        'view': (['kpi_access:delegate_read'], 'Open Team KPI access and see their team\'s KPIs and visibility (read-only)'),
        'edit': (['kpi_access:delegate'], _TKA),
    },
    'team_targets': {
        'view': (['target:read'], 'See the monthly KPI targets of their direct reports (read-only)'),
        'edit': (['target:set'], _TGT),
    },
    'my_plan': {
        'view': (['plan:read'], 'See their own targets and plan (read-only)'),
        'edit': (['plan:enter'], _PLN),
    },
    'employee_master': {
        'view': (['employee:read'], 'Browse employees and download the template'),
        'create': (['employee:manage'], _EMP), 'edit': (['employee:manage'], _EMP), 'delete': (['employee:manage'], _EMP),
        'import': (['employee:import'], 'Bulk upload employees from Excel'),
    },
    'kpi_library': {
        'view': (['kpi_library:read'], 'Browse KPI definitions in their scope'),
        'create': (['kpi_library:manage'], _KLM), 'edit': (['kpi_library:manage'], _KLM),
        'delete': (['kpi_library:manage'], _KLM), 'import': (['kpi_library:manage'], _KLM),
        'approve': (['kpi_library:approve'], 'Checker: approve or reject KPI versions'),
        'export': (['kpi_library:export'], 'Export the KPI Library to Excel'),
        'request_change': (['kpi_library:request_change'], 'Raise change requests on published KPIs'),
    },
    'data_apis': {
        'view': (['data_api:read'], 'See Data APIs, formulas and previews'),
        'create': (['data_api:manage'], _API), 'edit': (['data_api:manage'], _API), 'delete': (['data_api:manage'], _API),
    },
    'kpi_access': {'view': (['kpi_access:manage'], _KAM), 'edit': (['kpi_access:manage'], _KAM)},
    'week_calendar': {
        'view': ([], 'See how each month is split into reporting weeks'),
        'edit': (['calendar:manage'], 'Set the company week rule and change any month\'s weeks'),
    },
    'month_calendar': {
        'view': ([], 'See holidays and the working days of each month'),
        'edit': (['month_calendar:manage'], 'Add or remove holidays, set a month\'s working days, copy holidays'),
    },
    'location_master': {
        'view': (['location:read'], 'Browse states, projects, circles, divisions and sub-divisions; download'),
        'create': (['location:manage'], _LOC), 'edit': (['location:manage'], _LOC),
        'delete': (['location:manage'], _LOC), 'import': (['location:manage'], _LOC),
    },
    'kpi_call': {'view': (['kpi_call:run'], 'Call any KPI for a place and a period (day to year)')},
    'install_data': {
        'view': (['install_data:read'], 'See imported meter installations and the KPI figures by area'),
        'edit': (['install_data:manage'], 'Set who owns which project, circle, division and sub-division; recalculate'),
    },
}
ADMIN_ONLY_MODULES = {'module_access', 'role_master', 'role_assignment'}
# Not listed here: the Questions page is the Action Tracker tab (it follows the Action Tracker module); the Work queue is switched off.
HIDDEN_MODULES = {'dk_questions', 'dk_work'}
LOCKED_ROLES: set[str] = set()   # no role is locked: Admin can show / hide modules too (the 3 admin-only pages stay protected)
ADMIN_CODE = 'ADMIN'             # an Admin's personal exceptions are never applied (access_control ignores them)
MANAGED_PERMS = {p for caps in CAPS.values() for perms, _ in caps.values() for p in perms}


def caps_of(code: str) -> dict[str, tuple[list[str], str]]:
    # Dashboards have no API permissions of their own here: View only controls the menu entry.
    return CAPS.get(code) or {'view': ([], 'Show this dashboard in the menu (its data still follows KPI access)')}


def label(cap: str) -> str:
    return COL_LABEL.get(cap) or EXTRA_LABEL.get(cap, cap)


class ModuleAccessService:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str]):
        self.db, self.me = db, me
        if 'role:manage' not in perms:
            raise HTTPException(403, 'Only the system administrator can manage module access.')

    async def _modules(self) -> list[ModuleMaster]:
        return list((await self.db.scalars(
            select(ModuleMaster).where(ModuleMaster.is_active == True).order_by(ModuleMaster.sort_order))).all())

    async def _managed(self) -> dict[str, ModuleMaster]:
        return {m.code: m for m in await self._modules() if m.code not in ADMIN_ONLY_MODULES and m.code not in HIDDEN_MODULES}

    @staticmethod
    def _module_out(m: ModuleMaster):
        return {
            'code': m.code, 'name': m.name, 'category': m.category, 'icon': m.icon,
            'kind': 'feature' if m.code in CAPS else 'dashboard',
            'requires_direct_reports': m.requires_direct_reports,
            'caps': {k: {'label': label(k), 'hint': hint, 'perms': perms, 'extra': k not in COL_LABEL}
                     for k, (perms, hint) in caps_of(m.code).items()},
        }

    async def _state(self, role: Role, modules: dict[str, ModuleMaster]) -> dict[str, list[str]]:
        perms = set((await self.db.scalars(
            select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id))).all())
        visible = set((await self.db.scalars(
            select(RoleModule.module_id).where(RoleModule.role_id == role.id, RoleModule.can_view == True))).all())
        out = {}
        for code, m in modules.items():
            if m.id not in visible or not all(p in perms for p in caps_of(code)['view'][0]):
                out[code] = []
                continue
            out[code] = [k for k, (need, _) in caps_of(code).items() if all(p in perms for p in need)]
        return out

    async def overview(self):
        modules = await self._managed()
        roles = list((await self.db.scalars(select(Role).where(Role.is_active == True).order_by(Role.rank))).all())
        counts = dict((await self.db.execute(
            select(EmployeeRole.role_id, func.count()).join(Employee, Employee.id == EmployeeRole.employee_id)
            .where(Employee.is_active == True).group_by(EmployeeRole.role_id))).all())
        return {
            'columns': [{'key': k, 'label': l} for k, l in COLUMNS],
            'modules': [self._module_out(m) for m in modules.values()],
            'roles': [{'code': r.code, 'name': r.name, 'description': r.description, 'locked': r.code in LOCKED_ROLES,
                       'users': counts.get(r.id, 0)} for r in roles],
            'matrix': {r.code: await self._state(r, modules) for r in roles},
            'admin_only': [{'code': m.code, 'name': m.name} for m in await self._modules() if m.code in ADMIN_ONLY_MODULES],
        }

    async def save_role(self, role_code: str, modules_in: dict[str, list[str]]):
        role = await self.db.scalar(select(Role).where(Role.code == role_code))
        if not role:
            raise HTTPException(404, 'Role not found.')
        if role.code in LOCKED_ROLES:
            raise HTTPException(422, 'Admin always has full access to every module and cannot be changed.')
        modules = await self._managed()
        unknown = [c for c in modules_in if c not in modules]
        if unknown:
            raise HTTPException(422, f'Unknown or protected module(s): {", ".join(unknown)}.')
        errors = []
        for code, caps in modules_in.items():
            allowed = caps_of(code)
            bad = [c for c in caps if c not in allowed]
            if bad:
                errors.append(f'{modules[code].name}: {", ".join(bad)} is not available')
            elif caps and 'view' not in caps:
                errors.append(f'{modules[code].name}: View access is required for any other access')
        if errors:
            raise HTTPException(422, '; '.join(errors) + '.')

        before = await self._state(role, modules)
        after = {code: sorted(set(modules_in.get(code, before[code]))) for code in modules}
        # A shared permission is either granted or not: expand to every capability that uses it.
        wanted = {p for code, caps in after.items() for c in caps for p in caps_of(code)[c][0]}
        for code in modules:
            if 'view' in after[code]:
                after[code] = [k for k, (need, _) in caps_of(code).items()
                               if k in after[code] or (need and all(p in wanted for p in need))]

        perm_ids = dict((await self.db.execute(
            select(Permission.code, Permission.id).where(Permission.code.in_(MANAGED_PERMS)))).all())
        await self.db.execute(delete(RolePermission).where(
            RolePermission.role_id == role.id, RolePermission.permission_id.in_(list(perm_ids.values()))))
        for p in sorted(wanted):
            if p in perm_ids:
                self.db.add(RolePermission(role_id=role.id, permission_id=perm_ids[p]))
        await self.db.execute(delete(RoleModule).where(
            RoleModule.role_id == role.id, RoleModule.module_id.in_([m.id for m in modules.values()])))
        for code, caps in after.items():
            if 'view' in caps:
                self.db.add(RoleModule(role_id=role.id, module_id=modules[code].id, can_view=True))

        changes = []
        for code, m in modules.items():
            added = [c for c in after[code] if c not in before[code]]
            removed = [c for c in before[code] if c not in after[code]]
            if added:
                changes.append(f'+ {m.name}: {", ".join(map(label, added))}')
            if removed:
                changes.append(f'− {m.name}: {", ".join(map(label, removed))}')
        if changes:
            self.db.add(ModuleAccessAudit(actor=self.me.full_name, role_code=role.code, detail='\n'.join(changes)))
        await self.db.commit()
        out = await self.overview()
        out['saved'] = {'role': role.code, 'changes': len(changes)}
        return out

    async def people(self):
        rows = (await self.db.execute(
            select(Employee.id, Employee.full_name, Employee.employee_code, Employee.designation_code, Role.code, Role.name)
            .join(EmployeeRole, EmployeeRole.employee_id == Employee.id).join(Role, Role.id == EmployeeRole.role_id)
            .where(Employee.is_active == True).order_by(Employee.full_name))).all()
        out = {}
        for eid, name, code, desig, rcode, rname in rows:
            p = out.setdefault(eid, {'id': eid, 'name': name, 'employee_code': code, 'designation': desig, 'roles': []})
            p['roles'].append({'code': rcode, 'name': rname})
        try:
            counts = dict((await self.db.execute(
                select(UserAccessOverride.employee_id, func.count()).group_by(UserAccessOverride.employee_id))).all())
        except Exception:
            await self.db.rollback()
            counts = {}
        for p in out.values():
            p['overrides'] = counts.get(p['id'], 0)
            admin = any(r['code'] in OVERRIDING_ROLES for r in p['roles'])
            for r in p['roles']:
                r['ignored'] = admin and r['code'] == BASE_ROLE
        return list(out.values())

    async def person(self, emp_id: str):
        from app.management.auth.service import build_user_profile_from_db
        emp = await self.db.get(Employee, emp_id)
        if not emp or not emp.is_active:
            raise HTTPException(404, 'Employee not found.')
        assigned = list((await self.db.scalars(
            select(Role).join(EmployeeRole, EmployeeRole.role_id == Role.id)
            .where(EmployeeRole.employee_id == emp.id, Role.is_active == True).order_by(Role.rank))).all())
        eff = effective_roles(assigned)
        modules = await self._managed()
        states = {r.code: (r, await self._state(r, modules)) for r in eff}
        prof = await build_user_profile_from_db(self.db, emp)
        menu = set(prof['allowed_modules'])
        is_admin = any(r.code == ADMIN_CODE for r in eff)
        over = await self._overrides(emp.id)
        rows = []
        for code, m in modules.items():
            caps = {}
            for r, st in states.values():
                for c in (list(caps_of(code)) if r.code in LOCKED_ROLES else st[code]):
                    caps.setdefault(c, []).append(r.name)
            grant = sorted(c for (mc, c), e in over.items() if mc == code and e == 'grant')
            deny = sorted(c for (mc, c), e in over.items() if mc == code and e == 'deny')
            effective = (set(caps) | set(grant)) - set(deny)
            if 'view' not in effective:
                effective = set()
            via_designation = code in menu and not effective
            rows.append({**self._module_out(m), 'in_menu': code in menu, 'granted': caps,
                         'grant': grant, 'deny': deny, 'effective': sorted(effective),
                         'via_designation': via_designation})
        return {
            'editable': not is_admin,
            'overrides': len(over),
            'id': emp.id, 'name': emp.full_name, 'employee_code': emp.employee_code,
            'designation': emp.designation_code,
            'roles': [{'code': r.code, 'name': r.name, 'ignored': r not in eff} for r in assigned],
            'modules': rows,
            'note': (f'{", ".join(r.name for r in assigned if r not in eff)} role is ignored because this person has an admin role.'
                     if len(eff) < len(assigned) else None),
        }

    async def _overrides(self, emp_id: str) -> dict[tuple[str, str], str]:
        return {(m, c): e for m, c, e in await load_overrides(self.db, emp_id)}

    @staticmethod
    def _group(code: str, cap: str) -> set[str]:
        """The capability plus those sharing exactly its permissions (granted or denied together)."""
        caps = caps_of(code)
        perms = caps[cap][0]
        return {cap} | ({k for k, (p, _) in caps.items() if sorted(p) == sorted(perms)} if perms else set())

    async def save_person(self, emp_id: str, modules_in: dict[str, dict[str, list[str]]]):
        """Replace one person's exceptions for the listed modules: {module: {'grant': [caps], 'deny': [caps]}}.
        An empty entry removes that module's exceptions."""
        emp = await self.db.get(Employee, emp_id)
        if not emp or not emp.is_active:
            raise HTTPException(404, 'Employee not found.')
        assigned = list((await self.db.scalars(
            select(Role).join(EmployeeRole, EmployeeRole.role_id == Role.id)
            .where(EmployeeRole.employee_id == emp.id, Role.is_active == True))).all())
        eff = effective_roles(assigned)
        if any(r.code == ADMIN_CODE for r in eff):
            raise HTTPException(422, 'This person is an Admin: change the Admin role instead. Personal changes do not apply to an Admin.')
        modules = await self._managed()
        unknown = [c for c in modules_in if c not in modules]
        if unknown:
            raise HTTPException(422, f'Unknown or protected module(s): {", ".join(unknown)}.')

        base: dict[str, set[str]] = {code: set() for code in modules}
        for r in eff:
            st = await self._state(r, modules)
            for code in modules:
                base[code] |= set(st[code])

        before = await self._overrides(emp.id)
        new: dict[tuple[str, str], str] = {}
        errors = []
        for code, body in modules_in.items():
            allowed = caps_of(code)
            grant_in, deny_in = set(body.get('grant') or []), set(body.get('deny') or [])
            bad = [c for c in grant_in | deny_in if c not in allowed]
            if bad:
                errors.append(f'{modules[code].name}: {", ".join(bad)} is not available'); continue
            if grant_in & deny_in:
                errors.append(f'{modules[code].name}: a right cannot be both granted and denied'); continue
            deny = set().union(*[self._group(code, c) for c in deny_in]) if deny_in else set()
            if 'view' in deny:
                deny = set(allowed)
            deny &= base[code]  # only rights the roles give can be taken away
            grant = set().union(*[self._group(code, c) for c in grant_in]) if grant_in else set()
            grant -= deny
            if grant and 'view' not in (base[code] | grant) - deny:
                grant |= self._group(code, 'view')
            grant -= base[code]  # already given by a role
            for c in grant:
                new[(code, c)] = 'grant'
            for c in deny:
                new[(code, c)] = 'deny'
        if errors:
            raise HTTPException(422, '; '.join(errors) + '.')

        for code in modules_in:
            await self.db.execute(delete(UserAccessOverride).where(
                UserAccessOverride.employee_id == emp.id, UserAccessOverride.module_code == code))
        for (code, c), eff_ in new.items():
            self.db.add(UserAccessOverride(employee_id=emp.id, module_code=code, capability=c, effect=eff_,
                                           updated_by=self.me.full_name))
        changes = []
        for code in modules_in:
            b = {c: e for (m, c), e in before.items() if m == code}
            a = {c: e for (m, c), e in new.items() if m == code}
            for c in sorted(set(a) | set(b)):
                if a.get(c) != b.get(c):
                    word = {'grant': 'granted', 'deny': 'denied', None: 'back to role default'}[a.get(c)]
                    changes.append(f'{"+" if a.get(c) == "grant" else "−"} {modules[code].name}: {label(c)} {word}')
        if changes:
            self.db.add(ModuleAccessAudit(actor=self.me.full_name, role_code=f'USER {emp.employee_code}'[:50],
                                          detail='\n'.join(changes)))
        await self.db.commit()
        out = await self.person(emp.id)
        out['saved'] = {'changes': len(changes)}
        return out

    async def audit(self):
        rows = (await self.db.scalars(
            select(ModuleAccessAudit).order_by(ModuleAccessAudit.created_at.desc()).limit(200))).all()
        return [{'actor': r.actor, 'role': r.role_code, 'detail': r.detail, 'at': r.created_at.isoformat()} for r in rows]
