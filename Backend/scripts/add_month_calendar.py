"""Add the Month Calendar module (Setup > Month Calendar) to an existing database.

Creates the month_calendar_holiday / month_calendar_month / month_calendar_audit tables (if missing), the
month_calendar:manage permission and the month_calendar module, and gives both to the ADMIN role.
Other roles get it only when an administrator ticks it in Module Access Master. Safe to run again.
(Same SQL: section 12 of today.sql.)

    python scripts/add_month_calendar.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Permission, Role, RoleModule, RolePermission
from app.models.month_calendar import MonthCalendarAudit, MonthCalendarHoliday, MonthCalendarMonth


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(
            c, tables=[MonthCalendarHoliday.__table__, MonthCalendarMonth.__table__, MonthCalendarAudit.__table__]))
    async with SessionLocal() as db:
        perm = await db.scalar(select(Permission).where(Permission.code == 'month_calendar:manage'))
        if not perm:
            perm = Permission(code='month_calendar:manage', module_code='CALENDAR', action='manage',
                              description='Add or remove holidays and set the working days of any month')
            db.add(perm)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'month_calendar'))
        if not m:
            m = ModuleMaster(code='month_calendar')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Month Calendar', 'ADMINISTRATION', 'month_calendar', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'CalendarCheck', 'Holidays', 'bg-teal-500/20 text-teal-300', 936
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
        print('Month Calendar module ready; ADMIN given:', ', '.join(added) or 'already had it')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
