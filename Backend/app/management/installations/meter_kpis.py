"""KPI results from the meter data sources (HES, MDM, SAT lists, stock ledger) joined with the WFM installations.

Every KPI is calculated from its own formula in the KPI Library: the version's operands name a Data API measure
(meter-comm over meter_comm_area, stock-inventory over stock_inventory_month), each person's operand value is that
measure summed over the person's own areas, and the version's actual formula is evaluated on those values with its
missing-data / zero-denominator rules, precision and rounding. Change a formula in the KPI Library and the next run
follows it.

Which version: the published version when its formula has Data API operands; otherwise the newest draft / submitted /
approved version with one (its results say so: "v2 DRAFT, awaiting approval"). Area owners: CPM / EH = the whole
project (meters found only in HES / MDM, and SATs with no matched meter, sit on the project row), CI = circle,
DI = division, SDI = sub-division. The meter KPIs are cumulative, as at the HES report date, written for that month;
inventory is monthly, for project owners.

  GEN_004B Total meter installations   GEN_004A Never-comm meters   GEN_004 Never-comm %
  GEN_010A Non-comm meters             GEN_010 Non-comm %           GEN_010B Cumulative MI (N-3)
  GEN_012A Installed meters in HES     GEN_012 WFM vs HES gap %     GEN_008B Meters in MDM
  GEN_008  WFM vs MDM gap (Nos)        GEN_002 No. of SATs conducted
  GEN_006A Opening inventory (value)   GEN_006 Inventory days
Check (in each result's operands): never-comm + communicated-ever = total meter installations.
"""
import json
import uuid
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import delete, select, text, update

from app.db.session import SessionLocal
from app.management.installations.service import _write
from app.management.kpi_library.datasets import month_end, month_start
from app.management.kpi_library.engine import rounded
from app.management.kpi_library.formula import FormulaError, MissingOperand, ZeroDenominator, evaluate
from app.models.entities import KPI, Employee, KPITarget
from app.models.kpi_library import DataApi, KpiPeriodLock, KpiVersion
from app.models.meter_installation import InstallAreaOwner
from app.models.meter_sources import HindranceArea, MeterCommArea, StockInventoryMonth, StockLedger, WcExceptionGroup

COMM_CODES = ('GEN_004B', 'GEN_004A', 'GEN_004', 'GEN_010A', 'GEN_010', 'GEN_010B', 'GEN_012A', 'GEN_012',
              'GEN_008B', 'GEN_008', 'GEN_002')
INV_CODES = ('GEN_006A', 'GEN_006')
# GEN_013 Meter installations blocked by hindrances; GEN_014 Open hindrance ageing (average days) = GEN_014A / GEN_014B
HIND_CODES = ('GEN_013', 'GEN_014A', 'GEN_014B', 'GEN_014')
HIND_FIELDS = ('blocked_mi', 'age_meter_days')
APIS = {'meter-comm': 'comm', 'stock-inventory': 'inv', 'hindrance': 'hind'}  # Data APIs these KPIs read
CONSUMPTION_TYPES = ('MIN', 'CTI')  # issues of material to contractors for installation
NON_COMM_TARGET = 2.0
FIELDS = ('total_mi', 'total_mi_n3', 'never_comm', 'nc_not_in_hes', 'nc_not_registered', 'nc_inactive', 'nc_no_date',
          'comm_ever', 'live', 'non_comm', 'hes_installed', 'missing_in_hes', 'missing_in_wfm_hes', 'wfm_meters',
          'wfm_meters_mdm', 'mdm_meters', 'mdm_matched', 'missing_in_mdm', 'missing_in_wfm_mdm', 'no_meter_no',
          'sat_count')
INV_FIELDS = ('opening_value', 'closing_value', 'consumption_value', 'days')
NOT_PUBLISHED = ('DRAFT', 'RETURNED', 'SUBMITTED', 'APPROVED')


def jload(s, default):
    try:
        return json.loads(s) if s else default
    except (TypeError, ValueError):
        return default


def inside(row: MeterCommArea, o: InstallAreaOwner) -> bool:
    if row.tender_no != o.tender_no:
        return False
    if o.level == 'PROJECT':
        return True
    code = {'CIRCLE': row.circle_code, 'DIVISION': row.division_code, 'SUBDIVISION': row.subdivision_code}.get(o.level)
    return code == o.area_code


def uses_our_apis(v: KpiVersion) -> bool:
    ops = jload(v.operands, {})
    return bool(v.actual_formula and ops and all(op.get('api') in APIS for op in ops.values()))


def pick_versions(versions: list[KpiVersion]) -> dict[str, KpiVersion]:
    """Per KPI: the published version if its formula reads our Data APIs, else the newest unpublished one that does."""
    by_code = defaultdict(list)
    for v in versions:
        by_code[v.kpi_code].append(v)
    out = {}
    for code, vs in by_code.items():
        vs.sort(key=lambda v: v.version_no)
        pub = [v for v in vs if v.status == 'PUBLISHED' and uses_our_apis(v)]
        other = [v for v in vs if v.status in NOT_PUBLISHED and uses_our_apis(v)]
        if pub or other:
            out[code] = (pub or other)[-1]
    return out


def measure_value(measure: dict, sums: dict):
    """A Data API measure over the person's rows: SUM of a field, or an expression of the summed fields."""
    if measure.get('expr'):
        try:
            return evaluate(measure['expr'], sums)
        except (MissingOperand, ZeroDenominator, FormulaError):
            return None
    return sums.get(measure.get('field'))


def calculate(v: KpiVersion, measures: dict[str, dict], sums: dict) -> tuple[float | None, dict, str | None]:
    """Evaluate the version's actual formula on the person's operand values (the KPI Library rules)."""
    operands = {}
    for name, op in jload(v.operands, {}).items():
        m = measures.get(op.get('api'), {}).get(op.get('measure'))
        operands[name] = None if m is None else measure_value(m, sums)
    values = dict(operands)
    msg = None
    for _ in range(len(values) + 1):
        try:
            val = evaluate(v.actual_formula, values)
            break
        except MissingOperand as exc:
            if v.missing_data_rule == 'ZERO' and values.get(exc.name) is None:
                values[exc.name] = 0.0
                continue
            return None, operands, f'Missing data for "{exc.name}"'
        except ZeroDenominator:
            if v.zero_denominator_rule == 'ZERO':
                return 0.0, operands, 'Zero denominator → 0 (rule)'
            return None, operands, 'Zero denominator'
        except FormulaError as exc:
            return None, operands, str(exc)
    else:
        return None, operands, 'Missing data'
    return rounded(val, v.precision, v.rounding), operands, msg


async def inventory_months(db, tender: str) -> dict:
    """{month: (opening, closing, consumption, days)} for one project, from the stock ledger.

    Opening = SUM(signed value) before the period start (= the previous period's closing); closing = SUM(signed value)
    to the period end; consumption = MIN / CTI issues in the period; days = days in the period (to the last movement)."""
    rows = (await db.execute(select(StockLedger.moved_at, StockLedger.signed_value, StockLedger.movement_type,
                                    StockLedger.qty).where(StockLedger.tender_no == tender)
                             .order_by(StockLedger.moved_at))).all()
    if not rows:
        return {}
    first, last = rows[0][0].date(), rows[-1][0].date()
    out = {}
    m = month_start(first)
    while m <= last:
        lo, hi = m, min(month_end(m), last)
        opening = sum(float(v or 0) for at, v, _, _ in rows if at.date() < lo)
        closing = sum(float(v or 0) for at, v, _, _ in rows if at.date() <= hi)
        cons = -sum(float(v or 0) for at, v, mt, q in rows
                    if lo <= at.date() <= hi and (mt or '').upper() in CONSUMPTION_TYPES and float(q or 0) < 0)
        out[m] = (round(opening, 2), round(closing, 2), round(cons, 2), (hi - lo).days + 1)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out


AGE_BUCKETS = (('b0_7', 0, 7), ('b8_15', 8, 15), ('b16_30', 16, 30), ('b31_60', 31, 60), ('b_gt60', 61, 10 ** 9))


async def build_hindrance_area(db, today: date | None = None) -> int:
    """Rebuild this month's open-hindrance snapshot (table hindrance_area) from the WC Consumer Exception Form groups.

    Open = Installation-type exceptions (Is Active rows only, one consumer once per area and reason - done when the form is
    loaded) whose earliest survey date is on or before the cutoff. Cutoff = today. Earlier months' snapshots are kept, so the
    history builds up month by month. Ageing days = cutoff - earliest survey date of the group."""
    today = today or date.today()
    month = month_start(today)
    from app.db.session import engine
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: HindranceArea.__table__.create(c, checkfirst=True))
    # projects whose form was loaded with its consumer rows already have exact month-by-month snapshots (basis FILE)
    exact = set((await db.scalars(select(HindranceArea.tender_no).where(HindranceArea.basis == 'FILE').distinct())).all())
    await db.execute(delete(HindranceArea).where(HindranceArea.month_start == month, HindranceArea.basis == 'GROUPS'))
    rows = (await db.scalars(select(WcExceptionGroup).where(WcExceptionGroup.etype == 'Installation',
                                                             WcExceptionGroup.first_on.is_not(None),
                                                             WcExceptionGroup.first_on <= today,
                                                             WcExceptionGroup.tender_no.not_in(exact or {''})))).all()
    n = 0
    for g in rows:
        age = max((today - g.first_on).days, 0)
        b = {k: 0 for k, _, _ in AGE_BUCKETS}
        for k, lo, hi in AGE_BUCKETS:
            if lo <= age <= hi:
                b[k] = g.meters
        db.add(HindranceArea(month_start=month, cutoff_date=today, tender_no=g.tender_no, discom=g.discom,
                             circle_code=g.circle_code, division_code=g.division_code, subdivision_code=g.subdivision_code,
                             reason=g.reason, blocked_mi=g.meters, age_meter_days=g.meters * age, max_age_days=age, **b))
        n += 1
    await db.commit()
    return n


async def compute_meter_kpis() -> dict:
    run_ref = f'METER-{uuid.uuid4().hex[:8].upper()}'
    codes = COMM_CODES + INV_CODES + HIND_CODES
    async with SessionLocal() as db:
        hind_rows = await build_hindrance_area(db)
        hind_areas = (await db.scalars(select(HindranceArea))).all()
        kpis = {k.code: k for k in (await db.scalars(select(KPI).where(KPI.code.in_(codes)))).all()}
        versions = pick_versions(list((await db.scalars(select(KpiVersion).where(KpiVersion.kpi_code.in_(codes)))).all()))
        measures = {a.code: {m['name']: m for m in jload(a.measures, [])}
                    for a in (await db.scalars(select(DataApi).where(DataApi.code.in_(list(APIS))))).all()}
        locked = {r.period_start for r in (await db.scalars(select(KpiPeriodLock))).all()}
        areas = (await db.scalars(select(MeterCommArea))).all()
        owners = defaultdict(list)
        for o in (await db.scalars(select(InstallAreaOwner))).all():
            owners[o.employee_id].append(o)
        admin = await db.scalar(select(Employee).where(Employee.username == 'admin'))
        stats = {'run_ref': run_ref, 'people': 0, 'written': 0, 'no_result': 0, 'skipped_locked': 0,
                 'formulas': {c: f'v{v.version_no} {v.status}: {v.actual_formula}' for c, v in sorted(versions.items())},
                 'no_formula': sorted(set(codes) - set(versions))}

        # Non-comm % target <= 2 % for everyone in the report months (only where no manager / admin target is set)
        months = {month_start(a.report_date) for a in areas if a.report_date}
        if 'GEN_010' in kpis:
            now = datetime.utcnow()
            for m in months:
                await db.execute(update(KPITarget).where(
                    KPITarget.kpi_id == kpis['GEN_010'].id, KPITarget.period_start == m,
                    (KPITarget.set_source.is_(None)) | (KPITarget.set_source == 'DUMMY')).values(
                    target_value=NON_COMM_TARGET, set_by_id=admin.id, set_source='DUMMY', set_at=now,
                    remarks='Non-comm % target <= 2 % (KPI definition)'))
            await db.commit()

        # Monthly inventory per project: the dataset the stock-inventory Data API reads.
        inv = {t: await inventory_months(db, t) for t in
               (await db.scalars(select(StockLedger.tender_no).distinct())).all() if t}
        await db.execute(delete(StockInventoryMonth))
        for t, months_ in inv.items():
            for m, (opening, closing, cons, days) in months_.items():
                inv_days = round(((opening + closing) / 2) / (cons / days), 1) if cons > 0 and days else None
                db.add(StockInventoryMonth(month_start=m, tender_no=t, opening_value=opening, closing_value=closing,
                                           consumption_value=cons, days=days, inventory_days=inv_days))
        await db.commit()

        # SATs conducted by month (GEN_002): the meters of the SAT list dated in the month, per area
        # (the meters dated in that month only, not a running total).
        sat_rows = (await db.execute(text(
            "SELECT m.tender_no, ISNULL(w.circle_code,'') c, ISNULL(w.division_code,'') d, ISNULL(w.subdivision_code,'') s, "
            "DATEFROMPARTS(YEAR(m.installed_on), MONTH(m.installed_on), 1) mo, COUNT(DISTINCT m.meter_no) n "
            "FROM mdm_meter m LEFT JOIN wfm_meter_installation w ON w.tender_no = m.tender_no AND w.meter_no = m.meter_no AND w.is_valid = 1 "
            "WHERE NULLIF(LTRIM(RTRIM(m.sat_no)), '') IS NOT NULL AND m.sat_no NOT IN ('#', '#N/A', 'NULL', '0') AND m.installed_on IS NOT NULL "
            "GROUP BY m.tender_no, w.circle_code, w.division_code, w.subdivision_code, YEAR(m.installed_on), MONTH(m.installed_on)"))).all()
        sat_by_tender = defaultdict(list)
        for tn, c, d, s, mo, n in sat_rows:
            sat_by_tender[tn].append((c, d, s, mo, n))
        last_month = max(months) if months else None
        async def write(code, emp_id, m, sums, extra):
            v = versions.get(code)
            if code not in kpis or v is None:
                return
            val, operands, msg = calculate(v, measures, sums)
            ops = {**operands, 'formula': v.actual_formula,
                   'formula_version': f'v{v.version_no} {v.status}' + ('' if v.status == 'PUBLISHED'
                                                                        else ' (awaiting approval)'),
                   **({'message': msg} if msg else {}), **extra}
            if val is None and msg == 'Zero denominator' and code == 'GEN_006':
                msg = 'No consumption (issues to contractors) in this month, so inventory days cannot be worked out'
            await _write(db, kpis[code], v, emp_id, m, val, ops, run_ref, msg)
            stats['written' if val is not None else 'no_result'] += 1

        for emp_id, mine in owners.items():
            stats['people'] += 1
            by_month: dict[date, dict] = defaultdict(lambda: {k: 0 for k in FIELDS})
            dates = defaultdict(set)
            for a in areas:
                if a.report_date and any(inside(a, o) for o in mine):
                    m = month_start(a.report_date)
                    for k in FIELDS:
                        by_month[m][k] += getattr(a, k) or 0
                    dates[m].add(a.report_date)
            for m, f in by_month.items():
                if m in locked:
                    stats['skipped_locked'] += 1
                    continue
                extra = {'report_date': max(dates[m]).isoformat(),
                         'check_never_plus_ever_eq_total': f['never_comm'] + f['comm_ever'] == f['total_mi'],
                         'areas': [f'{o.level}:{o.tender_no}:{o.area_code}' for o in mine]}
                for code in COMM_CODES:
                    if code != 'GEN_002':   # SAT is written month by month below
                        await write(code, emp_id, m, f, extra)
            # open hindrances: the snapshot of each month, summed over the person's areas (zero when the area has none)
            if hind_areas:
                hmonths = sorted({a.month_start for a in hind_areas})
                for m in hmonths:
                    if m in locked:
                        continue
                    f = {k: 0 for k in HIND_FIELDS}
                    cutoff = None
                    for a in hind_areas:
                        if a.month_start == m and any(inside(a, o) for o in mine):
                            for k in HIND_FIELDS:
                                f[k] += getattr(a, k) or 0
                            cutoff = a.cutoff_date
                    extra = {'cutoff_date': (cutoff or max(a.cutoff_date for a in hind_areas if a.month_start == m)).isoformat(),
                             'basis': 'Open Installation exceptions (WC Consumer Exception Form), ageing = cutoff - earliest survey date',
                             'areas': [f'{o.level}:{o.tender_no}:{o.area_code}' for o in mine]}
                    for code in HIND_CODES:
                        await write(code, emp_id, m, f, extra)
            # SAT meters of every month up to the latest report month: the SAT-list meters dated in that month
            if last_month and 'GEN_002' in versions:
                per = defaultdict(int)
                for o in mine:
                    for c, d, s, mo, n in sat_by_tender.get(o.tender_no, []):
                        code = {'PROJECT': None, 'CIRCLE': c, 'DIVISION': d, 'SUBDIVISION': s}[o.level]
                        if o.level == 'PROJECT' or code == o.area_code:
                            per[mo] += n
                if per:
                    m = min(per)
                    while m <= last_month:
                        if m >= date(2025, 4, 1) and m not in locked:
                            await write('GEN_002', emp_id, m, {'sat_count': per.get(m, 0)}, {'basis': 'SAT-list meters dated in the month'})
                        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            # inventory: project owners only
            for t in {o.tender_no for o in mine if o.level == 'PROJECT'} & set(inv):
                for m, (opening, closing, cons, days) in inv[t].items():
                    if m in locked:
                        continue
                    sums = {'opening_value': opening, 'closing_value': closing, 'consumption_value': cons, 'days': days}
                    for code in INV_CODES:
                        await write(code, emp_id, m, sums, {'project': t, 'consumption_types': list(CONSUMPTION_TYPES)})
            await db.commit()
    return stats
