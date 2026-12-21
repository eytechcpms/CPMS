"""Load the GMISP Employee Master workbook into employee_master with login credentials.

    python scripts/import_employee_master.py "C:\\path\\Employee_Master_GMISP.xlsx"            # preview only
    python scripts/import_employee_master.py "C:\\path\\Employee_Master_GMISP.xlsx" --commit   # write to DB

Options:
    --password <pwd>   initial password for every imported employee (default Genus@12345)

What it does:
  * creates the access setup (roles, permissions, designations incl. CPM/CI/DI/SDI/... and modules)
  * adds the 11 states found in the sheet
  * maps the sheet's free-text "Job Role" (CI, DI, SDI, CPM, NOMC Executive, ...) to a designation code;
    the sheet's "Designation" (Assistant Manager, Engineer, ...) is the HR job title and is kept in `band`
  * maps "Regions" (HEAD OFFICE - <state>.) to North/South/East/West/Central/North-East by state
  * runs everything through the same validation as the Employee Master upload screen
  * username = part of the work email before @ (or <code>.<email part> if that is taken)
Safe to re-run: existing employee codes are updated, and their password is reset to --password.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import argparse
import asyncio
import re

from openpyxl import load_workbook
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.management.employees.service import EmployeeMasterService
from app.models.entities import Employee, State
from create_admin import create_admin

SHEET = 'Employee_details'

STATES = {  # name -> (code, region)
    'Rajasthan': ('RJ', 'North'), 'Uttar Pradesh': ('UP', 'North'), 'Uttarakhand': ('UK', 'North'),
    'Jammu and Kashmir': ('JK', 'North'), 'Chhattisgarh': ('CG', 'Central'), 'Bihar': ('BR', 'East'),
    'Jharkhand': ('JH', 'East'), 'Assam': ('AS', 'North-East'), 'Tripura': ('TR', 'North-East'),
    'Maharashtra': ('MH', 'West'), 'Tamil Nadu': ('TN', 'South'),
}

# Job Role (sheet) -> designation code. Matched after removing everything except letters/digits.
JOB_ROLE_MAP = {
    'cpm': 'CPM', 'chiefprojectmanager': 'CPM',
    'ci': 'CI', 'circleincharge': 'CI',
    'di': 'DI', 'divisionalincharge': 'DI', 'divisonalincharge': 'DI',
    'sdi': 'SDI',
    'executionhead': 'EH',
    'dio&m': 'OM', 'dioandm': 'OM', 'diom': 'OM', 'om': 'OM', 'omincharge': 'OM', 'ommanager': 'OM',
    'sitehr': 'HR', 'hohr': 'HR', 'hr': 'HR', 'headhrgmisp': 'HR',
    'misexecutive': 'MIS', 'juniorexecutivemis': 'MIS', 'dataanalyst': 'MIS', 'datavalidationanalyst': 'MIS',
    'supervisor': 'SUP', 'fieldsupervisor': 'SUP', 'fieldcomplainceofficer': 'SUP',
}
KEYWORDS = [  # fallback: first keyword found in the job role wins
    ('nomc', 'NOMC'), ('quality', 'QA'), ('store', 'STORE'), ('commercial', 'COMM'), ('billing', 'COMM'),
    ('account', 'COMM'), ('pmg', 'PMG'), ('pmo', 'PMO'), ('projectcoordinator', 'PMO'), ('fms', 'FMS'),
    ('scm', 'SCM'), ('contract', 'SCM'), ('asset', 'SCM'), ('technical', 'TECH'), ('hes', 'TECH'),
    ('mdm', 'TECH'), ('wfm', 'TECH'), ('rf', 'TECH'), ('itexpert', 'TECH'), ('network', 'TECH'),
]


def _k(s) -> str:
    return re.sub(r'[^a-z0-9&]', '', str(s or '').lower()).replace('&', 'and') if s else ''


def job_role_to_designation(job_role) -> str:
    k = _k(job_role)
    if not k:
        return 'STAFF'
    if k in JOB_ROLE_MAP:
        return JOB_ROLE_MAP[k]
    k2 = k.replace('and', '')
    if k2 in JOB_ROLE_MAP:
        return JOB_ROLE_MAP[k2]
    return next((code for kw, code in KEYWORDS if kw in k), 'STAFF')


def read_rows(path: str):
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[SHEET] if SHEET in wb.sheetnames else wb.worksheets[0]
    matrix = list(ws.iter_rows(values_only=True))
    hdr = [str(h or '').strip() for h in matrix[0]]
    out = []
    for row_no, r in enumerate(matrix[1:], 2):
        rec = dict(zip(hdr, r))
        if not rec.get('Employee Code'):
            continue
        out.append((row_no, rec))
    return out


def to_import_row(rec: dict) -> dict:
    code = str(rec['Employee Code']).strip()
    state = (rec.get('State') or '').strip()
    email = (rec.get('Work email') or '').strip()
    if not email:  # login needs a unique email; use a clearly placeholder address
        email = f'emp{code.lower()}@noemail.genus.in'
    return {
        'employee_code': code,
        'prefix': rec.get('Prefix'),
        'full_name': rec.get('Full name'),
        'state': state,
        'work_email': email,
        'mobile_number': rec.get('Mobile number'),
        'company': rec.get('Company'),
        'business_unit': rec.get('Business Unit'),
        'department': rec.get('Department'),
        'sub_department': rec.get('Sub department'),
        'designation': job_role_to_designation(rec.get('Job Role')),
        'branch_name': rec.get('Branch name'),
        'sub_branch_name': rec.get('Sub Branch name'),
        'region': STATES.get(state, (None, None))[1],
        'grade': rec.get('Grade'),
        'project': rec.get('Project'),
        'reporting_manager_code': rec.get('Reporting manager code'),
        'reporting_manager': rec.get('Reporting manager'),
        'location': rec.get('Sub Branch name'),
        'status': 'Active',
    }


async def ensure_states():
    async with SessionLocal() as db:
        for name, (code, _) in STATES.items():
            s = await db.scalar(select(State).where(State.code == code))
            if not s:
                db.add(State(code=code, name=name, is_active=True))
            else:
                s.name, s.is_active = name, True
        await db.commit()


async def main(path: str, commit: bool, password: str):
    await create_admin()
    await ensure_states()

    source = read_rows(path)
    rows = [(n, to_import_row(rec)) for n, rec in source]
    extras = {str(rec['Employee Code']).strip().upper(): rec for _, rec in source}

    settings.employee_default_password = password
    async with SessionLocal() as db:
        admin = await db.scalar(select(Employee).where(Employee.username == 'admin'))
        svc = EmployeeMasterService(db, actor=admin, actor_roles={'ADMIN'})
        summary = await svc.import_rows(Path(path).name, rows, [], [], mode='upsert', commit=commit)

    print(f"rows={summary['total_rows']} valid={summary['valid_rows']} errors={summary['error_rows']} "
          f"warnings={summary['warning_rows']} create={summary['to_create']} update={summary['to_update']}")
    for e in summary['file_errors']:
        print('FILE ERROR:', e)
    for r in summary['rows']:
        if r['errors']:
            print(f"  row {r['row_number']} {r['employee_code']} {r['full_name']}: "
                  + '; '.join(i['message'] for i in r['errors']))

    if not summary['committed']:
        print('Preview only - nothing written. Re-run with --commit to import.')
        return

    # Keep the HR job title, raw job role and the fixed password for every imported employee
    pw_hash = hash_password(password)
    async with SessionLocal() as db:
        emps = (await db.scalars(select(Employee).where(Employee.employee_code.in_(list(extras))))).all()
        for e in emps:
            rec = extras[e.employee_code]
            e.band = (rec.get('Designation') or '')[:50] or None
            e.function_name = (str(rec.get('Job Role') or '').strip())[:100] or None
            e.password_hash = pw_hash
        await db.commit()
    print(f"Imported: created={summary['created']} updated={summary['updated']}; password set for {len(emps)} employees")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('file')
    ap.add_argument('--commit', action='store_true')
    ap.add_argument('--password', default='Genus@12345')
    a = ap.parse_args()

    async def run():
        try:
            await main(a.file, a.commit, a.password)
        finally:
            await engine.dispose()
    asyncio.run(run())
