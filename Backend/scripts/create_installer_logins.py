"""Create logins for field installers of one tender, from WFM installation data.

  python scripts/create_installer_logins.py --tender 95            # dry run, writes nothing
  python scripts/create_installer_logins.py --tender 95 --apply    # creates the logins

Username = employee code = WFM installer id. Existing rows are never changed.
New PINs (6 digits) are written only to a local CSV (scripts/installer_pins_<tender>.csv),
never printed. Hand that file to the field team lead and then delete it.
"""
import argparse
import asyncio
import csv
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select, text
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models.entities import Designation, Employee
import app.models  # noqa: F401

CODE = 'INSTALLER'


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tender', default='95')
    ap.add_argument('--project', default='TN-95')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()

    async with SessionLocal() as db:
        # most common sub-division per installer, newest non-empty name
        rows = (await db.execute(text("""
            select d.installer_id, d.subdivision_code, d.circle_code, d.division_code, count(*) n
            from wfm_install_installer_day d
            where d.tender_no = :t and d.installer_id is not null and d.installer_id <> ''
            group by d.installer_id, d.subdivision_code, d.circle_code, d.division_code
        """), {'t': a.tender})).all()
        best = {}
        for r in rows:
            iid = str(r[0]).strip()
            if iid not in best or r[4] > best[iid][3]:
                best[iid] = (r[1], r[2], r[3], r[4])
        names = {}
        nrows = (await db.execute(text("""
            select installer_id, installer_name, subdivision_name, circle_name, max(installed_at) last
            from wfm_meter_installation
            where tender_no = :t and installer_id is not null and installer_name is not null
            group by installer_id, installer_name, subdivision_name, circle_name
            order by max(installed_at)
        """), {'t': a.tender})).all()
        for r in nrows:  # later rows overwrite earlier ones -> newest wins
            names[str(r[0]).strip()] = (str(r[1]).strip(), r[2], r[3])

        existing = set((await db.scalars(select(Employee.username))).all())
        existing |= set((await db.scalars(select(Employee.employee_code))).all())
        emails = set((await db.scalars(select(Employee.email))).all())
        todo = [i for i in sorted(best) if i not in existing and f'{i}@installer.local' not in emails]
        print(f'installers in WFM: {len(best)} | already have a login: {len(best) - len(todo)} | to create: {len(todo)}')
        print(f'with a name: {sum(1 for i in todo if i in names)} | without: {sum(1 for i in todo if i not in names)}')
        if not a.apply:
            print('dry run: nothing written (add --apply)')
            await engine.dispose()
            return

        if not await db.scalar(select(Designation.id).where(Designation.code == CODE)):
            db.add(Designation(code=CODE, name='Installer', title='INSTALLER - Field Installer',
                               hierarchy_level=5, default_view='station', allowed_views='',
                               default_role_code='USER', sort_order=90, is_active=True))
            await db.flush()
            print('designation INSTALLER created')

        out = Path(__file__).resolve().parent / f'installer_pins_{a.tender}.csv'
        with out.open('w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh)
            w.writerow(['username', 'name', 'sub_division', 'pin'])
            for iid in todo:
                sd_code, circle, division, _ = best[iid]
                nm, sd_name, c_name = names.get(iid, (f'Installer {iid}', None, None))
                pin = f'{secrets.randbelow(900000) + 100000}'
                db.add(Employee(
                    employee_code=iid, username=iid, email=f'{iid}@installer.local',
                    full_name=nm[:150], password_hash=hash_password(pin),
                    designation_code=CODE, hierarchy_level=5, is_active=True,
                    project=a.project, section=(sd_name or sd_code or '')[:100] or None,
                    location=(sd_code or '')[:100] or None,
                    branch_name=(c_name or circle or '')[:100] or None,
                    last_modified_by='installer_logins_script'))
                w.writerow([iid, nm, sd_name or sd_code or '', pin])
        await db.commit()
        print(f'created {len(todo)} logins; PINs are in {out}')
    await engine.dispose()

asyncio.run(main())
