"""Inventory files from Rajasthan Projects Data\\Inventory: the stock ledger and the material-aging reports.

Both ways in use this module - the Bulk Upload page (kinds below) and scripts/load_meter_sources.py (steps stock /
material) - so a file is read, matched to a project and stored the same way whichever route it takes.

  STOCK          Stock Ledger.xlsx                                       -> stock_ledger (every movement)
  WAREHOUSE      warehouse-report_<date>.csv                             -> warehouse_material (one row per serial)
  MAT_INSTALLER  In-House Installer Material Aging\\at_installer_<date>.csv -> material_at_installer
  MAT_VENDOR     Vendor Material Aging\\at_contractor_<date>.csv          -> material_at_contractor
                 Vendor Material Aging\\available_at_installer_<date>.csv -> its installer columns (who the contractor
                                                                           has since passed the item to, not yet
                                                                           installed)

Each load replaces the whole table (the files are full snapshots). Rows are streamed into a temp table with SQL
Server bulk binding, a repeated serial keeps its latest row, and the live table is replaced in one transaction - a
load that fails part-way changes nothing.

Project (tender) of a row, from its store: an explicit tag ("Harmada -TN-95") wins; a plain store ("Contractor Store
Harmada - 513574") takes the tender of a tagged store of the same place, seen in this file or already loaded; the
material files then fall back to the trailing digits of their Project code ("JVVNL - GJV95" -> 95) when that is a
known project, and the stock ledger to its most common tender (as it always has).
"""
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Callable

STOCK_COLS = ['Movement Type', 'Document No', 'Material Code', 'Material Name', 'Store Location', 'QTY', 'UOM', 'Rate',
              'Value', 'Vendor Name', 'Vendor Code', 'Store', 'Request Number', 'Created By', 'Date & Time']
WAREHOUSE_COLS = [
    'Organization Type', 'Organization Name', 'Material Name', 'Material Code', 'Invoice No', 'Invoice Date',
    'GRN Receipt Number', 'GRN Created Date', 'GRN Receiving Store', 'Current Receiving Store', 'MRF Receipt Number',
    'MRF Receipt Date', 'MRF Approver Name', 'MIN Organization Type', 'MIN Organization Name', 'MIN Receipt Number',
    'MIN Created Date', 'MIN Receiving Store', 'MRN Receipt Number', 'MRN Created Date', 'MRN Status', 'MRN Remark',
    'Installer Name', 'Meter Issued Date', 'Meter Serial No', 'Material Type', 'Meter Status', 'Meter Installed Date',
    'Transaction Number', 'Consumer Number', 'External CT Ratio', 'Meter Communication Type', 'Circle Name',
    'Division Name', 'Subdivision Name']
INSTALLER_COLS = ['Project', 'Contractor Name', 'Store', 'Material Type', 'Item Serial No.', 'Item Issued Date',
                  'Installer Name', 'Installer Code', 'Transaction Number', 'Item Status', 'Item Installed Date']
CONTRACTOR_COLS = ['Project', 'Contractor Name', 'Store', 'Material Type', 'Item Serial No.', 'Transaction Number',
                   'Transaction Date']
HANDOFF_COLS = ['Project', 'Contractor Name', 'Store', 'Material Type', 'Item Serial No.', 'Item Issued Date',
                'Installer Name - WFM Code', 'Installer Code', 'Transaction Number']

# What the Bulk Upload page offers as templates (header row only, the same columns as the real export).
TEMPLATES = {
    'STOCK': [{'name': 'Stock ledger', 'file_name': 'Stock Ledger - template.csv', 'columns': STOCK_COLS,
               'required': ['Movement Type', 'Material Code', 'QTY', 'Value', 'Store', 'Date & Time'],
               'source': 'Inventory\\Stock Ledger.xlsx'}],
    'WAREHOUSE': [{'name': 'Warehouse report', 'file_name': 'warehouse-report - template.csv',
                   'columns': WAREHOUSE_COLS, 'required': ['Meter Serial No', 'Current Receiving Store', 'Meter Status'],
                   'source': 'Inventory\\warehouse-report_<date>.csv'}],
    'MAT_INSTALLER': [{'name': 'Material at in-house installers', 'file_name': 'at_installer - template.csv',
                       'columns': INSTALLER_COLS,
                       'required': ['Item Serial No.', 'Store', 'Item Issued Date', 'Installer Name', 'Item Status'],
                       'source': 'Inventory\\In-House Installer Material Aging\\at_installer_<date>.csv'}],
    'MAT_VENDOR': [{'name': 'Material at contractor stores', 'file_name': 'at_contractor - template.csv',
                    'columns': CONTRACTOR_COLS, 'required': ['Item Serial No.', 'Store', 'Transaction Date'],
                    'source': 'Inventory\\Vendor Material Aging\\at_contractor_<date>.csv'},
                   {'name': 'Passed on to installers', 'file_name': 'available_at_installer - template.csv',
                    'columns': HANDOFF_COLS, 'required': ['Item Serial No.', 'Installer Name - WFM Code', 'Installer Code'],
                    'source': 'Inventory\\Vendor Material Aging\\available_at_installer_<date>.csv'}],
}
KINDS = tuple(TEMPLATES)
MAX_BYTES = 2048 * 1024 * 1024  # the warehouse report is already ~260 MB
BATCH = 5000
TENDER_RE = re.compile(r'(?:TN[-_ ]?|HES)(\d{2,3})', re.I)
TS_FORMATS = ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%d-%m-%Y %H:%M:%S',
              '%d-%m-%Y %H:%M', '%d-%m-%Y', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y')


class InventoryFileError(ValueError):
    """The file is not the kind it was uploaded as (shown to the user on the job)."""


# ----------------------------------------------------------------------------------------- values
def norm(s) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()


def tender_of(text) -> str | None:
    m = TENDER_RE.findall(str(text or ''))
    return m[-1] if m else None


def place_key(store) -> str | None:
    """'Harmada -TN-95' -> 'harmada': the place word before the first hyphen."""
    words = norm(str(store or '').split('-')[0]).split(' ')
    return words[0] or None


def text(v, n: int) -> str | None:
    v = '' if v is None else str(v).strip()
    return v[:n] or None


def num(v) -> float | None:
    s = str(v if v is not None else '').replace(',', '').strip()
    try:
        return float(s) if s else None
    except ValueError:
        return None


def ts(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    s = str(v or '').strip()
    if not s:
        return None
    for fmt in TS_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def day(v) -> date | None:
    d = ts(v)
    return d.date() if d else None


def getter(headers) -> Callable:
    """g(row, 'Item Serial No.') -> the value of that column, matching headers loosely (case, spaces, punctuation)."""
    col = {norm(h): h for h in headers if h}

    def g(r: dict, name: str):
        h = col.get(norm(name))
        return r.get(h) if h is not None else None
    return g


def missing(headers, required) -> list[str]:
    have = {norm(h) for h in headers if h}
    return [c for c in required if norm(c) not in have]


# ----------------------------------------------------------------------------------------- which file / project
def detect(kind: str, headers, file_name: str = '') -> str:
    """The table a file feeds: 'stock' | 'warehouse' | 'installer' | 'contractor' | 'handoff'. Raises
    InventoryFileError naming what is wrong when the file doesn't fit the kind it was uploaded as."""
    name = (file_name or '').lower()
    if kind == 'STOCK':
        spec, sub = TEMPLATES['STOCK'][0], 'stock'
    elif kind == 'WAREHOUSE':
        spec, sub = TEMPLATES['WAREHOUSE'][0], 'warehouse'
    elif kind == 'MAT_INSTALLER':
        spec, sub = TEMPLATES['MAT_INSTALLER'][0], 'installer'
        if missing(headers, ['Item Status']) and not missing(headers, ['Installer Name - WFM Code']):
            raise InventoryFileError(
                'This is the "available at installer" list (no Item Status column). Upload the at_installer file '
                'instead - it has every item issued to an installer with its status.')
    elif kind == 'MAT_VENDOR':
        if not missing(headers, ['Installer Code']):
            spec, sub = TEMPLATES['MAT_VENDOR'][1], 'handoff'
        else:
            spec, sub = TEMPLATES['MAT_VENDOR'][0], 'contractor'
            if name.startswith('available_at_contractor'):
                raise InventoryFileError(
                    'This is the "available at contractor" list, a part of at_contractor. Upload the at_contractor '
                    'file instead - it replaces the whole table, so a partial list would drop the other items.')
    else:
        raise InventoryFileError(f'Unknown inventory file kind {kind}.')
    gone = missing(headers, spec['required'])
    if gone:
        raise InventoryFileError(f'Missing column(s): {", ".join(gone)}. Expected the {spec["name"]} file '
                                 f'({spec["source"]}); download the template to see every column.')
    return sub


class Tenders:
    """Project (tender) of a store - see the module docstring for the order of the rules."""

    def __init__(self, known_stores=(), projects=(), common_fallback=False):
        self.places: dict[str, str] = {}
        self.seen = Counter()
        self.projects = {str(p) for p in projects if p}
        self.common_fallback = common_fallback
        for s in known_stores:
            self.learn(s)

    def learn(self, store) -> str | None:
        t = tender_of(store)
        if t:
            k = place_key(store)
            if k:
                self.places[k] = t
            self.seen[t] += 1
        return t

    def resolve(self, store, project=None) -> str | None:
        t = tender_of(store)
        if t:
            return t
        n = norm(store)
        hit = next((v for k, v in self.places.items() if k and k in n.split(' ')), None)
        if hit:
            return hit
        m = re.search(r'(\d{2,3})\s*$', str(project or ''))
        if m and m.group(1) in self.projects:
            return m.group(1)
        if self.common_fallback and self.seen:
            return self.seen.most_common(1)[0][0]
        return None


# ----------------------------------------------------------------------------------------- rows -> table columns
TABLES = {
    'stock': dict(table='stock_ledger', store='store', key=None, order=None, cols=[
        'tender_no', 'movement_type', 'document_no', 'material_code', 'material_name', 'store_location', 'store',
        'vendor_name', 'qty', 'uom', 'rate', 'value', 'signed_value', 'moved_at', 'source_file']),
    'warehouse': dict(table='warehouse_material', store='current_store', key='meter_serial_no', order='id DESC', cols=[
        'tender_no', 'organization_type', 'organization_name', 'material_name', 'material_code', 'invoice_no',
        'invoice_date', 'grn_no', 'grn_created_at', 'grn_store', 'current_store', 'mrf_no', 'mrf_date', 'mrf_approver',
        'min_no', 'min_created_at', 'min_store', 'mrn_no', 'mrn_created_at', 'mrn_status', 'mrn_remark',
        'installer_name', 'meter_issued_at', 'meter_serial_no', 'material_type', 'meter_status', 'meter_installed_at',
        'transaction_no', 'consumer_no', 'ct_ratio', 'comm_type', 'circle_name', 'division_name', 'subdivision_name',
        'source_file', 'loaded_at']),
    'installer': dict(table='material_at_installer', store='store', key='item_serial_no',
                      order='issued_at DESC, id DESC', cols=[
        'tender_no', 'contractor_name', 'store', 'material_type', 'item_serial_no', 'issued_at', 'installer_name',
        'installer_code', 'transaction_no', 'status', 'installed_at', 'source_file', 'loaded_at']),
    'contractor': dict(table='material_at_contractor', store='store', key='item_serial_no',
                       order='received_at DESC, id DESC', cols=[
        'tender_no', 'contractor_name', 'store', 'material_type', 'item_serial_no', 'transaction_no', 'received_at',
        'source_file', 'loaded_at']),
}


def stock_row(g, r, source, loaded_at):
    code = text(g(r, 'Material Code'), 40)
    if not code:
        return None, 'No Material Code'
    at = ts(g(r, 'Date & Time'))
    if at is None:
        return None, 'No or unreadable Date & Time'
    qty = num(g(r, 'QTY')) or 0.0
    val = num(g(r, 'Value')) or 0.0
    signed = abs(val) if qty > 0 else -abs(val) if qty < 0 else 0.0
    store = text(g(r, 'Store'), 200)
    # Exact decimals at the columns' scale: a float can reach the driver as text like '1e-05', which SQL Server
    # cannot convert to NUMERIC (error 8114).
    return (None, text(g(r, 'Movement Type'), 20), text(g(r, 'Document No'), 60), code, text(g(r, 'Material Name'), 200),
            text(g(r, 'Store Location'), 100), store, text(g(r, 'Vendor Name'), 200), dec(qty, 3), text(g(r, 'UOM'), 20),
            dec(num(g(r, 'Rate')) or 0.0, 4), dec(val, 2), dec(signed, 2), at, source), None


def dec(x: float, places: int) -> Decimal:
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def warehouse_row(g, r, source, loaded_at):
    serial = text(g(r, 'Meter Serial No'), 40)
    if not serial:
        return None, 'No Meter Serial No'
    return (None, text(g(r, 'Organization Type'), 40), text(g(r, 'Organization Name'), 200),
            text(g(r, 'Material Name'), 300), text(g(r, 'Material Code'), 40), text(g(r, 'Invoice No'), 60),
            day(g(r, 'Invoice Date')), text(g(r, 'GRN Receipt Number'), 60), day(g(r, 'GRN Created Date')),
            text(g(r, 'GRN Receiving Store'), 150), text(g(r, 'Current Receiving Store'), 150),
            text(g(r, 'MRF Receipt Number'), 60), day(g(r, 'MRF Receipt Date')), text(g(r, 'MRF Approver Name'), 150),
            text(g(r, 'MIN Receipt Number'), 60), day(g(r, 'MIN Created Date')), text(g(r, 'MIN Receiving Store'), 150),
            text(g(r, 'MRN Receipt Number'), 60), day(g(r, 'MRN Created Date')), text(g(r, 'MRN Status'), 40),
            text(g(r, 'MRN Remark'), 300), text(g(r, 'Installer Name'), 150), day(g(r, 'Meter Issued Date')), serial,
            text(g(r, 'Material Type'), 60), text(g(r, 'Meter Status'), 40), day(g(r, 'Meter Installed Date')),
            text(g(r, 'Transaction Number'), 60), text(g(r, 'Consumer Number'), 60),
            text(g(r, 'External CT Ratio'), 40), text(g(r, 'Meter Communication Type'), 40),
            text(g(r, 'Circle Name'), 150), text(g(r, 'Division Name'), 150), text(g(r, 'Subdivision Name'), 150),
            source, loaded_at), None


def installer_row(g, r, source, loaded_at):
    serial = text(g(r, 'Item Serial No.'), 40)
    if not serial:
        return None, 'No Item Serial No.'
    return (None, text(g(r, 'Contractor Name'), 200), text(g(r, 'Store'), 150), text(g(r, 'Material Type'), 60),
            serial, ts(g(r, 'Item Issued Date')), text(g(r, 'Installer Name'), 150), text(g(r, 'Installer Code'), 40),
            text(g(r, 'Transaction Number'), 60), text(g(r, 'Item Status'), 40), ts(g(r, 'Item Installed Date')),
            source, loaded_at), None


def contractor_row(g, r, source, loaded_at):
    serial = text(g(r, 'Item Serial No.'), 40)
    if not serial:
        return None, 'No Item Serial No.'
    return (None, text(g(r, 'Contractor Name'), 200), text(g(r, 'Store'), 150), text(g(r, 'Material Type'), 60),
            serial, text(g(r, 'Transaction Number'), 60), ts(g(r, 'Transaction Date')), source, loaded_at), None


ROWS = {'stock': stock_row, 'warehouse': warehouse_row, 'installer': installer_row, 'contractor': contractor_row}
# Store column(s) a row's project is read from, first non-empty wins. A warehouse serial already issued or installed
# has no current store; its GRN store ("Harmada -TN-95") still names the project.
STORE_OF = {'stock': ('Store',), 'warehouse': ('Current Receiving Store', 'GRN Receiving Store', 'MIN Receiving Store'),
            'installer': ('Store',), 'contractor': ('Store',)}


# ----------------------------------------------------------------------------------------- loading (sync, pyodbc)
def odbc():
    import pyodbc
    from app.core.config import settings
    if settings.use_sqlite:
        raise InventoryFileError('Inventory uploads need the SQL Server database.')
    return pyodbc.connect(settings.odbc_connect, autocommit=False)


def _exists(cur, table: str) -> bool:
    return bool(cur.execute("SELECT OBJECT_ID(?, 'U')", f'dbo.{table}').fetchone()[0])


def _known(cur):
    """Stores already loaded (any table that names them) and the known project tenders."""
    parts = [sql for table, sql in (
        ('stock_ledger', 'SELECT DISTINCT store FROM stock_ledger WHERE store IS NOT NULL'),
        ('material_at_installer', 'SELECT DISTINCT store FROM material_at_installer WHERE store IS NOT NULL'),
        ('warehouse_material', 'SELECT DISTINCT current_store FROM warehouse_material WHERE current_store IS NOT NULL '
                               'UNION SELECT DISTINCT grn_store FROM warehouse_material WHERE grn_store IS NOT NULL'),
    ) if _exists(cur, table)]
    stores = [r[0] for r in cur.execute(' UNION '.join(parts)).fetchall()] if parts else []
    projects = [r[0] for r in cur.execute('SELECT DISTINCT tender_no FROM project_master').fetchall()] \
        if _exists(cur, 'project_master') else []
    return stores, projects


def load(kind: str, rows, file_name: str, progress: Callable[[int, int], None] | None = None) -> dict:
    """Load one inventory file. rows: iterable of {header: value} (first one's keys are the headers). Returns
    {'sub', 'read', 'saved', 'invalid': {reason: n}, 'tenders': {tender: rows}, 'repeated', 'not_found'}."""
    it = iter(rows)
    first = next(it, None)
    if first is None:
        raise InventoryFileError('The file has no rows.')
    headers = list(first.keys())
    sub = detect(kind, headers, file_name)
    g = getter(headers)
    source = (file_name or '')[:200]
    loaded_at = datetime.utcnow()
    cn = odbc()
    try:
        cur = cn.cursor()
        cur.fast_executemany = True
        table = TABLES['contractor' if sub == 'handoff' else sub]['table']
        if not _exists(cur, table):
            raise InventoryFileError(f'The {table} table is not in this database yet - run '
                                     'create_material_tables_v2.sql on it first.')
        stores, projects = _known(cur)
        if sub == 'handoff':
            return _load_handoff(cn, cur, g, first, it, progress)
        spec = TABLES[sub]
        tenders = Tenders(stores if sub != 'stock' else (), projects if sub != 'stock' else (),
                          common_fallback=sub == 'stock')
        make, store_col = ROWS[sub], STORE_OF[sub]
        cols = spec['cols']
        cur.execute(f"IF OBJECT_ID('tempdb..#stage') IS NOT NULL DROP TABLE #stage; "
                    f"SELECT TOP 0 * INTO #stage FROM {spec['table']}; "
                    f"ALTER TABLE #stage ADD project_hint VARCHAR(100) NULL;")
        sql = f"INSERT INTO #stage ({', '.join(cols)}, project_hint) VALUES ({', '.join('?' * (len(cols) + 1))})"
        stats = {'sub': sub, 'read': 0, 'saved': 0, 'invalid': Counter(), 'tenders': Counter(), 'repeated': 0,
                 'not_found': 0}
        buf = []
        for r in _chain(first, it):
            stats['read'] += 1
            row, why = make(g, r, source, loaded_at)
            if row is None:
                stats['invalid'][why] += 1
                continue
            stores = [g(r, c) for c in store_col if g(r, c)]
            tender = next((t for t in map(tender_of, stores) if t), None)
            for st in stores:
                tenders.learn(st)
            buf.append((tender,) + row[1:] + (text(g(r, 'Project'), 100),))
            if len(buf) >= BATCH:
                cur.executemany(sql, buf)
                buf.clear()
                if progress:
                    progress(stats['read'], stats['read'] - sum(stats['invalid'].values()))
        if buf:
            cur.executemany(sql, buf)
        staged = stats['read'] - sum(stats['invalid'].values())
        if not staged:
            raise InventoryFileError('No usable rows: ' + ', '.join(f'{k} ({n:,})' for k, n in stats['invalid'].items()))
        # Stores with no TN tag of their own: resolved now that every tagged store in the file has been seen.
        sc = "COALESCE(NULLIF(current_store, ''), NULLIF(grn_store, ''), min_store)" if sub == 'warehouse' else spec['store']
        for store, project in cur.execute(f'SELECT DISTINCT {sc}, project_hint FROM #stage WHERE tender_no IS NULL').fetchall():
            t = tenders.resolve(store, project)
            if t:
                cur.execute(f'UPDATE #stage SET tender_no = ? WHERE tender_no IS NULL AND ISNULL({sc}, \'\') = ? '
                            f"AND ISNULL(project_hint, '') = ?", t, store or '', project or '')
        names = ', '.join(cols)
        if sub == 'contractor':  # who each item was passed on to survives a new at_contractor file
            cur.execute("IF OBJECT_ID('tempdb..#keep') IS NOT NULL DROP TABLE #keep; "
                        "SELECT item_serial_no, installer_name, installer_code, installer_issued_at INTO #keep "
                        "FROM material_at_contractor WHERE installer_name IS NOT NULL OR installer_code IS NOT NULL")
        cur.execute(f'DELETE FROM {spec["table"]}')
        if spec['key']:
            cur.execute(f"""INSERT INTO {spec['table']} WITH (TABLOCK) ({names})
                SELECT {names} FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY {spec['key']}
                                                                 ORDER BY {spec['order']}) rn FROM #stage) s
                WHERE rn = 1""")
        else:
            cur.execute(f"INSERT INTO {spec['table']} WITH (TABLOCK) ({names}) SELECT {names} FROM #stage ORDER BY id")
        stats['saved'] = cur.rowcount
        stats['repeated'] = staged - stats['saved']
        if sub == 'contractor':
            cur.execute("""UPDATE c SET installer_name = k.installer_name, installer_code = k.installer_code,
                                        installer_issued_at = k.installer_issued_at
                           FROM material_at_contractor c JOIN #keep k ON k.item_serial_no = c.item_serial_no""")
        for t, n in cur.execute(f'SELECT ISNULL(tender_no, \'\'), COUNT(*) FROM {spec["table"]} GROUP BY tender_no').fetchall():
            stats['tenders'][t] = n
        cn.commit()
        return stats
    except Exception:
        cn.rollback()
        raise
    finally:
        cn.close()


def _load_handoff(cn, cur, g, first, it, progress) -> dict:
    """available_at_installer (vendor): the items each contractor has passed to a named installer and are still not
    installed. Replaces the installer columns of material_at_contractor: cleared for every item, then set for these."""
    if not cur.execute('SELECT TOP 1 1 FROM material_at_contractor').fetchone():
        raise InventoryFileError('Upload the at_contractor file first: this list only says which of its items have '
                                 'been passed on to an installer.')
    cur.execute("IF OBJECT_ID('tempdb..#h') IS NOT NULL DROP TABLE #h; CREATE TABLE #h (id INT IDENTITY, "
                "item_serial_no VARCHAR(40), installer_name VARCHAR(150), installer_code VARCHAR(40), "
                "installer_issued_at DATETIME)")
    sql = 'INSERT INTO #h (item_serial_no, installer_name, installer_code, installer_issued_at) VALUES (?,?,?,?)'
    stats = {'sub': 'handoff', 'read': 0, 'saved': 0, 'invalid': Counter(), 'tenders': Counter(), 'repeated': 0,
             'not_found': 0}
    buf = []
    for r in _chain(first, it):
        stats['read'] += 1
        serial = text(g(r, 'Item Serial No.'), 40)
        if not serial:
            stats['invalid']['No Item Serial No.'] += 1
            continue
        buf.append((serial, text(g(r, 'Installer Name - WFM Code'), 150) or text(g(r, 'Installer Name'), 150),
                    text(g(r, 'Installer Code'), 40), ts(g(r, 'Item Issued Date'))))
        if len(buf) >= BATCH:
            cur.executemany(sql, buf)
            buf.clear()
            if progress:
                progress(stats['read'], stats['read'] - sum(stats['invalid'].values()))
    if buf:
        cur.executemany(sql, buf)
    cur.execute("""IF OBJECT_ID('tempdb..#hl') IS NOT NULL DROP TABLE #hl;
        SELECT item_serial_no, installer_name, installer_code, installer_issued_at INTO #hl
        FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY item_serial_no ORDER BY installer_issued_at DESC, id DESC) rn
              FROM #h) x WHERE rn = 1""")
    listed = cur.execute('SELECT COUNT(*) FROM #hl').fetchone()[0]
    cur.execute("""UPDATE material_at_contractor SET installer_name = NULL, installer_code = NULL,
                       installer_issued_at = NULL
                   WHERE installer_name IS NOT NULL OR installer_code IS NOT NULL OR installer_issued_at IS NOT NULL""")
    cur.execute("""UPDATE c SET installer_name = h.installer_name, installer_code = h.installer_code,
                                installer_issued_at = h.installer_issued_at
                   FROM material_at_contractor c JOIN #hl h ON h.item_serial_no = c.item_serial_no""")
    stats['saved'] = cur.rowcount
    stats['repeated'] = stats['read'] - sum(stats['invalid'].values()) - listed
    stats['not_found'] = listed - stats['saved']
    if not stats['saved']:
        raise InventoryFileError(f'None of the {listed:,} items is in material_at_contractor - upload the matching '
                                 'at_contractor file first.')
    for t, n in cur.execute("""SELECT ISNULL(tender_no, ''), COUNT(*) FROM material_at_contractor
                               WHERE installer_code IS NOT NULL OR installer_name IS NOT NULL GROUP BY tender_no""").fetchall():
        stats['tenders'][t] = n
    cn.commit()
    return stats


def _chain(first, it):
    yield first
    yield from it


def summary(stats: dict) -> str:
    """One line for the job / the script's log."""
    projects = ', '.join(f'TN-{t}' if t else 'no project' for t in sorted(stats['tenders'], key=lambda x: (x == '', x)))
    sub = stats['sub']
    if sub == 'handoff':
        line = (f"{stats['saved']:,} contractor items marked as passed on to an installer ({projects})"
                + (f"; {stats['not_found']:,} listed items are not in at_contractor" if stats['not_found'] else ''))
    else:
        what = {'stock': 'stock movements', 'warehouse': 'meter serials (warehouse report)',
                'installer': 'meter serials at in-house installers', 'contractor': 'meter serials at contractor stores'}[sub]
        line = f"{stats['saved']:,} {what} saved for {projects or 'no project'}"
        if stats['repeated']:
            line += f"; {stats['repeated']:,} repeated serial rows kept once (latest)"
        no_project = stats['tenders'].get('', 0)
        if no_project:
            line += f'; {no_project:,} rows could not be matched to a project'
    return line + '.'
