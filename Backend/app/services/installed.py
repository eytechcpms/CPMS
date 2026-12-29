"""Installed meters behind the GEN_001 (Meter Installation) results.

Every page shows Installed = every WFM row of the month, valid or not (as the Overview's Installed), not only the valid
("good") ones. The KPI engine stores the valid count as GEN_001's actual and the installed count beside it, in the same
row's operands (meters_in_wfm); the pages read the installed count through here, so the stored results stay as calculated.
"""
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kpi_library import KpiCalcResult

KPI_MI = 'GEN_001'


async def installed_of(db: AsyncSession, emp_ids, month=None) -> dict[tuple, float]:
    """{(employee id, month start): installed meters} of the calculated GEN_001 results (one month, else every month)."""
    out, ids = {}, list(emp_ids)
    for i in range(0, len(ids), 900):
        q = select(KpiCalcResult.employee_id, KpiCalcResult.period_start, KpiCalcResult.operand_values).where(
            KpiCalcResult.kpi_code == KPI_MI, KpiCalcResult.status == 'OK', KpiCalcResult.employee_id.in_(ids[i:i + 900]))
        if month is not None:
            q = q.where(KpiCalcResult.period_start == month)
        for eid, m, ops in (await db.execute(q.with_hint(KpiCalcResult, 'WITH (NOLOCK)', 'mssql'))).all():
            n = json.loads(ops or '{}').get('meters_in_wfm')
            if n is not None:
                out[(eid, m)] = float(n)
    return out


def rescaled(pct, actual, installed):
    """A stored achievement % (actual / plan) restated on the installed count."""
    return float(pct) * installed / float(actual) if pct is not None and actual else pct
