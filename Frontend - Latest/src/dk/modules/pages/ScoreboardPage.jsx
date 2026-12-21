import React, { useState } from 'react';
import { CheckCircle2, Circle, Target, TrendingUp, Gauge, Flag, Trophy, ClipboardList, Activity, Calendar } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Seg, int, num, pct, day, words, toneOfPct } from '../kit';
import PeriodStepper from '../../PeriodStepper';
import './scorecard.css';

/** Scoreboard: the period's plan, actual, target, rates and the day / week / period figures, drawn like the Scorecard. */
const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'MTD' },
  { id: 'quarter', label: 'QTD' },
  { id: 'year', label: 'YTD' },
];
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const has = (v) => v != null && v !== '';
const STATE_TONE = { closed: 'green', done: 'green', open: 'amber', overdue: 'red', none: '' };
const dot = (p) => `sc-dot ${p == null ? '' : toneOfPct(p)}`;

function Tile({ tone, icon: Icon, label, value, sub }) {
  return (
    <div className={`sc-tile ${tone}`}>
      <span className="ico" aria-hidden="true"><Icon size={18} /></span>
      <div style={{ minWidth: 0 }}>
        <div className="l">{label}</div>
        <div className="v">{value}</div>
        {sub && <div className="d">{sub}</div>}
      </div>
    </div>
  );
}

export default function ScoreboardPage({ module }) {
  const [period, setPeriod] = useState('month'); // lands on MTD; the user's choice is kept while the page is open
  const [on, setOn] = useState('');              // '' = the current period; else the last day of a past one (stepper)
  const state = useDk(on ? `scoreboard/${period}/${on}` : `scoreboard/${period}`);
  const d0 = state.data || {};
  const options = arr(d0.periods).length ? arr(d0.periods).filter((p) => PERIODS.some((q) => q.id === p.id)) : PERIODS;
  return (
    <Page title={module.label} sub={state.data ? 'My Scoreboard' : module.hint} tools={<>
      <Seg label="Period" options={options.length ? options : PERIODS} value={period} onChange={(p) => { setPeriod(p); setOn(''); }} />
      <PeriodStepper kind={period} value={on} onChange={setOn} />
    </>}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const dy = obj(d.day), lt = obj(dy.latest), s = obj(d.summary), wk = obj(d.week), area = obj(d.area), me = obj(d.me);
  const dyTarget = dy.target ?? dy.targetPerDay ?? null;
  const dyDone = dy.done ?? (dy.working === false ? null : 0);
  // Today and Week read the month's rates; Month / Quarter / Year their own period's
  const monthBase = d.period === 'today' || d.period === 'week';
  const rates = monthBase ? obj(dy.rates) : s;
  const cur = obj(rates.current), req = obj(rates.required);
  const unit = d.period === 'quarter' ? 'Quarter' : d.period === 'year' ? 'Year' : 'Month';
  const g = obj(d.game), ring = obj(g.ring), streak = obj(g.streak), best = obj(g.best), be = obj(obj(g.bestEver).self);
  const tc = obj(d.toClose), rd = obj(d.reading), markers = arr(g.markers);
  const sAct = s.actual ?? 0;
  // As on Today: once the plan of a month / quarter / year is met, the figures follow the TARGET
  const planMet = ['month', 'quarter', 'year'].includes(d.period) && s.plan != null && s.gap != null && s.gap <= 0
    && s.target != null && s.target > 0;
  const tLeft = planMet ? Math.max(s.target - sAct, 0) : null;
  const aimPct = planMet ? s.targetPct : s.plan != null ? s.pct : s.targetPct;
  const rows = [
    { id: 'today', label: 'Today', sub: day(dy.date), plan: dy.planPerDay, actual: dyDone, target: dyTarget,
      pct: dy.planPerDay && dyDone != null ? (dyDone / dy.planPerDay) * 100 : dy.pct,
      tpct: dyTarget && dyDone != null ? (dyDone / dyTarget) * 100 : null, gap: dy.planPerDay != null && dyDone != null ? Math.max(dy.planPerDay - dyDone, 0) : dy.remaining },
    { id: 'week', label: 'This week', sub: wk.from ? `${day(wk.from)} to ${day(wk.to)}` : '', plan: wk.plan, actual: wk.actual, target: wk.target, pct: wk.pct, tpct: wk.targetPct, gap: wk.gap },
    { id: 'period', label: `This period`, sub: s.label, plan: s.plan, actual: sAct, target: s.target, pct: s.pct, tpct: s.targetPct, gap: planMet ? tLeft : s.gap, byTarget: planMet },
  ];
  const status = dy.working === false ? 'Not a working day' : dy.reported ? 'Reported' : 'Not reported yet';
  return (
    <div className="sc">
      {d.message && <div className="sc-card"><p className="sc-note" style={{ margin: 0 }}>{d.message}</p></div>}

      <div className="sc-head">
        <span className="sc-av" aria-hidden="true"><Gauge size={22} /></span>
        <div className="sc-who"><b>{me.name || area.name || 'Scoreboard'}</b><small>{area.name ? `${area.name}${area.level ? ` (${area.level})` : ''}` : ''}</small></div>
        <div className="sc-fact"><small>Reporting period</small><b>{s.label || '–'}</b></div>
        <div className="sc-fact"><small>As of</small><b>{d.asOf ? day(d.asOf) : '–'}</b></div>
        {s.from && <div className="sc-fact"><small>Counted</small><b>{day(s.from)} to {day(s.to)}</b></div>}
        <span className="sc-status"><span className={`sc-dot ${dy.reported ? 'green' : 'amber'}`} />Today: {status}</span>
      </div>

      <div className="sc-tiles six" aria-label="The period">
        <Tile tone="blue" icon={Flag} label={`Plan, ${s.label || 'period'}`} value={int(s.plan)}
          sub={s.plan == null ? 'No plan uploaded yet' : s.planToDate != null && d.period !== 'today' ? `to date ${int(s.planToDate)} (${pct(s.pctToDate)})` : null} />
        <Tile tone={aimPct == null ? 'orange' : toneOfPct(aimPct) === 'green' ? 'green' : toneOfPct(aimPct) === 'red' ? 'red' : 'orange'} icon={CheckCircle2} label="Actual" value={int(sAct)}
          sub={planMet ? `${pct(s.targetPct)} of target (plan met)` : s.pct != null ? `${pct(s.pct)} of plan` : s.targetPct != null ? `${pct(s.targetPct)} of target` : null} />
        <Tile tone="purple" icon={Target} label="Target" value={int(s.target)} sub={s.targetPct != null ? `${pct(s.targetPct)} vs target` : 'No GEN_001 target'} />
        <Tile tone={planMet ? (tLeft > 0 ? 'red' : 'green') : s.gap > 0 ? 'red' : 'green'} icon={TrendingUp} label={planMet ? 'Gap to target' : 'Gap'}
          value={int(planMet ? tLeft : s.gap)}
          sub={planMet ? `plan met, ${int(sAct - s.plan)} ahead` : s.gap > 0 ? 'still to go' : s.gap != null ? 'plan met' : null} />
        <Tile tone={cur.perDay != null && req.perDay != null ? (cur.perDay >= req.perDay ? 'green' : 'red') : 'blue'} icon={Activity} label={`Current rate, ${unit}`} value={int(cur.perDay)}
          sub={cur.days ? `per day, over ${cur.days} day${cur.days === 1 ? '' : 's'}` : null} />
        <Tile tone="orange" icon={Gauge} label={`Required rate, ${unit}`} value={req.perDay != null ? num(req.perDay, 1) : '0'}
          sub={req.daysLeft != null ? `per day, ${req.daysLeft} days left${req.basis === 'target' ? ', to reach the target' : ', to reach the plan'}` : 'The period has ended'} />
      </div>

      <div className="sc-two">
        <section className="sc-card">
          <h3><Calendar size={16} />Plan against actual <small>{s.label}</small></h3>
          <div style={{ overflowX: 'auto' }}>
            <table className="sc-tbl">
              <thead><tr><th>Period</th><th className="num">Plan</th><th className="num">Actual</th><th className="num">% of plan</th><th className="num">Target</th><th className="num">Vs target</th><th className="num">Gap</th><th className="c">Status</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.label}{r.sub && <small>{r.sub}</small>}</td>
                    <td className="num">{has(r.plan) ? int(r.plan) : '–'}</td>
                    <td className="num">{has(r.actual) ? int(r.actual) : '–'}</td>
                    <td className="num">{has(r.pct) ? pct(r.pct) : '–'}</td>
                    <td className="num">{has(r.target) ? int(r.target) : '–'}</td>
                    <td className="num">{has(r.tpct) ? pct(r.tpct) : '–'}</td>
                    <td className="num">{has(r.gap) ? int(r.gap) : '–'}</td>
                    <td className="c"><span className={dot(r.byTarget ? r.tpct : has(r.pct) ? r.pct : r.tpct)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="sc-note">Plan = the uploaded installation plan; target apart. Green 90% or more · Amber 75–89% · Red below 75%.
            {lt.d && lt.d !== dy.date ? ` Nothing is reported for ${day(dy.date)} yet; newest figures ${day(lt.d)} (${int(lt.done)} done).` : ''}</p>
        </section>

        <section className="sc-card">
          <h3><Trophy size={16} />Game <small>{ring.date ? `ring for ${day(ring.date)}` : ''}</small></h3>
          <div className="sc-ring">
            <b>{pct(ring.pct, 0)}</b>
            <div className="sc-bar"><i className={ring.met ? 'green' : toneOfPct(ring.pct)} style={{ width: `${Math.min(ring.pct || 0, 100)}%` }} /></div>
          </div>
          <p className="sc-note" style={{ margin: '0 0 8px' }}>{int(ring.done)} of {int(ring.target)} {ring.met ? '– target met' : '– target not met'}</p>
          <ul className="sc-list">
            <li><div className="grow">Streak</div><b>{int(streak.days)} day{streak.days === 1 ? '' : 's'}{streak.running ? ' (running)' : ''}</b></li>
            {best.d && <li><div className="grow">Best day</div><b>{day(best.d)}: {int(best.installs)}</b></li>}
            {be.day && <li><div className="grow">Best day ever</div><b>{day(be.day.date)}: {int(be.day.value)}</b></li>}
            {be.month && <li><div className="grow">Best month ever</div><b>{day(be.month.month)}: {int(be.month.value)}</b></li>}
          </ul>
        </section>
      </div>

      <div className="sc-two even">
        <section className="sc-card">
          <h3><CheckCircle2 size={16} />Markers <small>{markers.length ? `${markers.filter((m) => m.earned).length} of ${markers.length} earned, through ${day(rd.through || d.asOf)}` : ''}</small></h3>
          {markers.length ? (
            <ul className="sc-list">
              {markers.map((m) => (
                <li key={m.id || m.label}>
                  {m.earned ? <CheckCircle2 size={18} aria-hidden="true" style={{ color: '#16a34a', flex: 'none' }} /> : <Circle size={18} aria-hidden="true" style={{ color: '#94a3b8', flex: 'none' }} />}
                  <div className="grow"><b>{m.label}</b>{!m.earned && m.hint ? <small>{m.hint}</small> : null}</div>
                  <span className={`sc-pill ${m.earned ? 'green' : ''}`}>{m.earned ? 'Earned' : 'Not yet'}</span>
                </li>
              ))}
            </ul>
          ) : <p className="sc-empty">No markers.</p>}
        </section>
        <section className="sc-card">
          <h3><ClipboardList size={16} />To close today <small>{tc.total != null ? `${int(tc.closed)} of ${int(tc.total)} closed` : ''}</small></h3>
          {arr(tc.items).length ? (
            <ul className="sc-list">
              {arr(tc.items).map((t, i) => (
                <li key={t.id || i}>
                  <div className="grow"><b>{t.label}</b>{t.text ? <small>{t.text}</small> : null}</div>
                  <span className={`sc-pill ${t.overdue ? 'red' : STATE_TONE[t.state] ?? ''}`}>{words(t.state || '–')}</span>
                </li>
              ))}
            </ul>
          ) : <p className="sc-empty">Nothing to close.</p>}
        </section>
      </div>

      <p className="sc-note">
        Reading figures through {day(rd.through || d.asOf)}{rd.latest ? `, latest data ${day(rd.latest)}` : ''}{rd.picked ? `, picked ${day(rd.picked)}` : ''}.
        {d.planFrom ? ` Plan from ${d.planFrom}.` : ''}
      </p>
    </div>
  );
}