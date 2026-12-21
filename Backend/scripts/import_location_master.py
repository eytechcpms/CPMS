"""Build the location master from the WFM exports and load it into the database.

Reads every CSV / Excel file under the WFM folder (one sub-folder per project, e.g. TN-60): DT, HTCT and LTCT meter
installation, Gateway installation, WC Smart NIC activity and WC consumer installation files. Zip files are skipped
(their extracted folders are read instead). Only the location columns are read:
Discom, Zone, Circle, Division, Sub-Division (code + name), Substation / Feeder / DT codes, Tender No, Agency Name.

Writes an Excel workbook (Summary with distinct counts, Projects, Circles, Divisions, Sub-divisions, Issues, Files)
and, unless --no-db, upserts:
  project_master   one row per project (Tender No)
  location_master  one row per project + circle + division + sub-division
  circle_master    one row per circle code (code, name, state); leads and targets are left as they are
  state_master     the state of each discom (only added when missing)

Files that OneDrive keeps online-only are skipped (and listed) unless --include-cloud is given, which makes OneDrive
download them while they are read (OneDrive must be running).

    python scripts/import_location_master.py --root "<WFM Files - Done>" [--out location_master.xlsx]
        [--workers 4] [--include-cloud] [--no-db] [--prune]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import csv
import os
import re
import stat
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, datetime, timezone

csv.field_size_limit(2 ** 31 - 1)

DISCOM_STATE = {'JDVVNL': ('RJ', 'Rajasthan'), 'AVVNL': ('RJ', 'Rajasthan'), 'JVVNL': ('RJ', 'Rajasthan')}
CATEGORIES = ('DT', 'HTCT', 'LTCT', 'GATEWAY', 'NIC', 'WC')
COLS = {  # field -> header names accepted (first found wins)
    'discom': ('Discom Name', 'Discom'),
    'zone_code': ('Zone Code',), 'zone_name': ('Zone Name',),
    'circle_code': ('Circle Code',), 'circle_name': ('Circle Name',),
    'division_code': ('Division Code',), 'division_name': ('Division Name',),
    'subdivision_code': ('Sub-Division Code', 'Sub Division Code', 'SubDivision Code'),
    'subdivision_name': ('Sub-Division Name', 'Sub Division Name', 'SubDivision Name'),
    'substation': ('Substation Code',), 'feeder': ('Feeder Code',), 'dt': ('DT Code',),
    'tender': ('Tender No',), 'agency': ('Agency Name',),
    'date': ('Installation Date & Time', 'Installation Date', 'Installation Date and Time'),
}
CLOUD_ATTRS = 0x400000 | 0x1000 | 0x40000  # RECALL_ON_DATA_ACCESS | OFFLINE | RECALL_ON_OPEN


def long_path(p: str) -> str:
    p = os.path.abspath(p)
    return p if p.startswith('\\\\?\\') or os.name != 'nt' else '\\\\?\\' + p


def category_of(name: str) -> str | None:
    n = name.upper()
    if 'GATEWAY' in n:
        return 'GATEWAY'
    if 'NIC' in n:
        return 'NIC'
    if 'WC' in n and 'CONSUMER' in n:
        return 'WC'
    if 'HTCT' in n:
        return 'HTCT'
    if 'LTCT' in n:
        return 'LTCT'
    if 'DT METER' in n or n.startswith('DT '):
        return 'DT'
    return None


def tender_of(rel: str) -> str | None:
    m = re.match(r'\s*TN[-_ ]?(\d+)', rel.split(os.sep)[0], re.I)
    return m.group(1) if m else None


def is_cloud_only(path: str) -> bool:
    try:
        return bool(getattr(os.stat(long_path(path)), 'st_file_attributes', 0) & CLOUD_ATTRS)
    except OSError:
        return True


def parse_day(v: str) -> date | None:
    m = re.match(r'\s*(\d{1,2})[-/](\d{1,2})[-/](\d{4})', v or '')
    if not m:
        m2 = re.match(r'\s*(\d{4})-(\d{2})-(\d{2})', v or '')
        if not m2:
            return None
        y, mo, d = (int(x) for x in m2.groups())
    else:
        d, mo, y = (int(x) for x in m.groups())
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def rows_of(path: str):
    """Header + rows of a CSV or the first sheet of an Excel file, as lists of strings."""
    if path.lower().endswith(('.xlsx', '.xlsm')):
        import openpyxl
        wb = openpyxl.load_workbook(long_path(path), read_only=True, data_only=True)
        for r in wb.worksheets[0].iter_rows(values_only=True):
            yield ['' if v is None else (v.strftime('%d-%m-%Y') if isinstance(v, (date, datetime)) else str(v))
                   for v in r]
        wb.close()
        return
    with open(long_path(path), encoding='utf-8-sig', errors='replace', newline='') as f:
        yield from csv.reader(f)


def scan_file(path: str, rel: str, cat: str, tender: str) -> dict:
    """Location aggregates of one file. Key = (tender, circle code, division code, sub-division code)."""
    t0 = time.time()
    agg = {}
    agency = Counter()
    tender_mismatch = Counter()
    rows = 0
    it = rows_of(path)
    header = [h.strip() for h in next(it, [])]
    pos = {}
    for field, names in COLS.items():
        for n in names:
            if n in header:
                pos[field] = header.index(n)
                break
    missing = [f for f in ('circle_code', 'division_code', 'subdivision_code') if f not in pos]
    if missing:
        return {'rel': rel, 'cat': cat, 'tender': tender, 'rows': 0, 'status': f'no {", ".join(missing)} column',
                'agg': {}, 'agency': {}, 'tender_mismatch': {}, 'secs': round(time.time() - t0, 1)}
    width = max(pos.values()) + 1

    def g(r, f):
        i = pos.get(f)
        return r[i].strip() if i is not None and i < len(r) else ''

    for r in it:
        if len(r) < width and not any(r):
            continue
        rows += 1
        key = (tender, g(r, 'circle_code'), g(r, 'division_code'), g(r, 'subdivision_code'))
        a = agg.get(key)
        if a is None:
            a = agg[key] = {'n': 0, 'discom': Counter(), 'zone': Counter(), 'circle_name': Counter(),
                            'division_name': Counter(), 'subdivision_name': Counter(), 'substation': set(),
                            'feeder': set(), 'dt': set(), 'first': None, 'last': None}
        a['n'] += 1
        for f in ('discom', 'circle_name', 'division_name', 'subdivision_name'):
            v = g(r, f)
            if v:
                a[f][v] += 1
        z = (g(r, 'zone_code'), g(r, 'zone_name'))
        if any(z):
            a['zone'][z] += 1
        for f in ('substation', 'feeder', 'dt'):
            v = g(r, f)
            if v:
                a[f].add(v)
        d = parse_day(g(r, 'date'))
        if d:
            a['first'] = d if a['first'] is None or d < a['first'] else a['first']
            a['last'] = d if a['last'] is None or d > a['last'] else a['last']
        ag = g(r, 'agency')
        if ag:
            agency[ag] += 1
        tn = g(r, 'tender')
        if tn and tn.lstrip('0') != tender.lstrip('0'):
            tender_mismatch[tn] += 1
    return {'rel': rel, 'cat': cat, 'tender': tender, 'rows': rows, 'status': 'read', 'agg': agg,
            'agency': dict(agency), 'tender_mismatch': dict(tender_mismatch), 'secs': round(time.time() - t0, 1)}


def safe_scan(args):
    path, rel, cat, tender = args
    try:
        return scan_file(path, rel, cat, tender)
    except Exception as e:  # noqa: BLE001 - one unreadable file must not stop the rest
        return {'rel': rel, 'cat': cat, 'tender': tender, 'rows': 0, 'status': f'failed: {type(e).__name__}: {e}'[:300],
                'agg': {}, 'agency': {}, 'tender_mismatch': {}, 'secs': 0}


def find_files(root: str, include_cloud: bool):
    todo, skipped = [], []
    for dirpath, _dirs, files in os.walk(long_path(root)):
        for fn in sorted(files):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, long_path(root))
            size = os.stat(full).st_size
            if not fn.lower().endswith(('.csv', '.xlsx', '.xlsm')):
                skipped.append({'rel': rel, 'cat': '', 'tender': tender_of(rel), 'size_mb': round(size / 2 ** 20),
                                'status': 'skipped: zip (its extracted folder is read)' if fn.lower().endswith('.zip')
                                else 'skipped: not a CSV / Excel file'})
                continue
            cat, tender = category_of(fn), tender_of(rel)
            if not cat or not tender:
                skipped.append({'rel': rel, 'cat': cat or '', 'tender': tender, 'size_mb': round(size / 2 ** 20),
                                'status': 'skipped: unknown file type' if not cat else 'skipped: no TN-xx folder'})
                continue
            if not include_cloud and is_cloud_only(full):
                skipped.append({'rel': rel, 'cat': cat, 'tender': tender, 'size_mb': round(size / 2 ** 20),
                                'status': 'skipped: online-only in OneDrive (use --include-cloud)'})
                continue
            todo.append((full, rel, cat, tender, size))
    return todo, skipped


def merge(results):
    loc = {}
    agency = defaultdict(Counter)
    for res in results:
        for tn, n in res['agency'].items():
            agency[res['tender']][tn] += n
        for key, a in res['agg'].items():
            m = loc.get(key)
            if m is None:
                m = loc[key] = {'rows': Counter(), 'discom': Counter(), 'zone': Counter(), 'circle_name': Counter(),
                                'division_name': Counter(), 'subdivision_name': Counter(), 'substation': set(),
                                'feeder': set(), 'dt': set(), 'first': None, 'last': None}
            m['rows'][res['cat']] += a['n']
            for f in ('discom', 'zone', 'circle_name', 'division_name', 'subdivision_name'):
                m[f].update(a[f])
            for f in ('substation', 'feeder', 'dt'):
                m[f] |= a[f]
            for f, better in (('first', min), ('last', max)):
                if a[f]:
                    m[f] = a[f] if m[f] is None else better(m[f], a[f])
    return loc, agency


def top(c: Counter):
    return c.most_common(1)[0][0] if c else None


def build(loc, agency):
    """Rows for location_master / project_master, plus the issues found."""
    issues = []
    sub_rows = []
    for (tender, cc, dc, sc), m in sorted(loc.items()):
        discom = top(m['discom'])
        st = DISCOM_STATE.get((discom or '').upper(), (None, None))
        zc, zn = top(m['zone']) or ('', '')
        variants = []
        for f, code in (('circle_name', cc), ('division_name', dc), ('subdivision_name', sc)):
            others = [n for n, _ in m[f].most_common()[1:]]
            if others:
                variants.append(f'{f.split("_")[0]} {code}: ' + ' / '.join(others))
        sub_rows.append({
            'state_code': st[0], 'state_name': st[1], 'discom': discom, 'zone_code': zc, 'zone_name': zn,
            'tender_no': tender, 'project_code': f'TN-{tender}', 'project_name': top(agency.get(tender, Counter())),
            'circle_code': cc, 'circle_name': top(m['circle_name']), 'division_code': dc,
            'division_name': top(m['division_name']), 'subdivision_code': sc, 'subdivision_name': top(m['subdivision_name']),
            'substations': len(m['substation']), 'feeders': len(m['feeder']), 'dts': len(m['dt']),
            **{f'{c.lower()}_rows': m['rows'][c] for c in CATEGORIES},
            'first_date': m['first'], 'last_date': m['last'],
            'name_variants': '; '.join(variants)[:1000] or None,
        })
        if not cc or not dc or not sc:
            issues.append(('Blank code', f'TN-{tender}', f'circle {cc or "-"} / division {dc or "-"} / sub-division '
                           f'{sc or "-"}', sum(m['rows'].values())))
        if not discom or st[0] is None:
            issues.append(('Unknown state', f'TN-{tender}', f'discom {discom!r} has no state mapping', sum(m['rows'].values())))
        for v in variants:
            issues.append(('Several names for one code', f'TN-{tender}', v, sum(m['rows'].values())))
    # A code that sits under different parents (e.g. a division under two circles).
    for child, parent in (('division_code', 'circle_code'), ('subdivision_code', 'division_code')):
        parents = defaultdict(set)
        for r in sub_rows:
            if r[child]:
                parents[r[child]].add(r[parent])
        for code, ps in parents.items():
            if len(ps) > 1:
                issues.append((f'{child.split("_")[0].title()} under several {parent.split("_")[0]}s', '', f'{code}: '
                               + ', '.join(sorted(ps)), 0))
    return sub_rows, issues


def level_rows(sub_rows, level):
    """Distinct circles / divisions per code across all projects."""
    out = {}
    for r in sub_rows:
        code = r[f'{level}_code']
        if not code:
            continue
        o = out.setdefault(code, {'state_code': r['state_code'], 'state_name': r['state_name'], 'discom': r['discom'],
                                  'zone_code': r['zone_code'], 'zone_name': r['zone_name'], 'projects': set(),
                                  'circle_code': r['circle_code'], 'circle_name': r['circle_name'],
                                  'division_code': r['division_code'], 'division_name': r['division_name'],
                                  'names': Counter(), 'divisions': set(), 'subdivisions': set(), 'substations': 0,
                                  'feeders': 0, 'dts': 0, 'rows': 0})
        o['projects'].add(r['project_code'])
        o['names'][r[f'{level}_name'] or ''] += 1
        o['divisions'].add(r['division_code'])
        o['subdivisions'].add(r['subdivision_code'])
        for f in ('substations', 'feeders', 'dts'):
            o[f] += r[f]
        o['rows'] += sum(r[f'{c.lower()}_rows'] for c in CATEGORIES)
    return out


def distinct(sub_rows, code_f, name_f=None):
    rs = [r for r in sub_rows if r[code_f]]
    return (len({r[code_f] for r in rs}), len({r[name_f] for r in rs if r[name_f]}) if name_f else None)


def write_excel(path, sub_rows, issues, files, agency, projects):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    head_font, head_fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='1F4E78')

    def sheet(title, header, rows, widths=None):
        ws = wb.create_sheet(title)
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head_font, head_fill, Alignment(wrap_text=True, vertical='center')
        for r in rows:
            ws.append(list(r))
        ws.freeze_panes = 'A2'
        if rows:
            ws.auto_filter.ref = ws.dimensions
        for i, h in enumerate(header, 1):
            w = (widths or {}).get(h) or min(45, max(10, len(str(h)) + 2, *(len(str(r[i - 1] or '')) + 1 for r in rows[:500])))
            ws.column_dimensions[get_column_letter(i)].width = w
        return ws

    # Summary: distinct counts, overall and per project.
    ws = wb.active
    ws.title = 'Summary'
    ws.append(['Location master from the WFM files', ''])
    ws['A1'].font = Font(bold=True, size=14)
    ws.append([f'Built {datetime.now():%d-%m-%Y %H:%M}; {sum(1 for f in files if f["status"] == "read")} files read, '
               f'{sum(1 for f in files if f["status"] != "read")} skipped / failed (see Files)', ''])
    ws.append([])
    ws.append(['Level', 'Distinct codes', 'Distinct names', 'Note'])
    for c in ws[4]:
        c.font, c.fill = head_font, head_fill
    states = {(r['state_code'], r['state_name']) for r in sub_rows if r['state_code']}
    lines = [
        ('State', len({s[0] for s in states}), len({s[1] for s in states}), ', '.join(sorted(f'{a} {b}' for a, b in states))),
        ('Discom', len({r['discom'] for r in sub_rows if r['discom']}), None,
         ', '.join(sorted({r['discom'] for r in sub_rows if r['discom']}))),
        ('Zone', *distinct(sub_rows, 'zone_code', 'zone_name'), None),
        ('Project', len(projects), len({p['name'] for p in projects if p['name']}), 'code TN-xx = Tender No; name = SPV / agency'),
        ('Circle', *distinct(sub_rows, 'circle_code', 'circle_name'), None),
        ('Division', *distinct(sub_rows, 'division_code', 'division_name'), None),
        ('Sub-division', *distinct(sub_rows, 'subdivision_code', 'subdivision_name'), None),
        ('Project x sub-division rows', len(sub_rows), None, 'rows in location_master'),
    ]
    for ln in lines:
        ws.append(list(ln))
    ws.append([])
    ws.append(['A circle / division can serve more than one project (e.g. the same circle in TN-96 and TN-97), so '
               'per-project counts below can add up to more than the distinct totals above.'])
    ws.append([])
    hdr = ['Project', 'Tender No', 'Name (agency / SPV)', 'Discom', 'State', 'Employee Master project', 'Zones',
           'Circles', 'Divisions', 'Sub-divisions', 'Substations', 'Feeders', 'DTs',
           *[f'{c} rows' for c in CATEGORIES]]
    ws.append(hdr)
    for c in ws[ws.max_row]:
        c.font, c.fill = head_font, head_fill
    for p in projects:
        ws.append([p['code'], p['tender_no'], p['name'], p['discom'], p['state_name'], p['employee_project'], p['zones'],
                   p['circles'], p['divisions'], p['subdivisions'], p['substations'], p['feeders'], p['dts'],
                   *[p['rows'][c] for c in CATEGORIES]])
    for col, w in zip('ABCDEFGHIJKLMNOPQRS', (16, 14, 48, 10, 12, 22, 8, 8, 10, 13, 12, 10, 10, 10, 10, 10, 11, 10, 10)):
        ws.column_dimensions[col].width = w

    sheet('Projects', ['Project code', 'Tender No', 'Project name (agency / SPV)', 'Discom', 'State code', 'State name',
                       'Employee Master project', 'Circles', 'Divisions', 'Sub-divisions', 'Other agency names'],
          [(p['code'], p['tender_no'], p['name'], p['discom'], p['state_code'], p['state_name'], p['employee_project'],
            p['circles'], p['divisions'], p['subdivisions'],
            ' / '.join(n for n, _ in agency.get(p['tender_no'], Counter()).most_common()[1:]) or None) for p in projects])

    for level, title in (('circle', 'Circles'), ('division', 'Divisions')):
        lv = level_rows(sub_rows, level)
        cols = ['State code', 'State name', 'Discom', 'Zone code', 'Zone name']
        if level == 'division':
            cols += ['Circle code', 'Circle name']
        cols += [f'{level.title()} code', f'{level.title()} name', 'Projects']
        cols += (['Divisions'] if level == 'circle' else []) + ['Sub-divisions', 'Substations', 'Feeders', 'DTs',
                                                                'Rows in files', 'Other names']
        rows = []
        for code, o in sorted(lv.items(), key=lambda kv: (kv[1]['discom'] or '', kv[1]['circle_code'], kv[0])):
            names = [n for n, _ in o['names'].most_common()]
            r = [o['state_code'], o['state_name'], o['discom'], o['zone_code'], o['zone_name']]
            if level == 'division':
                r += [o['circle_code'], o['circle_name']]
            r += [code, names[0] if names else None, ', '.join(sorted(o['projects']))]
            r += ([len(o['divisions'])] if level == 'circle' else []) + [len(o['subdivisions']), o['substations'],
                                                                         o['feeders'], o['dts'], o['rows'],
                                                                         ' / '.join(names[1:]) or None]
            rows.append(r)
        sheet(title, cols, rows)

    sub_cols = ['state_code', 'state_name', 'discom', 'zone_code', 'zone_name', 'project_code', 'tender_no',
                'project_name', 'circle_code', 'circle_name', 'division_code', 'division_name', 'subdivision_code',
                'subdivision_name', 'substations', 'feeders', 'dts', *[f'{c.lower()}_rows' for c in CATEGORIES],
                'first_date', 'last_date', 'name_variants']
    sheet('Sub-divisions (master)', sub_cols, [[r[c] for c in sub_cols] for r in sub_rows])
    sheet('Issues', ['Issue', 'Project', 'Detail', 'Rows'], issues or [('None found', '', '', '')])
    sheet('Files', ['File', 'Type', 'Project', 'Size (MB)', 'Rows', 'Status', 'Seconds', 'Tender No mismatches'],
          [(f['rel'], f['cat'], f'TN-{f["tender"]}' if f['tender'] else '', f.get('size_mb'), f.get('rows'),
            f['status'], f.get('secs'), ', '.join(f'{k}: {v}' for k, v in (f.get('tender_mismatch') or {}).items()) or None)
           for f in files])
    wb.save(path)


def projects_of(sub_rows, agency, emp_projects):
    out = []
    for tender in sorted({r['tender_no'] for r in sub_rows}, key=lambda t: int(t) if t.isdigit() else 0):
        rs = [r for r in sub_rows if r['tender_no'] == tender]
        discom = Counter(r['discom'] for r in rs if r['discom']).most_common(1)
        discom = discom[0][0] if discom else None
        st = DISCOM_STATE.get((discom or '').upper(), (None, None))
        emp_p = next((p for p in emp_projects if re.search(rf'-0*{tender}\)?\s*$', p.strip())), None)
        out.append({'code': f'TN-{tender}', 'tender_no': tender, 'name': top(agency.get(tender, Counter())),
                    'discom': discom, 'state_code': st[0], 'state_name': st[1], 'employee_project': emp_p,
                    'zones': len({r['zone_code'] for r in rs if r['zone_code']}),
                    'circles': len({r['circle_code'] for r in rs if r['circle_code']}),
                    'divisions': len({r['division_code'] for r in rs if r['division_code']}),
                    'subdivisions': len({r['subdivision_code'] for r in rs if r['subdivision_code']}),
                    'substations': sum(r['substations'] for r in rs), 'feeders': sum(r['feeders'] for r in rs),
                    'dts': sum(r['dts'] for r in rs),
                    'rows': {c: sum(r[f'{c.lower()}_rows'] for r in rs) for c in CATEGORIES}})
    return out


async def employee_projects():
    from sqlalchemy import select
    from app.db.session import SessionLocal, engine
    from app.models.entities import Employee
    async with SessionLocal() as db:
        out = [p for p in (await db.scalars(select(Employee.project).distinct())).all() if p]
    await engine.dispose()  # the next asyncio.run gets a new event loop
    return out


async def load_db(sub_rows, projects, prune: bool):
    from sqlalchemy import select, update
    from app.db.session import SessionLocal, engine
    from app.models.entities import State, CircleMaster
    from app.models.location import ProjectMaster, LocationMaster

    now = datetime.now(timezone.utc)
    stats = Counter()
    async with engine.begin() as conn:  # new tables (the database is not Alembic-stamped)
        await conn.run_sync(lambda c: ProjectMaster.metadata.create_all(
            c, tables=[ProjectMaster.__table__, LocationMaster.__table__]))
    async with SessionLocal() as db:
        states = {s.code: s for s in (await db.scalars(select(State))).all()}
        for code, name in {(r['state_code'], r['state_name']) for r in sub_rows if r['state_code']}:
            if code not in states:
                states[code] = State(code=code, name=name, is_active=True)
                db.add(states[code])
                stats['states_added'] += 1
        await db.flush()

        have = {p.tender_no: p for p in (await db.scalars(select(ProjectMaster))).all()}
        for p in projects:
            fields = {k: p[k] for k in ('code', 'name', 'discom', 'state_code', 'state_name', 'employee_project',
                                        'circles', 'divisions', 'subdivisions')}
            if p['tender_no'] in have:
                for k, v in fields.items():
                    setattr(have[p['tender_no']], k, v)
                have[p['tender_no']].is_active = True
                stats['projects_updated'] += 1
            else:
                db.add(ProjectMaster(tender_no=p['tender_no'], is_active=True, **fields))
                stats['projects_added'] += 1

        key = lambda o: (o.tender_no, o.circle_code, o.division_code, o.subdivision_code)  # noqa: E731
        have_loc = {key(o): o for o in (await db.scalars(select(LocationMaster))).all()}
        seen = set()
        for r in sub_rows:
            k = (r['tender_no'], r['circle_code'], r['division_code'], r['subdivision_code'])
            seen.add(k)
            o = have_loc.get(k)
            if o is None:
                db.add(LocationMaster(**r, is_active=True))
                stats['locations_added'] += 1
            else:
                for f, v in r.items():
                    setattr(o, f, v)
                o.is_active = True
                stats['locations_updated'] += 1
        if prune:
            for k, o in have_loc.items():
                if k not in seen and o.is_active:
                    o.is_active = False
                    stats['locations_deactivated'] += 1

        circles = {c.code: c for c in (await db.scalars(select(CircleMaster))).all()}
        for code, o in level_rows(sub_rows, 'circle').items():
            name = top(o['names'])
            st = states.get(o['state_code'])
            if st is None:
                stats['circles_without_state'] += 1
                continue
            c = circles.get(code)
            if c is None:
                db.add(CircleMaster(code=code, name=name, state_id=st.id, stations_count=o['substations'], is_active=True))
                stats['circles_added'] += 1
            else:
                c.name, c.state_id, c.stations_count, c.is_active = name, st.id, o['substations'], True
                stats['circles_updated'] += 1
        await db.commit()
    await engine.dispose()
    return dict(stats)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--out', default='location_master.xlsx')
    ap.add_argument('--workers', type=int, default=max(1, min(6, (os.cpu_count() or 2) - 1)))
    ap.add_argument('--include-cloud', action='store_true', help='also read online-only OneDrive files (downloads them)')
    ap.add_argument('--no-db', action='store_true', help='write the workbook only')
    ap.add_argument('--prune', action='store_true', help='deactivate location rows no longer in the files')
    a = ap.parse_args()

    todo, skipped = find_files(a.root, a.include_cloud)
    print(f'{len(todo)} files to read ({sum(t[4] for t in todo) / 2 ** 30:.1f} GB), {len(skipped)} skipped', flush=True)
    results = []
    sizes = {t[1]: t[4] for t in todo}
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(safe_scan, t[:4]) for t in sorted(todo, key=lambda t: -t[4])]
        for f in as_completed(futs):
            r = f.result()
            r['size_mb'] = round(sizes[r['rel']] / 2 ** 20)
            results.append(r)
            print(f'  {r["status"]:<8} {r["rows"]:>9,} rows {r["secs"]:>7}s  {r["rel"][-90:]}', flush=True)

    loc, agency = merge(r for r in results if r['status'] == 'read')
    sub_rows, issues = build(loc, agency)
    emp_projects = asyncio.run(employee_projects()) if not a.no_db else []
    projects = projects_of(sub_rows, agency, emp_projects)
    files = sorted(results + skipped, key=lambda f: f['rel'])
    write_excel(a.out, sub_rows, issues, files, agency, projects)
    print(f'workbook: {os.path.abspath(a.out)}')
    print(f'projects {len(projects)}, circles {distinct(sub_rows, "circle_code", "circle_name")}, divisions '
          f'{distinct(sub_rows, "division_code", "division_name")}, sub-divisions '
          f'{distinct(sub_rows, "subdivision_code", "subdivision_name")}, rows {len(sub_rows)}, issues {len(issues)}')
    if not a.no_db:
        print('db:', asyncio.run(load_db(sub_rows, projects, a.prune)))


if __name__ == '__main__':
    main()
