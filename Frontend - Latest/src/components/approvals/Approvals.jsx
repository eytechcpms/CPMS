import React, { useCallback, useEffect, useState } from 'react';
import { UserCheck, Plus, Loader2, Send, Check, X, Undo2, MessageSquare, ArrowUpCircle, UserPlus, RotateCcw, Ban } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts } from '../kpilib/common';
import Select from '../ui/Select';
import { desigCode } from '../../lib/designation';
import { DataTable, Column, naturalSort } from '../ui/DataTable';

/**
 * Approvals: anything a person asks for goes to their reporting manager. The manager approves (the change is made),
 * rejects, or sends it back with a reason; the person can edit and resubmit, cancel, or escalate an overdue request to
 * the manager's manager. Every step is kept in the request's timeline.
 */
const CHIP = {
  SUBMITTED: 'bg-amber-100 text-amber-800', RETURNED: 'bg-sky-100 text-sky-800', APPROVED: 'bg-emerald-100 text-emerald-800',
  REJECTED: 'bg-rose-100 text-rose-800', CANCELLED: 'bg-slate-200 text-slate-600',
};
const ACTION_WORD = {
  RAISED: 'Raised', RESUBMITTED: 'Resubmitted', COMMENTED: 'Comment', APPROVED: 'Approved', REJECTED: 'Rejected',
  RETURNED: 'Sent Back', CANCELLED: 'Cancelled', REASSIGNED: 'Reassigned', ESCALATED: 'Escalated', APPLIED: 'Change Made',
  APPLY_FAILED: 'Change Failed',
};
const DOT = { APPROVED: '#16a34a', APPLIED: '#16a34a', REJECTED: '#dc2626', APPLY_FAILED: '#dc2626', RETURNED: '#0284c7', ESCALATED: '#d97706', CANCELLED: '#6b7280' };
const fmt = (d) => (d ? new Date(d).toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–');
const fmtDay = (d) => (d ? new Date(d).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : '–');
const Chip = ({ r }) => <span className={`text-xs rounded-full px-2 py-0.5 whitespace-nowrap ${CHIP[r.status]}`}>{r.statusLabel}</span>;

export default function Approvals() {
  const [tab, setTab] = useState('inbox');
  const [rows, setRows] = useState(null);
  const [counts, setCounts] = useState(null);
  const [error, setError] = useState(null);
  const [status, setStatus] = useState('');
  const [type, setType] = useState('');
  const [open, setOpen] = useState(null);       // request id being viewed
  const [creating, setCreating] = useState(false);
  const [toast, toasts] = useToasts();

  const load = useCallback(() => {
    const qs = new URLSearchParams({ scope: tab === 'inbox' ? 'inbox' : tab === 'all' ? 'all' : 'mine' });
    if (tab === 'inbox' && status === 'decided') qs.set('status', 'decided');
    else if (status && tab !== 'inbox') qs.set('status', status);
    if (type) qs.set('type', type);
    api.req('GET', `/approvals?${qs}`).then((r) => { setRows(r.requests); setError(null); }).catch((e) => setError(e.message));
    api.req('GET', '/approvals/counts').then(setCounts).catch(() => {});
  }, [tab, status, type]);
  useEffect(() => { setRows(null); load(); }, [load]);

  const tabs = [
    { id: 'inbox', label: 'To Approve', n: counts?.toDecide },
    { id: 'mine', label: 'My Requests', n: counts?.mineWaiting + counts?.mineReturned || 0 },
    ...(counts?.admin ? [{ id: 'all', label: 'All Requests' }] : []),
  ];
  const statuses = tab === 'inbox' ? [['', 'Waiting for me'], ['decided', 'Decided by me']]
    : [['', 'Any status'], ['SUBMITTED', 'Waiting for approval'], ['RETURNED', 'Sent back'], ['APPROVED', 'Approved'], ['REJECTED', 'Rejected'], ['CANCELLED', 'Cancelled']];

  return (
    <div className="space-y-4">
      {toasts}
      <Card title="Requests & Decisions" icon={UserCheck} actions={<Btn kind="primary" icon={Plus} onClick={() => setCreating(true)}>New Request</Btn>}>
        {counts && (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2 mb-4 text-sm">
            {[['Waiting for My Decision', counts.toDecide, counts.toDecide ? 'text-amber-700' : ''],
              ['…of Them Overdue', counts.overdueToDecide, counts.overdueToDecide ? 'text-rose-700' : ''],
              ['My Requests Waiting', counts.mineWaiting, ''], ['Sent Back to Me', counts.mineReturned, counts.mineReturned ? 'text-sky-700' : ''],
              ['Approved / Rejected', `${counts.mineApproved} / ${counts.mineRejected}`, '']].map(([l, v, c]) => (
                <div key={l} className="min-w-0 rounded-lg border border-slate-200 px-3 py-2"><div className={`text-xl font-bold truncate ${c}`}>{v}</div><div className="text-xs text-slate-500 break-words">{l}</div></div>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 mb-3">
          {tabs.map((t) => (
            <button key={t.id} type="button" onClick={() => { setTab(t.id); setStatus(''); }}
              className={`px-3 py-1.5 rounded-md text-sm border ${tab === t.id ? 'bg-[#f26522] text-white border-[#f26522]' : 'border-slate-300 hover:bg-slate-50'}`}>
              {t.label}{t.n ? <span className="ml-1.5 text-xs rounded-full bg-white/30 px-1.5">{t.n}</span> : null}
            </button>
          ))}
          <Select className={`${inputCls(false)} !w-auto max-w-full`} value={status} onChange={(e) => setStatus(e.target.value)}>
            {statuses.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
          <Select className={`${inputCls(false)} !w-auto max-w-full`} value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">Any type</option>
            <option value="GENERAL">General</option><option value="PLAN">Plan change</option>
            <option value="KPI_ACCESS">KPI access</option><option value="AREA">Area</option>
          </Select>
        </div>
        {error ? <p className="text-sm text-rose-700">{error}</p> : !rows ? <Loader2 className="w-4 h-4 animate-spin" /> : !rows.length ? (
          <p className="text-sm text-slate-500 py-6 text-center">{tab === 'inbox' ? 'Nothing is waiting for your decision.' : 'No requests here.'}</p>
        ) : (
          <DataTable value={rows} dataKey="id" className="text-sm" label="requests"
                     rowClassName={() => 'cursor-pointer'} onRowClick={(e) => setOpen(e.data.id)}>
            <Column header="Request" sortable field="title"
                    body={(r) => <><div className="font-semibold text-[#0d2a44] [overflow-wrap:anywhere]">{r.title}</div><div className="text-xs text-slate-500 [overflow-wrap:anywhere]">{r.ref}{r.summary ? ` · ${r.summary}` : ''}</div></>} />
            <Column header="Type" sortable field="typeLabel" bodyClassName="whitespace-nowrap" />
            <Column header="From" sortable field="requester.name" bodyClassName="whitespace-nowrap"
                    body={(r) => <>{r.requester?.name}<div className="text-xs text-slate-500">{desigCode(r.requester?.designation)}</div></>} />
            <Column header="Approver" sortable sortField="approver.name" sortFunction={(e) => naturalSort({ data: e.data, field: (r) => r.approver?.name || 'Administrator', order: e.order })}
                    bodyClassName="whitespace-nowrap"
                    body={(r) => <>{r.approver?.name || <span className="text-slate-400">Administrator</span>}{r.level > 1 && <div className="text-xs text-amber-700">Escalated L{r.level}</div>}</>} />
            <Column header="Raised" sortable field="submittedAt" bodyClassName="whitespace-nowrap" body={(r) => fmtDay(r.submittedAt)} />
            <Column header="Due" sortable sortField="dueAt" sortFunction={(e) => naturalSort({ data: e.data, field: (r) => (r.status === 'SUBMITTED' ? r.dueAt : null), order: e.order })}
                    bodyClassName={(r) => `whitespace-nowrap ${r.overdue ? 'text-rose-700 font-semibold' : ''}`}
                    body={(r) => (r.status === 'SUBMITTED' ? fmtDay(r.dueAt) + (r.overdue ? ' · overdue' : '') : '–')} />
            <Column header="Status" sortable field="status" body={(r) => <Chip r={r} />} />
          </DataTable>
        )}
      </Card>
      {creating && <NewRequest onClose={() => setCreating(false)} onDone={(d) => { setCreating(false); toast('success', 'Request sent', `${d.ref} went to ${d.approver?.name || 'an administrator'}.`); setTab('mine'); load(); setOpen(d.id); }} toast={toast} />}
      {open && <Detail id={open} onClose={() => { setOpen(null); load(); }} toast={toast} />}
    </div>
  );
}

function NewRequest({ onClose, onDone, toast }) {
  const [opts, setOpts] = useState(null);
  const [f, setF] = useState({ type: 'GENERAL', title: '', details: '', priority: 'NORMAL', kpi_code: '', mode: 'GRANT', month: '', value: '', area: '' });
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.req('GET', '/approvals/options').then((o) => { setOpts(o); setF((x) => ({ ...x, month: o.months[1] || o.months[0] })); }); }, []);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const payload = () => {
    if (f.type === 'PLAN') return { kpi_code: f.kpi_code, month: f.month, value: f.value };
    if (f.type === 'KPI_ACCESS') return { kpi_code: f.kpi_code, mode: f.mode };
    if (f.type === 'AREA') { const a = opts.areas[Number(f.area)]; return a ? { level: a.level, tender_no: a.tender_no, area_code: a.area_code } : {}; }
    return {};
  };
  const send = async () => {
    setBusy(true);
    try { onDone(await api.req('POST', '/approvals', { type: f.type, title: f.title, details: f.details, priority: f.priority, payload: payload() })); }
    catch (e) { toast('error', 'Not sent', e.message); } finally { setBusy(false); }
  };
  const kpiSel = (
    <Field label="KPI" required>
      <Select className={inputCls(false)} value={f.kpi_code} onChange={set('kpi_code')}>
        <option value="">Choose…</option>{opts?.kpis.map((k) => <option key={k.code} value={k.code}>{k.code} — {k.name}</option>)}
      </Select>
    </Field>
  );
  return (
    <Modal title="New Request" onClose={onClose}
      footer={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" icon={Send} busy={busy} disabled={!opts || f.title.trim().length < 3} onClick={send}>Send for Approval</Btn></>}>
      {!opts ? <Loader2 className="w-4 h-4 animate-spin" /> : (
        <div className="space-y-3">
          <p className="text-sm rounded-md bg-slate-50 border px-3 py-2">
            {opts.approver ? <>Goes to your manager <b>{opts.approver.name}</b>. They will decide within {opts.slaDays[f.priority]} day(s).</> : <>You have no reporting manager, so an administrator will decide it.</>}
          </p>
          <Field label="What Do You Need?">
            <Select className={inputCls(false)} value={f.type} onChange={set('type')}>{opts.types.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</Select>
          </Field>
          {f.type === 'KPI_ACCESS' && <>{kpiSel}<Field label="Request"><Select className={inputCls(false)} value={f.mode} onChange={set('mode')}><option value="GRANT">Show me this KPI</option><option value="REVOKE">Hide this KPI from me</option></Select></Field></>}
          {f.type === 'PLAN' && <>{kpiSel}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Month"><Select className={inputCls(false)} value={f.month} onChange={set('month')}>{opts.months.map((m) => <option key={m}>{m}</option>)}</Select></Field>
              <Field label="New Plan Value"><input type="number" className={inputCls(false)} value={f.value} onChange={set('value')} /></Field>
            </div></>}
          {f.type === 'AREA' && (
            <Field label="Area" required hint="Areas of your project from the Location Master.">
              <Select className={inputCls(false)} value={f.area} onChange={set('area')}>
                <option value="">Choose…</option>
                {opts.areas.map((a, i) => <option key={`${a.level}${a.tender_no}${a.area_code}`} value={i}>TN-{a.tender_no} · {a.level.toLowerCase()} · {a.name}</option>)}
              </Select>
            </Field>
          )}
          <Field label="Title" required><input className={inputCls(false)} value={f.title} placeholder="Short summary" onChange={set('title')} /></Field>
          <Field label="Details / Reason"><textarea rows={3} className={inputCls(false)} value={f.details} onChange={set('details')} /></Field>
          <Field label="Priority"><Select className={inputCls(false)} value={f.priority} onChange={set('priority')}><option value="LOW">Low (7 days)</option><option value="NORMAL">Normal (3 days)</option><option value="HIGH">High (1 day)</option></Select></Field>
        </div>
      )}
    </Modal>
  );
}

function Detail({ id, onClose, toast }) {
  const [d, setD] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [pick, setPick] = useState(null);   // reassign search
  const [q, setQ] = useState('');
  const [found, setFound] = useState([]);
  const [edit, setEdit] = useState(null);
  const load = () => api.req('GET', `/approvals/${id}`).then(setD).catch((e) => { toast('error', 'Could not load', e.message); onClose(); });
  useEffect(() => { load(); }, [id]); // eslint-disable-line
  useEffect(() => { if (pick) api.req('GET', `/approvals/people?q=${encodeURIComponent(q)}`).then((r) => setFound(r.people)); }, [pick, q]);

  const act = async (path, body, ok) => {
    setBusy(true);
    try { setD(await api.req('POST', `/approvals/${id}/${path}`, body || { note })); setNote(''); setPick(null); setEdit(null); toast('success', ok, ''); }
    catch (e) { toast('error', 'Not done', e.message); } finally { setBusy(false); }
  };
  if (!d) return <Modal title="Request" onClose={onClose}><Loader2 className="w-4 h-4 animate-spin" /></Modal>;
  const needNote = d.canDecide || d.canCancel || d.canEscalate;
  return (
    <Modal wide title={`${d.ref} · ${d.title}`} onClose={onClose}>
      <div className="grid md:grid-cols-5 gap-5">
        <div className="md:col-span-3 space-y-3">
          <div className="flex flex-wrap gap-2 items-center"><Chip r={d} /><span className="text-xs text-slate-500">{d.typeLabel} · {d.priority.toLowerCase()} priority</span></div>
          <dl className="text-sm grid grid-cols-3 gap-y-1.5">
            <dt className="text-slate-500">Raised By</dt><dd className="col-span-2 min-w-0 [overflow-wrap:anywhere]">{d.requester?.name} <span className="text-slate-500">({desigCode(d.requester?.designation)})</span></dd>
            <dt className="text-slate-500">Approver</dt><dd className="col-span-2">{d.approver?.name || 'Administrator'}{d.level > 1 ? ` · escalated to level ${d.level}` : ''}</dd>
            <dt className="text-slate-500">Raised</dt><dd className="col-span-2">{fmt(d.submittedAt)}</dd>
            {d.status === 'SUBMITTED' && <><dt className="text-slate-500">Decide By</dt><dd className={`col-span-2 ${d.overdue ? 'text-rose-700 font-semibold' : ''}`}>{fmt(d.dueAt)}{d.overdue ? ' · overdue' : ''}</dd></>}
            {d.decidedAt && <><dt className="text-slate-500">Decided</dt><dd className="col-span-2 min-w-0 [overflow-wrap:anywhere]">{fmt(d.decidedAt)}{d.decisionNote ? ` — ${d.decisionNote}` : ''}</dd></>}
          </dl>
          {d.summary && <p className="text-sm rounded-md bg-orange-50 border border-orange-200 px-3 py-2"><b>If approved:</b> {d.summary}</p>}
          {d.details && <p className="text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{d.details}</p>}
          {d.applyError && <p className="text-sm rounded-md bg-rose-50 border border-rose-200 text-rose-800 px-3 py-2">The change could not be made: {d.applyError}</p>}

          {edit ? (
            <div className="space-y-2">
              <input className={inputCls(false)} value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
              <textarea rows={3} className={inputCls(false)} value={edit.details} onChange={(e) => setEdit({ ...edit, details: e.target.value })} />
              <div className="flex gap-2"><Btn kind="primary" icon={Send} busy={busy} onClick={() => act('resubmit', { title: edit.title, details: edit.details }, 'Resubmitted')}>Resubmit</Btn><Btn onClick={() => setEdit(null)}>Cancel</Btn></div>
            </div>
          ) : (
            <>
              {(needNote || d.status !== 'CANCELLED') && (
                <textarea rows={2} className={inputCls(false)} value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder={d.canDecide ? 'Note (required to reject or send back)' : 'Write a comment or a reason'} />
              )}
              <div className="flex flex-wrap gap-2">
                {d.canDecide && <>
                  <Btn kind="primary" icon={Check} busy={busy} onClick={() => act('approve', null, 'Approved')}>Approve</Btn>
                  <Btn icon={Undo2} busy={busy} onClick={() => act('return', null, 'Sent back')}>Send Back</Btn>
                  <Btn icon={X} busy={busy} onClick={() => act('reject', null, 'Rejected')}>Reject</Btn></>}
                {d.canResubmit && <Btn kind="primary" icon={Send} onClick={() => setEdit({ title: d.title, details: d.details || '' })}>Edit and Resubmit</Btn>}
                {d.canRetry && <Btn icon={RotateCcw} busy={busy} onClick={() => act('apply', {}, 'Applied')}>Retry the Change</Btn>}
                {d.canEscalate && <Btn icon={ArrowUpCircle} busy={busy} onClick={() => act('escalate', null, 'Escalated')}>Escalate to Next Manager</Btn>}
                {d.canReassign && <Btn icon={UserPlus} onClick={() => setPick({})}>Reassign</Btn>}
                <Btn icon={MessageSquare} busy={busy} disabled={!note.trim()} onClick={() => act('comment', null, 'Comment added')}>Comment</Btn>
                {d.canCancel && <Btn icon={Ban} busy={busy} onClick={() => act('cancel', null, 'Cancelled')}>Cancel Request</Btn>}
              </div>
            </>
          )}
          {pick && (
            <div className="border rounded-md p-2 space-y-2">
              <input className={inputCls(false)} autoFocus placeholder="Search name or code" value={q} onChange={(e) => setQ(e.target.value)} />
              <ul className="max-h-40 overflow-y-auto text-sm divide-y">
                {found.map((p) => (
                  <li key={p.code}><button type="button" className="w-full text-left py-1.5 hover:bg-slate-50" onClick={() => act('reassign', { employee_code: p.code, note }, `Reassigned to ${p.name}`)}>
                    <b>{p.name}</b> <span className="text-slate-500">{p.code} · {desigCode(p.designation)}</span></button></li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <div className="md:col-span-2">
          <h3 className="font-semibold text-sm text-[#0d2a44] mb-2">Life Cycle</h3>
          <ol className="relative border-l-2 border-slate-200 ml-2 space-y-3">
            {d.events.map((e, i) => (
              <li key={i} className="pl-4 relative">
                <span className="absolute -left-[7px] top-1.5 w-3 h-3 rounded-full" style={{ background: DOT[e.action] || '#f26522' }} />
                <div className="text-sm font-medium">{ACTION_WORD[e.action] || e.action}{e.to && e.from !== e.to ? <span className="text-slate-500 font-normal"> → {e.to.toLowerCase()}</span> : null}</div>
                <div className="text-xs text-slate-500">{e.actor} · {fmt(e.at)}</div>
                {e.note && <div className="text-sm text-slate-700 mt-0.5 whitespace-pre-wrap [overflow-wrap:anywhere]">{e.note}</div>}
              </li>
            ))}
          </ol>
        </div>
      </div>
    </Modal>
  );
}
