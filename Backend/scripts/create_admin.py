"""Create only the access setup and ONE admin user (no demo employees or KPI data).

Creates/updates: state RJ, permissions, access roles, designations, modules and the
role/designation module mappings, then the admin user:

    username: admin
    password: value of INITIAL_ADMIN_PASSWORD in .env

Safe to run more than once. Run from the Backend folder:

    python scripts/create_admin.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncio

from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models.entities import (
    DesignationModule, ModuleMaster, Permission, RoleModule, RolePermission, RoleScope, State,
)
from seed import (
    DESIGNATION_MODULE_MAP, DESIGNATIONS_DEF, MODULES_DEF, PERMS, ROLE_MODULE_MAP, ROLES_DEF,
    ensure_designation, ensure_role, upsert_employee,
)


async def create_admin():
    async with SessionLocal() as db:
        state = await db.scalar(select(State).where(State.code == 'RJ'))
        if not state:
            state = State(code='RJ', name='Rajasthan')
            db.add(state)
            await db.flush()

        perm_map = {}
        for code, module, action in PERMS:
            p = await db.scalar(select(Permission).where(Permission.code == code))
            if not p:
                p = Permission(code=code, module_code=module, action=action)
                db.add(p)
                await db.flush()
            perm_map[code] = p

        role_by_code = {}
        for code, name, desc, rank, perm_codes in ROLES_DEF:
            role = await ensure_role(db, code, name, desc, rank)
            role_by_code[code] = role
            wanted = set(perm_map) if perm_codes == ['*'] else set(perm_codes)
            await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
            for pc in wanted:
                db.add(RolePermission(role_id=role.id, permission_id=perm_map[pc].id))
            await db.execute(delete(RoleScope).where(RoleScope.role_id == role.id))
            db.add(RoleScope(role_id=role.id, module_code='*', state_id=None,
                             include_subordinates=True, max_hierarchy_level=None))
        await db.flush()

        desig_by_code = {row[0]: await ensure_designation(db, *row) for row in DESIGNATIONS_DEF}

        mod_map = {}
        for code, name, cat, view_code, anchor, action_type, icon, b_text, b_color, s_order, req_sub in MODULES_DEF:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            if not m:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name = name; m.category = cat; m.view_code = view_code; m.anchor = anchor
            m.action_type = action_type; m.icon = icon; m.badge_text = b_text; m.is_active = True
            m.badge_color = b_color; m.sort_order = s_order; m.requires_direct_reports = req_sub
            await db.flush()
            mod_map[code] = m

        for d_code, mod_codes in DESIGNATION_MODULE_MAP.items():
            d_obj = desig_by_code[d_code]
            await db.execute(delete(DesignationModule).where(DesignationModule.designation_id == d_obj.id))
            for m_code in mod_codes:
                db.add(DesignationModule(designation_id=d_obj.id, module_id=mod_map[m_code].id))
        for r_code, mod_codes in ROLE_MODULE_MAP.items():
            r_obj = role_by_code[r_code]
            await db.execute(delete(RoleModule).where(RoleModule.role_id == r_obj.id))
            for m_code in mod_codes:
                db.add(RoleModule(role_id=r_obj.id, module_id=mod_map[m_code].id, can_view=True))
        await db.flush()

        await upsert_employee(
            db, employee_code='ADMIN001', username='admin', email='admin@genuspower.com',
            full_name='System Administrator', password=settings.initial_admin_password,
            designation_code=None, hierarchy_level=0, state_id=state.id,
            section='Administration', department='IT', position_id='P-ADMIN',
            role_ids=[role_by_code['ADMIN'].id], contact_no='9000000001',
        )
        await db.commit()
    await engine.dispose()
    print("Admin user ready: username 'admin', password = INITIAL_ADMIN_PASSWORD from .env")


if __name__ == '__main__':
    asyncio.run(create_admin())
