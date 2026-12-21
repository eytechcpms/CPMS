import React, { useMemo, useRef, useState } from 'react';
import {
  ResponsiveContainer, ComposedChart, Bar, Line, Area, XAxis, YAxis, CartesianGrid, Tooltip, Legend, Brush,
  PieChart, Pie, Cell, RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
} from 'recharts';
import { Download, Image as ImageIcon, Printer, Maximize2, X, Info } from 'lucide-react';
import { CHART_TYPES, PALETTE, fmt, exportSeriesCsv, exportPng, printReport } from './chartUtils';
import { SortableTable } from '../ui/sortable';
import Select from '../ui/Select';

const colorFor = (m, idx) => (m.role === 'actual' ? '#f26522' : m.role === 'target' ? '#94a3b8' : PALETTE[(idx + 1) % PALETTE.length]);

function Summary({ series }) {
  const last = series.points[series.points.length - 1];
  if (!last) return null;
  const actual = series.measures.find((m) => m.role === 'actual') || series.measures[0];
  const ach = last.ach_pct;
  if (ach == null) {
    return (
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-2xl font-black text-[#0d2a44] leading-none">{fmt(last[actual.key], actual.unit)}</span>
        <span className="text-[11px] text-slate-500">{actual.label} · {last.label}</span>
      </div>
    );
  }
  const tone = ach >= 90 ? 'text-emerald-700 bg-emerald-50' : ach >= 60 ? 'text-amber-700 bg-amber-50' : 'text-rose-700 bg-rose-50';
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <span className="text-2xl font-black text-[#0d2a44] leading-none">{ach.toFixed(1)}%</span>
      <span className="text-[11px] text-slate-500">Achievement · {last.label}</span>
      <span className={`text-[11px] font-bold px-2 py-0.5 rounded ${tone}`}>
        {ach >= 90 ? 'Green' : ach >= 60 ? 'Amber' : 'Red'}
      </span>
    </div>
  );
}

function DataTable({ series }) {
  return (
    <div className="overflow-auto h-full">
      <SortableTable rows={series.points} rowKey={(p) => p.period} className="w-full text-xs text-right" stickyHead
        headClass="bg-slate-50 text-slate-600" thClass="py-2 px-3"
        rowProps={() => ({ className: 'hover:bg-slate-50' })}
        cols={[['period', 'Period'], ...series.measures.map((m) => [m.key, m.label, 'right'])]}
        render={(p) => <>
              <td className="text-left py-1.5 px-3 font-semibold text-slate-700">{p.label}</td>
              {series.measures.map((m) => <td key={m.key} className="py-1.5 px-3">{fmt(p[m.key], m.unit)}</td>)}
        </>} />
    </div>
  );
}

function Plot({ series, type, visible }) {
  const ms = series.measures.filter((m) => visible.includes(m.key));
  if (!series.points.length) {
    return <div className="h-full flex items-center justify-center text-sm text-slate-400">No data for this selection</div>;
  }
  if (!ms.length) {
    return <div className="h-full flex items-center justify-center text-sm text-slate-400">Select at least one measure</div>;
  }
  if (type === 'table') return <DataTable series={series} />;

  if (type === 'pie' || type === 'donut') {
    const m = ms[0];
    const data = series.points.filter((p) => p[m.key] != null && p[m.key] > 0).slice(-12)
      .map((p) => ({ name: p.label, value: p[m.key] }));
    return (
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" innerRadius={type === 'donut' ? '48%' : 0}
            outerRadius="80%" paddingAngle={type === 'donut' ? 2 : 0} label={({ name }) => name}>
            {data.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
          </Pie>
          <Tooltip formatter={(v) => fmt(v, m.unit)} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
        </PieChart>
      </ResponsiveContainer>
    );
  }

  if (type === 'radar') {
    const data = series.points.slice(-12);
    return (
      <ResponsiveContainer width="100%" height="100%">
        <RadarChart data={data} outerRadius="72%">
          <PolarGrid />
          <PolarAngleAxis dataKey="label" tick={{ fontSize: 10 }} />
          <PolarRadiusAxis tick={{ fontSize: 9 }} />
          {ms.map((m, i) => (
            <Radar key={m.key} name={m.label} dataKey={m.key} stroke={colorFor(m, i)} fill={colorFor(m, i)} fillOpacity={0.2} />
          ))}
          <Tooltip formatter={(v) => fmt(v)} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
        </RadarChart>
      </ResponsiveContainer>
    );
  }

  const primaryUnit = ms[0].unit;
  const hasRight = ms.some((m) => m.unit !== primaryUnit);
  const rightUnit = hasRight ? ms.find((m) => m.unit !== primaryUnit).unit : null;
  const axis = (m) => (m.unit !== primaryUnit ? 'r' : 'l');
  const draw = (m, i) => {
    const color = colorFor(m, i);
    const common = { dataKey: m.key, name: m.label, yAxisId: axis(m), isAnimationActive: false };
    const asLine = type === 'line' || (type === 'combo' && m.chart === 'line');
    if (type === 'area') return <Area key={m.key} {...common} type="monotone" stroke={color} fill={color} fillOpacity={0.18} connectNulls />;
    if (asLine) {
      return <Line key={m.key} {...common} type="monotone" stroke={color} strokeWidth={2.2} connectNulls
        strokeDasharray={m.role === 'target' ? '5 4' : undefined} dot={series.points.length <= 40} />;
    }
    return <Bar key={m.key} {...common} fill={color} stackId={type === 'stacked' ? 's' : undefined} radius={type === 'stacked' ? 0 : [3, 3, 0, 0]} />;
  };

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={series.points} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
        <XAxis dataKey="label" tick={{ fontSize: 10 }} minTickGap={22} />
        <YAxis yAxisId="l" tick={{ fontSize: 10 }} tickFormatter={(v) => (primaryUnit === '%' ? `${v}%` : Number(v).toLocaleString())} width={52} />
        {hasRight && <YAxis yAxisId="r" orientation="right" tick={{ fontSize: 10 }} tickFormatter={(v) => (rightUnit === '%' ? `${v}%` : Number(v).toLocaleString())} width={48} />}
        <Tooltip formatter={(v, n) => [fmt(v, ms.find((m) => m.label === n)?.unit), n]} />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        {ms.map(draw)}
        {series.points.length > 24 && <Brush dataKey="label" height={18} stroke="#f26522" travellerWidth={8} />}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export default function ChartCard({ series, defaultType = 'combo' }) {
  const [type, setType] = useState(defaultType);
  const [expanded, setExpanded] = useState(false);
  const initial = useMemo(() => {
    const main = series.measures.filter((m) => m.role !== 'other').map((m) => m.key);
    return main.length ? main : series.measures.map((m) => m.key);
  }, [series.metric]); // eslint-disable-line react-hooks/exhaustive-deps
  const [visible, setVisible] = useState(initial);
  const chartRef = useRef(null);

  const toggle = (k) => setVisible((v) => (v.includes(k) ? v.filter((x) => x !== k) : [...v, k]));
  const title = series.name;
  const fileBase = `${series.kpi_code || series.metric}_${series.scope}_${series.granularity}`;

  const body = (
    <div className={`min-w-0 bg-white rounded-xl border border-slate-200 shadow-xs flex flex-col ${expanded ? 'w-full h-full' : ''}`}>
      <div className="p-4 pb-2 flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <h4 className="min-w-0 max-w-full font-bold text-sm text-[#0d2a44] truncate" title={series.name}>{series.name}</h4>
            <span className="text-[10px] font-bold text-indigo-700 bg-indigo-50 px-1.5 py-0.5 rounded">
              {series.scope === 'ALL' ? 'Project' : series.scope}
            </span>
            <span className="text-[10px] font-bold text-slate-600 bg-slate-100 px-1.5 py-0.5 rounded capitalize">{series.granularity}</span>
          </div>
          <Summary series={series} />
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button title="Download CSV" onClick={() => exportSeriesCsv(series)} className="p-1.5 rounded hover:bg-slate-100 text-slate-500"><Download className="w-4 h-4" /></button>
          <button title="Download PNG" onClick={() => exportPng(chartRef.current, title, `${fileBase}.png`)} disabled={type === 'table'} className="p-1.5 rounded hover:bg-slate-100 text-slate-500 disabled:opacity-30"><ImageIcon className="w-4 h-4" /></button>
          <button title="Print / save as PDF" onClick={() => printReport(chartRef.current, series)} className="p-1.5 rounded hover:bg-slate-100 text-slate-500"><Printer className="w-4 h-4" /></button>
          <button title={expanded ? 'Close' : 'Expand'} onClick={() => setExpanded((e) => !e)} className="p-1.5 rounded hover:bg-slate-100 text-slate-500">
            {expanded ? <X className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
        </div>
      </div>

      <div className="px-4 pb-2 flex flex-wrap items-center gap-2">
        <Select value={type} onChange={(e) => setType(e.target.value)}
          className="text-xs font-semibold border border-slate-200 rounded-md px-2 py-1 bg-white text-slate-700 focus:outline-none focus:ring-1 focus:ring-[#f26522]">
          {CHART_TYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
        </Select>
        {series.measures.map((m, i) => {
          const on = visible.includes(m.key);
          return (
            <button key={m.key} onClick={() => toggle(m.key)}
              className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border transition ${on ? 'text-white border-transparent' : 'text-slate-500 border-slate-200 bg-white hover:bg-slate-50'}`}
              style={on ? { backgroundColor: colorFor(m, i) } : undefined}>
              {m.label}
            </button>
          );
        })}
      </div>

      {series.note && (
        <div className="mx-4 mb-2 flex items-start gap-1.5 text-[11px] text-amber-700 bg-amber-50 border border-amber-100 rounded px-2 py-1">
          <Info className="w-3.5 h-3.5 mt-px shrink-0" /><span className="min-w-0 [overflow-wrap:anywhere]">{series.note}</span>
        </div>
      )}

      <div ref={chartRef} className={`px-2 pb-3 ${expanded ? 'flex-1 min-h-0' : 'h-[270px]'}`}>
        <Plot series={series} type={type} visible={visible} />
      </div>
    </div>
  );

  if (!expanded) return body;
  return (
    <>
      <div className="h-[340px] rounded-xl border border-dashed border-slate-200 bg-slate-50" />
      <div className="fixed inset-0 z-50 bg-slate-900/50 p-4 sm:p-8 flex" onClick={() => setExpanded(false)}>
        <div className="w-full h-full" onClick={(e) => e.stopPropagation()}>{body}</div>
      </div>
    </>
  );
}
