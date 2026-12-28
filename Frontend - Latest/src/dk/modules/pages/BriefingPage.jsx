import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Rag, Meter, Table, Seg, int, num, pct, money, day, words, tone, toneOfPct } from '../kit';
import { titleCase } from '../../../lib/titleCase';
import PeriodStepper, { atName } from '../../PeriodStepper';
import { SeatList } from './CentrePage';

const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'MTD' },
  { id: 'quarter', label: 'QTD' },
  { id: 'year', label: 'YTD' },
];
const PERIOD_WORDS = { today: 'today', week: 'the week to date', month: 'the month to date', quarter: 'the quarter to date', year: 'the year to date' };
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const T = (v) => (v === 'info' ? 'info' : tone(v));
const range = (p) => (p && p.from ? `${day(p.from)} to ${day(p.to)}` : null);
const sign = (v, digits) => (v == null ? '–' : `${+v > 0 ? '+' : ''}${num(v, digits)}`);

function Kv({ items }) {
  const shown = items.filter((x) => x && x[1] != null && x[1] !== '');
  if (!shown.length) return <p className="dkm-empty">Nothing reported.</p>;
  return (
    <dl className="dkm-kv">
      {shown.map(([k, v, cls]) => <div key={k}><dt>{titleCase(k)}</dt><dd className={cls || ''}>{v}</dd></div>)}
    </dl>
  );
}

function Points({ items }) {
  if (!items.length) return <p className="dkm-empty">Nothing to report.</p>;
  return (
    <ul className="dkm-list">
      {items.map((p, i) => (
        <li key={p.id || i}>
          <Pill tone={T(p.tone)}>{p.topic || words(p.tone || 'note')}</Pill>
          <div className="grow">{p.text}</div>
        </li>
      ))}
    </ul>
  );
}

// What went well / what needs improvement: the same figures as the Overview tab of the Command centre
function WentWell({ period, on }) {
  const st = useDk(on ? `centre/${period}/${on}` : `centre/${period}`);
  const d = st.data || {};
  return (
    <div className="dkm-grid c2">
      <Card title="What went well" note={st.data ? `` : null}>
        <div style={{ maxHeight: 420, overflowY: 'auto' }}><SeatList rows={arr(d.hits)} empty={st.data ? 'Nothing went well yet for this period.' : 'Loading...'} /></div>
      </Card>
      <Card title="What needs Improvement" note={st.data ? `` : null}>
        <div style={{ maxHeight: 420, overflowY: 'auto' }}><SeatList rows={arr(d.misses)} empty={st.data ? 'Nothing needs improvement for this period.' : 'Loading...'} /></div>
      </Card>
    </div>
  );
}

export default function BriefingPage({ module }) {
  const [period, setPeriod] = useState('month');
  const [on, setOn] = useState('');   // '' = the current period; else the last day of a past one (stepper)
  const state = useDk(on ? atName(`briefing/${period}`, on) : period === 'month' ? 'briefing' : `briefing/${period}`);
  const d0 = state.data || {};
  const sub = state.data
    ? `The briefing for ${PERIOD_WORDS[period]}${range(d0.period) ? `: ${range(d0.period)}` : ''}${d0.asOf ? ` · as of ${day(d0.asOf)}` : ''}${d0.me?.roleLabel ? ` · for the ${d0.me.roleLabel.toLowerCase()}` : ''}`
    : `The briefing for ${PERIOD_WORDS[period]}`;
  return (
    <Page title={module.label} sub={sub} tools={<>
      <Seg label="Period" options={PERIODS} value={period} onChange={(p) => { setPeriod(p); setOn(''); }} />
      <PeriodStepper kind={period} value={on} onChange={setOn} />
    </>}>
      <Loaded state={state}>
        {(d) => {
          const h = obj(d.headline), pos = obj(d.position), chg = obj(d.change), dec = obj(d.decisions);
          const lev = obj(d.levers), heads = obj(d.heads), hn = obj(heads.node), areas = obj(d.areas);
          const cash = obj(d.cash), ahead = obj(d.ahead), nw = obj(ahead.nextWeek), hi = obj(ahead.hindrances), yr = obj(ahead.year);
          const traj = obj(d.trajectory), trust = obj(d.trust), terms = obj(cash.terms);
          const points = arr(d.points);
          return (
            <>
              <Card>
                <p style={{ margin: 0, fontSize: 20, fontWeight: 700, lineHeight: 1.3, overflowWrap: 'anywhere' }} className={`dkm-t-${{ green: 'good', amber: 'warn', red: 'bad' }[T(h.tone)] || ''}`}>
                  {h.text || 'No headline.'}
                </p>
                {h.sub && <p className="dkm-muted" style={{ margin: '6px 0 0' }}>{h.sub}</p>}
              </Card>

              <Strip label="Position" items={[
                { label: pos.planLabel || 'Contract scope', value: int(pos.plan),
                  sub: pos.plan == null && pos.planLabel ? 'No plan for the period yet' : pos.planToDate != null ? `plan to date ${int(pos.planToDate)}` : null },
                { label: 'Installed (good)', hint: 'Valid (good) meters installed in the period, the same figure the headline and the project totals use.', value: int(pos.actual),
                  sub: pos.planMet && pos.targetPct != null ? `${pct(pos.targetPct)} of target (plan met)` : pos.pct != null ? `${pct(pos.pct)} of ${pos.planLabel ? 'plan' : 'scope'}` : pos.targetPct != null ? `${pct(pos.targetPct)} of target` : null },
                pos.target != null ? { label: 'Target', value: int(pos.target), sub: pos.targetPct != null ? `${pct(pos.targetPct)} vs target` : null } : null,
                { label: pos.planMet ? 'Left to reach target' : 'Left to install', value: int(pos.left) },
                { label: pos.unitLabel || 'Projects', value: int(pos.projects) },
                { label: pos.labels?.onTrack || 'On track', value: int(pos.onTrack), tone: 'green' },
                { label: pos.labels?.atRisk || 'Watch', value: int(pos.atRisk), tone: 'amber' },
                { label: pos.labels?.late || 'Behind', value: int(pos.late), tone: pos.late ? 'red' : 'none' },
                pos.overdue ? { label: 'Overdue', value: int(pos.overdue), tone: 'red' } : null,
                pos.unknown ? { label: 'Unknown', value: int(pos.unknown) } : null,
              ]} />

              <Card title="What changed" note={range(chg.period) ? `${range(chg.period)}, against the week before` : null}>
                {arr(chg.items).length ? (
                  <ul className="dkm-list">
                    {arr(chg.items).map((c) => {
                      const digits = Math.abs(c.now) < 100 ? 2 : 0;
                      return (
                        <li key={c.id || c.label}>
                          <div className="grow"><b>{c.label}</b><span>was {num(c.before, digits)}{c.id === 'perTech' && chg.target != null ? ` · target ${num(chg.target)}` : ''}</span></div>
                          <div style={{ textAlign: 'right' }}>
                            <b>{num(c.now, digits)}</b>
                            <div className={`dkm-small ${c.delta > 0 ? 'dkm-t-good' : c.delta < 0 ? 'dkm-t-bad' : 'dkm-muted'}`}>{sign(c.delta, digits)}{c.unit ? ` ${c.unit}` : ''}</div>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                ) : <p className="dkm-empty">No change figures.</p>}
              </Card>

              <div className="dkm-grid c2">
                <Card title="Points to know" note={points.length ? `${points.length}` : null}><Points items={points} /></Card>
                <Card title="Decisions for you" note={`${int(dec.count)} open · ${int(dec.overdue)} overdue · ${int(dec.escalated)} escalated`}>
                  {arr(dec.items).length ? (
                    <ul className="dkm-list">
                      {arr(dec.items).map((x, i) => (
                        <li key={x.id || i}>
                          <div className="grow">
                            <b>{x.title}</b>
                            {x.detail && <span>{x.detail}</span>}
                            {x.why && <span>{x.why}</span>}
                            <span>{[x.kind ? words(x.kind) : null, x.due ? `due ${day(x.due)}` : null, x.age != null ? `${int(x.age)} days old` : null, x.level != null ? `level ${x.level}` : null].filter(Boolean).join(' · ')}</span>
                          </div>
                          <Pill tone={x.overdue ? 'red' : 'amber'}>{x.overdue ? 'Overdue' : 'Open'}</Pill>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="dkm-empty">No decisions waiting.</p>}
                  {(dec.more || dec.otherTasks) ? <p className="dkm-note">{dec.more ? `${int(dec.more)} more decisions. ` : ''}{dec.otherTasks ? `${int(dec.otherTasks)} other tasks.` : ''}</p> : null}
                </Card>
              </div>

              <Card title="Projects">
                <Table rows={arr(d.projects)} columns={[
                  { key: 'name', label: 'Project', render: (r) => <><b>{r.name}</b>{r.partial ? <span className="sub">partial data</span> : null}</> },
                  { key: 'plan', label: d.projectsPlanLabel || 'Scope', num: true, render: (r) => int(r.plan) },
                  { key: 'actual', label: 'Done', num: true, render: (r) => int(r.actual) },
                  { key: 'pct', label: 'Done %', render: (r) => <div style={{ minWidth: 120 }}><Meter value={r.pct} tone={tone(r.status?.state)} /></div> },
                  { key: 'current', label: 'Current / day', num: true, sort: (r) => r.current?.perDay, render: (r) => int(r.current?.perDay) },
                  { key: 'typical', label: 'Typical / day', num: true, sort: (r) => r.typical?.perDay, render: (r) => int(r.typical?.perDay) },
                  { key: 'required', label: 'Ask / day', num: true, sort: (r) => r.required?.perDay, render: (r) => <>{int(r.required?.perDay)}{r.required?.daysLeft != null ? <span className="sub">{r.required.daysLeft} days left</span> : null}</> },
                  { key: 'forecast', label: 'Forecast', render: (r) => <>{day(r.forecast)}<span className="sub">end {day(r.end)}{r.daysLate ? `, ${r.daysLate} days late` : ''}</span></> },
                  { key: 'status', label: 'Status', sort: (r) => r.status?.label, render: (r) => <Rag value={r.status?.state}>{r.status?.label || '–'}</Rag> },
                  { key: 'note', label: 'Note', render: (r) => <span className="dkm-small" style={{ display: 'block', minWidth: 220 }}>{r.note || '–'}{r.takes ? ` ${typeof r.takes === 'string' ? r.takes : ''}` : ''}</span> },
                ]} />
              </Card>

              <div>
                <Card title="Areas" note={areas.level ? `by ${areas.level}${areas.count != null ? `, ${areas.count} in all` : ''}` : null}>
                  <div className="dkm-grid c2">
                  {[['Best', arr(areas.best)], ['Weakest', arr(areas.weakest)]].map(([label, rows]) => (
                    <div key={label} style={{ marginBottom: 12 }}>
                      <p className="dkm-small dkm-muted" style={{ margin: '0 0 4px' }}>{label}</p>
                      <Table rows={rows} columns={[
                        { key: 'name', label: 'Area', render: (r) => <b>{r.name}</b> },
                        { key: 'perTech', label: 'Per tech', num: true, render: (r) => `${num(r.perTech, 2)} / ${num(r.target)}` },
                        { key: 'good', label: 'Installed', num: true, render: (r) => int(r.good) },
                        { key: 'attendance', label: 'Attendance', num: true, render: (r) => pct(r.attendance) },
                        { key: 'rag', label: 'RAG', render: (r) => <Rag value={r.rag} /> },
                      ]} />
                    </div>
                  ))}
                  </div>
                </Card>
              </div>

              <Card title={`${heads.childLabel || 'Heads'} ${heads.periodWord || 'this month'}`} note={heads.from ? `${range(heads)}, ${int(heads.days)} working days in; last month ${day(heads.lastMonth)}` : heads.month ? `${day(heads.month)}, ${int(heads.days)} days in; last month ${day(heads.lastMonth)}` : null}>
                <Kv items={[
                  [`${hn.name || 'All'}: ${period === 'today' ? 'day' : period === 'year' ? 'year to date' : `${period} to date`}`, hn.month ? `${int(hn.month.actual)} of ${int(hn.month.plan)}${hn.month.pct != null ? ` (${pct(hn.month.pct)})` : ''}` : null],
                  ['Last month', hn.last ? `${int(hn.last.actual)} of ${int(hn.last.plan)} (${pct(hn.last.pct)})` : null],
                  ['Current rate', hn.current?.perDay != null ? `${int(hn.current.perDay)} / day` : null],
                  ['Required rate', hn.required?.perDay != null ? `${num(hn.required.perDay, 1)} / day, ${hn.required.daysLeft ?? '–'} days left` : null],
                ]} />
                <div style={{ marginTop: 12 }}>
                  <Table rows={arr(heads.rows)} columns={[
                    { key: 'name', label: 'Name', render: (r) => <><b>{r.name}</b><span className="sub">{r.holder || ''}</span></> },
                    { key: 'month', label: { today: 'The day', week: 'Week to date', month: 'Month to date', quarter: 'Quarter to date', year: 'Year to date' }[period] || 'This period', sort: (r) => r.month?.pct, render: (r) => <div style={{ minWidth: 140 }}><Meter value={r.month?.pct} tone={toneOfPct(r.month?.pct)} label={`${int(r.month?.actual)} / ${int(r.month?.plan)}`} /></div> },
                    { key: 'mpct', label: '%', num: true, sort: (r) => r.month?.pct, render: (r) => pct(r.month?.pct) },
                    { key: 'last', label: 'Last month', num: true, sort: (r) => r.last?.pct, render: (r) => <>{pct(r.last?.pct)}<span className="sub">{int(r.last?.actual)} / {int(r.last?.plan)}</span></> },
                    { key: 'status', label: 'Status', sort: (r) => r.status?.label, render: (r) => <><Rag value={r.status?.state}>{r.status?.label || '–'}</Rag>{r.daysLate ? <span className="sub">{r.daysLate} days late</span> : null}</> },
                  ]} />
                </div>
              </Card>

              <div className="dkm-grid c2">
                <Card title="Cash" note={cash.month ? day(cash.month) : null}>
                  {cash.hasMoney === false ? <p className="dkm-empty">{cash.message || 'No money figures.'}</p> : (
                    <Kv items={[
                      ['Billed', cash.billed != null ? money(cash.billed) : null],
                      ['Collected', cash.collected != null ? money(cash.collected) : null],
                      ['Collected share', cash.collectionShare != null ? pct(cash.collectionShare) : null],
                      ['Outstanding', cash.outstanding != null ? money(cash.outstanding) : null],
                      ['Cost per good meter', cash.costPerGoodMeter != null ? money(cash.costPerGoodMeter) : null],
                      ['Delay damages', terms.damages != null ? money(terms.damages) : null],
                    ]} />
                  )}
                  {terms.confirmed === false && <p className="dkm-note">Contract terms not confirmed{arr(terms.unconfirmed).length ? `: ${arr(terms.unconfirmed).join(', ')}` : ''}.</p>}
                </Card>
                <Card title="Next week" note={nw.week ? `from ${day(nw.week)}` : null}>
                  <Kv items={[
                    ['Plan', nw.plan != null ? int(nw.plan) : null],
                    ['Achievable', nw.achievable != null ? int(nw.achievable) : null],
                    ['Gap', nw.gap != null ? int(nw.gap) : null, nw.gap > 0 ? 'dkm-t-bad' : ''],
                    ['Areas short', nw.short != null ? int(nw.short) : null],
                    ['At risk', nw.atRisk != null ? int(nw.atRisk) : null],
                    ...arr(nw.byConstraint).map((c) => [`Short of ${c.id}`, `${int(c.areas)} areas`]),
                  ]} />
                  {nw.message && <p className="dkm-note">{nw.message}</p>}
                </Card>
                <Card title="Hindrances">
                  <Kv items={[
                    ['Open', hi.open != null ? int(hi.open) : null],
                    ['Meters blocked', hi.metersBlocked != null ? int(hi.metersBlocked) : null, hi.metersBlocked ? 'dkm-t-bad' : ''],
                    ['Oldest', hi.oldestDays != null ? `${int(hi.oldestDays)} days` : null],
                    ['Escalated', hi.escalated != null ? int(hi.escalated) : null],
                    ['Overdue', hi.overdue != null ? int(hi.overdue) : null, hi.overdue ? 'dkm-t-bad' : ''],
                    ['Unowned', hi.unowned != null ? int(hi.unowned) : null],
                  ]} />
                  {hi.message && <p className="dkm-note">{hi.message}</p>}
                </Card>
                <Card title={`The year${yr.label ? `, ${yr.label}` : ''}`} note={yr.targetKind ? `${yr.targetKind} target` : null}>
                  <Meter value={yr.actual} max={yr.target || 0} tone={toneOfPct(yr.planToDate ? (yr.actual / yr.planToDate) * 100 : null)} label={yr.target ? pct((yr.actual / yr.target) * 100) : '–'} />
                  <Kv items={[
                    ['Target', yr.target != null ? int(yr.target) : null],
                    ['Done', yr.actual != null ? int(yr.actual) : null],
                    ['Plan to date', yr.planToDate != null ? int(yr.planToDate) : null],
                    ['Gap', yr.gap != null ? int(yr.gap) : null, yr.gap > 0 ? 'dkm-t-bad' : ''],
                    ['Needed per month', yr.perMonth != null ? `${int(yr.perMonth)} for ${int(yr.remainingMonths)} months` : null],
                    ['Best month', yr.bestMonth ? `${yr.bestMonth.name || day(yr.bestMonth.month)}: ${int(yr.bestMonth.actual)}` : null],
                  ]} />
                </Card>
              </div>

              <WentWell period={period} on={on} />

            </>
          );
        }}
      </Loaded>
    </Page>
  );
}
