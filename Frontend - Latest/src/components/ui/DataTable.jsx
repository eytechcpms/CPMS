import React from 'react';
import { DataTable as PrimeDataTable } from 'primereact/datatable';
import { Column } from 'primereact/column';
import { ColumnGroup } from 'primereact/columngroup';
import { Row } from 'primereact/row';
import { PAGE_SIZE } from './paging';
import { compareValues } from './sortable';
import { FileSpreadsheet } from 'lucide-react';
import { titleCase } from '../../lib/titleCase';
import { exportXlsx, textOf } from '../../lib/exportTable';

export { Column, ColumnGroup, Row };

/** Sorts with the app's natural order (numbers as numbers, empty values last in both directions). */
export function naturalSort({ data, field, order }) {
  const get = typeof field === 'function' ? field : (r) => resolve(r, field);
  return data
    .map((r, i) => [r, i])
    .sort(([ra, ia], [rb, ib]) => {
      const va = get(ra);
      const vb = get(rb);
      const ea = va === null || va === undefined || va === '';
      const eb = vb === null || vb === undefined || vb === '';
      if (ea || eb) return ea && eb ? ia - ib : ea ? 1 : -1;
      return compareValues(va, vb) * order || ia - ib;
    })
    .map(([r]) => r);
}

function resolve(obj, path) {
  if (!obj || !path) return undefined;
  if (Object.prototype.hasOwnProperty.call(obj, path)) return obj[path];
  return String(path).split('.').reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

/**
 * The app's table: PrimeReact DataTable with the house defaults.
 *   <DataTable value={rows} dataKey="id">
 *     <Column field="name" header="Name" sortable />
 *     <Column header="Status" sortable sortField="status" body={(r) => <StatusBadge s={r.status} />} />
 *     <Column header="Actions" body={...} />            // no sortable = not sortable
 *   </DataTable>
 * - Every sortable column sorts asc → desc → original order, numbers naturally, empties last.
 * - Pages at 10 rows (PAGE_SIZE) when there are more; pageSize={0} shows everything.
 */
export const ROWS_PER_PAGE = [10, 20, 50, 100];
const MAX_PAGE_LINKS = 50;   // page-number buttons shown at once (up to 50 pages)

/** Columns of a table as plain data for a download: header text and a getter. A column with no field and no
 *  exportValue (an Actions column, an icon) is left out. */
function exportColumns(children) {
  const out = [];
  const walk = (kids) => React.Children.forEach(kids, (raw) => {
    if (!React.isValidElement(raw)) return;
    if (raw.type === React.Fragment) { walk(raw.props.children); return; }
    if (raw.type !== Column) return;
    const p = raw.props;
    const header = textOf(p.header);
    const get = p.exportValue || ((r) => resolve(r, p.field || p.sortField));
    if (!header || (!p.exportValue && !p.field && !p.sortField)) return;
    out.push({ header, get });
  });
  walk(children);
  return out;
}

export function DataTable({ value, pageSize = PAGE_SIZE, className = '', emptyMessage = 'No records found', label = 'rows', children, noExport = false, exportName, alwaysPaginate = false, noSelect = false, onSelectedChange, ...rest }) {
  const rows = value || [];
  const [perPage, setPerPage] = React.useState(pageSize);
  const [first, setFirst] = React.useState(0);
  const [busy, setBusy] = React.useState(false);
  // A tick box on every row; Excel (and any outside button, via onSelectedChange) works on the ticked rows.
  const grouped = React.Children.toArray(rest.headerColumnGroup).length > 0 || 'selection' in rest || 'frozenValue' in rest;
  const selectable = !noSelect && !grouped;
  const [picked, setPicked] = React.useState([]);
  const live = picked;
  const onPick = (e) => setPicked(e.value);   // the header box works on this page only (selectionPageOnly below)
  React.useEffect(() => { setPicked([]); }, [rows.length]);          // the data changed (filter, reload): start the ticks again
  React.useEffect(() => { onSelectedChange?.(picked); }, [picked]); // eslint-disable-line react-hooks/exhaustive-deps
  const paged = pageSize > 0 && (alwaysPaginate ? rows.length > 0 : rows.length > Math.min(pageSize, ROWS_PER_PAGE[0])); // alwaysPaginate: the page bar shows even when everything fits on one page
  const options = [...new Set([...ROWS_PER_PAGE, pageSize].filter((n) => n > 0))].sort((a, b) => a - b);
  const download = async () => {
    const cols = exportColumns(children);
    if (!cols.length) return;
    setBusy(true);
    try {
      const page = window.location.pathname.split('/').filter(Boolean).pop() || 'page';
      await exportXlsx(exportName || `${page}_${label}`, cols.map((c) => c.header), (selectable ? live : rows).map((r) => cols.map((c) => c.get(r))), label);
    } finally { setBusy(false); }
  };
  return (
    <>
      {!noExport && rows.length > 0 && (
        <div className="tbl-export">
          <button type="button" onClick={download} disabled={busy || (selectable && !live.length)}
                  title={selectable && !live.length ? 'Tick the rows to download' : `Download ${selectable ? live.length : 'this table'} as an Excel sheet`} aria-label={`Download ${label} as Excel`}>
            <FileSpreadsheet size={14} aria-hidden="true" /> {busy ? 'Preparing…' : `Excel${selectable && live.length ? ` (${live.length})` : ''}`}
          </button>
        </div>
      )}
    <PrimeDataTable
      value={rows}
      removableSort
      sortMode="single"
      size="small"
      paginator={paged}
      rows={paged ? perPage : undefined}
      first={first}
      onPage={(e) => { if (e.rows !== perPage) setPicked([]); /* new rows-per-page: ticks start again */ setFirst(e.first); setPerPage(e.rows); }}
      rowsPerPageOptions={options}
      pageLinkSize={MAX_PAGE_LINKS}
      paginatorTemplate="CurrentPageReport RowsPerPageDropdown PrevPageLink PageLinks NextPageLink"
      currentPageReportTemplate={`{first}–{last} of {totalRecords} ${label}`}
      emptyMessage={emptyMessage}
      className={`app-table ${className}`}
      {...(selectable ? { selectionMode: 'checkbox', selection: live, onSelectionChange: onPick, selectionPageOnly: true, metaKeySelection: false } : {})}
      {...rest}
    >
      {selectable && <Column selectionMode="multiple" headerStyle={{ width: '2.5rem' }} bodyStyle={{ width: '2.5rem' }} />}
      {withNaturalSort(children)}
    </PrimeDataTable>
    </>
  );
}

// Gives every sortable <Column> without its own sortFunction the natural sort, and every sortable
// <Column> a sortField: PrimeReact tracks the sorted column by it, so one with only a sortFunction would not sort.
// Text column headers are shown in Title Case.
function withNaturalSort(children) {
  let n = 0;
  const walk = (kids) => React.Children.map(kids, (raw) => {
    if (!React.isValidElement(raw)) return raw;
    if (raw.type === React.Fragment) return walk(raw.props.children); // flattened: DataTable only sees direct Columns
    const child = raw.type === Column && typeof raw.props.header === 'string' && titleCase(raw.props.header) !== raw.props.header
      ? React.cloneElement(raw, { header: titleCase(raw.props.header) })
      : raw;
    if (child.type !== Column || !child.props.sortable) return child;
    const i = n++;
    const sortField = child.props.sortField || child.props.field || `__col${i}`;
    const patch = {};
    if (!child.props.sortField && !child.props.field) patch.sortField = sortField;
    if (!child.props.sortFunction) {
      if (sortField.startsWith('__col')) return child; // nothing to sort by
      patch.sortFunction = (e) => naturalSort({ data: e.data, field: sortField, order: e.order });
    }
    return Object.keys(patch).length ? React.cloneElement(child, patch) : child;
  });
  return walk(children);
}

export default DataTable;
