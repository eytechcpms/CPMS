"""Add the Location Master module (Setup › Location Master) to an existing database. Safe to run again.

  * creates the location_node table (the database is not Alembic-stamped)
  * adds every Indian state / union territory missing from state_master
  * creates the location:read / location:manage permissions and the location_master menu entry, and gives them to
    ADMIN and FUNCTIONAL_ADMIN (other roles via Module Access Master)
  * builds the hierarchy (projects, circles, divisions, sub-divisions) from the WFM location scan already loaded by
    scripts/import_location_master.py, then syncs project_master / location_master / circle_master

    python scripts/add_location_master_module.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Permission, Role, RoleModule, RolePermission
from app.models.location import LocationNode
from app.management.locations import service as svc

PERMS = [('location:read', 'Browse the Location Master and download templates / exports'),
         ('location:manage', 'Add, edit, deactivate and bulk upload states, projects, circles, divisions, sub-divisions')]
ROLES = ('ADMIN', 'FUNCTIONAL_ADMIN')


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: LocationNode.metadata.create_all(c, tables=[LocationNode.__table__]))
    async with SessionLocal() as db:
        added_states = await svc.ensure_states(db)
        perms = []
        for code, desc in PERMS:
            p = await db.scalar(select(Permission).where(Permission.code == code))
            if not p:
                p = Permission(code=code, module_code='LOCATION', action=code.split(':')[1], description=desc)
                db.add(p)
            perms.append(p)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'location_master'))
        if not m:
            m = ModuleMaster(code='location_master')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Location Master', 'ADMINISTRATION', 'location_master', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'MapPin', 'Masters', 'bg-amber-500/20 text-amber-300', 905
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        given = []
        for rc in ROLES:
            role = await db.scalar(select(Role).where(Role.code == rc))
            if not role:
                continue
            for p in perms:
                if not await db.get(RolePermission, {'role_id': role.id, 'permission_id': p.id}):
                    db.add(RolePermission(role_id=role.id, permission_id=p.id))
                    given.append(f'{rc}:{p.code}')
            if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == role.id, RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=role.id, module_id=m.id, can_view=True))
                given.append(f'{rc}:menu')
        seeded = await svc.seed_from_flat(db)
        synced = await svc.sync_flat(db)
        await db.commit()
    await engine.dispose()
    print('states added:', added_states)
    print('access given:', ', '.join(given) or 'already had it')
    print('hierarchy created from WFM scan:', seeded)
    print('synced:', synced)


if __name__ == '__main__':
    asyncio.run(main())
