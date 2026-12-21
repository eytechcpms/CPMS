import React, { useCallback, useMemo, useState } from 'react';
import { ChevronUp, ChevronDown, ChevronsUpDown } from 'lucide-react';
import { PAGE_SIZE } from './paging';
import { DataTable, Column } from './DataTable';

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

/** Compare two cell values: numbers numerically, everything else as natural text. Empty values always last. */
export function compareValues(a, b) {
  const ea = a === null || a === undefined || a === '' || (typeof a === 'number' && Number.isNaN(a));
  const eb = b === null || b === undefined || b === '' || (typeof b === 'number' && Number.isNaN(b));
  if (ea || eb) return ea && eb ? 0 : ea ? 1 : -1;
  if (typeof a === 'boolean' || typeof b === 'boolean') return Number(a) - Number(b);
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  const na = Number(a);
  const nb = Number(b);
  if (typeof a !== 'object' && typeof b !== 'object' && String(a).trim() !== '' && String(b).trim() !== '' && !Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
  return collator.compare(String(a), String(b));
}

/**
 * Client-side sorting.
 *   const { sort, toggle, sortRows } = useSort({ key: 'name', dir: 'asc' }, { name: (r) => r.name, ... });
 * Clicking a column cycles ascending → descending → original order.
 */
export function useSort(initial = null, accessors = {}) {
  const [sort, setSort] = useState(initial);
  const toggle = useCallback((key) => {
    setSort((s) => (!s || s.key !== key ? { key, dir: 'asc' } : s.dir === 'asc' ? { key, dir: 'desc' } : null));
  }, []);
  const sortRows = useCallback((rows) => {
    if (!sort || !rows) return rows;
    const get = accessors[sort.key] || ((r) => r?.[sort.key]);
    const dir = sort.dir === 'desc' ? -1 : 1;
    return rows
      .map((r, i) => [r, i])
      .sort(([ra, ia], [rb, ib]) => {
        const va = get(ra);
        const vb = get(rb);
        const emptyA = va === null || va === undefined || va === '';
        const emptyB = vb === null || vb === undefined || vb === '';
        if (emptyA || emptyB) return emptyA && emptyB ? ia - ib : emptyA ? 1 : -1; // empties last in both directions
        return compareValues(va, vb) * dir || ia - ib;
      })
      .map(([r]) => r);
  }, [sort, accessors]); // eslint-disable-line react-hooks/exhaustive-deps
  return { sort, setSort, toggle, sortRows };
}

/** Rows sorted with useSort, memoised on the input array. */
export function useSortedRows(rows, initial, accessors) {
  const s = useSort(initial, accessors);
  const sorted = useMemo(() => s.sortRows(rows), [rows, s.sort]); // eslint-disable-line react-hooks/exhaustive-deps
  return { ...s, rows: sorted };
}

// The <td> elements a row renderer returned, through fragments, arrays and conditionals.
function cellsOf(node, out = []) {
  React.Children.forEach(node, (c) => {
    if (!React.isValidElement(c)) return;
    if (c.type === React.Fragment) cellsOf(c.props.children, out);
    else out.push(c);
  });
  return out;
}

/**
 * Client-side sortable table, drawn with PrimeReact's DataTable.
 *   cols = [[key|null, label, align?]]  (key null = not sortable)
 *   render(row) returns the row's <td> cells; each <td>'s content and className go into that column.
 *   accessors = { key: (row) => sortValue } for columns whose sort value is not row[key].
 */
export function SortableTable({ rows, cols, render, rowKey, rowProps, className = 'w-full text-xs',
  initial = null, accessors, stickyHead, empty = null, pageSize = PAGE_SIZE, label = 'rows', scrollHeight }) {
  // Each row carries its sort values in __s<i> fields, so PrimeReact sorts on exactly what useSort used to.
  const data = useMemo(() => (rows || []).map((r, i) => {
    const d = { __row: r, __i: i };
    cols.forEach(([k], ci) => { if (k) d[`__s${ci}`] = (accessors?.[k] || ((x) => x?.[k]))(r); });
    return d;
  }), [rows, cols, accessors]);

  // render(row) once per row and draw, not once per cell.
  const cache = new Map();
  const cell = (d, ci) => {
    let cells = cache.get(d);
    if (!cells) { cells = cellsOf(render(d.__row)); cache.set(d, cells); }
    return cells[ci];
  };
  const initialIdx = initial ? cols.findIndex(([k]) => k === initial.key) : -1;

  return (
    <DataTable
      value={data}
      dataKey="__i"
      pageSize={pageSize}
      label={label}
      className={className}
      emptyMessage={empty ?? 'No records found'}
      {...(initialIdx >= 0 ? { sortField: `__s${initialIdx}`, sortOrder: initial.dir === 'desc' ? -1 : 1 } : {})}
      {...(scrollHeight ? { scrollable: true, scrollHeight } : {})}
      rowClassName={rowProps ? (d) => rowProps(d.__row)?.className || '' : undefined}
      onRowClick={rowProps ? (e) => rowProps(e.data.__row)?.onClick?.(e.originalEvent) : undefined}
    >
      {cols.map(([k, h, align], ci) => (
        <Column
          key={`${ci}-${typeof h === 'string' ? h : k || ci}`}
          header={h}
          sortable={!!k}
          sortField={k ? `__s${ci}` : undefined}
          alignHeader={align || 'left'}
          headerClassName={align ? `text-${align}` : undefined}
          bodyClassName={(d) => cell(d, ci)?.props.className || ''}
          body={(d) => cell(d, ci)?.props.children ?? null}
        />
      ))}
    </DataTable>
  );
}

/** Sortable <th>. Pass sortKey=null for non-sortable columns (e.g. Actions). */
export function SortTh({ label, sortKey, sort, onSort, align = 'left', className = '', title, children }) {
  const active = sort && sortKey && sort.key === sortKey;
  const justify = align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start';
  const ariaSort = active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none';
  if (!sortKey) {
    return <th className={`${className} text-${align}`} title={title}>{label ?? children}</th>;
  }
  return (
    <th className={`${className} text-${align}`} aria-sort={ariaSort} title={title}>
      <button type="button" onClick={() => onSort(sortKey)} style={{ textTransform: 'inherit', letterSpacing: 'inherit', fontWeight: 'inherit' }}
              className={`group inline-flex items-center gap-1 w-full ${justify} hover:text-[#0d2a44] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#f26522]/50 rounded`}
              title={`Sort by ${typeof label === 'string' ? label : sortKey}`}>
        <span className={active ? 'text-[#0d2a44]' : ''}>{label ?? children}</span>
        {active
          ? (sort.dir === 'asc' ? <ChevronUp className="w-3.5 h-3.5 text-[#f26522] shrink-0" /> : <ChevronDown className="w-3.5 h-3.5 text-[#f26522] shrink-0" />)
          : <ChevronsUpDown className="w-3 h-3 opacity-30 group-hover:opacity-70 shrink-0" />}
      </button>
    </th>
  );
}
