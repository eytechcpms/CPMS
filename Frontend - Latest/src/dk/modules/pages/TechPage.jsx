import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Seg, int, num } from '../kit';
import PeriodStepper from '../../PeriodStepper';
import './tech.css';

/**
 * Technician page (an installer's own screen, phone first, as the DK technician app): the latest job with its checks, the
 * period's installations against the installer's own goal (ring), the goal bar, and the jobs. Period buttons and stepper
 * are the same as on Today (Day, WTD, MTD, QTD, YTD, as of a day). All from the installer's own WFM installations
 * (`tech/<period>[/at-<day>]`, app/management/dk_live/tech.py); no points system.
 */
const PERIODS = [
  { id: 'today', label: 'Day', name: 'the day', goal: 'Daily goal' },
  { id: 'week', label: 'Week', name: 'the week', goal: 'Weekly goal' },
  { id: 'month', label: 'MTD', name: 'the month', goal: 'Monthly goal' },
  { id: 'quarter', label: 'QTD', name: 'the quarter', goal: 'Quarter goal' },
  { id: 'year', label: 'YTD', name: 'the year', goal: 'Yearly goal' },
];
const dayLabel = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'short' });
const shortDay = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
const timeOf = (iso) => (iso ? new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '–');
const DONE = (s) => Boolean(s) && !/hold|pend|reject|return|open/i.test(String(s));

export default function TechPage({ module }) {
  const [period, setPeriod] = useState('today');
  const [asOf, setAsOf] = useState('');
  const state = useDk(`tech/${period}${asOf ? `/at-${asOf}` : ''}`);
  const P = PERIODS.find((p) => p.id === period);
  return (
    <Page title={module?.label || 'My installations'} sub="Your installations, from the WFM app" tools={<>
      <Seg label="Period" options={PERIODS.map((p) => ({ id: p.id, label: p.label }))} value={period} onChange={(p) => { setPeriod(p); setAsOf(''); }} />
      <PeriodStepper kind={period} value={asOf} onChange={setAsOf} />
    </>}>
      <Loaded state={state}>{(d) => <Body d={d} P={P} />}</Loaded>
    </Page>
  );
}

function Ring({ value, of }) {
  const r = 30, c = 2 * Math.PI * r, f = of ? Math.min(value / of, 1) : 0;
  return (
    <div className="dkt-ring" aria-label={`${value} of ${of}`}>
      <svg viewBox="0 0 72 72" width="72" height="72">
        <circle cx="36" cy="36" r={r} className="bg" />
        <circle cx="36" cy="36" r={r} className="fg" strokeDasharray={`${c * f} ${c}`} transform="rotate(-90 36 36)" />
      </svg>
      <b>{value}/{of}</b>
    </div>
  );
}

function Steps({ job }) {
  const steps = [
    { k: 'Installed', on: job.valid },
    { k: 'L1 check', on: DONE(job.l1), note: job.l1 },
    { k: 'L2 check', on: DONE(job.l2), note: job.l2 },
  ];
  return (
    <div className="dkt-steps">
      {steps.map((s) => (
        <div key={s.k} className={s.on ? 'on' : ''}><i /><span>{s.k}</span>{s.note && <small>{s.note}</small>}</div>
      ))}
    </div>
  );
}

function Body({ d, P }) {
  const [shown, setShown] = useState(5); // the jobs list starts short; Show more adds ten
  const p = d.person || {}, c = d.cards || {}, g = d.goal || {}, per = d.period || {};
  if (!d.asOf) return <div className="dkt-wrap"><div className="dkt-card"><h2>Hello {p.name}</h2><p className="dkt-mute">{d.message}</p></div></div>;
  const day = d.kind === 'today';
  const jobs = d.jobs || [];
  const job = jobs[0];
  const left = Math.max((g.period || 0) - (g.periodValid || 0), 0);
  const pct = g.period ? Math.min(Math.round((g.periodValid / g.period) * 100), 100) : 0;
  const met = g.periodValid >= g.period;
  const range = day ? dayLabel(per.end) : `${shortDay(per.start)} to ${shortDay(per.end)}`;
  const bars = d.bars || [];
  const max = Math.max(1, ...bars.map((b) => b.valid));
  return (
    <div className="dkt-wrap">
      <div className="dkt-head">
        <small>{[p.subdivision, p.circle].filter(Boolean).join(' · ')}</small>
        <h2>{p.name}</h2>
        <small>Installer {p.id}{p.project ? ` · ${p.project}` : ''}{day && d.stale > 1 ? ` · latest data ${dayLabel(d.asOf)} (${d.stale} days ago)` : ''}</small>
      </div>

      {job && (
        <section className="dkt-card dkt-job">
          <div className="dkt-job-top"><small>Latest job</small><span className={job.valid ? 'ok' : 'bad'}>{job.valid ? 'Counted' : 'Not counted'}</span></div>
          <h3>{job.type || job.category || 'Installation'}</h3>
          <p>{job.area || p.subdivision || ''}</p>
          <p className="dkt-mute">Meter {job.serial || '–'} · {shortDay(job.at.slice(0, 10))}, {timeOf(job.at)}{job.check ? ' · Check meter' : ''}</p>
          {!job.valid && job.reason && <p className="dkt-warn">{job.reason}</p>}
          <Steps job={job} />
        </section>
      )}

      <section className="dkt-card">
        <div className="dkt-prog">
          <Ring value={g.periodValid} of={g.period} />
          <p><b>{met ? `Goal met: ${g.periodValid} of ${g.period} (${range}).` : `${range}: ${g.periodValid} of ${g.period}.`}</b>{' '}
            {g.streak > 0 ? `${g.streak} day${g.streak === 1 ? '' : 's'} in a row at the daily goal.` : 'No run at the daily goal at the moment.'}</p>
        </div>
        <div className="dkt-tiles">
          <div><b>{int(c.valid)}</b><span>Meters in {P.name}</span></div>
          <div><b>{int(c.activeDays)}</b><span>Days worked</span></div>
          <div><b>{int(g.streak)}</b><span>Days in a row, goal met</span></div>
        </div>
        <div className="dkt-goalrow"><span>{P.goal}</span><b>{int(g.periodValid)}/{int(g.period)}</b></div>
        <div className="dkt-bar"><i style={{ width: `${pct}%` }} /></div>
        <p className="dkt-mute">{left > 0 ? `${int(left)} more good meters in ${P.name} to meet it.` : 'Goal met.'}</p>
        <div className="dkt-chips">
          <span>{c.rank} of {c.of} in your sub-division</span>
          <span>{c.perDay == null ? '–' : num(c.perDay, 1)} a day worked</span>
          <span>{c.entries ? Math.round((c.accepted / c.entries) * 100) : '–'}% accepted</span>
        </div>
        <p className="dkt-mute dkt-how"><b>How the goals work.</b> The daily goal is {g.day} meters a day for every installer; the other goals are that times the days of the period (Sundays off). Only valid installations count.</p>
      </section>

      <section className="dkt-card">
        <h3 className="dkt-h">{day ? 'Last 30 days' : ['quarter', 'year'].includes(d.kind) ? 'Month by month' : 'Day by day'}</h3>
        <div className="dkt-bars" role="img" aria-label="Installations in the period">
          {bars.map((b, i) => (
            <div key={`${b.label}-${i}`} title={`${b.date || b.label}: ${b.valid}`}>
              <i className={day || ['week', 'month'].includes(d.kind) ? (b.valid >= g.day ? 'hit' : '') : ''} style={{ height: `${b.valid ? Math.max((b.valid / max) * 90, 4) : 0}px` }} />
              {bars.length <= 14 && <span>{b.label}</span>}
            </div>
          ))}
        </div>
        {c.best && <p className="dkt-mute">Best day: <b>{int(c.best.valid)}</b> on {shortDay(c.best.date)} · Total so far: <b>{int(c.lifetime)}</b></p>}
      </section>

      <h3 className="dkt-title">{day ? 'Today’s jobs' : 'Jobs'} <small>{range}</small></h3>
      {jobs.length === 0 ? <div className="dkt-card"><p className="dkt-mute">No jobs in this period.</p></div> : jobs.slice(0, shown).map((j, i) => (
        <section key={`${j.serial}-${i}`} className="dkt-card dkt-row">
          <div><b>{j.type || j.category || 'Installation'}</b><p className="dkt-mute">{j.area || '–'} · Meter {j.serial || '–'}</p></div>
          <div className="dkt-right"><span className={j.valid ? 'ok' : 'bad'}>{j.valid ? 'Counted' : (j.reason || 'Not counted')}</span><small>{shortDay(j.at.slice(0, 10))}, {timeOf(j.at)}</small></div>
        </section>
      ))}
      {jobs.length > shown && (
        <button type="button" className="dkt-more" onClick={() => setShown((n) => n + 10)}>Show more ({jobs.length - shown} more)</button>
      )}
    </div>
  );
}
