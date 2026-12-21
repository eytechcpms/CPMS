import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MapPin, Phone, Mail, Users, BarChart3, ChevronUp, ChevronRight, ChevronDown, Loader2, AlertTriangle, RotateCcw,
  TrendingUp, TrendingDown, Search, X,
} from 'lucide-react';
import { api } from '../../services/api';
import Select from '../ui/Select';
import TeamOrgChart from './TeamOrgChart';
import { desigCode } from '../../lib/designation';

/**
 * My team › Team tree, as card rows. Each level of the reporting line is a row of cards:
 *  - clicking a card calls /team-tree/{id}/children and opens their team as a new row of cards below;
 *  - "KPIs" on a card calls /team-tree/{id}/kpis and shows that person's scores under the row.
 * Rows above stay open; choosing another card in a row replaces only the rows below it.
 */
const ROLE_TONE = {
  EH: 'bg-violet-100 text-violet-800', CPM: 'bg-indigo-100 text-indigo-800', CI: 'bg-sky-100 text-sky-800',
  DI: 'bg-teal-100 text-teal-800', SDI: 'bg-emerald-100 text-emerald-800',
};
const ROLE_BAR = { EH: 'from-violet-500 to-indigo-500', CPM: 'from-indigo-500 to-sky-500', CI: 'from-sky-500 to-cyan-500', DI: 'from-teal-500 to-emerald-500', SDI: 'from-emerald-500 to-lime-500' };
const BAND = {
  on_track: { cls: 'bg-emerald-100 text-emerald-800 border-emerald-200', bar: 'bg-emerald-500' },
  watch: { cls: 'bg-amber-100 text-amber-800 border-amber-200', bar: 'bg-amber-500' },
  critical: { cls: 'bg-rose-100 text-rose-800 border-rose-200', bar: 'bg-rose-500' },
  no_data: { cls: 'bg-slate-100 text-slate-600 border-slate-200', bar: 'bg-slate-300' },
};
const pctBand = (v) => (v == null ? 'no_data' : v >= 90 ? 'on_track' : v >= 60 ? 'watch' : 'critical');
const nf = (v, d = 2) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }));
const initials = (n) => (n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
const plural = { Project: 'projects', Circle: 'circles', Division: 'divisions', 'Sub-division': 'sub-divisions' };

/** One short line for where a person works; the full list goes in the tooltip. */
function placeOf(p) {
  const a = p.areas || [];
  if (!a.length) return { text: p.location || '—', full: p.location || '' };
  const full = a.map((x) => `${x.level} ${x.name}`).join('\n');
  if (a.length === 1) return { text: `${a[0].level} ${a[0].name}`, full };
  const levels = [...new Set(a.map((x) => x.level))];
  const text = levels.length === 1
    ? `${a.length} ${plural[levels[0]] || `${levels[0]}s`} · ${a[0].name}…`
    : `${a[0].level} ${a[0].name} +${a.length - 1} more`;
  return { text, full };
}

export default function TeamTree() {
  const [error, setError] = useState(null);
  const [months, setMonths] = useState([]);
  const [month, setMonth] = useState('');
  const [scope, setScope] = useState(null);
  // rows[i] = { parent: person | null, nodes: [...], loading }, path[i] = id chosen in row i
  const [rows, setRows] = useState(null);
  const [path, setPath] = useState([]);
  const [kids, setKids] = useState({}); // id -> nodes (cache)
  const [kpiRow, setKpiRow] = useState({}); // row index -> person id whose KPIs are open
  const [kpi, setKpi] = useState({}); // `${id}|${month}` -> { loading, data, error }
  const [mode, setMode] = useState('chart');   // chart = organisation chart (default), cards = rows of cards

  const loadRoot = useCallback(() => {
    setError(null); setRows(null); setPath([]); setKpiRow({});
    Promise.all([api.req('GET', '/team-tree/root'), api.req('GET', '/team-tree/months')])
      .then(([r, m]) => {
        setScope(r.full ? 'FULL' : r.scope);
        setMonths(m.months || []);
        setMonth((x) => x || m.default || '');
        setRows([{ parent: null, nodes: r.nodes }]);
        if (r.nodes.length === 1 && r.nodes[0].reports) open(0, r.nodes[0]); // start with the first level open
      })
      .catch((e) => setError(e.message || 'Could not load your team'));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(loadRoot, [loadRoot]);

  /** Choose a card in row i: rows below it are replaced by this person's team. */
  const open = async (i, person) => {
    setPath((p) => [...p.slice(0, i), person.id]);
    setKpiRow((k) => Object.fromEntries(Object.entries(k).filter(([r]) => +r <= i)));
    if (!person.reports) { setRows((rs) => rs.slice(0, i + 1)); return; }
    const cached = kids[person.id];
    setRows((rs) => [...rs.slice(0, i + 1), { parent: person, nodes: cached || [], loading: !cached }]);
    if (cached) return;
    try {
      const r = await api.req('GET', `/team-tree/${person.id}/children`);
      setKids((c) => ({ ...c, [person.id]: r.nodes }));
      setRows((rs) => rs.map((row, j) => (j === i + 1 && row.parent?.id === person.id ? { ...row, nodes: r.nodes, loading: false } : row)));
    } catch (e) {
      setError(e.message || 'Could not load the team below');
      setRows((rs) => rs.slice(0, i + 1));
    }
  };
  const close = (i) => { setPath((p) => p.slice(0, i)); setRows((rs) => rs.slice(0, i + 1)); };

  const fetchKpis = useCallback((id, m, force) => {
    const key = `${id}|${m}`;
    setKpi((s) => (!force && (s[key]?.data || s[key]?.loading) ? s : { ...s, [key]: { loading: true } }));
    api.req('GET', `/team-tree/${id}/kpis${m ? `?month=${m}` : ''}`)
      .then((d) => setKpi((s) => ({ ...s, [key]: { data: d } })))
      .catch((e) => setKpi((s) => ({ ...s, [key]: { error: e.message || 'Could not load KPI scores' } })));
  }, []);
  useEffect(() => { Object.values(kpiRow).forEach((id) => { if (id && !kpi[`${id}|${month}`]) fetchKpis(id, month); }); }, [month]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleKpi = (i, id) => {
    const on = kpiRow[i] !== id;
    setKpiRow((k) => ({ ...k, [i]: on ? id : null }));
    if (on && !kpi[`${id}|${month}`]?.data) fetchKpis(id, month);
  };

  const crumbs = useMemo(() => (rows || []).map((r, i) => r.nodes.find((n) => n.id === path[i])).filter(Boolean), [rows, path]);

  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs font-semibold" role="group" aria-label="View">
          {[['chart', 'Org chart'], ['cards', 'Cards']].map(([id, label]) => (
            <button key={id} type="button" aria-pressed={mode === id} onClick={() => setMode(id)}
                    className={`px-3 py-1 rounded-md ${mode === id ? 'bg-[#0d2a44] text-white' : 'text-slate-600'}`}>{label}</button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs font-semibold text-slate-500" htmlFor="tt-month">KPI Month</label>
          <Select id="tt-month" value={month} onChange={(e) => setMonth(e.target.value)} className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm">
            {months.map((m) => <option key={m.month} value={m.month}>{m.label}</option>)}
          </Select>
        </div>
      </div>

      {mode === 'chart' && month && <TeamOrgChart month={month} />}

      {mode === 'cards' && crumbs.length > 0 && (
        <nav className="flex flex-wrap items-center gap-1 text-sm" aria-label="Path">
          {crumbs.map((c, i) => (
            <React.Fragment key={c.id}>
              {i > 0 && <ChevronRight className="w-4 h-4 text-slate-300" />}
              <button type="button" onClick={() => close(i + 1)} className="max-w-full rounded-md px-2 py-0.5 font-semibold text-[#0a6cb3] hover:bg-sky-50 [overflow-wrap:anywhere]">
                {c.name} <span className="text-[10px] text-slate-400">{desigCode(c.designation)}</span>
              </button>
            </React.Fragment>
          ))}
        </nav>
      )}

      {mode === 'cards' && scope === 'DIRECT' && (
        <p className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-md px-3 py-2">
          You see your direct reports. Their teams are shown when your team visibility is set to the whole team in KPI Access Master.
        </p>
      )}
      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700 flex items-center gap-3">
          <AlertTriangle className="w-4 h-4 shrink-0" /><span className="min-w-0 [overflow-wrap:anywhere]">{error}</span>
          <button type="button" onClick={rows ? () => setError(null) : loadRoot} className="ml-auto inline-flex items-center gap-1 text-xs font-semibold">
            {rows ? <X className="w-3.5 h-3.5" /> : <><RotateCcw className="w-3.5 h-3.5" />Try again</>}
          </button>
        </div>
      )}
      {!rows && !error && <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center"><Loader2 className="w-5 h-5 animate-spin" />Loading your team…</div>}

      {mode === 'cards' && rows && rows.map((row, i) => (
        <Row key={`${i}-${row.parent?.id || 'root'}`} index={i} row={row} chosen={path[i]} kpiId={kpiRow[i]} top={scope === 'FULL'}
             kpiState={kpiRow[i] ? kpi[`${kpiRow[i]}|${month}`] : null}
             onOpen={(p) => (path[i] === p.id ? close(i) : open(i, p))} onKpi={(id) => toggleKpi(i, id)}
             onRetryKpi={() => fetchKpis(kpiRow[i], month, true)} />
      ))}
    </div>
  );
}

const PAGE = 10;   // people shown per level at a time: a level with hundreds of people pages instead of growing

function Row({ index, row, chosen, kpiId, kpiState, onOpen, onKpi, onRetryKpi, top }) {
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const list = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s ? row.nodes.filter((n) => `${n.name} ${n.employee_code} ${n.designation} ${(n.areas || []).map((a) => a.name).join(' ')} ${n.location || ''}`.toLowerCase().includes(s)) : row.nodes;
  }, [row.nodes, q]);
  const kpiPerson = row.nodes.find((n) => n.id === kpiId);
  const pages = Math.max(1, Math.ceil(list.length / PAGE));
  // the person whose team is open stays on the visible page, so the chosen card is never hidden by paging
  const chosenAt = chosen ? Math.floor(list.findIndex((n) => n.id === chosen) / PAGE) : -1;
  const cur = Math.min(page, pages - 1);
  const shownList = list.slice(cur * PAGE, cur * PAGE + PAGE);
  return (
    <section className="relative">
      {index > 0 && <div className="absolute -top-4 left-8 h-4 border-l-2 border-dashed border-slate-300" aria-hidden="true" />}
      <div className={`rounded-2xl border ${index === 0 ? 'border-slate-200 bg-white' : 'border-slate-200 bg-slate-50/70'} p-3 sm:p-4`}>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <p className="min-w-0 text-xs font-bold text-slate-500 [overflow-wrap:anywhere]">
            {row.parent ? <>Team of <span className="text-[#0d2a44] text-sm">{row.parent.name}</span> · {row.nodes.length} {row.nodes.length === 1 ? 'person' : 'people'}</> : (top ? 'Top of the hierarchy' : 'You')}
          </p>
          {row.nodes.length > 6 && (
            <label className="relative max-w-full">
              <Search className="w-3.5 h-3.5 absolute left-2 top-1/2 -translate-y-1/2 text-slate-400" />
              <input value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} placeholder="Find in this team" className="w-48 max-w-full rounded-md border border-slate-300 bg-white pl-7 pr-2 py-1 text-xs" />
            </label>
          )}
        </div>
        {row.loading ? (
          <div className="flex items-center gap-2 text-sm text-slate-500 py-6 justify-center"><Loader2 className="w-4 h-4 animate-spin" />Loading team…</div>
        ) : row.nodes.length === 0 ? (
          <p className="text-sm text-slate-500 py-4 text-center">Nobody reports here.</p>
        ) : (
          <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(min(250px,100%),1fr))]">
            {shownList.map((p) => <PersonCard key={p.id} p={p} chosen={chosen === p.id} kpiOn={kpiId === p.id} onOpen={() => onOpen(p)} onKpi={() => onKpi(p.id)} score={kpiId === p.id ? kpiState?.data : null} />)}
            {list.length === 0 && <p className="text-xs text-slate-500 col-span-full">Nobody matches “{q}”.</p>}
          </div>
        )}
        {!row.loading && list.length > PAGE && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-3 text-xs text-slate-600">
            <span>{cur * PAGE + 1}–{Math.min(list.length, cur * PAGE + PAGE)} of {list.length}{chosenAt >= 0 && chosenAt !== cur ? <button type="button" className="ml-2 font-semibold text-[#0a6cb3] underline" onClick={() => setPage(chosenAt)}>Go to the open person</button> : null}</span>
            <span className="flex items-center gap-1">
              <button type="button" disabled={cur === 0} onClick={() => setPage(cur - 1)} className="px-2.5 py-1 rounded-md border border-slate-200 bg-white disabled:opacity-40">Previous</button>
              <span className="px-1">Page {cur + 1} of {pages}</span>
              <button type="button" disabled={cur >= pages - 1} onClick={() => setPage(cur + 1)} className="px-2.5 py-1 rounded-md border border-slate-200 bg-white disabled:opacity-40">Next</button>
            </span>
          </div>
        )}
        {kpiPerson && <KpiPanel person={kpiPerson} state={kpiState} onClose={() => onKpi(kpiPerson.id)} onRetry={onRetryKpi} />}
      </div>
    </section>
  );
}

function PersonCard({ p, chosen, kpiOn, onOpen, onKpi, score }) {
  const place = placeOf(p);
  const canOpen = p.reports > 0;
  return (
    <div className={`group relative min-w-0 flex flex-col rounded-xl border bg-white overflow-hidden transition shadow-sm ${chosen ? 'border-[#0a6cb3] ring-2 ring-[#0a6cb3]/25' : 'border-slate-200 hover:border-slate-300 hover:shadow-md'}`}>
      <div className={`h-1 bg-gradient-to-r ${ROLE_BAR[p.designation] || 'from-slate-400 to-slate-300'}`} />
      <div role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(); } }}
           className={`flex-1 text-left p-3 focus:outline-none focus-visible:bg-sky-50 ${canOpen ? 'cursor-pointer' : ''}`} aria-expanded={canOpen ? chosen : undefined}
           title={canOpen ? (chosen ? 'Close their team' : 'Open their team') : 'Nobody reports to this person'}>
        <div className="flex items-start gap-2.5">
          <span className="w-10 h-10 shrink-0 rounded-full bg-gradient-to-br from-[#0a6cb3] to-[#1f9aa8] text-white text-sm font-bold flex items-center justify-center">{initials(p.name)}</span>
          <div className="min-w-0 flex-1">
            <p className="font-bold text-[#0d2a44] leading-tight truncate" title={p.name}>{p.name}</p>
            <div className="flex items-center gap-1.5 mt-0.5 min-w-0">
              {p.designation && <span className={`shrink-0 text-[10px] font-bold px-1.5 py-0.5 rounded ${ROLE_TONE[p.designation] || 'bg-slate-100 text-slate-700'}`}>{desigCode(p.designation)}</span>}
              <span className="text-[11px] font-mono text-slate-400 truncate">{p.employee_code}</span>
            </div>
          </div>
          {score && score.score != null && <span className={`shrink-0 text-xs font-bold px-1.5 py-0.5 rounded border ${BAND[score.band]?.cls}`}>{nf(score.score, 0)}%</span>}
        </div>
        <div className="mt-2.5 space-y-1 text-[12px] text-slate-600">
          <p className="flex items-start gap-1.5" title={place.full}><MapPin className="w-3.5 h-3.5 shrink-0 mt-px text-slate-400" /><span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]">{place.text}</span></p>
          {p.project && <p className="pl-5 text-slate-500 truncate">{p.project}</p>}
          <div className="flex items-center gap-3 pl-5 text-slate-500 min-w-0">
            {p.phone && <a href={`tel:${p.phone}`} onClick={(e) => e.stopPropagation()} className="inline-flex items-center gap-1 hover:text-[#0a6cb3] min-w-0 truncate" title={p.phone}><Phone className="w-3 h-3" />{p.phone}</a>}
            {p.email && <a href={`mailto:${p.email}`} onClick={(e) => e.stopPropagation()} className="inline-flex items-center hover:text-[#0a6cb3]" title={p.email}><Mail className="w-3.5 h-3.5" /></a>}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-3 py-2 bg-slate-50/60">
        <span className={`inline-flex items-center gap-1 text-[11px] ${canOpen ? 'text-slate-600' : 'text-slate-400'}`}>
          <Users className="w-3.5 h-3.5" />{canOpen ? `${p.reports} direct${p.team_size > p.reports ? ` · ${p.team_size} total` : ''}` : 'No team'}
        </span>
        <div className="ml-auto flex items-center gap-1.5">
          <button type="button" onClick={onKpi}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold ${kpiOn ? 'border-[#f26522] bg-[#fff4ee] text-[#c2410c]' : 'border-slate-300 bg-white text-[#0d2a44] hover:bg-slate-50'}`}>
            {kpiOn ? <ChevronUp className="w-3.5 h-3.5" /> : <BarChart3 className="w-3.5 h-3.5" />}KPIs
          </button>
          {canOpen && (
            <button type="button" onClick={onOpen}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold ${chosen ? 'bg-[#0a6cb3] text-white' : 'bg-[#e8f3fb] text-[#0a6cb3] hover:bg-[#d6eaf8]'}`}>
              Team {chosen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function KpiPanel({ person, state, onClose, onRetry }) {
  const head = (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 border-b border-slate-200 bg-white">
      <span className="min-w-0 font-bold text-[#0d2a44] text-sm [overflow-wrap:anywhere]">{person.name} <span className="text-xs font-normal text-slate-500">· KPI Scores</span></span>
      {state?.data && <>
        <span className="text-xs text-slate-500">{state.data.month_label || 'No month'}</span>
        <span className={`text-xs font-bold px-2 py-0.5 rounded border ${(BAND[state.data.band] || BAND.no_data).cls}`}>Score {state.data.score == null ? '–' : `${nf(state.data.score, 1)}%`} · {state.data.band_label}</span>
        {state.data.delta != null && (
          <span className={`inline-flex items-center gap-1 text-xs font-semibold ${state.data.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'}`}>
            {state.data.delta >= 0 ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}{state.data.delta > 0 ? '+' : ''}{nf(state.data.delta, 1)} vs last month
          </span>
        )}
        <span className="text-xs text-slate-400">{state.data.scored_kpis} of {state.data.counted_kpis ?? state.data.kpis.length} KPIs scored</span>
      </>}
      <button type="button" onClick={onClose} aria-label="Close KPI scores" className="ml-auto p-1 rounded hover:bg-slate-100 text-slate-500"><X className="w-4 h-4" /></button>
    </div>
  );
  let body;
  if (!state || state.loading) body = <div className="px-3 py-4 flex items-center gap-2 text-xs text-slate-500"><Loader2 className="w-4 h-4 animate-spin" />Loading KPI scores…</div>;
  else if (state.error) body = <div className="px-3 py-3 flex items-center gap-2 text-xs text-rose-700"><AlertTriangle className="w-4 h-4" />{state.error}<button type="button" onClick={onRetry} className="font-semibold underline">Retry</button></div>;
  else if (!state.data.kpis.length) body = <p className="px-3 py-3 text-xs text-slate-500">No KPI targets for this person and month.</p>;
  else {
    body = (
      <div className="grid gap-2 p-3 [grid-template-columns:repeat(auto-fill,minmax(min(220px,100%),1fr))]">
        {state.data.kpis.map((x) => {
          const tb = BAND[pctBand(x.achievement_pct)];
          return (
            <div key={x.kpi_code} className="min-w-0 rounded-lg border border-slate-200 bg-white p-2.5">
              <div className="flex items-start justify-between gap-2">
                <p className="min-w-0 text-[12.5px] font-semibold text-[#0d2a44] leading-snug [overflow-wrap:anywhere]">{x.kpi_name}{x.unit && <span className="font-normal text-slate-400"> ({x.unit})</span>}</p>
                <span className={`shrink-0 text-[11px] font-bold px-1.5 py-0.5 rounded border ${tb.cls}`}>{x.achievement_pct == null ? '–' : `${nf(x.achievement_pct, 0)}%`}</span>
              </div>
              <p className="text-[10px] font-mono text-slate-400 [overflow-wrap:anywhere]">{x.kpi_code}{x.weight != null && <span className="ml-1 font-sans font-bold text-[#f26522]">· Weight {nf(x.weight, 1)}%</span>}{x.stale && <span className="ml-1 font-sans text-amber-700">· {x.period_label}</span>}</p>
              <div className="mt-1.5 h-1.5 rounded-full bg-slate-200 overflow-hidden"><div className={`h-full ${tb.bar}`} style={{ width: `${Math.max(0, Math.min(100, x.achievement_pct ?? 0))}%` }} /></div>
              <p className="mt-1.5 flex flex-wrap justify-between gap-x-2 text-[11px] text-slate-500"><span>Target <b className="text-slate-700">{nf(x.target)}</b></span><span>Actual <b className="text-slate-700">{nf(x.actual)}</b></span></p>
            </div>
          );
        })}
      </div>
    );
  }
  return <div className="mt-3 rounded-xl border border-[#f26522]/40 bg-[#fffaf6] overflow-hidden">{head}{body}</div>;
}
