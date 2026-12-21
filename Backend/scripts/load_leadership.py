"""Load the senior management (CGM and above) into the Employee Master, and add the top of the reporting line.

    python scripts/load_leadership.py "<Emp Data - CGM & Above.xlsx>"            # dry run: what would change
    python scripts/load_leadership.py "<Emp Data - CGM & Above.xlsx>" --apply

Columns (by heading): Emp Code, Full Name, Date of Joining, Company, Business Unit, Department, Designation, Grade,
Branch Name.

What it does (nothing is deleted; people already in the master keep their password, login and area):
  * Designation master: adds JMD, MD and COO (the top of the line: JMD > MD > COO > SH > CPM > CI > DI > SDI) and one
    designation for each other title in the file. JMD, MD and COO get the LEADERSHIP role (the MD / command centre pages).
  * Employee master: adds each person (employee code, name, joining date, company, business unit, department, grade, branch,
    designation). The file has no email, so the login email is the placeholder <code>@genus.local (not deliverable) and
    the password is the standard default; the username is first.last.
  * The COO (Chief Operating Officer) becomes the reporting manager of the State Head (EH) people already in the master.
Re-running is safe.
"""
import argparse
import asyncio
import os
import re
import sys

import openpyxl
from sqlalchemy import select

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.entities import Designation, Employee, EmployeeRole, Role  # noqa: E402

ACTOR = 'leadership-load'
# the top of the line (no one in the file holds JMD or MD: they are listed so the designations exist)
TOP = [('JMD', 'Joint Managing Director', -3, 1), ('MD', 'Managing Director', -2, 2), ('COO', 'Chief Operating Officer', -1, 3)]
CODES = {  # title in the file -> designation code
    'Chief Operating Officer': 'COO', 'Chief Management Representative': 'CMR', 'Chief Legal Officer': 'CLO',
    'Group Chief Technical Officer': 'GCTO', 'Chief General Manager': 'CGM', 'Vice President': 'VP',
    'Senior Vice President': 'SVP', 'Chief Software Officer': 'CSO', 'Chief Marketing Officer': 'CMO',
    'Associate Vice President': 'AVP', 'Chief Supply Chain Officer': 'CSCO', 'Chief Information Officer': 'CIO',
    'Executive Vice President': 'EVP', 'Chief Product Officer': 'CPO', 'Chief Manufacturing Officer': 'CMFO',
    'President': 'PRES', 'Chief Human Resources Officer': 'CHRO', 'Chief Finance Officer': 'CFO',
}
LEADERSHIP_CODES = {'JMD', 'MD', 'COO'}


def txt(v):
    return re.sub(r'\s+', ' ', str(v).strip()) if v is not None else ''


def read(path):
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    head = [txt(h).lower() for h in rows[0]]
    col = {h: i for i, h in enumerate(head)}
    out = []
    for r in rows[1:]:
        if not r or not txt(r[col['emp code']]):
            continue
        doj = r[col['date of joining']]
        out.append(dict(code=txt(r[col['emp code']]), name=txt(r[col['full name']]), doj=doj.date() if hasattr(doj, 'date') else None,
                        company=txt(r[col['company']]), bu=txt(r[col['business unit']]), dept=txt(r[col['department']]),
                        desig=txt(r[col['designation']]), grade=txt(r[col['grade']]), branch=txt(r[col['branch name']])))
    return out


def username_for(name, taken):
    parts = re.sub(r"[^a-z\s]", '', name.lower().replace('mr.', '')).split()
    base = f'{parts[0]}.{parts[-1]}' if len(parts) > 1 else (parts[0] if parts else 'user')
    u, n = base, 1
    while u in taken:
        n += 1
        u = f'{base}{n}'
    taken.add(u)
    return u


async def main(path, apply):
    people = read(path)
    print(f'{len(people)} people in the file')
    async with SessionLocal() as db:
        desigs = {d.code: d for d in (await db.scalars(select(Designation))).all()}
        eh = desigs.get('EH')
        roles = {r.code: r for r in (await db.scalars(select(Role))).all()}
        emps = {e.employee_code: e for e in (await db.scalars(select(Employee))).all()}
        taken_u = {e.username.lower() for e in emps.values()}
        taken_e = {e.email.lower() for e in emps.values()}

        # 1) designations
        want = [(c, n, lvl, so) for c, n, lvl, so in TOP]
        for title, code in CODES.items():
            if code not in {w[0] for w in want}:
                want.append((code, title, -1, 4))
        added = 0
        for code, name, lvl, so in want:
            if code in desigs:
                continue
            lead = code in LEADERSHIP_CODES
            d = Designation(code=code, name=name, title=name, aliases=name, hierarchy_level=lvl, default_view='executive',
                            allowed_views=eh.allowed_views if eh else '', badge_color='bg-violet-700' if lead else 'bg-slate-700',
                            default_role_code='LEADERSHIP' if lead else 'USER', sort_order=so, is_active=True)
            print(f'  + designation {code} {name} (level {lvl}, role {d.default_role_code})')
            if apply:
                db.add(d)
            desigs[code] = d
            added += 1
        if apply:
            await db.flush()

        # 2) people
        new = known = 0
        for p in people:
            code = CODES.get(p['desig'])
            if not code:
                print(f"  ! no designation code for {p['desig']} ({p['code']}) - skipped")
                continue
            e = emps.get(p['code'])
            if e:
                known += 1
                print(f"  = {p['code']} {p['name']} already in the master ({e.designation_code}); left as is")
                continue
            d = desigs[code]
            uname = username_for(p['name'], taken_u)
            email = f"{p['code']}@genus.local"
            e = Employee(employee_code=p['code'], username=uname, email=email, full_name=p['name'],
                         password_hash=hash_password(settings.employee_default_password) if apply else '',
                         designation_code=code, hierarchy_level=d.hierarchy_level, is_active=True, company=p['company'],
                         business_unit=p['bu'], department=p['dept'], function_name=p['desig'], grade=p['grade'],
                         branch_name=p['branch'], doj=p['doj'], last_modified_by=ACTOR)
            print(f"  + {p['code']} {p['name']} - {p['desig']} ({code}), user {uname}")
            new += 1
            emps[p['code']] = e
            if apply:
                db.add(e)
        if apply:
            await db.flush()
            # roles: LEADERSHIP for the top designations, otherwise the designation's default
            for p in people:
                e = emps[p['code']]
                code = CODES.get(p['desig'])
                if not code or e.id is None:
                    continue
                have = (await db.scalars(select(EmployeeRole).where(EmployeeRole.employee_id == e.id))).all()
                if have:
                    continue
                r = roles.get(desigs[code].default_role_code) or roles.get('USER')
                if r:
                    db.add(EmployeeRole(employee_id=e.id, role_id=r.id))

        # 3) the COO is the reporting manager of the State Head people
        coo = next((emps[p['code']] for p in people if CODES.get(p['desig']) == 'COO'), None)
        linked = 0
        if coo:
            for e in emps.values():
                if e.designation_code == 'EH' and e.reporting_manager_id != coo.employee_code:
                    print(f'  ~ {e.employee_code} {e.full_name} (EH) now reports to {coo.full_name} (COO)')
                    linked += 1
                    if apply:
                        e.reporting_manager_id, e.reporting_manager_name = coo.employee_code, coo.full_name
                        e.manager_id = coo.id
        print(f'designations added {added}, people added {new}, already there {known}, EH linked to COO {linked}')
        if apply:
            await db.commit()
            print('SAVED')
        else:
            print('DRY RUN - nothing saved (add --apply)')
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('xlsx')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    asyncio.run(main(a.xlsx, a.apply))
