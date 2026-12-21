import React, { useState } from 'react';
import { CalendarDays, Info } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Seg, usePaged, int, num, day, words, toneOfPct } from '../kit';
import './engage.css';

const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

const STATE = {
  running: ['info', 'Running'], won: ['green', 'Won'], missed: ['red', 'Missed'], upcoming: ['info', 'Starts Later'],
  waiting: ['amber', 'Waiting Approval'], returned: ['amber', 'Returned'], withdrawn: ['', 'Withdrawn'], ended: ['', 'Ended'],
};
/** One word for where a quest stands, approval first. */
const stateOf = (q) => {
  if (q.withdrawn) return 'withdrawn';
  if (q.returned) return 'returned';
  if (q.awaiting || (q.approval && q.approval !== 'approved')) return 'waiting';
  if (q.won) return 'won';
  return q.state || (q.notStarted ? 'upcoming' : 'running');
};
const stateLabel = (s) => (STATE[s] ? STATE[s][1] : words(s));
const stateTone = (s) => (STATE[s] ? STATE[s][0] : '');
const dates = (from, to) => (from && to && from !== to ? `${day(from)} to ${day(to)}` : day(from || to));

export default function QuestsPage({ module }) {
  const state = useDk('quests');
  return (
    <Page title={module?.label || 'Quests'} sub={module?.hint || 'Quests and boost days set for the line.'}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const managed = obj(d.managed);
  const seen = new Set();
  const uniq = (list) => list.filter((x) => { const k = x.id || `${x.title}|${x.from}`; if (seen.has(k)) return false; seen.add(k); return true; });
  const quests = uniq([...arr(d.quests), ...arr(managed.quests)]).map((q) => ({ ...q, st: stateOf(q) }));
  const boosts = uniq([...arr(d.boosts), ...arr(managed.boosts)]).map((b) => ({ ...b, st: stateOf(b) }));

  const states = [...new Set(quests.map((q) => q.st))];
  const [filter, setFilter] = useState('all');
  const shown = filter === 'all' ? quests : quests.filter((q) => q.st === filter);
  const { items, pager } = usePaged(shown, 10, 'quests');

  const count = (s) => quests.filter((q) => q.st === s).length;
  const running = quests.filter((q) => q.st === 'running');
  const onOffer = running.reduce((a, q) => a + (Number(q.points) || 0), 0);
  const waiting = (Number(d.waiting) || 0) + (Number(d.waitingOwn) || 0);

  return (
    <>
      {d.message && <div className="dke-callout"><Info size={16} aria-hidden="true" /><span>{d.message}</span></div>}
      <Strip
        label="Quests"
        items={[
          { label: 'Running now', value: int(running.length), sub: running.length ? `${int(onOffer)} points on offer` : 'none this week', tone: running.length ? 'none' : 'amber' },
          { label: 'Won', value: int(count('won')), tone: count('won') ? 'green' : 'none' },
          { label: 'Missed', value: int(count('missed')), tone: count('missed') ? 'red' : 'none' },
          { label: 'Boost days', value: int(boosts.length), sub: boosts.length ? null : 'none set' },
          { label: 'Waiting approval', value: int(waiting), tone: waiting ? 'amber' : 'green', sub: d.waitingOwn ? `${int(d.waitingOwn)} set by you` : null },
        ]}
      />

      <Card
        title="Quests"
        note={`${int(shown.length)} of ${int(quests.length)}`}
        right={states.length > 1 ? (
          <Seg label="Show quests" value={filter} onChange={setFilter}
            options={[{ id: 'all', label: 'All' }, ...states.map((s) => ({ id: s, label: `${stateLabel(s)} (${count(s)})` }))]} />
        ) : null}
      >
        {items.length ? (
          <div className="dke-boxes">{items.map((q) => <QuestCard key={q.id || q.title} q={q} />)}</div>
        ) : <p className="dkm-empty">{quests.length ? 'No quest matches this filter.' : 'No quests set yet.'}</p>}
        {pager}
      </Card>

      <div className="dkm-grid w">
        <Card title="Boost days" note={boosts.length ? `${int(boosts.length)}` : null}>
          {boosts.length ? <BoostList boosts={boosts} /> : <p className="dkm-empty">No boost days set. On a boost day the points for the day's target are multiplied.</p>}
        </Card>
        <Rules d={d} />
      </div>
    </>
  );
}

function QuestCard({ q }) {
  const goal = Number(q.goal) || 0;
  const done = Number(q.done) || 0;
  const p = q.pct != null ? Number(q.pct) : goal ? (done / goal) * 100 : null;
  const meterTone = q.st === 'won' ? 'green' : q.st === 'missed' ? 'red' : toneOfPct(p);
  const area = [q.areaName, q.levelLabel].filter(Boolean).join(' · ');
  return (
    <article className="dke-box">
      <div style={{ display: 'flex', gap: 'var(--s3)', alignItems: 'flex-start', justifyContent: 'space-between' }}>
        <div style={{ minWidth: 0 }}>
          <h4>{q.title || 'Quest'}</h4>
          {area && <div className="dke-meta">{area}</div>}
        </div>
        {q.points != null && <div className="dke-pts" title="Points if the quest is won">{int(q.points)}<div className="dke-meta" style={{ fontFamily: 'inherit', fontWeight: 600 }}>points</div></div>}
      </div>
      <div className="dke-tags">
        <Pill tone={stateTone(q.st)}>{stateLabel(q.st)}</Pill>
        {q.team && <Pill tone="info">Team Quest</Pill>}
        {q.mine && <Pill>Yours</Pill>}
        {q.sample && <Pill>Sample</Pill>}
      </div>
      {goal > 0 && (
        <div>
          <Meter value={p} tone={meterTone} label={p == null ? '–' : `${num(p)}%`} />
          <div className="dke-meta" style={{ marginTop: 4 }}>{int(done)} of {int(goal)} {q.measureLabel || words(q.measure || 'meters').toLowerCase()}{q.goodPct != null ? `, at least ${num(q.goodPct)}% good` : ''}</div>
        </div>
      )}
      <div className="dke-meta" style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', alignItems: 'center' }}>
        <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><CalendarDays size={13} aria-hidden="true" />{dates(q.from, q.to)}</span>
        {q.st === 'running' && q.daysLeft != null && <span>{int(q.daysLeft)} {q.daysLeft === 1 ? 'day' : 'days'} left</span>}
        {q.st === 'running' && q.perDay != null && <span>{int(q.perDay)} a day needed</span>}
        {q.wonOn && <span>won on {day(q.wonOn)}</span>}
        {q.setBy && <span>set by {q.setBy}{q.approvedBy ? `, approved by ${typeof q.approvedBy === 'object' ? q.approvedBy.name || '' : q.approvedBy}` : ''}</span>}
      </div>
      {q.note && <p className="dke-quote">{q.note}</p>}
    </article>
  );
}

function BoostList({ boosts }) {
  const { items, pager } = usePaged(boosts, 10, 'boost days');
  return (
    <>
      <ul className="dkm-list">
        {items.map((b) => {
          const mult = b.mult ?? b.multiplier ?? b.factor;
          return (
            <li key={b.id || `${b.title}|${b.from}`}>
              <div className="grow">
                <b>{b.title || 'Boost Day'}</b>
                <span>{[b.areaName, b.levelLabel].filter(Boolean).join(' · ') || '–'}</span>
                <span>{dates(b.from || b.date || b.day, b.to)}</span>
              </div>
              <div className="dke-tags" style={{ justifyContent: 'flex-end' }}>
                {mult != null && <Pill tone="info">{num(mult, 2)}× points</Pill>}
                <Pill tone={stateTone(b.st)}>{stateLabel(b.st)}</Pill>
              </div>
            </li>
          );
        })}
      </ul>
      {pager}
    </>
  );
}

function Rules({ d }) {
  const l = obj(d.limits);
  const measures = arr(d.measures);
  const areas = arr(d.areas);
  const lines = [
    l.questDays != null && `A quest runs for up to ${int(l.questDays)} days and can be set up to ${int(l.ahead)} days ahead.`,
    l.pointsMin != null && `A quest is worth ${int(l.pointsMin)} to ${int(l.pointsMax)} points.`,
    l.openPerArea != null && `At most ${int(l.openPerArea)} open quests per area at a time.`,
    l.multMin != null && `A boost day multiplies the day's target points by ${num(l.multMin, 2)}× to ${num(l.multMax, 2)}×; a boost runs up to ${int(l.boostDays)} days, with at most ${int(l.boostDaysIn30)} boost days in any 30.`,
  ].filter(Boolean);
  return (
    <Card title="How quests work">
      {lines.length ? (
        <ul className="dkm-list">{lines.map((t) => <li key={t}><div className="grow">{t}</div></li>)}</ul>
      ) : <p className="dkm-empty">No rules published.</p>}
      {measures.length > 0 && (
        <div className="dke-tags" style={{ marginTop: 'var(--s3)' }}>
          <span className="dke-meta">Measured On</span>
          {measures.map((m) => <Pill key={m.id}>{m.label || words(m.id)}</Pill>)}
        </div>
      )}
      {areas.length > 0 && <p className="dkm-note">{int(areas.length)} areas, from all projects down to sub-divisions, can be given a quest.</p>}
      {d.approvalNote && <p className="dkm-note">Every new quest or boost waits for approval. {String(d.approvalNote).replace(/^saved, and waiting for approval\.\s*/i, '')}</p>}
    </Card>
  );
}
