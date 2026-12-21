"""Build the Employee x Location master workbook.

    python scripts/build_employee_location_master.py <Location_Master_WFM.xlsx> <output.xlsx>

Employees come from the Employee Master (database), locations from the Location Master workbook, and the link between
them is the area owner table (EH / CPM -> project, CI -> circle, DI -> division, SDI -> sub-division, matched on tender
number and area code). Sheets:
  Summary                 coverage per project
  Employee Master         one row per person: details, reporting line, and the areas they hold (named from the
                          Location Master)
  Location x Incharges    one row per sub-division of the Location Master with its EH / CPM / CI / DI / SDI
  Employee x Area         one row per person and area held (the linking table)
  Reporting Hierarchy     the line from the top down for every person
  Gaps                    what is still missing (people with no area, locations with no DI / SDI, no manager,
                          no mobile / email, code differences between the two masters)
"""
import asyncio
import os
import sys
from collections import Counter, defaultdict

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.entities import Designation, Employee  # noqa: E402
from app.models.location import LocationMaster, ProjectMaster  # noqa: E402
from app.models.meter_installation import InstallAreaOwner  # noqa: E402

LEVEL_LABEL = {'PROJECT': 'Project', 'CIRCLE': 'Circle (CI)', 'DIVISION': 'Division (DI)', 'SUBDIVISION': 'Sub-division (SDI)'}
ROLE_ORDER = ['EH', 'CPM', 'CI', 'DI', 'SDI']
PLACEHOLDER = ('@genus.local', '@noemail.genus.in')
HEAD = PatternFill('solid', fgColor='0D2A44')
HEAD_FONT = Font(bold=True, color='FFFFFF')
WARN = PatternFill('solid', fgColor='FDE9D9')


def s(v):
    return '' if v is None else str(v).strip()


def read_locations(path):
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)['Sub-divisions (master)']
    rows = list(ws.iter_rows(values_only=True))
    hdr = [s(h) for h in rows[0]]
    return [dict(zip(hdr, r)) for r in rows[1:] if r and r[0]]


def sheet(wb, title, header, rows, widths=None, warn_col=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in rows:
        ws.append(list(r))
    for c in ws[1]:
        c.fill, c.font = HEAD, HEAD_FONT
        c.alignment = Alignment(wrap_text=True, vertical='center')
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(header, 1):
        width = (widths or {}).get(h) or min(40, max(10, len(str(h)) + 2,
                                                       *(len(s(r[i - 1])) + 1 for r in rows[:300])))
        ws.column_dimensions[get_column_letter(i)].width = width
    if warn_col is not None:
        for row in ws.iter_rows(min_row=2):
            if row[warn_col].value:
                for c in row:
                    c.fill = WARN
    return ws


async def main(loc_path, out_path):
    locs = read_locations(loc_path)
    async with SessionLocal() as db:
        emps = (await db.scalars(select(Employee).where(Employee.is_active == True))).all()  # noqa: E712
        desig = {d.code: d.name for d in (await db.scalars(select(Designation))).all()}
        owners = (await db.scalars(select(InstallAreaOwner))).all()
        db_loc = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all()  # noqa: E712
        projects = {p.tender_no: p for p in (await db.scalars(select(ProjectMaster))).all()}
    by_id = {e.id: e for e in emps if e.employee_code != 'ADMIN001'}
    by_code = {e.employee_code: e for e in by_id.values()}
    reports = Counter(e.manager_id for e in by_id.values() if e.manager_id)

    # location lookups from the workbook
    circ, div, sub = {}, {}, {}
    for L in locs:
        t = s(L['tender_no'])
        base = {'state': s(L['state_name']), 'discom': s(L['discom']), 'zone': s(L['zone_name']), 'project': s(L['project_code']),
                'tender': t}
        circ[(t, s(L['circle_code']))] = {**base, 'circle_code': s(L['circle_code']), 'circle': s(L['circle_name'])}
        div[(t, s(L['division_code']))] = {**base, 'circle_code': s(L['circle_code']), 'circle': s(L['circle_name']),
                                           'division_code': s(L['division_code']), 'division': s(L['division_name'])}
        sub[(t, s(L['subdivision_code']))] = {**base, 'circle_code': s(L['circle_code']), 'circle': s(L['circle_name']),
                                              'division_code': s(L['division_code']), 'division': s(L['division_name']),
                                              'sub_code': s(L['subdivision_code']), 'sub': s(L['subdivision_name'])}
    held = defaultdict(list)  # (level, tender, code) -> employees
    areas_of = defaultdict(list)
    for o in owners:
        e = by_id.get(o.employee_id)
        if not e:
            continue
        held[(o.level, o.tender_no, o.area_code or '')].append(e)
        areas_of[e.id].append(o)

    def area_info(o):
        t = o.tender_no
        if o.level == 'PROJECT':
            p = projects.get(t)
            return {'project': p.code if p else f'TN-{t}', 'discom': p.discom if p else '', 'state': p.state_name if p else ''}
        return {'CIRCLE': circ, 'DIVISION': div, 'SUBDIVISION': sub}[o.level].get((t, o.area_code or ''))

    gaps = []

    def who(es):
        return '; '.join(f'{e.full_name}' for e in es)

    # ---- Location x Incharges
    loc_rows, cover = [], defaultdict(lambda: Counter())
    for L in locs:
        t, c, d, sc = s(L['tender_no']), s(L['circle_code']), s(L['division_code']), s(L['subdivision_code'])
        eh = [e for e in held.get(('PROJECT', t, ''), []) if e.designation_code == 'EH']
        cpm = [e for e in held.get(('PROJECT', t, ''), []) if e.designation_code == 'CPM']
        ci, di, sd = held.get(('CIRCLE', t, c), []), held.get(('DIVISION', t, d), []), held.get(('SUBDIVISION', t, sc), [])
        status = [x for x, ok in (('CI missing', ci), ('DI missing', di), ('SDI missing', sd)) if not ok]
        row = [s(L['state_name']), s(L['discom']), s(L['zone_name']), s(L['project_code']), s(L['project_name']),
               c, s(L['circle_name']), d, s(L['division_name']), sc, s(L['subdivision_name'])]
        for grp in (eh, cpm, ci, di, sd):
            row += [', '.join(e.employee_code for e in grp), who(grp), ', '.join(s(e.contact_no) for e in grp),
                    ', '.join(e.email for e in grp if not e.email.endswith(PLACEHOLDER))]
        row.append(', '.join(status))
        loc_rows.append(row)
        pr = s(L['project_code'])
        cover[pr]['sub'] += 1
        cover[pr]['ci'] += bool(ci)
        cover[pr]['di'] += bool(di)
        cover[pr]['sdi'] += bool(sd)
        for m in status:
            gaps.append([m, s(L['project_code']), f"{s(L['circle_name'])} / {s(L['division_name'])} / {s(L['subdivision_name'])}",
                         f'{t}:{sc}', 'No person is linked to this area'])
    loc_hdr = ['State', 'Discom', 'Zone', 'Project', 'Project name', 'Circle code', 'Circle', 'Division code', 'Division',
               'Sub-division code', 'Sub-division']
    for role in ROLE_ORDER:
        loc_hdr += [f'{role} code', f'{role} name', f'{role} mobile', f'{role} email']
    loc_hdr.append('Gap')

    # ---- Employee x Area and Employee Master
    link_rows, emp_rows, hier_rows = [], [], []
    for e in sorted(by_id.values(), key=lambda x: (ROLE_ORDER.index(x.designation_code) if x.designation_code in ROLE_ORDER else 9,
                                                   x.project or '', x.full_name)):
        mine = areas_of.get(e.id, [])
        mgr = by_id.get(e.manager_id)
        names = {'circle': [], 'division': [], 'sub': []}
        codes = {'circle': [], 'division': [], 'sub': []}
        proj = []
        for o in mine:
            info = area_info(o)
            if not info:
                gaps.append(['Area not in the Location Master', e.project or '', f'{e.full_name} ({o.level} {o.area_code})',
                             e.employee_code, 'Area code not found in the Location Master workbook'])
                continue
            proj.append(info['project'])
            link_rows.append([e.employee_code, e.full_name, desig.get(e.designation_code, e.designation_code or ''),
                              LEVEL_LABEL[o.level], info.get('project', ''), info.get('discom', ''), info.get('zone', ''),
                              info.get('circle_code', ''), info.get('circle', ''), info.get('division_code', ''),
                              info.get('division', ''), info.get('sub_code', ''), info.get('sub', '')])
            if info.get('circle') and o.level == 'CIRCLE':
                names['circle'].append(info['circle']); codes['circle'].append(info['circle_code'])
            if info.get('division') and o.level == 'DIVISION':
                names['division'].append(info['division']); codes['division'].append(info['division_code'])
            if info.get('sub') and o.level == 'SUBDIVISION':
                names['sub'].append(info['sub']); codes['sub'].append(info['sub_code'])
        has_area = bool(mine)
        if e.designation_code in ('CI', 'DI', 'SDI') and not has_area:
            gaps.append([f'{e.designation_code} with no area', e.project or '', e.full_name, e.employee_code,
                         'Not linked to any circle / division / sub-division of the Location Master'])
        if not mgr and e.designation_code != 'EH':
            gaps.append(['No reporting manager', e.project or '', e.full_name, e.employee_code,
                         f'HR manager code: {s(e.reporting_manager_id) or "-"}'])
        if not s(e.contact_no):
            gaps.append(['No mobile number', e.project or '', e.full_name, e.employee_code, ''])
        if e.email.endswith(PLACEHOLDER):
            gaps.append(['No real email (placeholder)', e.project or '', e.full_name, e.employee_code, e.email])
        chain, cur, seen = [], e, set()
        while cur and cur.id not in seen:
            seen.add(cur.id)
            chain.append(cur)
            cur = by_id.get(cur.manager_id)
        chain.reverse()
        hier_rows.append([e.employee_code, e.full_name, e.designation_code or '', len(chain)]
                         + [f'{p.full_name} ({p.designation_code or "-"}, {p.employee_code})' for p in chain[:-1]][:5]
                         + [''] * max(0, 5 - len(chain[:-1])) + [' › '.join(p.full_name for p in chain)])
        emp_rows.append([
            e.employee_code, e.full_name, s(e.title), e.designation_code or '', desig.get(e.designation_code, ''),
            s(e.band), s(e.function_name), s(e.department), s(e.sub_department), s(e.company), s(e.business_unit), s(e.grade),
            e.project or '', ', '.join(sorted(set(proj))), s(e.location), s(e.region),
            e.email if not e.email.endswith(PLACEHOLDER) else '', s(e.contact_no),
            s(e.reporting_manager_id), s(e.reporting_manager_name), (mgr.designation_code if mgr else ''),
            s(e.functional_manager_code), s(e.functional_manager_name), reports.get(e.id, 0),
            '; '.join(f"{LEVEL_LABEL[o.level]}: {(area_info(o) or {}).get('sub') or (area_info(o) or {}).get('division') or (area_info(o) or {}).get('circle') or (area_info(o) or {}).get('project') or o.area_code}" for o in mine),
            ', '.join(codes['circle']), '; '.join(names['circle']), ', '.join(codes['division']), '; '.join(names['division']),
            ', '.join(codes['sub']), '; '.join(names['sub']),
            '' if has_area or e.designation_code not in ('CI', 'DI', 'SDI') else 'No area assigned'])
    emp_hdr = ['Employee code', 'Full name', 'Prefix', 'Role', 'Role name', 'HR designation', 'Job role', 'Department',
               'Sub department', 'Company', 'Business unit', 'Grade', 'Project (HR)', 'Projects held', 'Location', 'Region',
               'Work email', 'Mobile', 'Reporting manager code', 'Reporting manager', 'Manager role',
               'HR manager code', 'HR manager', 'Direct reports', 'Areas held', 'Circle code', 'Circle', 'Division code',
               'Division', 'Sub-division code', 'Sub-division', 'Gap']

    # code differences between the workbook and the database copy of the Location Master
    a = {(s(L['tender_no']), s(L['subdivision_code'])) for L in locs}
    b = {(L.tender_no, L.subdivision_code) for L in db_loc}
    for t, c in sorted(a - b):
        gaps.append(['In workbook, not in database Location Master', f'TN-{t}', c, f'{t}:{c}', ''])
    for t, c in sorted(b - a):
        gaps.append(['In database, not in workbook Location Master', f'TN-{t}', c, f'{t}:{c}', ''])

    # summary
    dcount = Counter(e.designation_code or 'None' for e in by_id.values())
    sum_rows = []
    for pr in sorted(cover):
        c = cover[pr]
        sum_rows.append([pr, c['sub'], c['ci'], c['di'], c['sdi'], f"{c['sdi'] * 100 // c['sub']}%" if c['sub'] else ''])
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = sheet(wb, 'Summary', ['Project', 'Sub-divisions (Location Master)', 'With a CI', 'With a DI', 'With an SDI', 'SDI coverage'],
               sum_rows)
    ws.append([])
    ws.append(['People by role'] + [f'{k}: {v}' for k, v in sorted(dcount.items())])
    ws.append(['Total people', len(by_id)])
    ws.append(['Location Master', os.path.basename(loc_path), f'{len(locs)} sub-divisions'])
    sheet(wb, 'Employee Master', emp_hdr, emp_rows, {'Full name': 26, 'Areas held': 50, 'Reporting manager': 26}, warn_col=len(emp_hdr) - 1)
    sheet(wb, 'Location x Incharges', loc_hdr, loc_rows, warn_col=len(loc_hdr) - 1)
    sheet(wb, 'Employee x Area', ['Employee code', 'Full name', 'Role name', 'Level held', 'Project', 'Discom', 'Zone', 'Circle code',
                                  'Circle', 'Division code', 'Division', 'Sub-division code', 'Sub-division'], link_rows)
    sheet(wb, 'Reporting Hierarchy', ['Employee code', 'Full name', 'Role', 'Depth (1 = top)', 'Level 1 (top)', 'Level 2', 'Level 3',
                                      'Level 4', 'Level 5', 'Line from the top'], hier_rows, {'Line from the top': 70})
    sheet(wb, 'Gaps', ['Issue', 'Project', 'Who / where', 'Code', 'Detail'], gaps)
    wb.save(out_path)
    print('Saved', out_path)
    print('Employees', len(emp_rows), '| locations', len(loc_rows), '| links', len(link_rows), '| gaps', len(gaps))
    print(Counter(g[0] for g in gaps))
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1], sys.argv[2]))
