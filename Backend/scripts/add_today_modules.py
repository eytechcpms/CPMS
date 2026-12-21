"""Add Questions (Today and actions) to the module master; switch off the retired Job card and Coach modules and
drop the retired dk_question table when it is empty. Safe to run again. (Questions holds the Action Tracker: Tasks
and Action Taken Report, shown to roles that have the action_tracker module.)

Each module is given to the roles that already open Hindrances (dk_hindrances); change it per role in
Setup > Module Access Master. The server SQL for the same change is Backend/sql/today_and_actions_2026-12-12.sql.

    python scripts/add_today_modules.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select, text

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import ModuleMaster, RoleModule

LIKE = 'dk_hindrances'
MODULES = [('dk_questions', 'Questions', 322)]
RETIRED = ['dk_jobcard', 'dk_coach']  # removed pages: switched off (is_active = 0), role grants kept for history


async def main():
    async with engine.begin() as conn:
        # employee questions were removed: drop their table, but only when it holds nothing
        if await conn.scalar(text("SELECT OBJECT_ID('dbo.dk_question', 'U')")):
            rows = await conn.scalar(text('SELECT COUNT(*) FROM dbo.dk_question'))
            if rows:
                print(f'dk_question kept: it holds {rows} row(s).')
            else:
                await conn.execute(text('DROP TABLE dbo.dk_question'))
                print('Dropped the empty table dk_question.')
    async with SessionLocal() as db:
        like = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == LIKE))
        roles = (await db.scalars(select(RoleModule.role_id).where(RoleModule.module_id == like.id, RoleModule.can_view == True))).all() if like else []  # noqa: E712
        for code, name, order in MODULES:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            created = m is None
            if created:
                m = ModuleMaster(code=code)
                db.add(m)
            m.name, m.category, m.view_code, m.anchor, m.action_type = name, 'DK ACTIONS', code, None, None
            m.icon, m.badge_text, m.badge_color, m.sort_order = 'LayoutDashboard', 'DK', 'bg-orange-500/20 text-orange-300', order
            m.requires_direct_reports, m.is_active = False, True
            await db.flush()
            given = 0
            if created:  # an existing module keeps the roles an administrator set
                for rid in roles:
                    if not await db.get(RoleModule, {'role_id': rid, 'module_id': m.id}):
                        db.add(RoleModule(role_id=rid, module_id=m.id, can_view=True))
                        given += 1
            print(f"{'Created' if created else 'Updated'} module {code}; given to {given} role(s) (same as {LIKE}).")
        for code in RETIRED:
            m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == code))
            if m is not None and m.is_active:
                m.is_active = False
                print(f'Switched off module {code}.')
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
