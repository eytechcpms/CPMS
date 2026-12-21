"""Loads the KPI library (GEN_xxx) and the source datasets behind it into the database.

Run standalone:  python scripts/load_kpi_data.py
Also called from scripts/seed.py. Safe to re-run (feed rows are replaced, other rows are upserted).
"""
import sys
import re
import calendar
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import os
from datetime import date, datetime
from decimal import Decimal
import openpyxl
from sqlalchemy import select, delete
from app.db.session import SessionLocal
from app.models.entities import (
    Designation, Employee, KPI, KPIDesignation, KPITarget, KPIAchievement, Frequency, Polarity, CircleMaster,
)
from app.models.kpi_data import (
    MIPlanActual, SATProgress, MeterDevolution, NeverCommRecord, SLAPenalty, WfmMdmSync,
    InvoiceSubmission, InstallerProductivityMonthly, InstallerProductivityDaily,
)

SRC_DIR = Path(os.environ.get('KPI_DATA_DIR') or Path(__file__).resolve().parent.parent / 'data' / 'kpi_source')
FEED = 'KPI_LIBRARY_LOAD'
PROJECT = 'TN95'
CPM_CODE = '106034'
# Library suffix (.1/.2/.3) -> CI employee code and the circle that CI owns
CI_BY_SUFFIX = {'.1': ('109339', 'DAUSA'), '.2': ('108987', 'JCC-SOUTH'), '.3': ('109103', 'JCC-NORTH')}
CIRCLE_TO_SUFFIX = {c: s for s, (_, c) in CI_BY_SUFFIX.items()}
CIRCLE_NAMES = {'DAUSA': 'DAUSA Circle (TN 95)', 'JCC-NORTH': 'JCC-NORTH Circle (TN 95)', 'JCC-SOUTH': 'JCC-SOUTH Circle (TN 95)'}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


def month_start(y, m): return date(y, m, 1)
def month_end(d): return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
def dec(v, places=4): return None if v is None else round(Decimal(str(v)), places)
def to_date(v): return v.date() if isinstance(v, datetime) else v
def circle_code(name): return str(name).strip().upper().replace('_', '-').replace(' ', '-')
def month_from_text(txt, year=2026): return month_start(year, MONTHS[txt.strip().lower()[:3]])


def rows_of(path, sheet):
    wb = openpyxl.load_workbook(SRC_DIR / path, data_only=True)
    return [list(r) for r in wb[sheet].iter_rows(values_only=True)]


# ---------------------------------------------------------------- KPI library
def parse_library():
    out = []
    for r in rows_of('KPI library Demo.xlsx', 'KPI Library')[1:]:
        if not r[0]:
            continue
        code, name, definition, formula, uom, acct, freq, hagg, vagg, ptype, ll, ul = r[:12]
        sub = re.match(r'^(GEN_\d+)[ab](\.\d+)?$', code)
        out.append(dict(
            code=code, name=name, description=definition, formula=formula, unit=uom,
            accountability=acct, frequency=Frequency[freq.upper()],
            horizontal_aggregation=hagg, vertical_aggregation=vagg, polarity_type=ptype,
            polarity=Polarity.POSITIVE if ptype.endswith('+') else Polarity.NEGATIVE,
            lower_limit=dec(ll), upper_limit=dec(ul),
            in_scorecard=acct != 'Not in Scorecard',
            scope='CI' if '.' in code else 'CPM',
            parent_code=(sub.group(1) + (sub.group(2) or '')) if sub else None,
        ))
    return out


def owner_code(kpi):
    if kpi['scope'] == 'CPM':
        return CPM_CODE
    return CI_BY_SUFFIX['.' + kpi['code'].split('.')[1]][0]


# ---------------------------------------------------------------- source parsers
def parse_mi_plan():
    rows = rows_of('MI PLan vs actual.xlsx', 'Sheet1')
    months = [to_date(rows[2][i]) for i in (4, 7, 10)]
    out = []
    for r in rows[4:]:
        if not r[2]:
            continue
        for i, m in zip((4, 7, 10), months):
            out.append(dict(project=PROJECT, circle_code=circle_code(r[2]), ci_name=str(r[3]).strip(),
                            month_start=m, plan=int(r[i]), actual=int(r[i + 1]), is_mtd=m.month == 11))
    return out


def parse_sat():
    r = rows_of('KPI processed data for demo.xlsx', '2. SAT')[2]
    return [dict(project=PROJECT, month_start=m, plan=int(r[i]), actual=int(r[i + 1]), cumulative=int(r[i + 2]))
            for m, i in ((month_start(2026, 8), 1), (month_start(2026, 9), 4), (month_start(2026, 10), 7))]


def parse_devolution():
    out, cur = [], None
    for r in rows_of('KPI processed data for demo.xlsx', '3. Old Meter Devolution'):
        t = re.search(r'\((\w{3}) Month\)', str(r[0] or ''))
        if t:
            cur = month_from_text(t.group(1))
        elif cur and r[2] in ('DT meter', 'Consumer meter', 'Total'):
            out.append(dict(project=PROJECT, month_start=cur, meter_type=r[2], cumulative_mi=int(r[3]),
                            nsc_installed=None if r[4] is None else int(r[4]), scope=int(r[5]),
                            devolved=int(r[6]), gap=int(r[7])))
    return out


def parse_never_comm():
    out, cur = [], None
    for r in rows_of('KPI processed data for demo.xlsx', '4. Never Comm'):
        t = re.match(r"Never-Comm in (\w{3})'", str(r[0] or ''))
        if t:
            cur = month_from_text(t.group(1))
        elif cur and r[0] == 1 and isinstance(r[2], (int, float)):
            out.append(dict(project=PROJECT, month_start=cur, total_cases=int(r[2]), age_3_30=int(r[3]),
                            age_30_60=int(r[4]), age_60_90=int(r[5]), age_90_180=int(r[6]), age_gt_180=int(r[7]),
                            cumulative_mi=int(r[9]), percent=Decimal(str(r[10]))))
    return out


def parse_sla():
    rows = rows_of('KPI processed data for demo.xlsx', '6. SLA Penalties to process')
    cols = {circle_code(c): None for c in ('DAUSA', 'JCC-NORTH', 'JCC-SOUTH')}
    block_cols = [(month_start(2026, 6), 7), (month_start(2026, 7), 11), (month_start(2026, 8), 15)]
    out = []
    for r in rows[2:]:
        if not isinstance(r[0], int) or not r[1]:
            continue
        req = f'{r[2] * 100:g}%' if isinstance(r[2], (int, float)) else str(r[2]).replace('\n', ' ').strip()
        base = dict(sl_no=r[0], data_type=' '.join(str(r[1]).split()), requirement=req,
                    time_duration=' '.join(str(r[3]).split()) if r[3] else None,
                    penalty_calculation=' '.join(str(r[4]).split()) if r[4] else None,
                    penalty_rule=' '.join(str(r[5]).split()) if r[5] else None, max_penalty=dec(r[6]))
        for m, c0 in block_cols:
            for k, circle in enumerate(cols):
                out.append(dict(base, month_start=m, circle_code=circle, penalty_pct=dec(r[c0 + k])))
    return out


def parse_wfm_mdm():
    out, as_on = [], None
    for r in rows_of('KPI processed data for demo.xlsx', '9. WFM - MDM Gap'):
        t = re.search(r"Tracker\s*-\s*(\d{1,2})\D*?([A-Za-z]+)'\s*(\d{4})", str(r[0] or ''))
        if t:
            as_on = date(int(t.group(3)), MONTHS[t.group(2).lower()[:3]], int(t.group(1)))
        elif as_on and r[1] in ('All Meters', 'WC', 'DT', 'HT', 'LT') and isinstance(r[2], int):
            out.append(dict(as_on_date=as_on, package='TN95', meter_type=r[1], meters_wfm=r[2], l1_approved=r[3],
                            l2_approved=r[4], meters_mdm=r[5], gap_l2=r[6], gap_wfm_mdm=r[2] - r[5]))
    return out


def parse_invoice():
    rows = rows_of('KPI processed data for demo.xlsx', '11. Invoice Submit')
    months = [month_from_text(str(h).strip().rstrip('.')) for h in rows[0][3:12]]
    out = []
    for r in rows[1:]:
        if not r[1]:
            continue
        for m, v in zip(months, r[3:12]):
            out.append(dict(project=PROJECT, circle_code=circle_code(r[1]), ci_name=str(r[2]).strip(), month_start=m,
                            submitted=str(v).strip() in ('1', 'Yes'), raw_value=str(v).strip()))
    return out


def parse_productivity():
    monthly = []
    for r in rows_of('Per man productivity.xlsx', 'Monthly Detail')[4:]:
        if not isinstance(r[0], datetime):
            continue
        monthly.append(dict(month_start=to_date(r[0]), scope=circle_code(r[1]), role_owner=r[2], coverage=r[3],
                            valid_mi=int(r[4]), installer_days=int(r[5]), activity_days=int(r[6]), days_used=int(r[8]),
                            avg_active_installers=dec(r[9]), mi_per_person=dec(r[10]), mi_per_installer_day=dec(r[11])))
    daily = []
    for r in rows_of('Per man productivity.xlsx', 'Daily Inputs')[4:]:
        if not isinstance(r[0], datetime):
            continue
        daily.append(dict(work_date=to_date(r[0]), scope=circle_code(r[1]), source_rows=int(r[2]),
                          missing_response_id=int(r[3]), duplicate_response_id=int(r[4]), unusable_installer_id=int(r[5]),
                          installer_days=int(r[6]), valid_mi=int(r[8]), activity_flag=bool(r[9])))
    return monthly, daily


# ---------------------------------------------------------------- loader
async def load(db):
    emp = {e.employee_code: e for e in (await db.scalars(select(Employee))).all()}
    missing = [c for c in [CPM_CODE] + [v[0] for v in CI_BY_SUFFIX.values()] if c not in emp]
    if missing:
        raise SystemExit(f'Employees not found {missing}; run scripts/seed.py first.')
    cpm_desig = await db.scalar(select(Designation).where(Designation.code == 'CPM'))
    ci_desig = await db.scalar(select(Designation).where(Designation.code == 'CI'))

    # 1. Remove placeholder K001-K032 KPIs
    old_ids = list((await db.scalars(select(KPI.id).where(KPI.code.like('K0%')))).all())
    if old_ids:
        old_targets = select(KPITarget.id).where(KPITarget.kpi_id.in_(old_ids))
        await db.execute(delete(KPIAchievement).where(KPIAchievement.target_id.in_(old_targets)))
        await db.execute(delete(KPITarget).where(KPITarget.kpi_id.in_(old_ids)))
        await db.execute(delete(KPIDesignation).where(KPIDesignation.kpi_id.in_(old_ids)))
        await db.execute(delete(KPI).where(KPI.id.in_(old_ids)))

    # 2. KPI library
    kpis = {}
    for k in parse_library():
        row = await db.scalar(select(KPI).where(KPI.code == k['code']))
        fields = {f: v for f, v in k.items() if f != 'code'}
        if row:
            for f, v in fields.items():
                setattr(row, f, v)
        else:
            row = KPI(code=k['code'], module_code='KPI', **fields)
            db.add(row)
        await db.flush()
        kpis[k['code']] = row
        desig = cpm_desig if k['scope'] == 'CPM' else ci_desig
        if desig and not await db.get(KPIDesignation, {'kpi_id': row.id, 'designation_id': desig.id}):
            db.add(KPIDesignation(kpi_id=row.id, designation_id=desig.id))

    # 3. Raw datasets (replaced on every run)
    mi, sat, dev, nc, sla = parse_mi_plan(), parse_sat(), parse_devolution(), parse_never_comm(), parse_sla()
    wfm, inv = parse_wfm_mdm(), parse_invoice()
    prod_m, prod_d = parse_productivity()
    for model, data in ((MIPlanActual, mi), (SATProgress, sat), (MeterDevolution, dev), (NeverCommRecord, nc),
                        (SLAPenalty, sla), (WfmMdmSync, wfm), (InvoiceSubmission, inv),
                        (InstallerProductivityMonthly, prod_m), (InstallerProductivityDaily, prod_d)):
        await db.execute(delete(model))
        db.add_all([model(**d) for d in data])
    await db.flush()

    # 4. KPI targets + achievements derived from the datasets
    await db.execute(delete(KPIAchievement).where(KPIAchievement.source == FEED))
    counts = {'targets': 0, 'achievements': 0}

    async def put(code, emp_code, m_start, plan, actual, ach_date=None, remarks=''):
        kpi = kpis[code]
        t = await db.scalar(select(KPITarget).where(
            KPITarget.kpi_id == kpi.id, KPITarget.employee_id == emp[emp_code].id,
            KPITarget.period_start == m_start, KPITarget.period_end == month_end(m_start)))
        if not t:
            t = KPITarget(kpi_id=kpi.id, employee_id=emp[emp_code].id, period_start=m_start, period_end=month_end(m_start))
            db.add(t)
        t.target_value = dec(plan)
        await db.flush()
        db.add(KPIAchievement(target_id=t.id, achievement_date=ach_date or month_end(m_start),
                              actual_value=dec(actual), source=FEED, remarks=remarks or None))
        counts['targets'] += 1
        counts['achievements'] += 1

    # GEN_001 Meter Installation: CI rows, CPM = sum of CIs
    cpm_mi = {}
    for r in mi:
        sfx = CIRCLE_TO_SUFFIX[r['circle_code']]
        ach = date(2026, 11, 24) if r['is_mtd'] else None
        rem = f"{r['circle_code']} MI plan vs actual" + (' (MTD)' if r['is_mtd'] else '')
        await put(f'GEN_001{sfx}', CI_BY_SUFFIX[sfx][0], r['month_start'], r['plan'], r['actual'], ach, rem)
        p, a = cpm_mi.get(r['month_start'], (0, 0))
        cpm_mi[r['month_start']] = (p + r['plan'], a + r['actual'])
    for m, (p, a) in cpm_mi.items():
        await put('GEN_001', CPM_CODE, m, p, a, date(2026, 11, 24) if m.month == 11 else None,
                  'Sum of CI MI plan / actual' + (' (MTD)' if m.month == 11 else ''))

    for r in sat:
        await put('GEN_002', CPM_CODE, r['month_start'], r['plan'], r['actual'], None,
                  f"SAT reports submitted to Discom; cumulative {r['cumulative']}")

    for r in dev:
        if r['meter_type'] == 'Total':
            await put('GEN_003', CPM_CODE, r['month_start'], r['scope'], r['devolved'], None,
                      f"Devolution scope {r['scope']} (excl. NSC), gap {r['gap']}")

    for r in nc:
        m = r['month_start']
        pct = Decimal(r['total_cases']) / Decimal(r['cumulative_mi']) * 100
        await put('GEN_004', CPM_CODE, m, 2, pct, None, 'Never-Comm cases / total MI')
        await put('GEN_004a', CPM_CODE, m, None, r['total_cases'], None, 'Never-Comm cases (cumulative)')
        await put('GEN_004b', CPM_CODE, m, None, r['cumulative_mi'], None, 'Total MI (cumulative)')

    sla_by_month = {}
    for r in sla:
        sla_by_month.setdefault(r['month_start'], {}).setdefault(r['circle_code'], Decimal(0))
        sla_by_month[r['month_start']][r['circle_code']] += r['penalty_pct']
    for m, per_circle in sla_by_month.items():
        avg = sum(per_circle.values()) / len(per_circle)
        await put('GEN_005', CPM_CODE, m, 3, avg, None,
                  'Average SLA penalty across circles: ' + ', '.join(f'{c} {v}' for c, v in per_circle.items()))

    for r in wfm:
        if r['meter_type'] == 'All Meters':
            m = month_start(r['as_on_date'].year, r['as_on_date'].month)
            d = r['as_on_date']
            await put('GEN_008', CPM_CODE, m, 0, r['gap_wfm_mdm'], d, f'WFM - MDM as on {d}')
            await put('GEN_008a', CPM_CODE, m, None, r['meters_wfm'], d, f'Meters in WFM as on {d}')
            await put('GEN_008b', CPM_CODE, m, None, r['meters_mdm'], d, f'Meters in MDM as on {d}')

    for r in prod_m:
        ach = date(2026, 11, 24) if r['coverage'] == 'MTD' else None
        rem = f"{r['scope']} {r['coverage']}: {r['valid_mi']} valid MI / {r['avg_active_installers']} avg active installers"
        if r['scope'] == PROJECT:
            await put('GEN_009', CPM_CODE, r['month_start'], None, r['mi_per_person'], ach, rem)
            await put('GEN_009a', CPM_CODE, r['month_start'], None, r['avg_active_installers'], ach, rem)
        else:
            sfx = CIRCLE_TO_SUFFIX[r['scope']]
            await put(f'GEN_009{sfx}', CI_BY_SUFFIX[sfx][0], r['month_start'], None, r['mi_per_person'], ach, rem)
            await put(f'GEN_009a{sfx}', CI_BY_SUFFIX[sfx][0], r['month_start'], None, r['avg_active_installers'], ach, rem)

    # 5. Align employee sections and circle cards with the real circles
    emp[CPM_CODE].section = 'TN 95 Project Head (JVVNL)'
    nov = {r['circle_code']: r for r in mi if r['month_start'].month == 11}
    for sfx, (code, circle) in CI_BY_SUFFIX.items():
        emp[code].section = CIRCLE_NAMES[circle]
        cm = await db.scalar(select(CircleMaster).where(CircleMaster.lead_employee_id == emp[code].id))
        if cm and circle in nov:
            cm.name = CIRCLE_NAMES[circle]
            cm.target_mtd, cm.actual_mtd = nov[circle]['plan'], nov[circle]['actual']
            cm.run_rate_percent = dec(nov[circle]['actual'] / nov[circle]['plan'] * 100, 2)

    await db.commit()
    return {
        'kpis': len(kpis), 'kpi_targets': counts['targets'], 'kpi_achievements': counts['achievements'],
        'mi_plan_actual': len(mi), 'sat_progress': len(sat), 'meter_devolution': len(dev), 'never_comm': len(nc),
        'sla_penalty': len(sla), 'wfm_mdm_sync': len(wfm), 'invoice_submission': len(inv),
        'installer_productivity_monthly': len(prod_m), 'installer_productivity_daily': len(prod_d),
    }


async def main():
    async with SessionLocal() as db:
        for k, v in (await load(db)).items():
            print(f'{k:34s}{v}')


if __name__ == '__main__':
    asyncio.run(main())
