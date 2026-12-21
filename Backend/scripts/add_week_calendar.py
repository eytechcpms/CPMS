"""Add the Week Calendar module (Setup › Week Calendar) to an existing database.

Creates the calendar:manage permission and the week_calendar module, and gives both to the ADMIN role.
Other roles get it only when an administrator ticks it in Module Access Master. Safe to run again.
Run the migration first:  python -m alembic upgrade head

    python scripts/add_week_calendar.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Permission, Role, RoleModule, RolePermission


async def main():
    async with SessionLocal() as db:
        perm = await db.scalar(select(Permission).where(Permission.code == 'calendar:manage'))
        if not perm:
            perm = Permission(code='calendar:manage', module_code='CALENDAR', action='manage',
                              description='Set the company week rule and change the weeks of any month')
            db.add(perm)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'week_calendar'))
        if not m:
            m = ModuleMaster(code='week_calendar')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Week Calendar', 'ADMINISTRATION', 'week_calendar', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'CalendarDays', 'Weeks', 'bg-teal-500/20 text-teal-300', 935
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        admin = await db.scalar(select(Role).where(Role.code == 'ADMIN'))
        added = []
        if admin:
            if not await db.get(RolePermission, {'role_id': admin.id, 'permission_id': perm.id}):
                db.add(RolePermission(role_id=admin.id, permission_id=perm.id)); added.append('permission')
            if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == admin.id, RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=admin.id, module_id=m.id, can_view=True)); added.append('menu')
        await db.commit()
        print('Week Calendar module ready; ADMIN given:', ', '.join(added) or 'already had it')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
