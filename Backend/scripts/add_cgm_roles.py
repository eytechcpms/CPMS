"""A role for every designation above the State Head (hierarchy level below 0: JMD, MD, COO, CGM, VP, SVP, CFO ...), so
they are listed in Setup > Module Access Master like SH, CPM, CI, DI and SDI.

Like the line roles (scripts/hide_for_cpm.py) each role has no permissions of its own and sits below USER, so USER stays the
primary role. It is given the "Hide" modules for Plan and Target, Check-in, Approvals, Engagement, Month end and Setup, so
these people see only Today and Actions, Command Centre, My Performance and My Team Performance. To show a page again,
untick its Hide module for the role in Module Access Master. Each role is given to every active person of that designation.
Hide modules are given only when a role is first created, so later changes made in the master are kept. Safe to run again.

    python scripts/add_cgm_roles.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Designation, Employee, EmployeeRole, ModuleMaster, Role, RoleModule

HIDE = ['hide_plan', 'hide_checkin', 'hide_approvals', 'hide_engagement', 'hide_monthend', 'hide_setup']


async def main():
    async with SessionLocal() as db:
        mods = {m.code: m for m in (await db.scalars(select(ModuleMaster).where(ModuleMaster.code.in_(HIDE)))).all()}
        missing = [c for c in HIDE if c not in mods]
        if missing:
            raise SystemExit(f'Run scripts/hide_for_cpm.py first: missing {missing}')
        desigs = (await db.scalars(select(Designation).where(Designation.hierarchy_level < 0, Designation.is_active == True)  # noqa: E712
                                   .order_by(Designation.hierarchy_level, Designation.sort_order, Designation.code))).all()
        for i, d in enumerate(desigs):
            role = await db.scalar(select(Role).where(Role.code == d.code))
            new_role = role is None
            if new_role:
                role = Role(code=d.code, name=d.code, rank=80 + i, is_active=True,
                            description=f'{d.name} (CGM and above): sees Today and Actions, Command Centre, My Performance and My Team Performance; the rest is hidden by its "Hide" modules')
                db.add(role)
                await db.flush()
                for c in HIDE:
                    db.add(RoleModule(role_id=role.id, module_id=mods[c].id, can_view=True))
            n = 0
            for eid in (await db.scalars(select(Employee.id).where(Employee.designation_code == d.code, Employee.is_active == True))).all():  # noqa: E712
                if not await db.get(EmployeeRole, {'employee_id': eid, 'role_id': role.id}):
                    db.add(EmployeeRole(employee_id=eid, role_id=role.id))
                    n += 1
            print(f"{'Created' if new_role else 'Kept'} role {d.code}; given to {n} person(s).")
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
