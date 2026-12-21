import React, { useEffect, useState } from 'react';
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip, Legend } from 'recharts';
import { Mail, Phone, ChevronDown, ChevronUp, TrendingUp, TrendingDown, Users, UserCheck, Share2 } from 'lucide-react';
import { api } from '../../services/api';
import { desigCode } from '../../lib/designation';
import { SortableTable } from '../ui/sortable';
import Select from '../ui/Select';

const PIE_COLORS = ['#f26522', '#195584', '#10b981', '#8b5cf6', '#f59e0b', '#0ea5e9', '#ec4899', '#64748b'];

const BAND = {
  on_track: { color: '#10b981', bg: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  watch: { color: '#f59e0b', bg: 'bg-amber-50 text-amber-700 border-amber-200' },
  critical: { color: '#ef4444', bg: 'bg-rose-50 text-rose-700 border-rose-200' },
  no_data: { color: '#94a3b8', bg: 'bg-slate-50 text-slate-600 border-slate-200' },
};

const fmt = (v, d = 1) => (v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));

function Delta({ value }) {
  if (value == null) return <span className="text-xs text-slate-400">no prior month</span>;
  const up = value >= 0;
  const Icon = up ? TrendingUp : TrendingDown;
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-semibold ${up ? 'text-emerald-600' : 'text-rose-600'}`}>
      <Icon className="w-3.5 h-3.5" />
      {up ? '+' : ''}{value} pts vs prev. month
    </span>
  );
}

const withUnit = (v, unit) => (v == null ? '—' : unit === '%' ? `${fmt(v, 2)}%` : fmt(v, 2));

function KpiRows({ kpis }) {
  return (
    <div className="overflow-x-auto">
      <SortableTable rows={kpis} rowKey={(k) => k.kpi_code} className="w-full text-xs"
        headClass="text-left text-slate-500 border-b border-slate-200" thClass="py-1.5 pr-3" bodyClass=""
        accessors={{ achievement_pct: (k) => k.achievement_pct, period: (k) => k.period }}
        rowProps={() => ({ className: 'border-b border-slate-100' })}
        cols={[['kpi_name', 'KPI'], ['target', 'Plan', 'right'], ['actual', 'Actual', 'right'], ['achievement_pct', 'Achievement', 'right'], ['period', 'Period']]}
        render={(k) => {
          const pct = k.achievement_pct;
          const b = pct == null ? BAND.no_data : pct >= 90 ? BAND.on_track : pct >= 60 ? BAND.watch : BAND.critical;
          return <>
                <td className="py-1.5 pr-3 text-slate-700"><span className="font-semibold">{k.kpi_name}</span></td>
                <td className="py-1.5 pr-3 text-right text-slate-600 tabular-nums">{withUnit(k.target, k.unit)}</td>
                <td className="py-1.5 pr-3 text-right text-slate-800 font-semibold tabular-nums">{withUnit(k.actual, k.unit)}</td>
                <td className="py-1.5 pr-3 text-right font-semibold" style={{ color: b.color }}>
                  {pct == null ? 'info only' : `${fmt(pct)}%`}
                </td>
                <td className="py-1.5 text-slate-500">{k.period_label}{k.stale ? ' (latest available)' : ''}</td>
          </>;
        }} />
    </div>
  );
}

function ContactButtons({ person }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {person.phone ? (
        <a href={`tel:${person.phone}`} className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-md border border-slate-300 hover:bg-slate-50">
          <Phone className="w-3.5 h-3.5" /> Call
        </a>
      ) : null}
      {person.email ? (
        <a
          href={`mailto:${person.email}?subject=${encodeURIComponent(`KPI review – ${person.name}`)}`}
          className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-md border border-slate-300 hover:bg-slate-50"
        >
          <Mail className="w-3.5 h-3.5" /> Email
        </a>
      ) : null}
      {!person.phone && !person.email && <span className="text-xs text-slate-400">No contact on file</span>}
    </div>
  );
}

export default function IndividualScorecard({ id = 'individual-scorecard' }) {
  const [month, setMonth] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState({});

  useEffect(() => {
    let live = true;
    setError('');
    api.getScorecard(month || undefined)
      .then((d) => { if (live) { setData(d); if (!month && d.month) setMonth(d.month); } })
      .catch((e) => live && setError(e.message || 'Failed to load scorecard'));
    return () => { live = false; };
  }, [month]);

  if (error) return <div id={id} className="bg-white rounded-xl border border-rose-200 p-4 text-sm text-rose-600">{error}</div>;
  if (!data) return <div id={id} className="bg-white rounded-xl border border-slate-200 p-4 text-sm text-slate-500">Loading individual scorecard…</div>;

  const { me, team } = data;
  const mb = BAND[me?.band] || BAND.no_data;
  // Pie: one slice per scored team member, sized by score.
  const chart = team
    .filter((t) => t.score != null)
    .map((t, i) => ({ name: t.name, score: t.score, band: t.band, fill: PIE_COLORS[i % PIE_COLORS.length] }));
  const teamAvg = chart.length ? Math.round((chart.reduce((s, c) => s + c.score, 0) / chart.length) * 10) / 10 : null;
  const SliceLabel = ({ cx, x, y, name, value }) => (
    <g>
      <text x={x} y={y - 7} textAnchor={x > cx ? 'start' : 'end'} fontSize={12} fontWeight={600} fill="#0d2a44">{name}</text>
      <text x={x} y={y + 9} textAnchor={x > cx ? 'start' : 'end'} fontSize={12} fontWeight={700}
            fill={(BAND[chart.find((c) => c.name === name)?.band] || BAND.no_data).color}>{value}</text>
    </g>
  );

  return (
    <div id={id} className="bg-white rounded-xl shadow-xs border border-slate-200 p-5 sm:p-6 space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-bold text-base text-[#0d2a44] flex items-center gap-2">
            <UserCheck className="w-4 h-4 text-[#f26522]" /> Individual KPI Scorecard
          </h3>
          <p className="text-xs text-slate-500">Ranked by score — lowest first, so you know whom to connect with directly.</p>
        </div>
        <Select
          value={month}
          onChange={(e) => setMonth(e.target.value)}
          className="text-sm border border-slate-300 rounded-md px-2.5 py-1.5 bg-white"
          aria-label="Scorecard month"
        >
          {data.months.map((m) => <option key={m.month} value={m.month}>{m.label}</option>)}
        </Select>
      </div>

      {me && (
        <div className={`rounded-lg border p-4 ${mb.bg}`}>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <div className="text-xs font-semibold opacity-80">My Score · {data.month_label}</div>
              <div className="flex items-end gap-3 mt-1">
                <span className="text-4xl font-bold">{me.score == null ? '—' : me.score}</span>
                <span className="text-sm font-semibold pb-1">{me.band_label}</span>
              </div>
              <div className="mt-1"><Delta value={me.delta} /></div>
            </div>
            <button
              type="button"
              onClick={() => setOpen((o) => ({ ...o, [me.employee_id]: !o[me.employee_id] }))}
              className="text-xs font-semibold underline self-start sm:self-center"
            >
              {open[me.employee_id] ? 'Hide' : 'Show'} My KPI Breakdown ({me.scored_kpis} Scored)
            </button>
          </div>
          {open[me.employee_id] && <div className="mt-3 bg-white rounded-md p-3 text-slate-700"><KpiRows kpis={me.kpis} /></div>}
        </div>
      )}

      {data.shared?.length > 0 && (
        <div className="rounded-lg border border-violet-200 bg-violet-50/40 p-4">
          <div className="text-sm font-semibold text-[#0d2a44] flex flex-wrap items-center gap-2 mb-2">
            <Share2 className="w-4 h-4 text-violet-600" /> Shared with Me
            <span className="text-[11px] font-normal text-slate-500">— visible by your manager's grant, not part of your score</span>
          </div>
          <div className="bg-white rounded-md p-3 text-slate-700"><KpiRows kpis={data.shared} /></div>
          <p className="text-[11px] text-slate-500 mt-2 [overflow-wrap:anywhere]">
            {data.shared.map((s) => `${s.kpi_code}: ${s.owner_name ? `data of ${s.owner_name}` : 'no data yet'} · shared by ${s.shared_by}`).join('  ·  ')}
          </p>
        </div>
      )}

      {team.length > 0 && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
          <div className="rounded-lg border border-slate-200 p-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#0d2a44] mb-1">
              <Users className="w-4 h-4 text-[#f26522]" /> Team Scores
            </div>
            {chart.length > 0 ? (
              <div className="relative h-[360px]">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart margin={{ top: 10, right: 20, bottom: 0, left: 20 }}>
                    <Pie data={chart} dataKey="score" nameKey="name" cx="50%" cy="46%" innerRadius="45%" outerRadius="70%"
                         paddingAngle={2} stroke="#fff" strokeWidth={2} label={SliceLabel} labelLine={{ stroke: '#cbd5e1' }}>
                      {chart.map((c) => <Cell key={c.name} fill={c.fill} />)}
                    </Pie>
                    <Tooltip formatter={(v, n) => [v, n]} />
                    <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="absolute left-1/2 top-[46%] -translate-x-1/2 -translate-y-1/2 text-center pointer-events-none">
                  <div className="text-2xl font-bold text-[#0d2a44]">{teamAvg ?? '—'}</div>
                  <div className="text-[11px] text-slate-500">Team Avg</div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-400 py-6">No scored team members for this month.</p>
            )}
          </div>

          <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
            {team.map((p) => {
              const b = BAND[p.band] || BAND.no_data;
              return (
                <div key={p.employee_id} className="p-3 sm:p-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="w-7 h-7 shrink-0 rounded-full bg-slate-100 text-slate-600 text-xs font-bold flex items-center justify-center">{p.priority}</div>
                      <div className="min-w-0">
                        <div className="text-sm font-semibold text-slate-800 truncate" title={p.name}>{p.name}</div>
                        <div className="text-xs text-slate-500 truncate">{desigCode(p.employee_type)} · {p.section || p.employee_code}</div>
                        <Delta value={p.delta} />
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                      <span className="text-xl font-bold" style={{ color: b.color }}>{p.score == null ? '—' : p.score}</span>
                      <span className={`text-xs px-2 py-0.5 rounded-full border font-semibold whitespace-nowrap ${b.bg}`}>{p.action}</span>
                      <ContactButtons person={p} />
                      <button
                        type="button"
                        aria-label="Toggle KPI breakdown"
                        onClick={() => setOpen((o) => ({ ...o, [p.employee_id]: !o[p.employee_id] }))}
                        className="p-1 rounded hover:bg-slate-100"
                      >
                        {open[p.employee_id] ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                  {open[p.employee_id] && <div className="mt-3"><KpiRows kpis={p.kpis} /></div>}
                </div>
              );
            })}
          </div>
        </div>
      )}

      <p className="text-[11px] text-slate-500">{data.method} Bands: ≥90 green, 60–90 amber, &lt;60 red.</p>
    </div>
  );
}
