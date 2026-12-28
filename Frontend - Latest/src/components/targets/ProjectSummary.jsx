import React, { useEffect, useMemo, useState } from 'react';
import { Loader2, AlertTriangle, FileSpreadsheet } from 'lucide-react';
import { exportXlsxRows } from '../../lib/exportTable';
import { api } from '../../services/api';
import MonthlyPerformanceModal from '../ui/MonthlyPerformanceModal';

/**
 * My KPIs > Project summary: the KPI report of a project. Choose the project (EH / admin: every project; CPM: his own),
 * one or more period types (Day, Week, Month, Quarter, Half-yearly, Yearly; up to four, each a block of columns) and a
 * date: each block is the period of that type that contains the date.   GET /targets/summary
 */
const TYPES = [['DAY', 'Day'], ['WEEK', 'Week'], ['MONTH', 'Month'], ['QUARTER', 'Quarter'], ['HALF', 'Half-yearly'], ['YEAR', 'Yearly']];
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const nf = (v, u) => (v == null ? '' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: u === '%' || Math.abs(v) < 100 ? 2 : 0 }));
const cls = (v) => (v == null ? 'text-slate-400' : v >= 90 ? 'text-emerald-700' : v >= 60 ? 'text-amber-700' : 'text-rose-700');
// sheet-like header colours: the KPI columns in navy, each period block in its own colour (dark band, light sub-rows)
// The DK skin forces every <th> to var(--th-bg) / var(--th-ink) with !important, so the colours go in through those.
const hs = (bg, ink) => ({ '--th-bg': bg, '--th-ink': ink, background: bg, color: ink });
const inkOf = (v) => (v == null ? '#94a3b8' : v >= 90 ? '#047857' : v >= 60 ? '#b45309' : '#be123c');
const KPI_HEAD = hs('#0d2a44', '#fff');
const BLOCK = [
  { dark: '#1d4ed8', mid: '#bfdbfe', light: '#eff6ff' },   // blue
  { dark: '#047857', mid: '#a7f3d0', light: '#ecfdf5' },   // green
  { dark: '#b45309', mid: '#fde68a', light: '#fffbeb' },   // amber
  { dark: '#6d28d9', mid: '#ddd6fe', light: '#f5f3ff' },   // violet
];
const dmy = (iso) => { const d = new Date(`${iso}T00:00:00`); return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }); };

export default function ProjectSummary() {
  const [project, setProject] = useState('ALL');
  const [types, setTypes] = useState(['MONTH']);
  const [on, setOn] = useState(today());
  const [st, setSt] = useState({ loading: true, data: null, error: null });
  const [b2b, setB2b] = useState(null);   // kpi_target id whose Better than Before chart is open

  useEffect(() => {
    let live = true;
    setSt((s) => ({ ...s, loading: true, error: null }));
    api.req('GET', `/targets/summary?project=${encodeURIComponent(project)}&types=${types.join(',')}&on=${on}`)
      .then((data) => live && setSt({ loading: false, data, error: null }))
      .catch((e) => live && setSt((s) => ({ ...s, loading: false, error: e.message || 'Could not load the summary' })));
    return () => { live = false; };
  }, [project, types, on]);

  const toggle = (t) => setTypes((cur) => {
    if (cur.includes(t)) return cur.length > 1 ? cur.filter((x) => x !== t) : cur;
    return cur.length >= 4 ? cur : TYPES.map(([id]) => id).filter((id) => id === t || cur.includes(id));
  });
  const d = st.data;
  const cols = d?.columns || [];
  const dateTitle = useMemo(() => (on ? `Date (end of ${types.includes('WEEK') ? 'week' : 'period'}) ${dmy(on)}` : ''), [on, types]);

  // The report as a sheet with the same layout as the screen: the parameters on top (project, person, date, periods),
  // then the period blocks (Day / Week / Month ...) with their dates, the overall score, and the KPI rows.
  const [busy, setBusy] = useState(false);
  const downloadExcel = async () => {
    if (!d) return;
    setBusy(true);
    try {
      const SKY = '#bae3f7', SKY_DEEP = '#8fd0f3', NAVY = '#0d2a44';
      const head = (value, extra = {}) => ({ value, fontWeight: 'bold', color: NAVY, backgroundColor: SKY, align: 'center', alignVertical: 'center', ...extra });
      const proj = (d.projects || []).find((p) => String(p.id) === String(project));
      const typeName = (id) => TYPES.find(([k]) => k === id)?.[1] || id;
      const info = (k, v) => [{ value: k, fontWeight: 'bold', color: NAVY }, { value: v, columnSpan: 4 }, null, null, null];
      const lead = 5;   // KPI Code, KPI Name, UoM, Frequency, Weightage
      const rows = [
        [{ value: 'My Plan - KPI report (Plan, Actual and Achievement)', fontWeight: 'bold', fontSize: 14, color: NAVY, columnSpan: 8 }],
        info('Project', proj?.label || (d.project === 'ALL' ? 'All projects' : `TN-${d.project}`)),
        info('Employee', d.person?.name || ''),
        info('As on date', dmy(on)),
        info('Period types', cols.map((c) => typeName(c.type)).join(', ')),
        ...cols.map((c) => info(typeName(c.type), `${c.label} (${dmy(c.start)} to ${dmy(c.end)})`)),
        info('Downloaded on', new Date().toLocaleString('en-GB')),
        [],
        // block titles: Day, Week, Month ... each over its Plan / Actual / % Ach
        [head(dateTitle, { columnSpan: lead, align: 'left' }), null, null, null, null,
          ...cols.flatMap((c) => [head(`${typeName(c.type)}: ${c.label}`, { columnSpan: 3, backgroundColor: SKY_DEEP }), null, null])],
        [head('Overall score', { columnSpan: lead, align: 'right' }), null, null, null, null,
          ...cols.flatMap((c) => [head(d.overall?.[c.type] == null ? '-' : `${nf(d.overall[c.type])}%`, { columnSpan: 3 }), null, null])],
        [...['KPI Code', 'KPI Name', 'UoM', 'Frequency', 'Weightage'].map((h) => head(h)),
          ...cols.flatMap(() => ['Plan', 'Actual', '% Ach'].map((h) => head(h, { align: 'right' })))],
        ...(d.kpis || []).map((k) => [k.code, k.name, k.unit || '', k.frequency ? k.frequency[0] + k.frequency.slice(1).toLowerCase() : '',
          k.weight == null ? '' : `${nf(k.weight)}%`,
          ...cols.flatMap((c) => { const v = k.cells[c.type] || {}; return [v.plan ?? '', v.actual ?? '', v.ach == null ? '' : `${nf(v.ach)}%`]; })]),
      ];
      await exportXlsxRows(`My_Plan_${on}`, rows, 'My Plan', [14, 30, 8, 12, 12, ...cols.flatMap(() => [14, 14, 10])]);
    } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-x-4 gap-y-3 rounded-xl border border-slate-200 bg-white p-3">
        <label className="text-xs font-semibold text-slate-500">Project
          <select value={project} onChange={(e) => setProject(e.target.value)} className="mt-1 block rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-[#0d2a44]">
            {(d?.projects || [{ id: 'ALL', label: 'All projects' }]).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
        <div className="text-xs font-semibold text-slate-500">Period (up to 4)
          <div className="mt-1 flex flex-wrap gap-1.5">
            {TYPES.map(([id, label]) => (
              <label key={id} className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-sm ${types.includes(id) ? 'border-[#0d2a44] bg-[#0d2a44] text-white' : 'border-slate-300 bg-white text-slate-600'}`}>
                <input type="checkbox" className="sr-only" checked={types.includes(id)} onChange={() => toggle(id)} />{label}
              </label>
            ))}
          </div>
        </div>
        <label className="text-xs font-semibold text-slate-500">Date
          <input type="date" value={on} onChange={(e) => e.target.value && setOn(e.target.value)} className="mt-1 block rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-[#0d2a44]" />
        </label>
        {st.loading && <Loader2 className="mb-2 h-4 w-4 animate-spin text-slate-400" />}
      </div>

      {st.error && <p className="flex items-center gap-2 text-sm text-rose-700"><AlertTriangle className="h-4 w-4" />{st.error}</p>}
      {d?.note && <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">{d.note}</p>}

      {d && (
        <div className="rounded-xl border border-slate-200 bg-white">
          {/* the Excel button sits outside the scrolling area, so it stays at the corner when the table scrolls sideways */}
          <div className="tbl-export" style={{ padding: '10px 12px 10px', margin: 0 }}>
            <button type="button" onClick={downloadExcel} disabled={busy}><FileSpreadsheet size={14} aria-hidden="true" /> {busy ? 'Preparing…' : 'Excel'}</button>
          </div>
          <div className="overflow-x-auto">
          <table data-no-export="1" className="w-full min-w-[760px] border-collapse text-sm [&_th]:border [&_th]:border-white/40 [&_td]:border [&_td]:border-slate-200">
            <thead>
              <tr className="text-xs">
                <th colSpan={5} className="px-3 py-2 text-left font-bold" style={KPI_HEAD}>
                  {dateTitle}{d.person && <span className="ml-3 font-normal text-white/75">{d.project === 'ALL' ? '' : `TN-${d.project} · `}{d.person.name}</span>}
                </th>
                {cols.map((c, bi) => (
                  <th key={c.type} colSpan={3} className="px-3 py-2 text-center font-bold" style={hs(BLOCK[bi % 4].dark, '#fff')}>
                    {TYPES.find(([id]) => id === c.type)?.[1]}<span className="block text-[11px] font-normal text-white/80">{c.label} · {dmy(c.start)} – {dmy(c.end)}</span>
                  </th>
                ))}
                <th rowSpan={3} className="px-3 py-2 text-center font-bold" style={hs('#0d2a44', '#fff')} title="B2B: Better than Before - the KPI month by month">B2B</th>
              </tr>
              <tr className="text-xs">
                <th colSpan={5} className="px-3 py-1.5 text-right font-semibold" style={hs('#1e3a5f', '#fff')}>Overall score</th>
                {cols.map((c, bi) => (
                  <th key={c.type} colSpan={3} className={`px-3 py-1.5 text-center text-sm font-bold ${cls(d.overall?.[c.type])}`} style={hs(BLOCK[bi % 4].light, inkOf(d.overall?.[c.type]))}>
                    {d.overall?.[c.type] == null ? '–' : `${nf(d.overall[c.type])}%`}
                  </th>
                ))}
              </tr>
              <tr className="text-[11px] uppercase tracking-wide">
                {['KPI Code', 'KPI Name', 'UoM', 'Frequency', 'Weightage'].map((h, i) => (
                  <th key={h} className={`px-3 py-2 ${i === 4 ? 'text-right' : 'text-left'}`} style={hs('#dbe4ee', '#0d2a44')}>{h}</th>
                ))}
                {cols.map((c, bi) => ['Plan', 'Actual', '% Ach'].map((h) => <th key={`${c.type}${h}`} className="px-3 py-2 text-right" style={hs(BLOCK[bi % 4].mid, '#0f172a')}>{h}</th>))}
              </tr>
            </thead>
            <tbody>
              {(d.kpis || []).map((k) => (
                <tr key={k.code} className="border-b border-slate-100 hover:bg-slate-50/60">
                  <td className="px-3 py-2 font-mono text-xs font-semibold text-[#0d2a44]">{k.code}</td>
                  <td className="px-3 py-2 font-semibold text-[#0d2a44]">{k.name}</td>
                  <td className="px-3 py-2 text-slate-600">{k.unit || ''}</td>
                  <td className="px-3 py-2 text-slate-600">{k.frequency ? k.frequency[0] + k.frequency.slice(1).toLowerCase() : ''}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-slate-600">{k.weight == null ? '' : `${nf(k.weight)}%`}</td>
                  {cols.map((c) => {
                    const v = k.cells[c.type] || {};
                    return (
                      <React.Fragment key={c.type}>
                        <td className="border-l border-slate-100 px-3 py-2 text-right tabular-nums">{nf(v.plan, k.unit)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{nf(v.actual, k.unit)}</td>
                        <td className={`px-3 py-2 text-right tabular-nums font-bold ${cls(v.ach)}`}>{v.ach == null ? '' : `${nf(v.ach)}%`}</td>
                      </React.Fragment>
                    );
                  })}
                  <td className="px-3 py-2 text-center">
                    <button type="button" disabled={!k.target_id} onClick={() => setB2b(k.target_id)} title={k.target_id ? 'Better than Before: this KPI month by month' : 'No target row for this KPI yet'}
                            className="b2b-btn inline-flex items-center rounded bg-sky-100 px-2.5 py-1 text-[10px] font-extrabold text-[#195584] transition-colors hover:bg-[#195584] hover:text-white disabled:opacity-40">
                      B2B
                    </button>
                  </td>
                </tr>
              ))}
              {!d.kpis?.length && <tr><td colSpan={6 + cols.length * 3} className="px-3 py-8 text-center text-sm text-slate-500">No KPI figures for this selection.</td></tr>}
            </tbody>
          </table>
          </div>
        </div>
      )}
      {b2b && <MonthlyPerformanceModal targetId={b2b} onClose={() => setB2b(null)} />}
      <p className="text-[11px] text-slate-400">Each block is the period containing the chosen date. Quarter, half-year and year run to date. Day and week figures exist where the KPI has daily data (meter installation); other KPIs are monthly and stay blank there.</p>
    </div>
  );
}
