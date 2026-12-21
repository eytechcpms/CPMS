"""Location Master (Setup): State > Project > Circle > Division > Sub-division.

GET    /location-master/states                         states with their project counts
POST   /location-master/states                         add a state            PUT /location-master/states/{id}
GET    /location-master/children?state_id&parent_id    the level under a state / node, with breadcrumb and counts
GET    /location-master/search?q                        find projects, circles, divisions, sub-divisions by code / name
POST   /location-master/nodes                          add a project / circle / division / sub-division
PUT    /location-master/nodes/{id}                     edit, deactivate or reactivate (cascade=true for the branch)
GET    /location-master/template?state_id&parent_id    Excel template with the columns for the levels below the choice
GET    /location-master/export?state_id&parent_id      the branch in the same columns (edit and upload again)
POST   /location-master/upload?state_id&parent_id&commit  preview (commit=false) or import an Excel / CSV file

Reading needs location:read (or :manage); changes need location:manage.
"""
import re

import asyncio
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.entities import State
from app.models.location import LocationNode
from app.management.locations import service as svc
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/location-master', tags=['Location Master'])
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
UPLOAD_LIMIT_MB = 100


def can(p: Principal, write=False) -> None:
    perms = p.permissions
    if 'location:manage' in perms or '*' in perms or (not write and 'location:read' in perms):
        return
    raise HTTPException(403, 'You do not have access to change the Location Master.' if write
                        else 'You do not have access to the Location Master.')


def who(p: Principal) -> str:
    return (p.employee.full_name or p.employee.username)[:100]


async def get_state(db, state_id) -> State:
    st = await db.get(State, state_id) if state_id else None
    if not st:
        raise HTTPException(404, 'State not found')
    return st


async def get_anchor(db, state: State, parent_id: str | None) -> LocationNode | None:
    if not parent_id:
        return None
    n = await db.get(LocationNode, parent_id)
    if not n or n.state_id != state.id:
        raise HTTPException(404, 'That project / circle / division is not under this state.')
    return n


# ----------------------------------------------------------------------------- states
@router.get('/states')
async def states(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p)
    tree = await svc.Tree.load(db)
    kinds = {name.lower(): kind for _c, name, kind in svc.INDIA_STATES}
    out = []
    for s in sorted(tree.states.values(), key=lambda s: s.name):
        desc = tree.descendants(s.id)
        out.append({'id': s.id, 'code': s.code, 'name': s.name, 'is_active': s.is_active,
                    'kind': kinds.get(s.name.lower(), 'State'),
                    **{f'{lv.lower()}_count': sum(1 for x in desc if x.level == lv) for lv in svc.LEVELS}})
    return out


class StateIn(BaseModel):
    code: str = Field(min_length=2, max_length=10)
    name: str = Field(min_length=2, max_length=100)
    is_active: bool = True


@router.post('/states')
async def add_state(body: StateIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, True)
    code, name = body.code.strip().upper(), body.name.strip()
    if not re.fullmatch(r'[A-Z0-9]{2,10}', code):
        raise HTTPException(422, {'message': 'Check the state.', 'errors': [{'field': 'code', 'message': 'Use 2-10 letters or digits.'}]})
    for s in (await db.scalars(select(State))).all():
        if s.code.upper() == code:
            raise HTTPException(422, {'message': 'Check the state.', 'errors': [{'field': 'code', 'message': f'{code} is already {s.name}.'}]})
        if s.name.strip().lower() == name.lower():
            raise HTTPException(422, {'message': 'Check the state.', 'errors': [{'field': 'name', 'message': f'{name} already exists.'}]})
    s = State(code=code, name=name, is_active=body.is_active)
    db.add(s)
    await db.commit()
    return {'id': s.id, 'code': s.code, 'name': s.name, 'is_active': s.is_active}


@router.put('/states/{state_id}')
async def edit_state(state_id: str, body: StateIn, db: AsyncSession = Depends(get_db),
                     p: Principal = Depends(current_principal)):
    can(p, True)
    s = await get_state(db, state_id)
    name = body.name.strip()
    if body.code.strip().upper() != s.code:
        raise HTTPException(422, {'message': 'Check the state.', 'errors': [{'field': 'code', 'message': 'A state code cannot change once set.'}]})
    for o in (await db.scalars(select(State).where(State.id != s.id))).all():
        if o.name.strip().lower() == name.lower():
            raise HTTPException(422, {'message': 'Check the state.', 'errors': [{'field': 'name', 'message': f'{name} already exists.'}]})
    s.name, s.is_active = name, body.is_active
    sync = await svc.sync_flat(db)
    await db.commit()
    return {'id': s.id, 'code': s.code, 'name': s.name, 'is_active': s.is_active, 'sync': sync}


# ----------------------------------------------------------------------------- browse
@router.get('/children')
async def children(state_id: str, parent_id: str | None = None, db: AsyncSession = Depends(get_db),
                   p: Principal = Depends(current_principal)):
    can(p)
    st = await get_state(db, state_id)
    anchor = await get_anchor(db, st, parent_id)
    tree = await svc.Tree.load(db)
    level = svc.CHILD[anchor.level if anchor else 'STATE']
    kids = sorted(tree.children(st.id, anchor.id if anchor else None), key=lambda n: (not n.is_active, n.code))
    crumbs = [{'level': 'STATE', 'id': st.id, 'code': st.code, 'name': st.name}]
    if anchor:
        crumbs += [{'level': n.level, 'id': n.id, 'code': n.code, 'name': n.name} for n in tree.path(tree.nodes[anchor.id])]
    return {'state': {'id': st.id, 'code': st.code, 'name': st.name, 'is_active': st.is_active},
            'node': svc.node_dict(tree.nodes[anchor.id], tree) if anchor else None,
            'level': level, 'level_label': svc.LABEL.get(level) if level else None,
            'breadcrumb': crumbs, 'items': [svc.node_dict(n, tree) for n in kids]}


@router.get('/search')
async def search(q: str = Query(min_length=2), db: AsyncSession = Depends(get_db),
                 p: Principal = Depends(current_principal)):
    can(p)
    tree = await svc.Tree.load(db)
    ql = q.strip().lower()
    hits = [n for n in tree.nodes.values() if ql in n.code.lower() or ql in n.name.lower()]
    hits.sort(key=lambda n: (svc.LEVELS.index(n.level), n.code))
    out = []
    for n in hits[:50]:
        st = tree.states.get(n.state_id)
        out.append({**svc.node_dict(n), 'state_name': st.name if st else None,
                    'path': ' > '.join([st.name if st else '?'] + [f'{x.code} {x.name}' for x in tree.path(n)[:-1]])})
    return out


# ----------------------------------------------------------------------------- add / edit
class NodeIn(BaseModel):
    state_id: str
    parent_id: str | None = None
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    tender_no: str | None = Field(None, max_length=20)
    discom: str | None = Field(None, max_length=100)
    zone_code: str | None = Field(None, max_length=40)
    zone_name: str | None = Field(None, max_length=150)
    is_active: bool = True


async def check_unique(db, tree: svc.Tree, level, state_id, parent_id, code, tender_no, self_id=None):
    errors = {}
    dup = tree.by_key.get((level, parent_id, state_id, code.upper()))
    if dup and dup.id != self_id:
        errors['code'] = f'{code} already exists here ({dup.name}).'
    if level == 'PROJECT':
        for n in tree.nodes.values():
            if n.level != 'PROJECT' or n.id == self_id:
                continue
            if n.code.upper() == code.upper() and 'code' not in errors:
                errors['code'] = f'Project {code} already exists under {tree.states[n.state_id].name}.'
            if (n.tender_no or n.code) == (tender_no or code):
                errors['tender_no'] = f'Tender No {tender_no or code} is already used by {n.code}.'
    if errors:
        raise HTTPException(422, {'message': 'Check the highlighted fields.',
                                  'errors': [{'field': k, 'message': v} for k, v in errors.items()]})


def clean_body(body: NodeIn, level: str) -> dict:
    d = {'code': body.code.strip(), 'name': re.sub(r'\s+', ' ', body.name).strip()}
    if level == 'PROJECT':
        d['tender_no'] = (body.tender_no or '').strip() or None
        d['discom'] = (body.discom or '').strip() or None
    if level == 'CIRCLE':
        d['zone_code'] = (body.zone_code or '').strip() or None
        d['zone_name'] = (body.zone_name or '').strip() or None
    return d


@router.post('/nodes')
async def add_node(body: NodeIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, True)
    st = await get_state(db, body.state_id)
    parent = await get_anchor(db, st, body.parent_id)
    level = svc.CHILD[parent.level if parent else 'STATE']
    if not level:
        raise HTTPException(422, 'A sub-division has no lower level.')
    if parent is not None and not parent.is_active:
        raise HTTPException(409, f'{parent.name} is inactive; reactivate it first.')
    d = clean_body(body, level)
    tree = await svc.Tree.load(db)
    await check_unique(db, tree, level, st.id, parent.id if parent else None, d['code'], d.get('tender_no'))
    n = LocationNode(id=svc.new_id(), level=level, state_id=st.id, parent_id=parent.id if parent else None,
                     source='MANUAL', updated_by=who(p), is_active=True, **d)
    n.project_id = n.id if level == 'PROJECT' else parent.project_id
    db.add(n)
    sync = await svc.sync_flat(db)
    await db.commit()
    return {**svc.node_dict(n), 'sync': sync}


@router.put('/nodes/{node_id}')
async def edit_node(node_id: str, body: NodeIn, cascade: bool = False, db: AsyncSession = Depends(get_db),
                    p: Principal = Depends(current_principal)):
    can(p, True)
    n = await db.get(LocationNode, node_id)
    if not n:
        raise HTTPException(404, 'Not found')
    d = clean_body(body, n.level)
    tree = await svc.Tree.load(db)
    await check_unique(db, tree, n.level, n.state_id, n.parent_id, d['code'], d.get('tender_no'), self_id=n.id)
    if body.is_active and not n.is_active and n.parent_id and not tree.nodes[n.parent_id].is_active:
        raise HTTPException(409, f'{tree.nodes[n.parent_id].name} is inactive; reactivate it first.')
    affected = 0
    if not body.is_active and n.is_active:
        below = tree.descendants(n.id, active_only=True)
        if below and not cascade:
            raise HTTPException(409, {'message': f'{n.name} has {len(below)} active location(s) under it.',
                                      'needs_cascade': True, 'count': len(below)})
        for x in below:
            x.is_active, x.updated_by = False, who(p)
        affected = len(below)
    if body.is_active and not n.is_active and cascade:
        for x in tree.descendants(n.id, active_only=False):
            x.is_active, x.updated_by = True, who(p)
            affected += 1
    for f, v in d.items():
        setattr(n, f, v)
    n.is_active, n.updated_by = body.is_active, who(p)
    sync = await svc.sync_flat(db)
    await db.commit()
    return {**svc.node_dict(n), 'affected': affected, 'sync': sync}


# ----------------------------------------------------------------------------- template / export / upload
def xlsx(content: bytes, name: str) -> Response:
    return Response(content, media_type=XLSX, headers={'Content-Disposition': f'attachment; filename="{name}"'})


def file_label(st: State, anchor) -> str:
    return re.sub(r'[^A-Za-z0-9_-]+', '_', f'{st.code}_{anchor.code}' if anchor else st.code)


def instructions(st: State, anchor, tree: svc.Tree, header) -> list[tuple[str, str]]:
    chosen = [('State', f'{st.code} - {st.name}')]
    if anchor:
        chosen += [(svc.LABEL[x.level], f'{x.code} - {x.name}') for x in tree.path(anchor)]
    return [('Location Master upload', ''), *chosen, ('', ''),
            ('Columns', ', '.join(header)),
            ('One row per', f'{svc.LABEL[svc.levels_below(anchor.level if anchor else "STATE")[-1]].lower()} '
                            '(or a shorter row to add a level with nothing under it yet)'),
            ('Codes', 'A code that already exists under the same parent is updated (its name and details); '
                      'a new code is added. Nothing is deleted by an upload.'),
            ('Blank cells', 'A blank name keeps the current one. Leave lower levels blank to stop the row there.'),
            ('WFM exports', 'A WFM installation export can be uploaded as it is: Tender No, Discom Name, Circle / '
                            'Division / Sub-Division Code and Name are read; other columns are ignored.'),
            ('Selected parameters', 'Rows whose code for a selected level differs from the selection are skipped.')]


@router.get('/template')
async def template(state_id: str, parent_id: str | None = None, db: AsyncSession = Depends(get_db),
                   p: Principal = Depends(current_principal)):
    can(p)
    st = await get_state(db, state_id)
    anchor = await get_anchor(db, st, parent_id)
    tree = await svc.Tree.load(db)
    header = svc.header_for(anchor.level if anchor else 'STATE')
    sample = {'Project Code': 'TN-60', 'Project Name': 'Genus Mewar Smart Metering SPV', 'Tender No': '60',
              'Discom': 'AVVNL', 'Circle Code': '1301000', 'Circle Name': 'Udaipur', 'Zone Code': '1300000',
              'Zone Name': 'CHIEF ENGINEER-Udaipur', 'Division Code': '1301100', 'Division Name': 'XEN (O&M) Udaipur',
              'Sub-Division Code': '1301110', 'Sub-Division Name': 'AEN (O&M) City-1'}
    content = svc.build_xlsx(header, [], instructions(st, anchor, tree, header), [sample[h] for h in header])
    return xlsx(content, f'Location_Template_{file_label(st, anchor)}.xlsx')


@router.get('/export')
async def export(state_id: str, parent_id: str | None = None, db: AsyncSession = Depends(get_db),
                 p: Principal = Depends(current_principal)):
    can(p)
    st = await get_state(db, state_id)
    anchor = await get_anchor(db, st, parent_id)
    tree = await svc.Tree.load(db)
    header = svc.header_for(anchor.level if anchor else 'STATE')
    rows = svc.leaf_rows(tree, st.id, anchor)
    return xlsx(svc.build_xlsx(header, rows, instructions(st, anchor, tree, header)),
                f'Location_Master_{file_label(st, anchor)}.xlsx')


@router.post('/upload')
async def upload(state_id: str, parent_id: str | None = None, commit: bool = False, file: UploadFile = File(...),
                 db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    can(p, True)
    st = await get_state(db, state_id)
    anchor = await get_anchor(db, st, parent_id)
    if anchor is not None and not anchor.is_active:
        raise HTTPException(409, f'{anchor.name} is inactive; reactivate it first.')
    content = await file.read()
    limit_mb = max(settings.max_upload_size_mb, UPLOAD_LIMIT_MB)  # WFM exports (DT / HTCT / LTCT) run to ~45 MB
    if len(content) > limit_mb * 1024 * 1024:
        raise HTTPException(413, f'File exceeds {limit_mb} MB. Upload the DT / HTCT / LTCT export, or keep only '
                                 'the location columns.')
    try:
        header, rows = await asyncio.to_thread(svc.read_table, file.filename or '', content)
        result = await svc.apply_upload(db, st, anchor, header, rows, commit, who(p))
    except ValueError as e:
        await db.rollback()
        raise HTTPException(422, str(e))
    if commit:
        await db.commit()
    else:
        await db.rollback()
    return {'file': file.filename, **result}
