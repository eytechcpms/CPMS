"""Add Plan and target setting (DK place "Plan and target setting") to the module master. Safe to run again.

The module goes to the roles CPM, CI and DI (created by hide_for_cpm.py), which give a target to the people under them; an administrator changes who
has it in Setup > Module Access Master. Run scripts/hide_for_cpm.py first. The server SQL is sql/plan_target_setting_2026-12-12.sql.

    python scripts/add_plan_setting_module.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import ModuleMaster, Role, RoleModule

CODE, NAME, ORDER = 'dk_plan_setting', 'Plan and target setting', 320


async def main():
    async with SessionLocal() as db:
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == CODE))
        created = m is None
        if created:
            m = ModuleMaster(code=CODE)
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = NAME, 'DK PLAN', CODE, None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'Crosshair', 'DK', 'bg-orange-500/20 text-orange-300', ORDER
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        given = []
        # the roles that give a target to the people under them: CPM (to CIs), CI (to DIs), DI (to SDIs). A role is given the
        # module once (when it has none yet for it); an administrator's later change in Module Access Master is kept.
        has_any = await db.scalar(select(RoleModule.role_id).where(RoleModule.module_id == m.id).limit(1)) is not None
        for rcode in ('EH', 'CPM', 'CI', 'DI'):   # EH = SH, who shares the target among the CPMs
            role = await db.scalar(select(Role).where(Role.code == rcode))
            if role and not await db.get(RoleModule, {'role_id': role.id, 'module_id': m.id}) and (created or not has_any or rcode not in ('CPM',)):
                db.add(RoleModule(role_id=role.id, module_id=m.id, can_view=True))
                given.append(rcode)
        print(f"{'Created' if created else 'Updated'} module {CODE}; given to: {', '.join(given) or 'no new role'}.")
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())


