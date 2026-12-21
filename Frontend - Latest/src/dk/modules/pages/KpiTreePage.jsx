import React, { useEffect, useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { ChevronDown, ChevronRight, ShieldCheck } from 'lucide-react';
import { api } from '../../../services/api';
import KpiOrgChart from './KpiOrgChart';
import { Page, Spinner, Card, Strip, Pill, Meter, Table, Seg, Select, num, int, pct, toneOfPct } from '../kit';

/**
 * KPI tree from our own database: the published KPIs in the KPI Library that the KPI Access Master gives the
 * signed-in user (GET /kpis/my-tree). A KPI with no access is not sent by the server, so it never shows here.
 * Figures are the KPI Library engine's results for the month; "No result yet" until its Data APIs are mapped.
 */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function lastMonths(n = 6) {
  const d = new Date();
  return Array.from({ length: n }, (_, i) => {
    const x = new Date(d.getFullYear(), d.getMonth() - i, 1);
    return { id: `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`, label: `${MONTHS[x.getMonth()]} ${x.getFullYear()}` };
  });
}
const fig = (v, unit) => (v == null ? '–' : unit === '%' ? pct(v * (Math.abs(v) <= 1 ? 100 : 1)) : unit === 'INR' ? `₹${num(v, 0)}` : num(v, Math.abs(+v) < 100 ? 2 : 0));
const AGG = { SUM: 'Sum', AVERAGE: 'Average', FIRST: 'Opening (first period)', LAST: 'As on date', RATIO_OF_SUMS: 'Formula based', NONE: '–' };
const btn = { border: 0, background: 'none', color: 'var(--info)', font: 'inherit', fontWeight: 600, cursor: 'pointer', padding: '2px 0' };

export default function KpiTreePage({ module }) {
  const months = useMemo(() => lastMonths(), []);
  const [period, setPeriod] = useState(startMonth(months));
  const [state, setState] = useState({ loading: true, data: null, error: null });
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    api.req('GET', `/kpis/my-tree?period=${period}`)
      .then((data) => live && setState({ loading: false, data, error: null }))
      .catch((e) => live && setState({ loading: false, data: null, error: e.message || 'Could not load your KPIs' }));
    return () => { live = false; };
  }, [period]);
  const d = state.data;
  return (
    <Page
      title={module?.label || 'KPI tree'}
      sub={d ? `${d.scope === 'all' ? 'Every KPI in the KPI Library' : `The KPIs given to ${d.viewer?.designation_name || d.viewer?.designation || 'you'}`} · ${months.find((m) => m.id === period)?.label || period}` : 'Your KPIs from the KPI Library'}
      tools={<Select label="Month" options={months} value={period} onChange={setPeriod} />}
      sample={false}
    >
      {state.error && !d ? <div className="dk-err">{state.error}</div>
        : !d ? <Spinner />
          : <Body d={d} />}
    </Page>
  );
}

function Body({ d }) {
  const kpis = d.kpis || [];
  const names = d.role_names || {};
  const kids = useMemo(() => {
    const m = new Map();
    kpis.forEach((k) => {
      const p = k.parent && k.parent !== k.code ? k.parent : null;
      if (!m.has(p)) m.set(p, []);
      m.get(p).push(k);
    });
    return m;
  }, [kpis]);
  const roots = kids.get(null) || [];
  const [open, setOpen] = useState(() => new Set(roots.map((k) => k.code)));
  const [view, setView] = useState('tree');

  const withFig = kpis.filter((k) => k.performance != null);
  // weighted by the KPI weightage set for the signed-in person (kpi_person_weight); plain average only when no weights exist
  const weighted = withFig.filter((k) => k.weight > 0);
  const wSum = weighted.reduce((a, k) => a + k.weight, 0);
  const avg = weighted.length && wSum > 0 ? weighted.reduce((a, k) => a + k.performance * k.weight, 0) / wSum
    : withFig.length ? withFig.reduce((a, k) => a + k.performance, 0) / withFig.length : null;
  const below = withFig.filter((k) => toneOfPct(k.performance) === 'red').length;
  const toggle = (c) => setOpen((s) => { const n = new Set(s); if (n.has(c)) n.delete(c); else n.add(c); return n; });

  const rows = [];
  const seen = new Set();
  const walk = (list, depth) => list.forEach((k) => {
    if (seen.has(k.code)) return;
    seen.add(k.code);
    const ch = kids.get(k.code) || [];
    rows.push({ k, depth, ch: ch.length });
    if (ch.length && open.has(k.code)) walk(ch, depth + 1);
  });
  walk(roots, 0);

  if (!kpis.length) {
    return (
      <Card>
        <p className="dkm-empty" style={{ padding: 0 }}>
          No KPIs are given to {d.viewer?.designation_name || 'your designation'} yet. An administrator gives KPIs in Setup › KPI Access Master.
        </p>
      </Card>
    );
  }

  return (
    <div className="dkm-grid">
      <div className="dkm-sample" role="note">
        <ShieldCheck size={16} aria-hidden="true" style={{ flex: 'none', marginTop: 1, color: 'var(--info)' }} />
        <span>
          <b>From the KPI Library.</b>{' '}
          {d.scope === 'all'
            ? `You see all ${d.total_in_library} published KPIs.`
            : `You see the ${kpis.length} KPIs the KPI Access Master gives you; the others in the library are hidden.`}
          {' '}Figures appear once the KPI's data sources are connected and results are calculated.
        </span>
      </div>

      <Strip label="KPI tree summary" items={[
        { label: 'Your KPIs', value: int(kpis.length), sub: d.scope === 'all' ? 'all in the library' : `of ${int(d.total_in_library)} in the library` },
        { label: 'In scorecard', value: int(kpis.filter((k) => k.in_scorecard).length), sub: `${int(kpis.filter((k) => !k.in_scorecard).length)} supporting` },
        { label: 'With results', value: int(withFig.length), sub: withFig.length ? null : 'none calculated yet' },
        { label: 'Average performance', value: pct(avg), tone: toneOfPct(avg), sub: weighted.length ? 'weighted by KPI weightage' : withFig.length ? 'no weightage set, plain average' : null },
        { label: 'Under 75%', value: int(below), tone: 'red' },
      ]} />

      <Card title={d.scope === 'all' ? 'All KPIs' : 'My KPIs'} note={d.viewer?.name}
        right={<Seg label="View" options={[{ id: 'tree', label: 'Tree' }, { id: 'outline', label: 'Outline' }, { id: 'table', label: 'Table' }]} value={view} onChange={setView} />}>
        {view === 'tree' ? (
          <>
            <KpiOrgChart roots={roots} kids={kids} open={open} setOpen={setOpen} fig={fig} />
          </>
        ) : view === 'outline' ? (
          <ul className="dkm-list">
            {rows.map(({ k, depth, ch }) => <Node key={k.code} k={k} depth={depth} ch={ch} isOpen={open.has(k.code)} onToggle={() => toggle(k.code)} names={names} />)}
          </ul>
        ) : (
          <Table rows={kpis} rowKey={(k) => k.code} columns={[
            { key: 'code', label: 'Code', render: (k) => <b>{k.code}</b> },
            { key: 'name', label: 'KPI', render: (k) => <>{k.name}{k.definition && <span className="sub">{k.definition}</span>}</> },
            { key: 'category', label: 'Category', render: (k) => k.category || '–' },
            { key: 'parent_code', label: 'Part of', render: (k) => k.parent_code || '–' },
            { key: 'unit', label: 'UOM' },
            { key: 'polarity', label: 'Polarity', render: (k) => k.polarity || '–' },
            { key: 'plan', label: 'Target', num: true, render: (k) => (
              <span title={k.target_set_by ? `Set by ${k.target_set_by.name}${k.target_set_by.source === 'DUMMY' ? ' (sample target)' : ''}` : undefined}>
                {fig(k.plan, k.unit)}
                {k.target_set_by && <span className="dkm-muted" style={{ display: 'block', fontSize: 'var(--t-caption)' }}>by {k.target_set_by.name}</span>}
              </span>
            ) },
            { key: 'own_plan', label: 'My plan', num: true, render: (k) => (k.own_plan == null ? <span className="dkm-muted">–</span> : fig(k.own_plan, k.unit)) },
            { key: 'actual', label: 'Actual', num: true, render: (k) => fig(k.actual, k.unit) },
            { key: 'performance', label: 'Performance', num: true, render: (k) => (k.performance == null ? <span className="dkm-muted">No result yet</span> : <Pill tone={toneOfPct(k.performance)}>{pct(k.performance)}</Pill>) },
            { key: 'roles', label: 'Given to', sort: (k) => (k.roles || []).join(','), render: (k) => (k.roles || []).join(', ') || '–' },
          ]} />
        )}
      </Card>
    </div>
  );
}

function Node({ k, depth, ch, isOpen, onToggle, names }) {
  const p = k.performance;
  return (
    <li style={{ paddingLeft: Math.min(depth, 6) * 20, flexWrap: 'wrap' }}>
      <span style={{ width: 20, flex: 'none', paddingTop: 2 }}>
        {ch > 0 && (
          <button type="button" onClick={onToggle} aria-expanded={isOpen} aria-label={`${isOpen ? 'Collapse' : 'Expand'} ${k.name}`} style={btn}>
            {isOpen ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
          </button>
        )}
      </span>
      <div className="grow">
        <b style={{ overflowWrap: 'anywhere' }}><span className="dkm-muted dkm-small">{k.code}</span> {k.name}{ch > 0 && <span className="dkm-muted dkm-small"> · {ch} part{ch > 1 ? 's' : ''}</span>}</b>
        {k.definition && <span>{k.definition}</span>}
        <span>
          {[k.category, k.unit && `unit ${k.unit}`, k.polarity, (k.ll != null || k.ul != null) && `limits ${num(k.ll, 2)}–${num(k.ul, 2)}`,
            k.h_agg && `over time: ${AGG[k.h_agg] || k.h_agg}`, k.v_agg && `up the hierarchy: ${AGG[k.v_agg] || k.v_agg}`].filter(Boolean).join(' · ')}
        </span>
        {k.formula && <span style={{ overflowWrap: 'anywhere' }}>Formula: <code style={{ fontSize: 'var(--t-caption)', overflowWrap: 'anywhere' }}>{k.formula}</code></span>}
        <span>{p != null ? `Target ${fig(k.plan, k.unit)} · Actual ${fig(k.actual, k.unit)}` : k.plan != null ? `Target ${fig(k.plan, k.unit)} · no actual yet` : 'No result calculated for this month yet'}</span>
        {k.target_set_by && <span>Target set by {k.target_set_by.name}{k.target_set_by.source === 'DUMMY' ? ' (sample)' : ''}</span>}
        {k.own_plan != null && <span>My plan {fig(k.own_plan, k.unit)}</span>}
        <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 4 }}>
          {k.in_scorecard ? <Pill tone="info">In Scorecard</Pill> : <Pill>Supporting KPI</Pill>}
          {(k.roles || []).map((r) => <Pill key={r} title={names[r] || r}>{r}</Pill>)}
        </span>
      </div>
      <div style={{ flex: '0 1 140px', minWidth: 90 }}>
        {p != null ? <Meter value={p} tone={toneOfPct(p)} label={pct(p)} /> : <span className="dkm-muted dkm-small">–</span>}
      </div>
    </li>
  );
}

/** One KPI as a card, its parts below it on a connector line (like an organisation chart). */
function OrgNode({ k, kids, open, toggle, names, seen }) {
  if (seen.has(k.code)) return null;
  const mine = (kids.get(k.code) || []).filter((c) => !seen.has(c.code));
  const isOpen = open.has(k.code);
  const next = new Set(seen).add(k.code);
  const p = k.performance;
  return (
    <div className="kt-node">
      <div className="kt-card" data-tone={p == null ? 'none' : toneOfPct(p)}>
        <span className="kt-badge" aria-hidden="true">{k.code.replace(/^GEN_/, '')}</span>
        <div className="kt-main">
          <b>{k.name}</b>
          <span className="kt-sub">{[k.code, k.unit, k.in_scorecard ? 'In scorecard' : 'Supporting'].filter(Boolean).join(' · ')}</span>
          <span className="kt-sub">{p != null ? `Target ${fig(k.plan, k.unit)} · Actual ${fig(k.actual, k.unit)}` : 'No result for this month yet'}</span>
          {(k.roles || []).length > 0 && <span className="kt-sub" title={(k.roles || []).map((r) => names[r] || r).join(', ')}>{(k.roles || []).join(' · ')}</span>}
        </div>
        <div className="kt-side">
          {p != null ? <Pill tone={toneOfPct(p)}>{pct(p)}</Pill> : <span className="dkm-muted dkm-small">–</span>}
          {mine.length > 0 && (
            <button type="button" className="kt-count" onClick={() => toggle(k.code)} aria-expanded={isOpen}
                    aria-label={`${isOpen ? 'Hide' : 'Show'} ${mine.length} parts of ${k.name}`}>
              {isOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}{mine.length}
            </button>
          )}
        </div>
      </div>
      {mine.length > 0 && isOpen && (
        <div className="kt-kids">
          {mine.map((c) => <OrgNode key={c.code} k={c} kids={kids} open={open} toggle={toggle} names={names} seen={next} />)}
        </div>
      )}
    </div>
  );
}
