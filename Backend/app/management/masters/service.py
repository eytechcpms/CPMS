"""Master Data: list, add, edit and delete the values of each HR list (see kinds.py).

Employees store the value's name (department, grade ...), so a rename is carried to every employee who has the old
name, and a value someone still uses, or that has values under it, cannot be deleted (deactivate it instead: it then
stops being offered in the upload's drop-downs and is refused on upload, but the people who have it keep it).
"""
import re

from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.management.masters.kinds import KIND_BY_KEY, KINDS, STORED, Kind
from app.models.entities import Employee, State
from app.models.hr_master import HrMaster


def norm(s) -> str:
    """Trimmed, single-spaced text ('HEAD OFFICE  -  Tripura' -> 'HEAD OFFICE - Tripura')."""
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def key(s) -> str:
    return norm(s).lower()


def kind_of(k: str) -> Kind:
    if k not in KIND_BY_KEY:
        raise HTTPException(404, f'Unknown master list: {k}')
    return KIND_BY_KEY[k]


async def _usage(db: AsyncSession, kind: Kind) -> dict[str, int]:
    col = getattr(Employee, kind.employee_col)
    rows = (await db.execute(select(col, func.count()).where(col.is_not(None)).group_by(col))).all()
    return {(v if kind.key == 'state' else key(v)): int(n) for v, n in rows}


async def summary(db: AsyncSession) -> list[dict]:
    counts = {k: (int(t or 0), int(a or 0)) for k, t, a in (await db.execute(
        select(HrMaster.kind, func.count(), func.sum(case((HrMaster.is_active == True, 1), else_=0)))  # noqa: E712
        .group_by(HrMaster.kind))).all()}
    st_total = int(await db.scalar(select(func.count()).select_from(State)) or 0)
    st_active = int(await db.scalar(select(func.count()).select_from(State).where(State.is_active == True)) or 0)  # noqa: E712
    counts['state'] = (st_total, st_active)
    return [{'key': k.key, 'label': k.label, 'group': k.group, 'parent': k.parent,
             'parent_label': KIND_BY_KEY[k.parent].label if k.parent else None, 'hint': k.hint,
             'has_system_role': k.key == 'job_role', 'code_required': k.key == 'state',
             'total': counts.get(k.key, (0, 0))[0], 'active': counts.get(k.key, (0, 0))[1]} for k in KINDS]


async def list_kind(db: AsyncSession, k: str) -> dict:
    kind = kind_of(k)
    used = await _usage(db, kind)
    if kind.key == 'state':
        rows = (await db.scalars(select(State).order_by(State.name))).all()
        items = [{'id': s.id, 'code': s.code, 'name': s.name, 'parent_id': None, 'parent': None, 'system_role': None,
                  'description': None, 'sort_order': 0, 'is_active': s.is_active, 'used': used.get(s.id, 0),
                  'children': 0, 'updated_at': s.updated_at, 'updated_by': None} for s in rows]
        return {'kind': kind.key, 'items': items, 'parents': []}
    rows = (await db.scalars(select(HrMaster).where(HrMaster.kind == kind.key)
                             .order_by(HrMaster.sort_order, HrMaster.name))).all()
    parents = []
    pname = {}
    if kind.parent:
        prow = (await db.scalars(select(HrMaster).where(HrMaster.kind == kind.parent).order_by(HrMaster.name))).all()
        pname = {p.id: p.name for p in prow}
        parents = [{'id': p.id, 'name': p.name, 'is_active': p.is_active} for p in prow]
    child_kind = next((c.key for c in KINDS if c.parent == kind.key), None)
    children = {}
    if child_kind:
        children = {pid: int(n) for pid, n in (await db.execute(
            select(HrMaster.parent_id, func.count()).where(HrMaster.kind == child_kind).group_by(HrMaster.parent_id))).all()}
    items = [{'id': r.id, 'code': r.code, 'name': r.name, 'parent_id': r.parent_id, 'parent': pname.get(r.parent_id),
              'system_role': r.system_role, 'description': r.description, 'sort_order': r.sort_order,
              'is_active': r.is_active, 'used': used.get(key(r.name), 0), 'children': children.get(r.id, 0),
              'updated_at': r.updated_at, 'updated_by': r.updated_by} for r in rows]
    return {'kind': kind.key, 'items': items, 'parents': parents}


async def _check(db: AsyncSession, kind: Kind, body: dict, me: str | None) -> dict:
    name = norm(body.get('name'))
    if not name:
        raise HTTPException(422, 'Name is required.')
    if len(name) > 150:
        raise HTTPException(422, 'Name must be at most 150 characters.')
    code = norm(body.get('code')) or None
    if kind.key == 'state':
        if not code:
            raise HTTPException(422, 'Code is required for a state (for example RJ).')
        code = code.upper()
        if len(code) > 10:
            raise HTTPException(422, 'A state code is at most 10 characters.')
        clash = await db.scalar(select(State).where((func.lower(State.name) == name.lower()) | (func.upper(State.code) == code)))
        if clash and clash.id != me:
            raise HTTPException(409, f'A state with that name or code already exists ({clash.code} {clash.name}).')
        return {'name': name, 'code': code}
    clash = await db.scalar(select(HrMaster).where(HrMaster.kind == kind.key, func.lower(HrMaster.name) == name.lower()))
    if clash and clash.id != me:
        raise HTTPException(409, f'"{clash.name}" is already in the {kind.label} list.')
    if code:
        clash = await db.scalar(select(HrMaster).where(HrMaster.kind == kind.key, func.lower(HrMaster.code) == code.lower()))
        if clash and clash.id != me:
            raise HTTPException(409, f'The code "{code}" is already used by "{clash.name}".')
    parent_id = body.get('parent_id') or None
    if kind.parent:
        if not parent_id:
            raise HTTPException(422, f'Pick the {KIND_BY_KEY[kind.parent].label} this belongs to.')
        p = await db.get(HrMaster, parent_id)
        if not p or p.kind != kind.parent:
            raise HTTPException(422, f'That {KIND_BY_KEY[kind.parent].label} does not exist.')
    else:
        parent_id = None
    system_role = (norm(body.get('system_role')) or None) if kind.key == 'job_role' else None
    if system_role:
        from app.models.entities import Designation
        if not await db.scalar(select(Designation.code).where(Designation.code == system_role.upper())):
            raise HTTPException(422, f'System role {system_role} does not exist.')
        system_role = system_role.upper()
    return {'name': name, 'code': code, 'parent_id': parent_id, 'system_role': system_role,
            'description': (norm(body.get('description')) or None), 'sort_order': int(body.get('sort_order') or 0)}


async def create(db: AsyncSession, k: str, body: dict, actor: str) -> dict:
    kind = kind_of(k)
    v = await _check(db, kind, body, None)
    active = body.get('is_active', True) is not False
    if kind.key == 'state':
        row = State(code=v['code'], name=v['name'], is_active=active)
    else:
        row = HrMaster(kind=kind.key, is_active=active, updated_by=actor[:100], **v)
    db.add(row)
    await db.commit()
    return {'id': row.id, 'name': row.name}


async def update_value(db: AsyncSession, k: str, item_id: str, body: dict, actor: str) -> dict:
    kind = kind_of(k)
    row = await db.get(State if kind.key == 'state' else HrMaster, item_id)
    if not row or (kind.key != 'state' and row.kind != kind.key):
        raise HTTPException(404, 'Value not found.')
    v = await _check(db, kind, body, row.id)
    renamed = 0
    if kind.key != 'state' and v['name'] != row.name:
        col = getattr(Employee, kind.employee_col)
        res = await db.execute(update(Employee).where(func.lower(col) == row.name.lower()).values({kind.employee_col: v['name']}))
        renamed = res.rowcount or 0
    for f, val in v.items():
        setattr(row, f, val)
    if 'is_active' in body:
        row.is_active = bool(body['is_active'])
    if kind.key != 'state':
        row.updated_by = actor[:100]
    await db.commit()
    return {'id': row.id, 'name': row.name, 'employees_renamed': renamed}


async def delete_value(db: AsyncSession, k: str, item_id: str) -> None:
    kind = kind_of(k)
    row = await db.get(State if kind.key == 'state' else HrMaster, item_id)
    if not row or (kind.key != 'state' and row.kind != kind.key):
        raise HTTPException(404, 'Value not found.')
    used = await _usage(db, kind)
    n = used.get(row.id if kind.key == 'state' else key(row.name), 0)
    if n:
        raise HTTPException(409, f'{n} employee(s) have "{row.name}". Deactivate it instead, or change those employees first.')
    if kind.key == 'state':
        from app.models.location import LocationNode
        if await db.scalar(select(func.count()).select_from(LocationNode).where(LocationNode.state_id == row.id)):
            raise HTTPException(409, f'{row.name} has projects in the Location Master. Deactivate it instead.')
    else:
        kids = await db.scalar(select(func.count()).select_from(HrMaster).where(HrMaster.parent_id == row.id))
        if kids:
            raise HTTPException(409, f'{kids} value(s) sit under "{row.name}". Move or delete them first, or deactivate it.')
    await db.delete(row)
    await db.commit()


class MasterIndex:
    """Every list's active values, for the employee upload: canonical names and each value's parent name."""

    def __init__(self):
        self.names: dict[str, dict[str, str]] = {k: {} for k in STORED}       # kind -> {key(name): name}
        self.parent_of: dict[str, dict[str, str | None]] = {k: {} for k in STORED}  # kind -> {key(name): parent name}
        self.system_role: dict[str, str | None] = {}                         # key(job role) -> designation code
        self.inactive: dict[str, set[str]] = {k: set() for k in STORED}

    @classmethod
    async def load(cls, db: AsyncSession) -> 'MasterIndex':
        ix = cls()
        try:
            rows = (await db.scalars(select(HrMaster))).all()
        except Exception:   # table not created yet (scripts/add_master_data_module.py): no lists, nothing checked
            await db.rollback()
            return ix
        by_id = {r.id: r for r in rows}
        for r in rows:
            if r.kind not in ix.names:
                continue
            if not r.is_active:
                ix.inactive[r.kind].add(key(r.name))
                continue
            ix.names[r.kind][key(r.name)] = r.name
            ix.parent_of[r.kind][key(r.name)] = by_id[r.parent_id].name if r.parent_id in by_id else None
            if r.kind == 'job_role':
                ix.system_role[key(r.name)] = r.system_role
        return ix

    def options(self, kind: str) -> list[str]:
        return sorted(self.names.get(kind, {}).values(), key=str.lower)
