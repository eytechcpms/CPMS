import React, { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';

/** Every client-side list in the app shows this many rows per page. */
export const PAGE_SIZE = 10;
export const SIZE_OPTIONS = [10, 20, 50, 100];   // rows per page the user can choose
const MAX_LINKS = 50;                              // page numbers shown at once (up to 50 pages)

/**
 * Pages a list on the client.
 *   const { rows, pager } = usePaged(sortedRows);   // rows = the current page
 *   ...render rows..., then {pager}
 * Goes back to page 1 when the list's length changes (a new filter or search).
 */
export function usePaged(list, size = PAGE_SIZE, label = 'rows') {
  const [page, setPage] = useState(0);
  const all = list || [];
  const pages = size > 0 ? Math.max(1, Math.ceil(all.length / size)) : 1;
  useEffect(() => { setPage(0); }, [all.length]);
  const at = Math.min(page, pages - 1);
  return {
    rows: size > 0 ? all.slice(at * size, at * size + size) : all,
    page: at,
    pager: sizeProp > 0 && all.length > SIZE_OPTIONS[0] ? <PagerBar page={at} pages={pages} total={all.length} size={size} onPage={setPage} onSize={(n) => { setChosen(n); setPage(0); }} label={label} /> : null,
  };
}

/** "26–50 of 222 rows   ‹ 1 2 [3] 4 … 9 ›" */
export function PagerBar({ page, pages, total, size = PAGE_SIZE, onPage, onSize, label = 'rows', className = '' }) {
  const from = page * size + 1;
  const to = Math.min(total, (page + 1) * size);
  const nums = [];
  for (let p = 0; p < pages; p++) {
    if (pages <= MAX_LINKS || p === 0 || p === pages - 1 || Math.abs(p - page) <= 1) nums.push(p);
    else if (nums[nums.length - 1] !== '…') nums.push('…');
  }
  const btn = 'min-w-8 h-8 px-2 inline-flex items-center justify-center rounded-lg border text-xs font-semibold tabular-nums transition';
  return (
    <nav aria-label="Pages" className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 border-t border-slate-200 bg-white ${className}`}>
      <span className="text-xs text-slate-500 tabular-nums">{from.toLocaleString('en-IN')}–{to.toLocaleString('en-IN')} of {total.toLocaleString('en-IN')} {label}</span>
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" aria-label="Previous page" disabled={page === 0} onClick={() => onPage(page - 1)}
          className={`${btn} border-slate-200 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-default`}><ChevronLeft className="w-4 h-4" /></button>
        {nums.map((p, i) => (p === '…'
          ? <span key={`g${i}`} className="px-1 text-slate-400">…</span>
          : <button key={p} type="button" aria-current={p === page ? 'page' : undefined} onClick={() => onPage(p)}
              className={`${btn} ${p === page ? 'border-[#0d2a44] bg-[#0d2a44] text-white' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}>{p + 1}</button>))}
        <button type="button" aria-label="Next page" disabled={page >= pages - 1} onClick={() => onPage(page + 1)}
          className={`${btn} border-slate-200 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-default`}><ChevronRight className="w-4 h-4" /></button>
      </div>
    </nav>
  );
}
