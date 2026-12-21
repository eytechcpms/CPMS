import React from 'react';
import { Info } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Table, int, num, day, words } from '../kit';
import { titleCase } from '../../../lib/titleCase';
import './engage.css';

const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const isScalar = (v) => v == null || typeof v !== 'object';
const span = (a, b) => (a && b && a !== b ? `${day(a)} to ${day(b)}` : day(a || b));
const levelName = (l) => (l == null ? null : typeof l === 'object' ? l.label || l.name || (l.id != null ? words(l.id) : null) : String(l));

export default function PointsPage({ module }) {
  const state = useDk('points');
  const r = obj(state.data?.range);
  const sub = state.data && (r.label || r.from)
    ? `${r.label || span(r.from, r.to)}${r.label && r.from ? ` · ${span(r.from, r.to)}` : ''}`
    : module?.hint || 'Points, levels and rules.';
  return (
    <Page title={module?.label || 'Points'} sub={sub}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  if (d.on === false) return <Card><p className="dkm-empty">Points are switched off.</p></Card>;
  const range = obj(d.range);
  const entries = arr(d.entries).map((e, i) => ({ ...e, key: e.id ?? `${e.date || e.day || ''}|${e.rule || e.kind || ''}|${i}` }));
  const rules = arr(d.rules);
  const ruleTitle = Object.fromEntries(rules.map((r) => [r.id, r.title]));
  const periodLabel = (range.label || words(d.period || 'period')).toString();
  const lvl = levelName(d.level);
  const summary = obj(d.summary);
  const summaryRows = Object.entries(summary).filter(([, v]) => isScalar(v) && v !== '' && v != null);
  const inPeriod = entries.reduce((a, e) => a + (Number(e.points) || 0), 0);

  return (
    <>
      {d.message && <div className="dke-callout"><Info size={16} aria-hidden="true" /><span>{d.message}</span></div>}
      <Strip
        label="Points"
        items={[
          { label: 'Balance', value: int(d.total), sub: 'since the start of the financial year', tone: d.total ? 'green' : 'none' },
          { label: `Earned in ${periodLabel}`, value: int(inPeriod), sub: `${int(entries.length)} ${entries.length === 1 ? 'entry' : 'entries'}${d.more ? ` (+${int(d.more)} more)` : ''}` },
          { label: 'Level', value: lvl || '–', sub: lvl ? null : 'no level held' },
        ]}
      />

      <div className="dkm-grid w">
        <Card title="Points earned" note={periodLabel}>
          <Table
            rowKey={(e) => e.key}
            initialSort={{ key: 'date', dir: 'desc' }}
            columns={[
              { key: 'date', label: 'Day', sort: (e) => e.date || e.day, render: (e) => day(e.date || e.day) },
              { key: 'title', label: 'For', sort: (e) => e.title || e.label || ruleTitle[e.rule] || e.rule, render: (e) => <><b>{e.title || e.label || ruleTitle[e.rule || e.kind] || words(e.rule || e.kind || 'Points')}</b>{(e.text || e.note || e.why) && <span className="sub">{e.text || e.note || e.why}</span>}</> },
              { key: 'points', label: 'Points', num: true, render: (e) => <b className={e.points < 0 ? 'dkm-t-bad' : 'dkm-t-good'}>{e.points > 0 ? '+' : ''}{int(e.points)}</b> },
            ]}
            rows={entries}
            empty={d.message ? 'No points of your own to show.' : `No points earned in ${periodLabel}.`}
          />
          {summaryRows.length > 0 && (
            <dl className="dkm-kv" style={{ marginTop: 'var(--s3)' }}>
              {summaryRows.map(([k, v]) => <div key={k}><dt>{titleCase(words(k))}</dt><dd>{typeof v === 'number' ? num(v, 1) : String(v)}</dd></div>)}
            </dl>
          )}
        </Card>

        <Card title="How points work">
          {d.convertNote && <p className="dkm-small" style={{ marginTop: 0 }}>{d.convertNote}</p>}
          {arr(d.notes).length ? (
            <ul className="dkm-list">
              {arr(d.notes).map((n, i) => <li key={i}><div className="grow dkm-small">{typeof n === 'string' ? n : n?.text}</div></li>)}
            </ul>
          ) : null}
        </Card>
      </div>

      <Card title="Ways to earn points">
        {rules.length ? (
          <ul className="dkm-list">
            {rules.map((r) => (
              <li key={r.id || r.title}>
                {r.points != null
                  ? <div className="dke-pts" title={`${r.points} points`}>+{int(r.points)}</div>
                  : <div className="dke-pts none">Varies</div>}
                <div className="grow">
                  <b style={{ overflowWrap: 'anywhere' }}>{r.title}</b>
                  {r.text && <span style={{ color: 'var(--ink)', fontSize: 'var(--t-label)', marginTop: 2 }}>{r.text}</span>}
                </div>
              </li>
            ))}
          </ul>
        ) : <p className="dkm-empty">No rules published.</p>}
      </Card>
    </>
  );
}
