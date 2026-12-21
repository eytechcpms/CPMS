import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Table, Seg, int, num, pct, day, words, tone, toneOfPct } from '../kit';
import PeriodStepper from '../../PeriodStepper';

const arr = (v) => (Array.isArray(v) ? v : []);
const KIND_TONE = { best: 'green', target: 'green', hit: 'green', short: 'red', update: 'amber', quality: 'amber' };
const kindTone = (k) => KIND_TONE[k] || (tone(k) !== 'none' ? tone(k) : 'info');

// The same period filters as the Today page; the rates are those of the month (Today, WTD, MTD), quarter (QTD) or year (YTD).
const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'MTD' },
  { id: 'quarter', label: 'QTD' },
  { id: 'year', label: 'YTD' },
];
const GOOD_METERS = 'Good meters are valid installations recorded in WFM for the period. Communication and acceptance checks are not recorded in the system yet.';

export function SeatList({ rows, empty }) {
  if (!rows.length) return <p className="dkm-empty">{empty}</p>;
  return (
    <ul className="dkm-list">
      {rows.map((r, i) => (
        <li key={r.seat || i}>
          <div className="grow">
            <b>{r.name || '–'}{r.levelLabel ? <span className="dkm-muted dkm-small"> · {r.levelLabel}</span> : null}</b>
            <span>{r.holder || 'No holder'}{r.figures ? ` · ${r.figures}` : ''}</span>
            {arr(r.reasons).length > 0 && (
              <ul className="dkm-small" style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                {arr(r.reasons).map((t, j) => <li key={j}>{t}</li>)}
              </ul>
            )}
            {arr(r.kinds).length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                {arr(r.kinds).map((k) => <Pill key={k} tone={kindTone(k)}>{words(k)}</Pill>)}
              </div>
            )}
          </div>
          {r.pct != null && <Pill tone={toneOfPct(r.pct, 100, 80)}>{pct(r.pct)}</Pill>}
        </li>
      ))}
    </ul>
  );
}

function KpiList({ rows, empty }) {
  if (!rows.length) return <p className="dkm-empty">{empty}</p>;
  return rows.map((k) => (
    <div key={k.id || k.name} style={{ marginBottom: 8 }}>
      <div className="dkm-small">{k.id ? `${k.id} · ` : ''}{k.name}</div>
      <Meter value={k.performance} tone={toneOfPct(k.performance)} label={pct(k.performance)} />
    </div>
  ));
}

export default function CentrePage({ module }) {
  const [period, setPeriod] = useState('month'); // lands on MTD; the user's choice is kept while the page is open
  const [on, setOn] = useState('');              // '' = the current period; else the last day of a past one (stepper)
  const state = useDk(on ? `centre/${period}/${on}` : `centre/${period}`);
  const d0 = state.data || {};
  const sub = state.data ? `${d0.node?.label ? `${d0.node.label} · ` : ''}${d0.dateWords || day(d0.through)}${d0.through ? ` · figures through ${day(d0.through)}` : ''}` : module.hint;
  return (
    <Page title={module.label} sub={sub} tools={<>
      <Seg label="Period" options={PERIODS} value={period} onChange={(p) => { setPeriod(p); setOn(''); }} />
      <PeriodStepper kind={period} value={on} onChange={setOn} />
    </>}>
    <Loaded state={state}>
      {(d) => {
        const node = d.node || {};
        const rates = d.rates || {};
        const cur = rates.current || {};
        const req = rates.required || {};
        const kpis = d.kpis || {};
        const chart = d.chart || {};
        const unit = d.period === 'quarter' ? 'Quarter' : d.period === 'year' ? 'Year' : 'Month';
        const rateTone = cur.perDay != null && req.perDay != null ? (cur.perDay >= req.perDay ? 'green' : 'red') : 'none';
        const top = arr(kpis.top).length ? arr(kpis.top) : (kpis.best ? [kpis.best] : []);
        return (
          <>
            <Strip label="The period" items={[
              { label: `${node.name || 'Plan'}: plan`, value: int(node.plan),
                sub: node.plan == null ? `No plan for ${node.label || (d.period === 'today' ? 'the day' : 'the period')} yet` : node.planToDate != null ? `plan to date ${int(node.planToDate)} (${pct(node.pctToDate)})` : null },
              { label: 'Installed', value: int(node.actual), tone: toneOfPct(node.plan != null ? node.pct : node.targetPct),
                sub: node.pct != null ? `${pct(node.pct)} of plan` : node.targetPct != null ? `${pct(node.targetPct)} of target` : null },
              { label: 'Target', value: int(node.target), sub: node.targetPct != null ? `${pct(node.targetPct)} vs target` : 'No GEN_001 target' },
              { label: 'Gap', value: <span style={{ WebkitTextFillColor: node.gap > 0 ? 'var(--bad)' : 'var(--good)' }}>{int(node.gap)}</span>, tone: node.gap > 0 ? 'red' : 'green' },
              { label: 'Good meters', hint: GOOD_METERS, value: int(node.good), sub: node.installs != null ? `of ${int(node.installs)} installs` : null },
              { label: `Current Rate for ${unit}`, value: int(cur.perDay), tone: rateTone, sub: cur.days ? `per day, over ${cur.days} day${cur.days === 1 ? '' : 's'}` : null },
              // no rate is asked once the period has ended: show 0 (as the Today page does) rather than a dash that cannot be seen
              { label: `Required Rate for ${unit}`, value: req.perDay != null ? num(req.perDay, 1) : '0', sub: req.daysLeft != null ? `per day, ${req.daysLeft} days left, ${req.basis === 'target' ? 'to reach the target (no plan yet)' : 'to reach the plan'}` : 'The period has ended' },
            ]} />

            <Card title="KPIs" note={kpis.period ? `${kpis.period.label || ''}${kpis.period.short ? ` (${kpis.period.short})` : ''}` : null}>
              <div className="dkm-grid c2">
                <div>
                  <p className="dkm-small dkm-muted" style={{ margin: '0 0 4px' }}>Best 3</p>
                  <KpiList rows={top} empty="None." />
                </div>
                <div>
                  <p className="dkm-small dkm-muted" style={{ margin: '0 0 4px' }}>Worst 3</p>
                  <KpiList rows={arr(kpis.worst)} empty="None." />
                </div>
              </div>
              {kpis.count != null && <p className="dkm-note">{int(kpis.count)} KPIs in all.</p>}
            </Card>

            <div className="dkm-grid c2">
              <Card title="What went well" note={`${arr(d.hits).length}`}>
                <div style={{ maxHeight: 420, overflowY: 'auto' }}><SeatList rows={arr(d.hits)} empty="Nothing went well yet for this period." /></div>
              </Card>
              <Card title="What needs Improvement" note={`${arr(d.misses).length}`}>
                <div style={{ maxHeight: 420, overflowY: 'auto' }}><SeatList rows={arr(d.misses)} empty="Nothing needs improvement for this period." /></div>
              </Card>
            </div>

            <Card title={chart.label || 'Children'} note={PERIODS.find((p) => p.id === d.period)?.label || 'the day'}>
              <Table rows={arr(chart.children)} columns={[
                { key: 'name', label: 'Name', render: (r) => <><b>{r.name}</b><span className="sub">{r.holder || ''}</span></> },
                { key: 'plan', label: 'Plan', num: true, render: (r) => int(r.plan) },
                { key: 'actual', label: 'Actual', num: true, render: (r) => int(r.actual) },
                { key: 'pct', label: '% of plan', render: (r) => <div style={{ minWidth: 120 }}><Meter value={r.pct} tone={r.tone || toneOfPct(r.pct)} /></div> },
                { key: 'word', label: 'Status', render: (r) => <Pill tone={r.tone || tone(r.word)}>{r.word || '–'}</Pill> },
              ]} />
            </Card>
          </>
        );
      }}
    </Loaded>
    </Page>
  );
}
