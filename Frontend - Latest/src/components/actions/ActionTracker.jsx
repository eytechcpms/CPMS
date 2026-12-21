import React, { useCallback, useEffect, useState } from 'react';
import {
  ListChecks, Plus, Search, RotateCcw, LayoutList, Columns3, Filter, Archive, ChevronDown, ChevronRight, Paperclip,
  MessageSquare, MessagesSquare, CornerDownRight, CheckCircle2, AlertTriangle, XCircle, BarChart3, Clock, ListTodo, Loader2,
} from 'lucide-react';
import { Button } from '../ui';
import { api } from '../../services/api';
import TaskFormModal from './TaskFormModal';
import TaskDetailDrawer from './TaskDetailDrawer';
import { GROUP_STYLE, StatusChip, PriorityChip, Avatar, fmtDate } from './shared';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';

const DEFAULT_FILTERS = { group: '', priority: '', function_code: '', reference_code: '', accountable_id: '', follow_up: '', scope: 'all', due: '' };
// A preset left by another page (Today > To close today) - read once, then cleared.
function takePreset() {
  try {
    const raw = sessionStorage.getItem('cpms.actionPreset');
    if (!raw) return null;
    sessionStorage.removeItem('cpms.actionPreset');
    return JSON.parse(raw);
  } catch { return null; }
}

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

/** Unread task updates, comments and chat messages for the current user. */
export function UnreadBadges({ unread }) {
  if (!unread) return null;
  const { activity = 0, comment = 0, chat = 0 } = unread;
  if (!activity && !comment && !chat) return null;
  const chip = 'inline-flex items-center gap-0.5 rounded-full px-1.5 py-px text-[10px] font-bold text-white shrink-0';
  return (
    <span className="inline-flex items-center gap-1 shrink-0">
      {activity > 0 && <span className={`${chip} bg-[#f26522]`} title={`${activity} unread update${activity === 1 ? '' : 's'}`}>{activity} new</span>}
      {comment > 0 && <span className={`${chip} bg-indigo-600`} title={`${comment} unread comment${comment === 1 ? '' : 's'}`}><MessageSquare className="w-2.5 h-2.5" />{comment}</span>}
      {chat > 0 && <span className={`${chip} bg-emerald-600`} title={`${chat} unread chat message${chat === 1 ? '' : 's'}`}><MessagesSquare className="w-2.5 h-2.5" />{chat}</span>}
    </span>
  );
}

function People({ list }) {
  if (!list.length) return <span className="text-slate-300">—</span>;
  return (
    <div className="flex items-center whitespace-nowrap" title={list.map((x) => x.name).join(', ')}>
      {list.slice(0, 3).map((x, i) => <span key={x.id} className={i ? '-ml-1.5' : ''}><Avatar name={x.name} /></span>)}
      <span className="ml-1.5 text-xs text-slate-600 truncate max-w-[110px]">{list.length === 1 ? list[0].name : `${list.length} people`}</span>
    </div>
  );
}

const COLS = [
  ['task_code', 'Task ID'], ['name', 'Task Name'], ['status', 'Status'], ['priority', 'Priority'], ['function', 'Function'],
  ['reference', 'Reference'], ['accountable', 'Accountable'], ['responsible', 'Responsible'], ['target_date', 'Target Date'],
  ['follow_up', 'Follow-up'], ['next_follow_up_date', 'Follow-up Date'], ['added_by', 'Added By'], ['created_at', 'Created On'],
];
const PRIORITY_RANK = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };
const STATUS_RANK = { TODO: 1, IN_PROGRESS: 2, SUBMITTED: 3, DELAYED: 4, COMPLETED: 5, CANCELLED: 6 };
const FOLLOW_RANK = { DAILY: 1, WEEKLY: 2, BI_WEEKLY: 3, MONTHLY: 4, NONE: 5 };
const TASK_SORT = {
  status: (t) => STATUS_RANK[t.group === 'DELAYED' ? 'DELAYED' : t.status],
  priority: (t) => PRIORITY_RANK[t.priority],
  reference: (t) => t.reference,
  accountable: (t) => t.accountable?.name,
  responsible: (t) => t.responsible?.[0]?.name,
  follow_up: (t) => FOLLOW_RANK[t.follow_up],
  added_by: (t) => t.added_by?.name,
};
const sortBy = (get) => (e) => naturalSort({ data: e.data, field: get, order: e.order });

// Each task column's cell: [td className (string or (task) => string), (task) => content].
const TASK_CELLS = {
  task_code: ['px-3 py-2 font-mono text-xs text-slate-500 whitespace-nowrap', (t) => (
    <>{t.parent_id && <CornerDownRight className="w-3.5 h-3.5 inline mr-1 text-slate-300" />}{t.task_code}</>
  )],
  name: ['px-3 py-2 min-w-[260px] max-w-[340px]', (t) => {
    const closed = t.status === 'COMPLETED' || t.status === 'CANCELLED';
    return (
      <>
        <span className="flex items-center gap-1.5 min-w-0">
          <span title={t.name} className={`truncate font-semibold ${closed ? 'text-slate-500' : 'text-[#0d2a44]'} ${t.status === 'CANCELLED' ? 'line-through' : ''}`}>{t.name}</span>
          <UnreadBadges unread={t.unread} />
        </span>
        <span className="flex gap-2 mt-0.5 text-[11px] text-slate-400">
          {t.attachment_count > 0 && <span className="inline-flex items-center gap-0.5"><Paperclip className="w-3 h-3" />{t.attachment_count}</span>}
          {t.comment_count > 0 && <span className="inline-flex items-center gap-0.5"><MessageSquare className="w-3 h-3" />{t.comment_count}</span>}
          {t.subtask_count > 0 && <span className="inline-flex items-center gap-0.5"><ListTodo className="w-3 h-3" />{t.subtask_count}</span>}
          {t.parent_code && <span>of {t.parent_code}</span>}
        </span>
      </>
    );
  }],
  status: ['px-3 py-2', (t) => <StatusChip code={t.group === 'DELAYED' ? 'DELAYED' : t.status} label={t.group === 'DELAYED' ? 'Delayed' : t.status_label} />],
  priority: ['px-3 py-2', (t) => <PriorityChip code={t.priority} label={t.priority_label} />],
  function: ['px-3 py-2 whitespace-nowrap', (t) => t.function],
  reference: ['px-3 py-2 whitespace-nowrap text-slate-600', (t) => t.reference || '—'],
  accountable: ['px-3 py-2', (t) => <People list={[t.accountable]} />],
  responsible: ['px-3 py-2', (t) => <People list={t.responsible} />],
  target_date: [(t) => `px-3 py-2 whitespace-nowrap font-semibold ${t.overdue ? 'text-rose-600' : 'text-slate-700'}`, (t) => fmtDate(t.target_date)],
  follow_up: ['px-3 py-2 whitespace-nowrap', (t) => t.follow_up_label],
  next_follow_up_date: ['px-3 py-2 whitespace-nowrap text-slate-600', (t) => fmtDate(t.next_follow_up_date)],
  added_by: ['px-3 py-2 whitespace-nowrap', (t) => t.added_by.name],
  created_at: ['px-3 py-2 whitespace-nowrap text-slate-500', (t) => fmtDate(t.created_at)],
};

// The Delayed group is shown at the top, ahead of To do and the rest.
const delayedFirst = (groups) => [...(groups || [])].sort((a, b) => (b.code === 'DELAYED') - (a.code === 'DELAYED'));

function TaskTable({ groups, collapsed, toggle, onOpen }) {
  // One sort shared by every status group, as with the single header before.
  const [sort, setSort] = useState({ field: null, order: null });
  return (
    <div className="overflow-x-auto">
      {groups.map((g) => (
        <TaskGroup key={g.code} g={g} open={!collapsed[g.code]} toggle={toggle} onOpen={onOpen} sort={sort} onSort={setSort} />
      ))}
    </div>
  );
}

// Enter on a focused task row opens it, like a click.
const openRowOnEnter = (e) => { if (e.key === 'Enter' && e.target.tagName === 'TR') e.target.click(); };

/** One status group of the task table, its tasks paged 10 at a time. */
function TaskGroup({ g, open, toggle, onOpen, sort, onSort }) {
  return (
    <div className="border-b border-slate-200">
      <div className="bg-white px-3 py-2">
        <button onClick={() => toggle(g.code)} aria-expanded={open} className="flex items-center gap-2 font-bold text-[#0d2a44]">
          {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          <span className={`w-2.5 h-2.5 rounded-full ${GROUP_STYLE[g.code].bar}`} />
          {g.label}
          <span className="text-xs font-bold bg-slate-100 text-slate-600 rounded-full px-2 py-0.5">{g.count}</span>
        </button>
      </div>
      {open && (
        <div onKeyDown={openRowOnEnter}>
          <DataTable
            value={g.tasks}
            dataKey="id"
            label="tasks"
            tableClassName="min-w-[1500px]"
            emptyMessage={<span className="text-xs text-slate-400">No tasks</span>}
            sortField={sort.field}
            sortOrder={sort.order}
            onSort={(e) => onSort({ field: e.sortField, order: e.sortOrder })}
            rowClassName={() => 'cursor-pointer hover:bg-orange-50/40 border-t border-slate-100 focus:outline-none focus:bg-orange-50'}
            onRowClick={(e) => onOpen(e.data.id)}
            pt={{ bodyRow: { tabIndex: 0 } }}
          >
            {COLS.map(([k, c]) => (
              <Column
                key={k}
                field={k}
                header={c}
                sortable
                sortFunction={TASK_SORT[k] ? sortBy(TASK_SORT[k]) : undefined}
                headerClassName="px-3 py-2.5 font-bold whitespace-nowrap"
                bodyClassName={TASK_CELLS[k][0]}
                body={TASK_CELLS[k][1]}
              />
            ))}
          </DataTable>
        </div>
      )}
    </div>
  );
}

function TaskBoard({ groups, onOpen }) {
  return (
    <div className="flex gap-3 overflow-x-auto p-3">
      {groups.map((g) => (
        <div key={g.code} className="w-72 shrink-0 rounded-xl bg-slate-100/80 border border-slate-200 flex flex-col max-h-[70vh]">
          <div className="px-3 py-2.5 flex items-center gap-2 font-bold text-[#0d2a44] text-sm">
            <span className={`w-2.5 h-2.5 rounded-full ${GROUP_STYLE[g.code].bar}`} />{g.label}
            <span className="ml-auto text-xs bg-white rounded-full px-2 py-0.5">{g.count}</span>
          </div>
          <div className="px-2 pb-2 space-y-2 overflow-y-auto">
            {g.tasks.map((t) => (
              <button key={t.id} onClick={() => onOpen(t.id)} className="w-full text-left rounded-lg bg-white border border-slate-200 p-3 hover:border-[#f26522] shadow-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[11px] text-slate-400 flex items-center gap-1.5">{t.task_code}<UnreadBadges unread={t.unread} /></span>
                  <PriorityChip code={t.priority} label={t.priority_label} />
                </div>
                <p className={`text-sm font-semibold text-[#0d2a44] mt-1 ${t.status === 'CANCELLED' ? 'line-through text-slate-500' : ''}`}>{t.name}</p>
                <p className="text-[11px] text-slate-500 mt-1">{t.function}{t.reference ? ` · ${t.reference}` : ''}</p>
                <div className="flex items-center justify-between mt-2">
                  <People list={[t.accountable]} />
                  <span className={`text-[11px] font-semibold ${t.overdue ? 'text-rose-600' : 'text-slate-500'}`}>{fmtDate(t.target_date)}</span>
                </div>
              </button>
            ))}
            {g.tasks.length === 0 && <p className="text-xs text-slate-400 text-center py-4">No tasks</p>}
          </div>
        </div>
      ))}
    </div>
  );
}

function ReportTable({ title, rows, people }) {
  const th = 'px-3 py-2 font-bold whitespace-nowrap';
  const thR = `${th} text-right`;
  return (
    <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
      <h4 className="px-4 py-2.5 border-b border-slate-100 text-xs font-extrabold text-[#0d2a44]">{title}</h4>
      <div className="overflow-x-auto">
      <DataTable value={rows} dataKey="key">
        <Column field="label" header={people ? 'Person' : 'Function'} sortable headerClassName={`${th} text-left`}
                bodyClassName="px-3 py-2 font-semibold text-slate-700 whitespace-nowrap"
                body={(x) => (people ? <span className="inline-flex items-center gap-2"><Avatar name={x.label} />{x.label}</span> : x.label)} />
        <Column field="total" header="Total" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right" />
        <Column field="open" header="Open" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right" />
        <Column field="delayed" header="Delayed" sortable alignHeader="right" headerClassName={thR}
                bodyClassName={(x) => `px-3 py-2 text-right font-bold ${x.delayed ? 'text-rose-600' : 'text-slate-400'}`} />
        <Column field="completed" header="Completed" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right text-emerald-700" />
        <Column field="cancelled" header="Cancelled" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right text-slate-500" />
        <Column field="completion_pct" header="Completion" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right whitespace-nowrap"
                body={(x) => (x.completion_pct == null ? '—' : (
                  <span className="inline-flex items-center gap-2 justify-end">
                    <span className="w-16 h-1.5 rounded bg-slate-100 overflow-hidden"><span className="block h-full bg-emerald-500" style={{ width: `${x.completion_pct}%` }} /></span>
                    {x.completion_pct}%
                  </span>
                ))} />
        <Column field="on_time_pct" header="On-Time" sortable alignHeader="right" headerClassName={thR} bodyClassName="px-3 py-2 text-right whitespace-nowrap"
                body={(x) => (x.on_time_pct == null ? '—' : `${x.on_time_pct}%`)} />
      </DataTable>
      </div>
    </div>
  );
}

function OverdueTable({ rows, onOpen }) {
  const th = 'px-3 py-2 font-bold whitespace-nowrap';
  return (
    <div className="overflow-x-auto">
    <DataTable value={rows} dataKey="id" label="tasks" sortField="days_overdue" sortOrder={-1}
               rowClassName={() => 'cursor-pointer hover:bg-rose-50/40'} onRowClick={(e) => onOpen(e.data.id)}>
      <Column field="task_code" header="Task ID" sortable headerClassName="px-4 py-2 font-bold whitespace-nowrap" bodyClassName="px-4 py-2 font-mono text-xs text-slate-500 whitespace-nowrap" />
      <Column field="name" header="Task Name" sortable headerClassName={th} bodyClassName="px-3 py-2 font-semibold text-[#0d2a44] whitespace-nowrap" />
      <Column field="accountable" header="Accountable" sortable headerClassName={th} bodyClassName="px-3 py-2 whitespace-nowrap"
              body={(t) => <span className="inline-flex items-center gap-2"><Avatar name={t.accountable} />{t.accountable}</span>} />
      <Column field="target_date" header="Target Date" sortable headerClassName={th} bodyClassName="px-3 py-2 text-rose-600 font-semibold whitespace-nowrap"
              body={(t) => fmtDate(t.target_date)} />
      <Column field="days_overdue" header="Overdue By" sortable headerClassName={th} bodyClassName="px-3 py-2 text-rose-600 font-bold whitespace-nowrap"
              body={(t) => `${t.days_overdue} days`} />
      <Column field="status_label" header="Status" sortable headerClassName={th} bodyClassName="px-3 py-2 text-slate-500 whitespace-nowrap" />
    </DataTable>
    </div>
  );
}

function ActionReport({ onOpen }) {
  const [r, setR] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.actions.report().then(setR).catch((e) => setErr(e.message)); }, []);
  if (err) return <p className="p-6 text-rose-600">{err}</p>;
  if (!r) return <div className="p-10 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-[#f26522]" /></div>;
  const s = r.summary;
  const Table = ReportTable;
  return (
    <div className="p-4 space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
        {[['Total Tasks', s.total, 'text-[#0d2a44]'], ['Open', s.open, 'text-sky-700'], ['Delayed', s.delayed, 'text-rose-600'],
          ['Completed', s.completed, 'text-emerald-600'], ['On-Time Completion', s.on_time_pct == null ? '—' : `${s.on_time_pct}%`, 'text-indigo-700'],
          ['Due in 7 Days', s.due_this_week, 'text-amber-600']].map(([l, v, c]) => (
          <div key={l} className="min-w-0 rounded-xl border border-slate-200 bg-white px-4 py-3">
            <p className="text-[11px] font-bold text-slate-400 truncate" title={l}>{l}</p>
            <p className={`text-2xl font-extrabold truncate ${c}`}>{v}</p>
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <p className="text-xs font-extrabold text-[#0d2a44] mb-2">Status Distribution</p>
        <div className="flex h-4 rounded-full overflow-hidden bg-slate-100">
          {r.by_group.filter((g) => g.count).map((g) => (
            <div key={g.code} title={`${g.label}: ${g.count}`} className={GROUP_STYLE[g.code].bar} style={{ width: `${(g.count / Math.max(1, s.total)) * 100}%` }} />
          ))}
        </div>
        <div className="flex flex-wrap gap-3 mt-2 text-xs text-slate-600">
          {r.by_group.map((g) => <span key={g.code} className="flex items-center gap-1"><span className={`w-2.5 h-2.5 rounded-full ${GROUP_STYLE[g.code].bar}`} />{g.label} {g.count}</span>)}
        </div>
      </div>
      <div className="grid 2xl:grid-cols-2 gap-4">
        <Table title="By Accountable Person" rows={r.by_accountable} people />
        <Table title="By Function" rows={r.by_function} />
      </div>
      <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <h4 className="px-4 py-2.5 border-b border-slate-100 text-xs font-extrabold text-rose-700 flex items-center gap-1.5"><Clock className="w-4 h-4" />Overdue Tasks</h4>
        {r.overdue.length === 0 ? <p className="px-4 py-4 text-sm text-slate-400">Nothing overdue.</p> : <OverdueTable rows={r.overdue} onOpen={onOpen} />}
      </div>
    </div>
  );
}

/** fixedTab ('tasks' | 'report'): shown inside another page (Today and actions > Questions), which draws the
 *  Tasks / Action Taken Report switch itself; this component then hides its own tab row and outer spacing. */
export default function ActionTracker({ openTask, onOpened, fixedTab }) {
  const [lookups, setLookups] = useState(null);
  const [ownTab, setTab] = useState('tasks');
  const tab = fixedTab || ownTab;
  const [view, setView] = useState('table');
  const [search, setSearch] = useState('');
  const [showSubtasks, setShowSubtasks] = useState(true); // sub-tasks are listed under their task by default
  const [archived, setArchived] = useState(false);
  const [preset] = useState(takePreset);
  const [filters, setFilters] = useState(() => ({ ...DEFAULT_FILTERS, ...(preset || {}) }));
  const [showFilters, setShowFilters] = useState(!!preset);
  const [data, setData] = useState({ groups: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState({});
  const [form, setForm] = useState(null); // {mode, task?, parent?}
  const [openId, setOpenId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [reportKey, setReportKey] = useState(0);
  const [drawerVersion, setDrawerVersion] = useState(0);
  const [drawerTab, setDrawerTab] = useState(null);
  const q = useDebounced(search);

  // Opened from the notification bell.
  useEffect(() => {
    if (!openTask) return;
    setOpenId(openTask.id);
    setDrawerTab(openTask.tab);
    setDrawerVersion((v) => v + 1);
    onOpened?.();
  }, [openTask, onOpened]);

  const toast = useCallback((type, title, body) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, type, title, body }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), type === 'error' ? 8000 : 4500);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api.actions.list({ q, ...filters, archived, show_subtasks: showSubtasks }));
    } catch (e) {
      toast('error', 'Could not load tasks', e.message);
    } finally {
      setLoading(false);
    }
  }, [q, filters, archived, showSubtasks, toast]);

  useEffect(() => { api.actions.lookups().then(setLookups).catch((e) => toast('error', 'Could not load settings', e.message)); }, [toast]);
  useEffect(() => { load(); }, [load]);

  const refresh = () => { load(); setReportKey((k) => k + 1); };
  const reset = () => { setSearch(''); setFilters(DEFAULT_FILTERS); setShowSubtasks(true); setArchived(false); setCollapsed({}); };
  const activeFilters = Object.entries(filters).filter(([k, v]) => v && !(k === 'scope' && v === 'all')).length;
  const setF = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const sel = 'rounded-md border border-slate-300 bg-white text-sm px-2.5 py-1.5 focus:outline-none focus:ring-2 focus:ring-[#f26522]/50';
  const refsForFilter = (lookups?.references || []).filter((r) => !filters.function_code || !r.function_code || r.function_code === filters.function_code);

  const onSaved = (task, kind) => {
    setForm(null);
    toast('success', kind === 'updated' ? 'Task updated successfully.' : kind === 'subtask' ? 'Sub task created successfully.' : 'Task created successfully.',
      `${task.task_code} · ${task.name}`);
    refresh();
    if (kind !== 'created') {
      setOpenId(kind === 'subtask' && form?.parent ? form.parent.id : task.id);
      setDrawerVersion((v) => v + 1);
    }
  };

  return (
    <div className={fixedTab ? 'w-full space-y-4' : 'w-full px-3 sm:px-5 py-5 space-y-4'}>
      {lookups?.can_create && (!fixedTab || tab === 'tasks') && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          <Button icon={Plus} onClick={() => setForm({ mode: 'create' })}>Create Task</Button>
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        {!fixedTab && (
          <div role="tablist" className="flex border-b border-slate-200 px-3 overflow-x-auto [&>*]:shrink-0">
            {[['tasks', 'Tasks', LayoutList], ['report', 'Action Taken Report', BarChart3]].map(([k, l, Icon]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                      className={`flex items-center gap-1.5 px-4 py-3 text-sm font-bold border-b-2 -mb-px ${tab === k ? 'border-[#f26522] text-[#0d2a44]' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>
                <Icon className="w-4 h-4" />{l}
              </button>
            ))}
          </div>
        )}

        {tab === 'report' ? <ActionReport key={reportKey} onOpen={setOpenId} /> : (
          <>
            <div className="p-3 border-b border-slate-200 flex flex-wrap items-center gap-2">
              <div className="relative flex-1 min-w-[220px]">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search tasks by Task ID or name…" aria-label="Search tasks"
                       className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-600 px-2 cursor-pointer select-none">
                <input type="checkbox" checked={showSubtasks} onChange={(e) => setShowSubtasks(e.target.checked)} className="accent-[#f26522]" />
                Show Sub-Tasks
              </label>
              <Button variant="ghost" icon={RotateCcw} onClick={reset}>Reset</Button>
              <div className="inline-flex rounded-md border border-slate-300 overflow-hidden" role="group" aria-label="View">
                {[['table', 'Table', LayoutList], ['board', 'Board', Columns3]].map(([k, l, Icon]) => (
                  <button key={k} onClick={() => setView(k)} aria-pressed={view === k}
                          className={`flex items-center gap-1 px-3 py-1.5 text-sm font-semibold ${view === k ? 'bg-[#0d2a44] text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`}>
                    <Icon className="w-4 h-4" />{l}
                  </button>
                ))}
              </div>
              <Button variant={showFilters || activeFilters ? 'navy' : 'secondary'} icon={Filter} onClick={() => setShowFilters((s) => !s)}>
                Filter{activeFilters ? ` (${activeFilters})` : ''}
              </Button>
              <Button variant={archived ? 'navy' : 'secondary'} icon={Archive} onClick={() => setArchived((a) => !a)}>Archived</Button>
            </div>

            {showFilters && (
              <div className="px-3 py-2.5 border-b border-slate-200 bg-slate-50 flex flex-wrap gap-2 items-center">
                <Select aria-label="Scope" value={filters.scope} onChange={setF('scope')} className={sel}>
                  <option value="all">All visible tasks</option><option value="accountable">I am accountable</option>
                  <option value="assigned">Assigned to me</option><option value="created">Created by me</option>
                </Select>
                <Select aria-label="Due" value={filters.due} onChange={setF('due')} className={sel}>
                  <option value="">Any due date</option><option value="today">Due today or overdue (open)</option>
                </Select>
                <Select aria-label="Status" value={filters.group} onChange={setF('group')} className={sel}>
                  <option value="">All statuses</option>{(lookups?.groups || []).map((g) => <option key={g.code} value={g.code}>{g.label}</option>)}
                </Select>
                <Select aria-label="Priority" value={filters.priority} onChange={setF('priority')} className={sel}>
                  <option value="">All priorities</option>{(lookups?.priorities || []).map((p) => <option key={p.code} value={p.code}>{p.label}</option>)}
                </Select>
                <Select aria-label="Function" value={filters.function_code} onChange={(e) => setFilters((f) => ({ ...f, function_code: e.target.value, reference_code: '' }))} className={sel}>
                  <option value="">All functions</option>{(lookups?.functions || []).map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
                </Select>
                <Select aria-label="Reference" value={filters.reference_code} onChange={setF('reference_code')} className={sel}>
                  <option value="">All references</option>{refsForFilter.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </Select>
                <Select aria-label="Accountable" value={filters.accountable_id} onChange={setF('accountable_id')} className={sel}>
                  <option value="">Any accountable</option>{(lookups?.people || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
                <Select aria-label="Follow-up" value={filters.follow_up} onChange={setF('follow_up')} className={sel}>
                  <option value="">Any follow-up</option>{(lookups?.follow_ups || []).map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}
                </Select>
              </div>
            )}

            <div className="px-3 py-2 text-xs text-slate-500 flex items-center gap-2 border-b border-slate-100">
              {loading && <Loader2 className="w-3.5 h-3.5 animate-spin text-[#f26522]" />}
              {data.total} task{data.total === 1 ? '' : 's'}{archived ? ' in archive' : ''}
            </div>

            {!loading && data.total === 0 ? (
              <div className="py-16 text-center">
                <ListChecks className="w-10 h-10 mx-auto text-slate-300" />
                <p className="mt-2 font-bold text-slate-600">{archived ? 'No archived tasks' : 'No tasks match your view'}</p>
                <p className="text-xs text-slate-400">Adjust search or filters{lookups?.can_create && !archived ? ', or create a new task' : ''}.</p>
              </div>
            ) : view === 'table' ? (
              <TaskTable groups={delayedFirst(data.groups)} collapsed={collapsed} onOpen={setOpenId}
                         toggle={(c) => setCollapsed((s) => ({ ...s, [c]: !s[c] }))} />
            ) : <TaskBoard groups={delayedFirst(data.groups)} onOpen={setOpenId} />}
          </>
        )}
      </div>

      {openId && (
        <TaskDetailDrawer
          key={`${openId}-${drawerVersion}`}
          taskId={openId}
          initialTab={drawerTab}
          toast={toast}
          onClose={() => { setOpenId(null); setDrawerTab(null); load(); }}
          onOpenTask={setOpenId}
          onChanged={refresh}
          onEdit={(task) => setForm({ mode: 'edit', task })}
          onAddSubtask={(task) => setForm({ mode: 'create', parent: task })}
        />
      )}
      <TaskFormModal open={!!form} mode={form?.mode} task={form?.task} parent={form?.parent} lookups={lookups}
                     onClose={() => setForm(null)} onSaved={onSaved} />
      <Toasts items={toasts} onDismiss={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
    </div>
  );
}
