"""Add the Approvals module: creates approval_request / approval_event and the Approvals menu entry, and gives it to
every role that already has Check-in (everyone who raises or decides requests). Safe to run again.

    python scripts/add_approvals.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.approval import ApprovalEvent, ApprovalRequest
from app.models.entities import ModuleMaster, RoleModule


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: ApprovalRequest.metadata.create_all(
            c, tables=[ApprovalRequest.__table__, ApprovalEvent.__table__]))
    async with SessionLocal() as db:
        src = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'check_in'))
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'approvals'))
        if not m:
            m = ModuleMaster(code='approvals')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Approvals', 'WORKSPACE', 'approvals', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'UserCheck', 'Approve', 'bg-orange-500/20 text-orange-300', 9
        m.requires_direct_reports, m.is_active = False, True
        await db.flush()
        n = 0
        if src:
            for r in (await db.scalars(select(RoleModule).where(RoleModule.module_id == src.id))).all():
                if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == r.role_id,
                                                                         RoleModule.module_id == m.id)):
                    db.add(RoleModule(role_id=r.role_id, module_id=m.id, can_view=r.can_view))
                    n += 1
        await db.commit()
        print('Approvals ready; given to', n, 'roles')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
