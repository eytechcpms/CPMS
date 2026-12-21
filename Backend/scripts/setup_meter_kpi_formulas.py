"""Data APIs and formula drafts for the meter-communication, HES / MDM gap and inventory KPIs (items 7 - 15).

Data APIs (Setup > Data APIs & Formulas):
  meter-comm       dataset meter_comm_area (WFM valid meters joined to HES and MDM on meter number, per area, at the
                   HES report date), grouped by Tender No
  stock-inventory  dataset stock_inventory_month (stock ledger: opening / closing value, consumption, days)

KPI drafts (effective --effective); each still needs its owner, a submit and approval by another person (maker-checker):
  GEN_004B Total meter installations  = TOT                         valid Response IDs installed <= report date
  GEN_004A Never-comm meters          = NC
  GEN_004  Never-comm %               = GEN_004A / GEN_004B * 100
  GEN_010A Non-comm meters            = NCM                         activation True, last comm > 3 days before
  GEN_010  Non-comm %                 = GEN_010A / GEN_004B * 100   target <= 2 %
  GEN_010B Cumulative MI (N-3)        = N3
  GEN_012A Installed meters in HES    = HES
  GEN_012  WFM vs HES gap %           = MISS / WFM * 100            target 0 (WFM = valid meters <= report date)
  GEN_002  No. of SATs conducted      = SAT                         distinct non-blank SAT No in the SAT file
  GEN_008B Meters in MDM              = MDM
  GEN_008  WFM vs MDM gap (Nos)       = MISS_MDM + MISS_WFM          target 0
  GEN_006A Opening inventory (value)  = OPEN
  GEN_006  Inventory days             = ((OPEN + CLOSE) / 2) / (CONS / DAYS)

    python scripts/setup_meter_kpi_formulas.py [--effective 2026-12-04]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import argparse
import asyncio

import setup_install_kpi_formulas as base

M = lambda measure: {'api': 'meter-comm', 'measure': measure, 'rollup': 'SUM'}  # noqa: E731
S = lambda measure: {'api': 'stock-inventory', 'measure': measure, 'rollup': 'SUM'}  # noqa: E731
CUM = {'precision': 0, 'missing_data_rule': 'NO_RESULT', 'plan_mode': 'NONE',
       'horizontal_aggregation': 'LAST', 'vertical_aggregation': 'SUM'}
PCT = {'unit': '%', 'precision': 2, 'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
       'plan_mode': 'NONE', 'horizontal_aggregation': 'LAST', 'vertical_aggregation': 'RATIO_OF_SUMS'}

APIS = [
    {'code': 'meter-comm', 'name': 'Meter communication and WFM / HES / MDM gaps',
     'description': 'Valid WFM meters (Response ID valid: Is Active = 1, not Rejected at L1/L2) joined to the HES extract '
                    'and the MDM SAT lists on meter number (trimmed, upper case), per area, at the HES report date '
                    '(date of the extract). Last Communication Date 01-01-1900 counts as no date.',
     'dataset': 'meter_comm_area', 'group_by': 'tender_no', 'filters': [],
     'measures': [{'name': n, 'agg': 'SUM', 'field': n} for n in (
         'total_mi', 'total_mi_n3', 'never_comm', 'comm_ever', 'live', 'non_comm', 'hes_installed', 'missing_in_hes',
         'missing_in_wfm_hes', 'wfm_meters_mdm', 'mdm_meters', 'missing_in_mdm', 'missing_in_wfm_mdm',
         'sat_count')] + [
         {'name': 'never_comm_pct', 'expr': 'never_comm / total_mi * 100'},
         {'name': 'non_comm_pct', 'expr': 'non_comm / total_mi * 100'},
         {'name': 'wfm_hes_gap_pct', 'expr': 'missing_in_hes / total_mi * 100'},
         {'name': 'wfm_mdm_gap', 'expr': 'missing_in_mdm + missing_in_wfm_mdm'},
         {'name': 'wfm_mdm_gap_pct', 'expr': '(missing_in_mdm + missing_in_wfm_mdm) / wfm_meters_mdm * 100'}]},
    {'code': 'stock-inventory', 'name': 'Inventory value and consumption (stock ledger)',
     'description': 'Per project and month: opening value (signed value before the month), closing value (to the month '
                    'end), consumption value (MIN / CTI issues to contractors) and days in the period.',
     'dataset': 'stock_inventory_month', 'group_by': 'tender_no', 'filters': [],
     'measures': [{'name': n, 'agg': 'SUM', 'field': n} for n in
                  ('opening_value', 'closing_value', 'consumption_value', 'days')] + [
         {'name': 'inventory_days', 'expr': '((opening_value + closing_value) / 2) / (consumption_value / days)'}]},
]

KPIS = {
    'GEN_004B': {**CUM, 'unit': '#', 'operands': {'TOT': M('total_mi')}, 'actual_formula': 'TOT',
                 'definition': 'Total meter installations = DISTINCTCOUNT(Response ID) where the Response ID is valid, '
                               'Installation Date <= Report Date (cumulative) and Project = selected project; then the '
                               'Circle / Division / Sub-division of the KPI owner.',
                 'tests': [('TN-95 at the report date', 'NORMAL', {'TOT': 409178}, 409178),
                           ('Nothing installed', 'BOUNDARY', {'TOT': 0}, 0), ('No data', 'MISSING', {'TOT': None}, None)]},
    'GEN_004A': {**CUM, 'unit': '#', 'operands': {'NC': M('never_comm')}, 'actual_formula': 'NC',
                 'definition': 'Never-comm meters = DISTINCTCOUNT(Response ID) where the Response ID is valid, '
                               'Installation Date <= Report Date, Project = selected project and the meter (matched on '
                               'Meter Number) is not found in HES, or its Activation Status is blank / "#", or False, or '
                               'True with no valid Last Communication Date.',
                 'tests': [('Some never-comm', 'NORMAL', {'NC': 1200}, 1200), ('All communicating', 'BOUNDARY', {'NC': 0}, 0),
                           ('No data', 'MISSING', {'NC': None}, None)]},
    'GEN_004': {**PCT, 'operands': {'GEN_004A': M('never_comm'), 'GEN_004B': M('total_mi')},
                'actual_formula': 'GEN_004A / GEN_004B * 100',
                'definition': 'Never-comm % = Never-comm meters (GEN_004A) / Total meter installations (GEN_004B) x 100.',
                'tests': [('Normal', 'NORMAL', {'GEN_004A': 1200, 'GEN_004B': 400000}, 0.3),
                          ('None never-comm', 'BOUNDARY', {'GEN_004A': 0, 'GEN_004B': 1000}, 0),
                          ('No data', 'MISSING', {'GEN_004A': None, 'GEN_004B': 1000}, None),
                          ('No installations', 'ZERO_DEN', {'GEN_004A': 0, 'GEN_004B': 0}, None)]},
    'GEN_010A': {**CUM, 'unit': '#', 'operands': {'NCM': M('non_comm')}, 'actual_formula': 'NCM',
                 'definition': 'Non-comm meters = DISTINCTCOUNT(Response ID) where the Response ID is valid, Installation '
                               'Date <= Report Date, Project = selected project, Activation Status = True and (Report '
                               'Date - Last Communication Date) > 3 days.',
                 'tests': [('Some non-comm', 'NORMAL', {'NCM': 800}, 800), ('All live', 'BOUNDARY', {'NCM': 0}, 0),
                           ('No data', 'MISSING', {'NCM': None}, None)]},
    'GEN_010': {**PCT, 'operands': {'GEN_010A': M('non_comm'), 'GEN_004B': M('total_mi')},
                'actual_formula': 'GEN_010A / GEN_004B * 100',
                'definition': 'Non-comm % = Non-comm meters (GEN_010A) / Total meter installations (GEN_004B) x 100. '
                              'Target <= 2 %.',
                'tests': [('Normal', 'NORMAL', {'GEN_010A': 800, 'GEN_004B': 40000}, 2),
                          ('All live', 'BOUNDARY', {'GEN_010A': 0, 'GEN_004B': 1000}, 0),
                          ('No data', 'MISSING', {'GEN_010A': None, 'GEN_004B': 1000}, None),
                          ('No installations', 'ZERO_DEN', {'GEN_010A': 0, 'GEN_004B': 0}, None)]},
    'GEN_010B': {**CUM, 'unit': '#', 'operands': {'N3': M('total_mi_n3')}, 'actual_formula': 'N3',
                 'definition': 'Cumulative meters installed (N-3) = DISTINCTCOUNT(Response ID) where the Response ID is '
                               'valid (Is Active = 1 and L1/L2 Approval Status not Rejected) and Installation Date <= '
                               'Report Date (N) - 3 days.',
                 'tests': [('Normal', 'NORMAL', {'N3': 405000}, 405000), ('Nothing', 'BOUNDARY', {'N3': 0}, 0),
                           ('No data', 'MISSING', {'N3': None}, None)]},
    'GEN_012A': {**CUM, 'unit': '#', 'operands': {'HES': M('hes_installed')}, 'actual_formula': 'HES',
                 'definition': 'Installed meters in HES = DISTINCTCOUNT(valid Meter Number) in HES where Activation '
                               'Status = True or False (blank / "#" = not registered, not counted).',
                 'tests': [('Normal', 'NORMAL', {'HES': 535000}, 535000), ('None', 'BOUNDARY', {'HES': 0}, 0),
                           ('No data', 'MISSING', {'HES': None}, None)]},
    'GEN_012': {**PCT, 'operands': {'MISS': M('missing_in_hes'), 'WFM': M('total_mi')},
                'actual_formula': 'MISS / WFM * 100',
                'definition': 'Unmapped cases closure (WFM vs HES gap). Missing in HES = valid Response IDs whose meter '
                              'is not registered in HES (not found, or Activation Status blank / "#"). Missing in WFM = '
                              'meters registered in HES with no valid Response ID. Gap (%) = Missing in HES / Meters in '
                              'WFM (valid Response IDs installed <= report date) x 100. Target 0.',
                'tests': [('Normal', 'NORMAL', {'MISS': 400, 'WFM': 40000}, 1),
                          ('Zero gap', 'BOUNDARY', {'MISS': 0, 'WFM': 1000}, 0),
                          ('No data', 'MISSING', {'MISS': None, 'WFM': 1000}, None),
                          ('No installations', 'ZERO_DEN', {'MISS': 0, 'WFM': 0}, None)]},
    'GEN_002': {**CUM, 'unit': '#', 'operands': {'SAT': M('sat_count')}, 'actual_formula': 'SAT',
                'definition': 'No. of SATs conducted = DISTINCTCOUNT(SAT No) in the SAT (MDM) file where the SAT number '
                              'is not blank. Each SAT counts once, in the area of its first meter matched to a valid '
                              'WFM Response ID (SATs with no matched meter count on the project).',
                'tests': [('Normal', 'NORMAL', {'SAT': 9}, 9), ('None yet', 'BOUNDARY', {'SAT': 0}, 0),
                          ('No data', 'MISSING', {'SAT': None}, None)]},
    'GEN_008B': {**CUM, 'unit': '#', 'operands': {'MDM': M('mdm_meters')}, 'actual_formula': 'MDM',
                 'definition': 'Meters in MDM = DISTINCTCOUNT(valid Meter_ID) in the MDM export where Installation_Date '
                               '<= Report Date.',
                 'tests': [('Normal', 'NORMAL', {'MDM': 410000}, 410000), ('None', 'BOUNDARY', {'MDM': 0}, 0),
                           ('No data', 'MISSING', {'MDM': None}, None)]},
    'GEN_008': {**CUM, 'unit': '#', 'operands': {'MISS_MDM': M('missing_in_mdm'), 'MISS_WFM': M('missing_in_wfm_mdm')},
                'actual_formula': 'MISS_MDM + MISS_WFM',
                'definition': 'Zero gap between WFM and MDM: every valid WFM meter matched with MDM on meter number. '
                              'WFM-MDM gap (Nos) = missing in MDM + missing in WFM; gap % = gap / meters in WFM x 100. '
                              'Target 0.',
                'tests': [('Normal', 'NORMAL', {'MISS_MDM': 120, 'MISS_WFM': 30}, 150),
                          ('Zero gap', 'BOUNDARY', {'MISS_MDM': 0, 'MISS_WFM': 0}, 0),
                          ('No data', 'MISSING', {'MISS_MDM': None, 'MISS_WFM': 0}, None)]},
    'GEN_006A': {**CUM, 'unit': '#', 'precision': 2, 'operands': {'OPEN': S('opening_value')}, 'actual_formula': 'OPEN',
                 'horizontal_aggregation': 'FIRST',
                 'definition': 'Opening inventory (value) = SUM(Signed Value) where Date & Time < period start date '
                               '(= closing inventory of the previous period); quantity per material likewise.',
                 'tests': [('Normal', 'NORMAL', {'OPEN': 5000000}, 5000000), ('Empty store', 'BOUNDARY', {'OPEN': 0}, 0),
                           ('No data', 'MISSING', {'OPEN': None}, None)]},
    'GEN_006': {'unit': 'Days', 'precision': 1, 'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT',
                'plan_mode': 'NONE', 'horizontal_aggregation': 'LAST', 'vertical_aggregation': 'NONE',
                'operands': {'OPEN': S('opening_value'), 'CLOSE': S('closing_value'), 'CONS': S('consumption_value'),
                             'DAYS': S('days')},
                'actual_formula': '((OPEN + CLOSE) / 2) / (CONS / DAYS)',
                'definition': 'Inventory days (blocked working capital) = average inventory value ((opening + closing) / '
                              '2) / average daily consumption (consumption value / number of days in the period).',
                'tests': [('Normal', 'NORMAL', {'OPEN': 3000000, 'CLOSE': 2000000, 'CONS': 1500000, 'DAYS': 30}, 50),
                          ('No stock', 'BOUNDARY', {'OPEN': 0, 'CLOSE': 0, 'CONS': 100, 'DAYS': 30}, 0),
                          ('No data', 'MISSING', {'OPEN': None, 'CLOSE': 0, 'CONS': 100, 'DAYS': 30}, None),
                          ('No consumption', 'ZERO_DEN', {'OPEN': 10, 'CLOSE': 10, 'CONS': 0, 'DAYS': 30}, None)]},
}

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--effective', default='2026-12-04')
    base.APIS, base.KPIS = APIS, KPIS
    try:
        asyncio.run(base.main(p.parse_args().effective))
    except base.HTTPException as e:
        print('Stopped:', e.status_code, e.detail)
        raise SystemExit(1)
