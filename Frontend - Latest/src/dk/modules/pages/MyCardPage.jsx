import React, { useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { Printer, FileDown } from 'lucide-react';
import { exportPdf } from '../../../lib/exportTable';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Select, Card, Meter, Pill, num, int, pct, toneOfPct, usePaged } from '../kit';
import { LINE_ROLES } from './MinePage';
import './mine.css';
import './mycard.css';

/**
 * My card (DK /mycard): the signed-in person's own monthly scorecard, laid out as DK draws it: a summary band (who,
 * month, status, score, band), then "Your measures" grouped by category with each category's weight and points, each
 * measure with its weight, target, actual, achievement bar and points. Read from scorecard-card/<own role>/<month>.
 */
const has = (v) => v != null && v !== '';
const figure = (v) => (has(v) ? String(num(v, 2)).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') : '–');
const BAND = { green: 'Green band', amber: 'Amber band', red: 'Red band' };
const monthOptions = () => {
  const t = new Date(), out = [];
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(t.getFullYear(), t.getMonth() - i, 1);
    out.push({ id: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
  }
  return out;
};

export default function MyCardPage({ module, currentUser }) {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(startMonth(months));
  const dc = String(currentUser?.designationCode || '').toUpperCase();
  const role = LINE_ROLES.includes(dc) ? dc : null;
  const state = useDk(role ? `scorecard-card/${role}/${month}` : null);
  return (
    <Page title={module?.label || 'My card'} sub="Your own scorecard for the month"
      tools={<Select label="Month" options={months} value={month} onChange={setMonth} />}>
      {!role ? (
        <div className="dkm-card dkm-empty">My card is for a seat of the line (SH, CPM, CI, DI or SDI).</div>
      ) : (
        <Loaded state={state}>{(d) => {
          // the answer falls back to another seat of the role when the viewer has none: never show someone else's card
          const own = d.card && (!currentUser?.employeeCode || d.card.empCode === currentUser.employeeCode);
          return own ? <Card_ c={d.card} message={d.message} />
            : <div className="dkm-card dkm-empty">{d.message && !d.card ? d.message : 'No scorecard is set for you for this month.'}</div>;
        }}</Loaded>
      )}
    </Page>
  );
}

/** The scorecard as a PDF: who, month and score, then each KPI with its UOM, weight, plan, target, actual, achievement, points. */
function downloadPdf(c, kp) {
  const text = (v) => (has(v) ? figure(v) : '');
  exportPdf(
    `scorecard_${c.name || 'card'}_${c.monthLabel || ''}`,
    `Scorecard: ${c.name || ''}`,
    ['Category', 'KPI', 'Code', 'UOM', 'Weight %', 'Plan', 'Target', 'Actual', 'Achievement %', 'Points'],
    kp.map((k) => [k.category, k.name, k.code, k.unit, text(k.weight), text(k.plan), has(k.target) ? (k.targetLabel || figure(k.target)) : '', text(k.actual),
      k.scored ? num(k.achievement, 1) : (k.flag || 'Not scored'), has(k.points) ? num(k.points, 1) : '']),
    [[c.roleTitle, c.project, c.area].filter(Boolean).join(' · '), `${c.monthLabel || ''} · ${c.status === 'Live' ? 'running, not closed' : 'month ended'} · score ${c.score != null ? num(c.score, 1) : '–'} out of 100`],
  );
}

export function Attention({ c }) {
  return (
      <section className="dkm-card">
        <h3><span>Needs attention</span></h3>
        {(c.attention || []).length ? (
          <ul className="dkm-list">
            {c.attention.map((a) => (
              <li key={a.code}><Pill tone={a.priority === 'High' ? 'red' : 'amber'}>{a.priority}</Pill><div className="grow"><b>{a.kpi}</b><span>{a.action}</span></div><b>{num(a.gap, 0)}% short</b></li>
            ))}
          </ul>
        ) : <p className="dkm-empty">No measure is below 90% of its target.</p>}
      </section>
  );
}

export function Card_({ c, message, hideAttention }) {
  const kp = c.kpis || [];
  const tone = c.score == null ? null : toneOfPct(c.score);
  const groups = useMemo(() => {
    const m = new Map();
    kp.forEach((k) => { const g = m.get(k.category) || { name: k.category, items: [], weight: 0, points: 0 }; g.items.push(k); g.weight += k.weight || 0; g.points += k.points || 0; m.set(k.category, g); });
    return [...m.values()];
  }, [kp]);
  // The measures page by page (a category heading shows over its measures on that page).
  const { items: pageKp, pager } = usePaged(kp, 10, 'measures', [10, 25, 50, 100]);
  const onPage = new Set(pageKp);
  const shownGroups = groups.map((g) => ({ ...g, shown: g.items.filter((k) => onPage.has(k)) })).filter((g) => g.shown.length);
  const wTotal = kp.reduce((a, k) => a + (k.weight || 0), 0);
  const live = c.status === 'Live';
  return (
    <div className="mc">
      <section className="dkm-card mc-sum">
        <div className="mc-sum-top">
          <div>
            <small>{c.roleTitle}{c.project ? ` · ${c.project}` : ''}</small>
            <h2>{c.name}</h2>
            <small>{[c.area, c.empCode ? `Emp ID ${c.empCode}` : null].filter(Boolean).join(' · ')}</small>
          </div>
          <span style={{ display: 'inline-flex', gap: 6 }}>
            <button type="button" className="mc-print" onClick={() => downloadPdf(c, kp)} title="Download this scorecard as a PDF"><FileDown size={14} aria-hidden="true" /> PDF</button>
            <button type="button" className="mc-print" onClick={() => window.print()}><Printer size={14} aria-hidden="true" /> Print</button>
          </span>
        </div>
        <div className="mc-month"><b>{c.monthLabel}</b><Pill tone={live ? 'info' : 'warn'}>{live ? 'Running, not closed' : 'Month ended'}</Pill></div>
        <div className="mc-score">
          <b className={tone ? `mn-${tone}` : ''}>{c.score != null ? num(c.score, 1) : '–'}</b>
          <span>out of 100</span>
          {tone && <Pill tone={tone}>{BAND[tone]}</Pill>}
        </div>
        <p className="dkm-note">
          {int(kp.length)} weighted measure{kp.length === 1 ? '' : 's'} in {int(groups.length)} {groups.length === 1 ? 'category' : 'categories'}; weights add up to {figure(Math.round(wTotal * 100) / 100)}.
          {c.scoredKpis < kp.length ? ` ${int(c.scoredKpis)} scored; a measure with no target or no data earns 0 points.` : ''}
        </p>
      </section>

      <section className="dkm-card">
        <h3><span>Your measures <small>{c.achieved} of {c.scoredKpis} at 90% or more of target</small></span></h3>
        <div className="mc-scroll"><div className="mc-inner">
        <div className="mc-head"><span>KPI</span><span className="num">Weight</span><span className="num">Plan</span><span className="num">Target</span><span className="num">Actual</span><span>Achievement</span><span className="num">Points</span></div>
        {shownGroups.map((g) => (
          <div key={g.name} className="mc-group">
            <div className="mc-gh"><b>{g.name}</b><span>weight {figure(Math.round(g.weight * 100) / 100)}% · {num(g.points, 1)} of {figure(Math.round(g.weight * 100) / 100)} points</span></div>
            {g.shown.map((k) => (
              <div key={k.code} className="mc-row">
                <div className="mc-kpi"><b>{k.name}</b>
                  {k.unit ? <span>UOM: {k.unit}</span> : null}</div>
                <span className="num">{has(k.weight) ? `${figure(k.weight)}%` : '–'}</span>
                <span className="num">{has(k.plan) ? figure(k.plan) : '–'}</span>
                <span className="num">{has(k.target) ? (k.targetLabel || figure(k.target)) : '–'}</span>
                <span className="num">{figure(k.actual)}{k.unit && has(k.actual) ? <i> {k.unit}</i> : null}</span>
                <span>{k.scored ? <Meter value={Math.min(k.achievement, 100)} tone={toneOfPct(k.achievement)} label={pct(k.achievement, 1)} /> : <span className="dkm-muted">Not scored</span>}</span>
                <span className="num">{has(k.points) ? num(k.points, 1) : '–'}{has(k.points) && has(k.weight) ? <i> of {figure(k.weight)}</i> : null}</span>
              </div>
            ))}
          </div>
        ))}
        <div className="mc-row mc-total">
          <div className="mc-kpi"><b>Total (weight and points)</b></div>
          <span className="num">{figure(Math.round(wTotal * 100) / 100)}%</span><span /><span /><span />
          <span />
          <span className="num">{num(kp.reduce((a, k) => a + (k.points || 0), 0), 1)}</span>
        </div>
        </div></div>
        {pager}
        <p className="dkm-note"><b>Performance Scoring Methodology:</b> Achievement is measured against each KPI limits (LL and UL: below the lower limit it earns 0, at the upper limit 100%). Each KPI's weighted score is calculated as Achievement % (capped at 100%) × KPI Weight ÷ 100; they add up to the score out of 100. A measure with no target or no data earns 0. Green 90% or more, amber 75 to 89%, red below 75%.</p>
      </section>

      {!hideAttention && <Attention c={c} />}
      {message && <p className="dkm-note">{message}</p>}
    </div>
  );
}



