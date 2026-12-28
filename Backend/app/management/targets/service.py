"""Individual KPI targets and plans, per person, KPI and month:
  Target       given by the person's reporting manager (Team targets)          -> kpi_target.target_value
  Plan         entered by the person themself against that target (My plan)  -> kpi_target.plan_value
  Achievement  the actual (e.g. meter installations completed, from WFM)      -> results / kpi_achievement
Achievement % is the actual against the manager's target; the actual against the person's own plan is shown too.

Targets: each person's monthly target for each KPI they own, set by their reporting manager.

A target lives in kpi_target (one row per KPI, person and month). set_by_id / set_source say who gave it:
  MANAGER  the person's reporting manager (Employee.manager_id) set it from Team targets
  ADMIN    an admin / leadership user set it
  DUMMY    a placeholder written by scripts/seed_individual_targets.py until managers set real ones
A row with set_by_id NULL is a calculated plan (KPI Library engine), not an individual target.

The individual target is the person's plan everywhere: it is copied into kl_calc_result.plan_value (with the
achievement %) whenever it is set, and the KPI engine / WFM installation calculation keep it instead of overwriting
it with their own plan when they recalculate.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import KPI, KPITarget, KPIAchievement, Employee
from app.models.kpi_library import KpiCalcResult
from app.management.kpi_library.datasets import month_end
from app.services.scorecard import achievement_pct
from app.services.installed import KPI_MI, installed_of

SOURCES = ('MANAGER', 'ADMIN', 'DUMMY')


def dec(v):
    return None if v is None else Decimal(str(v))


def fl(v):
    return None if v is None else float(v)


def is_individual(t: KPITarget | None) -> bool:
    return bool(t and t.set_by_id and t.target_value is not None)


async def get_target(db: AsyncSession, kpi_id: str, emp_id: str, month: date) -> KPITarget | None:
    return await db.scalar(select(KPITarget).where(KPITarget.kpi_id == kpi_id, KPITarget.employee_id == emp_id,
                                                   KPITarget.period_start == month,
                                                   KPITarget.period_end == month_end(month)))


async def individual_plan(db: AsyncSession, kpi_id: str, emp_id: str, month: date) -> float | None:
    """The person's individual target for the month, or None when nobody has set one."""
    t = await get_target(db, kpi_id, emp_id, month)
    return fl(t.target_value) if is_individual(t) else None


async def sync_result(db: AsyncSession, kpi: KPI, emp_id: str, month: date, plan) -> None:
    """Copy the target into the calculated result (plan and achievement %) so every screen shows the same plan."""
    res = await db.scalar(select(KpiCalcResult).where(KpiCalcResult.kpi_code == kpi.code,
                                                      KpiCalcResult.employee_id == emp_id,
                                                      KpiCalcResult.period_start == month))
    if not res:
        return
    res.plan_value = dec(plan)
    pct = achievement_pct(kpi, plan, fl(res.actual_value)) if plan is not None and res.actual_value is not None else None
    res.achievement_pct = None if pct is None else Decimal(str(round(pct, 4)))


async def set_target(db: AsyncSession, kpi: KPI, emp_id: str, month: date, value, setter_id: str | None,
                     source: str, remarks: str | None = None) -> KPITarget | None:
    """Create, change or (value None) remove one person's target for a month. Does not commit."""
    t = await get_target(db, kpi.id, emp_id, month)
    if value is None:
        if t:
            t.target_value, t.set_by_id, t.set_source, t.set_at, t.remarks = None, None, None, None, None
            if t.plan_value is None and not await db.scalar(
                    select(KPIAchievement.id).where(KPIAchievement.target_id == t.id).limit(1)):
                await db.delete(t)
                t = None
        await sync_result(db, kpi, emp_id, month, None)
        return t
    if not t:
        t = KPITarget(kpi_id=kpi.id, employee_id=emp_id, period_start=month, period_end=month_end(month))
        db.add(t)
    t.target_value = dec(value)
    t.set_by_id, t.set_source, t.set_at = setter_id, source, datetime.now(timezone.utc)
    t.remarks = (remarks or '')[:500] or None
    await sync_result(db, kpi, emp_id, month, value)
    return t


async def set_plan(db: AsyncSession, kpi: KPI, emp_id: str, month: date, value, source: str = 'USER',
                   remarks: str | None = None) -> KPITarget | None:
    """The person's own plan for the month (their commitment against the manager's target). Does not commit."""
    t = await get_target(db, kpi.id, emp_id, month)
    if value is None:
        if t:
            t.plan_value, t.plan_source, t.plan_set_at, t.plan_remarks = None, None, None, None
            if t.target_value is None and not await db.scalar(
                    select(KPIAchievement.id).where(KPIAchievement.target_id == t.id).limit(1)):
                await db.delete(t)
                t = None
        return t
    if not t:
        t = KPITarget(kpi_id=kpi.id, employee_id=emp_id, period_start=month, period_end=month_end(month))
        db.add(t)
    t.plan_value, t.plan_source, t.plan_set_at = dec(value), source, datetime.now(timezone.utc)
    t.plan_remarks = (remarks or '')[:500] or None
    return t


async def actuals(db: AsyncSession, emp_ids: list[str], month: date) -> dict[tuple[str, str], float]:
    """{(employee_id, kpi_code): actual} for the month: the calculated result, else the recorded achievements.
    GEN_001 is the installed count (every WFM row), not only the valid ones."""
    out: dict[tuple[str, str], float] = {}
    if not emp_ids:
        return out
    for i in range(0, len(emp_ids), 900):
        part = emp_ids[i:i + 900]
        q = (select(KPITarget.employee_id, KPI.code, func.sum(KPIAchievement.actual_value))
             .join(KPI, KPI.id == KPITarget.kpi_id).join(KPIAchievement, KPIAchievement.target_id == KPITarget.id)
             .where(KPITarget.employee_id.in_(part), KPITarget.period_start == month)
             .group_by(KPITarget.employee_id, KPI.code)
             .with_hint(KPIAchievement, 'WITH (NOLOCK)', 'mssql').with_hint(KPITarget, 'WITH (NOLOCK)', 'mssql'))
        for e, c, v in (await db.execute(q)).all():
            out[(e, c)] = fl(v)
        q = select(KpiCalcResult.employee_id, KpiCalcResult.kpi_code, KpiCalcResult.actual_value).where(
            KpiCalcResult.employee_id.in_(part), KpiCalcResult.period_start == month, KpiCalcResult.status == 'OK'
        ).with_hint(KpiCalcResult, 'WITH (NOLOCK)', 'mssql')
        for e, c, v in (await db.execute(q)).all():
            out[(e, c)] = fl(v)
    for (e, _), n in (await installed_of(db, emp_ids, month)).items():
        out[(e, KPI_MI)] = n
    return out


async def targets_of(db: AsyncSession, emp_ids: list[str], month: date) -> dict[tuple[str, str], KPITarget]:
    out = {}
    for i in range(0, len(emp_ids), 900):
        q = (select(KPITarget, KPI.code).join(KPI, KPI.id == KPITarget.kpi_id)
             .where(KPITarget.employee_id.in_(emp_ids[i:i + 900]), KPITarget.period_start == month))
        for t, code in (await db.execute(q)).all():
            out[(t.employee_id, code)] = t
    return out


def row(kpi: KPI, t: KPITarget | None, actual, names: dict[str, str]) -> dict:
    target = fl(t.target_value) if is_individual(t) else None
    plan = fl(t.plan_value) if t is not None else None
    pct = achievement_pct(kpi, target, actual) if target is not None and actual is not None else None
    ppct = achievement_pct(kpi, plan, actual) if plan is not None and actual is not None else None
    return {'kpi_code': kpi.code, 'kpi_name': kpi.name, 'unit': kpi.unit, 'polarity': kpi.polarity_type,
            'parent_code': kpi.parent_code,
            'target': target, 'plan': plan, 'actual': actual,
            'achievement': None if pct is None else round(pct, 1),          # actual against the manager's target
            'plan_achievement': None if ppct is None else round(ppct, 1),   # actual against the person's own plan
            'plan_source': t.plan_source if plan is not None else None,
            'plan_set_at': t.plan_set_at if plan is not None else None,
            'plan_remarks': t.plan_remarks if plan is not None else None,
            'set_by': names.get(t.set_by_id) if is_individual(t) else None,
            'set_source': t.set_source if is_individual(t) else None,
            'set_at': t.set_at if is_individual(t) else None, 'remarks': t.remarks if is_individual(t) else None}


def employee_brief(e: Employee) -> dict:
    return {'id': e.id, 'name': e.full_name, 'employee_code': e.employee_code, 'designation': e.designation_code,
            'project': e.project}
