"""Fill the gaps: every active employee gets a GEN_001 (installations) target and plan for every month in the range.
A missing month gets the average of the person's last 3 earlier GEN_001 targets (a sample value, set_source DUMMY,
plan = the same value). Targets set by a manager or admin, and plans a person entered, are never touched.

    python scripts/fill_missing_plans.py --from 2025-07 --to 2027-03 [--apply]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import insert, select

from app.db.session import SessionLocal, engine
from app.management.kpi_library.datasets import month_end
from app.models.entities import KPI, Employee, KPITarget


def months(a: date, b: date):
    while a <= b:
        yield a
        a = date(a.year + (a.month == 12), a.month % 12 + 1, 1)


async def main(lo: date, hi: date, apply: bool):
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        kpi = await db.scalar(select(KPI).where(KPI.code == 'GEN_001'))
        admin = await db.scalar(select(Employee).where(Employee.username == 'admin'))
        people = (await db.scalars(select(Employee).where(Employee.is_active == True, Employee.id != admin.id))).all()
        rows = (await db.execute(select(KPITarget.employee_id, KPITarget.period_start, KPITarget.target_value)
                                 .where(KPITarget.kpi_id == kpi.id))).all()
        have: dict[str, dict[date, float]] = {}
        for eid, ps, v in rows:
            if v is not None:
                have.setdefault(eid, {})[ps] = float(v)
        new = []
        for e in people:
            mine = have.setdefault(e.id, {})
            for m in months(lo, hi):
                if m in mine:
                    continue
                earlier = [mine[k] for k in sorted(k for k in mine if k < m)][-3:]
                if not earlier:
                    continue
                v = Decimal(str(max(1, round(sum(earlier) / len(earlier)))))
                mine[m] = float(v)  # later gaps build on this one
                by = e.manager_id or admin.id
                new.append({'id': str(uuid.uuid4()), 'kpi_id': kpi.id, 'employee_id': e.id, 'period_start': m,
                            'period_end': month_end(m), 'target_value': v, 'set_by_id': by, 'set_source': 'DUMMY',
                            'set_at': now, 'remarks': 'Sample target (dummy): average of the last 3 months',
                            'plan_value': v, 'plan_source': 'DUMMY', 'plan_set_at': now,
                            'plan_remarks': 'Sample plan (dummy) until the person enters their own',
                            'created_at': now, 'updated_at': now})
        print(f'missing GEN_001 months filled: {len(new)} rows for {len({r["employee_id"] for r in new})} people')
        if apply and new:
            for i in range(0, len(new), 100):  # 15 columns x 100 rows stays under SQL Server's 2100 parameters
                await db.execute(insert(KPITarget), new[i:i + 100])
            await db.commit()
            print('saved')
    await engine.dispose()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--from', dest='lo', default='2025-07')
    p.add_argument('--to', dest='hi', default='2027-03')
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    ym = lambda s: date(int(s[:4]), int(s[5:7]), 1)
    asyncio.run(main(ym(a.lo), ym(a.hi), a.apply))
