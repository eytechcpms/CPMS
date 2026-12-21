"""Excel/CSV handling for Employee Master: styled template, parser and export."""
import csv
import io
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.management.employees.fields import FIELDS, HEADER_LOOKUP, UPLOAD_REQUIRED_KEYS as REQUIRED_KEYS, norm_header
from app.management.masters.kinds import BY_UPLOAD

NAVY = '0D2A44'
ORANGE = 'F26522'
THIN = Side(style='thin', color='D0D7E2')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
SHEET = 'Employee Master'
TEXT_KEYS = {'employee_code', 'mobile_number', 'reporting_manager_code', 'functional_manager_code', 'grade'}


def _header_row(ws, headers: list[str], required: set[int] | None = None):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = Font(bold=True, color=NAVY, size=10)
        c.fill = PatternFill('solid', fgColor='FFD3B0' if required and i in required else 'BAE3F7')
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        c.border = BORDER
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = 'C2'


def build_template(lookups: dict, rows: int = 500) -> bytes:
    """The employee upload format: the 24 columns HR marked Required (orange, *) and the optional ones, with
    drop-downs filled from Setup › Master Data, a Lists sheet and an Instructions sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    headers = [f.header + (' *' if f.upload_required else '') for f in FIELDS]
    _header_row(ws, headers, {i for i, f in enumerate(FIELDS, 1) if f.upload_required})
    for i, f in enumerate(FIELDS, 1):
        ws.cell(row=1, column=i).comment = Comment(
            f"{'Required' if f.upload_required else 'Optional'}. {f.rule}\nExample: {f.example}".strip(), 'Genus CPMS')
        col = get_column_letter(i)
        ws.column_dimensions[col].width = f.width
        if f.key in TEXT_KEYS:
            for r in range(2, rows + 2):
                ws[f'{col}{r}'].number_format = '@'
        if f.key in ('date_of_joining', 'date_of_birth'):
            for r in range(2, rows + 2):
                ws[f'{col}{r}'].number_format = 'yyyy-mm-dd'

    # Reference lists drive the in-cell dropdowns: every Master Data list, the states, access roles and status
    masters = lookups.get('masters') or {}
    ls = wb.create_sheet('Lists')
    lists: dict[str, list] = {}
    key_to_list: dict[str, str] = {}
    for f in FIELDS:
        kind = BY_UPLOAD.get(f.key)
        if not kind:
            continue
        values = [s['name'] for s in lookups['states']] if kind.key == 'state' else (
            lookups['prefixes'] if kind.key == 'prefix' else masters.get(kind.key) or [])
        if values:
            lists[kind.label] = sorted(values, key=str.lower) if kind.key == 'state' else values
            key_to_list[f.key] = kind.label
    lists['Role'] = [r['code'] for r in lookups['roles']]
    lists['Status'] = lookups['statuses']
    key_to_list.update(roles='Role', status='Status')
    _header_row(ls, list(lists))
    ls.freeze_panes = 'A2'
    ranges = {}
    for ci, (name, values) in enumerate(lists.items(), 1):
        col = get_column_letter(ci)
        ls.column_dimensions[col].width = 30
        for ri, v in enumerate(values, 2):
            ls.cell(row=ri, column=ci, value=v).border = BORDER
        ranges[name] = f"Lists!${col}$2:${col}${max(2, len(values) + 1)}"

    for i, f in enumerate(FIELDS, 1):
        if f.key in key_to_list:
            dv = DataValidation(type='list', formula1=f'={ranges[key_to_list[f.key]]}', allow_blank=True,
                                showErrorMessage=f.key != 'roles', errorTitle='Invalid value',
                                error=f'Pick a value from the list for {f.header}')
            dv.promptTitle = f.header
            dv.prompt = f.rule[:250]
            ws.add_data_validation(dv)
            col = get_column_letter(i)
            dv.add(f'{col}2:{col}{rows + 1}')
    mobile_col = get_column_letter(next(i for i, f in enumerate(FIELDS, 1) if f.key == 'mobile_number'))
    dv = DataValidation(type='textLength', operator='equal', formula1='10', allow_blank=True, showErrorMessage=True,
                        errorTitle='Invalid mobile', error='Mobile number must be exactly 10 digits')
    ws.add_data_validation(dv)
    dv.add(f'{mobile_col}2:{mobile_col}{rows + 1}')

    # Instructions sheet
    ins = wb.create_sheet('Instructions', 0)
    ins.sheet_view.showGridLines = False
    ins['B2'] = 'Genus CPMS - Employee Upload Format'
    ins['B2'].font = Font(bold=True, size=16, color=NAVY)
    ins['B3'] = f'Generated {datetime.now():%d %b %Y %H:%M}. Fill the "{SHEET}" sheet and upload it in Setup > Employee Master.'
    ins['B3'].font = Font(italic=True, color='5B6B7F')
    steps = [
        '1. Do not rename or delete the header row. Orange headers (*) are mandatory: all 24 must be filled.',
        '2. One row per employee. Employee Code is the unique key: existing codes are updated, new codes are created.',
        '3. Use the drop-downs: Job Role, Department, Sub department, Designation, Grade, Project, State, Prefix, Company, '
        'Business Unit, Branch, Sub Branch, Regions, Country and the optional personal fields come from Setup > Master Data. '
        'A value that is not in its list is refused: add it in Master Data first.',
        '4. Sub department must belong to the Department, Sub Branch to the Branch and Regions to the Sub Branch.',
        '5. Job Role decides the person\'s dashboards and KPIs through its system role (CPM, CI, DI ...), set in Master Data > Job Role.',
        '6. Reporting manager code must be an existing Employee Code or another row in the same file.',
        '7. Work email and Mobile number must be unique across all employees.',
        '8. Upload first runs a validation preview; only rows without errors are imported.',
        '9. New employees log in with their work email or employee code and the default initial password.',
    ]
    for i, s in enumerate(steps, 5):
        ins.cell(row=i, column=2, value=s).alignment = Alignment(wrap_text=True)
    start = 5 + len(steps) + 1
    for ci, h in enumerate(['Column', 'Required', 'Validation rule', 'Example'], 2):
        c = ins.cell(row=start, column=ci, value=h)
        c.font = Font(bold=True, color=NAVY)
        c.fill = PatternFill('solid', fgColor='BAE3F7')
        c.border = BORDER
    for ri, f in enumerate(FIELDS, start + 1):
        for ci, v in enumerate([f.header, 'Yes' if f.upload_required else 'No', f.rule, f.example], 2):
            c = ins.cell(row=ri, column=ci, value=v)
            c.border = BORDER
            c.alignment = Alignment(wrap_text=True, vertical='top')
            if ci == 3 and f.upload_required:
                c.font = Font(bold=True, color=ORANGE)
    for col, w in (('A', 2), ('B', 30), ('C', 11), ('D', 60), ('E', 32)):
        ins.column_dimensions[col].width = w
    wb.active = 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def parse_upload(file_name: str, content: bytes):
    """Return (rows[(excel_row_no, {key: value})], file_errors, file_warnings)."""
    errors, warnings = [], []
    name = file_name.lower()
    try:
        if name.endswith('.csv'):
            text = content.decode('utf-8-sig', errors='replace')
            matrix = [list(r) for r in csv.reader(io.StringIO(text))]
        elif name.endswith('.xlsx') or name.endswith('.xlsm'):
            wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            ws = wb[SHEET] if SHEET in wb.sheetnames else next(
                (wb[s] for s in wb.sheetnames if s not in ('Instructions', 'Lists')), wb.active)
            matrix = [list(r) for r in ws.iter_rows(values_only=True)]
        else:
            return [], ['Unsupported file type. Upload an .xlsx or .csv file.'], []
    except Exception:
        return [], ['The file could not be read. Make sure it is a valid, non-password-protected .xlsx or .csv file.'], []

    header_idx = next((i for i, r in enumerate(matrix[:10])
                       if any(HEADER_LOOKUP.get(norm_header(c)) == 'employee_code' for c in r)), None)
    if header_idx is None:
        return [], ["Header row not found. The first rows must contain the template headers (e.g. 'Employee Code')."], []
    header = matrix[header_idx]
    colmap, unknown = {}, []
    for ci, h in enumerate(header):
        key = HEADER_LOOKUP.get(norm_header(h))
        if key and key not in colmap.values():
            colmap[ci] = key
        elif h not in (None, '') and not key:
            unknown.append(str(h))
    missing = [f.header for f in FIELDS if f.key in REQUIRED_KEYS and f.key not in colmap.values()]
    if missing:
        errors.append('Missing mandatory column(s): ' + ', '.join(missing))
    if unknown:
        warnings.append('Ignored unrecognised column(s): ' + ', '.join(unknown))

    rows = []
    for offset, r in enumerate(matrix[header_idx + 1:], header_idx + 2):
        if not any(v not in (None, '') and str(v).strip() for v in r):
            continue
        rows.append((offset, {key: (r[ci] if ci < len(r) else None) for ci, key in colmap.items()}))
    return rows, errors, warnings


EXPORT_EXTRA = [('designation_code', 'System role', 12), ('username', 'Username', 18), ('hierarchy_level', 'Level', 7),
                ('reporting_manager_linked', 'Manager linked', 12), ('last_modified_by', 'Last modified by', 16),
                ('updated_at', 'Last updated', 18)]


def build_export(rows: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    cols = [(f.key, f.header, f.width) for f in FIELDS] + EXPORT_EXTRA
    _header_row(ws, [h for _, h, _ in cols])
    for ri, row in enumerate(rows, 2):
        for ci, (key, _, _) in enumerate(cols, 1):
            v = row.get(key)
            if key == 'designation':   # the HR designation; the system role when none is held yet
                v = row.get('hr_designation') or row.get('designation') or row.get('designation_code')
            elif key == 'roles':
                v = ', '.join(row.get('roles') or [])
            elif key == 'reporting_manager_linked':
                v = 'Yes' if v else 'No'
            elif isinstance(v, datetime):
                v = v.replace(tzinfo=None)
            c = ws.cell(row=ri, column=ci, value=v)
            c.border = BORDER
            if key in TEXT_KEYS:
                c.number_format = '@'
            if key == 'status' and v == 'Inactive':
                c.font = Font(color='B91C1C', bold=True)
    for ci, (_, _, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.auto_filter.ref = f'A1:{get_column_letter(len(cols))}{max(1, len(rows) + 1)}'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
