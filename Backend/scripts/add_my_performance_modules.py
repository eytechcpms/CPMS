"""Add My performance, My card and My profile (DK place "My performance") to the module master. Safe to run again.

Each module is given to the roles that already open the Scoreboard (dk_scoreboard), only when it is first created; an
existing module keeps the roles an administrator set (Setup > Module Access Master). The front end shows the three pages
only to the designations in Frontend src/dk/places.js MY_PERFORMANCE_ONLY (CPM), for whom they are the only tabs of
My performance. The server SQL for the same change is Backend/sql/my_performance_2026-12-12.sql.

    python scripts/add_my_performance_modules.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import ModuleMaster, RoleModule

LIKE = 'dk_scoreboard'
MODULES = [('dk_mine', 'My performance', 297), ('dk_mycard', 'My card', 298), ('dk_profile', 'My profile', 299)]


async def main():
    async with SessionLocal() as db:
        like = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == LIKE))
        roles = (await db.scalars(select(RoleModule.role_id).where(RoleModule.module_id == like.id, RoleModule.can_view == True))).all() if like else []  # noqa: E712
        for code, name, order in MODULES:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            created = m is None
            if created:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name, m.category, m.view_code, m.anchor, m.action_type = name, 'DK PERFORMANCE', code, None, None
            m.icon, m.badge_text, m.badge_color, m.sort_order = 'LayoutDashboard', 'DK', 'bg-orange-500/20 text-orange-300', order
            m.requires_direct_reports, m.is_active = False, True
            await db.flush()
            given = 0
            if created:
                for rid in roles:
                    if not await db.get(RoleModule, {'role_id': rid, 'module_id': m.id}):
                        db.add(RoleModule(role_id=rid, module_id=m.id, can_view=True))
                        given += 1
            print(f"{'Created' if created else 'Updated'} module {code}; given to {given} role(s) (same as {LIKE}).")
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
