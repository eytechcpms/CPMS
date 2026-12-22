import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  X, Pencil, ListPlus, Archive, ArchiveRestore, Paperclip, Download, Trash2, MessageSquare, MessagesSquare, History,
  Send, CalendarDays, Repeat, Layers, Tag, CornerDownRight, Loader2,
} from 'lucide-react';
import { Button } from '../ui';
import { api } from '../../services/api';
import { StatusChip, PriorityChip, Avatar, fmtDate, fmtDateTime, fmtSize } from './shared';
import Portal from '../common/Portal';

const STATUS_ACTION = {
  IN_PROGRESS: { label: 'Start / Resume', variant: 'lightNavy' },
  SUBMITTED: { label: 'Submit for Closure', variant: 'navy' },
  COMPLETED: { label: 'Mark Completed', variant: 'primary' },
  CANCELLED: { label: 'Cancel Task', variant: 'danger' },
  TODO: { label: 'Move to To Do / Reopen', variant: 'secondary' },
};

function Messages({ task, channel, canPost }) {
  const [items, setItems] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const end = useRef(null);

  const load = useCallback(() => api.actions.messages(task.id, channel).then(setItems).catch((e) => setError(e.message)), [task.id, channel]);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);
  useEffect(() => { if (channel === 'CHAT') end.current?.scrollIntoView({ block: 'nearest' }); }, [items, channel]);

  const send = async (e) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      setItems(await api.actions.postMessage(task.id, channel, text));
      setText('');
    } catch (err) {
      setError(err.errors?.[0]?.message || err.message);
    } finally {
      setBusy(false);
    }
  };

  const composer = canPost && (
    <form onSubmit={send} className="flex items-end gap-2">
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={2000}
                onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(e); }}
                aria-label={channel === 'CHAT' ? 'Chat message' : 'New comment'}
                placeholder={channel === 'CHAT' ? 'Type a message… (Ctrl+Enter to send)' : 'Add a comment… (Ctrl+Enter to post)'}
                className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/60" />
      <Button type="submit" icon={busy ? Loader2 : Send} disabled={!text.trim() || busy}>{channel === 'CHAT' ? 'Send' : 'Post'}</Button>
    </form>
  );

  return (
    <div className="space-y-3">
      {error && <p className="text-xs text-rose-600">{error}</p>}
      {channel === 'COMMENT' && composer}
      {channel === 'COMMENT' ? (
        items.length === 0 ? <p className="text-sm text-slate-400 py-4 text-center">No comments yet.</p> : (
          <ul className="space-y-2">
            {items.map((m, i) => (
              <li key={m.id} className={`rounded-lg border px-3 py-2 ${i === 0 ? 'border-orange-200 bg-orange-50/50' : 'border-slate-200 bg-white'}`}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
                  <Avatar name={m.author.name} />
                  <span className="font-bold text-slate-700">{m.author.name}</span>
                  <span className="text-slate-400">{fmtDateTime(m.created_at)}</span>
                  {i === 0 && <span className="ml-auto text-[10px] font-bold text-[#f26522]">Latest</span>}
                </div>
                <p className="text-sm text-slate-700 mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]">{m.body}</p>
              </li>
            ))}
          </ul>
        )
      ) : (
        <>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 h-72 overflow-y-auto space-y-2" aria-live="polite">
            {items.length === 0 && <p className="text-sm text-slate-400 text-center pt-24">Start the conversation for this task.</p>}
            {items.map((m) => (
              <div key={m.id} className={`flex ${m.mine ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[80%] rounded-2xl px-3 py-2 shadow-xs ${m.mine ? 'bg-[#0d2a44] text-white rounded-br-sm' : 'bg-white border border-slate-200 rounded-bl-sm'}`}>
                  <p className={`text-[11px] font-bold ${m.mine ? 'text-orange-300' : 'text-[#f26522]'}`}>{m.author.name}</p>
                  <p className="text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{m.body}</p>
                  <p className={`text-[10px] mt-0.5 text-right ${m.mine ? 'text-slate-300' : 'text-slate-400'}`}>{fmtDateTime(m.created_at)}</p>
                </div>
              </div>
            ))}
            <div ref={end} />
          </div>
          {composer}
        </>
      )}
      {!canPost && <p className="text-xs text-slate-400">Only the task creator and assignees can post here.</p>}
    </div>
  );
}

export default function TaskDetailDrawer({ taskId, initialTab, onClose, onEdit, onAddSubtask, onChanged, onOpenTask, toast }) {
  const [task, setTask] = useState(null);
  const [tab, setTab] = useState(initialTab || 'COMMENT');
  const [seen, setSeen] = useState({}); // tabs opened in this session (their unread badge is cleared)
  const [pending, setPending] = useState(null); // status awaiting confirmation
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api.actions.get(taskId).then(setTask).catch((e) => { toast('error', 'Could not open task', e.message); onClose(); }),
    [taskId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setTask(null); setTab(initialTab || 'COMMENT'); setSeen({}); load(); }, [load]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSeen((s) => ({ ...s, [tab]: true })); }, [tab]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && !pending) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, pending]);

  const act = async (fn, okMsg) => {
    setBusy(true);
    try {
      const t = await fn();
      if (t) setTask(t);
      toast('success', okMsg);
      onChanged();
    } catch (e) {
      toast('error', 'Action not completed', e.message);
    } finally {
      setBusy(false);
      setPending(null);
      setNote('');
    }
  };

  const p = task?.permissions || {};
  return (
    <Portal>
    <div className="fixed inset-0 z-[55] flex justify-end" role="dialog" aria-modal="true" aria-label="Task details">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} />
      <aside className="relative h-full w-full max-w-3xl bg-slate-50 shadow-2xl flex flex-col">
        {!task ? (
          <div className="flex-1 flex items-center justify-center"><Loader2 className="w-6 h-6 animate-spin text-[#f26522]" /></div>
        ) : (
          <>
            <div className="bg-[#0d2a44] text-white px-6 py-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs font-mono text-orange-300">
                    {task.task_code}{task.parent_code && <> · sub-task of <button onClick={() => onOpenTask(task.parent_id)} className="underline">{task.parent_code}</button></>}
                    {task.is_archived && <span className="ml-2 rounded bg-white/15 px-1.5 py-0.5 text-[10px]">Archived</span>}
                  </p>
                  <h3 className={`font-bold text-lg leading-snug [overflow-wrap:anywhere] ${task.status === 'CANCELLED' ? 'line-through decoration-slate-400' : ''}`}>{task.name}</h3>
                  <div className="flex flex-wrap items-center gap-2 mt-1.5">
                    <StatusChip code={task.group} label={task.group === 'DELAYED' ? `Delayed · ${task.status_label}` : task.status_label} />
                    <PriorityChip code={task.priority} label={task.priority_label} />
                  </div>
                </div>
                <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md text-slate-300 hover:text-white hover:bg-white/10 shrink-0"><X className="w-5 h-5" /></button>
              </div>
              <div className="flex flex-wrap gap-2 mt-3">
                {p.can_edit && <Button size="sm" variant="secondary" icon={Pencil} onClick={() => onEdit(task)}>Edit</Button>}
                {p.can_add_subtask && <Button size="sm" variant="secondary" icon={ListPlus} onClick={() => onAddSubtask(task)}>Add Sub Task</Button>}
                {p.allowed_statuses?.map((s) => (
                  <Button key={s} size="sm" variant={STATUS_ACTION[s].variant} disabled={busy} onClick={() => setPending(s)}>{STATUS_ACTION[s].label}</Button>
                ))}
                {p.can_archive && <Button size="sm" variant="ghost" className="!text-slate-200 hover:!bg-white/10" icon={Archive} disabled={busy}
                                          onClick={() => act(() => api.actions.archive(task.id, true), 'Task archived')}>Archive</Button>}
                {p.can_restore && <Button size="sm" variant="secondary" icon={ArchiveRestore} disabled={busy}
                                          onClick={() => act(() => api.actions.archive(task.id, false), 'Task restored')}>Restore</Button>}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {[
                  [Tag, 'Function', task.function], [Layers, 'Reference', task.reference || '—'],
                  [CalendarDays, 'Target Date', fmtDate(task.target_date), task.overdue],
                  [Repeat, 'Follow-up', `${task.follow_up_label}${task.next_follow_up_date ? ` · next ${fmtDate(task.next_follow_up_date)}` : ''}`],
                ].map(([Icon, l, v, red]) => (
                  <div key={l} className="min-w-0 rounded-lg bg-white border border-slate-200 px-3 py-2">
                    <p className="text-[10px] font-bold text-slate-400 flex items-center gap-1"><Icon className="w-3 h-3" />{l}</p>
                    <p className={`text-sm font-semibold [overflow-wrap:anywhere] ${red ? 'text-rose-600' : 'text-[#0d2a44]'}`}>{v}</p>
                  </div>
                ))}
              </div>

              <section className="rounded-xl border border-slate-200 bg-white p-4">
                <h4 className="text-xs font-extrabold text-[#0d2a44] mb-2">Description</h4>
                <p className="text-sm text-slate-700 whitespace-pre-wrap [overflow-wrap:anywhere]">{task.description}</p>
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-4 grid sm:grid-cols-3 gap-4">
                {[['Accountable', [task.accountable]], ['Responsible', task.responsible], ['Co-Owner', task.coowners]].map(([l, list]) => (
                  <div key={l} className="min-w-0">
                    <p className="text-[11px] font-bold text-slate-400 mb-1">{l}</p>
                    {list.length ? list.map((x) => (
                      <p key={x.id} className="flex items-center gap-2 text-sm text-slate-700 py-0.5 min-w-0"><Avatar name={x.name} /><span className="truncate" title={x.name}>{x.name}</span></p>
                    )) : <p className="text-sm text-slate-300">—</p>}
                  </div>
                ))}
                <p className="sm:col-span-3 text-[11px] text-slate-400 [overflow-wrap:anywhere] border-t border-slate-100 pt-2">
                  Added by {task.added_by.name} on {fmtDateTime(task.created_at)} · last updated {fmtDateTime(task.updated_at)}
                  {task.completed_at && ` · completed ${fmtDateTime(task.completed_at)}`}
                </p>
              </section>

              {(task.subtasks.length > 0 || p.can_add_subtask) && (
                <section className="rounded-xl border border-slate-200 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <h4 className="text-xs font-extrabold text-[#0d2a44]">Sub-Tasks ({task.subtasks.length})</h4>
                    {p.can_add_subtask && <Button size="sm" variant="ghost" icon={ListPlus} onClick={() => onAddSubtask(task)}>Add Sub Task</Button>}
                  </div>
                  {task.subtasks.length === 0 ? <p className="text-sm text-slate-400">No sub-tasks yet.</p> : (
                    <ul className="divide-y divide-slate-100">
                      {task.subtasks.map((s) => (
                        <li key={s.id}>
                          <button onClick={() => onOpenTask(s.id)} className="w-full flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-left hover:bg-slate-50 rounded px-1">
                            <CornerDownRight className="w-4 h-4 text-slate-300" />
                            <span className="font-mono text-xs text-slate-500">{s.task_code}</span>
                            <span className="flex-1 min-w-[8rem] text-sm font-semibold text-slate-700 truncate" title={s.name}>{s.name}</span>
                            <span className="text-xs text-slate-500">{s.accountable}</span>
                            <span className="text-xs text-slate-500">{fmtDate(s.target_date)}</span>
                            <StatusChip code={s.group} label={s.group === 'DELAYED' ? 'Delayed' : s.status_label} />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              )}

              <section className="rounded-xl border border-slate-200 bg-white p-4">
                <h4 className="text-xs font-extrabold text-[#0d2a44] mb-2 flex items-center gap-1.5">
                  <Paperclip className="w-3.5 h-3.5" /> Attachments ({task.attachments.length})
                </h4>
                {task.attachments.length === 0 ? <p className="text-sm text-slate-400">No attachments.</p> : (
                  <ul className="space-y-1.5">
                    {task.attachments.map((a) => (
                      <li key={a.id} className="flex items-center gap-2 text-sm rounded border border-slate-200 px-3 py-1.5 min-w-0">
                        <span className="flex-1 min-w-0 truncate font-semibold text-slate-700" title={a.file_name}>{a.file_name}</span>
                        <span className="text-xs text-slate-400 truncate max-w-[40%]">{fmtSize(a.size_bytes)} · {a.uploaded_by}</span>
                        <button aria-label={`Download ${a.file_name}`} onClick={() => api.actions.downloadAttachment(a.id, a.file_name).catch((e) => toast('error', 'Download failed', e.message))}
                                className="p-1 rounded text-slate-500 hover:text-[#0d2a44] hover:bg-slate-100"><Download className="w-4 h-4" /></button>
                        {p.can_edit && (
                          <button aria-label={`Remove ${a.file_name}`} onClick={() => act(async () => { await api.actions.removeAttachment(a.id); return api.actions.get(task.id); }, 'Attachment removed')}
                                  className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"><Trash2 className="w-4 h-4" /></button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white">
                <div role="tablist" className="flex border-b border-slate-200 px-2 overflow-x-auto [&>*]:shrink-0">
                  {[['COMMENT', 'Comments', MessageSquare, task.comment_count, task.unread?.comment], ['CHAT', 'Chat', MessagesSquare, null, task.unread?.chat], ['ACTIVITY', 'Activity', History, task.activity.length]].map(([k, l, Icon, n, unreadN]) => (
                    <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                            className={`flex items-center gap-1.5 px-4 py-2.5 text-sm font-bold border-b-2 -mb-px ${tab === k ? 'border-[#f26522] text-[#0d2a44]' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>
                      <Icon className="w-4 h-4" />{l}{n != null && <span className="text-[10px] bg-slate-100 rounded-full px-1.5">{n}</span>}
                      {unreadN > 0 && !seen[k] && <span className="text-[10px] font-extrabold text-white bg-[#f26522] rounded-full px-1.5" title={`${unreadN} unread`}>{unreadN} new</span>}
                    </button>
                  ))}
                </div>
                <div className="p-4" role="tabpanel">
                  {tab === 'ACTIVITY' ? (
                    <ol className="relative border-l border-slate-200 ml-2 space-y-3">
                      {task.activity.map((a, i) => (
                        <li key={i} className="ml-4">
                          <span className="absolute -left-1.5 w-3 h-3 rounded-full bg-[#f26522] ring-2 ring-white" />
                          <p className="text-sm text-slate-700 [overflow-wrap:anywhere]"><strong>{a.actor}</strong> · {a.action.replace('_', ' ').toLowerCase()}{a.detail ? ` — ${a.detail}` : ''}</p>
                          <p className="text-[11px] text-slate-400">{fmtDateTime(a.at)}</p>
                        </li>
                      ))}
                    </ol>
                  ) : <Messages key={tab} task={task} channel={tab} canPost={p.can_message} />}
                </div>
              </section>
            </div>
          </>
        )}
      </aside>

      {pending && (
        <div className="fixed inset-0 z-[60] bg-slate-900/40 flex items-center justify-center p-4" role="alertdialog" aria-modal="true" aria-labelledby="st-title">
          <div className="bg-white rounded-xl shadow-2xl p-5 w-full max-w-md">
            <h4 id="st-title" className="font-bold text-[#0d2a44]">{STATUS_ACTION[pending].label}</h4>
            <p className="text-sm text-slate-600 mt-1">Add an optional note — it is saved to the task comments.</p>
            <textarea autoFocus value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000} aria-label="Status note"
                      className="mt-3 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/60" />
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => { setPending(null); setNote(''); }}>Back</Button>
              <Button variant={STATUS_ACTION[pending].variant === 'secondary' ? 'navy' : STATUS_ACTION[pending].variant} loading={busy}
                      onClick={() => act(() => api.actions.setStatus(task.id, pending, note), `Status updated`)}>Confirm</Button>
            </div>
          </div>
        </div>
      )}
    </div>
    </Portal>
  );
}
