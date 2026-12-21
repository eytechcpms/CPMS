"""Add the Team Targets module (My team › Team targets) to an existing database.

Creates the target:set permission and the team_targets module (shown only to people with direct reports) and gives
both to every access role that already has Team KPI Access, plus ADMIN. Administrators can change this later in
Module Access Master. Safe to run again.

    python scripts/add_team_targets_module.py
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
        perm = await db.scalar(select(Permission).where(Permission.code == 'target:set'))
        if not perm:
            perm = Permission(code='target:set', module_code='TARGETS', action='set',
                              description='See and set the monthly KPI targets of direct reports')
            db.add(perm)
        read = await db.scalar(select(Permission).where(Permission.code == 'target:read'))   # Team targets View (read-only)
        if not read:
            read = Permission(code='target:read', module_code='TARGETS', action='read',
                              description='See the monthly KPI targets of direct reports (read-only)')
            db.add(read)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'team_targets'))
        if not m:
            m = ModuleMaster(code='team_targets')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Team Targets', 'WORKSPACE', 'team_targets', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'Crosshair', 'Team', 'bg-violet-500/20 text-violet-300', 8
        m.requires_direct_reports, m.is_active = True, True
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
        print('Team Targets module ready for roles:', ', '.join(sorted(given)))
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
