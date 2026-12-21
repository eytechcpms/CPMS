"""Push the GEN_001 targets down the line (Plan and target setting), for now: each CPM's target to their CIs, each CI's to their DIs, each DI's to their SDIs. Safe to run again.

For every active CPM and each month from FROM_MONTH to TO_MONTH where the CPM has a meter-installation target, the
target is split among the CIs that report to the CPM, in proportion to each CI's uploaded installation plan for the
month (equally when none has one); the shares are whole numbers that add up to the CPM's target. A CI that already has
a target a manager gave (set_source MANAGER) is left as it is, so a split made by hand is never overwritten; a sample\n(DUMMY) or admin figure is replaced.

    python scripts/push_ci_targets.py            # FROM_MONTH = 2026-11 .. 2027-03
    python scripts/push_ci_targets.py --dry-run
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
import app.models  # noqa: F401
from app.models.entities import Employee, KPI, KPITarget
from app.management.targets import service as tg
from app.management.targets.split import split

FROM_MONTH, TO_MONTH = date(2026, 11, 1), date(2027, 3, 1)


def months():
    y, m = FROM_MONTH.year, FROM_MONTH.month
    while date(y, m, 1) <= TO_MONTH:
        yield date(y, m, 1)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


async def main(dry: bool):
    async with SessionLocal() as db:
        kpi = await db.scalar(select(KPI).where(KPI.code == 'GEN_001'))
        cpms = [e for lv in ('CPM', 'CI', 'DI') for e in (await db.scalars(select(Employee).where(Employee.designation_code == lv, Employee.is_active == True))).all()]  # noqa: E712   # CPM -> CIs, then CI -> DIs, then DI -> SDIs
        pushed = 0
        for cpm in cpms:
            cis = (await db.scalars(select(Employee).where(Employee.manager_id == cpm.id, Employee.designation_code == {'CPM': 'CI', 'CI': 'DI', 'DI': 'SDI'}[cpm.designation_code],
                                                            Employee.is_active == True).order_by(Employee.full_name))).all()  # noqa: E712
            if not cis:
                continue
            for m in months():
                top = await tg.get_target(db, kpi.id, cpm.id, m)
                if not top or top.target_value is None or top.target_value <= 0:
                    continue
                rows = {c.id: await tg.get_target(db, kpi.id, c.id, m) for c in cis}
                shares = [float(r.plan_value) if r and r.plan_value is not None and r.plan_source == 'UPLOAD' else None for r in rows.values()]
                if any(x is None for x in shares) or not any(shares):
                    shares = [None] * len(shares)   # a share only when every CI has an uploaded plan, else equal
                parts = split(float(top.target_value), shares)
                done = 0
                for c, v in zip(cis, parts):
                    t = rows[c.id]
                    if t is not None and t.target_value is not None and t.set_source == 'MANAGER':   # one a manager gave is kept; a placeholder / admin figure is replaced
                        continue
                    if not dry:
                        await tg.set_target(db, kpi, c.id, m, v, cpm.id, 'MANAGER', f"Share of {cpm.full_name}'s target of {int(top.target_value):,} for {m:%B %Y}")
                    done += 1
                pushed += done
                print(f'{cpm.full_name} {m:%Y-%m}: target {int(top.target_value):,} -> {len(cis)} CI(s) {parts}; set {done}')
        if not dry:
            await db.commit()
        print(f'{"Would set" if dry else "Set"} {pushed} target(s).')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main('--dry-run' in sys.argv))


