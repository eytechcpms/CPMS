"""Import meter installations from the WFM exports and calculate the installation KPIs.

The root folder holds one folder per project (TN-32, TN-60, ...), each with the DT, HTCT and LTCT
"... Installation ....csv" files. Each project's rows are replaced on every run (safe to run again).

    python scripts/import_wfm_installations.py "<root folder>"                 # every project folder
    python scripts/import_wfm_installations.py "<root folder>" --project TN-60 # one project
    python scripts/import_wfm_installations.py --kpis-only                    # recalculate the KPIs only

After the import: CPMs are linked to their project (from Employee Master 'project'), then GEN_001 (Meter
installation), GEN_009A (installer-days) and GEN_009 (MI per man per day) are written for every area owner and month.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import os

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.meter_installation import (MeterInstallation, MeterInstallBatch, MeterInstallInstallerDay,
                                           InstallAreaOwner, MeterInstallProjectDay, BulkUploadJob,
                                           MeterInstallProjectMonth)
from app.management.installations.service import (import_project, auto_assign_projects, compute_kpis,
                                                  rebuild_installer_days)

TABLES = [MeterInstallation.__table__, MeterInstallBatch.__table__, MeterInstallInstallerDay.__table__,
          InstallAreaOwner.__table__, MeterInstallProjectDay.__table__, BulkUploadJob.__table__,
          MeterInstallProjectMonth.__table__]
# Columns added after the tables were first created (SQL Server): (table, column, type)
NEW_COLUMNS = [('wfm_meter_installation', 'is_check_meter', 'BIT NOT NULL DEFAULT 0'),
               ('wfm_install_installer_day', 'check_mi', 'INT NOT NULL DEFAULT 0'),
               ('bulk_upload_job', 'scope_tender', 'NVARCHAR(20) NULL'),
               ('bulk_upload_job', 'scope_circle', 'NVARCHAR(40) NULL'),
               ('bulk_upload_job', 'scope_state', 'NVARCHAR(10) NULL'),
               ('bulk_upload_job', 'scope_division', 'NVARCHAR(40) NULL'),
               ('bulk_upload_job', 'scope_subdivision', 'NVARCHAR(40) NULL')]


async def main(args):
    from sqlalchemy import text
    async with engine.begin() as conn:  # the database is not Alembic-stamped: create only these tables if missing
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=TABLES))
        for table, column, ddl in NEW_COLUMNS:
            await conn.execute(text(f"IF COL_LENGTH('{table}', '{column}') IS NULL "
                                    f"ALTER TABLE {table} ADD {column} {ddl}"))
    async with SessionLocal() as db:
        if args.kpis_only:  # rebuild the day tables from the stored rows, then recalculate
            from sqlalchemy import select
            for t in (await db.scalars(select(MeterInstallation.tender_no).distinct())).all():
                await rebuild_installer_days(db, t)
        else:
            folders = sorted(d for d in os.listdir(args.root) if os.path.isdir(os.path.join(args.root, d)))
            if args.project:
                folders = [d for d in folders if d.upper() == args.project.upper()]
            for d in folders:
                print(f'Importing {d} ...', flush=True)
                await import_project(db, os.path.join(args.root, d), actor='import-script',
                                     log=lambda s: print(s, flush=True))
        print('CPMs linked to their project:', await auto_assign_projects(db, 'import-script'))
        print('KPIs:', await compute_kpis(db))
    await engine.dispose()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('root', nargs='?')
    p.add_argument('--project')
    p.add_argument('--kpis-only', action='store_true')
    a = p.parse_args()
    if not a.kpis_only and not a.root:
        p.error('give the root folder, or --kpis-only')
    asyncio.run(main(a))
