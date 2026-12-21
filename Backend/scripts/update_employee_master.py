"""Update the Employee Master from the "Updated employee master" workbook and link everybody to the Location Master.

    python scripts/update_employee_master.py <Updated employee master.xlsx> [--hr <Employee_Master_GMISP.xlsx>]
    python scripts/update_employee_master.py <...> --apply [--no-kpis]

Unlike load_org_mapping.py nothing is deleted: people already in the master are updated in place (their password,
login and records stay), missing people are added.

Per person (EH / CPM / CI / Division Incharge / Subdivision Incharge), columns are read by heading:
  * work email, mobile number and the HR details (company, business unit, department, sub department, HR designation,
    branch, sub branch, grade, project, HR reporting manager, job role) from the workbook; gaps are filled from the HR
    master (Employee_Master_GMISP.xlsx) by employee code, or for division / sub-division incharges (the workbook has
    no Emp ID for them) by a UNIQUE full-name match, which then also gives them their real employee code;
  * designation, project, location (the area's name) and the reporting line (SDI -> DI -> CI -> CPM -> EH);
  * area owners (install_area_owner, source AUTO): EH -> projects, CPM -> project, CI -> circle, DI -> division,
    SDI -> sub-division, every code checked against the Location Master; circle lead set to the circle's CI.
Manual area owners are never touched. Finally the installation and meter KPIs are recalculated for the new owners.
"""
import argparse
import asyncio
import os
import re
import sys
from collections import defaultdict

import openpyxl
from sqlalchemy import delete, select, update

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import load_org_mapping as lom  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.entities import CircleMaster, Designation, Employee, EmployeeRole, Role, State  # noqa: E402
from app.models.location import LocationMaster, ProjectMaster  # noqa: E402
from app.models.meter_installation import InstallAreaOwner  # noqa: E402

ACTOR = 'employee-master-update'
norm = lambda t: re.sub(r'[^a-z0-9]', '', str(t or '').lower())  # noqa: E731
REGION = {'Rajasthan': 'North', 'Uttar Pradesh': 'North', 'Uttarakhand': 'North', 'Jammu and Kashmir': 'North',
          'Chhattisgarh': 'Central', 'Bihar': 'East', 'Jharkhand': 'East', 'Assam': 'North-East', 'Tripura': 'North-East',
          'Maharashtra': 'West', 'Tamil Nadu': 'South'}
# role -> (ID heading, name heading, heading prefix of its email / mobile / detail columns)
ROLES = {'EH': ('EH ID (Emp ID)', 'EH Name', 'EH'), 'CPM': ('CPM ID (Emp ID)', 'CPM Name', 'CPM'),
         'CI': ('CI ID (Emp ID)', 'CI Name', 'CI'), 'DI': (None, 'Division Incharge', 'Division Incharge'),
         'SDI': (None, 'Subdivision Incharge Name', 'Subdivision Incharge')}
FIELDS = {'email': 'Work Email', 'mobile': 'Mobile Number', 'company': 'Company', 'business_unit': 'Business Unit',
          'department': 'Department', 'sub_department': 'Sub department', 'hr_designation': 'Designation',
          'branch_name': 'Branch name', 'sub_branch_name': 'Sub Branch name', 'grade': 'Grade', 'hr_project': 'Project',
          'rm_code': 'Reporting manager code', 'rm_name': 'Reporting manager', 'job_desc': 'Job description',
          'job_role': 'Job Role'}


def val(v):
    t = lom.s(v)
    return '' if t.upper() in lom.BLANK else t


def read_workbook(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    summary = {}
    if 'Project Summary' in wb.sheetnames:
        for r in list(wb['Project Summary'].iter_rows(values_only=True))[1:]:
            if r and r[0]:
                summary[lom.tender_of(r[0])] = lom.s(r[5]) if len(r) > 5 else ''
    matrix = list(wb['Consolidated Data'].iter_rows(values_only=True))
    hdr = [lom.s(h) for h in matrix[0]]
    rows, info = [], {}
    for r in matrix[1:]:
        if not r or not any(r):
            continue
        d = dict(zip(hdr, r))
        t = lom.tender_of(d.get('Project'))
        rows.append({
            'eh': lom.split_ids(d.get('EH ID (Emp ID)'), d.get('EH Name')),
            'cpm': lom.split_ids(d.get('CPM ID (Emp ID)'), d.get('CPM Name')),
            'ci': lom.split_ids(d.get('CI ID (Emp ID)'), d.get('CI Name')),
            'circle_name': lom.s(d.get('Circle Name')), 'circle': lom.code_of(d.get('Circle code')), 'tender': t,
            'division_name': lom.s(d.get('Division Name')), 'division': lom.code_of(d.get('Division code')),
            'di': lom.name_of(d.get('Division Incharge')),
            'sub_name': lom.s(d.get('Subdivision Name')), 'sub': lom.code_of(d.get('Sub division code')),
            'sdi': lom.name_of(d.get('Subdivision Incharge Name')),
        })
        for role, (idh, nameh, pfx) in ROLES.items():
            code, name = '', ''
            if idh:
                got = lom.split_ids(d.get(idh), d.get(nameh))
                code, name = (got[0] if got else ('', ''))
                code = '' if code.startswith('-') else code
            else:
                name = lom.name_of(d.get(nameh))
            if not (code or name):
                continue
            key = (role, code) if code else (role, t if role in ('DI', 'SDI') else '', norm(name))
            cur = info.setdefault(key, {})
            for f, h in FIELDS.items():
                v = val(d.get(f'{pfx} {h}'))
                if v and not cur.get(f):
                    cur[f] = v
    return summary, rows, info


def read_hr(path):
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)['Employee_details']
    m = list(ws.iter_rows(values_only=True))
    hdr = [lom.s(h) for h in m[0]]
    people = [dict(zip(hdr, r)) for r in m[1:] if r and r[0]]
    by_code = {lom.s(p['Employee Code']): p for p in people}
    by_name = defaultdict(list)
    for p in people:
        by_name[norm(p.get('Full name'))].append(p)
    return by_code, by_name


async def main(path, hr_path, apply, run_kpis):
    summary, rows, info = read_workbook(path)
    hr_code, hr_name = read_hr(hr_path)
    rm_name = {}
    for cur in info.values():
        if cur.get('rm_code') and cur.get('rm_name'):
            rm_name.setdefault(cur['rm_code'], cur['rm_name'])
    async with SessionLocal() as db:
        loc_rows = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all()  # noqa: E712
        for pm in (await db.scalars(select(ProjectMaster))).all():
            if pm.employee_project:
                summary.setdefault(pm.tender_no, pm.employee_project)
        people, issues, tenders = lom.plan(summary, rows, loc_rows)
        emps = (await db.scalars(select(Employee))).all()
        by_code = {e.employee_code.upper(): e for e in emps}
        emails = {e.email.lower(): e for e in emps}
        admin = by_code.get(lom.ADMIN_CODE)
        if not admin:
            raise SystemExit('ADMIN001 not found; nothing done.')
        before = {'email': sum(1 for e in emps if e.email and not e.email.endswith(('@genus.local', '@noemail.genus.in'))),
                  'mobile': sum(1 for e in emps if e.contact_no), 'total': len(emps)}

        def lookup(p, t):
            if p.code:
                return info.get((p.desig, p.code)) or {}
            return info.get((p.desig, t if p.desig in ('DI', 'SDI') else '', norm(p.name))) or {}

        used = {p.code.upper() for p in people if p.code}
        notes = defaultdict(list)
        # real codes for division / sub-division incharges: a unique full-name match in the HR master
        for p in people:
            if p.code or p.desig not in ('DI', 'SDI'):
                continue
            hit = hr_name.get(norm(p.name), [])
            if len(hit) == 1 and lom.s(hit[0]['Employee Code']).upper() not in used:
                p.code = lom.s(hit[0]['Employee Code'])
                used.add(p.code.upper())
                notes['matched to the HR master by name'].append(f'{p.desig} {p.name} -> {p.code}')
            elif len(hit) > 1:
                notes['name is in the HR master more than once (not matched)'].append(f'{p.desig} {p.name}')
        # existing people without a real code: same designation, name and project
        by_key = defaultdict(list)
        for e in emps:
            by_key[(e.designation_code, norm(e.full_name), e.project or '')].append(e)
        existing, taken = {}, set()
        for p in people:
            t = p.tenders[0] if p.tenders else ''
            e = by_code.get(p.code.upper()) if p.code else None
            if e is None and p.desig == 'EH':
                e = next((x for x in emps if x.designation_code == 'EH' and x.employee_code.upper() != lom.ADMIN_CODE), None)
            if e is None:
                for cand in by_key.get((p.desig, norm(p.name), summary.get(t, f'TN-{t}'))):
                    if cand.id not in taken:
                        e = cand
                        break
            if e is not None:
                taken.add(e.id)
                existing[p.key] = e
        counters = defaultdict(int)
        for e in emps:
            m = re.match(r'^(DI|SDI)-(\d+)-(\d+)$', e.employee_code or '')
            if m:
                counters[(m.group(1), m.group(2))] = max(counters[(m.group(1), m.group(2))], int(m.group(3)))
        new_n = 0
        for p in people:
            if p.key in existing:
                if not p.code:
                    p.code = existing[p.key].employee_code
                continue
            if not p.code:
                t = p.tenders[0] if p.tenders and p.desig in ('DI', 'SDI') else ''
                counters[(p.desig, t)] += 1
                p.code = (f'{p.desig}-{t}-{counters[(p.desig, t)]:03d}' if t else f'{p.desig}-{counters[(p.desig, t)]:03d}')
            new_n += 1

        by_desig = defaultdict(int)
        for p in people:
            by_desig[p.desig] += 1
        print(f'Workbook: {len(rows)} rows, projects {", ".join("TN-" + t for t in tenders)}')
        print('People in the workbook:', dict(by_desig), f'= {len(people)}  (existing {len(existing)}, new {new_n})')
        lv = defaultdict(int)
        for p in people:
            for a in p.areas:
                lv[a[0]] += 1
        print('Area links:', dict(lv))
        for k, v in issues.items():
            print(f'  {k}: {len(v)}', '; '.join(sorted(set(v))[:6]))
        for k, v in notes.items():
            print(f'  {k}: {len(v)}', '; '.join(v[:8]), '...' if len(v) > 8 else '')
        print('People with no area:', [f'{p.desig} {p.name}' for p in people if not p.areas][:12])
        print('People with no reporting manager:', [f'{p.desig} {p.name}' for p in people if not p.manager_key and p.desig != 'EH'][:12])
        for t in tenders:
            pd = [p for p in people if t in p.tenders and p.desig in ('DI', 'SDI')]
            if not pd:
                print(f'  TN-{t}: the workbook names no division / sub-division incharge')
        print(f'Before: {before}')
        if not apply:
            print('\nDry run: nothing written. Add --apply to update.')
            return

        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backups')
        lom.TOUCHED = ['employee_master', 'employee_role', 'install_area_owner', 'circle_master']
        bpath, bcounts = await lom.backup(db, folder)
        print('Backup:', bpath, sum(bcounts.values()), 'rows')

        desigs = {d.code: d for d in (await db.scalars(select(Designation))).all()}
        roles = {r.code: r for r in (await db.scalars(select(Role))).all()}
        rj = await db.scalar(select(State).where(State.code == 'RJ'))
        default_hash = hash_password(settings.employee_default_password)
        made = {}
        for p in people:
            t = p.tenders[0] if p.tenders else ''
            cur = lookup(p, t)
            hr = hr_code.get(p.code) or {}
            pick = lambda f, hk: cur.get(f) or lom.s(hr.get(hk))  # noqa: E731
            e = existing.get(p.key)
            name = rm_name.get(p.code) or p.name if p.desig == 'EH' else p.name
            if hr.get('Full name') and p.desig != 'EH':
                name = lom.s(hr['Full name'])
            if e is None:
                e = Employee(employee_code=p.code, username=p.code.lower(), email=f'{p.code.lower()}@genus.local',
                             full_name=name, password_hash=default_hash, is_active=True)
                db.add(e)
            elif e.employee_code != p.code and p.code.upper() not in by_code:
                e.employee_code, e.username = p.code, p.code.lower()
            e.full_name = name or e.full_name
            e.last_modified_by = ACTOR
            e.is_active = True
            email = (pick('email', 'Work email') or '').lower()
            if email and emails.get(email, e) is e:
                emails.pop((e.email or '').lower(), None)
                e.email = email
                emails[email] = e
            mobile = re.sub(r'\.0$', '', pick('mobile', 'Mobile number'))
            if mobile:
                e.contact_no = mobile[:30]
            e.title = lom.s(hr.get('Prefix')) or e.title
            e.company = pick('company', 'Company') or e.company or 'Genus Power Infrastructures Limited'
            e.business_unit = pick('business_unit', 'Business Unit') or e.business_unit
            e.department = pick('department', 'Department') or e.department or 'Project Operations'
            e.sub_department = pick('sub_department', 'Sub department') or e.sub_department
            e.branch_name = pick('branch_name', 'Branch name') or e.branch_name
            e.sub_branch_name = pick('sub_branch_name', 'Sub Branch name') or e.sub_branch_name
            e.grade = pick('grade', 'Grade') or e.grade
            e.band = (pick('hr_designation', 'Designation') or e.band or '')[:50] or None
            e.function_name = (pick('job_role', 'Job Role') or e.function_name or '')[:100] or None
            e.functional_manager_code = pick('rm_code', 'Reporting manager code') or e.functional_manager_code
            e.functional_manager_name = pick('rm_name', 'Reporting manager') or e.functional_manager_name
            state = lom.s(hr.get('State')) or 'Rajasthan'
            e.region = REGION.get(state, e.region)
            d = desigs.get(p.desig)
            e.designation_code = p.desig if d else None
            e.hierarchy_level = d.hierarchy_level if d else 0
            e.state_id = e.state_id or (rj.id if rj else None)
            e.project = 'All projects' if p.desig == 'EH' else (summary.get(t, f'TN-{t}') if t else e.project)
            e.location = (p.location or e.location or '')[:100] or None
            made[p.key] = e
        await db.flush()
        for p in people:
            e = made[p.key]
            m = made.get(p.manager_key) if p.manager_key else None
            e.manager_id = m.id if m and m.id != e.id else None
            e.reporting_manager_id = m.employee_code if m else None
            e.reporting_manager_name = m.full_name if m else None
            has_role = await db.scalar(select(EmployeeRole.employee_id).where(EmployeeRole.employee_id == e.id))
            if not has_role:
                d = desigs.get(p.desig)
                role = roles.get(d.default_role_code if d else 'USER') or roles.get('USER')
                if role:
                    db.add(EmployeeRole(employee_id=e.id, role_id=role.id))
        # area owners: replace the AUTO ones, keep MANUAL
        await db.execute(delete(InstallAreaOwner).where(InstallAreaOwner.source == 'AUTO'))
        seen = set()
        for p in people:
            for level, t, code, name in p.areas:
                if (made[p.key].id, level, t, code) in seen:
                    continue
                seen.add((made[p.key].id, level, t, code))
                db.add(InstallAreaOwner(employee_id=made[p.key].id, level=level, tender_no=t, area_code=code,
                                        area_name=(name or '')[:150] or None, source='AUTO', updated_by=ACTOR))
        for p in people:
            if p.desig == 'CI':
                for level, t, code, _ in p.areas:
                    await db.execute(update(CircleMaster).where(CircleMaster.code == code).values(lead_employee_id=made[p.key].id))
        await db.commit()
        allemp = (await db.scalars(select(Employee))).all()
        print('After:', {'email': sum(1 for e in allemp if e.email and not e.email.endswith(('@genus.local', '@noemail.genus.in'))),
                         'mobile': sum(1 for e in allemp if e.contact_no), 'total': len(allemp)})
        print('Updated', len(existing), 'and added', new_n, 'people')

        if run_kpis:
            from app.management.installations.meter_kpis import compute_meter_kpis
            from app.management.installations.service import compute_kpis
            print('Installation KPIs:', await compute_kpis(db))
        await db.commit()
    if apply and run_kpis:
        from app.management.installations.meter_kpis import compute_meter_kpis
        stats = await compute_meter_kpis()
        print('Meter KPIs:', {k: v for k, v in stats.items() if k not in ('formulas',)})
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('workbook')
    ap.add_argument('--hr', help='HR master workbook (default: Employee_Master_GMISP.xlsx beside the workbook)')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--no-kpis', action='store_true')
    a = ap.parse_args()
    hr = a.hr or os.path.join(os.path.dirname(a.workbook), 'Employee_Master_GMISP.xlsx')
    asyncio.run(main(a.workbook, hr, a.apply, not a.no_kpis))
