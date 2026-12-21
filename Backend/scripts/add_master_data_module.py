"""Add Master Data (Setup › Master Data) to an existing database and fill its lists. Safe to run again.

  * creates the hr_master table and the new employee_master columns (designation_name, job_description, nationality,
    blood_group, country, employment_type, employment_status); the database is not Alembic-stamped
  * creates the master_data:read / master_data:manage permissions and the master_data menu entry, and gives them to
    ADMIN and FUNCTIONAL_ADMIN (other roles via Module Access Master)
  * fills the lists from HR's Employee Details Report (sheets Sheet1 and Sheet2, and the values used in
    Employee_details) and, if given, the CGM & above file. Values already there are kept; a Job Role's system role
    is only set when it has none.

    python scripts/add_master_data_module.py --details "Employee_Details_Report (22).xlsx" [--cgm "Emp Data - CGM & Above.xlsx"]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import re

import openpyxl
from sqlalchemy import func, inspect, select, text

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Designation, ModuleMaster, Permission, Role, RoleModule, RolePermission
from app.models.hr_master import HrMaster
from app.management.masters.service import key, norm

PERMS = [('master_data:read', 'Browse the Master Data lists (departments, grades, job roles ...)'),
         ('master_data:manage', 'Add, edit, deactivate and delete Master Data values')]
ROLES = ('ADMIN', 'FUNCTIONAL_ADMIN')
NEW_COLUMNS = [('designation_name', 'NVARCHAR(100)'), ('job_description', 'NVARCHAR(200)'), ('nationality', 'NVARCHAR(50)'),
               ('blood_group', 'NVARCHAR(10)'), ('country', 'NVARCHAR(60)'), ('employment_type', 'NVARCHAR(40)'),
               ('employment_status', 'NVARCHAR(40)')]
# Job roles whose system role cannot be read from the designation master's names and aliases
JOB_ROLE_SYSTEM = {
    'divisional incharge': 'DI', 'sub divisional incharge': 'SDI', 'ho-hr': 'HR', 'site hr': 'HR', 'head hr-gmisp': 'HR',
    'o&m head': 'OM', 'o&m lead': 'OM', 'national o&m head': 'OM', 'quality manager': 'QA',
    'technical expert (hes/mdm/wfm)': 'TECH', 'engineer (hes/mdm/wfm)': 'TECH', 'technical expert communication (rf-cellular)': 'TECH',
    'technical engineer communication (rf-cellular)': 'TECH', 'technical expert it infra (cyber/cloud)': 'TECH',
    'engineer it infra (cyber cloud)': 'TECH', 'technical manager - assistant general manager': 'TECH',
    'field complaince officer': 'SUP', 'data validation': 'MIS', 'hod- pe & nomc': 'NOMC',
    'contracts & vendor managements': 'SCM', 'pfc-lead': 'STAFF',
}


def sheet_rows(path: str, sheet: str) -> list[dict]:
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet]
    m = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, '') and str(c).strip() for c in r)]
    head = [norm(h) for h in m[0]]
    return [dict(zip(head, r)) for r in m[1:]]


def collect(details: str, cgm: str | None) -> dict:
    """{kind: [(name, parent name or None)]} in first-seen order (HR's Sheet1 / Sheet2 spelling wins)."""
    out: dict[str, dict[str, tuple]] = {}

    def add(kind, value, parent=None):
        v = norm(value)
        if not v or v.lower() in ('none', 'na') and kind != 'blood_group':
            return
        out.setdefault(kind, {}).setdefault(key(v), (v, norm(parent) or None))

    s1 = sheet_rows(details, 'Sheet1')
    for col, kind in (('Job Description', 'job_role'), ('Departments', 'department'), ('Designation', 'designation'),
                      ('Grade', 'grade'), ('Project', 'project'), ('Prefix', 'prefix'), ('Gender', 'gender'),
                      ('Blood group', 'blood_group'), ('Nationality', 'nationality'), ('Business Unit', 'business_unit')):
        for r in s1:
            add(kind, r.get(col))
    emp = sheet_rows(details, 'Employee_details')
    for r in emp:   # sub-departments with their department, from the people
        add('sub_department', r.get('Sub department'), r.get('Department'))
    branch = None
    for r in sheet_rows(details, 'Sheet2'):
        branch = norm(r.get('Branch name')) or branch
        add('branch', branch)
        add('sub_branch', r.get('Sub Branch name'), branch)
        add('region', r.get('Regions'), r.get('Sub Branch name'))
    for r in emp:   # anything the people use that the sheets do not list
        for col, kind in (('Job Role', 'job_role'), ('Department', 'department'), ('Designation', 'designation'),
                          ('Grade', 'grade'), ('Project', 'project'), ('Prefix', 'prefix'), ('Gender', 'gender'),
                          ('Blood group', 'blood_group'), ('Nationality', 'nationality'), ('Business Unit', 'business_unit'),
                          ('Company', 'company'), ('Employment type', 'employment_type'), ('Employment status', 'employment_status')):
            add(kind, r.get(col))
        add('branch', r.get('Branch name'))
        add('sub_branch', r.get('Sub Branch name'), r.get('Branch name'))
        add('region', r.get('Regions'), r.get('Sub Branch name'))
    if cgm:
        for r in sheet_rows(cgm, 'Emp Data'):
            for col, kind in (('Company', 'company'), ('Business Unit', 'business_unit'), ('Department', 'department'),
                              ('Designation', 'designation'), ('Grade', 'grade'), ('Branch Name', 'branch')):
                add(kind, r.get(col))
    add('country', 'India')
    return {k: list(v.values()) for k, v in out.items()}


async def ensure_schema():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: HrMaster.metadata.create_all(c, tables=[HrMaster.__table__]))
        have = await conn.run_sync(lambda c: {col['name'] for col in inspect(c).get_columns('employee_master')})
        added = []
        for name, sqltype in NEW_COLUMNS:
            if name not in have:
                await conn.execute(text(f'ALTER TABLE employee_master ADD {name} {sqltype} NULL'))
                added.append(name)
    return added


async def ensure_module(db) -> list[str]:
    perms = []
    for code, desc in PERMS:
        p = await db.scalar(select(Permission).where(Permission.code == code))
        if not p:
            p = Permission(code=code, module_code='MASTER_DATA', action=code.split(':')[1], description=desc)
            db.add(p)
        perms.append(p)
    m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'master_data'))
    if not m:
        m = ModuleMaster(code='master_data')
        db.add(m)
    m.name, m.category, m.view_code, m.anchor, m.action_type = 'Master Data', 'ADMINISTRATION', 'master_data', None, None
    m.icon, m.badge_text, m.badge_color, m.sort_order = 'ListTree', 'Masters', 'bg-amber-500/20 text-amber-300', 902
    m.requires_direct_reports, m.is_active = False, True
    await db.flush()
    given = []
    for rc in ROLES:
        role = await db.scalar(select(Role).where(Role.code == rc))
        if not role:
            continue
        for p in perms:
            if not await db.get(RolePermission, {'role_id': role.id, 'permission_id': p.id}):
                db.add(RolePermission(role_id=role.id, permission_id=p.id))
                given.append(f'{rc}:{p.code}')
        if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == role.id, RoleModule.module_id == m.id)):
            db.add(RoleModule(role_id=role.id, module_id=m.id, can_view=True))
            given.append(f'{rc}:menu')
    return given


async def seed(db, lists: dict) -> dict:
    alias = {}
    for d in (await db.scalars(select(Designation).where(Designation.is_active == True))).all():  # noqa: E712
        for n in [d.code, d.name, d.title, *(d.aliases or '').split(',')]:
            if n and n.strip():
                alias.setdefault(re.sub(r'[^a-z0-9]', '', n.lower()), d.code)
    order = ['department', 'sub_department', 'job_role', 'designation', 'grade', 'business_unit', 'company', 'project',
             'branch', 'sub_branch', 'region', 'prefix', 'gender', 'blood_group', 'nationality', 'country',
             'employment_type', 'employment_status']
    parent_kind = {'sub_department': 'department', 'sub_branch': 'branch', 'region': 'sub_branch'}
    stats = {}
    for kind in order:
        existing = {key(r.name): r for r in (await db.scalars(select(HrMaster).where(HrMaster.kind == kind))).all()}
        parents = {}
        if kind in parent_kind:
            parents = {key(r.name): r for r in (await db.scalars(select(HrMaster).where(HrMaster.kind == parent_kind[kind]))).all()}
        added = 0
        for i, (name, parent) in enumerate(lists.get(kind, []), 1):
            row = existing.get(key(name))
            if row is None:
                row = HrMaster(kind=kind, name=name, sort_order=i * 10, is_active=True, updated_by='setup (HR file)')
                db.add(row)
                existing[key(name)] = row
                added += 1
            if parent and not row.parent_id and key(parent) in parents:
                row.parent_id = parents[key(parent)].id
            if kind == 'job_role' and not row.system_role:
                row.system_role = JOB_ROLE_SYSTEM.get(key(name)) or alias.get(re.sub(r'[^a-z0-9]', '', name.lower()))
        await db.flush()
        stats[kind] = (added, len(existing))
    return stats


async def main(details: str, cgm: str | None):
    added_cols = await ensure_schema()
    lists = collect(details, cgm)
    async with SessionLocal() as db:
        given = await ensure_module(db)
        stats = await seed(db, lists)
        no_role = (await db.scalars(select(HrMaster.name).where(HrMaster.kind == 'job_role', HrMaster.system_role.is_(None)))).all()
        await db.commit()
    await engine.dispose()
    print('employee columns added:', ', '.join(added_cols) or 'already there')
    print('access given:', ', '.join(given) or 'already had it')
    for k, (a, n) in stats.items():
        print(f'  {k:18} {n:4} values ({a} new)')
    print('job roles with no system role yet (new people get STAFF):', ', '.join(no_role) or 'none')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--details', required=True, help="HR's Employee Details Report (sheets Sheet1, Sheet2, Employee_details)")
    ap.add_argument('--cgm', help='The CGM & above employee file (sheet Emp Data)')
    a = ap.parse_args()
    asyncio.run(main(a.details, a.cgm))
