import React, { useState } from 'react';
import { Flag, CheckCircle2, Activity, Gauge } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Pill, Meter, Strip, Table, Seg, Select, usePaged, int, num, pct, day, toneOfPct } from '../kit';
import PeriodStepper, { atName } from '../../PeriodStepper';
import './team.css';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const BAND = { green: 'On Track', amber: 'Watch', red: 'Behind', none: 'No Plan' };
const T_CLASS = { green: 'dkm-t-good', amber: 'dkm-t-warn', red: 'dkm-t-bad' };
const pctOf = (r) => (r.pct != null ? +r.pct : r.plan ? (r.actual / r.plan) * 100 : null);
/** Is the current pace enough for the rest of the month? */
const paceTone = (r) => {
  const now = obj(r.current).perDay, need = obj(r.required).perDay;
  return now == null || need == null ? 'none' : now >= need ? 'green' : now >= need * 0.9 ? 'amber' : 'red';
};

// The same period filters as the Today page (and the stepper for a past period); each person's plan, actual, target and %
// are those the Today page shows that person for the same period and day.
const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'MTD' },
  { id: 'quarter', label: 'QTD' },
  { id: 'year', label: 'YTD' },
];
const planWord = (r) => (r.plan == null ? 'no plan uploaded' : `of ${int(r.plan)} planned`);
const targetWord = (r) => (r.target == null ? 'No target' : `Target ${int(r.target)}${r.targetPct != null ? ` (${pct(r.targetPct, 1)})` : ''}`);

const SORTS = [
  { id: 'behind', label: 'Furthest Behind First' },
  { id: 'ahead', label: 'Furthest Ahead First' },
  { id: 'gap', label: 'Largest Gap First' },
  { id: 'name', label: 'By Name' },
];
const sorter = {
  behind: (a, b) => (pctOf(a) ?? 1e9) - (pctOf(b) ?? 1e9),
  ahead: (a, b) => (pctOf(b) ?? -1) - (pctOf(a) ?? -1),
  gap: (a, b) => (b.gap ?? -1e9) - (a.gap ?? -1e9),
  name: (a, b) => String(a.name || '').localeCompare(String(b.name || '')),
};

export default function TeamPage({ module, onNavigate }) {
  const [period, setPeriod] = useState('month'); // lands on MTD; the choice is kept while the page is open
  const [on, setOn] = useState('');              // '' = the current period; else the last day of a past one (stepper)
  const state = useDk(atName(period === 'month' && !on ? 'team' : `team/${period}`, on));
  const d0 = state.data;
  const crumbs = arr(d0?.path).map((p) => p?.name).filter(Boolean);
  const sub = d0
    ? [crumbs.join(' › '), d0.periodLabel || (d0.month ? day(d0.month) : null),
      d0.from && d0.to ? (d0.from === d0.to ? day(d0.to) : `${day(d0.from)} – ${day(d0.to)}`) : null].filter(Boolean).join(' · ')
    : module?.hint || 'The level below and its figures';
  return (
    <Page title={module?.label || 'Team performance'} sub={sub} tools={<>
      <Seg label="Period" options={PERIODS} value={period} onChange={(p) => { setPeriod(p); setOn(''); }} />
      <PeriodStepper kind={period} value={on} onChange={setOn} />
    </>}>
      <Loaded state={state}>{(d) => <Body d={d} period={period} go={onNavigate} />}</Loaded>
    </Page>
  );
}

function Body({ d, period, go }) {
  const node = obj(d.node);
  const kids = arr(d.children).filter(Boolean);
  const childLabel = d.childLabel || 'Teams';
  return (
    <div className="dkm-grid w">
      <div className="dkm-stack">
        {d.message && <Card><p className="dkm-note" style={{ marginTop: 0 }}>{typeof d.message === 'string' ? d.message : d.message.text}</p></Card>}
        {node.name ? <Headline go={go} node={node} period={period} month={d.periodLabel || (d.month ? day(d.month) : '')} d={d} /> : <Card><p className="dkm-empty">No figures for your level for this period.</p></Card>}
      </div>
      <div className="dkm-stack"><Children kids={kids} label={childLabel} /></div>
    </div>
  );
}

/** DK's left column: the hero (percent, gap, bar), the four figures, technicians and good meters, best ever, links. */
function Headline({ node, month, period, d, go }) {
  // As on Today: once the plan of a month / quarter / year is met, the figure is measured against the TARGET
  const byTarget = ['month', 'quarter', 'year'].includes(period) && node.plan != null && node.gap != null && node.gap <= 0
    && node.target != null && node.target > 0;
  const p = byTarget ? (node.targetPct ?? null) : pctOf(node), t = toneOfPct(p);
  const cur = obj(node.current), req = obj(node.required), best = obj(node.best);
  const bd = obj(best.day), bm = obj(best.month);
  const noPlan = node.plan == null;
  const gapLine = byTarget ? `Plan ${int(node.plan)} met, ${int(-node.gap)} ahead · ${int(Math.max(node.target - (node.actual || 0), 0))} to go for the target`
    : node.gap == null ? '' : node.gap > 0 ? `${int(node.gap)} behind plan` : node.gap < 0 ? `${int(-node.gap)} ahead of plan` : 'Exactly on plan';
  const from = d.from && d.to ? `${day(d.from)} to ${day(d.to)}` : '';
  return (
    <>
      <section className="dkm-card dkt-hero2">
        <small>{node.levelLabel || 'Your level'} · {node.name}{node.holder ? ' · You' : ''}</small>
        <b className={`mn-${t}`}>{p == null ? '–' : pct(p, 1)}</b>
        <span className="g">{gapLine}</span>
        <Meter value={p} tone={t} label={`${int(node.actual)} of ${int(byTarget ? node.target : node.plan)}`} />
        <small>{[from, `${int(node.actual)} installed`, node.holder ? `Holder: ${node.holder}${node.offRole ? ' (off-role)' : ''}` : null].filter(Boolean).join('. ')}.</small>
      </section>
      <Strip label="The four figures" items={[
        { label: 'Plan', value: noPlan ? '0' : int(node.plan), icon: Flag, sub: noPlan ? 'No plan available' : 'To date' },
        { label: 'Actual', value: int(node.actual), icon: CheckCircle2, tone: p == null ? undefined : t, sub: gapLine },
        { label: 'Current rate', value: cur.perDay != null ? num(cur.perDay, 1) : '–', icon: Activity, sub: cur.days != null ? `a working day, over ${int(cur.days)} ${cur.days === 1 ? 'day' : 'days'}` : '' },
        { label: 'Ask rate', value: req.perDay != null ? num(req.perDay, 1) : '–', icon: Gauge, tone: cur.perDay != null && req.perDay != null ? (cur.perDay >= req.perDay ? 'green' : 'red') : undefined, sub: req.daysLeft != null ? `a working day, ${int(req.daysLeft)} days left` : '' },
      ]} />
      <p className="dkm-note" style={{ margin: 0 }}>People: {int(node.people)}. {node.target != null ? `Target ${int(node.target)}${node.targetPct != null ? `, ${pct(node.targetPct, 1)} achieved` : ''}.` : 'No target set.'}</p>
      {(bd.value != null || bm.value != null) && (
        <Card title="Best ever">
          <ul className="dkm-list">
            {bd.value != null && <li><div className="grow"><b>Best day</b><span>{day(bd.date)}</span></div><b>{int(bd.value)}</b></li>}
            {bm.value != null && <li><div className="grow"><b>Best month</b><span>{day(bm.month)}</span></div><b>{int(bm.value)}</b></li>}
          </ul>
        </Card>
      )}
      {/* The League / My card / My performance / Org chart buttons are hidden on My team (they are tabs and menu entries anyway) */}
    </>
  );
}

const csvOf = (rows) => rows.map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\r\n');

/** DK's right column: the level below as rows (name, who holds it, plan, actual, rates, percent). */
function Children({ kids, label }) {
  const [view, setView] = useState('list');
  const sorted = [...kids].sort(sorter.behind);
  const { items, pager } = usePaged(sorted, 10, label.toLowerCase());
  const level = kids[0]?.levelLabel;
  const download = () => {
    const rows = [[label.replace(/s$/, ''), 'Held by', 'Plan', 'Actual', 'Gap', '% of plan', 'Target', '% of target', 'Current rate', 'Ask rate'],
      ...kids.map((k) => [k.name, k.holder, k.plan, k.actual, k.gap, pctOf(k) == null ? '' : Math.round(pctOf(k) * 10) / 10, k.target, k.targetPct, obj(k.current).perDay, obj(k.required).perDay])];
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csvOf(rows)], { type: 'text/csv' }));
    a.download = `my-team-${label.toLowerCase()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <Card
      title={label}
      note={kids.length ? `${int(kids.length)} ${level ? level.toLowerCase() : ''}${level && kids.length !== 1 && !/s$/i.test(level) ? 's' : ''} below you` : null}
      right={kids.length > 0 ? <Seg label="View" options={[{ id: 'list', label: 'List' }, { id: 'table', label: 'Table' }]} value={view} onChange={setView} /> : null}
    >
      {!kids.length ? <p className="dkm-empty">Nobody reports to this level, so there is nothing below to show.</p>
        : view === 'table' ? <KidsTable kids={kids} label={label} />
          : (
            <>
              <div className="dkt-rows">{items.map((k, i) => <Kid key={k.id || k.name || i} k={k} />)}</div>
              {pager}
            </>
          )}
      {kids.length > 0 && <button type="button" className="dkm-more" onClick={download}>Download Excel</button>}
    </Card>
  );
}

function Kid({ k }) {
  const p = pctOf(k), t = toneOfPct(p);
  const cur = obj(k.current), req = obj(k.required);
  return (
    <article className="dkt-row">
      <span className={`dkt-dot ${t}`} aria-hidden="true" />
      <div className="grow">
        <b>{k.name || '–'}</b>
        <span>{[k.holder ? `${k.holder}${k.offRole ? ' (off-role)' : ''}` : 'Seat is empty', k.reports != null ? `${int(k.reports)} under` : null].filter(Boolean).join(' · ')}</span>
        <span>Plan {k.plan == null ? '–' : int(k.plan)}. Actual {int(k.actual)}. Current rate {cur.perDay != null ? num(cur.perDay, 1) : '–'}. Ask rate {req.perDay != null ? num(req.perDay, 1) : '–'}.</span>
      </div>
      <b className="dkt-pc">{p == null ? '–' : pct(p, 1)}</b>
    </article>
  );
}

function KidsTable({ kids, label }) {
  return (
    <Table
      rows={kids.map((k, i) => ({ ...k, _p: pctOf(k), _row: k.name || String(i) }))}
      rowKey={(r) => r._row}
      initialSort={{ key: '_p', dir: 'asc' }}
      columns={[
        { key: 'name', label: label.replace(/s$/, '') || 'Name', render: (r) => <><b>{r.name}</b><span className="sub">{r.holder || 'Seat is empty'}{r.offRole ? ' (off-role)' : ''}</span></> },
        { key: 'plan', label: 'Plan', num: true, render: (r) => int(r.plan) },
        { key: 'actual', label: 'Actual', num: true, render: (r) => int(r.actual) },
        { key: 'gap', label: 'Gap', num: true, render: (r) => <span className={r.gap > 0 ? 'dkm-t-bad' : ''}>{int(r.gap)}</span> },
        { key: '_p', label: '% of plan', render: (r) => <div style={{ minWidth: 140 }}><Meter value={r._p} tone={toneOfPct(r._p)} label={r._p == null ? '–' : pct(r._p, 1)} /></div> },
        { key: 'target', label: 'Target', num: true, render: (r) => (r.target == null ? '–' : int(r.target)) },
        { key: 'targetPct', label: '% of target', num: true, render: (r) => (r.targetPct == null ? '–' : pct(r.targetPct, 1)) },
        { key: 'pace', label: 'Pace / needed', num: true, sort: (r) => obj(r.current).perDay, render: (r) => <><span className={T_CLASS[paceTone(r)] || ''}>{num(obj(r.current).perDay)}</span><span className="sub">needs {num(obj(r.required).perDay)}</span></> },
        { key: 'reports', label: 'Reports', num: true, render: (r) => int(r.reports) },
      ]}
      empty="Nothing below this level."
    />
  );
}

