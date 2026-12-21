import React, { useEffect, useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Pill, Rag, Seg, Select, num, int, day, words } from '../kit';
import './league.css';

/**
 * League (DK /league): seats of one level ranked inside cohorts of like areas. Level switch, cohort chips, the open
 * cohort's table (position, holder and area, score, band, zone), "How the league works" and the fairness checks.
 * From league/<role>.
 */
const AREA = { EH: 'Project', CPM: 'Project', CI: 'Circle', DI: 'Division', SDI: 'Sub-division' };
const ZONE_TONE = { leading: 'green', steady: '', support: 'red' };
const arr = (v) => (Array.isArray(v) ? v : []);
const has = (v) => v != null && v !== '';
const f1 = (v) => (v == null ? '–' : num(v, 1));
const ord = (n) => (n == null ? '–' : `${n}${['th', 'st', 'nd', 'rd'][(n % 100 >= 11 && n % 100 <= 13) ? 0 : Math.min(n % 10, 4) % 4]}`);

const csvCell = (x) => `"${String(x ?? '').replace(/"/g, '""')}"`;
const monthOptions = () => {
  const t = new Date(), out = [];
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(t.getFullYear(), t.getMonth() - i, 1);
    out.push({ id: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
  }
  return out;
};
function download(name, rows) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([`\ufeff${rows.map((r) => r.map(csvCell).join(',')).join('\r\n')}\r\n`], { type: 'text/csv' }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function LeaguePage({ module }) {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(startMonth(months));
  const [role, setRole] = useState('CI');
  const state = useDk(`league/${role}/${month}`);
  const d = state.data;
  const roles = arr(d?.roles).length ? d.roles : [{ id: 'CI', label: 'CI' }];
  return (
    <Page title={module?.label || 'League'} sub={d?.month ? `${day(d.month)}${d.status ? ` · ${words(d.status)}` : ''}${d.asOf ? ` · data to ${day(d.asOf)}` : ''}` : ''}
      tools={<><Select label="Month" options={months} value={month} onChange={setMonth} />{d?.cohorts?.length ? <button type="button" className="lg-dl" onClick={() => download(`league-${role}-${d.month}.csv`, [
        ['Cohort', 'Position', 'Holder', 'Area', 'Where', 'Score', 'Band', 'Zone'],
        ...d.cohorts.flatMap((c) => arr(c.rows).map((r) => [c.name, r.position ?? '', r.name, r.area, r.where, r.score ?? '', r.band || '', r.zoneLabel || ''])),
      ])}>Download CSV</button> : null}</>}>
      <div className="lg-levels">
        <span>Level</span>
        <Seg label="Level" options={roles.map((r) => ({ id: r.id, label: AREA[r.id] || r.label }))} value={role} onChange={setRole} />
      </div>
      <Loaded state={state}>{(data) => <Body d={data} key={role} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const cohorts = arr(d.cohorts);
  const [pick, setPick] = useState(cohorts[0]?.id);
  useEffect(() => { if (!cohorts.some((c) => c.id === pick)) setPick(cohorts[0]?.id); }, [cohorts.map((c) => c.id).join(','), pick]);
  const c = cohorts.find((x) => x.id === pick) || cohorts[0];
  const fair = d.fairness || {};
  const rules = d.rules || {};
  if (!cohorts.length) return <Card title="League"><p className="dkm-empty">{d.message || d.reason || 'No cohorts this month.'}</p></Card>;
  return (
    <div className="lg">
      <div className="lg-chips" role="tablist" aria-label="Cohort">
        <span>Cohort</span>
        {cohorts.map((x) => (
          <button key={x.id} type="button" role="tab" aria-selected={x.id === c.id} className={`lg-chip${x.id === c.id ? ' on' : ''}`} onClick={() => setPick(x.id)}>
            {x.name} <small>{x.seats}</small>
          </button>
        ))}
      </div>
      <div className="lg-flags">
        {d.status === 'in-progress' && <Pill tone="amber">Month running</Pill>}
        {d.weightsConfirmed == null && <Pill tone="amber">Weights are a draft</Pill>}
        {d.confirmed == null && <Pill tone="info">Live figures, not stored</Pill>}
      </div>
      <details className="lg-how">
        <summary>How the league works</summary>
        <p>{d.reason}</p>
        <p>A cohort is a group of like areas whose seats are ranked against each other. A cohort needs at least {rules.minRanked ?? 3} seats with a target to be ranked. The top {Math.round((rules.topShare ?? 0.25) * 100)}% are Leading and the bottom {Math.round((rules.bottomShare ?? 0.25) * 100)}% Need support. {d.appraisal}</p>
      </details>

      <Card title={c.name} note={`${int(c.seats)} seats · ${int(c.scored)} scored`} right={c.ranked ? <Pill tone="green">Ranked</Pill> : <Pill tone="amber">Not ranked</Pill>}>
        {has(c.description) && <p className="dkm-note" style={{ marginTop: 0 }}>{c.description}</p>}
        {c.reason && <p className="dkm-note">{c.reason}</p>}
        <p className="lg-sub">{c.name}, ranked inside this cohort</p>
        <div className="lg-scroll">
          <table className="lg-t">
            <thead><tr><th>Position</th><th>Holder and area</th><th className="num">Score</th><th>Band</th><th>Zone</th></tr></thead>
            <tbody>
              {arr(c.rows).map((r) => (
                <tr key={r.id} className={r.own ? 'me' : ''}>
                  <td><b>{r.position == null ? '–' : ord(r.position)}</b>{r.movement && <small title={r.movement.text}> {r.movement.symbol}{r.movement.by ?? ''}</small>}</td>
                  <td><b>{r.name || 'Vacant'}</b>{r.own && <> <Pill tone="info">You</Pill></>}<small>{[r.area, r.where].filter(Boolean).join(' · ')}{r.note ? ` · ${r.note}` : ''}</small></td>
                  <td className="num">{f1(r.score)}</td>
                  <td>{r.band ? <Rag value={r.band} /> : '–'}</td>
                  <td>{r.zoneLabel ? <Pill tone={ZONE_TONE[r.zone] ?? ''}>{r.zoneLabel}</Pill> : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Fairness checks are hidden (requested); set SHOW_FAIRNESS to bring them back. */}
      {SHOW_FAIRNESS && <Card title="Fairness checks" note="worked out from the scores on this page">
        <p className="dkm-note" style={{ marginTop: 0 }}>A cohort whose median is far from the median of all cohorts may be grouped wrongly, or its targets may not fit its conditions.</p>
        <p className="lg-sub">Spread of scores in each cohort</p>
        <div className="lg-scroll">
          <table className="lg-t">
            <thead><tr><th>Cohort</th><th className="num">Seats</th><th className="num">Scored</th><th className="num">Lowest</th><th className="num">Lower quarter</th><th className="num">Median</th><th className="num">Upper quarter</th><th className="num">Highest</th><th className="num">Median against all</th></tr></thead>
            <tbody>
              {arr(fair.cohorts).map((f) => (
                <tr key={f.name}><td><b>{f.name}</b></td><td className="num">{f.seats}</td><td className="num">{f.n}</td><td className="num">{f1(f.min)}</td><td className="num">{f1(f.q1)}</td><td className="num">{f1(f.median)}</td><td className="num">{f1(f.q3)}</td><td className="num">{f1(f.max)}</td><td className="num">{f.gap == null ? '–' : `${f.gap > 0 ? '+' : ''}${f1(f.gap)}`}</td></tr>
              ))}
              <tr className="all"><td><b>All cohorts</b></td><td colSpan="4" /><td className="num">{f1(fair.overallMedian)}</td><td colSpan="3" /></tr>
            </tbody>
          </table>
        </div>
        <p className="dkm-note">{arr(fair.warnings).length ? arr(fair.warnings).join(' ') : `No cohort median is more than ${rules.medianGap ?? 10} points from the median of all cohorts.`}</p>
      </Card>}
    </div>
  );
}
const SHOW_FAIRNESS = false;

