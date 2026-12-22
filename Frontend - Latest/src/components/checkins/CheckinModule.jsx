import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CalendarCheck, Plus, Search, RotateCcw, Eye, Pencil, Trash2, Loader2, CheckCircle2, XCircle, AlertTriangle,
  ClipboardList, Radio, Users, PieChart, Inbox, Send,
} from 'lucide-react';
import { api } from '../../services/api';
import { Avatar, fmtDate } from '../actions/shared';
import { StatusChip, ResponseChip, Progress } from './ui';
import CheckinFormModal from './CheckinFormModal';
import CheckinReview from './CheckinReview';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';
import Portal from '../common/Portal';

function useDebounced(v, ms = 300) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

function Toasts({ items, onDismiss }) {
  const s = { success: 'border-emerald-300 bg-emerald-50 text-emerald-800', error: 'border-rose-300 bg-rose-50 text-rose-800', warning: 'border-amber-300 bg-amber-50 text-amber-800' };
  const I = { success: CheckCircle2, error: XCircle, warning: AlertTriangle };
  return (
    <div className="fixed bottom-5 right-5 z-[70] space-y-2 w-[340px] max-w-[calc(100vw-2.5rem)]" aria-live="polite">
      {items.map((t) => {
        const Icon = I[t.type];
        return (
          <div key={t.id} className={`flex items-start gap-2 rounded-lg border shadow-lg px-3 py-2.5 text-sm ${s[t.type]}`}>
            <Icon className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1 min-w-0 [overflow-wrap:anywhere]"><p className="font-bold">{t.title}</p>{t.body && <p className="text-xs mt-0.5">{t.body}</p>}</div>
            <button onClick={() => onDismiss(t.id)} aria-label="Dismiss" className="text-xs opacity-60 hover:opacity-100">✕</button>
          </div>
        );
      })}
    </div>
  );
}

function StatCard({ icon: Icon, label, value, sub, tone }) {
  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-white px-4 py-3 flex items-center gap-3">
      <span className={`w-10 h-10 shrink-0 rounded-lg flex items-center justify-center ${tone}`}><Icon className="w-5 h-5" /></span>
      <div className="min-w-0">
        <p className="text-[11px] font-bold text-slate-500 truncate" title={label}>{label}</p>
        <p className="text-xl font-extrabold text-[#0d2a44] leading-tight truncate">{value}</p>
        {sub && <p className="text-[11px] text-slate-400 truncate">{sub}</p>}
      </div>
    </div>
  );
}

function ConfirmDelete({ row, onCancel, onConfirm, busy }) {
  const responded = row.submitted > 0;
  return (
    <Portal>
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 p-3" role="alertdialog" aria-modal="true" aria-labelledby="chk-del-title">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-md p-5 space-y-3">
        <h2 id="chk-del-title" className="font-bold text-[#0d2a44] flex items-center gap-2"><Trash2 className="w-5 h-5 text-rose-600" /> Delete Check-In?</h2>
        <p className="text-sm text-slate-600 [overflow-wrap:anywhere]"><b>{row.name}</b> ({row.code}) will be removed from the list for everyone.</p>
        {responded && (
          <p className="text-xs rounded-md bg-amber-50 border border-amber-200 text-amber-800 px-3 py-2">
            {row.submitted} submitted response{row.submitted === 1 ? '' : 's'} and the audit trail will be archived, not erased.
          </p>
        )}
        <div className="flex justify-end gap-2 pt-1">
          <button onClick={onCancel} className="px-4 py-2 text-sm font-semibold rounded-md border border-slate-300 hover:bg-slate-50">Cancel</button>
          <button onClick={onConfirm} disabled={busy} className="px-4 py-2 text-sm font-bold rounded-md bg-rose-600 text-white hover:bg-rose-700 disabled:opacity-60 flex items-center gap-2">
            {busy && <Loader2 className="w-4 h-4 animate-spin" />} Delete
          </button>
        </div>
      </div>
    </div>
    </Portal>
  );
}

const ACT = 'p-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed';

export default function CheckinModule({ currentUser, openId, onOpened }) {
  const [lookups, setLookups] = useState(null);
  const [tab, setTab] = useState('created');
  const [q, setQ] = useState('');
  const [typeCode, setTypeCode] = useState('');
  const [status, setStatus] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [form, setForm] = useState(null); // null | {} (create) | detail (edit)
  const [reviewId, setReviewId] = useState(null);
  const [asAssignee, setAsAssignee] = useState(false); // opened from "Assigned to Me": respond only, no configuration
  const openReview = (id, assignee) => { setAsAssignee(assignee); setReviewId(id); };
  const [reviewVersion, setReviewVersion] = useState(0);
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toasts, setToasts] = useState([]);
  const dq = useDebounced(q);
  const peopleSort = useCallback((e) => naturalSort({ data: e.data, field: (r) => (tab === 'created' ? r.assignees.length : r.created_by?.name), order: e.order }), [tab]);

  const notify = useCallback((type, title, body) => {
    const id = Math.random();
    setToasts((t) => [...t, { id, type, title, body }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);

  useEffect(() => {
    api.checkins.lookups().then(setLookups).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (openId) { openReview(openId, true); onOpened?.(); }
  }, [openId, onOpened]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api.checkins.list({ tab, q: dq, type_code: typeCode, status }));
      setError('');
    } catch (e) { setError(e.message); } finally { setLoading(false); }
  }, [tab, dq, typeCode, status]);

  useEffect(() => { if (!reviewId) load(); }, [load, reviewId]);

  const openEdit = async (row) => {
    try { setForm(await api.checkins.get(row.id)); } catch (e) { notify('error', 'Could not open check-in', e.message); }
  };

  const saved = (c, editing) => {
    setForm(null);
    if (c.duplicate) notify('warning', 'Already created', `${c.code} was created by an earlier request.`);
    else notify('success', editing ? 'Check-in updated' : 'Check-in created',
      editing ? c.name : `${c.code} assigned to ${c.expected} ${c.expected === 1 ? 'person' : 'people'}; notifications sent.`);
    if (reviewId) setReviewVersion((v) => v + 1); else load();
  };

  const confirmDelete = async () => {
    setBusy(true);
    try {
      await api.checkins.remove(deleting.id);
      notify('success', 'Check-in deleted', deleting.name);
      setDeleting(null);
      load();
    } catch (e) { notify('error', 'Could not delete', e.message); } finally { setBusy(false); }
  };

  const reset = () => { setQ(''); setTypeCode(''); setStatus(''); };
  const types = Object.fromEntries((lookups?.types || []).map((t) => [t.code, t.name]));
  const sm = data?.summary;
  const me = { id: currentUser.dbId, name: currentUser.name };

  if (reviewId) {
    return (
      <>
        <CheckinReview key={`${reviewId}-${reviewVersion}`} checkinId={reviewId} me={me} notify={notify} asAssignee={asAssignee}
                       onBack={() => setReviewId(null)} onEdit={(d) => setForm(d)} />
        {form && lookups && <CheckinFormModal lookups={lookups} initial={form.id ? form : null} onClose={() => setForm(null)} onSaved={saved} />}
        <Toasts items={toasts} onDismiss={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
      </>
    );
  }

  return (
    <div className="p-4 sm:p-6 space-y-4">
      {lookups?.can_create && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button onClick={() => setForm({})} className="px-4 py-2 rounded-md bg-[#f26522] text-white text-sm font-bold hover:bg-[#d9551a] flex items-center gap-1.5 shadow-sm">
            <Plus className="w-4 h-4" /> Create Check-In
          </button>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto [&>*]:shrink-0" role="tablist">
        {[['created', 'Created by Me', ClipboardList], ['assigned', 'Assigned to Me', Inbox]].map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" /> {l}
            <span className={`text-[11px] rounded-full px-1.5 ${tab === k ? 'bg-orange-100 text-[#f26522]' : 'bg-slate-100 text-slate-500'}`}>{data?.counts?.[k] ?? '–'}</span>
          </button>
        ))}
      </div>

      {/* Summary */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <StatCard icon={ClipboardList} label={tab === 'created' ? 'Total Created' : 'Total Assigned'} value={sm?.total ?? '–'} sub={sm ? `${sm.closed} closed` : ''} tone="bg-indigo-50 text-indigo-600" />
        <StatCard icon={Radio} label="Currently Accepting" value={sm?.accepting ?? '–'} sub="Open for responses" tone="bg-emerald-50 text-emerald-600" />
        <StatCard icon={Users} label="People Assigned" value={sm?.people ?? '–'} sub="Unique assignees" tone="bg-sky-50 text-sky-600" />
        <StatCard icon={PieChart} label="Response Rate" value={sm ? `${sm.percent}%` : '–'} sub={sm ? `${sm.submitted} of ${sm.expected} submitted` : ''} tone="bg-orange-50 text-[#f26522]" />
      </div>

      {/* Filters */}
      <div className="flex flex-col md:flex-row gap-2">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search check-in name or ID…" aria-label="Search check-ins"
                 className="w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
        </div>
        <Select value={typeCode} onChange={(e) => setTypeCode(e.target.value)} aria-label="Filter by type" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All types</option>
          {(lookups?.types || []).map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}
        </Select>
        <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All statuses</option>
          {(lookups?.statuses || []).map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
        </Select>
        {(q || typeCode || status) && (
          <button onClick={reset} className="px-3 py-2 text-sm font-semibold rounded-md border border-slate-300 bg-white hover:bg-slate-50 flex items-center gap-1"><RotateCcw className="w-4 h-4" /> Reset</button>
        )}
      </div>

      {/* Table */}
      <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        {error && <div className="px-4 py-3 text-sm text-rose-700 bg-rose-50 border-b border-rose-200">{error}</div>}
        <DataTable value={data?.items || []} dataKey="id" label="check-ins" className="text-sm" tableClassName="min-w-[1000px]"
                   rowClassName={() => 'hover:bg-orange-50/30'}
                   emptyMessage={loading && !data
                     ? <div className="py-6 text-center text-slate-400"><Loader2 className="w-5 h-5 animate-spin inline" /></div>
                     : <div className="py-8 text-center">
                         <CalendarCheck className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                         <p className="text-sm text-slate-500">{q || typeCode || status ? 'No check-ins match your filters.' : tab === 'created' ? 'You have not created any check-ins yet.' : 'No check-ins are assigned to you.'}</p>
                       </div>}>
          <Column header="Check-In" sortable field="name" headerClassName="px-4" bodyClassName="px-4 py-3" body={(r) => (
            <>
              <button onClick={() => openReview(r.id, tab === 'assigned')} className="text-left font-semibold text-[#0d2a44] hover:text-[#f26522] whitespace-nowrap">{r.name}</button>
              <p className="text-[11px] text-slate-400 whitespace-nowrap">{r.code} · {types[r.type_code] || r.type_code}
                {r.my_status && <span className="ml-1.5 inline-block align-middle"><ResponseChip status={r.my_status} /></span>}
              </p>
            </>
          )} />
          <Column header="Reporting Period" sortable field="period_start" headerClassName="px-4" bodyClassName="px-4 py-3 whitespace-nowrap text-slate-700" body={(r) => <>{fmtDate(r.period_start)} – {fmtDate(r.period_end)}</>} />
          <Column header="Check-In Date" sortable field="checkin_date" headerClassName="px-4" bodyClassName="px-4 py-3 whitespace-nowrap text-slate-700" body={(r) => fmtDate(r.checkin_date)} />
          <Column header="Status" sortable field="status" headerClassName="px-4" bodyClassName="px-4 py-3" body={(r) => <StatusChip status={r.status} />} />
          <Column header="Responses" sortable field="percent" headerClassName="px-4" bodyClassName="px-4 py-3" body={(r) => <Progress submitted={r.submitted} expected={r.expected} percent={r.percent} />} />
          <Column header={tab === 'created' ? 'Assigned To' : 'Created By'} sortable sortField="people" sortFunction={peopleSort} headerClassName="px-4" bodyClassName="px-4 py-3" body={(r) => (
                    tab === 'created' ? (
                      <div className="flex items-center whitespace-nowrap" title={r.assignees.map((a) => `${a.name} (${a.status.toLowerCase()})`).join(', ')}>
                        {r.assignees.slice(0, 4).map((a, i) => <span key={a.id} className={i ? '-ml-1.5' : ''}><Avatar name={a.name} /></span>)}
                        <span className="ml-1.5 text-xs text-slate-600">{r.assignees.length} {r.assignees.length === 1 ? 'person' : 'people'}</span>
                      </div>
                    ) : (
                      <span className="flex items-center gap-1.5 whitespace-nowrap text-xs text-slate-700"><Avatar name={r.created_by.name} /> {r.created_by.name}</span>
                    )
          )} />
          <Column header="Actions" alignHeader="right" headerClassName="px-4 text-right" bodyClassName="px-4 py-3" body={(r) => (
                    <div className="flex justify-end gap-1.5">
                      {tab === 'assigned' ? (
                        // Assigned to Me: the check-in belongs to its creator, so only respond / view is offered here.
                        <button onClick={() => openReview(r.id, true)} title={r.status === 'CLOSED' ? 'View (read-only)' : r.my_status === 'PENDING' ? 'Respond' : 'View my response'}
                                aria-label={`Respond to ${r.name}`}
                                className={`px-2.5 py-1.5 rounded-md text-xs font-bold flex items-center gap-1.5 whitespace-nowrap ${r.status === 'ACCEPTING' && r.my_status === 'PENDING' ? 'bg-[#f26522] text-white hover:bg-[#d9551a]' : 'border border-slate-200 bg-white text-[#195584] hover:bg-slate-50'}`}>
                          {r.status === 'ACCEPTING' && r.my_status === 'PENDING'
                            ? <><Send className="w-3.5 h-3.5" /> Respond</>
                            : <><Eye className="w-3.5 h-3.5" /> View</>}
                        </button>
                      ) : (
                        <>
                          <button onClick={() => openReview(r.id, false)} className={ACT} title={r.status === 'CLOSED' ? 'Review (read-only)' : 'Review'} aria-label={`Review ${r.name}`}>
                            <Eye className="w-4 h-4 text-[#195584]" />
                          </button>
                          <button onClick={() => openEdit(r)} disabled={!r.can_edit} className={ACT} title={r.can_edit ? 'Edit' : 'Only the creator can edit'} aria-label={`Edit ${r.name}`}>
                            <Pencil className="w-4 h-4 text-slate-600" />
                          </button>
                          <button onClick={() => setDeleting(r)} disabled={!r.can_delete} className={ACT} title={r.can_delete ? 'Delete' : 'Only the creator can delete'} aria-label={`Delete ${r.name}`}>
                            <Trash2 className="w-4 h-4 text-rose-600" />
                          </button>
                        </>
                      )}
                    </div>
          )} />
        </DataTable>
      </div>

      {form && lookups && <CheckinFormModal lookups={lookups} initial={form.id ? form : null} onClose={() => setForm(null)} onSaved={saved} />}
      {deleting && <ConfirmDelete row={deleting} busy={busy} onCancel={() => setDeleting(null)} onConfirm={confirmDelete} />}
      <Toasts items={toasts} onDismiss={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
    </div>
  );
}
