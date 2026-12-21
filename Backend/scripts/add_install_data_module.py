"""Add the Installation Data module (Setup › Installation Data) to an existing database.

Creates the install_data:read / install_data:manage permissions and the install_data module, and gives them to the
ADMIN role. Other roles get it only when an administrator ticks it in Module Access Master. Safe to run again.

    python scripts/add_install_data_module.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Permission, Role, RoleModule, RolePermission

PERMS = [('install_data:read', 'See imported meter installations and KPI figures by area'),
         ('install_data:manage', 'Set area owners (CPM, CI, DI, SDI) and recalculate the installation KPIs')]


async def main():
    async with SessionLocal() as db:
        perms = []
        for code, desc in PERMS:
            p = await db.scalar(select(Permission).where(Permission.code == code))
            if not p:
                p = Permission(code=code, module_code='INSTALL', action=code.split(':')[1], description=desc)
                db.add(p)
            perms.append(p)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'install_data'))
        if not m:
            m = ModuleMaster(code='install_data')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Installation Data', 'ADMINISTRATION', 'install_data', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'Database', 'WFM', 'bg-cyan-500/20 text-cyan-300', 925
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        admin = await db.scalar(select(Role).where(Role.code == 'ADMIN'))
        added = []
        if admin:
            for p in perms:
                if not await db.get(RolePermission, {'role_id': admin.id, 'permission_id': p.id}):
                    db.add(RolePermission(role_id=admin.id, permission_id=p.id)); added.append(p.code)
            if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == admin.id, RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=admin.id, module_id=m.id, can_view=True)); added.append('menu')
        await db.commit()
        print('Installation Data module ready; ADMIN given:', ', '.join(added) or 'already had it')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
