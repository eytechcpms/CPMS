"""Add the Call KPI module (Setup › Call KPI) to an existing database.

Creates the kpi_call:run permission and the kpi_call module, and gives both to the ADMIN role.
Other roles get it only when an administrator ticks it in Module Access Master. Safe to run again.

    python scripts/add_kpi_call.py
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
        perm = await db.scalar(select(Permission).where(Permission.code == 'kpi_call:run'))
        if not perm:
            perm = Permission(code='kpi_call:run', module_code='KPI_CALL', action='run',
                              description='Call any KPI for a place and a period')
            db.add(perm)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'kpi_call'))
        if not m:
            m = ModuleMaster(code='kpi_call')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Call KPI', 'ADMINISTRATION', 'kpi_call', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'PlayCircle', 'KPI', 'bg-orange-500/20 text-orange-300', 927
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
        print('Call KPI module ready; ADMIN given:', ', '.join(added) or 'already had it')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
