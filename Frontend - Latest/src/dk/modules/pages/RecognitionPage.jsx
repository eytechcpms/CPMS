import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Table, Seg, usePaged, int, day } from '../kit';
import './engage.css';

const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const initials = (n) => String(n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
const span = (a, b) => (a && b && a !== b ? `${day(a)} to ${day(b)}` : day(a || b));
const KIND_TONE = { streak: 'green', quality: 'info', improved: 'green', helped: 'info', hindrance: 'amber' };
const STATUS_TONE = { given: 'green', withdrawn: '', waiting: 'amber', pending: 'amber', returned: 'amber' };

export default function RecognitionPage({ module }) {
  const state = useDk('recognition');
  const w = obj(state.data?.week);
  const sub = state.data && w.from ? `Week of ${span(w.from, w.to)}` : module?.hint || 'Recognitions given and received.';
  return (
    <Page title={module?.label || 'Recognition'} sub={sub}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const limits = obj(d.limits);
  const kinds = arr(d.kinds);
  const kindLabel = Object.fromEntries(kinds.map((k) => [k.id, k.label]));
  const received = arr(d.received), given = arr(d.given), own = arr(d.own);
  const seats = arr(d.seats);
  const recognisedNow = seats.filter((s) => s.recognised).length;
  const weekly = limits.weekly;

  return (
    <>
      {d.message && <p className="dkm-note">{d.message}</p>}
      <Strip
        label="Recognition"
        items={[
          { label: 'Left to give this week', value: d.left != null ? int(d.left) : '–', sub: weekly != null ? `of ${int(weekly)} a week` : null, tone: d.left ? 'green' : 'amber' },
          { label: 'Given', value: int(given.length), sub: 'this week' },
          { label: 'Received', value: int(received.length), sub: 'this week' },
          { label: 'Can be recognised', value: `${int(seats.length)}${d.more ? '+' : ''}`, sub: 'people across the line' },
          { label: 'Recognised already', value: int(recognisedNow), sub: 'of those, this week', tone: recognisedNow ? 'green' : 'none' },
        ]}
      />

      <div className="dkm-grid c2">
        <Card title="Received" note={received.length ? `${int(received.length)}` : null}>
          <RecList list={received} kindLabel={kindLabel} side="from" empty="Nothing received yet this week." />
        </Card>
        <Card title="Given" note={given.length ? `${int(given.length)}` : null}>
          <RecList list={given} kindLabel={kindLabel} side="to" empty="You have not recognised anyone this week yet." />
        </Card>
      </div>

      {own.length > 0 && (
        <Card title="For your area" note={`${int(own.length)}`}>
          <RecList list={own} kindLabel={kindLabel} side="from" empty="" />
        </Card>
      )}

      <div className="dkm-grid w">
        <People seats={seats} more={d.more} />
        <Card title="What can be recognised">
          {kinds.length ? (
            <div className="dke-tags">{kinds.map((k) => <Pill key={k.id} tone={KIND_TONE[k.id] || ''}>{k.label || k.id}</Pill>)}</div>
          ) : <p className="dkm-empty">No kinds set.</p>}
          {(weekly != null || limits.text != null) && (
            <p className="dkm-note">
              {weekly != null ? `Each person can give up to ${int(weekly)} recognitions a week. ` : ''}
              {limits.text != null ? `A recognition carries a short note of ${int(limits.textMin || 1)} to ${int(limits.text)} characters.` : ''}
            </p>
          )}
        </Card>
      </div>
    </>
  );
}

function RecList({ list, kindLabel, side, empty }) {
  const { items, pager } = usePaged(list, 10, 'recognitions');
  if (!list.length) return <p className="dkm-empty">{empty}</p>;
  return (
    <>
      <ul className="dkm-list">
        {items.map((r) => {
          const name = side === 'to' ? r.to || r.seatName : r.from;
          return (
            <li key={r.id || `${r.to}|${r.at}`}>
              <span className="dke-avatar" aria-hidden="true">{initials(name)}</span>
              <div className="grow">
                <div className="dke-tags">
                  <b>{side === 'to' ? name : `From ${name || 'someone'}`}</b>
                  <Pill tone={KIND_TONE[r.kind] || ''}>{r.kindLabel || kindLabel[r.kind] || r.kind}</Pill>
                  {r.status && r.status !== 'given' && <Pill tone={STATUS_TONE[r.status] || ''}>{r.status}</Pill>}
                </div>
                <span className="dke-meta" style={{ display: 'block' }}>
                  {[side === 'to' ? null : r.to, r.seatName, r.levelLabel, r.where].filter(Boolean).join(' · ')}
                </span>
                {r.text && <p className="dke-quote">{r.text}</p>}
                <span className="dke-meta" style={{ display: 'block', marginTop: 4 }}>{day(r.date)}</span>
              </div>
            </li>
          );
        })}
      </ul>
      {pager}
    </>
  );
}

function People({ seats, more }) {
  const levels = [...new Set(seats.map((s) => s.levelLabel).filter(Boolean))];
  const [level, setLevel] = useState('all');
  const [q, setQ] = useState('');
  const needle = q.trim().toLowerCase();
  const rows = seats
    .filter((s) => (level === 'all' || s.levelLabel === level)
      && (!needle || [s.name, s.where, s.holder].some((x) => String(x || '').toLowerCase().includes(needle))))
    .map((s, i) => ({ ...s, key: s.id || `${s.name}|${i}` }));
  return (
    <Card
      title="People who can be recognised"
      note={`${int(rows.length)} of ${int(seats.length)}${more ? ', first part of the list' : ''}`}
      right={(
        <span className="dke-filters">
          {levels.length > 1 && <Seg label="Level" value={level} onChange={setLevel} options={[{ id: 'all', label: 'All' }, ...levels.map((l) => ({ id: l, label: l }))]} />}
          <input className="dkm-select dke-search" type="search" placeholder="Search name or place" aria-label="Search people" value={q} onChange={(e) => setQ(e.target.value)} />
        </span>
      )}
    >
      <Table
        rowKey={(s) => s.key}
        columns={[
          { key: 'holder', label: 'Person', render: (s) => <><b>{s.holder || 'Seat Not Filled'}</b><span className="sub">{s.levelLabel === 'Project' ? 'Chief Project Manager' : `${s.levelLabel || ''} In-Charge`}</span></> },
          { key: 'name', label: 'Area', render: (s) => <>{s.name || '–'}{s.where && <span className="sub">{s.where}</span>}</> },
          { key: 'levelLabel', label: 'Level', render: (s) => <Pill>{s.levelLabel || '–'}</Pill> },
          { key: 'recognised', label: 'This week', sort: (s) => (s.recognised ? 1 : 0), render: (s) => (s.recognised ? <Pill tone="green">Recognised</Pill> : <span className="dkm-muted">–</span>) },
        ]}
        rows={rows}
        empty="Nobody matches."
      />
    </Card>
  );
}
