"""Add the people of the HR master (Employee_Master_GMISP.xlsx) who work on the Rajasthan projects but are not in the
Employee Master yet, with their real employee codes, details and reporting line.

    python scripts/add_hr_team.py <Employee_Master_GMISP.xlsx>            # dry run
    python scripts/add_hr_team.py <Employee_Master_GMISP.xlsx> --apply

Who: everyone whose HR "Project" is one of the nine projects of the Project Master (e.g. JVVNL (GJV-95)), plus each
one's reporting managers up the HR chain (so the hierarchy reaches the top). Existing employees are never changed.
Reporting line: the HR "Reporting manager code" (manager_id, reporting_manager_id / name). Designation from the HR
"Job Role" (DI, SDI, CI, CPM, NOMC, QA, STORE, ...). Division / sub-division incharges added here have no area until
the areas they hold are given (install_area_owner).
"""
import argparse
import asyncio
import os
import re
import sys
from collections import defaultdict

from sqlalchemy import select

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import import_employee_master as iem  # noqa: E402
import load_org_mapping as lom  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.entities import Designation, Employee, EmployeeRole, Role, State  # noqa: E402
from app.models.location import ProjectMaster  # noqa: E402
from update_employee_master import REGION, read_hr  # noqa: E402

ACTOR = 'hr-team-load'


async def main(path, apply):
    hr_code, _ = read_hr(path)
    async with SessionLocal() as db:
        projects = {pm.tender_no: pm.employee_project for pm in (await db.scalars(select(ProjectMaster))).all() if pm.employee_project}
        wanted = set(projects.values())
        emps = (await db.scalars(select(Employee))).all()
        by_code = {e.employee_code.upper(): e for e in emps}
        emails = {e.email.lower() for e in emps}
        users = {e.username.lower() for e in emps}

        add = {}
        for code, r in hr_code.items():
            if code.upper() not in by_code and lom.s(r.get('Project')) in wanted:
                add[code] = r
        for _ in range(8):  # managers up the chain
            more = {}
            for r in list(add.values()):
                m = lom.s(r.get('Reporting manager code'))
                if m and m.upper() not in by_code and m not in add and m in hr_code:
                    more[m] = hr_code[m]
            if not more:
                break
            add.update(more)
        desig_of = {c: iem.job_role_to_designation(r.get('Job Role')) for c, r in add.items()}
        cnt = defaultdict(int)
        for d in desig_of.values():
            cnt[d] += 1
        print(f'In the Employee Master: {len(emps)}. HR people of the nine projects to add (with managers): {len(add)}', dict(cnt))
        for t, proj in sorted(projects.items(), key=lambda kv: int(kv[0])):
            mine = [c for c, r in add.items() if lom.s(r.get('Project')) == proj]
            print(f'  TN-{t} {proj}: {len(mine)} added:',
                  '; '.join(f"{lom.s(add[c]['Full name'])} ({desig_of[c]})" for c in mine if desig_of[c] in ('CPM', 'CI', 'DI', 'SDI'))[:300])
        miss = [f"{lom.s(r['Full name'])} -> {lom.s(r.get('Reporting manager code'))}" for r in add.values()
                if lom.s(r.get('Reporting manager code')) and lom.s(r.get('Reporting manager code')).upper() not in by_code
                and lom.s(r.get('Reporting manager code')) not in add]
        print('Managers not found anywhere (no line above):', len(miss), miss[:6])
        if not apply:
            print('\nDry run: nothing written. Add --apply to add them.')
            return

        desigs = {d.code: d for d in (await db.scalars(select(Designation))).all()}
        roles = {r.code: r for r in (await db.scalars(select(Role))).all()}
        rj = await db.scalar(select(State).where(State.code == 'RJ'))
        states = {s.name: s for s in (await db.scalars(select(State))).all()}
        default_hash = hash_password(settings.employee_default_password)
        made = {}
        for code, r in add.items():
            email = lom.s(r.get('Work email')).lower()
            if not email or email in emails:
                email = f'emp{code.lower()}@noemail.genus.in'
            emails.add(email)
            uname = email.split('@')[0].lower()
            if uname in users or not uname:
                uname = code.lower()
            users.add(uname)
            d = desigs.get(desig_of[code])
            state = lom.s(r.get('State'))
            e = Employee(employee_code=code, username=uname, email=email, full_name=lom.s(r['Full name']),
                         password_hash=default_hash, is_active=True, last_modified_by=ACTOR,
                         title=lom.s(r.get('Prefix')) or None, contact_no=re.sub(r'\.0$', '', lom.s(r.get('Mobile number')))[:30] or None,
                         company=lom.s(r.get('Company')) or None, business_unit=lom.s(r.get('Business Unit')) or None,
                         department=lom.s(r.get('Department')) or None, sub_department=lom.s(r.get('Sub department')) or None,
                         branch_name=lom.s(r.get('Branch name')) or None, sub_branch_name=lom.s(r.get('Sub Branch name')) or None,
                         grade=lom.s(r.get('Grade')) or None, band=lom.s(r.get('Designation'))[:50] or None,
                         function_name=lom.s(r.get('Job Role'))[:100] or None, project=lom.s(r.get('Project')) or None,
                         location=lom.s(r.get('Sub Branch name'))[:100] or None, region=REGION.get(state),
                         state_id=(states.get(state) or rj).id if (states.get(state) or rj) else None,
                         designation_code=desig_of[code] if d else None, hierarchy_level=d.hierarchy_level if d else 0,
                         functional_manager_code=lom.s(r.get('Reporting manager code')) or None,
                         functional_manager_name=lom.s(r.get('Reporting manager')) or None)
            db.add(e)
            made[code] = e
        await db.flush()
        linked = 0
        for code, e in made.items():
            m = made.get(lom.s(add[code].get('Reporting manager code'))) or by_code.get(lom.s(add[code].get('Reporting manager code')).upper())
            if m and m.id != e.id:
                e.manager_id, e.reporting_manager_id, e.reporting_manager_name = m.id, m.employee_code, m.full_name
                linked += 1
            d = desigs.get(desig_of[code])
            role = roles.get(d.default_role_code if d else 'USER') or roles.get('USER')
            if role:
                db.add(EmployeeRole(employee_id=e.id, role_id=role.id))
        await db.commit()
        print(f'Added {len(made)} people; {linked} linked to their reporting manager.')
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('hr_workbook')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    asyncio.run(main(a.hr_workbook, a.apply))
