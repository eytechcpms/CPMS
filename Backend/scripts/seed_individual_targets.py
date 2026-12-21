"""Dummy individual targets: every active employee gets a monthly target for each KPI the KPI Access Master gives
them (and each KPI they already have a calculated result for), recorded as set by their reporting manager - or by
the admin when they have no active manager (set_source DUMMY).

Values are placeholders until managers set real ones in Team targets:
  * when the person already has an actual for the month, the target is near it (a stretch of 0-25%, or 0-20% lower
    for KPIs where lower is better), so achievement looks realistic;
  * otherwise a value suited to the KPI's unit and the person's level (CPM > CI > DI > SDI).
Each person also gets a dummy plan (their own commitment) at 92-105% of the target; a plan the person entered
themself (USER) is never touched.
Targets a manager or admin has already set (MANAGER / ADMIN) are never touched. Re-running keeps existing dummy
targets unless --reset is given. The plan of every calculated result is then refreshed from the targets.

    python scripts/seed_individual_targets.py [--months 2026-09,2026-10,2026-11,2026-12] [--reset] [--dry-run]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import random
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select, insert, update

from app.db.session import SessionLocal, engine
from app.models.entities import KPITarget
from app.models.kpi_library import KpiCalcResult
from app.management.kpi_library.datasets import month_end
from app.management.targets import service as tg
from app.services.kpi_access import KpiAccess
from app.services.scorecard import achievement_pct

LOWER_IS_BETTER = ('non-comm', 'never', 'reject', 'fail', 'pending', 'loss', 'gap', 'complaint', 'delay', 'error',
                   'tat', 'outage', 'backlog', 'aging', 'ageing')
LEVEL_SCALE = {'CPM': 4000, 'PMO': 2000, 'PMG': 2000, 'CI': 1200, 'DI': 500, 'SDI': 200}


def lower_is_better(kpi) -> bool:
    n = f'{kpi.name} {kpi.polarity_type or ""}'.lower()
    return any(w in n for w in LOWER_IS_BETTER) or 'loss' in (kpi.polarity_type or '').lower()


def dummy_value(kpi, emp, actual, rnd: random.Random, month: date) -> float:
    unit = (kpi.unit or '').strip()
    name = kpi.name.lower()
    low = lower_is_better(kpi)
    ratio_like = unit.lower() == 'ratio' or any(w in name for w in ('productivity', 'run rate', 'per man', 'per day'))
    if 'day' in name and not ratio_like:  # working days: within the month
        return float(min(month_end(month).day, max(actual or 0, rnd.randint(22, 26))))
    if actual == 0:  # measured, but nothing done yet: a small target, not a level-sized one
        return round(rnd.uniform(1, 5), 1) if unit == '%' else float(rnd.randint(1, 10))
    if actual is not None and actual > 0:
        v = actual * (rnd.uniform(0.8, 1.0) if low else rnd.uniform(1.0, 1.25))
    elif unit == '%':
        v = rnd.uniform(1, 5) if low else rnd.uniform(85, 98)
    elif ratio_like:
        v = rnd.uniform(3, 6)
    elif low:
        v = rnd.randint(2, 20)
    else:
        v = LEVEL_SCALE.get(emp.designation_code or '', 60) * rnd.uniform(0.8, 1.2)
    if unit == '%':
        return round(min(v, 100.0), 1)
    if ratio_like:
        return round(v, 2)
    return float(max(1, round(v)))  # counts are whole numbers


async def main(months: list[date], reset: bool, dry: bool):
    rnd = random.Random(2026)
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        acc = await KpiAccess(db).load()
        from app.models.entities import Employee
        admin = await db.scalar(select(Employee).where(Employee.username == 'admin'))
        # Set by the reporting manager; people with no (active) manager get their target from the admin.
        setter = {e.id: (e.manager_id if e.manager_id in acc.emps and acc.emps[e.manager_id].is_active else admin.id)
                  for e in acc.emps.values()}
        people = [e for e in acc.emps.values() if e.is_active and e.id != admin.id]
        stats = {'people': len(people), 'created': 0, 'updated': 0, 'kept_manager_set': 0, 'kept_dummy': 0,
                 'results_synced': 0}
        ids = [e.id for e in people]
        for month in months:
            existing = await tg.targets_of(db, ids, month)
            actual = await tg.actuals(db, ids, month)
            new_rows = []
            with_results = {(r.employee_id, r.kpi_code) for r in (await db.scalars(
                select(KpiCalcResult).where(KpiCalcResult.period_start == month))).all()}
            for e in people:
                codes = acc.codes_for(e) | {c for (eid, c) in with_results if eid == e.id}
                for kpi in (k for k in acc.kpis.values() if k.is_active and k.code in codes):
                    t = existing.get((e.id, kpi.code))
                    if t is not None and t.set_source in ('MANAGER', 'ADMIN'):
                        stats['kept_manager_set'] += 1
                        continue
                    if t is not None and t.set_source == 'DUMMY' and not reset:
                        stats['kept_dummy'] += 1
                        continue
                    value = Decimal(str(dummy_value(kpi, e, actual.get((e.id, kpi.code)), rnd, month)))
                    by_mgr = setter[e.id] == e.manager_id
                    fields = {'target_value': value, 'set_by_id': setter[e.id], 'set_source': 'DUMMY', 'set_at': now,
                              'remarks': 'Sample target (dummy) until the ' + ('manager' if by_mgr else 'admin')
                                         + ' sets one'}
                    if t is not None:
                        if not dry:
                            await db.execute(update(KPITarget).where(KPITarget.id == t.id).values(**fields, updated_at=now))
                        stats['updated'] += 1
                    else:
                        new_rows.append({'id': str(uuid.uuid4()), 'kpi_id': kpi.id, 'employee_id': e.id,
                                         'period_start': month, 'period_end': month_end(month),
                                         'created_at': now, 'updated_at': now, **fields})
            stats['created'] += len(new_rows)
            if not dry:
                for i in range(0, len(new_rows), 150):  # 10 columns x 150 rows stays under SQL Server's 2100 params
                    await db.execute(insert(KPITarget), new_rows[i:i + 150])
                await db.commit()
                # Refresh the plan of every calculated result of the month from the individual targets.
                targets = await tg.targets_of(db, ids, month)
                kpi_by_code = {k.code: k for k in acc.kpis.values()}
                for res in (await db.scalars(select(KpiCalcResult).where(KpiCalcResult.period_start == month))).all():
                    t = targets.get((res.employee_id, res.kpi_code))
                    if not tg.is_individual(t) or res.kpi_code not in kpi_by_code:
                        continue
                    plan = float(t.target_value)
                    res.plan_value = Decimal(str(plan))
                    pct = (achievement_pct(kpi_by_code[res.kpi_code], plan, float(res.actual_value))
                           if res.actual_value is not None else None)
                    res.achievement_pct = None if pct is None else Decimal(str(round(pct, 4)))
                    stats['results_synced'] += 1
                await db.commit()
            # Dummy plans: each person's own plan near the target their manager gave (92-105% of it).
            planned = 0
            if not dry:
                kpi_by_id = acc.kpis
                for t in (await tg.targets_of(db, ids, month)).values():
                    if t.target_value is None or (t.plan_value is not None and not (reset and t.plan_source == 'DUMMY')):
                        continue
                    if t.plan_source == 'USER':
                        continue
                    kpi = kpi_by_id.get(t.kpi_id)
                    unit = (kpi.unit if kpi else '#') or '#'
                    v = float(t.target_value) * rnd.uniform(0.92, 1.05)
                    nm = (kpi.name if kpi else '').lower()
                    ratio_like = unit.lower() == 'ratio' or any(w in nm for w in ('productivity', 'run rate', 'per man', 'per day'))
                    v = round(min(v, 100.0), 1) if unit == '%' else (round(v, 2) if ratio_like else float(max(1, round(v))))
                    if kpi and 'day' in kpi.name.lower() and unit == '#':
                        v = float(min(round(v), month_end(month).day))
                    t.plan_value, t.plan_source, t.plan_set_at = Decimal(str(v)), 'DUMMY', now
                    t.plan_remarks = 'Sample plan (dummy) until the person enters their own'
                    planned += 1
                await db.commit()
            stats['plans'] = stats.get('plans', 0) + planned
            print(f'{month:%Y-%m}: {len(new_rows)} new targets, {planned} dummy plans', flush=True)
        print(stats)
    await engine.dispose()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--months', default='2026-09,2026-10,2026-11,2026-12')
    p.add_argument('--reset', action='store_true', help='replace existing dummy targets too')
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    ms = [date(int(x[:4]), int(x[5:7]), 1) for x in a.months.split(',') if x.strip()]
    asyncio.run(main(ms, a.reset, a.dry_run))
