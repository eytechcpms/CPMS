import React from 'react';
import { Flame, Trophy } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, usePaged, int, num, pct, day, toneOfPct } from '../kit';
import './engage.css';
import PeriodStepper from '../../PeriodStepper';

const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week', title: 'Week to date' },
  { id: 'month', label: 'MTD', title: 'Month to date' },
  { id: 'quarter', label: 'QTD', title: 'Quarter to date' },
  { id: 'year', label: 'YTD', title: 'Year to date' },
];
const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const initials = (n) => String(n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
const span = (a, b) => (a && b && a !== b ? `${day(a)} to ${day(b)}` : day(a || b));
const KIND_TONE = { streak: 'green', quality: 'info', improved: 'green', helped: 'info', hindrance: 'amber' };
/** Holder and place as one muted line; a masked seat shows no name. */
const who = (r) => [r.masked ? 'Name hidden' : r.holder, r.where].filter(Boolean).join(' · ');

export default function WallPage({ module }) {
  const state = useDk('wall');
  const w = obj(state.data?.week);
  const sub = state.data && w.from
    ? `Week of ${span(w.from, w.to)}${w.through ? ` · figures through ${day(w.through)}` : ''}`
    : module?.hint || 'The weekly wall: most improved, top teams.';
  return (
    <Page title={module?.label || 'Wall'} sub={sub}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  if (d.on === false) return <Card><p className="dkm-empty">The wall is switched off.</p></Card>;
  const ad = obj(d.adoption), up = obj(ad.updates), ot = obj(ad.onTarget), im = obj(ad.improvement);
  const streak = obj(d.streak);
  const [period, setPeriod] = React.useState('week');
  const [on, setOn] = React.useState('');      // the stepper: '' = the current period, else a past period's last day
  const [span_, setSpan] = React.useState(null); // the chosen period's first and last day
  // The wall's figures are for the current week; the period (and the stepper) narrow the recognitions list.
  const recs = arr(d.recognitions).filter((r) => {
    if (!span_) return true;
    const k = String(r.date || '').slice(0, 10);
    return !k || (k >= span_.start && k <= span_.end);
  });
  return (
    <>
      <div className="dke-top">
        <div className="dke-seg" role="group" aria-label="Period">
          {PERIODS.map((p) => (
            <button key={p.id} type="button" aria-pressed={p.id === period} title={p.title} onClick={() => { setPeriod(p.id); setOn(''); }}>{p.label}</button>
          ))}
        </div>
        <PeriodStepper kind={period} value={on} onChange={setOn} onInfo={(i) => setSpan({ start: i.start, end: i.end })} />
      </div>
      {d.message && <p className="dkm-note">{d.message}</p>}
      <Strip
        label="This week"
        items={[
          { label: 'Daily updates given', value: up.pct != null ? pct(up.pct, 0) : '–', sub: up.due != null ? `${int(up.given)} of ${int(up.due)} due` : null, tone: toneOfPct(up.pct) },
          { label: `${ot.levelLabel || 'Areas'} on target`, value: ot.pct != null ? pct(ot.pct) : '–', sub: ot.judged != null ? `${int(ot.met)} of ${int(ot.judged)}` : null, tone: toneOfPct(ot.pct) },
          { label: `${im.levelLabel || 'Areas'} improving`, value: im.up != null ? int(im.up) : '–', sub: im.both != null ? `of ${int(im.both)}; ${pct(im.pctNow, 1)} of plan (${im.change > 0 ? '+' : ''}${num(im.change, 1)} pts)` : null },
          { label: 'Recognitions', value: int(d.recognitionCount ?? recs.length), sub: 'this week' },
        ]}
      />

      <div className="dkm-grid w">
        <TopTeams teams={arr(d.topTeams)} />
        <Streak s={streak} />
      </div>

      <Improved im={obj(d.improved)} />
      <Recognitions recs={recs} total={d.recognitionCount} />
    </>
  );
}

function TopTeams({ teams }) {
  return (
    <Card title="Top teams" note="best against plan at each level">
      {teams.length ? (
        <ul className="dkm-list">
          {teams.map((t) => (
            <li key={`${t.level}|${t.name}`}>
              <span className="dke-avatar good" aria-hidden="true"><Trophy size={16} /></span>
              <div className="grow">
                <div className="dke-tags"><b>{t.name}</b><Pill>{t.levelLabel || t.level}</Pill></div>
                <span className="dke-meta" style={{ display: 'block' }}>{who(t) || '–'}{t.of ? ` · best of ${int(t.of)}` : ''}</span>
                <div style={{ marginTop: 6 }}>
                  <Meter value={t.pct} max={Math.max(100, t.pct || 0)} tone={toneOfPct(t.pct)} label={pct(t.pct)} />
                </div>
                <span className="dke-meta" style={{ display: 'block' }}>{int(t.good)} good meters of {int(t.plan)} planned</span>
              </div>
            </li>
          ))}
        </ul>
      ) : <p className="dkm-empty">No team has figures yet this week.</p>}
    </Card>
  );
}

function Streak({ s }) {
  return (
    <Card title="Longest target streak">
      {s.days ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--s2)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--s3)' }}>
            <span className="dke-avatar warn" aria-hidden="true"><Flame size={18} /></span>
            <div className="dke-big" style={{ minWidth: 0 }}>{int(s.days)}<small>working days on target</small></div>
          </div>
          <div>
            <b style={{ overflowWrap: 'anywhere' }}>{s.name}</b>{s.levelLabel && <> <Pill>{s.levelLabel}</Pill></>}
            <div className="dke-meta">{who(s) || '–'}</div>
            <div className="dke-meta">{span(s.from, s.through)}</div>
          </div>
          {s.checked != null && (
            <p className="dkm-note">{int(s.onStreak)} of {int(s.checked)} areas checked are on a streak{s.step ? ` of ${int(s.step)} days or more` : ''}.</p>
          )}
        </div>
      ) : <p className="dkm-empty">No area is on a streak right now.</p>}
    </Card>
  );
}

function Improved({ im }) {
  const groups = arr(im.groups);
  return (
    <Card title="Most improved" note={`${im.levelLabel || ''}${im.levelLabel ? ', ' : ''}against last week, compared within similar areas`}>
      {groups.length ? (
        <div className="dke-boxes">
          {groups.map((g) => (
            <div key={g.id || g.name} className="dke-box">
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'baseline' }}>
                <h4>{g.name}</h4>
                {g.seats != null && <span className="dke-meta">{int(g.seats)} {im.levelLabel ? im.levelLabel.toLowerCase() : 'areas'}</span>}
              </div>
              {arr(g.top).length ? (
                <ul className="dkm-list">
                  {arr(g.top).map((r) => (
                    <li key={`${r.position}|${r.name}`}>
                      <span className={`dke-rank ${r.position === 1 ? 'first' : ''}`}>{r.position}</span>
                      <div className="grow">
                        <b>{r.name}{r.own ? ' (yours)' : ''}</b>
                        <span>{who(r) || '–'}</span>
                      </div>
                      <div className="dke-right">
                        <span className={`dke-change ${r.change > 0 ? 'up' : r.change < 0 ? 'down' : ''}`}>{r.change > 0 ? '+' : ''}{num(r.change, 1)} pts</span>
                        <div className="dke-meta">{pct(r.pctBefore)} → {pct(r.pctNow)}</div>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : <p className="dkm-empty">Nobody improved in this group.</p>}
              {g.mine && <p className="dkm-note">Yours: position {g.mine.position}, {g.mine.change > 0 ? '+' : ''}{num(g.mine.change, 1)} pts.</p>}
            </div>
          ))}
        </div>
      ) : <p className="dkm-empty">Not enough figures yet to compare with last week.</p>}
      {im.moreGroups > 0 && <p className="dkm-note">{int(im.moreGroups)} more groups not shown.</p>}
    </Card>
  );
}

function Recognitions({ recs, total }) {
  const { items, pager } = usePaged(recs, 10, 'recognitions');
  return (
    <Card title="Recognitions this week" note={total != null && total > recs.length ? `${int(recs.length)} of ${int(total)}` : null}>
      {items.length ? (
        <ul className="dkm-list">
          {items.map((r) => (
            <li key={r.id || `${r.to}|${r.at}`}>
              <span className="dke-avatar" aria-hidden="true">{initials(r.to)}</span>
              <div className="grow">
                <div className="dke-tags"><b>{r.to || r.seatName}</b><Pill tone={KIND_TONE[r.kind] || ''}>{r.kindLabel || r.kind}</Pill></div>
                <span className="dke-meta" style={{ display: 'block' }}>{[r.seatName, r.levelLabel, r.where].filter(Boolean).join(' · ')}</span>
                {r.text && <p className="dke-quote">{r.text}</p>}
                <span className="dke-meta" style={{ display: 'block', marginTop: 4 }}>from {r.from || 'someone'}{r.fromRole ? `, ${r.fromRole}` : ''} · {day(r.date)}</span>
              </div>
            </li>
          ))}
        </ul>
      ) : <p className="dkm-empty">No recognitions yet this week.</p>}
      {pager}
    </Card>
  );
}
