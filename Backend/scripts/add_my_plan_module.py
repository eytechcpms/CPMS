"""Add the My Plan module (Plan › My plan) to an existing database.

Creates the plan:enter permission and the my_plan module (every person enters their own plan against the target their
manager gave) and gives both to every access role that already has Team KPI Access, plus ADMIN. Administrators can
change this later in Module Access Master. Safe to run again.

    python scripts/add_my_plan_module.py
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
        perm = await db.scalar(select(Permission).where(Permission.code == 'plan:enter'))
        if not perm:
            perm = Permission(code='plan:enter', module_code='TARGETS', action='enter',
                              description='Enter their own monthly plan against the target their manager gave')
            db.add(perm)
        read = await db.scalar(select(Permission).where(Permission.code == 'plan:read'))   # My plan View (read-only)
        if not read:
            read = Permission(code='plan:read', module_code='TARGETS', action='read',
                              description='See their own targets and plan (read-only)')
            db.add(read)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'my_plan'))
        if not m:
            m = ModuleMaster(code='my_plan')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'My Plan', 'WORKSPACE', 'my_plan', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'ClipboardList', 'Plan', 'bg-orange-500/20 text-orange-300', 4
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        tka = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'team_kpi_access'))
        role_ids = set()
        if tka:
            role_ids |= set((await db.scalars(select(RoleModule.role_id).where(RoleModule.module_id == tka.id,
                                                                                RoleModule.can_view == True))).all())  # noqa: E712
        admin = await db.scalar(select(Role).where(Role.code == 'ADMIN'))
        if admin:
            role_ids.add(admin.id)
        given = []
        for rid in role_ids:
            for pm in (perm, read):
                if not await db.get(RolePermission, {'role_id': rid, 'permission_id': pm.id}):
                    db.add(RolePermission(role_id=rid, permission_id=pm.id))
            if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == rid, RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=rid, module_id=m.id, can_view=True))
            given.append((await db.get(Role, rid)).code)
        await db.commit()
        print('My Plan module ready for roles:', ', '.join(sorted(given)))
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
