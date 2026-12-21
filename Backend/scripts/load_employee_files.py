"""Load HR's employee files into Employee Master through the same checks as the upload. Safe to run again.

  --details   Employee Details Report (sheet Employee_details): the GMISP people below CGM
  --cgm       Emp Data - CGM & Above (sheet Emp Data)
  --out       also write all of them in the employee upload format (to upload on another server)
  --commit    save; without it only the check runs and its findings are printed

Each person is matched on Employee Code: a new code is created, an existing one updated. Only the columns a file has
are written, so what the CGM file lacks (state, email, mobile ...) is kept for people already in the system. A new
person with no work email gets <code>@employee.local as a login placeholder. Run scripts/add_master_data_module.py
first so the Master Data lists exist. PAN, Aadhaar and passport numbers are not loaded.

    python scripts/load_employee_files.py --details "...Employee_Details_Report (22).xlsx" --cgm "...Emp Data - CGM & Above.xlsx" --out upload.xlsx --commit
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import io
from collections import Counter

import openpyxl
from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Employee
from app.management.employees import excel
from app.management.employees.fields import FIELDS
from app.management.employees.service import EmployeeMasterService
from app.management.masters.service import norm

DETAILS_COLS = {
    'Employee Code': 'employee_code', 'Full name': 'full_name', 'Date of joining': 'date_of_joining', 'Job Role': 'job_role',
    'Department': 'department', 'Sub department': 'sub_department', 'Designation': 'designation', 'Grade': 'grade',
    'Project': 'project', 'State': 'state', 'Work email': 'work_email', 'Prefix': 'prefix', 'Mobile number': 'mobile_number',
    'Company': 'company', 'Business Unit': 'business_unit', 'Branch name': 'branch_name', 'Sub Branch name': 'sub_branch_name',
    'Regions': 'region', 'Reporting manager code': 'reporting_manager_code', 'Reporting manager': 'reporting_manager',
    'Functional manager code': 'functional_manager_code', 'Functional Manager': 'functional_manager',
    'Date of birth': 'date_of_birth', 'Gender': 'gender', 'Blood group': 'blood_group', 'Nationality': 'nationality',
    'Employment type': 'employment_type', 'Employment status': 'employment_status',
}
CGM_COLS = {'Emp Code': 'employee_code', 'Full Name': 'full_name', 'Date of Joining': 'date_of_joining', 'Company': 'company',
            'Business Unit': 'business_unit', 'Department': 'department', 'Designation': 'designation', 'Grade': 'grade',
            'Branch Name': 'branch_name'}


def read(path: str, sheet: str, cols: dict) -> list[dict]:
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet]
    m = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, '') and str(c).strip() for c in r)]
    head = [norm(h) for h in m[0]]
    out = []
    for r in m[1:]:
        row = {}
        for h, v in zip(head, r):
            k = cols.get(h)
            if k and v not in (None, '') and str(v).strip():
                row[k] = str(int(v)) if isinstance(v, float) and v.is_integer() else v
        if row.get('employee_code'):
            row['employee_code'] = str(row['employee_code']).strip()
            out.append(row)
    return out


def write_upload_file(lookups: dict, people: list[dict], path: str):
    wb = openpyxl.load_workbook(io.BytesIO(excel.build_template(lookups, rows=max(500, len(people) + 50))))
    ws = wb[excel.SHEET]
    for ri, p in enumerate(people, 2):
        for ci, f in enumerate(FIELDS, 1):
            if f.key in p:
                v = p[f.key]
                ws.cell(row=ri, column=ci, value=v.date() if hasattr(v, 'date') and callable(v.date) else v)
    wb.save(path)


async def main(details: str, cgm: str | None, out: str | None, commit: bool):
    people = read(details, 'Employee_details', DETAILS_COLS)
    for p in people:
        p.setdefault('country', 'India')
        if p.get('job_role'):
            p.setdefault('job_description', p['job_role'])
    if cgm:
        people += read(cgm, 'Emp Data', CGM_COLS)
    async with SessionLocal() as db:
        have = {c.upper() for c in (await db.scalars(select(Employee.employee_code))).all()}
        placeholders = []
        for p in people:
            if not p.get('work_email') and p['employee_code'].upper() not in have:
                p['work_email'] = f"{p['employee_code'].lower()}@employee.local"
                placeholders.append(p['employee_code'])
        svc = EmployeeMasterService(db)
        rows = [(i, p) for i, p in enumerate(people, 2)]
        res = await svc.import_rows('HR employee files', rows, [], [], mode='upsert', commit=commit,
                                    required=['employee_code', 'full_name'], strict=False)
        lookups = await svc.lookups()
    await engine.dispose()
    print(f"people: {res['total_rows']}  ok: {res['valid_rows']}  with errors: {res['error_rows']}  "
          f"with warnings: {res['warning_rows']}  new: {res['to_create']}  updated: {res['to_update']}")
    print('saved' if res['committed'] else 'not saved (check only)', f"- created {res['created']}, updated {res['updated']}")
    print('login placeholder email for:', ', '.join(placeholders) or 'nobody')
    for kind in ('errors', 'warnings'):
        c = Counter(i['message'] if 'code' not in i['message'] else i['message'].split("'")[0] + "'…'"
                    for r in res['rows'] for i in r[kind])
        print(f'--- {kind} ({sum(c.values())})')
        for msg, n in c.most_common(25):
            print(f'  {n:4} x {msg}')
    bad = [r for r in res['rows'] if r['errors']]
    for r in bad[:20]:
        print('  ERROR', r['employee_code'], r['full_name'], '|', '; '.join(i['message'] for i in r['errors']))
    if out:
        write_upload_file(lookups, people, out)
        print('upload-format file written:', out)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--details', required=True)
    ap.add_argument('--cgm')
    ap.add_argument('--out')
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    asyncio.run(main(a.details, a.cgm, a.out, a.commit))
