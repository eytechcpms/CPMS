import React, { useState } from 'react';
import { ThumbsUp } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Select, int, day, words } from '../kit';
import './engage.css';

const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
const TOPIC_TONE = { planning: 'info', quality: 'green', access: 'amber', safety: 'red', manpower: 'info', material: 'amber' };
/** `at` is epoch milliseconds (or an ISO date); shown as "2 Dec 2026". */
const when = (at) => {
  if (at == null) return null;
  if (typeof at === 'number') { const t = new Date(at); return Number.isNaN(+t) ? null : day(t.toISOString()); }
  return day(at);
};

export default function PracticesPage({ module }) {
  const state = useDk('practices');
  return (
    <Page title={module?.label || 'Best practices'} sub={module?.hint || 'Practices shared across the line.'}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const items = arr(d.items);
  const topics = arr(d.topics);
  const topicLabel = Object.fromEntries(topics.map((t) => [t.id, t.label]));
  const [topic, setTopic] = useState(null);
  const [pick, setPick] = useState(null);
  // Topics come first; until one is chosen, the first topic that has practices is open.
  const firstWith = topics.find((t) => items.some((it) => it.topic === t.id));
  const cur = topic || firstWith?.id || topics[0]?.id || null;
  const shown = items
    .filter((it) => it.topic === cur)
    .sort((a, b) => (Number(b.at) || 0) - (Number(a.at) || 0));
  const keyOf = (it, i) => String(it.id ?? `${it.title}|${i}`);
  const chosen = shown.find((it, i) => keyOf(it, i) === pick) || shown[0] || null;
  const chosenKey = chosen ? keyOf(chosen, shown.indexOf(chosen)) : '';

  const covered = new Set(items.map((it) => it.topic).filter(Boolean));
  const helpful = items.reduce((a, it) => a + (Number(it.helpful) || 0), 0);
  const latest = items.reduce((m, it) => (Number(it.at) > m ? Number(it.at) : m), 0);
  const byTopic = topics.map((t) => ({ ...t, n: items.filter((it) => it.topic === t.id).length }));

  return (
    <>
      {d.message && <p className="dkm-note">{d.message}</p>}
      <Strip
        label="Practices"
        items={[
          { label: 'Practices shared', value: int(items.length) },
          { label: 'Topics covered', value: `${int(covered.size)} of ${int(topics.length)}` },
          { label: 'Marked helpful', value: int(helpful), sub: 'times, all practices' },
          { label: 'Latest shared', value: latest ? when(latest) : '–' },
        ]}
      />

      <Card title="Topics">
        {byTopic.length ? (
          <ul className="dkm-list">
            {byTopic.map((t) => (
              <li key={t.id} style={{ cursor: 'pointer' }} onClick={() => { setTopic(t.id); setPick(null); }}>
                <div className="grow"><b style={{ display: 'inline' }}>{t.label || words(t.id)}</b>{cur === t.id && <span style={{ display: 'inline', marginLeft: 6 }}>(shown)</span>}</div>
                <Pill tone={t.n ? TOPIC_TONE[t.id] || 'info' : ''}>{t.n ? int(t.n) : 'none yet'}</Pill>
              </li>
            ))}
          </ul>
        ) : <p className="dkm-empty">No topics.</p>}
        <p className="dkm-note">Select a topic, then pick one of its practices below.</p>
      </Card>

      <Card
        title={cur ? (topicLabel[cur] || words(cur)) : 'Practices'}
        note={chosen ? [chosen.by, chosen.level, chosen.where, when(chosen.at)].filter(Boolean).join(' · ') : null}
        right={shown.length ? (
          <span className="dke-filters">
            <Select label="Practice" value={chosenKey} onChange={setPick} options={shown.map((it, i) => ({ id: keyOf(it, i), label: it.title || 'Untitled practice' }))} />
          </span>
        ) : null}
      >
        {chosen ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div className="dke-tags">
              <Pill tone={TOPIC_TONE[chosen.topic] || ''}>{chosen.topicLabel || topicLabel[chosen.topic] || words(chosen.topic || 'Other')}</Pill>
              {chosen.mine && <Pill>Yours</Pill>}
              <Pill tone={chosen.marked ? 'green' : ''}><ThumbsUp size={12} aria-hidden="true" />{int(chosen.helpful)}</Pill>
            </div>
            <b style={{ fontSize: 'var(--t-body)', overflowWrap: 'anywhere' }}>{chosen.title}</b>
            {chosen.text && <p style={{ margin: 0, color: 'var(--ink)', fontSize: 'var(--t-label)', overflowWrap: 'anywhere' }}>{chosen.text}</p>}
          </div>
        ) : <p className="dkm-empty">{items.length ? 'No practice shared under this topic yet.' : 'No practices shared yet.'}</p>}
      </Card>
    </>
  );
}
