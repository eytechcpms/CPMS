export const GRANULARITIES = [
  { key: 'day', label: 'Day-wise' },
  { key: 'week', label: 'Weekly' },
  { key: 'month', label: 'Monthly' },
  { key: 'quarter', label: 'Quarterly' },
  { key: 'half', label: 'Half-yearly' },
  { key: 'year', label: 'Yearly' },
];

export const CHART_TYPES = [
  { key: 'combo', label: 'Combo (bar + line)' },
  { key: 'bar', label: 'Grouped bar' },
  { key: 'stacked', label: 'Stacked bar' },
  { key: 'line', label: 'Line' },
  { key: 'area', label: 'Area' },
  { key: 'pie', label: 'Pie' },
  { key: 'donut', label: 'Donut' },
  { key: 'radar', label: 'Radar' },
  { key: 'table', label: 'Data table' },
];

export const PALETTE = ['#f26522', '#0d2a44', '#195584', '#10b981', '#8b5cf6', '#f59e0b', '#ec4899', '#64748b'];

export const fmt = (v, unit) => {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const n = Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
  return unit === '%' ? `${n}%` : n;
};

const csvCell = (v) => {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

function download(filename, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function seriesRows(series) {
  return series.points.map((p) => ({
    Period: p.label,
    'Period start': p.start,
    ...Object.fromEntries(series.measures.map((m) => [`${m.label}${m.unit === '%' ? ' (%)' : ''}`, p[m.key]])),
  }));
}

export function toCsv(rows) {
  if (!rows.length) return '';
  const cols = Object.keys(rows[0]);
  return [cols.join(','), ...rows.map((r) => cols.map((c) => csvCell(r[c])).join(','))].join('\n');
}

export function exportSeriesCsv(series) {
  const name = `${series.kpi_code || series.metric}_${series.scope}_${series.granularity}.csv`;
  download(name, new Blob([toCsv(seriesRows(series))], { type: 'text/csv;charset=utf-8' }));
}

export function exportAllCsv(allSeries, scope, granularity) {
  const rows = [];
  allSeries.forEach((s) =>
    s.points.forEach((p) =>
      s.measures.forEach((m) =>
        rows.push({
          KPI: s.kpi_code || '',
          Metric: s.name,
          Scope: s.scope,
          Granularity: s.granularity,
          Period: p.label,
          'Period start': p.start,
          Measure: m.label,
          Value: p[m.key],
        })
      )
    )
  );
  download(`genus_report_${scope}_${granularity}.csv`, new Blob([toCsv(rows)], { type: 'text/csv;charset=utf-8' }));
}

function serializeSvg(container) {
  const svg = container?.querySelector('svg.recharts-surface');
  if (!svg) return null;
  const { width, height } = svg.getBoundingClientRect();
  const clone = svg.cloneNode(true);
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', width);
  clone.setAttribute('height', height);
  clone.setAttribute('font-family', 'Arial, Helvetica, sans-serif');
  return { xml: new XMLSerializer().serializeToString(clone), width, height };
}

export function exportPng(container, title, filename) {
  const s = serializeSvg(container);
  if (!s) return;
  const scale = 2;
  const head = 44;
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement('canvas');
    canvas.width = s.width * scale;
    canvas.height = (s.height + head) * scale;
    const ctx = canvas.getContext('2d');
    ctx.scale(scale, scale);
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, s.width, s.height + head);
    ctx.fillStyle = '#0d2a44';
    ctx.font = 'bold 15px Arial';
    ctx.fillText(title, 14, 28);
    ctx.drawImage(img, 0, head);
    canvas.toBlob((b) => b && download(filename, b), 'image/png');
  };
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(s.xml)}`;
}

export function printReport(container, series) {
  const s = serializeSvg(container);
  const rows = seriesRows(series);
  const cols = rows.length ? Object.keys(rows[0]) : [];
  const esc = (v) => String(v ?? '—').replace(/</g, '&lt;');
  const w = window.open('', '_blank', 'width=900,height=700');
  if (!w) return;
  w.document.write(`<html><head><title>${esc(series.name)}</title>
    <style>body{font-family:Arial,sans-serif;padding:24px;color:#0d2a44}h1{font-size:18px;margin:0}
    p{color:#64748b;font-size:12px}table{border-collapse:collapse;width:100%;margin-top:16px;font-size:12px}
    th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:right}th:first-child,td:first-child{text-align:left}
    th{background:#f1f5f9}</style></head><body>
    <h1>${esc(series.kpi_code ? series.kpi_code + ' — ' : '')}${esc(series.name)}</h1>
    <p>Scope: ${esc(series.scope)} • Granularity: ${esc(series.granularity)} • Generated ${new Date().toLocaleString()}</p>
    ${s ? s.xml : ''}
    <table><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>
    <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td>${esc(typeof r[c] === 'number' ? fmt(r[c]) : r[c])}</td>`).join('')}</tr>`).join('')}</tbody></table>
    </body></html>`);
  w.document.close();
  w.focus();
  setTimeout(() => w.print(), 300);
}
