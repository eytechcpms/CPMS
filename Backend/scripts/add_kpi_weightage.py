"""Create the kpi_person_weight table (KPI weightage per person, set by the manager). Safe to run again.

    python scripts/add_kpi_weightage.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio

from app.db.session import engine
import app.models  # noqa: F401
from app.models.kpi_access import KpiPersonWeight


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: KpiPersonWeight.metadata.create_all(c, tables=[KpiPersonWeight.__table__]))
    print('kpi_person_weight is ready.')
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
