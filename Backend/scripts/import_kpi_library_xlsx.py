"""Import the Genus KPI Library workbook into the KPI Library as published KPIs and enable them in the
KPI Access Master for the chosen designations.

Workbook columns (sheet "KPI Library"):
    KPI Code, KPI Name, Definition, Formula, Data Source, UoM, Parent KPI Code, Accountability, Frequency,
    Horizontal Aggregation, Vertical Aggregation, Polarity, LL, UL

What it writes:
  * kl_kpi_version  - version 1 of each KPI, status PUBLISHED, every column of the sheet kept
                      (the original wording of Data Source / aggregations is kept in Remarks).
  * kpi_master      - the published KPI (what scorecards, dashboards and the KPI Access Master use).
  * kpi_designation - KPI Access Master ticks: a KPI is enabled for a designation when the sheet's
                      Accountability names it AND the designation is in --designations (default CPM,CI,SDI).
                      "Not in Scorecard" sub-KPIs are not ticked.
  * kl_audit        - one IMPORTED entry per KPI.

Running it again updates the same rows (no duplicates) and only adds missing ticks; ticks set later in the
KPI Access Master are not removed.

Run from the Backend folder:

    python scripts/import_kpi_library_xlsx.py "C:\\path\\Genus KPI Library.xlsx" [--designations CPM,CI,SDI]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import asyncio
import re
from datetime import date, datetime, timezone
from decimal import Decimal

import openpyxl
from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.entities import KPI, Designation, Frequency, KPIDesignation, Polarity
from app.models.kpi_library import KpiLibraryAudit, KpiVersion

SHEET = 'KPI Library'
ACTOR = 'KPI Library import'

H_AGG = {'sum': 'SUM', 'average': 'AVERAGE', 'as on date': 'LAST', 'formula based': 'RATIO_OF_SUMS'}
V_AGG = {'sum': 'SUM', 'average': 'AVERAGE', 'derived from sub-kpis': 'RATIO_OF_SUMS', 'formula based': 'RATIO_OF_SUMS'}
FREQ = {'daily': 'DAILY', 'weekly': 'WEEKLY', 'monthly': 'MONTHLY', 'quarterly': 'QUARTERLY', 'yearly': 'YEARLY', 'annual': 'YEARLY'}
# Accountability wording in the sheet -> designation code in designation_master
ROLE_ALIAS = {'STATE HEAD': 'EH', 'CPM': 'CPM', 'CI': 'CI', 'DI': 'DI', 'SDI': 'SDI', 'INSTALLER': 'TECHNICIAN'}
# Category of each scorecard KPI (sub-KPIs take their parent's)
CATEGORY = {
    'GEN_001': 'Installation', 'GEN_002': 'Quality', 'GEN_003': 'Installation', 'GEN_004': 'Quality',
    'GEN_005': 'Compliance', 'GEN_006': 'Operations', 'GEN_007': 'Finance', 'GEN_008': 'Operations',
    'GEN_009': 'Productivity', 'GEN_010': 'Quality', 'GEN_011': 'Quality', 'GEN_012': 'Operations',
}
CODE_TOKEN = re.compile(r'\bGEN_[0-9A-Za-z]+\b')


def clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def code_of(v):
    return v.strip().upper() if v else None


def dec(v):
    return None if v is None or str(v).strip() == '' else Decimal(str(v))


def roles_in(text):
    """'State Head,CPM, CI,DI, Installer' / 'State Head. CPM' -> ['EH', 'CPM', 'CI', 'DI', 'TECHNICIAN']"""
    out = []
    for part in re.split(r'[,.;/]', text or ''):
        key = part.strip().upper()
        if key in ROLE_ALIAS and ROLE_ALIAS[key] not in out:
            out.append(ROLE_ALIAS[key])
    return out


def read_rows(path):
    ws = openpyxl.load_workbook(path, data_only=True)[SHEET]
    rows = list(ws.iter_rows(values_only=True))
    head = [clean(h) for h in rows[0]]
    col = {h: i for i, h in enumerate(head) if h}
    need = ['KPI Code', 'KPI Name', 'Definition', 'Formula', 'Data Source', 'UoM', 'Parent KPI Code', 'Accountability',
            'Frequency', 'Horizontal Aggregation', 'Vertical Aggregation', 'Polarity', 'LL', 'UL']
    missing = [n for n in need if n not in col]
    if missing:
        raise SystemExit(f'Missing column(s) in "{SHEET}": {", ".join(missing)}')
    out = []
    for r in rows[1:]:
        if not clean(r[col['KPI Code']]):
            continue
        out.append({n: r[col[n]] for n in need})
    return out


async def main(path, designations):
    rows = read_rows(path)
    today = date.today()
    first = today.replace(day=1)
    now = datetime.now(timezone.utc)
    by_code = {code_of(clean(r['KPI Code'])): r for r in rows}

    def category(code):
        seen = set()
        while code and code not in CATEGORY and code not in seen:
            seen.add(code)
            code = code_of(clean(by_code.get(code, {}).get('Parent KPI Code')))
        return CATEGORY.get(code, 'Other')

    async with SessionLocal() as db:
        desig = {d.code: d for d in (await db.scalars(select(Designation))).all()}
        unknown = [c for c in designations if c not in desig]
        if unknown:
            raise SystemExit(f'Designation(s) not in the designation master: {", ".join(unknown)}')

        made = updated = ticks = 0
        enabled = {c: [] for c in designations}
        for r in rows:
            code = code_of(clean(r['KPI Code']))
            name = clean(r['KPI Name'])
            formula = clean(r['Formula'])
            formula = CODE_TOKEN.sub(lambda m: m.group(0).upper(), formula) if formula else None
            parent = code_of(clean(r['Parent KPI Code']))
            account = clean(r['Accountability']) or ''
            in_scorecard = 'not in scorecard' not in account.lower()
            polarity = clean(r['Polarity'])
            h_raw, v_raw = clean(r['Horizontal Aggregation']), clean(r['Vertical Aggregation'])
            source = clean(r['Data Source'])
            freq = FREQ.get((clean(r['Frequency']) or 'monthly').lower(), 'MONTHLY')
            remarks = '\n'.join(x for x in [
                f'Data source: {source}' if source else 'Data source: (not given)',
                f'Horizontal aggregation (sheet): {h_raw}' if h_raw else None,
                f'Vertical aggregation (sheet): {v_raw}' if v_raw else None,
                f'Accountability (sheet): {account}' if account else None,
                'Imported from Genus KPI Library.xlsx; map the operands to Data APIs before results are calculated.',
            ] if x)

            v = await db.scalar(select(KpiVersion).where(KpiVersion.kpi_code == code, KpiVersion.version_no == 1))
            if v:
                updated += 1
            else:
                v = KpiVersion(kpi_code=code, version_no=1)
                db.add(v)
                made += 1
            v.status = 'PUBLISHED'
            v.name = name
            v.definition = clean(r['Definition'])
            v.unit = clean(r['UoM']) or '#'
            v.category = category(code)
            v.frequency = freq
            v.effective_from = v.effective_from or first
            v.source_mode = 'FORMULA'
            v.operands = v.operands if v.operands and v.operands != '{}' else '{}'
            v.actual_formula = formula
            v.plan_mode = 'NONE'
            v.direction = 'LOWER' if (polarity or '').endswith('-') else 'HIGHER'
            v.polarity_type = polarity
            v.lower_limit, v.upper_limit = dec(r['LL']), dec(r['UL'])
            v.horizontal_aggregation = H_AGG.get((h_raw or '').lower())
            v.vertical_aggregation = V_AGG.get((v_raw or '').lower())
            v.parent_code = parent
            v.in_scorecard = in_scorecard
            v.remarks = remarks
            v.published_at = v.published_at or now
            v.publication_ref = v.publication_ref or f'IMP-{code}-V1'
            v.publication_error = None
            await db.flush()

            k = await db.scalar(select(KPI).where(KPI.code == code))
            if not k:
                k = KPI(code=code, module_code='KPI', name=name, unit=v.unit,
                        frequency=Frequency(freq), polarity=Polarity.POSITIVE)
                db.add(k)
            k.name, k.description, k.unit = name, v.definition, v.unit
            k.frequency = Frequency(freq)
            k.polarity = Polarity.NEGATIVE if v.direction == 'LOWER' else Polarity.POSITIVE
            k.polarity_type, k.lower_limit, k.upper_limit = polarity, v.lower_limit, v.upper_limit
            k.horizontal_aggregation, k.vertical_aggregation = v.horizontal_aggregation, v.vertical_aggregation
            k.parent_code, k.in_scorecard, k.is_active = parent, in_scorecard, True
            k.accountability = account[:100] or None
            k.formula = (f'Actual = {formula}' if formula else f'Actual = {name} (from {source or "data source to be mapped"})') + '\nPlan = (BLANK)'
            await db.flush()

            if in_scorecard:
                for dc in roles_in(account):
                    if dc not in designations:
                        continue
                    d = desig[dc]
                    if not await db.get(KPIDesignation, {'kpi_id': k.id, 'designation_id': d.id}):
                        db.add(KPIDesignation(kpi_id=k.id, designation_id=d.id))
                        ticks += 1
                    enabled[dc].append(code)

            db.add(KpiLibraryAudit(kpi_code=code, version_id=v.id, actor=ACTOR, action='IMPORTED',
                                   detail=f'v1 published from {Path(path).name}; effective {v.effective_from}'))
        await db.commit()

    print(f'KPI Library: {len(rows)} KPIs ({made} new, {updated} updated), all published as v1.')
    print(f'KPI Access Master: {ticks} tick(s) added.')
    for dc, codes in enabled.items():
        print(f'  {dc}: {", ".join(codes) or "(none)"}')
    await engine.dispose()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('xlsx')
    ap.add_argument('--designations', default='CPM,CI,SDI')
    a = ap.parse_args()
    asyncio.run(main(a.xlsx, [c.strip().upper() for c in a.designations.split(',') if c.strip()]))
