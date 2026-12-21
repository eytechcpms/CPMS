import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUp, ChevronsDown, ChevronsUp, Minus, Plus, Maximize2, Loader2, CornerDownRight, AlertTriangle } from 'lucide-react';
import { api } from '../../services/api';
import { desigCode } from '../../lib/designation';

/**
 * My team > Team tree as an organisation chart: the person at the top, their team below on connector lines, and each
 * team below that, as deep as the reporting line goes. A card shows the person, where they work and their KPI score
 * for the chosen month; the "+N" pill under a card opens (or closes) that person's team. Pan by dragging, zoom with
 * the buttons or Ctrl + wheel, Fit shows the whole chart. "Up" goes back to where you came from after "Focus".
 *
 *   GET /team-tree/root, /team-tree/{id}/children, /team-tree/{id}/kpis?month=   (same endpoints as the card view)
 */
const BAR = { EH: '#7c3aed', CPM: '#4f46e5', CI: '#0284c7', DI: '#0d9488', SDI: '#059669' };
const BAND = { on_track: '#10b981', watch: '#f59e0b', critical: '#ef4444', no_data: '#94a3b8' };
const initials = (n) => (n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
const nf = (v, d = 1) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }));
const placeOf = (p) => (p.areas && p.areas[0] ? `${p.areas[0].level} · ${p.areas[0].name}${p.areas.length > 1 ? ` +${p.areas.length - 1}` : ''}` : p.project || p.location || '');

const CSS = `
.oc ul{display:flex;justify-content:center;padding:22px 0 0;margin:0;position:relative;list-style:none}
.oc ul.oc-top{padding-top:0}
.oc li{position:relative;padding:22px 7px 0;display:flex;flex-direction:column;align-items:center}
.oc ul.oc-top>li{padding-top:0}
.oc ul:not(.oc-top)::before{content:'';position:absolute;top:0;left:50%;border-left:2px solid #cbd5e1;height:22px}
.oc ul:not(.oc-top)>li::before,.oc ul:not(.oc-top)>li::after{content:'';position:absolute;top:0;right:50%;border-top:2px solid #cbd5e1;width:50%;height:22px}
.oc ul:not(.oc-top)>li::after{right:auto;left:50%;border-left:2px solid #cbd5e1}
.oc ul:not(.oc-top)>li:only-child::before,.oc ul:not(.oc-top)>li:only-child::after{display:none}
.oc ul:not(.oc-top)>li:only-child{padding-top:0}
.oc ul:not(.oc-top)>li:first-child::before,.oc ul:not(.oc-top)>li:last-child::after{border:0 none}
.oc ul:not(.oc-top)>li:last-child::before{border-right:2px solid #cbd5e1;border-radius:0 8px 0 0}
.oc ul:not(.oc-top)>li:first-child::after{border-radius:8px 0 0 0}
`;

export default function TeamOrgChart({ month }) {
  const [roots, setRoots] = useState(null);
  const [error, setError] = useState(null);
  const [kids, setKids] = useState({});          // id -> nodes
  const [loading, setLoading] = useState({});    // id -> true while its team loads
  const [open, setOpen] = useState(() => new Set());
  const [stack, setStack] = useState([]);        // focused people, newest last ("Up" pops)
  const [score, setScore] = useState({});        // `${id}|${month}` -> { data } | { error } | { loading }
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const [kpiOf, setKpiOf] = useState(null);      // person whose full KPI list is open under the chart
  const box = useRef(null), inner = useRef(null), drag = useRef(null), queue = useRef({ n: 0, wait: [] });

  const loadKids = useCallback(async (id) => {
    if (kids[id] || loading[id]) return kids[id];
    setLoading((l) => ({ ...l, [id]: true }));
    try {
      const r = await api.req('GET', `/team-tree/${id}/children`);
      setKids((k) => ({ ...k, [id]: r.nodes }));
      return r.nodes;
    } catch (e) {
      setError(e.message || 'Could not load the team');
      return [];
    } finally {
      setLoading((l) => { const n = { ...l }; delete n[id]; return n; });
    }
  }, [kids, loading]);

  useEffect(() => {
    api.req('GET', '/team-tree/root').then((r) => {
      setRoots(r.nodes || []);
      const first = (r.nodes || []).length === 1 ? r.nodes[0] : null;   // one person at the top: show their team straight away
      if (first && first.reports) { setOpen(new Set([first.id])); loadKids(first.id); }
    }).catch((e) => setError(e.message || 'Could not load your team'));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const top = stack.length ? [stack[stack.length - 1]] : roots || [];

  // KPI score per card, fetched as cards appear, four at a time
  const asked = useRef(new Set());
  const want = useCallback((id) => {
    const key = `${id}|${month}`;
    if (asked.current.has(key) || !month) return;
    asked.current.add(key);
    setScore((s) => ({ ...s, [key]: { loading: true } }));
    const run = () => {
      queue.current.n += 1;
      api.req('GET', `/team-tree/${id}/kpis?month=${month}`)
        .then((d) => setScore((s) => ({ ...s, [key]: { data: d } })))
        .catch(() => setScore((s) => ({ ...s, [key]: { error: true } })))
        .finally(() => { queue.current.n -= 1; const nx = queue.current.wait.shift(); if (nx) nx(); });
    };
    if (queue.current.n < 4) run(); else queue.current.wait.push(run);
  }, [month]);

  const toggle = async (n) => {
    if (open.has(n.id)) { setOpen((o) => { const x = new Set(o); x.delete(n.id); return x; }); return; }
    setOpen((o) => new Set(o).add(n.id));
    await loadKids(n.id);
  };

  const visible = useMemo(() => {
    const out = [];
    const walk = (list) => list.forEach((n) => { out.push(n); if (open.has(n.id) && kids[n.id]) walk(kids[n.id]); });
    walk(top);
    return out;
  }, [top, open, kids]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { visible.forEach((n) => want(n.id)); }, [visible, want]);

  const expandOne = async () => {   // every shown card that has a team opens one level more
    const need = visible.filter((n) => n.reports && !open.has(n.id));
    if (!need.length) return;
    setOpen((o) => { const x = new Set(o); need.forEach((n) => x.add(n.id)); return x; });
    await Promise.all(need.map((n) => loadKids(n.id)));
  };
  const collapseAll = () => setOpen(new Set(top.length === 1 ? [top[0].id] : []));

  const fit = useCallback(() => {
    if (!box.current || !inner.current) return;
    const cw = box.current.clientWidth, ch = box.current.clientHeight, iw = inner.current.offsetWidth, ih = inner.current.offsetHeight;
    if (!iw || !ih) return;
    const s = Math.max(0.15, Math.min(1, (cw - 32) / iw, (ch - 32) / ih));
    setView({ s, x: Math.max(8, (cw - iw * s) / 2), y: 16 });
  }, []);
  useEffect(() => { const t = setTimeout(fit, 60); return () => clearTimeout(t); }, [roots, stack, open.size, Object.keys(kids).length]); // eslint-disable-line react-hooks/exhaustive-deps

  const zoom = (f, cx, cy) => setView((v) => {
    const s = Math.max(0.15, Math.min(1.6, v.s * f));
    const px = cx ?? (box.current ? box.current.clientWidth / 2 : 0), py = cy ?? (box.current ? box.current.clientHeight / 2 : 0);
    return { s, x: px - ((px - v.x) / v.s) * s, y: py - ((py - v.y) / v.s) * s };
  });
  const onDown = (e) => {
    if (e.target.closest('button,a')) return;
    drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onMove = (e) => { if (drag.current) setView((v) => ({ ...v, x: drag.current.vx + e.clientX - drag.current.x, y: drag.current.vy + e.clientY - drag.current.y })); };
  const onUp = () => { drag.current = null; };
  const onWheel = (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); const r = box.current.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.1 : 0.9, e.clientX - r.left, e.clientY - r.top); } };
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  });

  // plain render functions (not components): panning re-renders constantly and must not remount the cards
  const card = (n) => {
    const sc = score[`${n.id}|${month}`];
    const d = sc?.data;
    const band = d?.score == null ? 'no_data' : d.band || 'no_data';
    const isOpen = open.has(n.id);
    return (
      <div className="w-[176px] rounded-xl border border-slate-200 bg-white shadow-sm text-left overflow-hidden">
        <div className="h-1" style={{ background: BAR[n.designation] || '#94a3b8' }} />
        <div className="p-2.5">
          <div className="flex items-start gap-2">
            <span className="w-8 h-8 shrink-0 rounded-full bg-slate-100 text-[11px] font-bold text-slate-600 flex items-center justify-center">{initials(n.name)}</span>
            <div className="min-w-0 flex-1">
              <p className="text-[12.5px] font-bold text-[#0d2a44] leading-tight [overflow-wrap:anywhere]">{n.name}</p>
              <p className="text-[10.5px] text-slate-500 leading-tight mt-0.5">{desigCode(n.designation)}{placeOf(n) ? ` · ${placeOf(n)}` : ''}</p>
            </div>
            <button type="button" title="Focus: show only this person and their team" aria-label={`Focus on ${n.name}`}
                    onClick={() => { setStack((s) => [...s, n]); setOpen((o) => new Set(o).add(n.id)); loadKids(n.id); }}
                    className="shrink-0 w-6 h-6 rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 flex items-center justify-center"><CornerDownRight className="w-3.5 h-3.5" /></button>
          </div>
          <button type="button" onClick={() => setKpiOf((c) => (c?.id === n.id ? null : n))} title="Show all KPI scores of this person"
                  className="mt-2 flex w-full items-center gap-1.5 rounded-md hover:bg-slate-50 text-left">
            <span className="w-2 h-2 rounded-full" style={{ background: BAND[band] }} />
            <span className="text-[15px] font-bold text-[#0d2a44] tabular-nums">{sc?.loading ? '…' : d?.score == null ? '–' : `${nf(d.score)}%`}</span>
            {d && <span className="text-[10px] text-slate-400">{d.scored_kpis} of {d.counted_kpis ?? d.kpis.length} KPIs</span>}
            <span className="ml-auto text-[10px] font-semibold text-[#0a6cb3]">All KPIs</span>
          </button>
          <div className="mt-1 h-1.5 rounded-full bg-slate-200 overflow-hidden"><div className="h-full" style={{ width: `${Math.max(0, Math.min(100, d?.score ?? 0))}%`, background: BAND[band] }} /></div>
        </div>
        {n.reports > 0 && (
          <button type="button" onClick={() => toggle(n)} aria-expanded={isOpen}
                  className="w-full border-t border-slate-100 bg-slate-50 py-1 text-[11px] font-semibold text-[#0a6cb3] hover:bg-sky-50 flex items-center justify-center gap-1">
            {loading[n.id] ? <Loader2 className="w-3 h-3 animate-spin" /> : isOpen ? '−' : '+'}{n.reports} direct{n.team_size > n.reports ? ` · ${n.team_size} total` : ''}
          </button>
        )}
      </div>
    );
  };

  const branch = (n) => (
    <li key={n.id}>
      {card(n)}
      {open.has(n.id) && kids[n.id] && kids[n.id].length > 0 && <ul>{kids[n.id].map((c) => branch(c))}</ul>}
    </li>
  );

  const tool = 'inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-[#0d2a44] hover:bg-slate-50 disabled:opacity-40';
  return (
    <div>
      <style>{CSS}</style>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <button type="button" className={tool} disabled={!stack.length} onClick={() => setStack((s) => s.slice(0, -1))}><ArrowUp className="w-3.5 h-3.5" />Up</button>
        <button type="button" className={tool} onClick={expandOne}><ChevronsDown className="w-3.5 h-3.5" />Expand</button>
        <button type="button" className={tool} onClick={collapseAll}><ChevronsUp className="w-3.5 h-3.5" />Collapse</button>
        <span className="ml-auto flex items-center gap-1">
          <button type="button" className={tool} aria-label="Zoom out" onClick={() => zoom(0.85)}><Minus className="w-3.5 h-3.5" /></button>
          <span className="w-12 text-center text-xs tabular-nums text-slate-500">{Math.round(view.s * 100)}%</span>
          <button type="button" className={tool} aria-label="Zoom in" onClick={() => zoom(1.15)}><Plus className="w-3.5 h-3.5" /></button>
          <button type="button" className={tool} onClick={fit}><Maximize2 className="w-3.5 h-3.5" />Fit</button>
        </span>
      </div>
      {error && <p className="mb-2 flex items-center gap-2 text-xs text-rose-700"><AlertTriangle className="w-4 h-4" />{error}</p>}
      <div ref={box} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
           className="relative overflow-hidden rounded-2xl border border-slate-200 select-none touch-none cursor-grab active:cursor-grabbing"
           style={{ height: '70vh', minHeight: 440, backgroundColor: '#f8fafc', backgroundImage: 'radial-gradient(#cbd5e1 1px, transparent 1px)', backgroundSize: '18px 18px' }}>
        {!roots ? (
          <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm text-slate-500"><Loader2 className="w-5 h-5 animate-spin" />Loading your team…</div>
        ) : (
          <div ref={inner} className="oc absolute left-0 top-0 w-max" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})`, transformOrigin: '0 0' }}>
            <ul className="oc-top">{top.map((n) => branch(n))}</ul>
          </div>
        )}
      </div>
      {kpiOf && (() => {
        const sc = score[`${kpiOf.id}|${month}`]; const d = sc?.data;
        return (
          <div className="mt-3 rounded-xl border border-[#f26522]/40 bg-[#fffaf6] overflow-hidden">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 border-b border-slate-200 bg-white">
              <span className="font-bold text-[#0d2a44] text-sm">{kpiOf.name} <span className="text-xs font-normal text-slate-500">· KPI Scores</span></span>
              {d && <><span className="text-xs text-slate-500">{d.month_label || ''}</span>
                <span className="text-xs font-bold">Score {d.score == null ? '–' : `${nf(d.score)}%`} · {d.band_label}</span>
                <span className="text-xs text-slate-400">{d.scored_kpis} of {d.counted_kpis ?? d.kpis.length} KPIs scored</span></>}
              <button type="button" onClick={() => setKpiOf(null)} aria-label="Close" className="ml-auto px-2 text-slate-500 hover:bg-slate-100 rounded">✕</button>
            </div>
            {!d ? <p className="px-3 py-3 text-xs text-slate-500">{sc?.error ? 'Could not load KPI scores.' : 'Loading KPI scores…'}</p>
              : !d.kpis.length ? <p className="px-3 py-3 text-xs text-slate-500">No KPI targets for this person and month.</p>
              : (
                <div className="grid gap-2 p-3 [grid-template-columns:repeat(auto-fill,minmax(min(220px,100%),1fr))]">
                  {d.kpis.map((x) => {
                    const c = BAND[x.achievement_pct == null ? 'no_data' : x.achievement_pct >= 90 ? 'on_track' : x.achievement_pct >= 60 ? 'watch' : 'critical'];
                    return (
                      <div key={x.kpi_code} className="min-w-0 rounded-lg border border-slate-200 bg-white p-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <p className="min-w-0 text-[12.5px] font-semibold text-[#0d2a44] leading-snug [overflow-wrap:anywhere]">{x.kpi_name}{x.unit && <span className="font-normal text-slate-400"> ({x.unit})</span>}</p>
                          <span className="shrink-0 text-[11px] font-bold" style={{ color: c }}>{x.achievement_pct == null ? '–' : `${nf(x.achievement_pct, 0)}%`}</span>
                        </div>
                        <p className="text-[10px] font-mono text-slate-400">{x.kpi_code}{x.weight != null && <span className="ml-1 font-sans font-bold text-[#f26522]">· Weight {nf(x.weight)}%</span>}{x.stale && <span className="ml-1 font-sans text-amber-700">· {x.period_label}</span>}</p>
                        <div className="mt-1.5 h-1.5 rounded-full bg-slate-200 overflow-hidden"><div className="h-full" style={{ width: `${Math.max(0, Math.min(100, x.achievement_pct ?? 0))}%`, background: c }} /></div>
                        <p className="mt-1.5 flex justify-between text-[11px] text-slate-500"><span>Target <b className="text-slate-700">{nf(x.target, 2)}</b></span><span>Actual <b className="text-slate-700">{nf(x.actual, 2)}</b></span></p>
                      </div>
                    );
                  })}
                </div>
              )}
          </div>
        );
      })()}
      <p className="mt-2 text-[11px] text-slate-400">Drag to move, Ctrl + wheel to zoom. “+N direct” opens a team; the arrow on a card focuses on that person and Up goes back. Showing {visible.length} {visible.length === 1 ? 'person' : 'people'}.</p>
    </div>
  );
}
