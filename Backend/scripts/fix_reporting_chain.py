"""Make the app reporting line a strict chain: CPM -> CI -> DI -> SDI, using the Location Master areas.

A CI reports to the CPM of the project, a DI to the CI of the circle their division is in, an SDI to the DI of the
division their sub-division is in. Only a person whose current manager is NOT the right level is moved, and only when
the Location Master gives a parent. The HR manager (functional_manager_code / _name) is not touched. The old
manager of every change is written to Backend/backups/reporting_chain_<time>.json so it can be put back.

    python scripts/fix_reporting_chain.py            # dry run
    python scripts/fix_reporting_chain.py --apply
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from datetime import datetime

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import Employee
from app.models.location import LocationMaster
from app.models.meter_installation import InstallAreaOwner

PARENT_ROLE = {'CI': 'CPM', 'DI': 'CI', 'SDI': 'DI'}


async def main(apply: bool):
    async with SessionLocal() as db:
        emps = {e.id: e for e in (await db.scalars(select(Employee).where(Employee.is_active == True))).all()}  # noqa: E712
        owners = (await db.scalars(select(InstallAreaOwner))).all()
        locs = (await db.scalars(select(LocationMaster).where(LocationMaster.is_active == True))).all()  # noqa: E712
        circle_of_div, div_of_sub = {}, {}
        for l in locs:
            if l.division_code:
                circle_of_div[(l.tender_no, l.division_code)] = l.circle_code
            if l.subdivision_code:
                div_of_sub[(l.tender_no, l.subdivision_code)] = l.division_code
        holder = defaultdict(list)   # (level, tender, code) -> employee ids
        mine = defaultdict(list)     # employee id -> owner rows
        for o in owners:
            if o.employee_id in emps:
                holder[(o.level, o.tender_no, o.area_code)].append(o.employee_id)
                mine[o.employee_id].append(o)

        def pick(level, t, code, role):
            for i in holder.get((level, t, code), []):
                if emps[i].designation_code == role:
                    return i
            return None

        changes = []
        for i, e in emps.items():
            role = e.designation_code
            if role not in PARENT_ROLE:
                continue
            want = PARENT_ROLE[role]
            cur = emps.get(e.manager_id)
            if cur and cur.designation_code == want:
                continue
            votes = Counter()
            for o in mine.get(i, []):
                if role == 'CI':
                    p = pick('PROJECT', o.tender_no, '', 'CPM')
                elif role == 'DI' and o.level == 'DIVISION':
                    c = circle_of_div.get((o.tender_no, o.area_code))
                    p = pick('CIRCLE', o.tender_no, c, 'CI') if c else None
                elif role == 'SDI' and o.level == 'SUBDIVISION':
                    d = div_of_sub.get((o.tender_no, o.area_code))
                    p = pick('DIVISION', o.tender_no, d, 'DI') if d else None
                else:
                    p = None
                if p:
                    votes[p] += 1
            if role == 'CI' and not votes:   # CI without a CPM area link: the CPM of their project
                for t in {o.tender_no for o in mine.get(i, [])}:
                    p = pick('PROJECT', t, '', 'CPM')
                    if p:
                        votes[p] += 1
            if votes:
                new = votes.most_common(1)[0][0]
                changes.append((e, cur, emps[new]))
        for e, old, new in changes[:15]:
            print(f'  {e.full_name} ({e.designation_code}): {old.full_name if old else "nobody"} -> {new.full_name}')
        print('Reporting lines to fix:', len(changes), dict(Counter(e.designation_code for e, _, _ in changes)))
        left = [e.full_name for e in emps.values() if e.designation_code in PARENT_ROLE
                and not (emps.get(e.manager_id) and emps[e.manager_id].designation_code == PARENT_ROLE[e.designation_code])
                and e.id not in {c[0].id for c in changes}]
        print('Still without a manager of the right level (no area link to follow):', len(left))
        if not apply:
            print('Dry run: nothing written. Use --apply.')
            return
        out = Path(__file__).resolve().parent.parent / 'backups'
        out.mkdir(exist_ok=True)
        f = out / f'reporting_chain_{datetime.now():%Y%m%d_%H%M%S}.json'
        f.write_text(json.dumps([{'employee_code': e.employee_code, 'old_manager_id': e.manager_id,
                                  'old_reporting_manager_id': e.reporting_manager_id,
                                  'old_reporting_manager_name': e.reporting_manager_name} for e, _, _ in changes], indent=1))
        for e, _, new in changes:
            e.manager_id, e.reporting_manager_id, e.reporting_manager_name = new.id, new.employee_code, new.full_name
        await db.commit()
        print('Written; backup', f)
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    asyncio.run(main(ap.parse_args().apply))
