import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Table, Seg, Select, num, int, day, words } from '../kit';
import './monthend.css';

/** Scoring: the RAG score bands, and per role the KPIs that make up its score with their weights and targets. */
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const has = (v) => v != null && v !== '';

function withUnit(v, unit) {
  if (!has(v)) return null;
  const n = num(v, 2);
  if (!unit) return n;
  if (unit === '%') return `${n}%`;
  if (unit === '₹') return `₹${n}`;
  if (unit.startsWith('₹')) return `₹${n}${unit.slice(1)}`;
  return `${n} ${unit}`;
}

export default function ScoringPage({ module }) {
  const state = useDk('scoring');
  const s = state.data;
  return (
    <Page
      title={module?.label || 'Scoring'}
      sub={s?.month ? `${day(s.month)} · score bands, KPI weights and targets per role` : 'Score bands and constants'}
    >
      <Loaded state={state}>{(d) => <Body d={obj(d)} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const roles = arr(d.roles).filter(Boolean);
  const [roleId, setRoleId] = useState(roles[0]?.id || null);
  const role = roles.find((r) => r.id === roleId) || roles[0];
  const conf = obj(d.confirmation);
  const bands = obj(d.bands);
  const confirmed = /^confirmed/i.test(conf.status || '');
  const kpiCount = new Set(roles.flatMap((r) => arr(r.rows).map((x) => x?.id))).size;

  return (
    <div className="dkm-grid">
      <Strip label="Scoring constants" items={[
        { label: 'Constants', value: confirmed ? 'Confirmed' : words(conf.status || 'Not confirmed'), sub: confirmed && conf.by ? `by ${conf.by}${conf.at ? `, ${day(conf.at)}` : ''}` : d.draft ? 'Still a draft' : null, tone: confirmed ? 'green' : 'amber' },
        { label: 'Version', value: d.constantsVersion || '–', sub: d.draft ? 'Draft' : null },
        { label: 'Green from', value: has(bands.green) ? `${num(bands.green)}%` : '–', tone: 'green' },
        { label: 'Amber from', value: has(bands.amber) ? `${num(bands.amber)}%` : '–', tone: 'amber' },
        { label: 'Roles scored', value: int(roles.length), sub: `${int(kpiCount)} KPIs in all` },
      ]} />

      {(d.draft || !confirmed) && (
        <p className="dkm-note" style={{ marginTop: 0 }}>
          {d.draft ? 'These constants are a draft' : 'These constants are not confirmed yet'}
          {arr(d.months).length ? `. Months they can apply to: ${d.months.map(day).join(', ')}.` : '.'}
        </p>
      )}

      <Card title="Score bands" note="how a score is coloured">
        <Bands bands={bands} />
      </Card>

      <Card
        title="KPIs per role"
        note={role ? `${role.title || 'Role'}${role.area ? ` · scored by ${String(role.area).toLowerCase()}` : ''}` : null}
      >
        {roles.length ? (
          <>
            <div style={{ marginBottom: 'var(--s3)' }}>
              {roles.length > 6
                ? <Select label="Role" value={role?.id} onChange={setRoleId} options={roles.map((r) => ({ id: r.id, label: r.title || r.id }))} />
                : <Seg label="Role" value={role?.id} onChange={setRoleId} options={roles.map((r) => ({ id: r.id, label: r.title || r.id }))} />}
            </div>
            {role && <Role role={role} bands={bands} />}
          </>
        ) : <p className="dkm-empty">No role has scoring constants yet.</p>}
      </Card>
    </div>
  );
}

function Bands({ bands }) {
  const green = +bands.green, amber = +bands.amber;
  if (Number.isNaN(green) || Number.isNaN(amber) || !has(bands.green) || !has(bands.amber)) return <p className="dkm-empty">No score bands are set.</p>;
  const lo = Math.max(0, Math.floor((amber - 30) / 10) * 10);
  const hi = Math.max(green + 15, 110);
  const at = (v) => ((v - lo) / (hi - lo)) * 100;
  const prev = obj(bands.prev);
  return (
    <div className="dkme-bands">
      <div className="dkme-scale" role="img" aria-label={`Red below ${num(amber)}%, amber from ${num(amber)}% to below ${num(green)}%, green from ${num(green)}%`}>
        <div className="red" style={{ width: `${at(amber)}%` }}>Red</div>
        <div className="amber" style={{ width: `${at(green) - at(amber)}%` }}>Amber</div>
        <div className="green" style={{ width: `${100 - at(green)}%` }}>Green</div>
      </div>
      <div className="dkme-ticks" aria-hidden="true">
        <span className="l" style={{ left: 0 }}>{lo > 0 ? `${lo}%` : '0'}</span>
        <span style={{ left: `${at(amber)}%` }}>{num(amber)}%</span>
        <span style={{ left: `${at(green)}%` }}>{num(green)}%</span>
        {at(100) < 90 && at(100) - at(green) > 15 && <span style={{ left: `${at(100)}%` }}>100%</span>}
      </div>
      <div className="dkme-band-keys">
        <div className="dkme-band-key"><b className="dkm-t-good">Green</b>{num(green)}% of target or better</div>
        <div className="dkme-band-key"><b className="dkm-t-warn">Amber</b>{num(amber)}% to under {num(green)}%</div>
        <div className="dkme-band-key"><b className="dkm-t-bad">Red</b>Under {num(amber)}% of target</div>
      </div>
      {bands.changed && (
        <p className="dkm-note">
          Changed{bands.from ? ` from ${day(bands.from)}` : ''}
          {has(prev.green) || has(prev.amber) ? `; before: green from ${num(prev.green)}%, amber from ${num(prev.amber)}%` : ''}.
        </p>
      )}
    </div>
  );
}

function Role({ role, bands }) {
  const rows = arr(role.rows).filter(Boolean);
  const changes = arr(role.changes).filter(Boolean);
  const total = +role.total || rows.reduce((a, r) => a + (+r.weight || 0), 0) || 100;
  const byKra = [];
  rows.forEach((r) => {
    const k = r.kra || 'Other';
    const g = byKra.find((x) => x.kra === k);
    if (g) { g.weight += +r.weight || 0; g.n += 1; } else byKra.push({ kra: k, weight: +r.weight || 0, n: 1 });
  });
  byKra.sort((a, b) => b.weight - a.weight);
  const ownBands = (r) => (has(r.green) && +r.green !== +bands.green) || (has(r.amber) && +r.amber !== +bands.amber);

  return (
    <div className="dkm-grid">
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        <Pill>{int(rows.length)} KPIs</Pill>
        <Pill tone={total === 100 ? 'green' : 'amber'}>Weights add to {num(total)}</Pill>
        {role.effective ? <Pill tone="info">In force from {day(role.effective)}</Pill> : <Pill>No Start Date Set</Pill>}
        {role.setBy && <Pill>Set by {role.setBy}{role.setAt ? `, ${day(role.setAt)}` : ''}</Pill>}
        {role.custom && <Pill tone="info">Custom</Pill>}
      </div>

      <div style={{ minWidth: 0 }}>
        <h4 style={{ margin: '0 0 var(--s2)' }}>Weight by KRA</h4>
        {byKra.length ? (
          <div style={{ display: 'grid', gap: 'var(--s2) var(--s4)', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 240px), 1fr))' }}>
            {byKra.map((g) => (
              <div key={g.kra} style={{ minWidth: 0 }}>
                <div className="dkm-small" style={{ display: 'flex', justifyContent: 'space-between', gap: 'var(--s2)' }}>
                  <b style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{g.kra}</b><span className="dkm-muted">{int(g.n)} KPI{g.n === 1 ? '' : 's'}</span>
                </div>
                <Meter value={g.weight} max={total} tone="info" label={num(g.weight)} />
              </div>
            ))}
          </div>
        ) : <p className="dkm-empty">No weights yet.</p>}
      </div>

      <div style={{ minWidth: 0 }}>
          <h4 style={{ margin: '0 0 var(--s2)' }}>KPIs and Weights</h4>
          <Table
            initialSort={{ key: 'weight', dir: 'desc' }}
            columns={[
              { key: 'name', label: 'KPI', render: (r) => <span style={{ display: 'inline-block', minWidth: 200 }}><b>{r.name || '–'}</b><span className="sub">{r.kra || ''}</span></span> },
              { key: 'weight', label: 'Weight', render: (r) => (
                <span style={{ display: 'inline-block', minWidth: 120 }}>
                  <Meter value={+r.weight || 0} max={total} tone="info" label={`${num(r.weight)}`} />
                  {r.weightChanged && has(r.prevWeight) && <span className="sub">was {num(r.prevWeight)}</span>}
                </span>
              ) },
              { key: 'better', label: 'Better when', render: (r) => (r.better === 'low' ? 'Lower' : r.better === 'high' ? 'Higher' : '–') },
              { key: 'target', label: 'Target', num: true, sort: (r) => (has(r.target) ? +r.target : null), render: (r) => (
                has(r.target)
                  ? <>{withUnit(r.target, r.unit)}{r.targetChanged && has(r.prevTarget) && <span className="sub">was {withUnit(r.prevTarget, r.unit)}</span>}</>
                  : <span className="dkm-muted dkm-small">From plan or feed</span>
              ) },
              { key: 'unit', label: 'UOM', render: (r) => r.unit || '–' },
              { key: 'notes', label: 'Notes', sort: (r) => (r.sample ? 1 : 0) + (r.changed ? 2 : 0), render: (r) => (
                <span style={{ display: 'inline-flex', flexWrap: 'wrap', gap: 4 }}>
                  {r.sample && <Pill tone="info" title={r.targetNote || ''}>Sample Target</Pill>}
                  {r.changed && <Pill tone="amber">Changed</Pill>}
                  {ownBands(r) && <Pill title="This KPI has its own bands">Green {num(r.green)}% · amber {num(r.amber)}%</Pill>}
                  {!r.sample && !r.changed && !ownBands(r) && <span className="dkm-muted">–</span>}
                </span>
              ) },
            ]}
            rows={rows}
            rowKey={(r) => r.id}
            empty="No KPIs are set for this role."
          />
      </div>

      <div>
        <h4 style={{ margin: '0 0 var(--s2)' }}>Changes</h4>
        {changes.length ? (
          <ul className="dkm-list">
            {changes.map((c, i) => (
              <li key={i}>
                <span className="grow">
                  <b>{typeof c === 'string' ? c : c.label || c.name || c.text || words(c.field || c.kind || 'Change')}</b>
                  {typeof c === 'object' && <span>{[has(c.from) && `from ${c.from}`, has(c.to) && `to ${c.to}`, c.by && `by ${c.by}`, c.at && day(c.at)].filter(Boolean).join(' · ')}</span>}
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="dkm-empty">No changes against the previous constants.</p>}
      </div>
    </div>
  );
}
