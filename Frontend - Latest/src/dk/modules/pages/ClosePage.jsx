import React from 'react';
import { CheckCircle2, XCircle, AlertTriangle, CircleDashed, Info } from 'lucide-react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Table, int, day, words, tone } from '../kit';
import './monthend.css';

/** Month close: the checks that must pass before a month is closed, the months and their closed versions. */
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const has = (v) => v != null && v !== '';

const ICON = { pass: CheckCircle2, fail: XCircle, warn: AlertTriangle };
const STATUS_WORD = { pass: 'Passed', fail: 'Not Yet', warn: 'Warning' };
const STATE_TONE = { closed: 'green', open: 'amber', reopened: 'amber' };
const sentence = (s) => (s ? String(s).replace(/^./, (c) => c.toUpperCase()) : s);
/** "2026-11" in a sentence -> "Nov 2026". */
const months = (s) => String(s || '').replace(/\b(\d{4}-\d{2}(?:-\d{2})?)\b/g, (m) => day(m));

export default function ClosePage({ module }) {
  const state = useDk('close-status');
  const d = state.data;
  return (
    <Page
      title={module?.label || 'Month close'}
      sub={d?.month ? `${day(d.month)} · ${d.closed ? 'Closed' : 'Open'}${d.area ? ` · covers ${d.area}` : ''}` : 'Checks before a month is closed'}
    >
      <Loaded state={state}>{(data) => <Body d={obj(data)} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const checks = obj(d.checks);
  const items = arr(checks.items).filter(Boolean);
  const passed = items.filter((c) => c.status === 'pass').length;
  const failed = items.filter((c) => c.status === 'fail').length;
  const list = arr(d.months).filter(Boolean);
  const versions = arr(d.versions).filter(Boolean);
  const ready = checks.ok === true;

  return (
    <div className="dkm-grid">
      <Strip label="Month close" items={[
        { label: 'Month', value: day(d.month), sub: d.closed ? 'Closed' : 'Open', tone: d.closed ? 'green' : 'none' },
        { label: 'Checks passed', value: `${int(passed)} of ${int(items.length)}`, sub: failed ? `${int(failed)} still failing` : 'All clear', tone: !items.length ? 'none' : failed ? 'red' : 'green' },
        { label: 'Ready to close', value: d.closed ? 'Done' : ready ? 'Yes' : 'Not yet', tone: d.closed || ready ? 'green' : 'amber' },
        { label: 'Closed versions', value: int(versions.length) },
        { label: 'Rows held back', value: int(d.held), sub: 'late corrections', tone: d.held ? 'amber' : 'none' },
      ]} />

      {!d.closed && (
        <div className={`dkme-callout${ready ? ' good' : ''}`} role="note">
          {ready ? <CheckCircle2 size={16} aria-hidden="true" style={{ color: 'var(--good)' }} /> : <AlertTriangle size={16} aria-hidden="true" style={{ color: 'var(--warn-ink)' }} />}
          <span>
            {ready
              ? <><b>Every check passes.</b> {day(checks.month || d.month)} can be closed.</>
              : <><b>{day(checks.month || d.month)} is not ready to close.</b> {int(failed)} check{failed === 1 ? '' : 's'} still fail{failed === 1 ? 's' : ''}.{checks.forceable ? ' It can still be closed anyway, with a written reason.' : ''}</>}
          </span>
        </div>
      )}

      <div className="dkm-grid w">
        <Card title="Checks" note={checks.month ? `for ${day(checks.month)}` : null}>
          {items.length ? (
            <ul className="dkme-checks">
              {items.map((c, i) => <Check key={c.id || i} c={c} />)}
            </ul>
          ) : <p className="dkm-empty">No checks to show for this month.</p>}
        </Card>

        <div className="dkm-grid" style={{ alignContent: 'start' }}>
          <Card title="Months">
            <Table
              rowKey={(m) => m.month}
              initialSort={{ key: 'month', dir: 'desc' }}
              columns={[
                { key: 'month', label: 'Month', render: (m) => <b>{day(m.month)}</b> },
                { key: 'state', label: 'State', render: (m) => <Pill tone={STATE_TONE[m.state] ?? tone(m.state)}>{words(m.state || '–')}</Pill> },
                { key: 'v', label: 'Version', num: true, render: (m) => (has(m.v) ? `v${m.v}` : <span className="dkm-muted">–</span>) },
                { key: 'baseline', label: 'Baseline', render: (m) => (m.baseline ? <Pill tone="info">Baseline</Pill> : <span className="dkm-muted">–</span>) },
                { key: 'held', label: 'Held', num: true, render: (m) => (m.held ? <Pill tone="amber">{int(m.held)}</Pill> : <span className="dkm-muted">0</span>) },
              ]}
              rows={list}
              empty="No months to show yet."
            />
          </Card>

          <Card title="Closed versions" note={d.month ? `of ${day(d.month)}` : null}>
            {versions.length ? (
              <ul className="dkm-list">
                {versions.map((v, i) => (
                  <li key={v.v ?? v.version ?? i}>
                    <span className="grow">
                      <b>Version {v.v ?? v.version ?? i + 1}</b>
                      <span>{[v.closedBy || v.by, (v.closedAt || v.at) && day(v.closedAt || v.at), v.forced && 'forced', v.reason].filter(has).join(' · ') || '–'}</span>
                    </span>
                    {v.baseline && <Pill tone="info">Baseline</Pill>}
                  </li>
                ))}
              </ul>
            ) : <p className="dkm-empty">This month has not been closed yet, so there are no versions.</p>}
          </Card>

          <Card title="Who closes it">
            <p className="dkm-small" style={{ margin: 0, display: 'flex', gap: 'var(--s2)', alignItems: 'flex-start' }}>
              <Info size={15} aria-hidden="true" style={{ flex: 'none', marginTop: 2, color: 'var(--info)' }} />
              <span>
                {d.closer ? <>{sentence(d.closer)}.</> : 'No closer is named.'}
                {d.area && <> The close covers {d.area}.</>}
              </span>
            </p>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Check({ c }) {
  const Icon = ICON[c.status] || CircleDashed;
  const next = obj(c.next);
  const owed = c.owed && typeof c.owed === 'object' ? c.owed : null;
  const links = arr(next.links).filter((l) => l && l.label);
  return (
    <li>
      <span className={`dkme-ico ${c.status || ''}`} aria-hidden="true"><Icon size={16} /></span>
      <div className="dkme-check">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--s2)', alignItems: 'baseline', justifyContent: 'space-between' }}>
          <b>{c.label || 'Check'}</b>
          <Pill tone={c.status === 'pass' ? 'green' : c.status === 'fail' ? 'red' : c.status === 'warn' ? 'amber' : ''}>{STATUS_WORD[c.status] || words(c.status || 'Unknown')}</Pill>
        </div>
        {c.reason && <p>{months(c.reason)}</p>}
        {owed && (
          <div className="dkme-chips">
            {has(owed.report) && <Pill tone={owed.report ? 'amber' : ''}>{int(owed.report)} to report</Pill>}
            {has(owed.decide) && <Pill tone={owed.decide ? 'amber' : ''}>{int(owed.decide)} to decide</Pill>}
            {arr(owed.fns).map((f) => <Pill key={f}>{f.length <= 2 ? f.toUpperCase() : words(f)}</Pill>)}
          </div>
        )}
        {c.status !== 'pass' && (next.who || links.length > 0) && (
          <div className="dkme-next">
            {next.who && <><b>Next: </b>{months(next.who)}</>}
            {links.length > 0 && (
              <div className="dkme-chips">
                {links.map((l) => <Pill key={l.label} tone="info">{l.label}</Pill>)}
              </div>
            )}
          </div>
        )}
      </div>
    </li>
  );
}
