"""Hide Plan, Check-in, Engagement, Command centre, Approvals and Setup for the line roles (CPM, CI, DI, SDI), from Setup >
Module Access Master. Safe to run again.

Access is the union of a person's roles, and every person keeps the base role USER, so a role cannot take a page away.
Six "hide" modules (category HIDE FOR ROLE) do: a role given one of them does not see the pages it names (see HIDE_MODULES
in app/management/auth/service.py): hide_plan = Month plan, Next week, Year; hide_checkin = Check-in; hide_engagement =
Quests, Wall, Recognition, Points, Best practices; hide_command = Command centre; hide_approvals = Approvals; hide_setup =
the Setup pages.
This script creates the six modules, a role for each of CPM, CI, DI and SDI (no permissions of its own, rank below USER so
USER stays the primary role), gives the hide modules to a role when the role (or the module) is first created, and gives
each role to every active person of that designation. To show a page again, untick the hide module for the role in Module
Access Master. The server SQL is Backend/sql/hide_for_cpm_2026-12-12.sql.

    python scripts/hide_for_cpm.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Employee, EmployeeRole, ModuleMaster, Role, RoleModule

MODULES = [('hide_plan', 'Hide: Plan', 901), ('hide_checkin', 'Hide: Check-in', 902), ('hide_engagement', 'Hide: Engagement', 903),
           ('hide_command', 'Hide: Command centre', 904), ('hide_approvals', 'Hide: Approvals', 905), ('hide_setup', 'Hide: Setup', 906),
           ('hide_monthend', 'Hide: Month end', 907)]
LINE = [('EH', 'SH', 69), ('CPM', 'CPM', 70), ('CI', 'CI', 71), ('DI', 'DI', 72), ('SDI', 'SDI', 73)]


async def main():
    async with SessionLocal() as db:
        mods = []
        for code, name, order in MODULES:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            created = m is None
            if created:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name, m.category, m.view_code, m.anchor, m.action_type = name, 'HIDE FOR ROLE', None, None, None
            m.icon, m.badge_text, m.badge_color, m.sort_order = 'EyeOff', 'Hide', 'bg-slate-500/20 text-slate-300', order
            m.requires_direct_reports, m.is_active = False, True
            await db.flush()
            mods.append((m, created))
            print(f"{'Created' if created else 'Kept'} module {code}.")
        for rcode, rname, rank in LINE:
            role = await db.scalar(select(Role).where(Role.code == rcode))
            new_role = role is None
            if new_role:
                role = Role(code=rcode, name=rname, description=f'{rname}: hides the pages given by its "Hide" modules', rank=rank, is_active=True)
                db.add(role)
                await db.flush()
                print(f'Created role {rcode}.')
            for m, created in mods:
                if rcode == 'EH' and m.code == 'hide_engagement':
                    continue   # the SH sees the Engagement pages
                if (created or new_role) and not await db.get(RoleModule, {'role_id': role.id, 'module_id': m.id}):
                    db.add(RoleModule(role_id=role.id, module_id=m.id, can_view=True))
            n = 0
            for eid in (await db.scalars(select(Employee.id).where(Employee.designation_code == rcode, Employee.is_active == True))).all():  # noqa: E712
                if not await db.get(EmployeeRole, {'employee_id': eid, 'role_id': role.id}):
                    db.add(EmployeeRole(employee_id=eid, role_id=role.id))
                    n += 1
            print(f'Gave the role {rcode} to {n} person(s).')
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
