"""Sample installation plans (KPI GEN_001, valid meter installations), built from the ground up.

  1. Sub-division plan for a month = the sub-division's install rate in the month before (valid installs per
     working day, Monday to Saturday) x the month's working days x 1.10 (a 10% stretch), rounded
     (to 10 from 100 up). A sub-division's first month uses its own rate; months after the last data use the
     average rate of the last three months that have figures.
  2. A person's plan = the sum of the plans of the sub-divisions inside the areas they own in install_area_owner
     (SDI: their sub-division, DI: division, CI: circle, CPM: project, EH: all their projects). So every level is
     exactly the total of the level below it, and lines up with the actuals the Today page reads from the same areas.

Written as individual targets (kpi_target.target_value) with set_source DUMMY, set by the person's reporting
manager (or the admin when they have none), and copied into the calculated results (plan and achievement %).
Targets a manager or admin set (MANAGER / ADMIN) are never touched. Dry run unless --apply.

    python scripts/seed_install_plans.py [--from 2025-07] [--to 2027-03] [--stretch 1.10] [--apply]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.db.session import SessionLocal, engine
from app.models.entities import KPI, KPITarget, Employee
from app.models.kpi_library import KpiCalcResult
from app.models.meter_installation import InstallAreaOwner, MeterInstallInstallerDay as D
from app.management.kpi_library.datasets import month_start, month_end
from app.management.installations.today import wdays
from app.services.scorecard import achievement_pct

KPI_MI = 'GEN_001'


def months_between(a: date, b: date):
    m = month_start(a)
    while m <= b:
        yield m
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)


def prev_month(m: date) -> date:
    return date(m.year - (m.month == 1), (m.month - 2) % 12 + 1, 1)


def covers(owner: InstallAreaOwner, key) -> bool:
    tender, circle, division, subdiv = key
    if owner.tender_no != tender:
        return False
    return {'PROJECT': True, 'CIRCLE': circle == owner.area_code, 'DIVISION': division == owner.area_code,
            'SUBDIVISION': subdiv == owner.area_code}.get(owner.level, False)


async def main(first: date, last: date, stretch: float, apply: bool):
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        kpi = await db.scalar(select(KPI).where(KPI.code == KPI_MI))
        admin = await db.scalar(select(Employee).where(Employee.username == 'admin'))
        emps = {e.id: e for e in (await db.scalars(select(Employee))).all()}
        owners = defaultdict(list)
        for o in (await db.scalars(select(InstallAreaOwner))).all():
            if o.employee_id in emps and emps[o.employee_id].is_active:
                owners[o.employee_id].append(o)

        # Valid installs per sub-division and month, and the last day with data overall.
        y, mo = func.year(D.work_date), func.month(D.work_date)
        rows = (await db.execute(select(D.tender_no, D.circle_code, D.division_code, D.subdivision_code, y, mo,
                                        func.sum(D.valid_mi)).group_by(D.tender_no, D.circle_code, D.division_code,
                                                                       D.subdivision_code, y, mo))).all()
        last_day = await db.scalar(select(func.max(D.work_date)))
        actual = defaultdict(dict)  # key -> {month: installs}
        for t, c, dv, sd, yy, mm, n in rows:
            actual[(t, c, dv, sd)][date(int(yy), int(mm), 1)] = int(n or 0)

        def rate(key, m: date):
            n = actual[key].get(m)
            if n is None:
                return None
            days = wdays(m, min(month_end(m), last_day))
            return n / days if days else None

        last_m = month_start(last_day)
        recent = [last_m, prev_month(last_m), prev_month(prev_month(last_m))]

        def subdiv_plan(key, m: date) -> int:
            if m > last_m:  # after the data: the average rate of the last three months that have figures
                rs = [r for r in (rate(key, x) for x in recent) if r is not None]
                base = sum(rs) / len(rs) if rs else None
            else:
                base = rate(key, prev_month(m))
                if base is None:
                    base = rate(key, m)  # first month of the sub-division
            if not base:
                return 0
            v = base * wdays(m, month_end(m)) * stretch
            return max(1, int(round(v))) if v < 100 else int(round(v / 10.0)) * 10

        stats = defaultdict(int)
        for m in months_between(first, last):
            sub = {k: subdiv_plan(k, m) for k in actual}
            plans = {}
            for eid, own in owners.items():
                keys = {k for k in sub if sub[k] and any(covers(o, k) for o in own)}
                total = sum(sub[k] for k in keys)
                if total:
                    plans[eid] = total
            existing = {t.employee_id: t for t in (await db.scalars(select(KPITarget).where(
                KPITarget.kpi_id == kpi.id, KPITarget.period_start == m, KPITarget.period_end == month_end(m)))).all()}
            results = {r.employee_id: r for r in (await db.scalars(select(KpiCalcResult).where(
                KpiCalcResult.kpi_code == KPI_MI, KpiCalcResult.period_start == m))).all()}
            for eid, value in plans.items():
                t = existing.get(eid)
                if t is not None and t.set_source in ('MANAGER', 'ADMIN'):
                    stats['kept_manager_set'] += 1
                    continue
                e = emps[eid]
                mgr = emps.get(e.manager_id)
                setter = mgr.id if mgr and mgr.is_active else admin.id
                if apply:
                    if t is None:
                        t = KPITarget(kpi_id=kpi.id, employee_id=eid, period_start=m, period_end=month_end(m))
                        db.add(t)
                        stats['created'] += 1
                    else:
                        stats['updated'] += 1
                    t.target_value = Decimal(value)
                    t.set_by_id, t.set_source, t.set_at = setter, 'DUMMY', now
                    t.remarks = ('Sample plan: the total of the sub-division plans in your areas (previous month\'s '
                                 f'rate x working days x {stretch:.2f}), until your manager sets one')
                    r = results.get(eid)
                    if r is not None:
                        r.plan_value = Decimal(value)
                        pct = achievement_pct(kpi, float(value), float(r.actual_value)) if r.actual_value is not None else None
                        r.achievement_pct = None if pct is None else Decimal(str(round(pct, 4)))
                        stats['results_synced'] += 1
                stats['plans'] += 1
            if apply:
                await db.commit()
            by_level = defaultdict(int)
            for eid, v in plans.items():
                by_level[emps[eid].designation_code or '?'] += 1
            print(f'{m:%Y-%m}: {len(plans)} people with a plan {dict(by_level)}; sub-division total '
                  f'{sum(sub.values()):,}', flush=True)

        # Check one month: each level is the sum of the level below it.
        m = month_start(last_day)
        sub = {k: subdiv_plan(k, m) for k in actual}
        def plan_of(own):
            return sum(sub[k] for k in sub if sub[k] and any(covers(o, k) for o in own))
        for eid, own in sorted(owners.items(), key=lambda x: emps[x[0]].employee_code or ''):
            e = emps[eid]
            if e.designation_code != 'CPM':
                continue
            tenders = {o.tender_no for o in own}
            cis = [x for x, ow in owners.items() if emps[x].designation_code == 'CI' and ow and
                   all(o.tender_no in tenders for o in ow)]
            print(f'  {m:%b %Y} {e.employee_code} {e.full_name}: plan {plan_of(own):,} | its CIs together '
                  f'{sum(plan_of(owners[c]) for c in cis):,} ({len(cis)} CIs)')
        print(dict(stats), '(dry run, nothing written)' if not apply else '')
    await engine.dispose()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--from', dest='first', default='2025-07')
    p.add_argument('--to', dest='last', default='2027-03')
    p.add_argument('--stretch', type=float, default=1.10)
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    ym = lambda s: date(int(s[:4]), int(s[5:7]), 1)
    asyncio.run(main(ym(a.first), ym(a.last), a.stretch, a.apply))
