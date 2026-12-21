import React, { useState } from 'react';
import { useDkMany } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Table, Seg, Select, usePaged, int, day, words, tone } from '../kit';
import './team.css';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const projectName = (p) => (p ? `Project ${String(p).charAt(0).toUpperCase()}${String(p).slice(1)}` : null);

const KIND = {
  'hindrance-escalated': 'Escalated Hindrance',
  hindrance: 'Hindrance',
  'hindrances-unowned': 'Unowned Hindrances',
  'month-close': 'Month Close',
  'weights-confirm': 'Weights and Targets',
  'terms-confirm': 'Contract Terms',
  forecast: 'Forecast',
  pace: 'Pace',
  attendance: 'Attendance',
  comms: 'Communication',
};
const kindLabel = (k) => KIND[k] || words(k || 'Task');

const SEVERITY = { now: { label: 'Now', tone: 'red', bar: 'bad' }, soon: { label: 'Soon', tone: 'amber', bar: 'warn' }, later: { label: 'Later', tone: 'info', bar: 'info' } };
const SEV_TONE = { high: 'red', crit: 'red', critical: 'red', med: 'amber', medium: 'amber', low: 'info' };
const SEV_LABEL = { high: 'High', crit: 'Critical', critical: 'Critical', med: 'Medium', medium: 'Medium', low: 'Low' };
const STEP = {
  done: { label: 'Done', tone: 'green', num: 'good' },
  current: { label: 'In Progress', tone: 'amber', num: 'warn' },
  ongoing: { label: 'Ongoing', tone: 'info', num: 'info' },
  todo: { label: 'To Do', tone: '', num: '' },
};

export default function WorkPage({ module }) {
  const state = useDkMany({ work: 'work', actions: 'actions' });
  const asOf = state.data?.work?.asOf;
  return (
    <Page
      title={module?.label || 'Work queue'}
      sub={`${module?.hint || 'Decisions and tasks from the command centre'}${asOf ? ` · as of ${day(asOf)}` : ''}`}
    >
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const work = obj(d.work), actions = obj(d.actions);
  const c = obj(work.counts), ac = obj(actions.counts);
  const items = arr(actions.items).filter(Boolean);
  const open = ac.total != null ? ac.total - (ac.closed || 0) : items.filter((it) => !it.closed).length;
  return (
    <>
      {work.message && <p className="dkm-note" style={{ marginTop: 0 }}>{work.message}</p>}
      <Strip
        label="Work queue"
        items={[
          { label: 'To do', value: int(c.todo ?? arr(work.mine).length), sub: 'on your desk', tone: c.todo ? 'amber' : 'green' },
          // the Overdue and Escalated to you boxes are hidden on this page
          { label: 'Waiting on others', value: int(c.waiting ?? arr(work.waiting).length) },
          { label: 'Done recently', value: int(c.done ?? arr(work.done).length), sub: work.recentDays ? `last ${int(work.recentDays)} days` : null, tone: c.done ? 'green' : 'none' },
          { label: 'Open action items', value: int(open), sub: ac.unowned != null ? `${int(ac.unowned)} without an owner` : null, tone: ac.unowned ? 'amber' : 'none' },
        ]}
      />

      {/* The desk, waiting and done lists stack beside the month workflow; the two columns end level (the last
          card of the stack takes any height left), so a short desk leaves no empty block under it. */}
      <div className="dkm-grid w">
        <div className="dkm-stack">
          <Queue mine={arr(work.mine).filter(Boolean)} />
          <SmallList title="Waiting on others" list={arr(work.waiting)} empty="Nothing is waiting on someone else." />
          <SmallList title="Done recently" note={work.recentDays ? `last ${int(work.recentDays)} days` : null} list={arr(work.done)} empty="Nothing finished in the last few days." />
        </div>
        <Flow flow={obj(work.flow)} />
      </div>

      <Actions items={items} counts={ac} today={actions.today} />
    </>
  );
}

/* ---------- my queue ---------- */
function Queue({ mine }) {
  const [sev, setSev] = useState('all');
  const n = (s) => mine.filter((t) => t.severity === s).length;
  const overdueN = mine.filter((t) => t.overdue).length;
  const options = [
    { id: 'all', label: `All ${mine.length}` },
    overdueN ? { id: 'overdue', label: `Overdue ${overdueN}` } : null,
    ...['now', 'soon', 'later'].filter((s) => n(s)).map((s) => ({ id: s, label: `${SEVERITY[s].label} ${n(s)}` })),
  ].filter(Boolean);
  const shown = mine
    .filter((t) => sev === 'all' || (sev === 'overdue' ? t.overdue : t.severity === sev))
    .sort((a, b) => (b.overdue ? 1 : 0) - (a.overdue ? 1 : 0) || rank(a.severity) - rank(b.severity) || (b.age || 0) - (a.age || 0));
  const { items, pager } = usePaged(shown, 10, 'tasks');
  return (
    <Card title="On your desk" note="most urgent first" right={mine.length > 0 ? <Seg label="Filter tasks" options={options} value={sev} onChange={setSev} /> : null}>
      {items.length ? (
        <ul className="dkt-tasks">
          {items.map((t, i) => {
            const s = SEVERITY[t.severity] || {};
            return (
              <li key={t.id || i} className={`dkt-task ${t.overdue ? 'bad' : s.bar || ''}`}>
                <div className="grow">
                  <div className="dkt-task-title">{t.title || kindLabel(t.kind)}</div>
                  {t.detail && <p className="dkt-task-detail">{t.detail}</p>}
                  {t.why && <p className="dkt-task-why">{t.why}</p>}
                  <div className="dkt-meta">
                    {s.label && <Pill tone={s.tone}>{s.label}</Pill>}
                    <Pill>{kindLabel(t.kind)}</Pill>
                    {t.overdue && <Pill tone="red">Overdue</Pill>}
                    {t.level != null && <Pill tone="amber">Escalation Level {int(t.level)}</Pill>}
                    {t.due && <span>Due {day(t.due)}</span>}
                    {t.age != null && <span>{int(t.age)} {t.age === 1 ? 'day' : 'days'} old</span>}
                    {t.count != null && <span>{int(t.count)} items</span>}
                    {t.project && <span>{projectName(t.project)}</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : <p className="dkm-empty">{mine.length ? 'No task matches this filter.' : 'Your desk is clear. Nothing needs you right now.'}</p>}
      {pager}
    </Card>
  );
}
const rank = (s) => ({ now: 0, soon: 1, later: 2 }[s] ?? 3);

/* ---------- month workflow ---------- */
function Flow({ flow }) {
  const steps = arr(flow.steps).filter(Boolean);
  return (
    <Card title="Month workflow" note={flow.month ? `${day(flow.month)}${flow.roleLabel ? ` · as ${flow.roleLabel.toLowerCase()}` : ''}` : null}>
      {steps.length ? (
        <ol className="dkt-steps">
          {steps.map((s, i) => {
            const st = STEP[s.status] || { label: words(s.status || 'To do'), tone: tone(s.status), num: '' };
            return (
              <li key={s.id || i} className="dkt-step">
                <span className={`dkt-num ${s.overdue ? 'bad' : st.num}`} aria-hidden="true">{s.n ?? i + 1}</span>
                <div className="grow">
                  <div className="dkt-step-label">{s.label}</div>
                  {s.about && <div className="dkt-step-when"><b>{s.about}</b></div>}
                  {s.when && <div className="dkt-step-when">{s.when}</div>}
                  <div className="dkt-meta">
                    <Pill tone={s.overdue ? 'red' : st.tone}>{s.overdue ? 'Overdue' : st.label}</Pill>
                    {s.you && <Pill tone="info">Your Step</Pill>}
                    {s.due ? <span>Due {day(s.due)}</span> : (s.dueText && <span>{s.dueText}</span>)}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      ) : <p className="dkm-empty">No month workflow to show.</p>}
      {flow.nextMonth && <p className="dkm-note">The plan being prepared now is for {day(flow.nextMonth)}.</p>}
    </Card>
  );
}

function SmallList({ title, note, list, empty }) {
  const rows = list.filter(Boolean);
  const { items, pager } = usePaged(rows, 10, 'tasks');
  return (
    <Card title={title} note={note}>
      {items.length ? (
        <ul className="dkm-list">
          {items.map((t, i) => (
            <li key={t.id || i}>
              <span className="grow"><b>{t.title || kindLabel(t.kind)}</b><span>{[kindLabel(t.kind), t.due ? `due ${day(t.due)}` : null, projectName(t.project)].filter(Boolean).join(' · ')}</span></span>
              {t.overdue && <Pill tone="red">Overdue</Pill>}
            </li>
          ))}
        </ul>
      ) : <p className="dkm-empty">{empty}</p>}
      {pager}
    </Card>
  );
}

/* ---------- action items ---------- */
const statusOf = (it) => (it.closed ? 'closed' : it.overdue ? 'overdue' : it.status || 'open');
const STATUS_TONE = { open: 'amber', overdue: 'red', closed: 'green', cleared: 'green' };

function whereOf(it) {
  const a = obj(it.area);
  if (a.agency) return { main: a.agency, sub: 'Agency' };
  if (it.where === 'Project' || (!a.state && a.project)) return { main: projectName(a.project) || 'Project', sub: 'Whole Project' };
  return { main: a.zone || it.where || '–', sub: [a.zone ? it.where : null, projectName(a.project)].filter(Boolean).join(' · ') || null };
}

function Actions({ items, counts, today }) {
  const [status, setStatus] = useState('all');
  const [sev, setSev] = useState('all');
  const [kind, setKind] = useState('all');
  const [q, setQ] = useState('');

  const statuses = [...new Set(items.map(statusOf))];
  const sevs = [...new Set(items.map((it) => it.sev).filter(Boolean))];
  const kinds = [...new Set(items.map((it) => it.kind).filter(Boolean))];
  const needle = q.trim().toLowerCase();
  const shown = items.filter((it) => (status === 'all' || statusOf(it) === status)
    && (sev === 'all' || it.sev === sev)
    && (kind === 'all' || it.kind === kind)
    && (!needle || [it.title, it.detail, it.where, whereOf(it).main, it.owner, it.action].some((s) => String(s || '').toLowerCase().includes(needle))));

  const note = [
    `${int(shown.length)} of ${int(items.length)}`,
    counts.unowned ? `${int(counts.unowned)} unowned` : null,
    counts.overdue ? `${int(counts.overdue)} overdue` : null,
    counts.closed ? `${int(counts.closed)} closed` : null,
    today ? `as of ${day(today)}` : null,
  ].filter(Boolean).join(' · ');

  return (
    <Card title="Action items" note={note}>
      <div className="dkt-bar" style={{ marginBottom: 'var(--s3)' }}>
        <Seg label="Status" value={status} onChange={setStatus} options={[{ id: 'all', label: 'All' }, ...statuses.map((s) => ({ id: s, label: words(s) }))]} />
        <Select label="Severity" value={sev} onChange={setSev} options={[{ id: 'all', label: 'Any Severity' }, ...sevs.map((s) => ({ id: s, label: SEV_LABEL[s] || words(s) }))]} />
        <Select label="Type" value={kind} onChange={setKind} options={[{ id: 'all', label: 'Any Type' }, ...kinds.map((k) => ({ id: k, label: kindLabel(k) }))]} />
        <input className="dkt-search" type="search" placeholder="Search action items" aria-label="Search action items" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <Table
        rowKey={(it) => it.id}
        initialSort={{ key: 'sev', dir: 'asc' }}
        columns={[
          { key: 'sev', label: 'Severity', sort: (it) => ({ crit: 0, critical: 0, high: 1, med: 2, medium: 2, low: 3 }[it.sev] ?? 4), render: (it) => <Pill tone={SEV_TONE[it.sev] || tone(it.sev)}>{SEV_LABEL[it.sev] || words(it.sev || '–')}</Pill> },
          { key: 'title', label: 'Issue', render: (it) => <span className="dkt-wide"><b>{it.title}</b>{it.detail && <span className="sub">{it.detail}</span>}</span> },
          { key: 'where', label: 'Where', sort: (it) => whereOf(it).main, render: (it) => { const w = whereOf(it); return <><b>{w.main}</b>{w.sub && <span className="sub">{w.sub}</span>}</>; } },
          { key: 'kind', label: 'Type', sort: (it) => kindLabel(it.kind), render: (it) => kindLabel(it.kind) },
          { key: 'daysOpen', label: 'Open for', num: true, render: (it) => <>{int(it.daysOpen)} d<span className="sub">since {day(it.firstSeen)}</span></> },
          { key: 'owner', label: 'Owner', render: (it) => (it.owner ? <>{typeof it.owner === 'object' ? it.owner.name || it.owner.username : it.owner}{it.action && <span className="sub">{it.action}</span>}</> : <Pill tone="red">No Owner</Pill>) },
          { key: 'due', label: 'Due', render: (it) => (it.due ? day(it.due) : <span className="dkm-muted">Not set</span>) },
          { key: 'status', label: 'Status', sort: statusOf, render: (it) => <Pill tone={STATUS_TONE[statusOf(it)] || tone(statusOf(it))}>{words(statusOf(it))}</Pill> },
        ]}
        rows={shown}
        empty={items.length ? 'No action item matches these filters.' : 'No action items. The command centre has raised nothing.'}
      />
    </Card>
  );
}
