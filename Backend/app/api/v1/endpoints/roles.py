"""Role Master (Admin only): create, rename, rank, deactivate and delete the access roles (Leadership, Functional
Admin, User ...). What a role may open and do is set in Module Access Master; here a new role can start as a copy of
an existing one. The six built-in roles cannot be deleted and ADMIN cannot be changed."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.entities import Employee, EmployeeRole, Role, RoleModule, RolePermission, RoleScope
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/role-master', tags=['Role Master'])

BUILT_IN = {'ADMIN', 'FUNCTIONAL_ADMIN', 'LEADERSHIP', 'TOP_MANAGEMENT', 'APPROVER', 'MANAGER', 'USER'}


def admin_only(p: Principal) -> None:
    if 'role:manage' not in p.permissions:
        raise HTTPException(403, 'Only the system administrator can manage roles.')


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    code: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=500)
    rank: int = Field(default=100, ge=1, le=1000)
    is_active: bool = True
    copy_from: str | None = None   # role code whose menu and permissions the new role starts with


def code_of(text: str) -> str:
    return re.sub(r'[^A-Z0-9]+', '_', text.upper()).strip('_')[:50]


async def row(db: AsyncSession, r: Role) -> dict:
    users = await db.scalar(select(func.count()).select_from(EmployeeRole).join(
        Employee, Employee.id == EmployeeRole.employee_id).where(EmployeeRole.role_id == r.id, Employee.is_active == True))  # noqa: E712
    mods = await db.scalar(select(func.count()).select_from(RoleModule).where(RoleModule.role_id == r.id, RoleModule.can_view == True))  # noqa: E712
    perms = await db.scalar(select(func.count()).select_from(RolePermission).where(RolePermission.role_id == r.id))
    return {'code': r.code, 'name': r.name, 'description': r.description, 'rank': r.rank, 'is_active': r.is_active,
            'users': int(users or 0), 'modules': int(mods or 0), 'permissions': int(perms or 0),
            'built_in': r.code in BUILT_IN, 'locked': r.code == 'ADMIN'}


@router.get('')
async def list_roles(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    admin_only(p)
    roles = (await db.scalars(select(Role).order_by(Role.rank, Role.name))).all()
    return {'roles': [await row(db, r) for r in roles]}


@router.get('/{code}/users')
async def role_users(code: str, q: str = '', offset: int = 0, limit: int = 30, db: AsyncSession = Depends(get_db),
                     p: Principal = Depends(current_principal)):
    """One page of the people holding a role (read without waiting on writers)."""
    admin_only(p)
    rid = await db.scalar(select(Role.id).where(Role.code == code))
    if not rid:
        raise HTTPException(404, 'Role not found')
    cond = [EmployeeRole.role_id == rid, Employee.is_active == True]  # noqa: E712
    if q.strip():
        like = f'%{q.strip()}%'
        cond.append(or_(Employee.full_name.ilike(like), Employee.employee_code.ilike(like)))
    base = (select(Employee.employee_code, Employee.full_name, Employee.designation_code, Employee.project)
            .join(EmployeeRole, EmployeeRole.employee_id == Employee.id).where(*cond)
            .with_hint(Employee, 'WITH (NOLOCK)', 'mssql').with_hint(EmployeeRole, 'WITH (NOLOCK)', 'mssql'))
    limit = max(1, min(limit, 100))
    rows = (await db.execute(base.order_by(Employee.full_name).offset(max(offset, 0)).limit(limit + 1))).all()
    return {'users': [{'code': c, 'name': n, 'designation': d, 'project': pr} for c, n, d, pr in rows[:limit]],
            'more': len(rows) > limit}


# ---------------------------------------------------------------------------------------------- assignment
class AssignIn(BaseModel):
    roles: list[str] = Field(default_factory=list)   # roles on top of the default USER


class BulkIn(BaseModel):
    employee_codes: list[str] = Field(min_length=1, max_length=500)
    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


async def _roles_by_code(db) -> dict[str, Role]:
    return {r.code: r for r in (await db.scalars(select(Role).where(Role.is_active == True))).all()}  # noqa: E712


async def _held(db, ids) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for i in range(0, len(ids), 500):
        rows = (await db.execute(select(EmployeeRole.employee_id, Role.code).join(Role, Role.id == EmployeeRole.role_id)
                                 .where(EmployeeRole.employee_id.in_(ids[i:i + 500]))
                                 .with_hint(EmployeeRole, 'WITH (NOLOCK)', 'mssql'))).all()
        for e, c in rows:
            out.setdefault(e, []).append(c)
    return out


def _audit(db, p, role_code, detail):
    from app.models.module_access import ModuleAccessAudit
    db.add(ModuleAccessAudit(actor=p.employee.full_name or p.employee.employee_code, role_code=role_code, detail=detail[:2000]))


@router.get('/designations')
async def designations(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Every designation held by an active person, with its title and head-count (for the filter)."""
    admin_only(p)
    from app.models.entities import Designation
    counts = dict((await db.execute(select(Employee.designation_code, func.count()).where(
        Employee.is_active == True, Employee.designation_code.is_not(None))  # noqa: E712
        .group_by(Employee.designation_code).with_hint(Employee, 'WITH (NOLOCK)', 'mssql'))).all())
    titles = {c: (t or n or c) for c, t, n in (await db.execute(select(Designation.code, Designation.title, Designation.name))).all()}
    return {'designations': sorted(({'code': c, 'title': titles.get(c, c), 'people': int(n)} for c, n in counts.items()),
                                   key=lambda d: -d['people'])}


@router.get('/assignments')
async def assignments(q: str = '', role: str = '', designation: str = '', offset: int = 0, limit: int = 40,
                      db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """People with the roles they hold. role='' any, 'USER_ONLY' = only the default role, or a role code."""
    admin_only(p)
    s = (select(Employee.id, Employee.employee_code, Employee.full_name, Employee.designation_code, Employee.project)
         .where(Employee.is_active == True).with_hint(Employee, 'WITH (NOLOCK)', 'mssql'))  # noqa: E712
    if q.strip():
        like = f'%{q.strip()}%'
        s = s.where(or_(Employee.full_name.ilike(like), Employee.employee_code.ilike(like)))
    if designation:
        s = s.where(Employee.designation_code == designation)
    if role:
        has = select(EmployeeRole.employee_id).join(Role, Role.id == EmployeeRole.role_id)
        if role == 'USER_ONLY':
            s = s.where(~Employee.id.in_(has.where(Role.code != 'USER')))
        else:
            s = s.where(Employee.id.in_(has.where(Role.code == role)))
    limit = max(1, min(limit, 100))
    total = await db.scalar(select(func.count()).select_from(s.subquery()))
    rows = (await db.execute(s.order_by(Employee.full_name).offset(max(offset, 0)).limit(limit))).all()
    held = await _held(db, [r[0] for r in rows])
    return {'people': [{'code': c, 'name': n, 'designation': d, 'project': pr, 'roles': sorted(held.get(i, []))}
                       for i, c, n, d, pr in rows], 'total': int(total or 0), 'more': offset + limit < int(total or 0)}


async def _set_roles(db, p, emp: Employee, wanted: set[str], by_code: dict[str, Role]) -> list[str]:
    """Make `emp` hold exactly `wanted` + USER. Returns the roles added/removed as text."""
    wanted = (wanted & set(by_code)) | {'USER'}
    mine = (await db.scalars(select(EmployeeRole).where(EmployeeRole.employee_id == emp.id))).all()
    code_of_id = {r.id: c for c, r in by_code.items()}
    have = {code_of_id.get(m.role_id): m for m in mine if code_of_id.get(m.role_id)}
    if emp.id == p.employee.id and 'ADMIN' in have and 'ADMIN' not in wanted:
        raise HTTPException(409, 'You cannot remove your own Admin role.')
    changes = []
    for c in sorted(wanted - set(have)):
        db.add(EmployeeRole(employee_id=emp.id, role_id=by_code[c].id))
        changes.append(f'+{c}')
    for c, m in have.items():
        if c not in wanted:
            await db.delete(m)
            changes.append(f'-{c}')
    return changes


@router.put('/assignments/{employee_code}')
async def assign(employee_code: str, body: AssignIn, db: AsyncSession = Depends(get_db),
                 p: Principal = Depends(current_principal)):
    admin_only(p)
    emp = await db.scalar(select(Employee).where(Employee.employee_code == employee_code))
    if not emp:
        raise HTTPException(404, 'Person not found')
    by_code = await _roles_by_code(db)
    bad = [c for c in body.roles if c not in by_code]
    if bad:
        raise HTTPException(422, f'Unknown or inactive role: {", ".join(bad)}')
    ch = await _set_roles(db, p, emp, set(body.roles), by_code)
    for c in ch:
        _audit(db, p, c[1:], f'{emp.full_name} ({emp.employee_code}): {"given" if c[0] == "+" else "removed"} {c[1:]}')
    await db.commit()
    held = await _held(db, [emp.id])
    return {'code': emp.employee_code, 'roles': sorted(held.get(emp.id, [])), 'changes': ch}


@router.post('/assignments/bulk')
async def assign_bulk(body: BulkIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    admin_only(p)
    by_code = await _roles_by_code(db)
    bad = [c for c in body.add + body.remove if c not in by_code]
    if bad:
        raise HTTPException(422, f'Unknown or inactive role: {", ".join(bad)}')
    if 'USER' in body.remove:
        raise HTTPException(422, 'The default User role stays with everyone.')
    emps = (await db.scalars(select(Employee).where(Employee.employee_code.in_(body.employee_codes)))).all()
    held = await _held(db, [e.id for e in emps])
    changed = skipped = 0
    for e in emps:
        wanted = (set(held.get(e.id, [])) | set(body.add)) - set(body.remove)
        try:
            ch = await _set_roles(db, p, e, wanted, by_code)
        except HTTPException:
            skipped += 1
            continue
        if ch:
            changed += 1
            _audit(db, p, ','.join(c[1:] for c in ch), f'{e.full_name} ({e.employee_code}): {" ".join(ch)}')
    await db.commit()
    return {'people': len(emps), 'changed': changed, 'skipped': skipped}


@router.post('')
async def create_role(body: RoleIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    admin_only(p)
    code = code_of(body.code or body.name)
    if not code:
        raise HTTPException(422, 'Give the role a name.')
    if await db.scalar(select(Role.id).where(Role.code == code)):
        raise HTTPException(409, f'A role with code {code} already exists.')
    if await db.scalar(select(Role.id).where(func.lower(Role.name) == body.name.strip().lower())):
        raise HTTPException(409, 'A role with this name already exists.')
    r = Role(code=code, name=body.name.strip(), description=(body.description or '').strip() or None,
             rank=body.rank, is_active=body.is_active)
    db.add(r)
    await db.flush()
    if body.copy_from:
        src = await db.scalar(select(Role).where(Role.code == body.copy_from))
        if not src:
            raise HTTPException(404, 'The role to copy from was not found.')
        for m in (await db.scalars(select(RoleModule).where(RoleModule.role_id == src.id))).all():
            db.add(RoleModule(role_id=r.id, module_id=m.module_id, can_view=m.can_view))
        for x in (await db.scalars(select(RolePermission).where(RolePermission.role_id == src.id))).all():
            db.add(RolePermission(role_id=r.id, permission_id=x.permission_id))
    await db.commit()
    return await row(db, r)


@router.put('/{code}')
async def update_role(code: str, body: RoleIn, db: AsyncSession = Depends(get_db),
                      p: Principal = Depends(current_principal)):
    admin_only(p)
    r = await db.scalar(select(Role).where(Role.code == code))
    if not r:
        raise HTTPException(404, 'Role not found')
    if r.code == 'ADMIN':
        raise HTTPException(403, 'The Admin role cannot be changed.')
    if await db.scalar(select(Role.id).where(func.lower(Role.name) == body.name.strip().lower(), Role.id != r.id)):
        raise HTTPException(409, 'A role with this name already exists.')
    if not body.is_active and await db.scalar(select(func.count()).select_from(EmployeeRole).join(
            Employee, Employee.id == EmployeeRole.employee_id).where(EmployeeRole.role_id == r.id, Employee.is_active == True)):  # noqa: E712
        raise HTTPException(409, 'People still hold this role; move them to another role before deactivating it.')
    r.name, r.description, r.rank, r.is_active = body.name.strip(), (body.description or '').strip() or None, body.rank, body.is_active
    await db.commit()
    return await row(db, r)


@router.delete('/{code}')
async def delete_role(code: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    admin_only(p)
    r = await db.scalar(select(Role).where(Role.code == code))
    if not r:
        raise HTTPException(404, 'Role not found')
    if r.code in BUILT_IN:
        raise HTTPException(403, 'Built-in roles cannot be deleted; deactivate it instead.')
    if await db.scalar(select(func.count()).select_from(EmployeeRole).where(EmployeeRole.role_id == r.id)):
        raise HTTPException(409, 'People still hold this role; move them to another role first.')
    for t in (RoleModule, RolePermission, RoleScope):
        await db.execute(delete(t).where(t.role_id == r.id))
    await db.delete(r)
    await db.commit()
    return {'deleted': code}
