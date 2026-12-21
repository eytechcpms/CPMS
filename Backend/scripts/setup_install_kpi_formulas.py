"""Data APIs and formulas for the installation KPIs (run as the admin user, through the KPI Library services).

Data APIs (Setup › Data APIs & Formulas):
  wfm-meter-installation  dataset wfm_install_project_month (WFM DT/HTCT/LTCT exports), grouped by Tender No
      valid_mi        valid Response IDs, dated by Installation Date & Time
      dt_mi / htct_mi / ltct_mi                the same by category
      installer_days  distinct (installer ID from Created By, day) pairs
      mi_per_man_day  valid_mi / installer_days
      meters_in_wfm   distinct Response IDs, valid or not
      working_days    distinct installation dates with >= 1 valid meter
      daily_run_rate  valid_mi / working_days
      installer_count distinct installers with >= 1 valid meter
      check_mi        valid check meters ('Is OLD Meter as Check Meter?' / 'Meter Category' = Check Meter or Yes)
      check_meter_pct check_mi / valid_mi * 100
  meter-devolution        dataset meter_devolution, rows "Total", grouped by project
      mi_cumulative   SUM(cumulative_mi)       column D, actual MI (cumulative)
      devolved        SUM(devolved)            column G, actual meter devolution
      devolution_pct  devolved / mi_cumulative * 100

KPI revisions (draft, effective --effective, default 2026-12-02; they need an owner, then submit and approval):
  GEN_001  Meter installation        = MI                    (MI   <- wfm-meter-installation.valid_mi)
  GEN_009A Installer count           = INST                  (INST <- wfm-meter-installation.installer_count)
  GEN_009  MI per man per day        = MI / DAYS             (DAYS <- wfm-meter-installation.installer_days)
  GEN_006B Daily run rate            = GEN_001 / GEN_006BA
  GEN_006BA Working days             = WD
  GEN_008A Meters in WFM             = WFM
  GEN_011A Total check meters        = CHK
  GEN_011  Check meter installation  = GEN_011A / GEN_004B * 100
  GEN_003  Meter devolution %        = DEV / MI_CUM * 100    (column G / column D)

    python scripts/setup_install_kpi_formulas.py [--effective 2026-12-02]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio

from fastapi import HTTPException
from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import Employee, EmployeeRole, Permission, RolePermission
from app.models.kpi_library import DataApi, KpiVersion, KpiTestCase
from app.management.kpi_library.data_apis import DataApiService
from app.management.kpi_library.service import KpiLibraryService

APIS = [
    {'code': 'wfm-meter-installation', 'name': 'Meter installations (WFM exports)',
     'description': 'Valid Response IDs from the DT, HTCT and LTCT installation exports, dated by Installation Date & '
                    'Time, per project (Tender No). installer_days = distinct (installer ID from Created By, day).',
     'dataset': 'wfm_install_project_month', 'group_by': 'tender_no', 'filters': [],
     'measures': [{'name': 'valid_mi', 'agg': 'SUM', 'field': 'valid_mi'},
                  {'name': 'dt_mi', 'agg': 'SUM', 'field': 'dt_mi'},
                  {'name': 'htct_mi', 'agg': 'SUM', 'field': 'htct_mi'},
                  {'name': 'ltct_mi', 'agg': 'SUM', 'field': 'ltct_mi'},
                  {'name': 'installer_days', 'agg': 'SUM', 'field': 'installer_days'},
                  {'name': 'mi_per_man_day', 'expr': 'valid_mi / installer_days'},
                  {'name': 'meters_in_wfm', 'agg': 'SUM', 'field': 'meters_in_wfm'},
                  {'name': 'working_days', 'agg': 'SUM', 'field': 'working_days'},
                  {'name': 'daily_run_rate', 'expr': 'valid_mi / working_days'},
                  {'name': 'installer_count', 'agg': 'SUM', 'field': 'installer_count'},
                  {'name': 'check_mi', 'agg': 'SUM', 'field': 'check_mi'},
                  {'name': 'check_meter_pct', 'expr': 'check_mi / valid_mi * 100'}]},
    {'code': 'meter-devolution', 'name': 'Old meter devolution (Total)',
     'description': 'Old Meter Devolution sheet, "Total" rows. mi_cumulative = column D (actual MI), '
                    'devolved = column G (actual meter devolution).',
     'dataset': 'meter_devolution', 'group_by': 'project',
     'filters': [{'field': 'meter_type', 'op': 'eq', 'value': 'Total'}],
     'measures': [{'name': 'mi_cumulative', 'agg': 'SUM', 'field': 'cumulative_mi'},
                  {'name': 'devolved', 'agg': 'SUM', 'field': 'devolved'},
                  {'name': 'devolution_pct', 'expr': 'devolved / mi_cumulative * 100'}]},
]

MI = {'api': 'wfm-meter-installation', 'measure': 'valid_mi', 'rollup': 'SUM'}
DAYS = {'api': 'wfm-meter-installation', 'measure': 'installer_days', 'rollup': 'SUM'}
WD = {'api': 'wfm-meter-installation', 'measure': 'working_days', 'rollup': 'SUM'}
CHK = {'api': 'wfm-meter-installation', 'measure': 'check_mi', 'rollup': 'SUM'}
KPIS = {
    'GEN_006B': {
        'definition': 'Daily run rate = count of unique valid Response IDs ÷ count of distinct Installation Dates on '
                      'which at least one meter was installed (GEN_001 / GEN_006BA).',
        'unit': '#', 'operands': {'GEN_001': MI, 'GEN_006BA': WD}, 'actual_formula': 'GEN_001 / GEN_006BA',
        'plan_mode': 'NONE', 'precision': 2, 'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
        'horizontal_aggregation': 'RATIO_OF_SUMS', 'vertical_aggregation': 'RATIO_OF_SUMS',
        'tests': [('October, TN-60', 'NORMAL', {'GEN_001': 830, 'GEN_006BA': 31}, 26.77),
                  ('One meter a day', 'BOUNDARY', {'GEN_001': 30, 'GEN_006BA': 30}, 1),
                  ('No installations', 'MISSING', {'GEN_001': None, 'GEN_006BA': 10}, None),
                  ('No working days', 'ZERO_DEN', {'GEN_001': 5, 'GEN_006BA': 0}, None)]},
    'GEN_006BA': {
        'definition': 'Working days = count of distinct dates in the month on which meter installation activity '
                      'occurred (at least one valid Response ID).',
        'unit': '#', 'operands': {'WD': WD}, 'actual_formula': 'WD', 'plan_mode': 'NONE', 'precision': 0,
        'missing_data_rule': 'NO_RESULT', 'horizontal_aggregation': 'SUM', 'vertical_aggregation': 'NONE',
        'tests': [('October, TN-60', 'NORMAL', {'WD': 31}, 31), ('No activity', 'BOUNDARY', {'WD': 0}, 0),
                  ('No data', 'MISSING', {'WD': None}, None)]},
    'GEN_008A': {
        'definition': 'Meters in WFM = DISTINCTCOUNT(Response ID) of the DT, HTCT and LTCT exports dated in the '
                      'month, valid or not (duplicates are stored once).',
        'unit': '#', 'operands': {'WFM': {'api': 'wfm-meter-installation', 'measure': 'meters_in_wfm', 'rollup': 'SUM'}},
        'actual_formula': 'WFM', 'plan_mode': 'NONE', 'precision': 0, 'missing_data_rule': 'NO_RESULT',
        'horizontal_aggregation': 'SUM', 'vertical_aggregation': 'SUM',
        'tests': [('October, TN-60', 'NORMAL', {'WFM': 855}, 855), ('Nothing in WFM', 'BOUNDARY', {'WFM': 0}, 0),
                  ('No data', 'MISSING', {'WFM': None}, None)]},
    'GEN_011A': {
        'definition': 'Total check meters installed: valid installations filtered to Check Meter (HTCT / LTCT '
                      '"Is OLD Meter as Check Meter?" or "Meter Category" = Check Meter / Yes), then DISTINCTCOUNT('
                      'Response ID).',
        'unit': '#', 'operands': {'CHK': CHK}, 'actual_formula': 'CHK', 'plan_mode': 'NONE', 'precision': 0,
        'missing_data_rule': 'NO_RESULT', 'horizontal_aggregation': 'SUM', 'vertical_aggregation': 'SUM',
        'tests': [('October, TN-60', 'NORMAL', {'CHK': 10}, 10), ('No check meters', 'BOUNDARY', {'CHK': 0}, 0),
                  ('No data', 'MISSING', {'CHK': None}, None)]},
    'GEN_011': {
        'definition': 'Check meter installation % = GEN_011A (total check meters installed) ÷ GEN_004B (total meter '
                      'installations, valid Response IDs from WFM) × 100.',
        'unit': '%', 'operands': {'GEN_011A': CHK, 'GEN_004B': MI}, 'actual_formula': 'GEN_011A / GEN_004B * 100',
        'plan_mode': 'NONE', 'precision': 2, 'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
        'horizontal_aggregation': 'RATIO_OF_SUMS', 'vertical_aggregation': 'RATIO_OF_SUMS',
        'tests': [('October, TN-60', 'NORMAL', {'GEN_011A': 10, 'GEN_004B': 830}, 1.2),
                  ('All check meters', 'BOUNDARY', {'GEN_011A': 50, 'GEN_004B': 50}, 100),
                  ('No check meter data', 'MISSING', {'GEN_011A': None, 'GEN_004B': 830}, None),
                  ('No installations', 'ZERO_DEN', {'GEN_011A': 3, 'GEN_004B': 0}, None)]},
    'GEN_001': {
        'definition': 'Count each unique valid Response ID as one meter installation. Activity date = Installation '
                      'Date & Time; Circle / Division / Sub-division code map to CI / DI / SDI; Tender No maps the '
                      'project; Created By (installer ID) identifies the installer.',
        'unit': '#', 'operands': {'MI': MI}, 'actual_formula': 'MI', 'plan_mode': 'NONE', 'precision': 0,
        'missing_data_rule': 'NO_RESULT', 'horizontal_aggregation': 'SUM', 'vertical_aggregation': 'SUM',
        'tests': [('Normal month', 'NORMAL', {'MI': 830}, 830), ('No installations', 'BOUNDARY', {'MI': 0}, 0),
                  ('No data', 'MISSING', {'MI': None}, None)]},
    'GEN_009A': {
        'definition': 'Installer count = DISTINCTCOUNT(Created By) where the Response ID is valid, Created By is not '
                      'blank, the Installation Date is in the reporting month and the project is the selected one; '
                      'then the Circle (CI), Division (DI) or Sub-division (SDI) filter of the KPI owner.',
        'unit': '#', 'operands': {'INST': {'api': 'wfm-meter-installation', 'measure': 'installer_count',
                                           'rollup': 'SUM'}},
        'actual_formula': 'INST', 'plan_mode': 'NONE', 'precision': 0,
        'missing_data_rule': 'NO_RESULT', 'horizontal_aggregation': 'AVERAGE', 'vertical_aggregation': 'SUM',
        'tests': [('October, TN-60', 'NORMAL', {'INST': 25}, 25), ('No installers', 'BOUNDARY', {'INST': 0}, 0),
                  ('No data', 'MISSING', {'INST': None}, None)]},
    'GEN_009': {
        'definition': 'Productivity per man per day = valid meter installations ÷ distinct installer-days.',
        'unit': 'Ratio', 'operands': {'MI': MI, 'DAYS': DAYS}, 'actual_formula': 'MI / DAYS', 'plan_mode': 'NONE',
        'precision': 2, 'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
        'horizontal_aggregation': 'RATIO_OF_SUMS', 'vertical_aggregation': 'RATIO_OF_SUMS',
        'tests': [('Normal month', 'NORMAL', {'MI': 830, 'DAYS': 201}, 4.13),
                  ('One meter per installer-day', 'BOUNDARY', {'MI': 50, 'DAYS': 50}, 1),
                  ('No installations', 'MISSING', {'MI': None, 'DAYS': 10}, None),
                  ('No installer-days', 'ZERO_DEN', {'MI': 5, 'DAYS': 0}, None)]},
    'GEN_003': {
        'definition': 'Meter devolution % = actual meter devolution (column G) ÷ actual MI (column D) × 100.',
        'unit': '%', 'operands': {'DEV': {'api': 'meter-devolution', 'measure': 'devolved', 'rollup': 'SUM'},
                                  'MI_CUM': {'api': 'meter-devolution', 'measure': 'mi_cumulative', 'rollup': 'SUM'}},
        'actual_formula': 'DEV / MI_CUM * 100', 'plan_mode': 'NONE', 'precision': 2,
        'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
        'horizontal_aggregation': 'LAST', 'vertical_aggregation': 'RATIO_OF_SUMS',
        'tests': [('August, TN-95', 'NORMAL', {'DEV': 283585, 'MI_CUM': 409178}, 69.31),
                  ('Everything devolved', 'BOUNDARY', {'DEV': 1000, 'MI_CUM': 1000}, 100),
                  ('No devolution data', 'MISSING', {'DEV': None, 'MI_CUM': 1000}, None),
                  ('No MI', 'ZERO_DEN', {'DEV': 10, 'MI_CUM': 0}, None)]},
}


async def admin_service(db):
    me = await db.scalar(select(Employee).where(Employee.username == 'admin'))
    perms = set((await db.scalars(select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
                                  .join(EmployeeRole, EmployeeRole.role_id == RolePermission.role_id)
                                  .where(EmployeeRole.employee_id == me.id))).all())
    return me, perms


async def main(effective: str):
    async with SessionLocal() as db:
        me, perms = await admin_service(db)
        apis = DataApiService(db, me, perms)
        for a in APIS:
            exists = await db.scalar(select(DataApi.id).where(DataApi.code == a['code']))
            out = await (apis.update(a['code'], a) if exists else apis.create(a))
            print(f"Data API {out['code']}: {'updated' if exists else 'created'} · measures "
                  + ', '.join(m['name'] for m in out['measures']))
            prev = await apis.preview(a, None, None)
            for r in prev['rows'][-2:]:
                print('   ', r['period'], r['group'], {k: v for k, v in r['values'].items()})

        lib = KpiLibraryService(db, me, perms, {'ADMIN'})
        for code, spec in KPIS.items():
            vs = (await db.scalars(select(KpiVersion).where(KpiVersion.kpi_code == code)
                                   .order_by(KpiVersion.version_no))).all()
            draft = next((v for v in vs if v.status in ('DRAFT', 'RETURNED')), None)
            if not draft:
                await lib.create_revision(code, {'revision_reason': 'Map the KPI to its Data API and formula '
                                                                    '(WFM installations / devolution sheet)',
                                                 'effective_from': effective})
                draft = (await db.scalars(select(KpiVersion).where(KpiVersion.kpi_code == code, KpiVersion.status == 'DRAFT'))).first()
            body = {k: v for k, v in spec.items() if k != 'tests'} | {'source_mode': 'FORMULA'}
            await lib.update_draft(draft.id, body)
            for t in (await db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == draft.id))).all():
                await db.delete(t)
            await db.commit()
            for name, kind, inputs, expected in spec['tests']:
                await lib.save_test(draft.id, {'name': name, 'case_type': kind, 'target': 'ACTUAL', 'inputs': inputs,
                                               'expected_value': expected, 'expect_no_result': expected is None})
            await lib.run_tests(draft.id)
            await db.refresh(draft)
            tests = (await db.scalars(select(KpiTestCase).where(KpiTestCase.version_id == draft.id))).all()
            ready = await lib.readiness(draft)
            prev = await lib.preview(draft.id)
            last = [(r['period'], r['actual']) for r in prev['rows'][-3:]]
            left = [i['message'] for i in ready['issues'] if i['severity'] == 'ERROR']
            print(f"{code} v{draft.version_no} draft: {draft.actual_formula} · tests "
                  f"{sum(t.result == 'PASS' for t in tests)}/{len(tests)} pass · preview {last}"
                  f" · still needed: {left or 'nothing'}")
    await engine.dispose()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--effective', default='2026-12-02')
    try:
        asyncio.run(main(p.parse_args().effective))
    except HTTPException as e:
        print('Stopped:', e.status_code, e.detail)
        raise SystemExit(1)
