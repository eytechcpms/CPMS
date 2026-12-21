"""Add the Role Master module (Setup > Role Master) to an existing database and give it to the ADMIN role only.
Safe to run again.

    python scripts/add_role_master.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Role, RoleModule


async def main():
    async with SessionLocal() as db:
        admin = await db.scalar(select(Role).where(Role.code == 'ADMIN'))
        for code, name, icon, order in (('role_master', 'Role Master', 'UserCog', 928),
                                        ('role_assignment', 'Role Assignment', 'UserCheck', 929)):
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            if not m:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name, m.category, m.view_code, m.anchor, m.action_type = name, 'ADMINISTRATION', code, None, None
            m.icon, m.badge_text, m.badge_color, m.sort_order = icon, 'Roles', 'bg-orange-500/20 text-orange-300', order
            m.requires_direct_reports, m.is_active = False, True
            await db.flush()
            if admin and not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == admin.id,
                                                                                RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=admin.id, module_id=m.id, can_view=True))
        await db.commit()
        print('Role Master and Role Assignment modules ready for ADMIN')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
