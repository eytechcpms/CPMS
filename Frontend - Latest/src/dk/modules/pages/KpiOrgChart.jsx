import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUp, ChevronsDown, ChevronsUp, Minus, Plus, Maximize2, CornerDownRight } from 'lucide-react';
import { pct, toneOfPct } from '../kit';

/**
 * KPI tree as an organisation chart: root KPIs at the top, the parts of each KPI below it on connector lines.
 * "+N" under a card opens / closes its parts. Drag to pan, Ctrl + wheel or the buttons to zoom, Fit shows it all,
 * the arrow on a card focuses on that KPI and Up goes back.
 */
const TONE = { green: '#10b981', amber: '#f59e0b', red: '#ef4444', none: '#94a3b8' };
const CSS = `
.koc ul{display:flex;justify-content:center;padding:22px 0 0;margin:0;position:relative;list-style:none}
.koc ul.koc-top{padding-top:0}
.koc li{position:relative;padding:22px 7px 0;display:flex;flex-direction:column;align-items:center}
.koc ul.koc-top>li{padding-top:0}
.koc ul:not(.koc-top)::before{content:'';position:absolute;top:0;left:50%;border-left:2px solid #cbd5e1;height:22px}
.koc ul:not(.koc-top)>li::before,.koc ul:not(.koc-top)>li::after{content:'';position:absolute;top:0;right:50%;border-top:2px solid #cbd5e1;width:50%;height:22px}
.koc ul:not(.koc-top)>li::after{right:auto;left:50%;border-left:2px solid #cbd5e1}
.koc ul:not(.koc-top)>li:only-child::before,.koc ul:not(.koc-top)>li:only-child::after{display:none}
.koc ul:not(.koc-top)>li:only-child{padding-top:0}
.koc ul:not(.koc-top)>li:first-child::before,.koc ul:not(.koc-top)>li:last-child::after{border:0 none}
.koc ul:not(.koc-top)>li:last-child::before{border-right:2px solid #cbd5e1;border-radius:0 8px 0 0}
.koc ul:not(.koc-top)>li:first-child::after{border-radius:8px 0 0 0}
`;

export default function KpiOrgChart({ roots, kids, open, setOpen, fig }) {
  const [stack, setStack] = useState([]);
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const box = useRef(null), inner = useRef(null), drag = useRef(null);
  const top = stack.length ? [stack[stack.length - 1]] : roots;

  const toggle = (c) => setOpen((s) => { const n = new Set(s); if (n.has(c)) n.delete(c); else n.add(c); return n; });
  const expandOne = () => {
    const add = new Set(open);
    const walk = (list, seen) => list.forEach((k) => {
      if (seen.has(k.code)) return;
      const ch = kids.get(k.code) || [];
      if (ch.length && !open.has(k.code)) { add.add(k.code); return; }   // opens one more level only
      walk(ch, new Set(seen).add(k.code));
    });
    walk(top, new Set());
    setOpen(add);
  };
  // Collapse closes everything: only the top KPI cards stay (a focused KPI keeps just itself open, else it shows nothing)
  const collapse = () => setOpen(new Set(stack.length ? top.map((k) => k.code) : []));

  const fit = useCallback(() => {
    if (!box.current || !inner.current) return;
    const cw = box.current.clientWidth, ch = box.current.clientHeight, iw = inner.current.offsetWidth, ih = inner.current.offsetHeight;
    if (!iw || !ih) return;
    const s = Math.max(0.15, Math.min(1, (cw - 32) / iw, (ch - 32) / ih));
    setView({ s, x: Math.max(8, (cw - iw * s) / 2), y: 16 });
  }, []);
  useEffect(() => { const t = setTimeout(fit, 60); return () => clearTimeout(t); }, [stack, open, fit]);

  const zoom = (f, cx, cy) => setView((v) => {
    const s = Math.max(0.15, Math.min(1.6, v.s * f));
    const px = cx ?? (box.current ? box.current.clientWidth / 2 : 0), py = cy ?? (box.current ? box.current.clientHeight / 2 : 0);
    return { s, x: px - ((px - v.x) / v.s) * s, y: py - ((py - v.y) / v.s) * s };
  });
  const onDown = (e) => {
    if (e.target.closest('button')) return;
    drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onMove = (e) => { if (drag.current) setView((v) => ({ ...v, x: drag.current.vx + e.clientX - drag.current.x, y: drag.current.vy + e.clientY - drag.current.y })); };
  const onUp = () => { drag.current = null; };
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const w = (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); const r = el.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.1 : 0.9, e.clientX - r.left, e.clientY - r.top); } };
    el.addEventListener('wheel', w, { passive: false });
    return () => el.removeEventListener('wheel', w);
  }, []);

  const card = (k, seen) => {
    const ch = (kids.get(k.code) || []).filter((c) => !seen.has(c.code) && c.code !== k.code);
    const isOpen = open.has(k.code);
    const p = k.performance;
    const tone = p == null ? 'none' : toneOfPct(p);
    return (
      <li key={k.code}>
        <div className="w-[196px] rounded-xl border border-slate-200 bg-white shadow-sm text-left overflow-hidden">
          <div className="h-1" style={{ background: TONE[tone] || TONE.none }} />
          <div className="p-2.5">
            <div className="flex items-start gap-2">
              <span className="w-8 h-8 shrink-0 rounded-full bg-slate-100 text-[10px] font-bold text-slate-600 flex items-center justify-center">{k.code.replace(/^GEN_/, '')}</span>
              <div className="min-w-0 flex-1">
                <p className="text-[12.5px] font-bold text-[#0d2a44] leading-tight [overflow-wrap:anywhere]">{k.name}</p>
                <p className="text-[10.5px] text-slate-500 leading-tight mt-0.5">{[k.code, k.unit, k.in_scorecard ? 'Scorecard' : 'Supporting'].filter(Boolean).join(' · ')}</p>
              </div>
              <button type="button" title="Focus on this KPI and its parts" aria-label={`Focus on ${k.name}`}
                      onClick={() => { setStack((s) => [...s, k]); setOpen((o) => new Set(o).add(k.code)); }}
                      className="shrink-0 w-6 h-6 rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 flex items-center justify-center"><CornerDownRight className="w-3.5 h-3.5" /></button>
            </div>
            <div className="mt-2 flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full" style={{ background: TONE[tone] }} />
              <span className="text-[15px] font-bold text-[#0d2a44] tabular-nums">{p == null ? '–' : pct(p)}</span>
            </div>
            <div className="mt-1 h-1.5 rounded-full bg-slate-200 overflow-hidden"><div className="h-full" style={{ width: `${Math.max(0, Math.min(100, p ?? 0))}%`, background: TONE[tone] }} /></div>
            <p className="mt-1.5 flex flex-wrap justify-between gap-x-2 text-[11px] text-slate-500">
              <span>Target <b className="text-slate-700">{fig(k.plan, k.unit)}</b></span><span>Actual <b className="text-slate-700">{fig(k.actual, k.unit)}</b></span>
            </p>
            {(k.roles || []).length > 0 && <p className="mt-1 text-[10px] text-slate-400 [overflow-wrap:anywhere]">{k.roles.join(' · ')}</p>}
          </div>
          {ch.length > 0 && (
            <button type="button" onClick={() => toggle(k.code)} aria-expanded={isOpen}
                    className="w-full border-t border-slate-100 bg-slate-50 py-1 text-[11px] font-semibold text-[#0a6cb3] hover:bg-sky-50">
              {isOpen ? '−' : '+'}{ch.length} part{ch.length > 1 ? 's' : ''}
            </button>
          )}
        </div>
        {ch.length > 0 && isOpen && <ul>{ch.map((c) => card(c, new Set(seen).add(k.code)))}</ul>}
      </li>
    );
  };

  const tool = 'inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-[#0d2a44] hover:bg-slate-50 disabled:opacity-40';
  return (
    <div>
      <style>{CSS}</style>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <button type="button" className={tool} disabled={!stack.length} onClick={() => setStack((s) => s.slice(0, -1))}><ArrowUp className="w-3.5 h-3.5" />Up</button>
        <button type="button" className={tool} onClick={expandOne}><ChevronsDown className="w-3.5 h-3.5" />Expand</button>
        <button type="button" className={tool} onClick={collapse}><ChevronsUp className="w-3.5 h-3.5" />Collapse</button>
        <span className="ml-auto flex items-center gap-1">
          <button type="button" className={tool} aria-label="Zoom out" onClick={() => zoom(0.85)}><Minus className="w-3.5 h-3.5" /></button>
          <span className="w-12 text-center text-xs tabular-nums text-slate-500">{Math.round(view.s * 100)}%</span>
          <button type="button" className={tool} aria-label="Zoom in" onClick={() => zoom(1.15)}><Plus className="w-3.5 h-3.5" /></button>
          <button type="button" className={tool} onClick={fit}><Maximize2 className="w-3.5 h-3.5" />Fit</button>
        </span>
      </div>
      <div ref={box} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
           className="relative overflow-hidden rounded-2xl border border-slate-200 select-none touch-none cursor-grab active:cursor-grabbing"
           style={{ height: '70vh', minHeight: 440, backgroundColor: '#f8fafc', backgroundImage: 'radial-gradient(#cbd5e1 1px, transparent 1px)', backgroundSize: '18px 18px' }}>
        <div ref={inner} className="koc absolute left-0 top-0 w-max" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})`, transformOrigin: '0 0' }}>
          <ul className="koc-top">{top.map((k) => card(k, new Set()))}</ul>
        </div>
      </div>
      <p className="mt-2 text-[11px] text-slate-400">Drag to move, Ctrl + wheel to zoom. “+N parts” opens a KPI; the arrow focuses on it and Up goes back.</p>
    </div>
  );
}
