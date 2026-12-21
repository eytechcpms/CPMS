"""Location Master: State > Project > Circle > Division > Sub-division.

States live in state_master; the four lower levels in location_node. After every change sync_flat() brings the tables
the rest of the app reads into step:
  project_master   one row per project (Tender No = the project's tender_no, or its code)
  location_master  one row per project x circle x division x sub-division (area owners, Installation Data)
  circle_master    one row per circle code (Circle scorecard)

Upload: the admin picks a state (and optionally a project, circle or division under it) and uploads an Excel / CSV
file whose columns describe the levels below that choice, e.g. with a project picked:
  Circle Code | Circle Name | Zone Code | Zone Name | Division Code | Division Name | Sub-Division Code | Sub-Division Name
WFM exports can be uploaded as they are (Tender No, Discom Name and the WFM column names are understood).
"""
import csv
import io
import re
import uuid
from collections import Counter, defaultdict

from sqlalchemy import select, func

from app.models.entities import State, CircleMaster, uid
from app.models.location import LocationNode, ProjectMaster, LocationMaster

LEVELS = ['PROJECT', 'CIRCLE', 'DIVISION', 'SUBDIVISION']
LABEL = {'STATE': 'State', 'PROJECT': 'Project', 'CIRCLE': 'Circle', 'DIVISION': 'Division', 'SUBDIVISION': 'Sub-division'}
CHILD = {'STATE': 'PROJECT', 'PROJECT': 'CIRCLE', 'CIRCLE': 'DIVISION', 'DIVISION': 'SUBDIVISION', 'SUBDIVISION': None}

# 28 states and 8 union territories. Codes already in state_master are kept (matched by name).
INDIA_STATES = [
    ('AP', 'Andhra Pradesh', 'State'), ('AR', 'Arunachal Pradesh', 'State'), ('AS', 'Assam', 'State'),
    ('BR', 'Bihar', 'State'), ('CG', 'Chhattisgarh', 'State'), ('GA', 'Goa', 'State'), ('GJ', 'Gujarat', 'State'),
    ('HR', 'Haryana', 'State'), ('HP', 'Himachal Pradesh', 'State'), ('JH', 'Jharkhand', 'State'),
    ('KA', 'Karnataka', 'State'), ('KL', 'Kerala', 'State'), ('MP', 'Madhya Pradesh', 'State'),
    ('MH', 'Maharashtra', 'State'), ('MN', 'Manipur', 'State'), ('ML', 'Meghalaya', 'State'),
    ('MZ', 'Mizoram', 'State'), ('NL', 'Nagaland', 'State'), ('OD', 'Odisha', 'State'), ('PB', 'Punjab', 'State'),
    ('RJ', 'Rajasthan', 'State'), ('SK', 'Sikkim', 'State'), ('TN', 'Tamil Nadu', 'State'),
    ('TS', 'Telangana', 'State'), ('TR', 'Tripura', 'State'), ('UP', 'Uttar Pradesh', 'State'),
    ('UK', 'Uttarakhand', 'State'), ('WB', 'West Bengal', 'State'),
    ('AN', 'Andaman and Nicobar Islands', 'UT'), ('CH', 'Chandigarh', 'UT'),
    ('DH', 'Dadra and Nagar Haveli and Daman and Diu', 'UT'), ('DL', 'Delhi', 'UT'),
    ('JK', 'Jammu and Kashmir', 'UT'), ('LA', 'Ladakh', 'UT'), ('LD', 'Lakshadweep', 'UT'),
    ('PY', 'Puducherry', 'UT'),
]

# Upload columns per level: (code headers, name headers, {extra field: headers}). Headers are matched ignoring case,
# spaces and punctuation; the first is the one the template uses.
COLUMNS = {
    'PROJECT': (['Project Code'], ['Project Name', 'Agency Name'],
                {'tender_no': ['Tender No', 'Tender Number'], 'discom': ['Discom', 'Discom Name']}),
    'CIRCLE': (['Circle Code'], ['Circle Name'], {'zone_code': ['Zone Code'], 'zone_name': ['Zone Name']}),
    'DIVISION': (['Division Code'], ['Division Name'], {}),
    'SUBDIVISION': (['Sub-Division Code', 'Sub Division Code', 'Subdivision Code'],
                    ['Sub-Division Name', 'Sub Division Name', 'Subdivision Name'], {}),
}
EXTRA_LABEL = {'tender_no': 'Tender No', 'discom': 'Discom', 'zone_code': 'Zone Code', 'zone_name': 'Zone Name'}
MAX_ERRORS = 200


def norm(h) -> str:
    return re.sub(r'[^a-z0-9]', '', str(h or '').lower())


def clean(v) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r'\s+', ' ', str(v)).strip()


async def ensure_states(db) -> int:
    """Adds every Indian state / UT missing from state_master. Returns how many were added."""
    have = (await db.scalars(select(State))).all()
    codes, names = {s.code.upper() for s in have}, {s.name.strip().lower() for s in have}
    added = 0
    for code, name, _kind in INDIA_STATES:
        if code in codes or name.lower() in names:
            continue
        db.add(State(code=code, name=name, is_active=True))
        added += 1
    await db.flush()
    return added


class Tree:
    """All nodes in memory (a few thousand rows at most) with lookups by parent and by key."""

    def __init__(self, nodes, states):
        self.nodes = {n.id: n for n in nodes}
        self.states = {s.id: s for s in states}
        self.kids = defaultdict(list)
        self.by_key = {}
        for n in nodes:
            self.kids[n.parent_id or f'state:{n.state_id}'].append(n)
            self.by_key[(n.level, n.parent_id, n.state_id, n.code.upper())] = n

    @classmethod
    async def load(cls, db):
        return cls((await db.scalars(select(LocationNode))).all(), (await db.scalars(select(State))).all())

    def children(self, state_id, parent_id, active_only=False):
        out = self.kids.get(parent_id or f'state:{state_id}', [])
        return [n for n in out if n.is_active] if active_only else list(out)

    def descendants(self, node_or_state_id, active_only=True):
        stack = (self.children(node_or_state_id, None, active_only) if node_or_state_id in self.states
                 else self.children(None, node_or_state_id, active_only))
        out = []
        while stack:
            n = stack.pop()
            out.append(n)
            stack.extend(self.children(None, n.id, active_only))
        return out

    def path(self, node):
        out = []
        while node is not None:
            out.append(node)
            node = self.nodes.get(node.parent_id) if node.parent_id else None
        return list(reversed(out))

    def add(self, n):
        self.nodes[n.id] = n
        self.kids[n.parent_id or f'state:{n.state_id}'].append(n)
        self.by_key[(n.level, n.parent_id, n.state_id, n.code.upper())] = n


def node_dict(n, tree: Tree | None = None):
    d = {'id': n.id, 'level': n.level, 'code': n.code, 'name': n.name, 'state_id': n.state_id, 'parent_id': n.parent_id,
         'project_id': n.project_id, 'tender_no': n.tender_no, 'discom': n.discom, 'zone_code': n.zone_code,
         'zone_name': n.zone_name, 'source': n.source, 'updated_by': n.updated_by, 'is_active': n.is_active,
         'updated_at': n.updated_at}
    if tree is not None:
        desc = tree.descendants(n.id)
        d['children'] = sum(1 for c in tree.children(None, n.id) if c.is_active)
        d['inactive_children'] = sum(1 for c in tree.children(None, n.id) if not c.is_active)
        for lv in LEVELS:
            d[f'{lv.lower()}_count'] = sum(1 for x in desc if x.level == lv)
    return d


# ----------------------------------------------------------------------------- sync into the app's tables
async def sync_flat(db) -> dict:
    """Bring project_master, location_master and circle_master into step with the hierarchy."""
    await db.flush()
    tree = await Tree.load(db)
    stats = Counter()
    projects = [n for n in tree.nodes.values() if n.level == 'PROJECT']

    def active_chain(n):
        return all(x.is_active for x in tree.path(n)) and tree.states.get(n.state_id) is not None

    # project_master
    pm = {p.code: p for p in (await db.scalars(select(ProjectMaster))).all()}
    pm_by_tender = {p.tender_no: p for p in pm.values()}
    live_codes = set()
    for n in projects:
        st = tree.states.get(n.state_id)
        desc = tree.descendants(n.id)
        tender = n.tender_no or n.code
        row = pm.get(n.code) or pm_by_tender.get(tender)
        if row is None:
            row = ProjectMaster(id=uid(), code=n.code, tender_no=tender)
            db.add(row)
            pm[n.code] = pm_by_tender[tender] = row
            stats['projects_added'] += 1
        row.code, row.tender_no, row.name, row.discom = n.code, tender, n.name, n.discom
        row.state_code, row.state_name = (st.code, st.name) if st else (None, None)
        row.circles = sum(1 for x in desc if x.level == 'CIRCLE')
        row.divisions = sum(1 for x in desc if x.level == 'DIVISION')
        row.subdivisions = sum(1 for x in desc if x.level == 'SUBDIVISION')
        row.is_active = n.is_active and active_chain(n)
        if row.is_active:
            live_codes.add(n.code)
    for code, row in pm.items():
        if code not in live_codes and row.is_active and not any(p.code == code for p in projects):
            row.is_active = False
            stats['projects_deactivated'] += 1

    # location_master: one row per active leaf path below a project
    want = {}
    for p in (x for x in projects if x.is_active and active_chain(x)):
        st = tree.states.get(p.state_id)
        tender = p.tender_no or p.code
        base = {'state_code': st.code, 'state_name': st.name, 'discom': p.discom, 'tender_no': tender,
                'project_code': p.code, 'project_name': p.name}
        for c in tree.children(None, p.id, True):
            cb = {**base, 'zone_code': c.zone_code, 'zone_name': c.zone_name, 'circle_code': c.code, 'circle_name': c.name}
            divs = tree.children(None, c.id, True)
            if not divs:
                want[(tender, c.code, '', '')] = {**cb, 'division_code': '', 'division_name': None,
                                                  'subdivision_code': '', 'subdivision_name': None}
            for d in divs:
                db_ = {**cb, 'division_code': d.code, 'division_name': d.name}
                subs = tree.children(None, d.id, True)
                if not subs:
                    want[(tender, c.code, d.code, '')] = {**db_, 'subdivision_code': '', 'subdivision_name': None}
                for s in subs:
                    want[(tender, c.code, d.code, s.code)] = {**db_, 'subdivision_code': s.code, 'subdivision_name': s.name}
    have = {(r.tender_no, r.circle_code, r.division_code, r.subdivision_code): r
            for r in (await db.scalars(select(LocationMaster))).all()}
    for k, v in want.items():
        r = have.get(k)
        if r is None:
            db.add(LocationMaster(id=uid(), **v, is_active=True))
            stats['locations_added'] += 1
        else:
            changed = any(getattr(r, f) != val for f, val in v.items()) or not r.is_active
            for f, val in v.items():
                setattr(r, f, val)
            r.is_active = True
            stats['locations_updated'] += changed
    for k, r in have.items():
        if k not in want and r.is_active:
            r.is_active = False
            stats['locations_deactivated'] += 1

    # circle_master: one row per circle code
    circles = {}
    for n in tree.nodes.values():
        if n.level == 'CIRCLE' and n.is_active and active_chain(n):
            circles.setdefault(n.code, n)
    cm = {c.code: c for c in (await db.scalars(select(CircleMaster))).all()}
    for code, n in circles.items():
        c = cm.get(code)
        if c is None:
            db.add(CircleMaster(id=uid(), code=code, name=n.name, state_id=n.state_id, is_active=True))
            stats['circles_added'] += 1
        else:
            c.name, c.state_id, c.is_active = n.name, n.state_id, True
    for code, c in cm.items():
        if code not in circles and c.is_active:
            c.is_active = False
            stats['circles_deactivated'] += 1
    await db.flush()
    return dict(stats)


async def seed_from_flat(db, who='WFM import') -> dict:
    """Creates the hierarchy from location_master / project_master (the WFM scan); existing nodes are kept."""
    await ensure_states(db)
    tree = await Tree.load(db)
    states = {s.code: s for s in tree.states.values()}
    projects = {p.code: p for p in (await db.scalars(select(ProjectMaster))).all()}
    stats = Counter()

    def get(level, parent, state_id, code, name, **extra):
        key = (level, parent.id if parent else None, state_id, code.upper())
        n = tree.by_key.get(key)
        if n is None:
            n = LocationNode(id=uid(), level=level, code=code, name=name or code, state_id=state_id,
                             parent_id=parent.id if parent else None, source='WFM', updated_by=who, is_active=True,
                             **{k: v for k, v in extra.items() if v})
            n.project_id = n.id if level == 'PROJECT' else parent.project_id
            db.add(n)
            tree.add(n)
            stats[level] += 1
        return n

    for r in (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all():  # noqa: E712
        st = states.get(r.state_code or '')
        if st is None:
            stats['no_state'] += 1
            continue
        pm = projects.get(r.project_code)
        p = get('PROJECT', None, st.id, r.project_code, (pm.name if pm else None) or r.project_name,
                tender_no=r.tender_no, discom=r.discom)
        if not r.circle_code:
            continue
        c = get('CIRCLE', p, st.id, r.circle_code, r.circle_name, zone_code=r.zone_code, zone_name=r.zone_name)
        if not r.division_code:
            continue
        d = get('DIVISION', c, st.id, r.division_code, r.division_name)
        if r.subdivision_code:
            get('SUBDIVISION', d, st.id, r.subdivision_code, r.subdivision_name)
    await db.flush()
    return dict(stats)


# ----------------------------------------------------------------------------- upload
def read_table(filename: str, content: bytes):
    """(header, rows) from an .xlsx / .xlsm / .csv file; rows are lists of cleaned strings."""
    name = (filename or '').lower()
    if name.endswith(('.xlsx', '.xlsm')):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = next((w for w in wb.worksheets if w.title.lower().startswith('location')), wb.worksheets[0])
        it = ws.iter_rows(values_only=True)
        header = [clean(h) for h in next(it, [])]
        rows = [[clean(v) for v in r] for r in it]
        wb.close()
        return header, rows
    if name.endswith('.csv'):
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = content.decode('cp1252', errors='replace')
        r = csv.reader(io.StringIO(text))
        header = [clean(h) for h in next(r, [])]
        return header, [[clean(v) for v in row] for row in r]
    raise ValueError('Upload an Excel (.xlsx) or CSV file.')


def levels_below(anchor_level: str):
    i = 0 if anchor_level == 'STATE' else LEVELS.index(anchor_level) + 1
    return LEVELS[i:]


def column_positions(header):
    idx = {norm(h): i for i, h in enumerate(header) if h}
    pos = {}
    for lv, (codes, names, extras) in COLUMNS.items():
        pos[lv] = {'code': next((idx[norm(h)] for h in codes if norm(h) in idx), None),
                   'name': next((idx[norm(h)] for h in names if norm(h) in idx), None),
                   **{f: next((idx[norm(h)] for h in hs if norm(h) in idx), None) for f, hs in extras.items()}}
    return pos


async def apply_upload(db, state: State, anchor: LocationNode | None, header, rows, commit: bool, who: str) -> dict:
    tree = await Tree.load(db)
    anchor_level = anchor.level if anchor else 'STATE'
    below = levels_below(anchor_level)
    if not below:
        raise ValueError('A sub-division has no lower level to upload into. Pick its division instead.')
    pos = column_positions(header)
    wfm_tender = below[0] == 'PROJECT' and pos['PROJECT']['code'] is None and pos['PROJECT']['tender_no'] is not None
    if pos[below[0]]['code'] is None and not wfm_tender:
        raise ValueError(f'The file needs a "{COLUMNS[below[0]][0][0]}" column (the level under the selected '
                         f'{LABEL[anchor_level].lower()}). Download the template for the exact columns.')
    anchor_col = pos.get(anchor_level, {}).get('code') if anchor else None
    project_codes = {n.code.upper(): n for n in tree.nodes.values() if n.level == 'PROJECT'}

    created, updated = Counter(), Counter()
    new_ids, updated_ids = set(), set()
    first_name = {}  # node id -> the first name the file gave it (later different names are reported, not applied)
    errors, error_count, skipped_other, blank = [], 0, 0, 0
    conflicts = Counter()

    def err(i, msg):
        nonlocal error_count
        error_count += 1
        if len(errors) < MAX_ERRORS:
            errors.append({'row': i + 2, 'message': msg})

    def val(r, i):
        return r[i] if i is not None and i < len(r) else ''

    for i, r in enumerate(rows):
        if not any(r):
            blank += 1
            continue
        if anchor_col is not None:
            v = val(r, anchor_col)
            if v and v.upper() != anchor.code.upper():
                skipped_other += 1
                continue
        parent = anchor
        for k, lv in enumerate(below):
            p = pos[lv]
            code = val(r, p['code'])
            if lv == 'PROJECT' and not code and wfm_tender:
                t = val(r, p['tender_no'])
                code = f'TN-{t}' if t else ''
            if not code:
                later = [x for x in below[k + 1:] if val(r, pos[x]['code'])]
                if later:
                    err(i, f'{LABEL[later[0]]} code {val(r, pos[later[0]]["code"])} is given without a {LABEL[lv].lower()} code.')
                break
            if len(code) > 40:
                err(i, f'{LABEL[lv]} code "{code[:20]}…" is longer than 40 characters.')
                break
            name = val(r, p['name'])[:200]
            extra = {f: val(r, p.get(f)) for f in COLUMNS[lv][2]}
            if lv == 'PROJECT':
                other = project_codes.get(code.upper())
                if other is not None and other.state_id != state.id:
                    err(i, f'Project {code} already exists under {tree.states[other.state_id].name}.')
                    break
            key = (lv, parent.id if parent else None, state.id, code.upper())
            n = tree.by_key.get(key)
            if n is None:
                n = LocationNode(id=uid(), level=lv, code=code, name=name or code, state_id=state.id,
                                 parent_id=parent.id if parent else None, source='UPLOAD', updated_by=who,
                                 is_active=True, **{f: v for f, v in extra.items() if v})
                n.project_id = n.id if lv == 'PROJECT' else parent.project_id
                if lv == 'PROJECT':
                    if not n.tender_no and wfm_tender and code.upper().startswith('TN-'):
                        n.tender_no = code[3:]
                    project_codes[code.upper()] = n
                tree.add(n)
                created[lv] += 1
                new_ids.add(n.id)
                if name:
                    first_name[n.id] = name
            else:
                if name and n.id in first_name and first_name[n.id] != name:
                    conflicts[f'{LABEL[lv]} {code}'] += 1  # the file names this code twice: keep the first
                    name = ''
                changes = {}
                if name and name != n.name:
                    changes['name'] = name
                for f, v in extra.items():
                    if v and v != getattr(n, f):
                        changes[f] = v
                if not n.is_active:
                    changes['is_active'] = True
                if changes and n.id not in new_ids:
                    if n.id not in updated_ids:
                        updated[lv] += 1
                        updated_ids.add(n.id)
                    if commit:
                        for f, v in changes.items():
                            setattr(n, f, v)
                        n.updated_by = who
                if name:
                    first_name.setdefault(n.id, name)
            parent = n
    if commit:
        for nid in new_ids:
            db.add(tree.nodes[nid])
        await db.flush()
        sync = await sync_flat(db)
    else:
        sync = None
    total_new = sum(created.values())
    return {'rows': len(rows), 'blank_rows': blank, 'skipped_other': skipped_other,
            'created': {LABEL[k]: v for k, v in created.items()}, 'updated': {LABEL[k]: v for k, v in updated.items()},
            'created_total': total_new, 'updated_total': sum(updated.values()),
            'errors': errors, 'error_count': error_count,
            'name_conflicts': [f'{k}: {v} rows' for k, v in conflicts.most_common(20)],
            'columns_used': [LABEL[lv] for lv in below if pos[lv]['code'] is not None or (lv == 'PROJECT' and wfm_tender)],
            'committed': commit, 'sync': sync}


# ----------------------------------------------------------------------------- template / export
def header_for(anchor_level: str):
    h = []
    for lv in levels_below(anchor_level):
        codes, names, extras = COLUMNS[lv]
        h += [codes[0], names[0]] + [EXTRA_LABEL[f] for f in extras]
    return h


def leaf_rows(tree: Tree, state_id, anchor: LocationNode | None, active_only=True):
    """Every path below the anchor, one row per deepest node, as the upload columns."""
    below = levels_below(anchor.level if anchor else 'STATE')
    out = []

    def cells(n):
        extras = COLUMNS[n.level][2]
        return [n.code, n.name] + [getattr(n, f) or '' for f in extras]

    def walk(n, acc):
        kids = tree.children(None, n.id, active_only)
        row = acc + cells(n)
        if not kids:
            out.append(row + [''] * (len(header_for(anchor.level if anchor else 'STATE')) - len(row)))
        for c in sorted(kids, key=lambda x: x.code):
            walk(c, row)

    starts = tree.children(state_id, anchor.id if anchor else None, active_only)
    for n in sorted(starts, key=lambda x: x.code):
        if n.level == below[0]:
            walk(n, [])
    return out


def build_xlsx(header, rows, info: list[tuple[str, str]], sample: list | None = None) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Locations'
    ws.append(header)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color='0B3558'), PatternFill('solid', fgColor='BAE3F7')
    for r in rows or ([sample] if sample else []):
        ws.append(r)
    for i, h in enumerate(header, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(14, len(h) + 4)
    ws.freeze_panes = 'A2'
    inf = wb.create_sheet('Instructions')
    for k, v in info:
        inf.append([k, v])
    inf['A1'].font = Font(bold=True, size=13)
    inf.column_dimensions['A'].width, inf.column_dimensions['B'].width = 26, 110
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def new_id() -> str:
    return str(uuid.uuid4())


async def project_count_by_state(db) -> dict:
    q = select(LocationNode.state_id, func.count()).where(LocationNode.level == 'PROJECT',
                                                         LocationNode.is_active == True).group_by(LocationNode.state_id)  # noqa: E712
    return dict((await db.execute(q)).all())
