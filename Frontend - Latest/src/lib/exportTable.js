/**
 * Downloads for tables: an Excel sheet (.xlsx, header row in bold dark text on light sky blue) and a PDF table.
 * Both libraries load only when a download is asked for, so they are not part of the page's first load.
 */
const stamp = () => {
  const t = new Date();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
};
export const safeName = (s) => String(s || 'table').replace(/[^\w\- ]+/g, '').trim().replace(/\s+/g, '_') || 'table';

/** One cell value as plain data: numbers stay numbers, everything else becomes text. */
export function plain(v) {
  if (v == null || v === '') return '';
  if (typeof v === 'number') return Number.isFinite(v) ? v : '';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (v instanceof Date) return v.toISOString().slice(0, 10);
  if (Array.isArray(v)) return v.map(plain).filter((x) => x !== '').join(', ');
  if (typeof v === 'object') return plain(v.label ?? v.name ?? v.text ?? v.title ?? '');
  return String(v);
}

/** Text of a React node (a header such as <span title="..">Plan</span>). */
export function textOf(node) {
  if (node == null || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  return textOf(node.props?.children);
}

/** headers: ['Name', ...]; rows: arrays of plain values. */
export async function exportXlsx(name, headers, rows, sheet = 'Sheet1') {
  const { default: writeExcelFile } = await import('write-excel-file/browser');
  const head = headers.map((h) => ({ value: String(h), fontWeight: 'bold', color: '#0d2a44', backgroundColor: '#bae3f7' }));
  const body = rows.map((r) => r.map((v) => { const p = plain(v); return p === '' ? null : p; }));
  await writeExcelFile([head, ...body], { sheet: String(sheet).replace(/[\\/?*[\]:]/g, ' ').slice(0, 30) })
    .toFile(`${safeName(name)}_${stamp()}.xlsx`);
}

/** A PDF with a title, optional lines of detail and one table (landscape when wide). */
export async function exportPdf(name, title, headers, rows, details = []) {
  const [{ jsPDF }, { default: autoTable }] = await Promise.all([import('jspdf'), import('jspdf-autotable')]);
  const doc = new jsPDF({ orientation: headers.length > 6 ? 'landscape' : 'portrait', unit: 'pt', format: 'a4' });
  let y = 40;
  doc.setFontSize(15);
  doc.text(String(title), 40, y);
  doc.setFontSize(9);
  doc.setTextColor(90);
  details.filter(Boolean).forEach((line) => { y += 14; doc.text(String(line), 40, y); });
  doc.setTextColor(0);
  autoTable(doc, {
    startY: y + 14,
    head: [headers.map(String)],
    body: rows.map((r) => r.map((v) => String(plain(v)))),
    styles: { fontSize: 8, cellPadding: 3 },
    headStyles: { fillColor: [186, 227, 247], textColor: [13, 42, 68], fontStyle: 'bold' },
    alternateRowStyles: { fillColor: [245, 247, 250] },
    margin: { left: 40, right: 40 },
  });
  doc.save(`${safeName(name)}_${stamp()}.pdf`);
}

/** A sheet laid out by hand: rows of cells ({ value, ...style } or plain values), with column widths. Spans via columnSpan. */
export async function exportXlsxRows(name, rows, sheet = 'Sheet1', widths = []) {
  const { default: writeExcelFile } = await import('write-excel-file/browser');
  const data = rows.map((r) => r.map((c) => {
    if (c == null) return null;
    if (typeof c === 'object' && !(c instanceof Date) && 'value' in c) { const p = plain(c.value); return { ...c, value: p === '' ? null : p }; }
    const p = plain(c); return p === '' ? null : p;
  }));
  await writeExcelFile(data, { sheet: String(sheet).replace(/[\\/?*[\]:]/g, ' ').slice(0, 30), columns: widths.map((width) => ({ width })) })
    .toFile(`${safeName(name)}_${stamp()}.xlsx`);
}