"""Simulate who works at which location: give every Location Master area that has no in-charge to a CI / DI / SDI
of the same project, spreading the work evenly. Rows are written to install_area_owner with source 'SIMULATED' so they
are easy to tell from real (AUTO / MANUAL) links; the real ones are never changed.

    python scripts/simulate_area_owners.py            # dry run
    python scripts/simulate_area_owners.py --apply    # write
    python scripts/simulate_area_owners.py --clear    # remove all simulated links
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import re
from collections import defaultdict

from sqlalchemy import delete, select

from app.db.session import SessionLocal, engine
from app.models.entities import Employee
from app.models.location import LocationMaster
from app.models.meter_installation import InstallAreaOwner

ACTOR = 'simulation'
LEVEL_OF = {'CI': 'CIRCLE', 'DI': 'DIVISION', 'SDI': 'SUBDIVISION'}


def tender_of(project: str | None) -> str | None:
    m = re.search(r'-(\d+)\)?\s*$', project or '')
    return m.group(1) if m else None


async def main(apply: bool, clear: bool):
    async with SessionLocal() as db:
        if clear:
            r = await db.execute(delete(InstallAreaOwner).where(InstallAreaOwner.source == 'SIMULATED'))
            await db.commit()
            print('Removed simulated links:', r.rowcount)
            return
        await db.execute(delete(InstallAreaOwner).where(InstallAreaOwner.source == 'SIMULATED'))  # rebuild from scratch
        locs = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all()  # noqa: E712
        owners = (await db.scalars(select(InstallAreaOwner))).all()
        emps = {e.id: e for e in (await db.scalars(select(Employee).where(Employee.is_active == True))).all()}  # noqa: E712

        taken = defaultdict(set)      # (level, tender, code) -> employee ids
        load = defaultdict(int)       # employee id -> areas held
        tender_people = defaultdict(lambda: defaultdict(set))   # tender -> desig -> employee ids
        for o in owners:
            if o.employee_id in emps and o.level in LEVEL_OF.values():
                taken[(o.level, o.tender_no, o.area_code)].add(o.employee_id)
                load[o.employee_id] += 1
                d = emps[o.employee_id].designation_code
                if LEVEL_OF.get(d) == o.level:
                    tender_people[o.tender_no][d].add(o.employee_id)
        for e in emps.values():
            t = tender_of(e.project)
            if t and e.designation_code in LEVEL_OF:
                tender_people[t][e.designation_code].add(e.id)

        # areas per tender with their parents
        areas = defaultdict(lambda: {'CIRCLE': {}, 'DIVISION': {}, 'SUBDIVISION': {}})
        for l in locs:
            a = areas[l.tender_no]
            if l.circle_code:
                a['CIRCLE'][l.circle_code] = (l.circle_name, None)
            if l.division_code:
                a['DIVISION'][l.division_code] = (l.division_name, l.circle_code)
            if l.subdivision_code:
                a['SUBDIVISION'][l.subdivision_code] = (l.subdivision_name, l.division_code)

        new, short = [], defaultdict(int)
        div_owner = {}   # (tender, division code) -> DI id (real or simulated)
        for t, a in areas.items():
            for code in a['DIVISION']:
                for e in taken.get(('DIVISION', t, code), ()):
                    div_owner[(t, code)] = e
        for level, desig in (('CIRCLE', 'CI'), ('DIVISION', 'DI'), ('SUBDIVISION', 'SDI')):
            for t in sorted(areas):
                pool = sorted(tender_people[t][desig], key=lambda i: emps[i].full_name or '')
                for code, (name, parent) in sorted(areas[t][level].items()):
                    if taken.get((level, t, code)):
                        continue
                    if not pool:
                        short[(t, desig)] += 1
                        continue
                    if level == 'SUBDIVISION':   # prefer an SDI who already reports to this division's DI
                        di = div_owner.get((t, parent))
                        mine = [i for i in pool if di and emps[i].manager_id == di]
                        cand = mine or pool
                    else:
                        cand = pool
                    pick = min(cand, key=lambda i: (load[i], emps[i].full_name or ''))
                    load[pick] += 1
                    taken[(level, t, code)].add(pick)
                    if level == 'DIVISION':
                        div_owner[(t, code)] = pick
                    new.append((pick, level, t, code, name))
        by = defaultdict(int)
        for pick, level, t, code, name in new:
            by[(level, t)] += 1
        print('Simulated links to add:', len(new))
        for (level, t), n in sorted(by.items(), key=lambda x: (x[0][1], x[0][0])):
            print(f'  TN-{t:<4} {level:<12} {n}')
        if short:
            print('No person to assign (no CI/DI/SDI for the project):', dict(short))
        print('People newly linked:', len({n[0] for n in new}))
        if not apply:
            await db.rollback()
            print('Dry run: nothing written. Use --apply.')
            return
        for pick, level, t, code, name in new:
            db.add(InstallAreaOwner(employee_id=pick, level=level, tender_no=t, area_code=code,
                                    area_name=(name or '')[:150] or None, source='SIMULATED', updated_by=ACTOR))
        await db.commit()
        print('Written.')
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--clear', action='store_true')
    a = ap.parse_args()
    asyncio.run(main(a.apply, a.clear))

