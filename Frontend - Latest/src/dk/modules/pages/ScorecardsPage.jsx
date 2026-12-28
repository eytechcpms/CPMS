import React, { useEffect, useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Seg, Select, Pill, num, toneOfPct } from '../kit';
import { Card_ } from './MyCardPage';
import './mine.css';
import './mycard.css';
import './scorecards.css';

/**
 * Scorecards (DK /scorecards): the seats of a level below the viewer, grouped under the seat above them, each with its score
 * and band; opening one shows its card laid out as My card is. The list is scorecard-list/<role>/<month>, the card
 * scorecard-card/<role>/<month>/<person>.
 */
const ROLES = [
  { id: 'EH', label: 'SH', area: 'Project' },
  { id: 'CPM', label: 'CPM', area: 'Project' },
  { id: 'CI', label: 'CI', area: 'Circle' },
  { id: 'DI', label: 'DI', area: 'Division' },
  { id: 'SDI', label: 'SDI', area: 'Sub-Division' },
];
const arr = (v) => (Array.isArray(v) ? v : []);
const BAND = { green: 'Green', amber: 'Amber', red: 'Red' };
const f1 = (v) => (v == null ? '–' : num(v, 1));

const monthOptions = () => {
  const t = new Date(), out = [];
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(t.getFullYear(), t.getMonth() - i, 1);
    out.push({ id: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
  }
  return out;
};

const csvCell = (x) => `"${String(x ?? '').replace(/"/g, '""')}"`;
function download(name, rows) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([`\ufeff${rows.map((r) => r.map(csvCell).join(',')).join('\r\n')}\r\n`], { type: 'text/csv' }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function ScorecardsPage({ module, currentUser }) {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(startMonth(months));
  const own = String(currentUser?.designationCode || '').toUpperCase();
  const [role, setRole] = useState('CI');
  const [seat, setSeat] = useState('');
  const [find, setFind] = useState('');
  const [band, setBand] = useState('');
  const list = useDk(`scorecard-list/${role}/${month}`);
  const card = useDk(seat ? `scorecard-card/${role}/${month}/${seat}` : null);
  // the levels the viewer can open: those below their own (their own card is My card); the server says which have people
  const offered = arr(list.data?.roles);
  const below = ROLES.filter((r) => r.id !== own && (!own || ROLES.findIndex((x) => x.id === r.id) > ROLES.findIndex((x) => x.id === own)));
  const roleOptions = (below.length ? below : ROLES).map((r) => ({ id: r.id, label: r.area === 'Project' ? `${r.label} ${r.area}` : r.area }));   // both SH and CPM are "Project", so those keep the role
  useEffect(() => {
    if (!roleOptions.some((r) => r.id === role)) { setRole(roleOptions[0].id); setSeat(''); }
  }, [roleOptions.map((r) => r.id).join(','), role]);
  const groups = arr(list.data?.groups);
  const all = groups.flatMap((g) => arr(g.cards));
  // the first seat opens by itself, as in DK
  useEffect(() => { if (all.length && !all.some((c) => c.id === seat)) setSeat(all[0].id); }, [all.map((c) => c.id).join(','), seat]);
  const sm = list.data?.summary || {};
  const q = find.trim().toLowerCase();
  const shown = groups.map((g) => ({ ...g, cards: arr(g.cards).filter((c) => (!band || c.band === band) && (!q || `${c.name} ${c.area}`.toLowerCase().includes(q))) })).filter((g) => g.cards.length);
  const exportList = () => download(`scorecards-${role}-${month}.csv`, [
    ['Parent seat', 'Holder', 'Area', 'Score', 'Band', 'Group median', 'Group best'],
    ...shown.flatMap((g) => g.cards.map((c) => [g.parent?.name, c.name, c.area, c.score ?? '', BAND[c.band] || '', g.median ?? '', g.best ?? ''])),
  ]);
  const roleLabel = ROLES.find((r) => r.id === role);
  return (
    <Page title={'Team scorecard'} sub={list.data?.monthLabel || ''}
      tools={(
        <span className="sx-tools">
          <Seg label="Level" options={roleOptions} value={role} onChange={(r) => { setRole(r); setSeat(''); setBand(''); }} />
          <Select label="Month" options={months} value={month} onChange={(m) => { setMonth(m); setSeat(''); }} />
        </span>
      )}>
      <Loaded state={list}>{() => (
        <>
          <div className="sx-sum">
            <span><b>{sm.scored ?? 0}</b> of <b>{sm.cards ?? 0}</b> scored</span>
            {['green', 'amber', 'red'].map((b) => (
              <button key={b} type="button" className={`sx-band ${b}${band === b ? ' on' : ''}`} aria-pressed={band === b} onClick={() => setBand(band === b ? '' : b)}>{sm[b] ?? 0} {b}</button>
            ))}
          </div>
          {!all.length ? <div className="dkm-card dkm-empty">{list.data?.message || `There are no ${roleLabel?.label || role} scorecards for this month yet.`}</div> : (
            <div className="sx">
              <aside className="sx-list dkm-card">
                <input className="sx-find" type="search" placeholder="Find a person or area" value={find} onChange={(e) => setFind(e.target.value)} />
                <div className="sx-act"><button type="button" onClick={exportList}>Export CSV</button></div>
                {shown.length ? shown.map((g, i) => (
                  <div key={i} className="sx-group">
                    <div className="sx-gh"><b>{[g.parent?.title || g.parent?.role, g.parent?.area].filter(Boolean).join(' · ') || (g.parent?.name ? 'Reports to' : 'Whole business')}</b>
                      <small>{[g.parent?.name, g.scored ? `${g.scored} scored · median ${f1(g.median)} · best ${f1(g.best)}` : 'No scored peers in this group'].filter(Boolean).join(' · ')}</small></div>
                    {g.cards.map((c) => (
                      <button key={c.id} type="button" className={`sx-p${c.id === seat ? ' on' : ''}`} onClick={() => setSeat(c.id)} aria-current={c.id === seat}>
                        <span className="nm"><b>{c.name}</b><small>{c.area || '–'}</small></span>
                        <span className="rt">{c.score == null ? <small>Not scored</small> : <><b className={`mn-${toneOfPct(c.score)}`}>{f1(c.score)}</b><Pill tone={toneOfPct(c.score)}>{BAND[c.band]}</Pill></>}</span>
                      </button>
                    ))}
                  </div>
                )) : <p className="dkm-empty">No one matches.</p>}
              </aside>
              <div className="sx-card">
                {seat ? <Loaded state={card}>{(d) => (d.card ? <Card_ c={d.card} message={d.message} /> : <div className="dkm-card dkm-empty">{d.message || 'No scorecard for this seat.'}</div>)}</Loaded>
                  : <div className="dkm-card dkm-empty">Pick a seat on the left to open its scorecard.</div>}
              </div>
            </div>
          )}
        </>
      )}</Loaded>
    </Page>
  );
}
