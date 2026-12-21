"""Add the DK dashboard modules (Genus_dk pages) to the module master and grant them to the access roles.

Touches nothing else: no employees, KPIs or other modules. A module that already exists keeps the role
grants it has, so a choice made later in Module Access Master is not undone by running this again.

Run from the Backend folder:

    python scripts/add_dk_modules.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import ModuleMaster, Role, RoleModule
from seed import DK_MODULES, MODULES_DEF, ROLE_MODULE_MAP

DK_CODES = {m[0] for m in DK_MODULES}


async def main():
    async with SessionLocal() as db:
        created = []
        mods = {}
        for code, name, cat, view_code, anchor, action_type, icon, b_text, b_color, s_order, req_sub in MODULES_DEF:
            if code not in DK_CODES:
                continue
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            if not m:
                m = ModuleMaster(code=code)
                db.add(m)
                created.append(code)
            m.name = name; m.category = cat; m.view_code = view_code; m.anchor = anchor
            m.action_type = action_type; m.icon = icon; m.badge_text = b_text; m.badge_color = b_color
            m.sort_order = s_order; m.requires_direct_reports = req_sub; m.is_active = True
            await db.flush()
            mods[code] = m

        granted = 0
        roles = {r.code: r for r in (await db.scalars(select(Role))).all()}
        for r_code, codes in ROLE_MODULE_MAP.items():
            role = roles.get(r_code)
            if not role:
                continue
            for code in codes:
                if code not in created:  # existing module: leave its grants as the admin set them
                    continue
                exists = await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == role.id, RoleModule.module_id == mods[code].id))
                if not exists:
                    db.add(RoleModule(role_id=role.id, module_id=mods[code].id, can_view=True))
                    granted += 1
        await db.commit()
        print(f'DK modules: {len(mods)} in the module master ({len(created)} new), {granted} role grants added.')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
