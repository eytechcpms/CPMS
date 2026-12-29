import React, { useEffect, useMemo, useState } from 'react';
import {
  ResponsiveContainer, ComposedChart, Line, Area, Bar, XAxis, YAxis, Tooltip, CartesianGrid, LabelList,
} from 'recharts';
import { X, TrendingUp, TrendingDown } from 'lucide-react';
import { api } from '../../services/api';
import { DataTable, Column, naturalSort } from './DataTable';
import Portal from '../common/Portal';

const fmt = (v) => (v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 }));
const compactFmt = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
const compact = (v) => (v == null ? '' : Math.abs(v) >= 10000 ? compactFmt.format(v) : Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 }));
const tone = (p) => (p == null ? 'text-slate-400' : p >= 90 ? 'text-emerald-600' : p >= 60 ? 'text-amber-500' : 'text-rose-600');

// Series colours (legend cards use the same swatches).
const C = {
  forecast: '#bae6fd', actual: '#cbd5e1', actualEdge: '#94a3b8', ma: '#eab308', best: '#f97316', plan: '#ec4899', ye: '#3730a3',
};

const MODES = [
  ['week', 'Week wise', 'Weekly'],
  ['month', 'Month wise', 'Monthly'],
  ['quarter', 'Quarter wise', 'Quarterly'],
];

// Counts add up across a period; rates and ratios are averaged.
const isAdditive = (unit) => !/%|per|ratio|avg/i.test(unit || '');
const sum = (a) => a.reduce((x, y) => x + y, 0);
const avg = (a) => (a.length ? sum(a) / a.length : null);

const attain = (polarity, base, actual) => {
  if (base == null || base === 0 || actual == null) return null;
  return polarity === 'NEGATIVE' ? (actual ? (base / actual) * 100 : 100) : (actual / base) * 100;
};

/** FY quarters (Q1 Apr–Jun …): counts summed, rates averaged. A quarter with actuals compares like with like
 *  (plan / target of the months that have an actual); a quarter with none is a forecast slot. */
function quarters(months, polarity, unit) {
  const groups = [];
  months.forEach((m) => {
    const key = `${m.fy} ${m.quarter}`;
    let g = groups[groups.length - 1];
    if (!g || g.key !== key) { g = { key, fy: m.fy, quarter: m.quarter, items: [] }; groups.push(g); }
    g.items.push(m);
  });
  const add = isAdditive(unit);
  return groups.map((g) => {
    const done = g.items.filter((m) => m.actual != null);
    const basis = done.length ? done : g.items;
    const agg = (k) => {
      const vals = basis.map((m) => m[k]).filter((v) => v != null);
      return vals.length ? (add ? sum(vals) : avg(vals)) : null;
    };
    const target = agg('target');
    const plan = agg('plan');
    const actual = done.length ? agg('actual') : null;
    const at = attain(polarity, plan ?? target, actual);
    const fyShort = g.fy.replace(/^FY (\d{2})?(\d{2})-(\d{2})$/, "FY$2-$3");
    return {
      key: g.key, month: `${g.quarter} ${fyShort}`, label: `${g.quarter} ${g.fy}`, fy: g.fy,
      forecast: !done.length, target, plan, actual,
      attainment: at == null ? null : Math.round(at * 10) / 10,
      attainment_basis: at == null ? null : plan != null ? 'plan' : 'target',
    };
  });
}

/** FY figures for the cards, always from the months: YTD, the monthly forecast and the year-end estimate. */
function fyStats(data) {
  const add = isAdditive(data.unit);
  const inFy = data.months.filter((m) => m.key >= data.fy_start && !m.forecast);
  const ytdVals = inFy.map((m) => m.actual).filter((v) => v != null);
  const all = data.months.filter((m) => m.actual != null);
  const lastKey = all.length ? all[all.length - 1].key : null;
  const monthlyForecast = avg(all.slice(-3).map((m) => m.actual));
  const [fy] = data.fy_start.split('-').map(Number);
  const fyEnd = (fy + 1) * 12 + 3; // March of the next year, as year*12 + month
  const lastIdx = lastKey ? Number(lastKey.slice(0, 4)) * 12 + Number(lastKey.slice(5, 7)) : null;
  const remaining = lastIdx == null ? 0 : Math.max(0, fyEnd - lastIdx);
  const ytd = ytdVals.length ? (add ? sum(ytdVals) : avg(ytdVals)) : null;
  let yearEnd = null;
  if (ytd != null && monthlyForecast != null) {
    yearEnd = add ? ytd + monthlyForecast * remaining
      : (sum(ytdVals) + monthlyForecast * remaining) / (ytdVals.length + remaining);
  }
  return { ytd, ytdCount: ytdVals.length, monthlyForecast, remaining, yearEnd };
}

function buildChart(rows, data, mode, fy) {
  const polarity = data.polarity;
  const add = isAdditive(data.unit);
  const better = (a, b) => (polarity === 'NEGATIVE' ? a < b : a > b);
  const hasPlan = rows.some((r) => r.plan != null);
  const withActual = rows.map((r, i) => ({ ...r, i })).filter((r) => r.actual != null && !r.forecast);
  const actuals = withActual.map((r) => r.actual);
  const best = actuals.length ? actuals.reduce((x, y) => (better(y, x) ? y : x)) : null;
  const last = withActual[withActual.length - 1];
  const forecast = avg(actuals.slice(-3));
  const inFy = (r) => (mode === 'quarter' ? r.fy === data.fy_label : mode === 'week' ? r.key >= `${data.fy_start}-01` : r.key >= data.fy_start);

  const running = [];
  const chartRows = rows.map((r, i) => {
    const upto = rows.slice(0, i + 1).filter((x) => x.actual != null && !x.forecast).map((x) => x.actual).slice(-3);
    const isActual = r.actual != null && !r.forecast;
    if (isActual && inFy(r)) running.push(r.actual);
    const after = last != null && i > last.i;
    let ye = null;
    if (!add) {
      if (isActual && inFy(r) && running.length) ye = avg(running);
      else if (after && fy.yearEnd != null) ye = fy.yearEnd;
    }
    return {
      label: r.month,
      full: r.label,
      actual: isActual ? r.actual : null,
      // Plan for every period: the uploaded plan, else that period's target (marked T on the chart)
      aop: r.plan != null ? r.plan : r.target,
      aopIsPlan: r.plan != null,
      target: r.target,
      plan: r.plan,
      ma: isActual && upto.length ? avg(upto) : null,
      best,
      forecast: after ? forecast : null,
      ye,
      attainment: r.attainment,
      basis: r.attainment_basis,
    };
  });

  const prev = withActual.length > 1 ? withActual[withActual.length - 2].actual : null;
  const improved = last && prev != null ? better(last.actual, prev) || last.actual === prev : null;
  const movingAvg = chartRows.filter((d) => d.ma != null).slice(-1)[0]?.ma ?? null;

  // AOP card: counts = plan (or target) of the FY periods with an actual, summed; rates = the latest period's value.
  const aopKey = hasPlan ? 'plan' : 'target';
  let aop = null;
  let aopLabel;
  if (add) {
    const vals = rows.filter((r) => inFy(r) && r.actual != null && !r.forecast && r[aopKey] != null).map((r) => r[aopKey]);
    aop = vals.length ? sum(vals) : null;
    aopLabel = `AOP ${hasPlan ? 'plan' : 'target'} Year`;
  } else {
    const upto = last ? rows.slice(0, last.i + 1) : rows;
    const lastAop = upto.filter((r) => r[aopKey] != null).slice(-1)[0];
    aop = lastAop ? lastAop[aopKey] : null;
    aopLabel = `AOP ${hasPlan ? 'plan' : 'target'}${lastAop ? ` (${lastAop.month})` : ''}`;
  }

  return {
    data: chartRows, best, forecast, improved,
    movingAvg, hasPlan, aop, aopLabel, lastIndex: rows.length - 1,
  };
}

function Card({ label, value, swatch, hint }) {
  return (
    <div className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-1.5" title={hint || label}>
      <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase text-slate-500 min-w-0">
        <span className="inline-block shrink-0 w-3.5 h-2 rounded-sm" style={{ background: swatch }} />
        <span className="truncate">{label}</span>
      </div>
      <div className="text-base font-bold text-[#0d2a44] leading-tight truncate">{fmt(value == null ? null : Math.round(value * 100) / 100)}</div>
    </div>
  );
}

function useChartHeight() {
  const calc = () => Math.max(200, Math.min(380, Math.round(window.innerHeight * 0.96 - 430)));
  const [h, setH] = useState(calc);
  useEffect(() => {
    const on = () => setH(calc());
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, []);
  return h;
}

const TOP_Y = 30; // row of boxed actual values across the top of the plot

function Box({ x, y, text, stroke, fill = '#fff', color = '#334155' }) {
  const w = Math.max(26, text.length * 6 + 8);
  return (
    <g>
      <rect x={x - w / 2} y={y} width={w} height={16} rx={3} fill={fill} stroke={stroke} strokeWidth={1} />
      <text x={x} y={y + 11.5} textAnchor="middle" fontSize={10} fontWeight={600} fill={color}>{text}</text>
    </g>
  );
}

function ChartTooltip({ active, payload, unit, aopName, isRate }) {
  if (!active || !payload || !payload.length) return null;
  const d = payload[0].payload;
  const lines = [
    ['Actual', d.actual, C.actualEdge],
    ['Plan (uploaded)', d.plan, C.forecast],
    ['Target', d.target, '#64748b'],
    ['Moving avg (3)', d.ma, C.ma],
    ['Best ever', d.best, C.best],
    ...(isRate ? [['Year-end est.', d.ye, C.ye]] : []),
  ];
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="font-bold text-[#0d2a44] mb-1">{d.full || d.label}</div>
      {lines.map(([name, v, c]) => (
        <div key={name} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-slate-600">
            <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ background: c }} />{name}
          </span>
          <span className="font-semibold text-[#0d2a44]">{fmt(v == null ? null : Math.round(v * 100) / 100)}</span>
        </div>
      ))}
      {d.attainment != null && (
        <div className="mt-1 pt-1 border-t border-slate-100 text-slate-600">Achievement <b className={tone(d.attainment)}>{Math.round(d.attainment)}%</b> <span className="text-slate-400">(vs {d.basis})</span></div>
      )}
    </div>
  );
}

export default function MonthlyPerformanceModal({ targetId, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [mode, setMode] = useState('month');
  const chartH = useChartHeight();

  useEffect(() => {
    let live = true;
    setData(null);
    setError('');
    api.getKpiMonthly(targetId)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e.message || 'Failed to load'));
    return () => { live = false; };
  }, [targetId]);

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const rows = useMemo(() => {
    if (!data) return [];
    if (mode === 'week') return data.weeks || [];
    if (mode === 'quarter') return quarters(data.months, data.polarity, data.unit);
    return data.months;
  }, [data, mode]);
  const fy = useMemo(() => (data ? fyStats(data) : null), [data]);
  const chart = useMemo(() => (data ? buildChart(rows, data, mode, fy) : null), [data, rows, mode, fy]);
  const modeLabel = MODES.find((m) => m[0] === mode);
  const add = data ? isAdditive(data.unit) : true;
  const aopName = chart ? `AOP ${chart.hasPlan ? 'plan' : 'target'}` : 'AOP plan';

  return (
    <Portal>
    <div className="fixed inset-0 z-[70] bg-slate-900/40 flex items-center justify-center p-3" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full overflow-y-auto p-4" style={{ maxWidth: 1180, maxHeight: '96vh' }} onClick={(e) => e.stopPropagation()}>
        <div className="flex flex-wrap sm:flex-nowrap items-start justify-between gap-x-4 gap-y-2 mb-2">
          <div className="min-w-0">
            <div className="text-[11px] font-bold text-slate-500">B2B · Better Than Before{data ? ` · ${data.employee_name}` : ''}</div>
            <h3 className="text-xl font-bold text-[#0d2a44] leading-tight [overflow-wrap:anywhere]">{data ? data.kpi_name : 'Loading…'}</h3>
            {data && (
              <p className="text-xs text-slate-500">
                {data.kra ? `KRA: ${data.kra} · ` : ''}{data.polarity === 'NEGATIVE' ? 'lower is better' : 'higher is better'}
              </p>
            )}
          </div>
          <div className="flex items-center gap-3 ml-auto">
            {chart && chart.improved != null && (
              <span className={`inline-flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-lg ${
                chart.improved ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'
              }`}>
                {chart.improved ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
                {chart.improved ? 'Better Than Before' : 'Below Before'}
              </span>
            )}
            <button type="button" onClick={onClose} aria-label="Close" className="p-2 rounded-lg bg-slate-100 hover:bg-slate-200">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {error && <div className="text-sm text-rose-600">{error}</div>}

        {data && chart && (
          <>
            <div className="flex flex-wrap gap-2 mb-2">
              {MODES.map(([key, label]) => {
                const disabled = key === 'week' && !data.weeks;
                return (
                  <button
                    key={key}
                    type="button"
                    disabled={disabled}
                    title={disabled ? (data.weeks_note || 'Weekly figures exist only for meter installation') : undefined}
                    onClick={() => setMode(key)}
                    className={`px-4 py-1 rounded-full text-sm font-semibold transition-colors ${
                      mode === key ? 'bg-[#1e2a5e] text-white'
                        : disabled ? 'bg-slate-50 text-slate-300 cursor-not-allowed'
                          : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>

            <div className="rounded-t-lg bg-[#1e4e8c] px-4 py-1.5 text-sm font-bold text-white [overflow-wrap:anywhere]">
              {data.kpi_code} | {data.kpi_name} | {data.unit} | {modeLabel[2]}
            </div>

            <div className="border border-t-0 border-slate-200 rounded-b-lg p-2">
              <div className="relative" style={{ height: chartH }}>
                <div className="absolute left-0 right-0 top-1 z-10 flex justify-center pointer-events-none">
                  <span className="max-w-[90%] bg-yellow-300 text-[#0d2a44] text-xs font-bold px-3 py-0.5 rounded [overflow-wrap:anywhere] text-center">
                    {data.kpi_name} | {data.employee_name}
                  </span>
                </div>
                {rows.length === 0 ? (
                  <div className="h-full flex items-center justify-center text-sm text-slate-400">No figures for this view</div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={chart.data} margin={{ top: 52, right: 56, left: 4, bottom: 4 }}>
                      <CartesianGrid stroke="#eef2f7" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} />
                      <YAxis tick={{ fontSize: 11 }} width={60} tickFormatter={compact}
                             domain={add ? [0, 'auto'] : ['auto', 'auto']}
                             label={{ value: data.unit, angle: -90, position: 'insideLeft', fontSize: 11, fill: '#64748b' }} />
                      <Tooltip content={<ChartTooltip unit={data.unit} aopName={aopName} isRate={!add} />} />
                      <Area dataKey="aop" name="Plan" stroke="#38bdf8" strokeDasharray="6 4" strokeWidth={2} fill={C.forecast} fillOpacity={0.8}
                            dot={{ r: 3, fill: '#0ea5e9' }} connectNulls isAnimationActive={false}>
                        <LabelList dataKey="aop" content={({ x, y, value, index }) => {
                          if (value == null || x == null) return null;
                          const isPlan = chart.data[index]?.aopIsPlan;
                          return <Box x={x} y={y - 22} text={`${isPlan ? 'P' : 'T'} ${compact(value)}`} stroke="#38bdf8"
                                      fill={isPlan ? '#e0f2fe' : '#ffffff'} color="#0369a1" />;
                        }} />
                      </Area>
                      <Area dataKey="actual" name="Actual" stroke={C.actualEdge} strokeWidth={1} fill={C.actual} fillOpacity={0.75}
                            isAnimationActive={false}>
                        <LabelList dataKey="actual" content={({ x, value }) => (value == null || x == null ? null
                          : <Box x={x} y={TOP_Y} text={compact(value)} stroke={C.actualEdge} />)} />
                      </Area>
                      <Line dataKey="best" name="Best ever" stroke={C.best} strokeWidth={2} dot={false} isAnimationActive={false}>
                        <LabelList dataKey="best" content={({ x, y, value, index }) => (value == null || index !== chart.lastIndex ? null
                          : <Box x={x + 28} y={y - 8} text={compact(value)} stroke={C.best} fill="#fff7ed" color="#c2410c" />)} />
                      </Line>
                      <Line dataKey="ma" name="Moving avg" stroke={C.ma} strokeWidth={2.5} dot={false} connectNulls isAnimationActive={false} />
                      {!add && (
                        <Line dataKey="ye" name="Year-end est." stroke={C.ye} strokeDasharray="4 3" strokeWidth={2} dot={false}
                              connectNulls isAnimationActive={false} />
                      )}
                    </ComposedChart>
                  </ResponsiveContainer>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 mt-2">
                <Card label={`${data.kpi_name} Year`} value={fy.ytd} swatch={C.actualEdge}
                      hint={`${data.fy_label} to date: ${add ? 'sum' : 'average'} of ${fy.ytdCount} month(s)`} />
                <Card label="Moving avg" value={chart.movingAvg} swatch={C.ma} hint="Average of the last 3 periods" />
                <Card label="Best ever" value={chart.best} swatch={C.best} hint="Best period in this view" />
                <Card label={chart.aopLabel} value={chart.aop} swatch={C.forecast}
                      hint={chart.hasPlan ? 'My plan (as on My KPIs)' : 'No plan set: the target is shown'} />
                <Card label="Year-end est." value={fy.yearEnd} swatch={C.ye}
                      hint={add ? `Year + average of the last 3 months × ${fy.remaining} remaining month(s) of ${data.fy_label}`
                        : `Projected ${data.fy_label} average with the average of the last 3 months for ${fy.remaining} remaining month(s)`} />
              </div>
            </div>

            <div className="mt-2">
              <div className="text-[10px] font-bold text-slate-500 mb-1">
                {modeLabel[1]} Performance
              </div>
              <div className="rounded-lg border border-slate-200 overflow-x-auto">
                {/* One row per metric, one column per period; each period column sorts the metrics by that period's value. */}
                <DataTable value={[{ id: 'Target', key: 'target' }, { id: 'Plan', key: 'plan' }, { id: 'Actual', key: 'actual' }, { id: 'Achievement', key: 'attainment' }]}
                           dataKey="id" pageSize={0} className="text-xs">
                  <Column header="Metric" sortable field="id" headerClassName="px-3" bodyClassName="py-1 px-3 text-left font-bold text-[#0d2a44]" />
                  {rows.map((m) => (
                    <Column key={m.key} header={m.month} sortable sortField={`m_${m.key}`} alignHeader="center"
                            sortFunction={(e) => naturalSort({ data: e.data, field: (r) => m[r.key], order: e.order })}
                            headerClassName="px-2 text-center normal-case whitespace-nowrap"
                            bodyClassName={(r) => `py-1 px-2 text-center whitespace-nowrap ${r.key === 'attainment' ? `font-bold ${tone(m.attainment)}` : ''}`}
                            body={(r) => (r.key === 'attainment'
                              ? (m.attainment == null ? '—' : <span title={`vs ${m.attainment_basis}`}>{Math.round(m.attainment)}%{m.attainment_basis === 'target' ? '*' : ''}</span>)
                              : fmt(m[r.key]))} />
                  ))}
                </DataTable>
              </div>
            </div>
            <p className="mt-1.5 text-[10px] leading-tight text-slate-500">
              Figures are the same as My KPIs: target set for the person, My plan, and the calculated actual. Achievement follows the GPS method
              ({data.polarity === 'NEGATIVE' ? 'plan ÷ actual' : 'actual ÷ plan'}) against the plan where one exists, else against the target (marked *);
              green 90% and above, amber 60–90%, red below 60%. Financial year April–March; quarters add up counts and average rates.
              {mode === 'week' ? ' Weekly actuals come from daily installations; weekly plan and target spread the month over its working days.' : ''}
            </p>
          </>
        )}
      </div>
    </div>
    </Portal>
  );
}

