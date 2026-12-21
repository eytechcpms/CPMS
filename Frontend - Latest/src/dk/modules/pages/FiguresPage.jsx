import React, { useMemo, useState } from 'react';
import { useDkMany } from '../../data/dkData';
import { Page, Loaded, Spinner, Card, Strip, Pill, Meter, Table, Select, Seg, usePaged, int, num, pct, day, words } from '../kit';
import './monthend.css';

/** Figures: what each function has reported for the month, and every figure still outstanding. */
const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const has = (v) => v != null && v !== '';

const ROLE_TITLE = { EH: 'State Head', CPM: 'Chief Project Manager', CI: 'Circle Incharge', DI: 'Division Incharge', SDI: 'Sub Division Incharge' };
const ROLE_ORDER = ['EH', 'CPM', 'CI', 'DI', 'SDI'];
const roleTitle = (r) => ROLE_TITLE[r] || r || '–';
const STATUS_LABEL = { missing: 'Not Reported', submitted: 'Awaiting Approval', approved: 'Approved', rejected: 'Sent Back' };
const STATUS_TONE = { missing: '', submitted: 'info', approved: 'green', rejected: 'red' };
const statusLabel = (s) => STATUS_LABEL[s] || words(s || '–');

/** A reported value with its unit: "92%", "14 days", "₹1,777". */
function valueText(v, unit) {
  if (!has(v)) return '–';
  const n = num(v, 2);
  if (!unit) return n;
  if (unit === '%') return `${n}%`;
  if (unit === '₹') return `₹${n}`;
  if (unit.startsWith('₹')) return `₹${n}${unit.slice(1)}`;
  return `${n} ${unit}`;
}

export default function FiguresPage({ module }) {
  const state = useDkMany({ figures: 'figures', out: 'figures-outstanding' });
  const f = state.data?.figures;
  return (
    <Page
      title={module?.label || 'Figures'}
      sub={f?.month ? `${day(f.month)} · ${f.closed ? 'Month closed' : 'Month open'} · reported figures and what is outstanding` : 'Reported figures and what is outstanding'}
    >
      <Loaded state={state}>
        {(data) => (data.figures || data.out
          ? <Body f={obj(data.figures)} out={obj(data.out)} />
          : state.loading ? <Spinner /> : <div className="dk-err">{state.error || 'No figures data.'}</div>)}
      </Loaded>
    </Page>
  );
}

function Body({ f, out }) {
  const summary = arr(f.summary).filter(Boolean);
  const fnLabel = Object.fromEntries(summary.map((s) => [s.fn, s.label || words(s.fn)]));
  const labelOf = (fn) => fnLabel[fn] || words(fn || '–');
  const due = obj(f.due);
  const tot = summary.reduce((a, s) => ({
    total: a.total + (+s.total || 0), missing: a.missing + (+s.missing || 0), submitted: a.submitted + (+s.submitted || 0),
    approved: a.approved + (+s.approved || 0), rejected: a.rejected + (+s.rejected || 0),
  }), { total: 0, missing: 0, submitted: 0, approved: 0, rejected: 0 });
  const overdueFns = summary.filter((s) => s.overdue).length;

  return (
    <div className="dkm-grid">
      {(f.message || out.message) && <p className="dkm-note" style={{ marginTop: 0 }}>{f.message || out.message}</p>}
      <Strip label="Figures this month" items={[
        { label: 'Figures owed', value: int(tot.total), sub: `${int(summary.length)} functions` },
        { label: 'Not reported', value: int(tot.missing), sub: tot.total ? `${pct(tot.missing / tot.total, 0, true)} of all` : null, tone: tot.missing ? 'amber' : 'green' },
        { label: 'Awaiting approval', value: int(tot.submitted), tone: tot.submitted ? 'amber' : 'none' },
        { label: 'Approved', value: int(tot.approved), sub: tot.total ? `${pct(tot.approved / tot.total, 0, true)} of all` : null, tone: tot.total && tot.approved === tot.total ? 'green' : 'none' },
        { label: 'Sent back', value: int(tot.rejected), tone: tot.rejected ? 'red' : 'none' },
        { label: 'Due', value: due.due ? day(due.due) : (due.dueText || '–'), sub: due.overdue ? 'Overdue' : overdueFns ? `${overdueFns} functions overdue` : null, tone: due.overdue || overdueFns ? 'red' : 'none' },
      ]} />

      <section aria-label="Progress per function">
        {summary.length ? (
          <div className="dkme-fns">
            {summary.map((s) => <FnCard key={s.fn} s={s} />)}
          </div>
        ) : <div className="dkm-card dkm-empty">No function owes figures for this month.</div>}
      </section>

      <div className="dkm-grid c3">
        <Queue title="Awaiting approval" list={f.awaiting} total={f.awaitingTotal} labelOf={labelOf} empty="Nothing is waiting for approval." />
        <Queue title="Sent back" list={f.rejected} labelOf={labelOf} empty="No figure has been sent back." />
        <Queue title="Waiting on me" list={f.waitingMine} total={f.waitingMineTotal} labelOf={labelOf} empty="Nothing is waiting on you." />
      </div>

      <Outstanding out={out} labelOf={labelOf} fns={summary.map((s) => s.fn)} />
    </div>
  );
}

function FnCard({ s }) {
  const total = +s.total || 0;
  const w = (n) => (total ? `${Math.max(0, Math.min(100, ((+n || 0) / total) * 100))}%` : '0%');
  const reported = (+s.submitted || 0) + (+s.approved || 0) + (+s.rejected || 0);
  return (
    <div className="dkme-fn">
      <div className="dkme-fn-head">
        <b>{s.label || words(s.fn)}</b>
        {s.overdue ? <Pill tone="red">Overdue</Pill> : <Pill tone={s.due ? 'amber' : ''}>{s.due ? `Due ${day(s.due)}` : (s.dueText || 'No Date Set')}</Pill>}
      </div>
      <div className="dkme-fn-big">{int(s.approved)}<small>of {int(total)} approved</small></div>
      <div className="dkme-stack" role="img" aria-label={`${int(s.approved)} approved, ${int(s.submitted)} awaiting approval, ${int(s.rejected)} sent back, ${int(s.missing)} not reported`}>
        <span className="ok" style={{ width: w(s.approved) }} />
        <span className="sub" style={{ width: w(s.submitted) }} />
        <span className="no" style={{ width: w(s.rejected) }} />
      </div>
      <div className="dkme-fn-rows">
        <div className="dkme-fn-row"><span>Reported</span><Meter value={reported} max={total || 1} tone="info" label={`${int(reported)}/${int(total)}`} /></div>
        <div className="dkme-fn-row"><span>Approved</span><Meter value={+s.approved || 0} max={total || 1} tone="green" label={total ? pct((+s.approved || 0) / total, 0, true) : '–'} /></div>
      </div>
      <div className="dkme-legend">
        <span><i className="sub" />Awaiting <b>{int(s.submitted)}</b></span>
        <span><i className="no" />Sent Back <b>{int(s.rejected)}</b></span>
        <span><i />Not Reported <b>{int(s.missing)}</b></span>
      </div>
    </div>
  );
}

/** One approval queue as a short paged list. Its rows look like outstanding items; anything else falls back to labels. */
function Queue({ title, list, total, labelOf, empty }) {
  const items = arr(list).filter(Boolean);
  const { items: page, pager } = usePaged(items, 10, 'figures');
  const n = total ?? items.length;
  return (
    <Card title={title} right={<Pill tone={n ? 'amber' : ''}>{int(n)}</Pill>}>
      {items.length ? (
        <>
          <ul className="dkm-list">
            {page.map((x, i) => (
              <li key={x.id || i}>
                <span className="grow">
                  <b>{x.kpiName || x.name || x.label || 'Figure'}</b>
                  <span>{[x.area, x.where, x.role && roleTitle(x.role), x.fn && labelOf(x.fn)].filter(has).join(' · ') || '–'}</span>
                  {(has(x.submittedBy) || has(x.reason)) && <span>{[x.submittedBy && `by ${x.submittedBy}`, x.reason].filter(has).join(' · ')}</span>}
                </span>
                {has(x.actual) ? <Pill>{valueText(x.actual, x.unit)}</Pill> : x.status ? <Pill tone={STATUS_TONE[x.status]}>{statusLabel(x.status)}</Pill> : null}
              </li>
            ))}
          </ul>
          {pager}
        </>
      ) : <p className="dkm-empty">{empty}</p>}
    </Card>
  );
}

function Outstanding({ out, labelOf, fns }) {
  const items = arr(out.items).filter(Boolean);
  const [fn, setFn] = useState('all');
  const [status, setStatus] = useState('all');
  const [role, setRole] = useState('all');
  const [q, setQ] = useState('');

  const fnIds = useMemo(() => [...new Set([...fns, ...items.map((i) => i.fn)].filter(Boolean))], [fns, items]);
  const statuses = useMemo(() => [...new Set(items.map((i) => i.status).filter(Boolean))], [items]);
  const roles = useMemo(() => [...new Set(items.map((i) => i.role).filter(Boolean))]
    .sort((a, b) => (ROLE_ORDER.indexOf(a) + 1 || 99) - (ROLE_ORDER.indexOf(b) + 1 || 99)), [items]);

  const needle = q.trim().toLowerCase();
  const shown = items.filter((i) => (fn === 'all' || i.fn === fn)
    && (status === 'all' || i.status === status)
    && (role === 'all' || i.role === role)
    && (!needle || [i.kpiName, i.area, i.where, roleTitle(i.role), labelOf(i.fn), i.submittedBy].some((s) => String(s || '').toLowerCase().includes(needle))));
  const count = (k, v) => items.filter((i) => i[k] === v).length;

  return (
    <Card
      title="Outstanding figures"
      note={`${int(shown.length)} of ${int(out.total ?? items.length)}${out.month ? ` · ${day(out.month)}` : ''}`}
      right={(
        <span className="dkme-filters">
          {statuses.length > 1 && (
            <Select label="Status" value={status} onChange={setStatus}
              options={[{ id: 'all', label: 'Any Status' }, ...statuses.map((s) => ({ id: s, label: `${statusLabel(s)} (${count('status', s)})` }))]} />
          )}
          <Select label="Role" value={role} onChange={setRole}
            options={[{ id: 'all', label: 'Every Role' }, ...roles.map((r) => ({ id: r, label: `${roleTitle(r)} (${count('role', r)})` }))]} />
          <input className="dkm-select" type="search" placeholder="Search figure or area" aria-label="Search outstanding figures" value={q} onChange={(e) => setQ(e.target.value)} />
        </span>
      )}
    >
      {fnIds.length > 1 && (
        <div style={{ marginBottom: 'var(--s3)' }}>
          <Seg label="Function" value={fn} onChange={setFn}
            options={[{ id: 'all', label: `All ${int(items.length)}` }, ...fnIds.map((id) => ({ id, label: `${labelOf(id)} ${int(count('fn', id))}` }))]} />
        </div>
      )}
      {statuses.length === 1 && items.length > 0 && (
        <p className="dkm-note" style={{ margin: '0 0 var(--s2)' }}>Every outstanding figure is {statusLabel(statuses[0]).toLowerCase()}.</p>
      )}
      <Table
        rowKey={(i) => i.id || `${i.month}|${i.role}|${i.key}|${i.kpi}`}
        columns={[
          { key: 'kpiName', label: 'Figure', render: (i) => <span style={{ display: 'inline-block', minWidth: 200 }}><b>{i.kpiName || '–'}</b>{i.unit && <span className="sub">in {i.unit}</span>}</span> },
          { key: 'area', label: 'Area', render: (i) => <span style={{ display: 'inline-block', minWidth: 140 }}>{i.area || '–'}{has(i.where) && <span className="sub">{i.where}</span>}</span> },
          { key: 'role', label: 'Role', sort: (i) => roleTitle(i.role), render: (i) => roleTitle(i.role) },
          { key: 'fn', label: 'Reported by', sort: (i) => labelOf(i.fn), render: (i) => labelOf(i.fn) },
          { key: 'status', label: 'Status', sort: (i) => statusLabel(i.status), render: (i) => <Pill tone={STATUS_TONE[i.status]}>{statusLabel(i.status)}</Pill> },
          { key: 'actual', label: 'Value', num: true, render: (i) => valueText(i.actual, i.unit) },
          { key: 'submittedBy', label: 'Submitted by', render: (i) => i.submittedBy || <span className="dkm-muted">–</span> },
        ]}
        rows={shown}
        empty={items.length ? 'No figure matches these filters.' : 'Nothing is outstanding. Every figure for this month is in.'}
      />
    </Card>
  );
}
