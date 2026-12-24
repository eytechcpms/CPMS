import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Meter, Select, int, num, pct, toneOfPct } from '../kit';
import { TreeTable } from 'primereact/treetable';
import { Column } from '../../../components/ui/DataTable';
import './team.css';

const arr = (v) => (Array.isArray(v) ? v : []);
const COLOR = { good: '#16a34a', warn: '#d97706', bad: '#dc2626', none: '#9ca3af' };
const WORD = { good: 'On Track', warn: 'Watch', bad: 'Not Doing Well', none: 'No Target or Result' };
const ORDER = { bad: 0, warn: 1, good: 2, none: 3 };
const worst = (a, b) => (ORDER[a.band] - ORDER[b.band]) || ((a.rating ?? 1e9) - (b.rating ?? 1e9)) || String(a.name).localeCompare(String(b.name));

// Org-chart connector lines (same approach as components/team/TeamOrgChart.jsx), here fed from the hierarchy data.
const TREE_CSS = `
.dkh{position:absolute;left:0;top:0;width:max-content;transform-origin:0 0}
.dkh ul{display:flex;justify-content:center;padding:22px 0 0;margin:0;position:relative;list-style:none}
.dkh ul.dkh-top{padding-top:0}
.dkh li{position:relative;padding:22px 7px 0;display:flex;flex-direction:column;align-items:center}
.dkh ul.dkh-top>li{padding-top:0}
.dkh ul:not(.dkh-top)::before{content:'';position:absolute;top:0;left:50%;border-left:2px solid #cbd5e1;height:22px}
.dkh ul:not(.dkh-top)>li::before,.dkh ul:not(.dkh-top)>li::after{content:'';position:absolute;top:0;right:50%;border-top:2px solid #cbd5e1;width:50%;height:22px}
.dkh ul:not(.dkh-top)>li::after{right:auto;left:50%;border-left:2px solid #cbd5e1}
.dkh ul:not(.dkh-top)>li:only-child::before,.dkh ul:not(.dkh-top)>li:only-child::after{display:none}
.dkh ul:not(.dkh-top)>li:only-child{padding-top:0}
.dkh ul:not(.dkh-top)>li:first-child::before,.dkh ul:not(.dkh-top)>li:last-child::after{border:0 none}
.dkh ul:not(.dkh-top)>li:last-child::before{border-right:2px solid #cbd5e1;border-radius:0 8px 0 0}
.dkh ul:not(.dkh-top)>li:first-child::after{border-radius:8px 0 0 0}
.dkh-canvas{position:relative;overflow:hidden;height:70vh;min-height:440px;border:1px solid var(--line,#e5e7eb);border-radius:14px;cursor:grab;touch-action:none;user-select:none;background-image:radial-gradient(#cbd5e1 1px,transparent 1px);background-size:18px 18px}
.dkh-canvas:active{cursor:grabbing}
.dkh-card{width:200px;border:1px solid var(--line,#e5e7eb);border-top:4px solid;border-radius:12px;padding:8px 10px;background:var(--card,#fff);text-align:left;display:grid;gap:3px}
.dkh-card small{color:var(--muted,#64748b);font-size:11px;overflow-wrap:anywhere}
.dkh-top-row{display:flex;gap:8px;align-items:flex-start}
.dkh-top-row b{display:block;font-size:12.5px;line-height:1.2;overflow-wrap:anywhere}
.dkh-av{flex:none;width:28px;height:28px;border-radius:50%;background:var(--glass,#f1f5f9);display:grid;place-items:center;font-size:10px;font-weight:700}
.dkh-pc{display:flex;align-items:center;gap:6px;font-weight:700;font-size:15px;font-variant-numeric:tabular-nums}
.dkh-pc span{width:8px;height:8px;border-radius:50%}
.dkh-bar{height:5px;border-radius:3px;background:#e2e8f0;overflow:hidden}.dkh-bar i{display:block;height:100%}
.dkh-more{border:0;background:var(--glass,#f1f5f9);border-radius:8px;padding:2px 0;font:inherit;font-size:11px;font-weight:700;cursor:pointer;color:inherit}
.dkh-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:var(--s2,8px);font-size:12px}
.dkh-tools button{border:1px solid var(--line,#e5e7eb);background:var(--glass,#fff);border-radius:8px;padding:4px 10px;font:inherit;cursor:pointer;color:inherit}
.dkh-zoom{margin-left:auto;display:inline-flex;gap:6px;align-items:center}
`;

const initials = (n) => String(n || '?').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

/** DK's org chart: a canvas to drag and zoom, each person a card (installs %, bar, behind plan, KPI score) with "+N" to open the team. */
const bandOfPct = (v) => (v == null ? 'none' : v >= 90 ? 'good' : v >= 60 ? 'warn' : 'bad');
const kv = (p, kpi) => (kpi ? p.kpiValues?.[kpi] || null : null);   // [actual, plan, achievement] of the KPI picked

function TreeChart({ roots, byParent, open, toggle, setOpen, onlyBad, setOnlyBad, hasBad, people, kpi }) {
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const box = useRef(null), inner = useRef(null), drag = useRef(null);
  const shown = roots.filter((p) => !onlyBad || hasBad(p));
  const fit = useCallback(() => {
    if (!box.current || !inner.current) return;
    const cw = box.current.clientWidth, ch = box.current.clientHeight, iw = inner.current.offsetWidth, ih = inner.current.offsetHeight;
    if (!iw || !ih) return;
    const s = Math.max(0.2, Math.min(1, (cw - 32) / iw, (ch - 32) / ih));
    setView({ s, x: Math.max(8, (cw - iw * s) / 2), y: 16 });
  }, []);
  useEffect(() => { const t = setTimeout(fit, 60); return () => clearTimeout(t); }, [open, onlyBad, kpi, fit, people.length]);
  const zoom = (f, cx, cy) => setView((v) => {
    const s = Math.max(0.2, Math.min(1.6, v.s * f));
    const px = cx ?? (box.current ? box.current.clientWidth / 2 : 0), py = cy ?? (box.current ? box.current.clientHeight / 2 : 0);
    return { s, x: px - ((px - v.x) / v.s) * s, y: py - ((py - v.y) / v.s) * s };
  });
  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const w = (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); const r = el.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.1 : 0.9, e.clientX - r.left, e.clientY - r.top); } };
    el.addEventListener('wheel', w, { passive: false });
    return () => el.removeEventListener('wheel', w);
  }, []);
  const expandLevel = () => {
    const add = new Set(open);
    const walk = (list) => list.forEach((p) => {
      if (!p.reports) return;
      if (!open.has(p.id)) { add.add(p.id); return; }
      walk(byParent[p.id] || []);
    });
    walk(shown);
    setOpen(add);
  };
  const node = (p) => {
    const kids = (byParent[p.id] || []).filter((c) => !onlyBad || hasBad(c));
    const isOpen = open.has(p.id) || (onlyBad && kids.length > 0);
    const behind = p.plan != null && p.actual != null ? p.plan - p.actual : null;
    const k = kv(p, kpi);
    const band = kpi ? bandOfPct(k ? k[2] : null) : p.band;
    const shownPct = kpi ? (k ? k[2] : null) : p.pct;
    return (
      <li key={p.id}>
        <div className="dkh-card" style={{ borderTopColor: p.masked ? '#cbd5e1' : COLOR[band] }}>
          <div className="dkh-top-row">
            <span className="dkh-av">{initials(p.name)}</span>
            <div style={{ minWidth: 0 }}><b>{p.name}</b><small>{[p.roleLabel, p.area].filter(Boolean).join(' · ')}</small></div>
          </div>
          {p.masked ? <small>Score not shown</small> : (
            <>
              <div className="dkh-pc"><span style={{ background: COLOR[band] }} />{shownPct == null ? '–' : pct(shownPct, 1)}</div>
              <div className="dkh-bar"><i style={{ width: `${Math.max(0, Math.min(100, shownPct ?? 0))}%`, background: COLOR[band] }} /></div>
              {kpi ? (
                <small>{k ? `Actual ${k[0] == null ? '–' : num(k[0], 1)}${k[1] != null ? ` of ${num(k[1], 1)}` : ''}` : 'No result for this KPI'}</small>
              ) : (
                <>
                  <small>{behind == null ? 'No target' : behind > 0 ? `${int(behind)} behind` : `${int(-behind)} ahead`}</small>
                  <small>KPI score: {p.score == null ? '–' : pct(p.score, 0)}</small>
                </>
              )}
            </>
          )}
          {p.reports > 0 && <button type="button" className="dkh-more" onClick={() => toggle(p.id)} aria-expanded={isOpen}>{isOpen ? '−' : '+'}{int(p.reports)}</button>}
        </div>
        {isOpen && kids.length > 0 && <ul>{kids.map(node)}</ul>}
      </li>
    );
  };
  return (
    <div>
      <style>{TREE_CSS}</style>
      <div className="dkh-tools">
        <button type="button" onClick={expandLevel}>Expand one level</button>
        <button type="button" onClick={() => setOpen(new Set(people.filter((p) => p.reports).map((p) => p.id)))}>Expand all levels</button>
        <button type="button" onClick={() => setOpen(new Set())}>Collapse to one level</button>
        <label><input type="checkbox" checked={onlyBad} onChange={(e) => setOnlyBad(e.target.checked)} /> Only people not doing well</label>
        <span className="dkh-zoom">
          <button type="button" aria-label="Zoom out" onClick={() => zoom(0.85)}>−</button><span>{Math.round(view.s * 100)}%</span>
          <button type="button" aria-label="Zoom in" onClick={() => zoom(1.15)}>+</button>
          <button type="button" onClick={fit}>Fit to screen</button>
          <button type="button" onClick={() => setView({ s: 1, x: 16, y: 16 })}>100%</button>
        </span>
      </div>
      <div ref={box} className="dkh-canvas"
           onPointerDown={(e) => { if (e.target.closest('button')) return; drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; e.currentTarget.setPointerCapture?.(e.pointerId); }}
           onPointerMove={(e) => { if (drag.current) setView((v) => ({ ...v, x: drag.current.vx + e.clientX - drag.current.x, y: drag.current.vy + e.clientY - drag.current.y })); }}
           onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
        <div ref={inner} className="dkh" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})` }}>
          <ul className="dkh-top">{shown.map(node)}</ul>
        </div>
        {!shown.length && <p className="dkm-empty">Nobody is in Red.</p>}
      </div>
      <p className="dkm-note">Drag to move, Ctrl + wheel to zoom. “+N” opens the team under a person.</p>
    </div>
  );
}
export default function HierarchyPage({ module }) {
  const state = useDk('hierarchy');
  return (
    <Page title={module?.label || 'Team hierarchy'} sub={module?.hint || 'Who reports to whom, with scores'}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const people = arr(d.people);
  // the line above the viewer and the viewer's own card start open, so the first team under them shows
  const [open, setOpen] = useState(() => new Set(people.filter((p) => p.masked || arr(people).some((m) => m.masked && m.id === p.parent)).map((p) => p.id)));
  const [onlyBad, setOnlyBad] = useState(false);
  const [view, setView] = useState('tree');
  const [kpi, setKpi] = useState('');   // '' = overall (installs and KPI score); else one KPI's result for each person
  const kpiList = arr(d.kpiList);
  const kpiName = kpiList.find((k) => k.code === kpi)?.name || '';
  const { byParent, roots, byId } = useMemo(() => {
    const byParent = {};
    const byId = {};
    people.forEach((p) => { byId[p.id] = p; (byParent[p.parent || '__root'] ||= []).push(p); });
    Object.values(byParent).forEach((l) => l.sort(worst));
    return { byParent, byId, roots: (byParent.__root || []) };
  }, [people]);
  const s = d.summary || {};
  if (!people.length) {
    return <Card><p className="dkm-empty">Nobody reports to you in the employee master yet.</p></Card>;
  }
  const toggle = (id) => setOpen((o) => { const n = new Set(o); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const expandAll = () => setOpen(new Set(people.filter((p) => p.reports).map((p) => p.id)));
  // with "only off track": keep a row when it, or anyone below it, is red
  // in the tree: a person in Red (overall, or for the KPI picked), or anyone below them in Red. Worked out here from the cards,
  // not from the server's team counter, so every Red card is found.
  const bandOfP = (p) => (kpi ? bandOfPct((kv(p, kpi) || [])[2] ?? null) : p.band);
  const redMemo = new Map();
  const hasBad = (p) => {
    if (redMemo.has(p.id)) return redMemo.get(p.id);
    redMemo.set(p.id, false); // guards against a loop in the data
    const r = (!p.masked && bandOfP(p) === 'bad') || (byParent[p.id] || []).some(hasBad);
    redMemo.set(p.id, r);
    return r;
  };

  // Tree for PrimeReact's TreeTable: node.data is the person, children the people reporting to them.
  // Sorting a column sorts each level of the tree (a manager's team among themselves).
  const expanded = {};
  const toNode = (p) => {
    const kids = (byParent[p.id] || []).filter((c) => !onlyBad || hasBad(c));
    if (open.has(p.id) || (onlyBad && kids.length > 0)) expanded[p.id] = true;
    return { key: p.id, data: { ...p, people: p.name, installs: p.pct ?? p.actual, team: p.teamSize }, leaf: !p.reports, children: kids.map(toNode) };
  };
  const shownRoots = roots.filter((p) => !onlyBad || hasBad(p));
  const nodes = shownRoots.map(toNode);

  return (
    <>
      {d.message && <p className="dkm-note" style={{ marginTop: 0 }}>{d.message}</p>}
      <div className="dkt-col3">{/* one card, a quarter of the row (col-3) on large screens */}
        <Strip
          label="Team"
          items={[
            // only this card is shown on the Org chart (On track, Watch, Not doing well and No target or result are hidden)
            { label: 'People reporting to me', value: int(s.total ?? people.length) },
          ]}
        />
      </div>
      <div className="dkt-bar" style={{ marginBottom: 'var(--s3)' }}>
        <button type="button" className="dkm-more" style={{ marginTop: 0, fontWeight: view === 'tree' ? 700 : 400 }} onClick={() => setView('tree')}>Tree</button>
        <button type="button" className="dkm-more" style={{ marginTop: 0, fontWeight: view === 'table' ? 700 : 400 }} onClick={() => setView('table')}>Table</button>
        {kpiList.length > 0 && (
          <Select label="KPI" value={kpi} onChange={setKpi}
                  options={[{ id: '', label: 'All KPIs (overall)' }, ...kpiList.map((k) => ({ id: k.code, label: `${k.name} (${k.code})` }))]} />
        )}
      </div>
      {view === 'tree' ? (
        <Card title="Reporting tree" note="click + under a person to open the team under them">
          <div className="dkt-bar" style={{ marginBottom: 'var(--s3)' }}>
            <button type="button" className="dkm-more" style={{ marginTop: 0 }} onClick={expandAll}>Open All</button>
            <button type="button" className="dkm-more" style={{ marginTop: 0 }} onClick={() => setOpen(new Set())}>Close All</button>
            <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
              <input type="checkbox" checked={onlyBad} onChange={(e) => setOnlyBad(e.target.checked)} /> Only people who are not doing well (and their managers)
            </label>
          </div>
          <TreeChart roots={roots} byParent={byParent} open={open} toggle={toggle} setOpen={setOpen} onlyBad={onlyBad} setOnlyBad={setOnlyBad} hasBad={hasBad} people={people} kpi={kpi} />
        </Card>
      ) : (
      <Card title="Reporting hierarchy" note={`installs ${d.month || ''} · KPI score ${d.scoreMonth || ''} — click a person to open the team under them`}>
        <div className="dkt-bar" style={{ marginBottom: 'var(--s3)' }}>
          <button type="button" className="dkm-more" style={{ marginTop: 0 }} onClick={expandAll}>Open All</button>
          <button type="button" className="dkm-more" style={{ marginTop: 0 }} onClick={() => setOpen(new Set())}>Close All</button>
          <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
            <input type="checkbox" checked={onlyBad} onChange={(e) => setOnlyBad(e.target.checked)} /> Only people who are not doing well (and their managers)
          </label>
        </div>
        <div className="dkm-tbl-wrap">
          <TreeTable value={nodes} expandedKeys={expanded} onToggle={(e) => setOpen(new Set(Object.keys(e.value || {})))}
                     className="dkm-prime" tableClassName="dkm-tbl" sortMode="single" removableSort
                     emptyMessage={<p className="dkm-empty">Nobody is off track.</p>}>
            <Column header="Person" field="people" sortable expander headerClassName="" bodyStyle={{ whiteSpace: 'nowrap' }} body={({ data: p }) => (
              <>
                <span title={WORD[p.band]} style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 5, background: COLOR[p.band], marginRight: 8 }} />
                <b>{p.name}</b> <span className="sub" style={{ display: 'inline' }}>{p.roleLabel} · {p.id}</span>
              </>
            )} />
            <Column header="Area" field="area" sortable body={({ data: p }) => p.area || <span className="dkm-muted">No area assigned</span>} />
            <Column header="Installs vs Target" field="installs" sortable alignHeader="right" headerClassName="num" bodyClassName="num" bodyStyle={{ minWidth: 150 }} body={({ data: p }) => (
              p.plan == null && p.actual == null ? <span className="dkm-muted">–</span> : (
                <span>{p.actual == null ? '–' : int(p.actual)} of {p.plan == null ? 'no target' : int(p.plan)}
                  {p.pct != null && <Meter value={Math.min(p.pct, 100)} tone={toneOfPct(p.pct)} label={pct(p.pct, 1)} />}
                </span>
              )
            )} />
            {kpi && (
              <Column header={kpiName || 'KPI'} field="people" alignHeader="right" headerClassName="num" bodyClassName="num" bodyStyle={{ minWidth: 150 }} body={({ data: p }) => {
                const k = kv(p, kpi);
                return k ? <span>{k[0] == null ? '–' : num(k[0], 1)}{k[1] != null ? ` of ${num(k[1], 1)}` : ''}<Meter value={Math.min(k[2], 100)} tone={toneOfPct(k[2])} label={pct(k[2], 1)} /></span>
                  : <span className="dkm-muted">–</span>;
              }} />
            )}
            <Column header="KPI Score" field="score" sortable alignHeader="right" headerClassName="num" bodyClassName="num" bodyStyle={{ minWidth: 110 }} body={({ data: p }) => (
              p.score == null ? <span className="dkm-muted">–</span> : (
                <span>{pct(p.score, 0)}<span className="sub" style={{ display: 'block' }}>{p.kpis} KPIs{p.weakKpis ? ` · ${p.weakKpis} under 60%` : ''}</span></span>
              )
            )} />
            <Column header="Team Below" field="team" sortable alignHeader="right" headerClassName="num" bodyClassName="num" body={({ data: p }) => (
              p.teamSize ? (
                <span>{int(p.teamSize)}{p.teamOffTrack ? <span style={{ color: COLOR.bad }}> · {int(p.teamOffTrack)} off track</span> : <span className="sub" style={{ display: 'inline' }}> · all fine</span>}</span>
              ) : <span className="dkm-muted">–</span>
            )} />
            <Column header="Phone" field="phone" sortable body={({ data: p }) => p.phone || <span className="dkm-muted">–</span>} />
          </TreeTable>
        </div>
      </Card>
      )}
    </>
  );
}



