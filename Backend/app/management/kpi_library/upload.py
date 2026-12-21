"""KPI Library bulk upload (US-KL-07): template, structural + business validation, staging and error report."""
import hashlib
import io
import json
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
import asyncio
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select

from app.models.kpi_library import KpiVersion, KpiUploadBatch
from app.management.kpi_library.service import (
    KpiLibraryService, FIELDS, CATEGORIES, UNITS, POLARITY_TYPES, H_AGGS, V_AGGS, ROUNDING, DATA_RULES, DIRECTIONS,
    EDITABLE_STATUSES, OPEN_STATUSES, definition_hash, field_value, CODE_RE,
)
from app.management.kpi_library.engine import jload
from app.models.entities import Frequency

TEMPLATE_VERSION = 'KL-2.0'
SUPPORTED_VERSIONS = {'KL-1.0', 'KL-2.0'}
SHEET = 'KPI Library'
# (header, field key, required, help)
COLUMNS = [
    ('KPI Code', 'kpi_code', True, 'Unique, stable code e.g. GEN_010. Existing codes create a revision.'),
    ('KPI Name', 'name', True, 'Display name'),
    ('Definition', 'definition', True, 'What is measured'),
    ('Unit', 'unit', True, ', '.join(UNITS)),
    ('Category', 'category', True, ', '.join(CATEGORIES)),
    ('Owner Employee Code', 'owner_code', True, 'Employee code of the KPI owner (accountable)'),
    ('Frequency', 'frequency', True, ', '.join(f.value for f in Frequency)),
    ('Effective From', 'effective_from', True, 'YYYY-MM-DD'),
    ('Source Mode', 'source_mode', True, 'FORMULA or ROLLUP'),
    ('Operands (JSON)', 'operands', False, '{"mi_actual": {"api": "mi-plan-actual", "measure": "actual", "group": "DAUSA", "rollup": "SUM"}}'),
    ('Plan Mode', 'plan_mode', True, 'FORMULA, CONSTANT or NONE'),
    ('Plan Constant', 'plan_constant', False, 'Number when Plan Mode = CONSTANT'),
    ('Plan Formula', 'plan_formula', False, 'Expression over operands'),
    ('Actual Formula', 'actual_formula', False, 'Expression over operands, e.g. nc_cases / total_mi * 100'),
    ('Precision', 'precision', False, '0-6 decimals (default 2)'),
    ('Rounding', 'rounding', False, ', '.join(ROUNDING)),
    ('Missing Data Rule', 'missing_data_rule', False, ', '.join(c for c, _ in DATA_RULES)),
    ('Zero Denominator Rule', 'zero_denominator_rule', False, ', '.join(c for c, _ in DATA_RULES)),
    ('Direction', 'direction', True, ', '.join(c for c, _ in DIRECTIONS)),
    ('Polarity Type', 'polarity_type', True, ', '.join(POLARITY_TYPES)),
    ('Lower Limit', 'lower_limit', False, 'Ratio, e.g. 0.9'),
    ('Upper Limit', 'upper_limit', False, 'Ratio, e.g. 1'),
    ('Floor %', 'floor_value', False, 'Minimum achievement %'),
    ('Cap %', 'cap_value', False, 'Maximum achievement %'),
    ('Horizontal Aggregation', 'horizontal_aggregation', True, ', '.join(H_AGGS)),
    ('Vertical Aggregation', 'vertical_aggregation', False, ', '.join(V_AGGS)),
    ('Parent KPI', 'parent_code', False, 'Parent KPI code for roll-ups'),
    ('Contribution %', 'contribution_pct', False, 'Weight in parent (weighted composites must total 100)'),
    ('In Scorecard (Y/N)', 'in_scorecard', False, 'Y or N (default Y)'),
    ('Revision Reason', 'revision_reason', False, 'Required when the code already exists'),
]
HEADER_TO_KEY = {h.lower(): k for h, k, _, _ in COLUMNS}
GUIDANCE = {
    'kpi_code': 'Use a unique code (letters, digits, _ . -) and keep it stable across versions.',
    'owner_id': 'Use the employee code of an active employee from Employee Master.',
    'operands': 'Reference an active Data API and one of its measures; see Admin → Data APIs.',
    'actual_formula': 'Use operand names, numbers and + - * / with min/max/abs/round/safe_div/coalesce/if_.',
    'plan_formula': 'Use operand names, numbers and + - * / with the supported functions.',
    'parent_code': 'Point to an existing KPI code and avoid circular links.',
    'upper_limit': 'Make sure the lower limit is not above the upper limit.',
    'cap_value': 'The cap must be at least the floor.',
    'effective_from': 'Use a date after the current published version (YYYY-MM-DD).',
    'revision_reason': 'Explain why the existing KPI is being revised.',
}


# ---- The "Genus KPI Library" workbook layout (the 14-column sheet the business maintains) -------------------------
# (header, required, help). Everything the sheet does not carry (owner, effective date, category, plan, rounding, ...)
# is taken from the KPI's current version when it already exists, else defaulted - see _genus_rec / _merge_genus.
GENUS_COLUMNS = [
    ('KPI Code', True, 'Unique, stable code e.g. GEN_010'),
    ('KPI Name', True, 'Display name'),
    ('Definition', False, 'What is measured (the KPI name is used when blank)'),
    ('Formula', False, 'Over other KPI codes, e.g. GEN_004a / GEN_004b. Blank for a KPI that is read from a source'),
    ('Data Source', False, 'WFM, HES, MDMS, Manual Excel, Calculated from sub-kpis (information)'),
    ('UoM', True, ', '.join(UNITS)),
    ('Parent KPI Code', False, 'Parent KPI code for roll-ups; blank for a top-level KPI'),
    ('Accountability', False, 'Who is accountable, e.g. State Head, CPM, CI, DI, Installer. "Not in Scorecard" keeps it out of scorecards'),
    ('Frequency', True, ', '.join(f.value.title() for f in Frequency)),
    ('Horizontal Aggregation', True, 'Over time: Sum, Average, As on date (last value), Formula Based'),
    ('Vertical Aggregation', False, 'Up the hierarchy: Sum, Average, Derived from Sub-kpis, Formula based'),
    ('Polarity', True, ', '.join(POLARITY_TYPES)),
    ('LL', False, 'Lower limit as a ratio of plan, e.g. 0.9'),
    ('UL', False, 'Upper limit as a ratio of plan, e.g. 1'),
]
GENUS_HEADERS = {h.lower(): h for h, _, _ in GENUS_COLUMNS}
H_MAP = {'sum': 'SUM', 'average': 'AVERAGE', 'avg': 'AVERAGE', 'as on date': 'LAST', 'last': 'LAST', 'first': 'FIRST',
         'formula based': 'RATIO_OF_SUMS', 'ratio of sums': 'RATIO_OF_SUMS'}
V_MAP = {'sum': 'SUM', 'average': 'AVERAGE', 'avg': 'AVERAGE', 'none': 'NONE', 'derived from sub-kpis': 'RATIO_OF_SUMS',
         'derived from sub kpis': 'RATIO_OF_SUMS', 'formula based': 'RATIO_OF_SUMS', 'ratio of sums': 'RATIO_OF_SUMS'}
SOFT_FOR_NEW = ('operands', 'actual_formula', 'plan_formula', 'plan_constant')  # finished in the KPI Library after staging


def is_genus_layout(headers: list[str]) -> bool:
    return 'polarity' in headers and 'uom' in headers


def _pick(value, options, default=None):
    """The option equal to value, ignoring case and spacing; else default (None -> the raw value, so validation shows it)."""
    t = re.sub(r'\s+', ' ', str(value or '')).strip().lower()
    for o in options:
        if str(o).lower() == t:
            return o
    return default if default is not None else (str(value).strip() if value not in (None, '') else None)


def _genus_rec(raw: dict) -> dict:
    """One row of the Genus sheet (lower-case header -> cell) as the upload's field names."""
    def txt(k):
        v = raw.get(k)
        return re.sub(r'\s+', ' ', str(v)).strip() if v not in (None, '') and str(v).strip() else None
    code = (txt('kpi code') or '').upper()
    polarity = _pick(raw.get('polarity'), POLARITY_TYPES)
    pol = str(polarity or '')
    h = txt('horizontal aggregation')
    v = txt('vertical aggregation')
    acc = (txt('accountability') or '')
    formula = txt('formula')
    return {
        'kpi_code': code, 'name': txt('kpi name'), 'definition': txt('definition') or txt('kpi name'),
        'unit': _pick(raw.get('uom'), UNITS), 'parent_code': (txt('parent kpi code') or '').upper() or None,
        'frequency': (txt('frequency') or '').upper() or None,
        'horizontal_aggregation': H_MAP.get((h or '').lower(), (h or '').upper().replace(' ', '_') or None),
        'vertical_aggregation': V_MAP.get((v or '').lower(), 'NONE' if not v else v.upper().replace(' ', '_')),
        'polarity_type': polarity, 'direction': 'LOWER' if pol.endswith('-') else 'HIGHER',
        'lower_limit': txt('ll'), 'upper_limit': txt('ul'),
        'in_scorecard': 'N' if 'not in scorecard' in acc.lower() else 'Y',
        'actual_formula': formula, '_formula': bool(formula), '_data_source': txt('data source'),
        '_accountability': acc or None,
    }


def _merge_genus(rec: dict, base: KpiVersion | None, emps_by_id: dict, me_code: str) -> dict:
    """The file's values over the KPI's current version (so a revision keeps its owner, operands, plan and rounding),
    or over sensible defaults for a new KPI."""
    out = {}
    if base is not None:
        for k, _, _ in FIELDS:
            out[k] = field_value(base, k)
        out['operands'] = json.dumps(out.get('operands') or {})
        owner = emps_by_id.get(base.owner_id)
        out['owner_code'] = owner.employee_code if owner else me_code
        out['in_scorecard'] = 'Y' if out.get('in_scorecard') else 'N'
        out['effective_from'] = max(date.today(), (base.effective_from or date.today()) + timedelta(days=1)).isoformat()
    else:
        out.update({'category': 'Other', 'owner_code': me_code, 'effective_from': date.today().isoformat(),
                    'source_mode': 'FORMULA', 'operands': '{}', 'plan_mode': 'NONE', 'precision': 2, 'rounding': 'HALF_UP',
                    'missing_data_rule': 'NO_RESULT', 'zero_denominator_rule': 'NO_RESULT'})
    for k, val in {'category': 'Other', 'precision': 2, 'rounding': 'HALF_UP', 'missing_data_rule': 'NO_RESULT',
                   'zero_denominator_rule': 'NO_RESULT'}.items():
        if out.get(k) in (None, ''):
            out[k] = val
    for k, val in rec.items():
        if k.startswith('_') or val is None:
            continue
        if k == 'actual_formula' and not rec.get('_formula'):
            continue
        out[k] = val
    if rec.get('_formula'):
        out['source_mode'] = 'ROLLUP'      # a formula over other KPI codes is a roll-up of those KPIs
        if out.get('vertical_aggregation') in (None, 'NONE'):
            out['vertical_aggregation'] = 'RATIO_OF_SUMS'
    elif base is None:
        out['source_mode'] = 'FORMULA'
    if base is not None and rec.get('revision_reason') is None:
        out['revision_reason'] = 'Updated from the Genus KPI Library sheet'
    return out


def _hdr_fill(ws, row=1):
    for c in ws[row]:
        c.font = Font(bold=True, color='0B3558')
        c.fill = PatternFill('solid', fgColor='BAE3F7')
        c.alignment = Alignment(wrap_text=True, vertical='center')


def build_template() -> bytes:
    """The template is the Genus KPI Library sheet layout (14 columns); the older 29-column layout still uploads."""
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append([h for h, _, _ in GENUS_COLUMNS])
    _hdr_fill(ws)
    for i, (h, req, help_) in enumerate(GENUS_COLUMNS, start=1):
        ws.cell(row=1, column=i).comment = Comment(('Required. ' if req else '') + help_, 'Genus')
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = {
            'KPI Name': 30, 'Definition': 40, 'Formula': 30, 'Accountability': 30, 'Data Source': 22}.get(h, 16)
    ws.append(['GEN_900', 'Sample KPI', 'What this KPI measures', None, 'WFM', '#', None, 'CPM, CI, DI', 'Monthly', 'Sum', 'Sum',
               'Achievement+', 0, 1])
    ws.append(['GEN_901', 'Sample ratio KPI', 'Percentage of GEN_901a in GEN_900', 'GEN_901a / GEN_900', 'Calculated from sub-kpis',
               '%', None, 'CPM', 'Monthly', 'Formula Based', 'Derived from Sub-kpis', 'Limit Loss-', 0.9, 1])
    ws.append(['GEN_901a', 'Sample sub-KPI', 'Count behind GEN_901', None, 'HES', '#', 'GEN_901', 'Not in Scorecard', 'Monthly',
               'As on date', 'Sum', 'Limit Loss-', 0.9, 1])
    lists = {'UoM': UNITS, 'Frequency': [f.value.title() for f in Frequency], 'Polarity': POLARITY_TYPES,
             'Horizontal Aggregation': ['Sum', 'Average', 'As on date', 'Formula Based'],
             'Vertical Aggregation': ['Sum', 'Average', 'Derived from Sub-kpis', 'Formula based']}
    for i, (h, _, _) in enumerate(GENUS_COLUMNS, start=1):
        if h in lists:
            dv = DataValidation(type='list', formula1='"' + ','.join(lists[h]) + '"', allow_blank=True)
            col = ws.cell(row=1, column=i).column_letter
            dv.add(f'{col}2:{col}500')
            ws.add_data_validation(dv)
    ws.freeze_panes = 'C2'
    about = wb.create_sheet('About')
    about.append(['Template Version', TEMPLATE_VERSION])
    about.append(['Generated', datetime.now().strftime('%Y-%m-%d %H:%M')])
    about.append(['Note', 'Uploading stages DRAFT versions only. Nothing is published from a file. Replace the three sample '
                         'rows with your KPIs. For a KPI that already exists, the owner, plan, operands and rounding stay as they '
                         'are and only the columns in this sheet change (give it a row with the same KPI Code).'])
    about.column_dimensions['A'].width, about.column_dimensions['B'].width = 20, 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_template_v1() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append([h + (' *' if req else '') for h, _, req, _ in COLUMNS])
    _hdr_fill(ws)
    for i, (h, key, req, help_) in enumerate(COLUMNS, start=1):
        ws.cell(row=1, column=i).comment = Comment(help_, 'Genus')
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 34 if key in ('operands', 'actual_formula') else 18
    ws.append(['GEN_900', 'Sample - SAT on-time %', 'On-time SATs as % of SATs due', '%', 'Quality', '106034', 'MONTHLY',
               date.today().replace(day=1).isoformat(), 'FORMULA',
               json.dumps({'sat_done': {'api': 'sat-progress', 'measure': 'actual'}, 'sat_due': {'api': 'sat-progress', 'measure': 'plan'}}),
               'CONSTANT', 95, None, 'sat_done / sat_due * 100', 2, 'HALF_UP', 'NO_RESULT', 'NO_RESULT', 'HIGHER',
               'Achievement+', 0, 1, None, None, 'RATIO_OF_SUMS', 'NONE', None, None, 'N', None])
    lists = {'unit': UNITS, 'category': CATEGORIES, 'frequency': [f.value for f in Frequency], 'source_mode': ['FORMULA', 'ROLLUP'],
             'plan_mode': ['FORMULA', 'CONSTANT', 'NONE'], 'rounding': ROUNDING,
             'missing_data_rule': [c for c, _ in DATA_RULES], 'zero_denominator_rule': [c for c, _ in DATA_RULES],
             'direction': [c for c, _ in DIRECTIONS], 'polarity_type': POLARITY_TYPES, 'horizontal_aggregation': H_AGGS,
             'vertical_aggregation': V_AGGS, 'in_scorecard': ['Y', 'N']}
    for i, (_, key, _, _) in enumerate(COLUMNS, start=1):
        if key in lists:
            dv = DataValidation(type='list', formula1='"' + ','.join(lists[key]) + '"', allow_blank=True)
            col = ws.cell(row=1, column=i).column_letter
            dv.add(f'{col}2:{col}500')
            ws.add_data_validation(dv)
    ws.freeze_panes = 'C2'
    about = wb.create_sheet('About')
    about.append(['Template Version', TEMPLATE_VERSION])
    about.append(['Generated', datetime.now().strftime('%Y-%m-%d %H:%M')])
    about.append(['Note', 'Uploading stages DRAFT versions only. Nothing is published from a file.'])
    about.column_dimensions['A'].width, about.column_dimensions['B'].width = 20, 70
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip() or None
    return v


class KpiUploadService:
    def __init__(self, lib: KpiLibraryService):
        self.lib, self.db = lib, lib.db

    def _structural(self, file_name: str, content: bytes):
        if not content:
            return None, None, [{'row': None, 'kpi_code': None, 'field': 'file', 'rule': 'The file is empty.', 'severity': 'ERROR',
                                 'guidance': 'Choose the filled template.'}]
        if not (file_name or '').lower().endswith('.xlsx'):
            return None, None, [{'row': None, 'kpi_code': None, 'field': 'file', 'rule': 'Only .xlsx templates are supported.',
                                 'severity': 'ERROR', 'guidance': 'Download the template and save it as Excel (.xlsx).'}]
        try:
            wb = load_workbook(io.BytesIO(content), data_only=True)
        except Exception:
            return None, None, [{'row': None, 'kpi_code': None, 'field': 'file', 'rule': 'The file cannot be read.',
                                 'severity': 'ERROR', 'guidance': 'Re-save the template in Excel and upload again.'}]
        errs = []
        version = None
        if 'About' in wb.sheetnames:
            version = _cell(wb['About']['B1'].value)
        genus = False
        if SHEET in wb.sheetnames:
            first = next(wb[SHEET].iter_rows(values_only=True), ())
            genus = is_genus_layout([str(h or '').replace('*', '').strip().lower() for h in first])
        if genus:
            version = version if version in SUPPORTED_VERSIONS else TEMPLATE_VERSION   # the sheet itself needs no About tab
        elif version not in SUPPORTED_VERSIONS:
            errs.append({'row': None, 'kpi_code': None, 'field': 'template', 'rule': f'Unsupported template version "{version or "missing"}".',
                         'severity': 'ERROR', 'guidance': f'Download the current template ({TEMPLATE_VERSION}).'})
        if SHEET not in wb.sheetnames:
            errs.append({'row': None, 'kpi_code': None, 'field': 'sheet', 'rule': f'Sheet "{SHEET}" is missing.', 'severity': 'ERROR',
                         'guidance': 'Do not rename the template sheets.'})
            return version, None, errs
        ws = wb[SHEET]
        rows = list(ws.iter_rows(values_only=True))
        headers = [str(h or '').replace('*', '').strip().lower() for h in (rows[0] if rows else [])]
        missing = ([h for h, req, _ in GENUS_COLUMNS if req and h.lower() not in headers] if genus
                   else [h for h, k, req, _ in COLUMNS if req and h.lower() not in headers])
        if missing:
            errs.append({'row': 1, 'kpi_code': None, 'field': 'headers', 'rule': 'Missing required header(s): ' + ', '.join(missing),
                         'severity': 'ERROR', 'guidance': 'Use the downloaded template without removing columns.'})
        data = []
        for i, r in enumerate(rows[1:], start=2):
            if not any(v not in (None, '') for v in r):
                continue
            if genus:
                rec = _genus_rec({h: _cell(val) for h, val in zip(headers, r) if h in GENUS_HEADERS})
                rec['_genus'] = True
                data.append((i, rec))
                continue
            rec = {}
            for h, val in zip(headers, r):
                key = HEADER_TO_KEY.get(h)
                if key:
                    rec[key] = _cell(val)
            data.append((i, rec))
        if not data and not missing:
            errs.append({'row': None, 'kpi_code': None, 'field': 'rows', 'rule': 'The template has no KPI rows.', 'severity': 'ERROR',
                         'guidance': 'Fill at least one row below the header.'})
        return version, data, errs

    async def _row_version(self, rec: dict, emps_by_code: dict) -> tuple[KpiVersion, dict]:
        body = {k: rec.get(k) for k, _, _ in FIELDS if k in rec}
        if isinstance(body.get('in_scorecard'), str):
            body['in_scorecard'] = body['in_scorecard'].strip().upper() not in ('N', 'NO', 'FALSE', '0')
        for k in ('direction', 'polarity_type', 'frequency', 'source_mode', 'plan_mode', 'rounding', 'missing_data_rule',
                  'zero_denominator_rule', 'horizontal_aggregation', 'vertical_aggregation', 'parent_code'):
            if isinstance(body.get(k), str) and k != 'polarity_type':
                body[k] = body[k].strip().upper()
        owner = emps_by_code.get(str(rec.get('owner_code') or '').strip())
        body['owner_id'] = owner.id if owner else None
        d, errors = self.lib._coerce(body)
        v = KpiVersion(kpi_code=str(rec.get('kpi_code') or '').strip().upper(), version_no=0, status='DRAFT', operands='{}',
                       precision=2, rounding='HALF_UP', editors='[]', source_mode='FORMULA', plan_mode='FORMULA',
                       in_scorecard=True, boundary_inclusive=True)
        self.lib._apply(v, d)
        return v, errors

    async def validate(self, file_name: str, content: bytes):
        self.lib._require(self.lib.can_manage, 'Only KPI administrators can upload KPI definitions.')
        file_hash = hashlib.sha256(content or b'').hexdigest()
        existing = await self.db.scalar(select(KpiUploadBatch).where(KpiUploadBatch.file_hash == file_hash)
                                        .order_by(KpiUploadBatch.created_at.desc()))
        if existing and existing.status == 'STAGED':
            out = self._out(existing)
            out['duplicate'] = True
            return out
        version, data, errors = await asyncio.to_thread(self._structural, file_name, content)   # reading the workbook is CPU work
        rows_out = []
        if not errors:
            emps = await self.lib.emps()
            by_code = {e.employee_code: e for e in emps.values()}
            seen: dict[str, int] = {}
            file_parents: dict[str, str | None] = {}
            for i, rec in data:
                code = str(rec.get('kpi_code') or '').strip().upper()
                file_parents[code] = (str(rec.get('parent_code')).strip().upper() if rec.get('parent_code') else None)
            for i, rec in data:
                code = str(rec.get('kpi_code') or '').strip().upper()
                genus_row = bool(rec.get('_genus'))
                if genus_row:   # the Genus sheet carries 14 columns: the rest comes from the current version / defaults
                    cur = await self.lib._versions(code) if code else []
                    rec = _merge_genus(rec, (self.lib._current_published(cur) or cur[-1]) if cur else None,
                                       emps, self.lib.me.employee_code)
                row_errs = []

                def add(field, rule, severity='ERROR'):
                    row_errs.append({'row': i, 'kpi_code': code or None, 'field': field, 'rule': rule, 'severity': severity,
                                     'guidance': GUIDANCE.get(field, 'Correct the value and upload again.')})

                if not code or not CODE_RE.match(code):
                    add('kpi_code', 'KPI Code is missing or invalid.')
                elif code in seen:
                    add('kpi_code', f'Duplicate KPI Code in file (also row {seen[code]}).')
                seen.setdefault(code, i)
                if rec.get('owner_code') and str(rec['owner_code']).strip() not in by_code:
                    add('owner_id', f'Unknown owner employee code "{rec["owner_code"]}".')
                v, coerce_errs = await self._row_version(rec, by_code)
                for f, m in coerce_errs.items():
                    add(f, m)
                existing_versions = await self.lib._versions(code) if code else []
                pub = self.lib._current_published(existing_versions)
                action = 'CREATE'
                if existing_versions:
                    base = pub or existing_versions[-1]
                    latest = existing_versions[-1]
                    row_def = {k: field_value(v, k) for k, _, _ in FIELDS}
                    if any(definition_hash(row_def) == definition_hash({k: field_value(b, k) for k, _, _ in FIELDS})
                           for b in (base, latest)):
                        action = 'NO_CHANGE'
                    else:
                        action = 'REVISE'
                        if any(x.status in OPEN_STATUSES for x in existing_versions):
                            add('kpi_code', 'This KPI already has an open draft / submission; finish it before uploading a revision.')
                        if not rec.get('revision_reason'):
                            add('revision_reason', 'Revision Reason is required for an existing KPI.')
                if action != 'NO_CHANGE':
                    v.id = f'upload-{i}'
                    for issue in await self.lib.validate(v):
                        if issue['field'] == 'parent_code' and 'does not exist' in issue['message'] and v.parent_code in file_parents:
                            continue
                        sev = issue['severity']
                        if genus_row and issue['field'] in SOFT_FOR_NEW:
                            sev = 'WARNING'   # the sheet has no operand mapping: finish it in the KPI Library after staging
                        add(issue['field'], issue['message'], sev)
                    # circular links through rows of this file
                    cur, chain = file_parents.get(code), {code}
                    for _ in range(20):
                        if not cur:
                            break
                        if cur in chain:
                            add('parent_code', f'Circular parent link through {cur} in this file.')
                            break
                        chain.add(cur)
                        cur = file_parents.get(cur)
                rows_out.append({'row': i, 'kpi_code': code, 'name': rec.get('name'), 'action': action,
                                 'errors': row_errs, 'values': {k: (str(val) if val is not None else None) for k, val in rec.items()}})
                errors.extend(row_errs)
        blocking = [e for e in errors if e['severity'] == 'ERROR']
        status = 'INVALID' if blocking or not rows_out else 'VALIDATED'
        result = {'rows': rows_out, 'errors': errors,
                  'summary': {'rows': len(rows_out), 'create': sum(r['action'] == 'CREATE' for r in rows_out),
                              'revise': sum(r['action'] == 'REVISE' for r in rows_out),
                              'no_change': sum(r['action'] == 'NO_CHANGE' for r in rows_out),
                              'errors': len(blocking), 'warnings': len(errors) - len(blocking)}}
        batch = existing if existing and existing.status != 'STAGED' else KpiUploadBatch(
            batch_code=f'KLB-{datetime.now():%y%m%d}-{uuid.uuid4().hex[:5].upper()}', file_hash=file_hash)
        batch.file_name, batch.template_version, batch.status = file_name[:255], version, status
        batch.result, batch.created_by = json.dumps(result, default=str), self.lib.me.username
        self.db.add(batch)
        self.lib._audit(None, None, 'UPLOAD_VALIDATED', f'{batch.batch_code} · {file_name} · {status} · ' + json.dumps(result['summary']))
        await self.db.commit()
        return self._out(batch)

    def _out(self, b: KpiUploadBatch):
        r = jload(b.result, {})
        return {'id': b.id, 'batch_code': b.batch_code, 'file_name': b.file_name, 'template_version': b.template_version,
                'status': b.status, 'staged_count': b.staged_count, 'summary': r.get('summary', {}), 'rows': r.get('rows', []),
                'errors': r.get('errors', []), 'can_stage': b.status == 'VALIDATED', 'created_by': b.created_by,
                'created_at': b.created_at.isoformat() if b.created_at else None}

    async def batches(self):
        rows = (await self.db.scalars(select(KpiUploadBatch).order_by(KpiUploadBatch.created_at.desc()).limit(20))).all()
        return [{k: v for k, v in self._out(b).items() if k not in ('rows', 'errors')} for b in rows]

    async def get(self, batch_id):
        b = await self.db.get(KpiUploadBatch, batch_id)
        if not b:
            raise HTTPException(404, 'Upload batch not found')
        return b

    async def error_report(self, batch_id) -> tuple[str, bytes]:
        b = await self.get(batch_id)
        wb = Workbook()
        ws = wb.active
        ws.title = 'Errors'
        ws.append(['Row Number', 'KPI Code', 'Field', 'Rule', 'Severity', 'Correction Guidance'])
        _hdr_fill(ws)
        for e in jload(b.result, {}).get('errors', []):
            ws.append([e.get('row'), e.get('kpi_code'), e.get('field'), e.get('rule'), e.get('severity'), e.get('guidance')])
        for col, w in zip('ABCDEF', (11, 14, 22, 60, 10, 60)):
            ws.column_dimensions[col].width = w
        buf = io.BytesIO()
        wb.save(buf)
        return f'{b.batch_code}_errors.xlsx', buf.getvalue()

    async def stage(self, batch_id):
        self.lib._require(self.lib.can_manage, 'Only KPI administrators can stage drafts.')
        b = await self.get(batch_id)
        if b.status == 'STAGED':
            return self._out(b)
        if b.status != 'VALIDATED':
            raise HTTPException(409, 'Fix the blocking errors and upload again before staging.')
        result = jload(b.result, {})
        staged = 0
        for row in result.get('rows', []):
            if row['action'] == 'NO_CHANGE':
                continue
            rec = {k: v for k, v in row['values'].items()}
            body = dict(rec)
            emps = {e.employee_code: e for e in (await self.lib.emps()).values()}
            owner = emps.get(str(rec.get('owner_code') or '').strip())
            body['owner_id'] = owner.id if owner else None
            if isinstance(body.get('in_scorecard'), str):
                body['in_scorecard'] = body['in_scorecard'].strip().upper() not in ('N', 'NO', 'FALSE', '0')
            if isinstance(body.get('boundary_inclusive'), str):
                body['boundary_inclusive'] = body['boundary_inclusive'].strip().lower() not in ('n', 'no', 'false', '0')
            for k in ('precision',):
                if body.get(k) not in (None, ''):
                    body[k] = int(float(body[k]))
            if row['action'] == 'CREATE':
                await self.lib.create_draft({**body, 'kpi_code': row['kpi_code']}, batch_id=b.batch_code, commit=False)
            else:
                v = await self.lib.create_revision(row['kpi_code'], {'revision_reason': rec.get('revision_reason'),
                                                                    'effective_from': rec.get('effective_from'),
                                                                    'batch_id': b.batch_code}, commit=False)
                await self.lib.update_draft(v.id, body, commit=False)
            staged += 1
        b.status, b.staged_count = 'STAGED', staged
        self.lib._audit(None, None, 'UPLOAD_STAGED', f'{b.batch_code}: {staged} draft(s)')
        await self.db.commit()
        return self._out(b)
