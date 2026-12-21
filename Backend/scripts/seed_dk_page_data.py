"""Set up the DK page data store. Safe to run again.

  * creates the dk_page_data table (the database is not Alembic-stamped)
  * adds the dk_data:manage permission (ADMIN, FUNCTIONAL_ADMIN) and the Setup > Page data menu entry
    (admins; and managers - people with direct reports - who may upload the field pages of a project they lead)
  * loads every sample answer in Frontend/dk-reference into the table as source SAMPLE (all projects), replacing
    earlier samples; uploads (source UPLOAD) are never touched

    python scripts/seed_dk_page_data.py [--reference ../Frontend/dk-reference]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, insert, select

from app.db.session import SessionLocal, engine
from app.models.dk_data import DkPageData
from app.models.entities import ModuleMaster, Permission, Role, RoleModule, RolePermission

ADMIN_ROLES = ('ADMIN', 'FUNCTIONAL_ADMIN')
MANAGER_ROLES = ('USER',)  # the menu then shows only to people with direct reports (requires_direct_reports)


async def main(ref: Path):
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: DkPageData.metadata.create_all(c, tables=[DkPageData.__table__]))
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        perm = await db.scalar(select(Permission).where(Permission.code == 'dk_data:manage'))
        if not perm:
            perm = Permission(code='dk_data:manage', module_code='DK_DATA', action='manage',
                              description='Upload and replace the data of any DK page, for any project')
            db.add(perm)
        m = await db.scalar(select(ModuleMaster).where(ModuleMaster.code == 'page_data'))
        if not m:
            m = ModuleMaster(code='page_data')
            db.add(m)
        m.name, m.category, m.view_code, m.anchor, m.action_type = 'Page data', 'ADMINISTRATION', 'page_data', None, None
        m.icon, m.badge_text, m.badge_color, m.sort_order = 'Upload', 'Data', 'bg-amber-500/20 text-amber-300', 912
        m.requires_direct_reports, m.is_active = True, True  # admins see it anyway (FULL_ROLES)
        await db.flush()
        given = []
        for rc in ADMIN_ROLES + MANAGER_ROLES:
            role = await db.scalar(select(Role).where(Role.code == rc))
            if not role:
                continue
            if rc in ADMIN_ROLES and not await db.get(RolePermission, {'role_id': role.id, 'permission_id': perm.id}):
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))
                given.append(f'{rc}:dk_data:manage')
            if not await db.scalar(select(RoleModule.module_id).where(RoleModule.role_id == role.id, RoleModule.module_id == m.id)):
                db.add(RoleModule(role_id=role.id, module_id=m.id, can_view=True))
                given.append(f'{rc}:menu')
        await db.commit()

        files = sorted(f for f in ref.rglob('*.json'))
        rows = []
        for f in files:
            name = f.relative_to(ref).with_suffix('').as_posix().lower()
            text = json.dumps(json.loads(f.read_text(encoding='utf-8')), ensure_ascii=False, separators=(',', ':'))
            rows.append({'id': str(uuid.uuid4()), 'name': name, 'tender_no': None, 'source': 'SAMPLE', 'payload': text,
                         'size_bytes': len(text.encode('utf-8')), 'uploaded_by': 'Sample (Genus_dk export)',
                         'notes': 'Sample data until real data is uploaded', 'created_at': now, 'updated_at': now})
        await db.execute(delete(DkPageData).where(DkPageData.source == 'SAMPLE'))
        for i in range(0, len(rows), 100):  # 11 columns x 100 rows stays under SQL Server's 2100 parameters
            await db.execute(insert(DkPageData), rows[i:i + 100])
        await db.commit()
    await engine.dispose()
    print('access given:', ', '.join(given) or 'already had it')
    print(f'samples loaded: {len(rows)} page answers, {sum(r["size_bytes"] for r in rows):,} bytes')


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('--reference', default=str(Path(__file__).resolve().parents[2] / 'Frontend' / 'dk-reference'))
    asyncio.run(main(Path(a.parse_args().reference)))
