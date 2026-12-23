"""Registry of source datasets that Data APIs may read, and the Data API runner.

Only registered tables/fields can be queried (no free SQL). Rows are bucketed by month.
"""
import calendar
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kpi_data import (
    MIPlanActual, SATProgress, MeterDevolution, NeverCommRecord, SLAPenalty, WfmMdmSync, InvoiceSubmission,
    InstallerProductivityMonthly, InstallerProductivityDaily,
)
from app.models.meter_installation import (MeterInstallInstallerDay, MeterInstallProjectDay,
                                           MeterInstallProjectMonth)
from app.models.meter_sources import HindranceArea, MeterCommArea, StockInventoryMonth
from app.management.kpi_library.formula import analyse, evaluate, MissingOperand, ZeroDenominator, FormulaError

# key: (model, label, period field, dimensions, numeric fields)
DATASETS = {
    'mi_plan_actual': (MIPlanActual, 'MI plan vs actual (per circle, monthly)', 'month_start',
                       ['project', 'circle_code', 'ci_name'], ['plan', 'actual']),
    'sat_progress': (SATProgress, 'Site Acceptance Tests (monthly)', 'month_start', ['project'],
                     ['plan', 'actual', 'cumulative']),
    'meter_devolution': (MeterDevolution, 'Old meter devolution (monthly)', 'month_start', ['project', 'meter_type'],
                         ['cumulative_mi', 'nsc_installed', 'scope', 'devolved', 'gap']),
    'never_comm': (NeverCommRecord, 'Never-communicating meters (monthly)', 'month_start', ['project'],
                   ['total_cases', 'age_3_30', 'age_30_60', 'age_60_90', 'age_90_180', 'age_gt_180', 'cumulative_mi', 'percent']),
    'sla_penalty': (SLAPenalty, 'AMISP SLA penalty (per requirement / circle, monthly)', 'month_start',
                    ['circle_code', 'sl_no', 'requirement'], ['penalty_pct', 'max_penalty']),
    'wfm_mdm_sync': (WfmMdmSync, 'WFM vs MDM sync snapshots', 'as_on_date', ['package', 'meter_type'],
                     ['meters_wfm', 'l1_approved', 'l2_approved', 'meters_mdm', 'gap_l2', 'gap_wfm_mdm']),
    'invoice_submission': (InvoiceSubmission, 'Invoice submission (per circle, monthly)', 'month_start',
                           ['project', 'circle_code', 'ci_name'], ['submitted']),
    'installer_productivity_monthly': (InstallerProductivityMonthly, 'Installer productivity (monthly)', 'month_start',
                                       ['scope', 'coverage'], ['valid_mi', 'installer_days', 'activity_days', 'days_used',
                                                               'avg_active_installers', 'mi_per_person', 'mi_per_installer_day']),
    'installer_productivity_daily': (InstallerProductivityDaily, 'Installer productivity (daily extract)', 'work_date',
                                     ['scope'], ['source_rows', 'missing_response_id', 'duplicate_response_id',
                                                 'unusable_installer_id', 'installer_days', 'valid_mi']),
    # WFM exports (DT/HTCT/LTCT): one row per installer, day and sub-division; COUNT of rows = installer-days
    # within a sub-division (use the Installation Data page for exact distinct installer-days at higher levels).
    'wfm_installer_day': (MeterInstallInstallerDay, 'Meter installations from WFM (per installer-day)', 'work_date',
                          ['tender_no', 'project_code', 'circle_code', 'division_code', 'subdivision_code', 'installer_id'],
                          ['valid_mi', 'dt_mi', 'htct_mi', 'ltct_mi']),
    # One row per project, day and installer: COUNT of rows = exact distinct installer-days per project.
    'wfm_install_project_day': (MeterInstallProjectDay, 'Meter installations from WFM (per project installer-day)',
                                'work_date', ['tender_no', 'project_code', 'installer_id'],
                                ['valid_mi', 'dt_mi', 'htct_mi', 'ltct_mi']),
    # One row per project and month with the distinct counts (Response IDs, dates, installers, check meters).
    'wfm_install_project_month': (MeterInstallProjectMonth, 'Meter installations from WFM (per project, monthly)',
                                  'month_start', ['tender_no', 'project_code'],
                                  ['meters_in_wfm', 'valid_mi', 'working_days', 'installer_count', 'installer_days',
                                   'check_mi', 'dt_mi', 'htct_mi', 'ltct_mi', 'wc_mi']),
    # WFM valid meters joined to HES (meter number) and MDM, per area, at the HES report date of the project.
    'meter_comm_area': (MeterCommArea, 'Meter communication and WFM / HES / MDM gaps (per area, at the report date)',
                        'report_date', ['tender_no', 'circle_code', 'division_code', 'subdivision_code'],
                        ['total_mi', 'total_mi_n3', 'never_comm', 'nc_not_in_hes', 'nc_not_registered', 'nc_inactive',
                         'nc_no_date', 'comm_ever', 'live', 'non_comm', 'hes_installed', 'missing_in_hes',
                         'missing_in_wfm_hes', 'wfm_meters', 'wfm_meters_mdm', 'mdm_meters', 'mdm_matched',
                         'missing_in_mdm', 'missing_in_wfm_mdm', 'no_meter_no', 'sat_count']),
    # Open installation hindrances (WC Consumer Exception Form) per project, sub-division and reason, as at the month's cutoff.
    'hindrance_area': (HindranceArea, 'Open installation hindrances and their ageing (per area and reason, at the cutoff)',
                       'month_start', ['tender_no', 'discom', 'circle_code', 'division_code', 'subdivision_code', 'reason'],
                       ['blocked_mi', 'age_meter_days', 'max_age_days', 'b0_7', 'b8_15', 'b16_30', 'b31_60', 'b_gt60']),
    # Stock ledger per project and month: opening / closing value, consumption (issues to contractors), days.
    'stock_inventory_month': (StockInventoryMonth, 'Inventory value and consumption (stock ledger, monthly)',
                              'month_start', ['tender_no'],
                              ['opening_value', 'closing_value', 'consumption_value', 'days', 'inventory_days']),
}
AGGS = ['SUM', 'AVG', 'MIN', 'MAX', 'COUNT', 'LAST', 'FIRST']
FILTER_OPS = ['eq', 'ne', 'in', 'gte', 'lte']


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def parse_month(s: str) -> date:
    y, m = s.split('-')[:2]
    return date(int(y), int(m), 1)


def catalog():
    return [{'key': k, 'label': v[1], 'period_field': v[2], 'dimensions': v[3], 'fields': v[4]} for k, v in DATASETS.items()]


def validate_api(dataset: str, group_by: str | None, filters: list, measures: list) -> dict[str, str]:
    errors: dict[str, str] = {}
    if dataset not in DATASETS:
        errors['dataset'] = 'Select a registered dataset.'
        return errors
    _, _, _, dims, fields = DATASETS[dataset]
    if group_by and group_by not in dims:
        errors['group_by'] = f'Group by must be one of: {", ".join(dims)}.'
    for i, f in enumerate(filters or []):
        if f.get('field') not in dims + fields:
            errors[f'filters.{i}'] = f'Filter {i + 1}: unknown field.'
        elif f.get('op') not in FILTER_OPS:
            errors[f'filters.{i}'] = f'Filter {i + 1}: operator must be one of {", ".join(FILTER_OPS)}.'
        elif f.get('value') in (None, ''):
            errors[f'filters.{i}'] = f'Filter {i + 1}: value is required.'
    names: list[str] = []
    if not measures:
        errors['measures'] = 'Add at least one measure.'
    for i, m in enumerate(measures or []):
        name = (m.get('name') or '').strip()
        if not name.isidentifier():
            errors[f'measures.{i}'] = f'Measure {i + 1}: name must be letters, digits or _ and not start with a digit.'
            continue
        if name in names:
            errors[f'measures.{i}'] = f'Measure {i + 1}: duplicate name "{name}".'
        if m.get('expr'):
            a = analyse(m['expr'], set(names))
            if a['errors']:
                errors[f'measures.{i}'] = f'Measure {name}: ' + '; '.join(a['errors'])
        else:
            if m.get('agg') not in AGGS:
                errors[f'measures.{i}'] = f'Measure {name}: aggregation must be one of {", ".join(AGGS)}.'
            elif m.get('agg') != 'COUNT' and m.get('field') not in fields:
                errors[f'measures.{i}'] = f'Measure {name}: select a numeric field of the dataset.'
        names.append(name)
    return errors


def _match(row, f) -> bool:
    v = getattr(row, f['field'], None)
    target = f['value']
    if f['op'] == 'in':
        opts = [str(x).strip() for x in (target if isinstance(target, list) else str(target).split(','))]
        return str(v) in opts
    if f['op'] in ('gte', 'lte'):
        try:
            return (float(v) >= float(target)) if f['op'] == 'gte' else (float(v) <= float(target))
        except (TypeError, ValueError):
            return False
    return (str(v) == str(target)) if f['op'] == 'eq' else (str(v) != str(target))


def _agg(agg, values):
    vals = [v for v in values if v is not None]
    if agg == 'COUNT':
        return float(len(values))
    if not vals:
        return None
    if agg == 'SUM':
        return float(sum(vals))
    if agg == 'AVG':
        return float(sum(vals)) / len(vals)
    if agg == 'MIN':
        return float(min(vals))
    if agg == 'MAX':
        return float(max(vals))
    if agg == 'FIRST':
        return float(vals[0])
    return float(vals[-1])  # LAST


async def run_api(db: AsyncSession, dataset: str, group_by: str | None, filters: list, measures: list,
                  start: date | None = None, end: date | None = None) -> list[dict]:
    """Rows: [{'period': 'YYYY-MM', 'group': value | None, 'values': {measure: float | None}, 'source_rows': n}]."""
    model, _, pfield, _, _ = DATASETS[dataset]
    col = getattr(model, pfield)
    q = select(model)
    if start:
        q = q.where(col >= month_start(start))
    if end:
        q = q.where(col <= month_end(end))
    rows = [r for r in (await db.scalars(q.order_by(col))).all() if all(_match(r, f) for f in filters or [])]
    buckets: dict[tuple, list] = {}
    for r in rows:
        key = (month_start(getattr(r, pfield)), getattr(r, group_by) if group_by else None)
        buckets.setdefault(key, []).append(r)
    out = []
    for (period, group), items in sorted(buckets.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        values: dict[str, float | None] = {}
        for m in measures:
            if m.get('expr'):
                try:
                    values[m['name']] = round(evaluate(m['expr'], values), 6)
                except (MissingOperand, ZeroDenominator, FormulaError):
                    values[m['name']] = None
            else:
                raw = [None if getattr(i, m['field'], None) is None else float(getattr(i, m['field']))
                       for i in items] if m.get('field') else [1.0] * len(items)
                values[m['name']] = _agg(m['agg'], raw)
        out.append({'period': period.strftime('%Y-%m'), 'group': None if group is None else str(group),
                    'values': values, 'source_rows': len(items)})
    return out


async def distinct_values(db: AsyncSession, dataset: str, field: str, limit: int = 200) -> list[str]:
    model, _, _, dims, fields = DATASETS[dataset]
    if field not in dims + fields:
        return []
    col = getattr(model, field)
    return [str(v) for v in (await db.scalars(select(col).distinct().order_by(col).limit(limit))).all() if v is not None]
