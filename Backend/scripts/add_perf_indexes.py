"""Covering indexes for the dashboard reads (Overview, League, Briefing, Today): every page reads the WFM tables by
date range and area, and both tables are clustered on a random GUID, so without these each read becomes a lookup per
row. Safe to run again (an existing index is left as it is).

    python scripts/add_perf_indexes.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from sqlalchemy import text

from app.db.session import engine

INDEXES = [
    ('wfm_meter_installation', 'ix_wfm_mi_date_cover', 'work_date',
     ['tender_no', 'circle_code', 'division_code', 'subdivision_code', 'agency_name', 'invalid_reason', 'is_valid',
      'installer_id']),
    ('wfm_install_installer_day', 'ix_wfm_iid_date_cover', 'work_date',
     ['tender_no', 'circle_code', 'division_code', 'subdivision_code', 'installer_id', 'valid_mi',
      'check_mi', 'dt_mi', 'htct_mi', 'ltct_mi', 'wc_mi']),  # all KPI by area needs, so no key lookups
    ('wfm_meter_installation', 'ix_wfm_mi_installer_cover', 'installer_id, work_date',
     ['is_valid', 'tender_no', 'installer_name', 'agency_name', 'circle_name']),
    ('kpi_target', 'ix_kpi_target_emp_period', 'employee_id, period_start', ['kpi_id', 'target_value', 'plan_value', 'set_source']),
    ('kl_calc_result', 'ix_kl_calc_emp_period', 'employee_id, period_start', ['kpi_code', 'actual_value', 'status']),
    ('kpi_achievement', 'ix_kpi_achievement_target', 'target_id', ['actual_value']),
]


async def main():
    async with engine.begin() as c:
        for table, name, keys, include in INDEXES:
            cols = {r[0] for r in (await c.execute(text(
                'select name from sys.columns where object_id = object_id(:t)'), {'t': table})).all()}
            inc = [x for x in include if x in cols]
            exists = await c.scalar(text('select 1 from sys.indexes where name = :n and object_id = object_id(:t)'),
                                    {'n': name, 't': table})
            if exists:
                print(f'{name}: already there')
                continue
            await c.execute(text(f'create nonclustered index {name} on {table} ({keys})'
                                 + (f' include ({", ".join(inc)})' if inc else '')))
            print(f'{name}: created on {table} ({keys}) include {inc}')
        await c.execute(text('update statistics wfm_meter_installation'))
        await c.execute(text('update statistics wfm_install_installer_day'))
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
