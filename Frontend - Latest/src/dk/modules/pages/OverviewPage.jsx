import React, { useEffect, useRef, useState } from 'react';
import { useDk, slug } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Rag, Meter, Spark, Table, Seg, int, num, pct, money, day, words, tone, toneOfPct } from '../kit';
import { titleCase } from '../../../lib/titleCase';
import PeriodStepper, { atName } from '../../PeriodStepper';

const PERIODS = [
  { id: 'day', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'MTD' },
  { id: 'quarter', label: 'QTD' },
  { id: 'ytd', label: 'Year' },
];

/** Good meters a day as a line: numbers on the Y axis, the timeline on the X axis, a hover on each point.
 *  The drawing takes the real size of its box (half a row or the full row, and the card's stretched height),
 *  so the labels keep their size; the SVG is absolutely placed, so it never pushes the card taller. */
function TrendGraph({ rows }) {
  const [hot, setHot] = useState(null);
  const box = useRef(null);
  const [size, setSize] = useState({ w: 640, h: 240 });
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(([e]) => {
      const w = Math.round(e.contentRect.width), hh = Math.round(e.contentRect.height);
      if (w > 0) setSize((s) => (s.w === Math.max(280, w) && s.h === Math.max(180, hh) ? s : { w: Math.max(280, w), h: Math.max(180, hh) }));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const W = size.w, H = size.h, L = 46, R = 14, T = 14, B = 34;
  const vals = rows.map((r) => Number(r.good) || 0);
  const max = Math.max(...vals, 1);
  const mag = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * mag).find((s) => max / s <= 5) || mag * 10);
  const top = Math.ceil(max / step) * step;
  const x = (i) => L + (rows.length > 1 ? (i / (rows.length - 1)) * (W - L - R) : (W - L - R) / 2);
  const y = (v) => T + (1 - v / top) * (H - T - B);
  const ticks = [];
  for (let v = 0; v <= top + 1e-9; v += step) ticks.push(v);
  const every = Math.max(1, Math.ceil(rows.length / Math.max(3, Math.floor((W - L - R) / 70))));
  const h = hot != null ? rows[hot] : null;
  return (
    <div ref={box} style={{ position: 'relative', minWidth: 0, flex: '1 1 auto', minHeight: 180 }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block' }} role="img" aria-label="Good meters a day" onMouseLeave={() => setHot(null)}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line, #8884)" strokeWidth="1" />
            <text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">{int(v)}</text>
          </g>
        ))}
        <polyline points={vals.map((v, i) => `${x(i)},${y(v)}`).join(' ')} fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinejoin="round" />
        {rows.map((r, i) => (
          <g key={r.d}>
            {i % every === 0 && <text x={x(i)} y={H - 12} textAnchor="middle" fontSize="11" fill="var(--muted)">{day(r.d).replace(/ \d{4}$/, '')}</text>}
            <circle cx={x(i)} cy={y(vals[i])} r={hot === i ? 5 : 3} fill="var(--accent)" />
            <circle cx={x(i)} cy={y(vals[i])} r="12" fill="transparent" style={{ cursor: 'pointer' }} onMouseEnter={() => setHot(i)} onFocus={() => setHot(i)} tabIndex={0} aria-label={`${day(r.d)}: ${int(r.good)} good meters`} />
          </g>
        ))}
      </svg>
      {h && (
        <div className="dkm-small" role="tooltip" style={{ position: 'absolute', left: `${(x(hot) / W) * 100}%`, top: `${(y(vals[hot]) / H) * 100}%`, transform: 'translate(-50%, -125%)', padding: '4px 8px', borderRadius: 8, background: 'var(--ink)', color: 'var(--bg, #fff)', whiteSpace: 'nowrap', pointerEvents: 'none' }}>
          <b>{day(h.d)}</b>: {int(h.good)} good meters
        </div>
      )}
    </div>
  );
}

/** A card that fills its grid cell (both cards of a row get the same height) and lays its body out as a column. */
const FILL = { display: 'flex', flexDirection: 'column', height: '100%', minWidth: 0 };
const ROWS = 5;   // rows a page in Top technicians (and the Trend table), so the two cards stay level

function TrendCard({ trend, empty, resetKey }) {
  const [tab, setTab] = useState('graph');
  return (
    <Card style={FILL} title="Trend" note={trend.length ? `good meters, ${trend.length} days` : null}
      right={trend.length ? <Seg label="Trend view" options={[{ id: 'graph', label: 'Graph' }, { id: 'table', label: 'Table' }]} value={tab} onChange={setTab} /> : null}>
      {!trend.length ? <p className="dkm-empty">{empty}</p> : tab === 'graph'
        ? <TrendGraph rows={trend} />
        : (
          <Table key={resetKey} rows={trend} pageSize={ROWS} initialSort={{ key: 'd', dir: 'desc' }} empty={empty} columns={[
            { key: 'd', label: 'Day', render: (r) => day(r.d) },
            { key: 'good', label: 'Good', num: true, render: (r) => int(r.good) },
            { key: 'gpt', label: 'Good / tech', num: true, render: (r) => num(r.gpt, 2) },
            { key: 'attendance', label: 'Attendance', num: true, render: (r) => pct(r.attendance) },
            { key: 'present', label: 'Present', num: true, render: (r) => int(r.present) },
          ]} />
        )}
    </Card>
  );
}

const CLIP = { display: 'block', maxWidth: 170, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };

function StarsCard({ stars, rule, empty, resetKey }) {
  return (
    <Card style={FILL} title="Top technicians" note={rule ? `ranked over ${int(rule.days)}+ working days` : null}>
      {/* Table pages ROWS at a time (Prev / Next, "1–5 of N"); key = period + area, so it goes back to page 1 */}
      <Table key={resetKey} rows={stars} pageSize={ROWS} initialSort={{ key: 'gpt', dir: 'desc' }} empty={empty} columns={[
        { key: 'name', label: 'Technician', render: (r) => {
          const subLine = [r.id, r.agency].filter(Boolean).join(' · ');
          return <span style={{ display: 'block', minWidth: 0 }}><b style={CLIP} title={r.name}>{r.name}</b><span className="sub" style={CLIP} title={subLine}>{subLine}</span></span>;
        } },
        { key: 'zone', label: 'Area', sort: (r) => [r.state, r.circle, r.zone].filter(Boolean).join(' › '), render: (r) => {
          const a = [r.state, r.circle, r.zone].filter(Boolean).join(' › ') || '–';
          return <span style={{ ...CLIP, maxWidth: 150 }} title={a}>{a}</span>;
        } },
        { key: 'good', label: 'Good', num: true, render: (r) => int(r.good) },
        { key: 'gpt', label: 'Good / day', num: true, render: (r) => num(r.gpt, 2) },
        { key: 'days', label: 'Days', num: true, render: (r) => int(r.days) },
      ]} />
    </Card>
  );
}
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const SEV_TONE = { high: 'red', crit: 'red', critical: 'red', med: 'amber', medium: 'amber', low: 'info' };
const gptTone = (gpt, target) => (gpt == null || !target ? 'none' : toneOfPct((gpt / target) * 100));
const neg = (v) => (v == null || Number.isNaN(+v) ? null : -v);
const sign = (v, digits = 0) => (v == null || Number.isNaN(+v) ? '' : `${+v > 0 ? '+' : ''}${num(v, digits)}`);

/** "+119 vs prev" with a tone; lowerBetter flips the colour. */
function change(now, prev, { digits = 0, unit = '', lowerBetter = false } = {}) {
  if (now == null || prev == null) return { sub: null, tone: 'none' };
  const d = +now - +prev;
  const up = lowerBetter ? d < 0 : d > 0;
  return { sub: `${sign(d, digits)}${unit} vs prev (${num(prev, digits)})`, up, d };
}

function Kv({ items }) {
  const shown = items.filter((x) => x && x[1] != null && x[1] !== '');
  if (!shown.length) return <p className="dkm-empty">No data yet: this section is not connected to a data source.</p>;
  return (
    <dl className="dkm-kv">
      {shown.map(([k, v, cls]) => <div key={k}><dt>{titleCase(k)}</dt><dd className={cls || ''}>{v}</dd></div>)}
    </dl>
  );
}

function View({ d, level, onDrill }) {
  // "Installed": the WFM install count, or the good meters when the count is not reported (else the card shows a dash)
  const k = { ...obj(d.kpis) }, p = { ...obj(d.prev) };
  if (k.installs == null) k.installs = k.good;
  if (p.installs == null) p.installs = p.good;
  const target = k.target;
  // A tile only when the backend sends a value for it: no blank "–" boxes (go-live, SLA ... are not recorded yet).
  const kpiItem = (label, key, fmt, opts = {}) => {
    if (k[key] == null || Number.isNaN(+k[key])) return null;
    const c = change(k[key], p[key], opts);
    const t = opts.tone || (c.d == null || c.d === 0 ? 'none' : c.up ? 'green' : 'red');
    // no line under the number (not counted, per day, vs previous period): the card shows its figure only
    return { label, value: fmt(k[key]), sub: null, tone: t };
  };
  const has = (o, keys) => keys.some((x) => o[x] != null && !(Array.isArray(o[x]) && !o[x].length));
  const ch = arr(d.children);
  const drillable = level !== 'circle' && ['state', 'project', 'circle'].includes(d.childLevel);
  const wf = obj(d.waterfall);
  const cap = wf.capacity || 0;
  const trend = arr(d.trend);
  const stars = arr(d.stars);
  const per = obj(d.period);
  const perLabel = String(per.label || 'this period').replace(/^[^:]+:\s*/, '');
  const resetKey = `${per.id}|${per.from}|${per.to}|${level}|${obj(d.node).name || ''}`;
  const amT = obj(obj(d.amisp).totals);
  const amP = arr(obj(d.amisp).projects);
  const exc = arr(d.exceptions), excC = obj(d.exceptionCounts);
  const dq = obj(d.dataQuality);
  const run = obj(d.run);
  const nw = obj(run.nextWeek), hi = obj(run.hindrances), mo = obj(run.money), lg = obj(run.league);
  // a card only when it has figures (these sections come from uploaded page data; most scopes have none)
  const showNw = has(nw, ['plan', 'achievable', 'gap', 'short', 'atRisk']) || Object.keys(obj(nw.byConstraint)).length > 0;
  const showHi = has(hi, ['open', 'metersBlocked', 'oldestDays', 'escalated', 'overdue', 'unowned']);
  const showMo = has(mo, ['billing', 'collection', 'collectionShare', 'outstanding', 'costPerGoodMeter']);
  const showLg = has(lg, ['levelLabel', 'level', 'cohorts', 'ranked', 'notRanked', 'drawn', 'reason']) || arr(lg.warnings).length > 0;
  const comp = obj(d.completeness);
  const msgs = [...arr(comp.banners), ...arr(comp.sentences)].map((x) => (typeof x === 'string' ? x : x?.text)).filter(Boolean);
  const childName = words(d.childLevel || 'area');
  // At the top level the children ARE the projects: one merged table (breakdown + plan/run-rate columns), not two.
  const projRows = arr(d.projects);
  const merged = d.childLevel === 'project' && projRows.length > 0;
  const byName = new Map(projRows.map((r) => [r.name, r]));
  const rows = merged ? ch.map((c) => ({ ...c, pj: byName.get(c.name || c.key) || {} })) : ch;
  const hasForecast = projRows.some((r) => r.forecast);
  const pjCols = merged ? [
    { key: 'required', label: 'Required', num: true, sort: (r) => r.pj.required, render: (r) => <span className={r.pj.runRate != null && r.pj.required != null ? (r.pj.runRate >= r.pj.required ? 'dkm-t-good' : 'dkm-t-bad') : ''}>{int(r.pj.required)}</span> },
    { key: 'runRate', label: 'Run rate', num: true, sort: (r) => r.pj.runRate, render: (r) => int(r.pj.runRate) },
    hasForecast ? { key: 'forecast', label: 'Forecast', sort: (r) => r.pj.forecast, render: (r) => <>{day(r.pj.forecast)}<span className="sub">end {day(r.pj.end)}{r.pj.daysLate ? `, ${r.pj.daysLate} days late` : ''}</span></> } : null,
    { key: 'status', label: 'Status', sort: (r) => r.pj.status?.label, render: (r) => <Rag value={r.pj.status?.state}>{r.pj.status?.label || words(r.pj.status?.state || '–')}</Rag> },
    { key: 'note', label: 'Note', render: (r) => <span className="dkm-small" style={{ display: 'block', minWidth: 220 }}>{r.pj.note || '–'}</span> },
  ].filter(Boolean) : [];

  return (
    <>
      <Strip label="KPIs against the previous period" items={[
        // "Installs" = every WFM row; "Good meters" = the ones counted (the Actual on Today, My KPIs and the scorecards)
        kpiItem('Installs', 'installs', int, { extra: k.good != null && k.installs != null && k.installs > k.good ? `${int(k.installs - k.good)} not counted` : null }),
        // the Plan, Target and Acceptance tiles are hidden on Overview
        kpiItem('Good meters', 'good', int, { extra: k.goodPerDay != null ? `${int(k.goodPerDay)}/day` : null }),
        kpiItem('Good per technician', 'gpt', (v) => num(v, 2), { digits: 2, tone: gptTone(k.gpt, target), extra: target != null ? `target ${num(target)}` : null }),
        kpiItem('Attendance', 'attendance', (v) => pct(v), { digits: 1, unit: ' pts', extra: k.present != null ? `${int(k.present)} of ${int(k.rostered)}` : null }),
        kpiItem('Go-live', 'goLive', (v) => pct(v), { digits: 1, unit: ' pts' }),
        kpiItem('Visit success', 'visitSuccess', (v) => pct(v), { digits: 1, unit: ' pts' }),
        kpiItem('SLA', 'sla', (v) => pct(v), { digits: 1, unit: ' pts' }),
        kpiItem('Pending', 'pending', int, { lowerBetter: true, extra: k.revisits != null ? `${int(k.revisits)} revisits` : null }),
        // the "Overall" RAG tile was removed on request
      ]} />

      <Card title={`${childName}s`} note={drillable ? 'tap a row to open it' : null}>
        <Table rows={rows} onRow={drillable ? (r) => onDrill(r.name || r.key) : undefined}
          initialSort={{ key: 'good', dir: 'desc' }}
          columns={[
            { key: 'name', label: childName, render: (r) => <b>{r.name || r.key}</b> },
            { key: 'good', label: 'Good', num: true, sort: (r) => r.kpis?.good, render: (r) => int(r.kpis?.good) },
            { key: 'installs', label: 'Installs', num: true, sort: (r) => r.kpis?.installs, render: (r) => int(r.kpis?.installs) },
            { key: 'plan', label: 'Plan', num: true, sort: (r) => r.kpis?.plan, render: (r) => int(r.kpis?.plan) },
            { key: 'ppct', label: '% of plan', num: true, sort: (r) => r.kpis?.pct, render: (r) => pct(r.kpis?.pct) },
            { key: 'gpt', label: 'Good / tech', num: true, sort: (r) => r.kpis?.gpt, render: (r) => <span className={`dkm-t-${{ green: 'good', amber: 'warn', red: 'bad' }[gptTone(r.kpis?.gpt, r.kpis?.target)] || ''}`}>{num(r.kpis?.gpt, 2)}</span> },
            { key: 'attendance', label: 'Attendance', num: true, sort: (r) => r.kpis?.attendance, render: (r) => pct(r.kpis?.attendance) },
            { key: 'acceptance', label: 'Acceptance', num: true, sort: (r) => r.kpis?.acceptance, render: (r) => pct(r.kpis?.acceptance) },
            { key: 'rag', label: 'RAG', render: (r) => <Rag value={r.rag} /> },
            ...pjCols,
          ]} />
      </Card>

      {/* Trend and Top technicians: always one row, half width each (stacked on small screens), the same height;
          when the period has no figures each says so instead of disappearing. */}
      <div className="dkm-grid c2" style={{ alignItems: 'stretch' }}>
        <TrendCard trend={trend} resetKey={resetKey}
          empty={`No good meters reported for ${perLabel} yet.${d.latest ? ` Newest figures: ${day(d.latest)}.` : ''}`} />
        <StarsCard stars={stars} rule={d.starsRule} resetKey={resetKey}
          empty={`No technician has ${int(obj(d.starsRule).days || 5)}+ working days in ${perLabel} yet.`} />
      </div>
      {cap > 0 && <div>
        {cap > 0 && <Card title="Where capacity went" note={`of ${int(cap)}`}>
          {[
            ['Capacity', wf.capacity, 'info'],
            ['Absent', neg(wf.absent), 'red'],
            ['Productivity', neg(wf.productivity), 'amber'],
            wf.aboveTarget ? ['Above Target', wf.aboveTarget, 'green'] : null,
            ['Failed Visits', neg(wf.failed), 'red'],
            ['Not Counted', neg(wf.notCounted), 'amber'],
            ['Good Meters', wf.good, 'green'],
          ].filter((x) => x && x[1] != null && !Number.isNaN(x[1])).map(([label, v, t]) => (
            <div key={label} style={{ marginBottom: 10 }}>
              <div className="dkm-small" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{label}</span><b>{v == null || Number.isNaN(v) ? '–' : `${v < 0 ? '−' : ''}${int(Math.abs(v))}`}</b>
              </div>
              <Meter value={v == null || Number.isNaN(v) ? null : Math.abs(v)} max={cap} tone={t} label={pct((Math.abs(v || 0) / cap) * 100, 0)} />
            </div>
          ))}
        </Card>}
      </div>}

      {!merged && projRows.length > 0 && <Card title="Projects">
        <Table rows={arr(d.projects)} columns={[
          { key: 'name', label: 'Project', render: (r) => <><b>{r.name}</b>{r.partial ? <span className="sub">partial data</span> : null}</> },
          { key: 'scope', label: d.projectsScopeLabel || 'Scope', num: true, render: (r) => int(r.scope) },
          { key: 'done', label: 'Done', num: true, render: (r) => int(r.done) },
          { key: 'pct', label: d.projectsScopeLabel ? '% of plan' : 'Done %', render: (r) => <div style={{ minWidth: 120 }}><Meter value={r.pct} tone={tone(r.status?.state)} /></div> },
          { key: 'runRate', label: 'Run rate', num: true, render: (r) => int(r.runRate) },
          { key: 'required', label: 'Required', num: true, render: (r) => <span className={r.runRate != null && r.required != null ? (r.runRate >= r.required ? 'dkm-t-good' : 'dkm-t-bad') : ''}>{int(r.required)}</span> },
          { key: 'forecast', label: 'Forecast', render: (r) => <>{day(r.forecast)}<span className="sub">end {day(r.end)}{r.daysLate ? `, ${r.daysLate} days late` : ''}</span></> },
          { key: 'status', label: 'Status', sort: (r) => r.status?.label, render: (r) => <Rag value={r.status?.state}>{r.status?.label || words(r.status?.state || '–')}</Rag> },
          { key: 'note', label: 'Note', render: (r) => <span className="dkm-small" style={{ display: 'block', minWidth: 220 }}>{r.note || '–'}</span> },
        ]} />
      </Card>}

      {/* the Highlights card is hidden on Overview */}
      {false && arr(d.highlights).length > 0 && <Card title="Highlights">
        <ul className="dkm-list">
          {arr(d.highlights).map((h, i) => (
            <li key={i}>
              <Pill tone={h.tone === 'info' ? 'info' : tone(h.tone)}>{h.tone === 'bad' ? 'Problem' : h.tone === 'warn' ? 'Watch' : h.tone === 'good' ? 'Good' : 'Note'}</Pill>
              <div className="grow">{h.text}</div>
            </li>
          ))}
        </ul>
      </Card>}

      {(exc.length > 0 || excC.total != null) && <Card title="Exceptions" note={`${int(excC.total ?? exc.length)} total · ${int(excC.unowned)} unowned · ${int(excC.overdue)} overdue · ${int(excC.closed)} closed`}>
        <Table rows={exc} columns={[
          { key: 'sev', label: 'Severity', render: (r) => <Pill tone={SEV_TONE[r.sev] || tone(r.sev)}>{words(r.sev || '–')}</Pill> },
          { key: 'title', label: 'Exception', render: (r) => <span style={{ display: 'block', minWidth: 220 }}><b>{r.title}</b><span className="sub">{r.detail}</span></span> },
          { key: 'where', label: 'Where' },
          { key: 'daysOpen', label: 'Days open', num: true, render: (r) => int(r.daysOpen) },
          { key: 'owner', label: 'Owner', render: (r) => r.owner || <span className="dkm-muted">None</span> },
          { key: 'status', label: 'Status', render: (r) => <Pill tone={r.overdue ? 'red' : r.closed ? 'green' : tone(r.status)}>{r.overdue ? 'Overdue' : words(r.status || '–')}</Pill> },
        ]} />
      </Card>}

      {(showNw || showHi || showMo || showLg) && <div className="dkm-grid c2">
        {showNw && <Card title="Next week" note={nw.week ? `from ${day(nw.week)}` : null}>
          <Kv items={[
            ['Plan', nw.plan != null ? int(nw.plan) : null],
            ['Achievable', nw.achievable != null ? int(nw.achievable) : null],
            ['Gap', nw.gap != null ? int(nw.gap) : null, nw.gap > 0 ? 'dkm-t-bad' : ''],
            ['Areas short', nw.short != null ? int(nw.short) : null],
            ['At risk', nw.atRisk != null ? int(nw.atRisk) : null, nw.atRisk ? 'dkm-t-warn' : ''],
            ...Object.entries(obj(nw.byConstraint)).map(([c, n]) => [`Short of ${c}`, `${int(n)} areas`]),
          ]} />
        </Card>}
        {showHi && <Card title="Hindrances">
          <Kv items={[
            ['Open', hi.open != null ? int(hi.open) : null],
            ['Meters blocked', hi.metersBlocked != null ? int(hi.metersBlocked) : null, hi.metersBlocked ? 'dkm-t-bad' : ''],
            ['Oldest', hi.oldestDays != null ? `${int(hi.oldestDays)} days` : null],
            ['Escalated', hi.escalated != null ? int(hi.escalated) : null],
            ['Overdue', hi.overdue != null ? int(hi.overdue) : null, hi.overdue ? 'dkm-t-bad' : ''],
            ['Unowned', hi.unowned != null ? int(hi.unowned) : null, hi.unowned ? 'dkm-t-warn' : ''],
          ]} />
        </Card>}
        {showMo && <Card title="Money" note={mo.month ? day(mo.month) : null}>
          <Kv items={[
            ['Billing', mo.billing != null ? money(mo.billing) : null],
            ['Collection', mo.collection != null ? money(mo.collection) : null],
            ['Collected share', mo.collectionShare != null ? pct(mo.collectionShare, 1, mo.collectionShare <= 1) : null],
            ['Outstanding', mo.outstanding != null ? money(mo.outstanding) : null],
            ['Cost per good meter', mo.costPerGoodMeter != null ? money(mo.costPerGoodMeter) : null],
          ]} />
        </Card>}
        {showLg && <Card title="League" note={lg.month ? day(lg.month) : null}
          right={lg.status ? <Pill tone={lg.confirmed ? 'green' : 'amber'}>{lg.confirmed ? 'Confirmed' : words(lg.status)}</Pill> : null}>
          <Kv items={[
            ['Ranked level', lg.levelLabel || lg.level],
            ['Cohorts', lg.cohorts != null ? int(lg.cohorts) : null],
            ['Ranked', lg.ranked != null ? int(lg.ranked) : null],
            ['Not ranked', lg.notRanked != null ? int(lg.notRanked) : null],
            ['Drawn', lg.drawn != null ? (lg.drawn ? 'Yes' : 'No') : null],
            ['Reason', lg.reason],
          ]} />
          {arr(lg.warnings).map((w, i) => <p key={i} className="dkm-note dkm-t-warn">{w}</p>)}
        </Card>}
      </div>}

    </>
  );
}

export default function OverviewPage({ module }) {
  const [period, setPeriod] = useState('month');
  const [path, setPath] = useState({ state: null, circle: null });
  const [on, setOn] = useState('');   // '' = the current period; else the last day of a past one (stepper)
  const file = atName(path.circle ? `view/${period}/${slug(path.state)}/${slug(path.circle)}`
    : path.state ? `view/${period}/${slug(path.state)}` : `view/${period}/all`, on);
  const level = path.circle ? 'circle' : path.state ? 'state' : 'india';
  const state = useDk(file);
  const d0 = state.data;
  const per = d0?.period;

  const drill = (name) => {
    if (!name) return;
    if (level === 'india') setPath({ state: name, circle: null });
    else if (level === 'state') setPath({ state: path.state, circle: name });
  };

  const crumbs = (
    <nav className="dkm-crumbs" aria-label="Area">
      {level === 'india' ? <span>All Areas</span> : <button type="button" onClick={() => setPath({ state: null, circle: null })}>All Areas</button>}
      {path.state && <span>›</span>}
      {path.state && (level === 'state' ? <span>{path.state}</span> : <button type="button" onClick={() => setPath({ state: path.state, circle: null })}>{path.state}</button>)}
      {path.circle && <span>›</span>}
      {path.circle && <span>{path.circle}</span>}
    </nav>
  );

  const sub = per
    ? `${per.label || ''}${per.from ? ` · ${day(per.from)} to ${day(per.to)}` : ''}${d0.asOf ? ` · as of ${day(d0.asOf)}` : ''}`
    : module.hint;

  return (
    <Page title={module.label} sub={sub} tools={<><Seg label="Period" options={PERIODS} value={period} onChange={(p) => { setPeriod(p); setOn(''); }} />
      <PeriodStepper kind={period} value={on} onChange={setOn} />{crumbs}</>}>
      <Loaded state={state}>
        {(d) => <View d={d} level={level} onDrill={drill} />}
      </Loaded>
    </Page>
  );
}
