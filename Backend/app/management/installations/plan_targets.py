"""MI target and SAT plan per project and month (Plan & Target upload).

File layout (the "FY plan" workbook, first sheet): a header row whose columns are months (real dates formatted
Apr'26 ... Mar'27, or text such as "Apr'26"); then, for each project, two rows - column A holds the project once
(e.g. JVVNL-GJV95, merged over both rows), column B says "MI Target" or "SAT Plan", and the month columns hold the
figures. A blank or "-" month is 0. Total / quarter columns and the all-Rajasthan total rows above the header are
ignored. The project number is the trailing digits of the project code (JVVNL-GJV95 -> 95).
"""
import io
import re
from datetime import date, datetime

SHEET = 'Plan & Target'
TYPES = {'mi target': 'mi', 'mi': 'mi', 'mi plan': 'mi', 'sat plan': 'sat', 'sat': 'sat', 'sat target': 'sat'}
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}
MONTH_TEXT = re.compile(r"^([A-Za-z]{3,9})\.?[\s'\-/’]*(\d{2,4})$")
SAMPLE_PROJECTS = ['JVVNL-GJV95', 'JVVNL-GJV96', 'JVVNL-GJV97', 'AVVNL-GAV58', 'AVVNL-GAV59', 'AVVNL-GAV60',
                   'JDVVNL-GJD32', 'JDVVNL-GJD33', 'JDVVNL-GJD34']


class PlanFileError(ValueError):
    pass


def _month(v) -> date | None:
    if isinstance(v, datetime):
        return v.date().replace(day=1)
    if isinstance(v, date):
        return v.replace(day=1)
    m = MONTH_TEXT.match(str(v or '').strip())
    if m and m.group(1)[:3].lower() in MONTHS:
        y = int(m.group(2))
        return date(y + 2000 if y < 100 else y, MONTHS[m.group(1)[:3].lower()], 1)
    return None


def _num(v) -> int:
    """A figure, or 0 for blank / '-' / text."""
    if v is None:
        return 0
    if isinstance(v, (int, float)):
        return max(int(round(v)), 0)
    s = str(v).replace('\xa0', ' ').replace(',', '').strip()
    if s in ('', '-', '–', '—'):
        return 0
    try:
        return max(int(round(float(s))), 0)
    except ValueError:
        return 0


def parse(path: str) -> tuple[list[dict], dict]:
    """-> (rows, stats). rows: {tender_no, project_code, month_start, mi_target, sat_plan}, one per project-month."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    head = months = None
    for i, r in enumerate(grid):
        found = {c: _month(v) for c, v in enumerate(r) if c >= 2 and _month(v)}
        if len(found) >= 3:
            head, months = i, found
            break
    if head is None:
        raise PlanFileError('Could not find the month heading row (Apr\'26, May\'26, ...). Use the downloaded template.')
    cells: dict[tuple, dict] = {}
    project = None
    project_rows = 0
    for r in grid[head + 1:]:
        r = r + [None] * (max(months) + 1 - len(r))
        if str(r[0] or '').strip():
            project = str(r[0]).strip()
        kind = TYPES.get(re.sub(r'\s+', ' ', str(r[1] or '').replace('\xa0', ' ')).strip().lower())
        if not kind or not project:
            continue
        tender = re.sub(r'\D', '', project.rsplit('-', 1)[-1] if '-' in project else project)
        if not tender:
            raise PlanFileError(f'Could not read a project number from "{project}" (expected e.g. JVVNL-GJV95).')
        project_rows += 1
        for c, mon in months.items():
            cell = cells.setdefault((tender, mon), {'tender_no': tender.lstrip('0') or '0', 'project_code': project[:60],
                                                    'month_start': mon, 'mi_target': 0, 'sat_plan': 0})
            cell['mi_target' if kind == 'mi' else 'sat_plan'] += _num(r[c])
    if not cells:
        raise PlanFileError('No "MI Target" / "SAT Plan" rows found under the month heading.')
    rows = sorted(cells.values(), key=lambda x: (x['tender_no'], x['month_start']))
    stats = {'rows': project_rows, 'projects': sorted({x['tender_no'] for x in rows}, key=int),
             'months': sorted(months.values())}
    return rows, stats


def fy_start(today: date | None = None) -> int:
    t = today or date.today()
    return t.year if t.month >= 4 else t.year - 1


def build_template(start_year: int | None = None) -> bytes:
    """The upload layout, with a zero in every month for the nine Rajasthan projects."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    y = start_year or fy_start()
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    thin = Side(style='thin', color='B8C4D0')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws['A1'] = f'FY {str(y)[2:]}-{str(y + 1)[2:]} Plan'
    ws['A1'].font = Font(bold=True, size=13, color='0B3558')
    ws['A2'] = ('One MI Target row and one SAT Plan row per project, a column per month. Enter 0 (or leave blank) for a '
                'month with no figure. Do not rename the "MI Target" / "SAT Plan" labels or the month headings.')
    ws['A2'].font = Font(italic=True, color='64748B')
    ws.append([])
    ws.append(['Project', 'Type'] + [date(y + (1 if m < 4 else 0), m, 1) for m in (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)])
    hr = 4
    for c in ws[hr]:
        c.font = Font(bold=True, color='0B3558')
        c.fill = PatternFill('solid', fgColor='BAE3F7')
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = box
    for c in ws[hr][2:]:
        c.number_format = "mmm'yy"
    r = hr + 1
    for p in SAMPLE_PROJECTS:
        for label, fill in (('MI Target', 'FDE9DA'), ('SAT Plan', 'E8EDF3')):
            ws.cell(r, 1, p if label == 'MI Target' else None)
            ws.cell(r, 2, label)
            for c in range(3, 15):
                ws.cell(r, c, 0).number_format = '#,##0'
            for c in range(1, 15):
                cell = ws.cell(r, c)
                cell.border = box
                cell.fill = PatternFill('solid', fgColor=fill)
                if c == 2:
                    cell.font = Font(bold=True)
            r += 1
        ws.merge_cells(start_row=r - 2, start_column=1, end_row=r - 1, end_column=1)
        ws.cell(r - 2, 1).alignment = Alignment(horizontal='center', vertical='center')
        ws.cell(r - 2, 1).font = Font(bold=True)
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 12
    for c in 'CDEFGHIJKLMN':
        ws.column_dimensions[c].width = 11
    ws.freeze_panes = 'C5'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
