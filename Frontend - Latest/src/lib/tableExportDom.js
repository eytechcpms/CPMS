import { exportXlsx } from './exportTable';

/**
 * An "Excel" button above every plain <table> in the app (the ones that are not the app's DataTable, which has its
 * own button): the sheet is read from what the table shows - header cells, then each row's cells. Tables are
 * found as the pages draw them (a MutationObserver), so a new table needs nothing from its page.
 * A table can opt out with data-no-export.
 */
const MARK = 'data-xl';
const cellText = (c) => (c.innerText ?? c.textContent ?? '').replace(/\s+/g, ' ').trim();

function read(table) {
  const head = [...table.querySelectorAll('thead tr')].pop();
  const headers = head ? [...head.children].map(cellText) : [];
  const rows = [...table.querySelectorAll('tbody tr')]
    .filter((tr) => !tr.closest('table') || tr.closest('table') === table)
    .map((tr) => [...tr.children].map((c) => {
      const t = cellText(c);
      // keep plain numbers as numbers in the sheet ("1,23,456" -> 123456)
      const n = t.replace(/,/g, '');
      return /^-?\d+(\.\d+)?$/.test(n) && !/^0\d/.test(n) ? Number(n) : t;
    }));
  const width = Math.max(headers.length, ...rows.map((r) => r.length), 0);
  while (headers.length < width) headers.push(`Column ${headers.length + 1}`);
  return { headers: headers.map((h, i) => h || `Column ${i + 1}`), rows };
}

function nameOf(table) {
  const card = table.closest('section, .dkm-card, .card, [class*="Card"]');
  const title = card?.querySelector('h1, h2, h3')?.textContent?.trim();
  const page = window.location.pathname.split('/').filter(Boolean).pop() || 'page';
  return `${page}_${title || 'table'}`.slice(0, 80);
}

function enhance(table) {
  if (table.hasAttribute(MARK) || table.hasAttribute('data-no-export')) return;
  if (table.closest('.p-datatable, .p-paginator, .tbl-export')) return;   // the DataTable has its own button
  if (!table.querySelector('tbody tr')) return;
  table.setAttribute(MARK, '1');
  const bar = document.createElement('div');
  bar.className = 'tbl-export';
  bar._table = table;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.title = 'Download this table as an Excel sheet';
  btn.textContent = 'Excel';
  btn.onclick = async () => {
    const { headers, rows } = read(table);
    btn.disabled = true;
    try { await exportXlsx(nameOf(table), headers, rows, 'Table'); } finally { btn.disabled = false; }
  };
  bar.appendChild(btn);
  const host = table.closest('.dkm-tbl-wrap') || table;
  host.parentNode?.insertBefore(bar, host);
}

let queued = false;
function scan() {
  queued = false;
  // drop buttons whose table has gone from the page
  document.querySelectorAll('.tbl-export').forEach((b) => { if (b._table && !b._table.isConnected) b.remove(); });
  document.querySelectorAll('table:not([data-xl])').forEach(enhance);
}

export function initTableExport() {
  const queue = () => { if (!queued) { queued = true; setTimeout(scan, 250); } };
  new MutationObserver(queue).observe(document.body, { childList: true, subtree: true });
  queue();
}
