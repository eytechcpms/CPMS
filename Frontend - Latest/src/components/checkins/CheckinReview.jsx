import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeft, Search, Plus, Pencil, Trash2, Check, X, Loader2, Lock, Send, Undo2, Trophy, TrendingUp, Target,
  LifeBuoy, History, CalendarDays, Users, AlertTriangle,
} from 'lucide-react';
import { api } from '../../services/api';
import { Avatar, fmtDate, fmtDateTime } from '../actions/shared';
import { StatusChip, ResponseChip, Progress, ConfirmDialog } from './ui';
import { SortableTable } from '../ui/sortable';
import { desigCode } from '../../lib/designation';

const SECTION_STYLE = {
  HITS: { icon: Trophy, color: 'text-emerald-600', bar: 'bg-emerald-500', soft: 'bg-emerald-50 border-emerald-200' },
  IMPROVEMENT: { icon: TrendingUp, color: 'text-amber-600', bar: 'bg-amber-500', soft: 'bg-amber-50 border-amber-200' },
  PRIORITY: { icon: Target, color: 'text-sky-600', bar: 'bg-sky-500', soft: 'bg-sky-50 border-sky-200' },
  SUPPORT: { icon: LifeBuoy, color: 'text-rose-600', bar: 'bg-rose-500', soft: 'bg-rose-50 border-rose-200' },
};

const num = (v) => (v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 }));

function CardEditor({ initial = '', onSave, onCancel, saving }) {
  const [v, setV] = useState(initial);
  return (
    <div className="rounded-md border border-[#f26522]/50 bg-white p-2 space-y-2">
      <textarea autoFocus value={v} onChange={(e) => setV(e.target.value)} rows={3} maxLength={1000}
                placeholder="Write your update…" aria-label="Card text"
                className="w-full text-sm rounded border border-slate-200 p-2 focus:outline-none focus:border-[#f26522] resize-y" />
      <div className="flex items-center justify-between">
        <span className="text-[10px] text-slate-400">{v.length}/1000</span>
        <div className="flex gap-1.5">
          <button onClick={onCancel} className="p-1.5 rounded hover:bg-slate-100" aria-label="Cancel"><X className="w-4 h-4" /></button>
          <button onClick={() => onSave(v)} disabled={saving || !v.trim()} aria-label="Save card"
                  className="px-2.5 py-1 rounded bg-[#f26522] text-white text-xs font-bold disabled:opacity-50 flex items-center gap-1">
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />} Save
          </button>
        </div>
      </div>
    </div>
  );
}

function Section({ section, canEdit, busy, onAdd, onUpdate, onDelete }) {
  const st = SECTION_STYLE[section.code];
  const Icon = st.icon;
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [confirmId, setConfirmId] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const doDelete = async () => {
    setDeleting(true);
    await onDelete(confirmId);
    setDeleting(false);
    setConfirmId(null);
  };
  return (
    <div className="rounded-xl border border-slate-200 bg-white flex flex-col min-h-[220px] overflow-hidden">
      <div className={`h-1 ${st.bar}`} />
      <div className="flex items-center justify-between gap-2 px-3 py-2.5 border-b border-slate-100">
        <h4 className="min-w-0 text-sm font-bold text-[#0d2a44] flex items-center gap-2">
          <Icon className={`w-4 h-4 ${st.color}`} /> {section.label}
        </h4>
        <span className="text-xs font-bold text-slate-500 bg-slate-100 rounded-full px-2 py-0.5" aria-label={`${section.cards.length} cards`}>
          {section.cards.length}
        </span>
      </div>
      <div className="p-3 space-y-2 flex-1">
        {section.cards.length === 0 && !adding && <p className="text-xs text-slate-400 italic">Nothing added</p>}
        {section.cards.map((c) => (editing === c.id ? (
          <CardEditor key={c.id} initial={c.body} saving={busy} onCancel={() => setEditing(null)}
                      onSave={async (v) => { if (await onUpdate(c.id, v)) setEditing(null); }} />
        ) : (
          <div key={c.id} className={`group rounded-md border p-2.5 text-sm ${st.soft}`}>
            <p className="text-slate-800 whitespace-pre-wrap [overflow-wrap:anywhere]">{c.body}</p>
            <div className="flex items-center justify-between gap-2 mt-1.5">
              <span className="min-w-0 text-[10px] text-slate-500 [overflow-wrap:anywhere]">{c.author} · {fmtDateTime(c.updated_at)}</span>
              {canEdit && (
                <span className="flex gap-1 opacity-70 group-hover:opacity-100">
                  <button onClick={() => setEditing(c.id)} className="p-1 rounded hover:bg-white" aria-label="Edit card"><Pencil className="w-3.5 h-3.5" /></button>
                  <button onClick={() => setConfirmId(c.id)} className="p-1 rounded hover:bg-white text-rose-600" aria-label="Delete card"><Trash2 className="w-3.5 h-3.5" /></button>
                </span>
              )}
            </div>
          </div>
        )))}
        {adding && (
          <CardEditor saving={busy} onCancel={() => setAdding(false)}
                      onSave={async (v) => { if (await onAdd(section.code, v)) setAdding(false); }} />
        )}
      </div>
      {canEdit && !adding && (
        <button onClick={() => setAdding(true)} className="m-3 mt-0 text-xs font-bold text-[#f26522] border border-dashed border-[#f26522]/50 rounded-md py-1.5 hover:bg-orange-50 flex items-center justify-center gap-1">
          <Plus className="w-3.5 h-3.5" /> Add Card
        </button>
      )}
      {confirmId && (
        <ConfirmDialog title="Delete This Card?" confirmLabel="Delete" busy={deleting}
                       message={`The card will be removed from “${section.label}”. This action is recorded in the audit trail.`}
                       onCancel={() => setConfirmId(null)} onConfirm={doDelete} />
      )}
    </div>
  );
}

function KpiActual({ row, canEdit, onSave }) {
  const [v, setV] = useState(row.actual ?? '');
  useEffect(() => setV(row.actual ?? ''), [row.actual]);
  if (!canEdit) return <span className="font-semibold">{num(row.actual)}</span>;
  const changed = String(v) !== String(row.actual ?? '');
  return (
    <span className="inline-flex items-center gap-1">
      <input type="number" min="0" step="any" value={v} onChange={(e) => setV(e.target.value)} aria-label={`Actual for ${row.name}`}
             className="w-28 text-right rounded border border-slate-300 px-2 py-1 text-sm focus:outline-none focus:border-[#f26522]" />
      {changed && <button onClick={() => onSave(row.kpi_id, v)} className="p-1 rounded bg-[#f26522] text-white" aria-label="Save actual"><Check className="w-3.5 h-3.5" /></button>}
    </span>
  );
}

export default function CheckinReview({ checkinId, onBack, onEdit, notify, me, asAssignee = false }) {
  const [detail, setDetail] = useState(null);
  const [selected, setSelected] = useState(null);
  const [resp, setResp] = useState(null);
  const [q, setQ] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState('agenda');

  const loadDetail = useCallback(async () => {
    try {
      const d = await api.checkins.get(checkinId);
      setDetail(d);
      setSelected((s) => s || d.people.find((p) => p.id === me.id)?.id || d.people[0]?.id || null);
    } catch (e) { setError(e.message); }
  }, [checkinId, me.id]);

  const loadResp = useCallback(async () => {
    if (!selected) { setResp(null); return; }
    try { setResp(await api.checkins.response(checkinId, selected)); } catch (e) { notify('error', 'Could not load response', e.message); }
  }, [checkinId, selected, notify]);

  useEffect(() => { loadDetail(); }, [loadDetail]);
  useEffect(() => { loadResp(); }, [loadResp]);

  // Any server-side rejection (e.g. closed from another tab) refreshes the view so it turns read-only.
  const run = async (fn, okMsg) => {
    setBusy(true);
    try {
      const r = await fn();
      if (r?.sections) setResp(r);
      if (okMsg) notify('success', okMsg);
      loadDetail();
      return true;
    } catch (e) {
      notify('error', 'Not saved', e.errors?.[0]?.message || e.message);
      if (e.status === 409 || e.status === 403) { loadDetail(); loadResp(); }
      return false;
    } finally { setBusy(false); }
  };

  if (error) return <div className="p-6"><button onClick={onBack} className="text-sm font-semibold text-[#195584] flex items-center gap-1 mb-3"><ArrowLeft className="w-4 h-4" /> Back</button><div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-rose-700 text-sm">{error}</div></div>;
  if (!detail) return <div className="p-10 text-center text-slate-500 text-sm"><Loader2 className="w-5 h-5 animate-spin inline mr-2" />Loading check-in…</div>;

  const closed = detail.status === 'CLOSED';
  // From "Assigned to Me" the user acts only as an assignee: no configuration, and only their own response is editable.
  const manage = detail.can_edit && !asAssignee;
  const canEditResp = Boolean(resp?.can_edit) && (!asAssignee || selected === me.id);
  const canWithdraw = Boolean(resp?.can_withdraw) && (!asAssignee || selected === me.id);
  const people = detail.people.filter((p) => `${p.name} ${p.employee_code}`.toLowerCase().includes(q.toLowerCase()));
  const sel = detail.people.find((p) => p.id === selected);

  return (
    <div className="p-4 sm:p-6 space-y-4">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <button onClick={onBack} className="shrink-0 mt-1 p-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50" aria-label="Back to check-ins"><ArrowLeft className="w-4 h-4" /></button>
          <div className="min-w-0">
            <p className="text-[11px] font-bold text-slate-400">{detail.code} · Review Board</p>
            <h1 className="text-xl font-extrabold text-[#0d2a44] truncate" title={detail.name}>{detail.name}</h1>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mt-1 text-xs text-slate-600">
              <span className="flex items-center gap-1"><CalendarDays className="w-3.5 h-3.5" /> Check-in {fmtDate(detail.checkin_date)}</span>
              <span>Period <b>{detail.period_label}</b></span>
              <span>Created by <b>{detail.created_by.name}</b></span>
              <StatusChip status={detail.status} />
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="w-44 max-w-full"><Progress submitted={detail.submitted} expected={detail.expected} percent={detail.percent} /></div>
          {manage && (
            <>
              <button onClick={() => run(() => api.checkins.setAccepting(detail.id, closed), closed ? 'Check-in reopened' : 'Responses closed')}
                      disabled={busy} role="switch" aria-checked={!closed}
                      className="flex items-center gap-2 text-xs font-bold rounded-md border border-slate-300 bg-white px-3 py-2 hover:bg-slate-50">
                <span className={`relative w-8 h-4 rounded-full ${closed ? 'bg-slate-300' : 'bg-emerald-500'}`}>
                  <span className={`absolute top-0.5 left-0.5 w-3 h-3 rounded-full bg-white transition-transform ${closed ? '' : 'translate-x-4'}`} />
                </span>
                Accepting Responses
              </button>
              <button onClick={() => onEdit(detail)} className="text-xs font-bold rounded-md border border-slate-300 bg-white px-3 py-2 hover:bg-slate-50 flex items-center gap-1"><Pencil className="w-3.5 h-3.5" /> Edit</button>
            </>
          )}
        </div>
      </div>

      {closed && (
        <div className="rounded-lg border border-slate-300 bg-slate-100 text-slate-700 text-sm px-4 py-2.5 flex items-center gap-2">
          <Lock className="w-4 h-4" /> This check-in is <b>Closed</b>. All responses are read-only.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[280px_minmax(0,1fr)] gap-4 items-start">
        {/* Assignees */}
        <aside className="rounded-xl border border-slate-200 bg-white overflow-hidden lg:sticky lg:top-20">
          <div className="px-3 py-2.5 border-b border-slate-100 flex items-center justify-between">
            <span className="text-sm font-bold text-[#0d2a44] flex items-center gap-1.5"><Users className="w-4 h-4 text-[#f26522]" /> Assigned People</span>
            <span className="text-xs text-slate-500">{detail.people.length}</span>
          </div>
          {detail.people.length > 5 && (
            <div className="p-2 border-b border-slate-100 relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search assignee…" aria-label="Search assignee"
                     className="w-full rounded border border-slate-200 pl-7 pr-2 py-1.5 text-sm focus:outline-none focus:border-[#f26522]" />
            </div>
          )}
          <ul className="max-h-[60vh] overflow-y-auto divide-y divide-slate-100">
            {people.map((p) => (
              <li key={p.id}>
                <button onClick={() => setSelected(p.id)}
                        className={`w-full text-left px-3 py-2.5 flex items-center gap-2.5 hover:bg-orange-50/60 ${selected === p.id ? 'bg-orange-50 border-l-4 border-[#f26522]' : 'border-l-4 border-transparent'}`}>
                  <Avatar name={p.name} size="w-8 h-8 text-[11px]" />
                  <span className="flex-1 min-w-0">
                    <span className="block text-sm font-semibold text-slate-800 truncate">{p.name}{p.id === me.id && <span className="text-[10px] text-slate-400"> (me)</span>}</span>
                    <span className="block text-[11px] text-slate-500 truncate">{p.employee_code}{p.designation_code ? ` · ${desigCode(p.designation_code)}` : ''} · {p.cards} card{p.cards === 1 ? '' : 's'}</span>
                  </span>
                  <ResponseChip status={p.status} />
                </button>
              </li>
            ))}
            {people.length === 0 && <li className="px-3 py-4 text-xs text-slate-400">No matching assignee</li>}
          </ul>
        </aside>

        {/* Response */}
        <section className="space-y-4 min-w-0">
          {!sel || !resp ? (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
              {detail.people.length ? <><Loader2 className="w-4 h-4 animate-spin inline mr-2" />Loading response…</> : 'No assignee responses are visible to you.'}
            </div>
          ) : (
            <>
              <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 flex flex-col md:flex-row md:items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <Avatar name={resp.employee.name} size="w-10 h-10 text-sm" />
                  <div className="min-w-0">
                    <p className="font-bold text-[#0d2a44] truncate">{resp.employee.name}</p>
                    <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
                      {resp.employee.employee_code}{resp.employee.designation_code ? ` · ${desigCode(resp.employee.designation_code)}` : ''}
                      {resp.submitted_at ? ` · Submitted ${fmtDateTime(resp.submitted_at)}` : ''}
                    </p>
                  </div>
                  <ResponseChip status={resp.status} />
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {canWithdraw && (
                    <button disabled={busy} onClick={() => run(() => api.checkins.withdraw(detail.id, selected), 'Response withdrawn')}
                            className="text-xs font-bold rounded-md border border-slate-300 bg-white px-3 py-2 hover:bg-slate-50 flex items-center gap-1"><Undo2 className="w-3.5 h-3.5" /> Withdraw</button>
                  )}
                  {canEditResp && (
                    <button disabled={busy} onClick={() => run(() => api.checkins.submit(detail.id, selected), resp.status === 'SUBMITTED' ? 'Response re-submitted' : 'Response submitted')}
                            className="text-xs font-bold rounded-md bg-[#f26522] text-white px-3 py-2 hover:bg-[#d9551a] disabled:opacity-60 flex items-center gap-1">
                      <Send className="w-3.5 h-3.5" /> {resp.status === 'SUBMITTED' ? 'Re-Submit' : 'Submit Response'}
                    </button>
                  )}
                  {!canEditResp && !closed && <span className="text-[11px] text-slate-500 flex items-center gap-1"><Lock className="w-3.5 h-3.5" /> View Only</span>}
                </div>
              </div>

              <div className="flex gap-1 border-b border-slate-200 overflow-x-auto [&>*]:shrink-0" role="tablist">
                {[['agenda', 'Agenda'], ['scorecard', `Scorecard (${resp.kpis.length})`], ...(manage ? [['history', 'Audit Trail']] : [])].map(([k, l]) => (
                  <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                          className={`px-4 py-2 text-sm font-semibold border-b-2 -mb-px ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{l}</button>
                ))}
              </div>

              {tab === 'agenda' && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {resp.sections.map((s) => (
                    <Section key={s.code} section={s} canEdit={canEditResp} busy={busy}
                             onAdd={(cat, body) => run(() => api.checkins.addCard(detail.id, selected, { category: cat, body }), 'Card added')}
                             onUpdate={(id, body) => run(() => api.checkins.updateCard(id, { body }), 'Card updated')}
                             onDelete={(id) => run(() => api.checkins.deleteCard(id), 'Card deleted')} />
                  ))}
                </div>
              )}

              {tab === 'scorecard' && (
                <div className="rounded-xl border border-slate-200 bg-white overflow-x-auto">
                  <SortableTable rows={resp.kpis} rowKey={(k) => k.kpi_id} className="w-full text-sm min-w-[820px]"
                    headClass="bg-slate-50 text-[11px] text-slate-500 border-b border-slate-200" thClass="px-3 py-2.5"
                    empty={<p className="px-3 py-6 text-center text-xs text-slate-400">No scorecard KPIs for this reporting period</p>}
                    rowProps={() => ({ className: 'hover:bg-slate-50/60' })}
                    cols={[['strategy', 'Strategy'], ['priority', 'Priority'], ['name', 'Metric'], ['unit', 'UOM'], ['frequency', 'Frequency'], ['plan', 'Plan', 'right'], ['actual', 'Actual', 'right']]}
                    render={(k) => <>
                          <td className="px-3 py-2 text-slate-600 whitespace-nowrap">{k.strategy || '—'}</td>
                          <td className="px-3 py-2 text-slate-600 whitespace-nowrap">{k.priority || '—'}</td>
                          <td className="px-3 py-2 font-semibold text-slate-800 whitespace-nowrap">{k.name}<span className="block text-[10px] font-normal text-slate-400">{k.code} · {k.period_label}</span></td>
                          <td className="px-3 py-2 whitespace-nowrap">{k.unit}</td>
                          <td className="px-3 py-2 whitespace-nowrap capitalize">{String(k.frequency || '').toLowerCase()}</td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">{num(k.plan)}</td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">
                            <KpiActual row={k} canEdit={canEditResp}
                                       onSave={(kpiId, v) => run(() => api.checkins.setKpi(detail.id, selected, kpiId, v === '' ? null : v), 'Actual saved')} />
                            {k.overridden && <span className="block text-[10px] text-amber-600">system: {num(k.system_actual)}</span>}
                          </td>
                    </>} />
                </div>
              )}

              {tab === 'history' && (
                <div className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
                  {detail.people.some((p) => p.notify_error?.startsWith('Email failed')) && (
                    <div className="px-4 py-2.5 bg-amber-50 text-amber-800 text-xs flex flex-wrap items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5"><AlertTriangle className="w-4 h-4" /> Some email notifications failed.</span>
                      <button onClick={() => run(() => api.checkins.retryNotifications(detail.id), 'Notifications re-sent')} className="font-bold underline">Retry</button>
                    </div>
                  )}
                  {detail.activity.map((a, i) => (
                    <div key={i} className="px-4 py-2.5 text-sm flex flex-wrap sm:flex-nowrap items-start gap-x-3 gap-y-1">
                      <History className="w-4 h-4 text-slate-400 mt-0.5 shrink-0" />
                      <div className="min-w-0">
                        <p><b>{a.actor}</b> <span className="text-slate-500">· {a.action.replace(/_/g, ' ').toLowerCase()}</span></p>
                        {a.detail && <p className="text-xs text-slate-500 break-words">{a.detail}</p>}
                      </div>
                      <span className="ml-auto text-[11px] text-slate-400 whitespace-nowrap">{fmtDateTime(a.at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
