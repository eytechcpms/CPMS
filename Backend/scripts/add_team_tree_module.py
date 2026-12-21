"""Add the Team tree page (My team › Team tree) to the module master. Safe to run again.

Gives it to the roles that already open Team hierarchy (dk_hierarchy); other roles via Module Access Master.

    python scripts/add_team_tree_module.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import ModuleMaster, RoleModule

CODE = 'team_tree'
LIKE = 'dk_hierarchy'


async def main():
    async with SessionLocal() as db:
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == CODE))
        created = m is None
        if created:
            m = ModuleMaster(code=CODE)
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Team tree', 'WORKSPACE', CODE, None, None
        m.icon, m.sort_order = 'Network', 6
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        like = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == LIKE))
        roles = (await db.scalars(select(RoleModule.role_id).where(RoleModule.module_id == like.id))).all() if like else []
        given = 0
        for rid in roles:
            if not await db.get(RoleModule, {'role_id': rid, 'module_id': m.id}):
                db.add(RoleModule(role_id=rid, module_id=m.id))
                given += 1
        await db.commit()
        print(f"{'Created' if created else 'Updated'} module {CODE}; given to {given} more role(s) (same as {LIKE}).")
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
