import React, { useMemo, useState } from 'react';
import { Flag, Target, CheckCircle2, Activity, Gauge, Package, Users, CalendarCheck, OctagonAlert, ShieldCheck } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Seg, Strip, Card, Meter, Pill, usePaged, int, num, pct, day, toneOfPct } from '../kit';
import PeriodStepper from '../../PeriodStepper';
import { Card_, Attention } from './MyCardPage';
import './mycard.css';
import './mine.css';

/**
 * My performance (DK /mine): the person's own figures for the period picked (Day, WTD, MTD, QTD, YTD) as of a date.
 * Percent of plan, then Plan, Actual, Current rate, Ask rate; enablers, plan and actual, best ever, peer ranking,
 * the last 7 days, the scorecard, day by day and how the figures are worked out. Everything is read from the backend:
 * scoreboard/<period>[/<date>] (installations and plan), league/<role>, scorecard-card/<role>/<month> and
 * hindrances-summary.
 */
const PERIODS = [
  { id: 'today', label: 'Day', name: 'Day' },
  { id: 'week', label: 'Week', name: 'Week to date' },
  { id: 'month', label: 'MTD', name: 'Month to date' },
  { id: 'quarter', label: 'QTD', name: 'Quarter to date' },
  { id: 'year', label: 'YTD', name: 'Year to date' },
];
export const LINE_ROLES = ['EH', 'CPM', 'CI', 'DI', 'SDI'];
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const has = (v) => v != null && v !== '';
const isoToday = () => {
  const t = new Date();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
};
const monthWords = (ym) => {
  const m = /^(\d{4})-(\d{2})/.exec(ym || '');
  return m ? new Date(+m[1], +m[2] - 1, 1).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) : '';
};
const weekday = (s) => new Date(`${s}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short' });
const rate = (v) => (v == null ? '–' : num(v, 1).replace(/\.0$/, ''));
const figure = (v) => (has(v) ? String(num(v, 2)).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') : '–');

export default function MinePage({ module, currentUser }) {
  const [period, setPeriod] = useState('month');
  const [asOf, setAsOf] = useState('');
  const max = useMemo(isoToday, []);
  const role = LINE_ROLES.includes(String(currentUser?.designationCode || '').toUpperCase())
    ? String(currentUser.designationCode).toUpperCase() : null;
  const sb = useDk(`scoreboard/${period}${asOf ? `/${asOf}` : ''}`);
  // the scorecard is monthly: with no date picked, read the month the newest figures belong to (not an empty new month)
  const through = sb.data?.reading?.through || sb.data?.date || '';
  const month = (asOf || (/^\d{4}-\d{2}/.test(through) ? through : max)).slice(0, 7);
  const league = useDk(role ? `league/${role}` : null);
  const card = useDk(role ? `scorecard-card/${role}/${month}` : null);
  const hind = useDk('hindrances-summary');
  return (
    <Page title="My scorecard" sub="Your own figures and scorecard for the period" tools={<>
      <Seg label="Period" options={PERIODS.map((p) => ({ id: p.id, label: p.label }))} value={period} onChange={(p) => { setPeriod(p); setAsOf(''); }} />
      <PeriodStepper kind={period} value={asOf} onChange={setAsOf} />
    </>}>
      <Loaded state={sb}>{(d) => (
        <Body d={d} period={period} league={league} card={card} hind={hind} role={role} cardMonth={month} currentUser={currentUser} />
      )}</Loaded>
    </Page>
  );
}

/** The month's scorecard: the same card My card showed (measures by category, UOM, achievement bars, points), with PDF. */
function MyScorecard({ card, month, currentUser }) {
  const c = card.data?.card;
  // the answer falls back to another seat of the role when the viewer has none: never show someone else's card
  const own = c && (!currentUser?.employeeCode || c.empCode === currentUser.employeeCode);
  if (card.loading && !card.data) return <div className="dkm-card dkm-empty">Loading…</div>;
  if (!own) return <div className="dkm-card dkm-empty">{card.data?.message || card.error || `Your scorecard appears here when KPI targets are set for ${monthWords(month)}.`}</div>;
  return <Card_ hideAttention c={c} message={card.data?.message} />;
}

function Body({ d, period, league, card, hind, role, cardMonth, currentUser }) {
  const s = obj(d.summary), dy = obj(d.day), area = obj(d.area), rd = obj(d.reading);
  const days = arr(d.days);
  if (!d.summary) {
    return <div className="dkm-card dkm-empty">{d.message || 'Your figures appear here when installations are reported in your areas.'}</div>;
  }
  const pname = PERIODS.find((p) => p.id === period)?.name || s.label;
  const dayRates = period === 'today';
  const rates = dayRates ? obj(dy.rates) : s;
  const cur = obj(rates.current), req = obj(rates.required);
  // measured against the uploaded plan; with no plan, against the target (as the ask rate is), and said so
  const byPlan = s.plan != null;
  const aim = byPlan ? s.plan : s.target;
  const aimPct = byPlan ? s.pct : s.targetPct;
  const word = byPlan ? 'plan' : 'target';
  const actual = s.actual ?? 0;
  const gap = aim != null ? aim - actual : null;
  const planned = aim != null && aimPct != null;
  // The target (GEN_001) of the period, apart from the plan: achieved, left and the rate a day to reach it over the
  // same working days left as the ask rate (none once the period has ended, or for a single day).
  // Day, WTD and MTD read the month's target, QTD the quarter's, YTD the year's (as on Today), against what was
  // installed in that same span.
  const sn = obj(d.snapshot);
  // a single Day is measured against that day's plan (so the figure changes with the day picked), not the month's target
  const dayOnly = period === 'today' && s.plan != null;
  const target = dayOnly ? s.plan : (period === 'quarter' ? sn.quarterTarget : period === 'year' ? sn.yearTarget : sn.monthTarget) ?? s.target ?? null;
  const tDone = dayOnly ? actual : (period === 'quarter' ? sn.quarterAchieved : period === 'year' ? sn.yearAchieved : sn.achieved) ?? actual;
  const tPct = target ? (tDone / target) * 100 : null;
  const tLeft = target != null ? Math.max(target - tDone, 0) : null;
  const tAsk = target != null && !dayRates && req.daysLeft ? tLeft / req.daysLeft : null;
  const targetSub = target == null ? 'No target set for the period'
    : tLeft === 0 ? `${pct(tPct)} achieved, target met`
      : `${pct(tPct)} achieved, ${int(tLeft)} left${tAsk != null ? `; ${rate(tAsk)} a day to reach it` : ''}`;
  // QTD / YTD: the charts show the newest month that has figures, not a new month with none yet
  const lagging = (period === 'quarter' || period === 'year') && rd.through && d.date && rd.through < d.date;
  const endDay = lagging ? rd.through : d.date;
  const month = (endDay || rd.through || '').slice(0, 7);
  // The charts follow the date picked: the month and the 7 days to it, as the filter says (a day with no figure shows none).
  const last7 = days.filter((x) => !endDay || x.d <= endDay).slice(0, 7).reverse();
  return (
    <div className="dkm-grid w">
      <div className="dkm-stack">
        {/* The percentage and the four figures come first, then the scorecard (the same one My card showed) */}
        <p className="dkm-note" style={{ margin: 0 }}>
          {[area.name, d.me?.name].filter(Boolean).join(' · ')}{s.label ? ` · ${s.label}` : ''}
          {rd.through ? ` · figures to ${day(rd.through)}` : ''}
        </p>
        {/* Hidden on My scorecard: the percentage card and the four figures (Plan, Actual, Current rate, Ask rate). */}
        {false && (<>
        <section className="dkm-card mn-hero">
          <small>{tPct != null ? (period === 'month' ? 'Target Percentage Achieved in Month' : `Target Percentage Achieved, ${pname}`) : `Meters installed, ${pname}`}</small>
          <b className={tPct != null ? `mn-${toneOfPct(tPct)}` : ''}>{tPct != null ? pct(tPct) : int(s.installs ?? actual)}</b>
          {tPct != null ? <Meter value={tPct} tone={toneOfPct(tPct)} label={`${int(tDone)} of ${int(target)}`} />
            : <span className="dkm-muted dkm-small">No target for this period, so there is nothing to measure against.</span>}
        </section>
        <Strip label="The four figures" items={[
          { label: 'Plan', hint: 'Plan: the installations planned for the period (the uploaded plan, set against the target your manager gave)', value: byPlan ? int(s.plan) : '0', icon: Flag, sub: !byPlan ? 'No plan available' : s.planToDate != null && period !== 'today' ? `to date ${int(s.planToDate)}` : pname },
          { label: 'Actual', hint: 'Actual: meters installed from the first day of the period to the day read', value: int(actual), icon: CheckCircle2, tone: byPlan && s.pct != null ? toneOfPct(s.pct) : undefined, sub: byPlan && s.gap != null ? (s.gap > 0 ? `${int(s.gap)} short of the plan` : `${int(-s.gap)} over the plan`) : null },
          // the Target box is hidden on My performance
          { label: 'Current rate', hint: 'Current rate: actual divided by the working days counted so far', value: rate(cur.perDay), icon: Activity, sub: cur.days ? `a day, over ${cur.days} working day${cur.days === 1 ? '' : 's'}${dayRates ? ' of the month' : ''}` : 'No working day counted yet' },
          { label: 'Ask rate', hint: 'Ask rate: what is left of the plan or target divided by the working days left', value: rate(req.perDay), icon: Gauge, tone: cur.perDay != null && req.perDay != null ? (cur.perDay >= req.perDay ? 'green' : 'red') : undefined, sub: req.daysLeft != null ? `a day, ${req.daysLeft} working day${req.daysLeft === 1 ? '' : 's'} left${dayRates ? ' in the month' : ''}` : 'The period has ended' },
        ]} />
        <p className="dkm-note" style={{ margin: 0 }}>
          Good meters: {int(s.good ?? s.actual)}. Accepted and installed meters are not recorded apart in the system, so this is the meters installed.
        </p>
        </>)}
        {d.message && <p className="dkm-note" style={{ margin: 0 }}>{d.message}</p>}
        <MyScorecard card={card} month={cardMonth} currentUser={currentUser} />
      </div>
      <div className="dkm-stack">
        {/* Peer ranking is hidden on My performance */}
        <Card title="Plan and actual" note={monthWords(month)}>
          <Cumulative days={days.filter((x) => x.d.slice(0, 7) === month)} />
        </Card>
        <Card title="Last 7 days">
          <Bars days={last7} />
          <p className="dkm-note">The bar is meters installed. The line is the day's plan (its target when no plan is uploaded).{rd.through && d.date && rd.through < d.date ? ` The newest figures are from ${day(rd.through)}.` : ''}</p>
        </Card>
        {card.data?.card && <Attention c={card.data.card} />}
        <Enablers d={d} hind={hind} card={card} />
        <Best d={d} />
        <Fold title="Day by day"><DayTable days={days} month={month} /></Fold>
      </div>
    </div>
  );
}

/* ---------- enablers: what the work depends on ---------- */
function Enablers({ d, hind, card }) {
  const h = hind.data && !hind.data._source?.startsWith('sample') ? hind.data : null;
  const kpis = arr(card.data?.card?.kpis);
  const quality = kpis.find((k) => /quality|ftar|first time|accept/i.test(`${k.name} ${k.code}`));
  const items = [
    { icon: CalendarCheck, label: 'Plan readiness', state: d.planFrom ? 'Ready' : 'Short', line: d.planFrom ? `Plan uploaded (${d.planFrom})` : 'No installation plan for the period' },
    { icon: OctagonAlert, label: 'Hindrances', state: !h ? null : h.open ? (h.oldestDays > 7 ? 'Short' : 'Watch') : 'Ready',
      line: h ? `${int(h.open)} open, ${int(h.metersBlocked)} consumers blocked${h.oldestDays != null ? `, oldest ${h.oldestDays} days` : ''}` : 'No hindrance file uploaded' },
    { icon: ShieldCheck, label: 'Quality', state: quality?.scored ? (quality.achievement >= 90 ? 'Ready' : quality.achievement >= 75 ? 'Watch' : 'Short') : null,
      line: quality ? `${quality.name}: ${quality.scored ? pct(quality.achievement, 0) : quality.flag || 'no figure'}` : 'No quality KPI on your card' },
    { icon: Package, label: 'Material', state: null, line: 'Not recorded in the system' },
    { icon: Users, label: 'Manpower', state: null, line: 'Not recorded in the system' },
  ];
  const TONE = { Ready: 'green', Watch: 'amber', Short: 'red' };
  return (
    <Card title="Enablers" note="information, not a score">
      <ul className="dkm-list">
        {items.map((it) => (
          <li key={it.label}>
            <it.icon size={18} aria-hidden="true" style={{ flex: 'none', color: 'var(--muted)', marginTop: 2 }} />
            <div className="grow"><b>{it.label}</b><span>{it.line}</span></div>
            <Pill tone={TONE[it.state]}>{it.state || 'No figure'}</Pill>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* ---------- best ever ---------- */
function Best({ d }) {
  const be = obj(obj(obj(d.game).bestEver).self);
  if (!be.day && !be.month) return null;
  return (
    <Card title="Best ever" note="meters installed">
      <ul className="dkm-list">
        {be.day && <li><div className="grow"><b>Best ever, day</b><span>{day(be.day.date)}</span></div><b>{int(be.day.value)}</b></li>}
        {be.month && <li><div className="grow"><b>Best ever, month</b><span>{monthWords(be.month.month)}</span></div><b>{int(be.month.value)}</b></li>}
      </ul>
    </Card>
  );
}

/* ---------- peer ranking ---------- */
function Peers({ league, role }) {
  const L = league.data;
  const cohort = arr(L?.cohorts).find((c) => arr(c.rows).some((r) => r.own));
  const rows = arr(cohort?.rows);
  const mine = rows.find((r) => r.own);
  const top = rows.slice(0, 5);
  const shown = mine && !top.includes(mine) ? [...top, mine] : top;
  return (
    <Card title="Peer ranking" note={L?.month ? monthWords(L.month) : ''}>
      {!role ? <p className="dkm-empty">Peer ranking is for a seat of the line.</p>
        : league.loading && !L ? <p className="dkm-empty">Loading…</p>
          : !cohort ? <p className="dkm-empty">{L?.reason || league.error || 'The ranking appears here when seats of your level have a plan.'}</p>
            : (
              <>
                <p className="dkm-note" style={{ marginTop: 0 }}>
                  {cohort.ranked && mine?.position != null ? `${mine.position} of ${cohort.scored} in ${cohort.name}.` : cohort.reason || `${cohort.name}.`}
                </p>
                <ul className="dkm-list">
                  {shown.map((r) => (
                    <li key={r.id} className={r.own ? 'mn-own' : ''}>
                      <span className="mn-rank">{r.position ?? '–'}</span>
                      <div className="grow"><b>{r.own ? `You: ${r.area || r.name}` : r.area || r.name}</b><span>{[r.own ? null : r.name, `${int(r.actual)} of ${int(r.plan)}`].filter(Boolean).join(' · ')}</span></div>
                      <b>{pct(r.score)}</b>
                    </li>
                  ))}
                </ul>
              </>
            )}
    </Card>
  );
}

/* ---------- the scorecard of the month ---------- */
function Scorecard({ card, month }) {
  const c = card.data?.card;
  const kp = arr(c?.kpis);
  return (
    <Card title="Scorecard" tip="KPI table: each KPI with its weight, plan, target, actual, achievement and points for the month" note={c ? `${c.monthLabel}, ${c.status === 'Live' ? 'running' : 'month ended'}` : monthWords(month)}>
      {card.loading && !card.data ? <p className="dkm-empty">Loading…</p>
        : !c ? <p className="dkm-empty">{card.data?.message || card.error || 'Your scorecard appears here when KPI targets are set for the month.'}</p>
          : (
            <>
              <div className="mn-score"><b>{c.score != null ? num(c.score, 0) : '–'}</b><span>/ 100 · {int(c.achieved)} of {int(c.scoredKpis)} KPIs at 90% or more</span></div>
              <div className="dkm-tbl-wrap">
                <table className="dkm-tbl mn-sc">
                  <thead><tr><th>KPI</th><th className="num">Weight</th><th className="num">Plan</th><th className="num">Target</th><th className="num">Actual</th><th className="num">Achievement</th><th className="num">Points</th></tr></thead>
                  <tbody>
                    {kp.map((k) => (
                      <tr key={k.code}>
                        <td><b>{k.name}</b><span className="sub">{k.code}</span></td>
                        <td className="num">{has(k.weight) ? `${figure(k.weight)}%` : '–'}</td>
                        <td className="num">{has(k.plan) ? figure(k.plan) : '–'}</td>
                        <td className="num">{has(k.target) ? (k.targetLabel || figure(k.target)) : '–'}</td>
                        <td className="num">{figure(k.actual)}</td>
                        <td className="num">{k.scored ? <span className={`mn-${toneOfPct(k.achievement)}`}>{pct(k.achievement, 0)}</span> : <span className="dkm-muted">{k.flag || '–'}</span>}</td>
                        <td className="num">{has(k.points) ? num(k.points, 1) : '–'}</td>
                      </tr>
                    ))}
                    <tr><td><b>Total</b></td><td className="num"><b>{figure(Math.round(kp.reduce((a, k) => a + (k.weight || 0), 0) * 100) / 100)}%</b></td><td /><td /><td /><td /><td className="num"><b>{num(kp.reduce((a, k) => a + (k.points || 0), 0), 1)}</b></td></tr>
                  </tbody>
                </table>
              </div>
              <p className="dkm-note">The month's card, a running figure until the month ends. The full card is on My card.</p>
            </>
          )}
    </Card>
  );
}

/* ---------- on demand ---------- */
function Fold({ title, children }) {
  return (
    <details className="dkm-card mn-fold">
      <summary>{title}</summary>
      <div className="mn-fold-body">{children}</div>
    </details>
  );
}

function DayTable({ days, month }) {
  const all = days.filter((x) => x.d.slice(0, 7) === month);
  const { items: rows, pager } = usePaged(all, 10, 'days', [10, 25, 50, 100]);
  if (!all.length) return <p className="dkm-empty">Each day of the month appears here with its counts once figures arrive.</p>;
  return (
    <>
      <p className="dkm-note" style={{ marginTop: 0 }}>Each day of {monthWords(month)}, newest first.</p>
      <div className="dkm-tbl-wrap">
        <table className="dkm-tbl">
          <thead><tr><th>Date</th><th className="num">Installed</th><th className="num">Good</th><th className="num">Plan</th><th className="num">% of plan</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.d}>
                <td>{day(r.d)} <span className="dkm-muted">{weekday(r.d)}</span>{!r.working && <span className="sub">Not a working day</span>}</td>
                <td className="num">{r.installs == null ? '–' : int(r.installs)}</td>
                <td className="num">{r.installs == null ? '–' : int(r.installs)}</td>
                <td className="num">{r.planned == null ? '–' : int(r.planned)}</td>
                <td className="num">{r.planned && r.installs != null ? pct((r.installs / r.planned) * 100, 0) : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </>
  );
}

function How() {
  return (
    <div className="dkm-small" style={{ display: 'grid', gap: 8 }}>
      <p style={{ margin: 0 }}><b>Plan</b> is the uploaded installation plan for the period (the monthly GEN_001 target when no plan is uploaded is shown apart, not as plan). A week's plan is the month plan over the week's working days.</p>
      <p style={{ margin: 0 }}><b>Target</b> is the monthly installation target (GEN_001) for the period, kept apart from the plan. Achieved is actual over target; left is target less actual; the rate to reach it is what is left over the same working days left as the ask rate.</p>
      <p style={{ margin: 0 }}><b>Actual</b> is valid WFM installations in your areas from the first day of the period to the day read to.</p>
      <p style={{ margin: 0 }}><b>Current rate</b> is the actual over the working days counted so far. <b>Ask rate</b> is what is left of the period plan over the working days left. Working days follow the Week and Month calendar masters.</p>
      <p style={{ margin: 0 }}><b>As of</b> reads the figures as if that day were today. With no date picked, the newest figures are read.</p>
      <p style={{ margin: 0 }}><b>Peer ranking</b> places seats of your level inside each cohort by meters installed as a percent of their target for the month; at least a few seats with a target are needed to rank.</p>
    </div>
  );
}

/* ---------- charts ---------- */
function Bars({ days }) {
  if (!days.length) return <p className="dkm-empty">Each day appears here with its installs once figures arrive.</p>;
  const W = 460, H = 210, L = 38, R = 8, T = 22, B = 36;
  const raw = Math.max(1, ...days.map((x) => Math.max(x.installs || 0, x.planned || 0)));
  const step = 10 ** Math.floor(Math.log10(raw)) * (raw / 10 ** Math.floor(Math.log10(raw)) > 5 ? 2 : raw / 10 ** Math.floor(Math.log10(raw)) > 2 ? 1 : 0.5);
  const top = Math.ceil(raw / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const slot = (W - L - R) / days.length, bw = Math.min(34, slot * 0.58);
  const xc = (i) => L + slot * (i + 0.5);
  const y = (v) => T + (H - T - B) * (1 - v / top);
  const tone = (x) => (x.planned ? (x.installs >= x.planned ? 'ok' : 'short') : 'none');
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="mn-chart" role="img" aria-label="Meters installed in the last 7 days against the plan">
        <defs>
          {['ok', 'short', 'none'].map((t) => (
            <linearGradient key={t} id={`mn-g-${t}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" className={`gs-${t}`} stopOpacity="1" /><stop offset="1" className={`gs-${t}`} stopOpacity=".55" />
            </linearGradient>
          ))}
        </defs>
        {ticks.map((t) => (
          <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 6} y={y(t) + 3.5} textAnchor="end" className="l">{t >= 1000 ? `${t / 1000}k` : t}</text></g>
        ))}
        {days.map((x, i) => {
          const h = x.installs == null ? 0 : Math.max(0, H - B - y(x.installs));
          return (
            <g key={x.d} className="mn-bar">
              <title>{`${day(x.d)}: ${x.installs == null ? 'no figure' : `${int(x.installs)} installed`}${x.planned != null ? `, plan ${int(x.planned)}` : ''}`}</title>
              <rect x={xc(i) - slot / 2 + 2} y={T} width={slot - 4} height={H - T - B} rx="8" className="hit" />
              {x.installs != null && <rect x={xc(i) - bw / 2} y={H - B - Math.max(h, 3)} width={bw} height={Math.max(h, 3)} rx="6" fill={`url(#mn-g-${tone(x)})`} />}
              {x.installs != null && <text x={xc(i)} y={H - B - Math.max(h, 3) - 6} textAnchor="middle" className="v">{int(x.installs)}</text>}
              {x.planned != null && <g className="plan"><line x1={xc(i) - bw / 2 - 5} x2={xc(i) + bw / 2 + 5} y1={y(x.planned)} y2={y(x.planned)} /><circle cx={xc(i) + bw / 2 + 5} cy={y(x.planned)} r="2.6" /></g>}
              <text x={xc(i)} y={H - 19} textAnchor="middle" className="d">{weekday(x.d)}</text>
              <text x={xc(i)} y={H - 7} textAnchor="middle" className="l">{new Date(`${x.d}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</text>
            </g>
          );
        })}
      </svg>
      <div className="mn-legend"><span className="ok">Plan met</span><span className="short">Below plan</span><span className="pl">Plan for the day</span></div>
    </>
  );
}

function Cumulative({ days }) {
  const [hot, setHot] = useState(null);
  const list = days.slice().reverse();
  if (!list.length) return <p className="dkm-empty">The month's plan and actual appear here when figures arrive.</p>;
  let p = 0, a = 0;
  const pts = list.map((x) => {
    p += x.planned || 0; if (x.installs != null) a += x.installs;
    return { d: x.d, plan: p, actual: x.installs == null ? null : a, dayPlan: x.planned, dayActual: x.installs, working: x.working };
  });
  const W = 520, H = 210, L = 46, R = 12, T = 14, B = 26;
  const raw = Math.max(1, ...pts.map((q) => Math.max(q.plan, q.actual || 0)));
  const mag = 10 ** Math.floor(Math.log10(raw)), r = raw / mag, step = mag * (r > 5 ? 2 : r > 2 ? 1 : 0.5);
  const top = Math.ceil(raw / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const x = (i) => L + (i * (W - L - R)) / Math.max(pts.length - 1, 1);
  const y = (v) => T + (H - T - B) * (1 - v / top);
  const line = (k) => pts.map((q, i) => (q[k] == null ? null : `${x(i)},${y(q[k])}`)).filter(Boolean).join(' ');
  const actualPts = pts.filter((q) => q.actual != null);
  const lastA = actualPts.length ? pts.indexOf(actualPts[actualPts.length - 1]) : -1;
  const short = (v) => (v >= 100000 ? `${num(v / 100000, 1)}L` : v >= 1000 ? `${num(v / 1000, v % 1000 ? 1 : 0)}k` : String(v));
  const move = (e) => {
    const b = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - b.left) / b.width) * W;
    setHot(Math.max(0, Math.min(pts.length - 1, Math.round(((px - L) / (W - L - R)) * (pts.length - 1)))));
  };
  const q = hot != null ? pts[hot] : null;
  const bw = 150, bx = q ? Math.min(Math.max(x(hot) - bw / 2, L), W - R - bw) : 0;
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="mn-chart mn-cum" role="img" aria-label="Plan and actual through the month, added up day by day" onMouseMove={move} onMouseLeave={() => setHot(null)}>
        <defs>
          <linearGradient id="mn-cum-a" x1="0" y1="0" x2="0" y2="1"><stop offset="0" className="gs-none" stopOpacity=".35" /><stop offset="1" className="gs-none" stopOpacity="0" /></linearGradient>
        </defs>
        {ticks.map((t) => (
          <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 6} y={y(t) + 3.5} textAnchor="end" className="l">{short(t)}</text></g>
        ))}
        {lastA > 0 && <polygon points={`${line('actual')} ${x(lastA)},${y(0)} ${x(0)},${y(0)}`} fill="url(#mn-cum-a)" />}
        <polyline points={line('plan')} className="planline" />
        {actualPts.length > 0 && <polyline points={line('actual')} className="actline" />}
        {actualPts.length === 1 && <circle cx={x(lastA)} cy={y(actualPts[0].actual)} r="3.5" className="dotA" />}
        {[0, Math.floor((pts.length - 1) / 2), pts.length - 1].filter((v, i, s) => s.indexOf(v) === i).map((i) => (
          <text key={i} x={x(i)} y={H - 7} textAnchor={i === 0 ? 'start' : i === pts.length - 1 ? 'end' : 'middle'} className="l">{day(pts[i].d)}</text>
        ))}
        {q && (
          <g className="tip" pointerEvents="none">
            <line x1={x(hot)} x2={x(hot)} y1={T} y2={H - B} className="cross" />
            <circle cx={x(hot)} cy={y(q.plan)} r="4" className="dotP" />
            {q.actual != null && <circle cx={x(hot)} cy={y(q.actual)} r="4.5" className="dotA" />}
            <rect x={bx} y={T} width={bw} height={q.actual != null ? 78 : 62} rx="8" className="box" />
            <text x={bx + 10} y={T + 16} className="t1">{day(q.d)}{q.working === false ? ' · not a working day' : ''}</text>
            <text x={bx + 10} y={T + 32} className="t2">Plan, added up: <tspan className="b">{int(q.plan)}</tspan></text>
            <text x={bx + 10} y={T + 47} className="t2">Actual, added up: <tspan className="b">{q.actual == null ? 'no figure' : int(q.actual)}</tspan></text>
            {q.actual != null && <text x={bx + 10} y={T + 63} className="t2">That day: <tspan className="b">{int(q.dayActual)}</tspan> of {q.dayPlan != null ? int(q.dayPlan) : '–'}</text>}
            {q.actual == null && <text x={bx + 10} y={T + 62} className="t2" opacity="0">.</text>}
          </g>
        )}
      </svg>
      <div className="mn-legend"><span className="a">Actual, added up</span><span className="p">Plan, added up</span></div>
    </>
  );
}
