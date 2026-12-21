"""Add the Team hierarchy module (My team > Team hierarchy) to an existing database and give it to every role that
already has the People module. Safe to run again.

    python scripts/add_hierarchy_module.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, RoleModule


async def main():
    async with SessionLocal() as db:
        src = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'dk_people'))
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'dk_hierarchy'))
        if not m:
            m = ModuleMaster(code='dk_hierarchy')
            db.add(m)
        m.name, m.view_code, m.anchor, m.action_type = 'Team hierarchy', 'dk_hierarchy', None, None
        m.category = src.category if src else 'DK TEAM'
        m.icon = src.icon if src else 'LayoutDashboard'
        m.badge_text, m.badge_color = (src.badge_text, src.badge_color) if src else ('DK', 'bg-orange-500/20 text-orange-300')
        m.sort_order, m.requires_direct_reports, m.is_active = 332, False, True
        await db.flush()
        n = 0
        if src:
            for r in (await db.scalars(select(RoleModule).where(RoleModule.module_id == src.id))).all():
                if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == r.role_id,
                                                                         RoleModule.module_id == m.id)):
                    db.add(RoleModule(role_id=r.role_id, module_id=m.id, can_view=r.can_view))
                    n += 1
        await db.commit()
        print('Team hierarchy ready; given to', n, 'roles')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
