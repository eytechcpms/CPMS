import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
  ListChecks, Plus, Search, RotateCcw, LayoutList, Filter, X, Paperclip,
  MessageSquare, MessagesSquare, CornerDownRight, CheckCircle2, AlertTriangle, XCircle, BarChart3, ListTodo, Loader2, FileSpreadsheet,
} from 'lucide-react';
import { Button } from '../ui';
import { exportXlsx } from '../../lib/exportTable';
import { api } from '../../services/api';
import TaskFormModal from './TaskFormModal';
import TaskDetailDrawer from './TaskDetailDrawer';
import { StatusChip, PriorityChip, Avatar, fmtDate } from './shared';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';

const DEFAULT_FILTERS = { group: '', priority: '', function_code: '', reference_code: '', follow_up: '', scope: 'all', due: '', target_date: '' };
const DUE_LABEL = { today: 'Due today or overdue', delayed: 'Delayed', week: 'Due this week' };
const SCOPE_LABEL = { accountable: 'I am accountable', assigned: 'Assigned to me', created: 'Created by me' };
// A preset left by another page (Today cards, Today > To close today) - read once, then cleared.
// React dev mode runs a state initialiser twice, so a just-read preset is remembered for a moment.
let lastPreset = { value: null, at: 0 };
function takePreset() {
  try {
    const raw = sessionStorage.getItem('cpms.actionPreset');
    if (!raw) return Date.now() - lastPreset.at < 2000 ? lastPreset.value : null;
    sessionStorage.removeItem('cpms.actionPreset');
    const p = JSON.parse(raw);
    const value = {};
    if (['today', 'delayed', 'week'].includes(p?.due)) value.due = p.due;
    if (['accountable', 'assigned', 'created'].includes(p?.scope)) value.scope = p.scope;
    lastPreset = { value: Object.keys(value).length ? value : null, at: Date.now() };
    return lastPreset.value;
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
  ['task_code', 'Task ID'], ['name', 'Task Name'], ['accountable', 'Accountable'], ['responsible', 'Receivable'], ['status', 'Status'],
  ['priority', 'Priority'], ['function', 'Function'], ['target_date', 'Target Date'], ['follow_up', 'Follow-up'],
  ['next_follow_up_date', 'Follow-up Date'], ['added_by', 'Added By'],
];
// Plain text of each column for the Excel download (the cells themselves hold avatars and chips).
const names = (list) => (list || []).map((x) => x.name).join(', ');
const EXPORT = {
  task_code: (t) => t.task_code, name: (t) => t.name, accountable: (t) => t.accountable?.name || '', responsible: (t) => names(t.responsible),
  status: (t) => (t.group === 'DELAYED' ? 'Delayed' : t.status_label), priority: (t) => t.priority_label || '', function: (t) => t.function || '',
  target_date: (t) => fmtDate(t.target_date), follow_up: (t) => t.follow_up_label || '', next_follow_up_date: (t) => fmtDate(t.next_follow_up_date),
  added_by: (t) => t.added_by?.name || '',
};
const PRIORITY_RANK = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };
const STATUS_RANK = { TODO: 1, IN_PROGRESS: 2, SUBMITTED: 3, DELAYED: 4, COMPLETED: 5, CANCELLED: 6 };
const FOLLOW_RANK = { DAILY: 1, WEEKLY: 2, BI_WEEKLY: 3, MONTHLY: 4, NONE: 5 };
const TASK_SORT = {
  status: (t) => STATUS_RANK[t.group === 'DELAYED' ? 'DELAYED' : t.status],
  priority: (t) => PRIORITY_RANK[t.priority],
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
  accountable: ['px-3 py-2', (t) => <People list={[t.accountable]} />],
  responsible: ['px-3 py-2', (t) => <People list={t.responsible} />],
  target_date: [(t) => `px-3 py-2 whitespace-nowrap font-semibold ${t.overdue ? 'text-rose-600' : 'text-slate-700'}`, (t) => fmtDate(t.target_date)],
  follow_up: ['px-3 py-2 whitespace-nowrap', (t) => t.follow_up_label],
  next_follow_up_date: ['px-3 py-2 whitespace-nowrap text-slate-600', (t) => fmtDate(t.next_follow_up_date)],
  added_by: ['px-3 py-2 whitespace-nowrap', (t) => t.added_by.name],
};

// The Delayed group is shown at the top, ahead of To do and the rest.
const delayedFirst = (groups) => [...(groups || [])].sort((a, b) => (b.code === 'DELAYED') - (a.code === 'DELAYED'));

function TaskTable({ groups, onOpen, onTick }) {
  // One table for every status (the Status column and the Status drop-down above say which is which)
  const [sort, setSort] = useState({ field: null, order: null });
  const tasks = groups.flatMap((g) => g.tasks || []);
  return (
    <div className="overflow-x-auto" onKeyDown={openRowOnEnter}>
      <DataTable
        value={tasks}
        dataKey="id"
        label="tasks"
        noExport
        alwaysPaginate
        onSelectedChange={onTick}
        tableClassName="min-w-[1400px]"
        emptyMessage={<span className="text-xs text-slate-400">No tasks</span>}
        sortField={sort.field}
        sortOrder={sort.order}
        onSort={(e) => setSort({ field: e.sortField, order: e.sortOrder })}
        rowClassName={() => 'cursor-pointer hover:bg-orange-50/40 border-t border-slate-100 focus:outline-none focus:bg-orange-50'}
        onRowClick={(e) => onOpen(e.data.id)}
        pt={{ bodyRow: { tabIndex: 0 } }}
      >
        {COLS.map(([k, c]) => (
          <Column key={k} field={k} header={c} sortable exportValue={EXPORT[k]}
                  sortFunction={TASK_SORT[k] ? sortBy(TASK_SORT[k]) : undefined}
                  headerClassName="px-3 py-2.5 font-bold whitespace-nowrap"
                  bodyClassName={TASK_CELLS[k][0]} body={TASK_CELLS[k][1]} />
        ))}
      </DataTable>
    </div>
  );
}

// Enter on a focused task row opens it, like a click.
const openRowOnEnter = (e) => { if (e.key === 'Enter' && e.target.tagName === 'TR') e.target.click(); };

function ActionReport() {
  const [r, setR] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.actions.report().then(setR).catch((e) => setErr(e.message)); }, []);
  if (err) return <p className="p-6 text-rose-600">{err}</p>;
  if (!r) return <div className="p-10 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-[#f26522]" /></div>;
  const s = r.summary;
  return (
    <div className="p-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
        <div className="min-w-0 rounded-xl border border-slate-200 bg-white px-4 py-3">
          <p className="text-[11px] font-bold text-slate-400 truncate" title="Pending Tasks">Pending Tasks</p>
          <p className="text-2xl font-extrabold text-sky-700">
            {s.open}
            {s.delayed > 0 && <span className="ml-1.5 text-sm font-bold text-rose-600">({s.delayed} tasks delayed)</span>}
          </p>
        </div>
        <div className="min-w-0 rounded-xl border border-slate-200 bg-white px-4 py-3">
          <p className="text-[11px] font-bold text-slate-400 truncate" title="Completed">Completed</p>
          <p className="text-2xl font-extrabold text-emerald-600">{s.completed}</p>
        </div>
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
  const [search, setSearch] = useState('');
  const [showSubtasks, setShowSubtasks] = useState(true); // sub-tasks are listed under their task by default
  const [preset] = useState(takePreset);
  // Always opens from the default state; only a preset from the Today page changes it.
  const [filters, setFilters] = useState(() => ({ ...DEFAULT_FILTERS, ...(preset || {}) }));
  const [showFilters, setShowFilters] = useState(!!preset);
  const location = useLocation();
  const firstNav = useRef(true);
  const [data, setData] = useState({ groups: [], total: 0 });
  const [ticked, setTicked] = useState([]);   // task rows ticked for Excel
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null); // {mode, task?, parent?}
  const [openId, setOpenId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [reportKey, setReportKey] = useState(0);
  const [drawerVersion, setDrawerVersion] = useState(0);
  const [drawerTab, setDrawerTab] = useState(null);
  const q = useDebounced(search);

  // The Today page sent us here while this page was already open: apply its preset too.
  useEffect(() => {
    if (firstNav.current) { firstNav.current = false; return; }
    const p = takePreset();
    if (p) { setFilters({ ...DEFAULT_FILTERS, ...p }); setSearch(''); setShowFilters(true); }
  }, [location.key]);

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
      setData(await api.actions.list({ q, ...filters, show_subtasks: showSubtasks }));
    } catch (e) {
      toast('error', 'Could not load tasks', e.message);
    } finally {
      setLoading(false);
    }
  }, [q, filters, showSubtasks, toast]);

  useEffect(() => { api.actions.lookups().then(setLookups).catch((e) => toast('error', 'Could not load settings', e.message)); }, [toast]);
  useEffect(() => { load(); }, [load]);

  const refresh = () => { load(); setReportKey((k) => k + 1); };
  const reset = () => { setSearch(''); setFilters(DEFAULT_FILTERS); setShowSubtasks(true); };
  const activeFilters = Object.entries(filters).filter(([k, v]) => v && !(k === 'scope' && v === 'all')).length;
  const clearFilter = (...keys) => setFilters((f) => ({ ...f, ...Object.fromEntries(keys.map((k) => [k, DEFAULT_FILTERS[k]])) }));
  const chips = [
    filters.due && ['due', `Showing: ${DUE_LABEL[filters.due]}`, ['due']],
    filters.scope !== 'all' && ['scope', SCOPE_LABEL[filters.scope], ['scope']],
    filters.target_date && ['target_date', `Target date: ${fmtDate(filters.target_date)}`, ['target_date']],
  ].filter(Boolean);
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
      {lookups?.can_create && (!fixedTab || tab === 'tasks' || tab === 'combined') && (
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

        {(tab === 'report' || tab === 'combined') && <ActionReport key={reportKey} />}
        {tab === 'report' ? null : (
          <>
            {tab === 'combined' && <h3 className="px-4 pt-4 text-sm font-extrabold text-[#0d2a44]">Tasks and Sub-Tasks</h3>}
            <div className="p-3 border-b border-slate-200 flex flex-wrap items-center gap-2">
              <div className="relative flex-[1_1_280px] min-w-[200px]">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search tasks by Task ID or name…" aria-label="Search tasks"
                       className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
              </div>
              {/* Excel sits right after the search box, not above the table */}
              {(data?.groups || []).some((g) => (g.tasks || []).length > 0) && (
                <span className="tbl-export" style={{ margin: 0, padding: 0 }}>
                  <button type="button" disabled={!ticked.length} title={ticked.length ? `Download ${ticked.length} ticked tasks` : 'Tick the rows to download'} aria-label="Download tasks as Excel"
                    onClick={() => exportXlsx('action_tracker_tasks', COLS.map(([, h]) => h),
                      ticked.map((t) => COLS.map(([k]) => EXPORT[k](t))), 'tasks')}>
                    <FileSpreadsheet className="w-4 h-4" aria-hidden /> Excel{ticked.length ? ` (${ticked.length})` : ''}
                  </button>
                </span>
              )}
              <label className="flex items-center gap-2 text-sm text-slate-600 px-2 cursor-pointer select-none">
                <input type="checkbox" checked={showSubtasks} onChange={(e) => setShowSubtasks(e.target.checked)} className="accent-[#f26522]" />
                Show Sub-Tasks
              </label>
              <Select aria-label="Status" title="Choose the status of the tasks to show" value={filters.group} onChange={setF('group')} className={sel}>
                <option value="">All statuses</option>{(lookups?.groups || []).map((g) => <option key={g.code} value={g.code}>{g.label}</option>)}
              </Select>
              <Button variant="ghost" icon={RotateCcw} onClick={reset}>Reset</Button>
              <Button variant={showFilters || activeFilters ? 'navy' : 'secondary'} icon={Filter} onClick={() => setShowFilters((s) => !s)}>
                Filter{activeFilters ? ` (${activeFilters})` : ''}
              </Button>
            </div>

            {showFilters && (
              <div className="px-3 py-2.5 border-b border-slate-200 bg-slate-50 flex flex-wrap gap-2 items-center">
                <Select aria-label="Scope" value={filters.scope} onChange={setF('scope')} className={sel}>
                  <option value="all">Visible Tasks</option><option value="accountable">I am accountable</option>
                  <option value="assigned">Assigned to me</option><option value="created">Created by me</option>
                </Select>
                <input type="date" aria-label="Target date" title="Show tasks with this target date" value={filters.target_date} onChange={setF('target_date')} className={sel} />
                <Select aria-label="Priority" value={filters.priority} onChange={setF('priority')} className={sel}>
                  <option value="">All priorities</option>{(lookups?.priorities || []).map((p) => <option key={p.code} value={p.code}>{p.label}</option>)}
                </Select>
                <Select aria-label="Function" value={filters.function_code} onChange={(e) => setFilters((f) => ({ ...f, function_code: e.target.value, reference_code: '' }))} className={sel}>
                  <option value="">All functions</option>{(lookups?.functions || []).map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
                </Select>
                <Select aria-label="Reference" value={filters.reference_code} onChange={setF('reference_code')} className={sel}>
                  <option value="">All references</option>{refsForFilter.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </Select>
                <Select aria-label="Follow-up" value={filters.follow_up} onChange={setF('follow_up')} className={sel}>
                  <option value="">Any follow-up</option>{(lookups?.follow_ups || []).map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}
                </Select>
              </div>
            )}

            <div className="px-3 py-2 text-xs text-slate-500 flex items-center gap-2 border-b border-slate-100">
              {loading && <Loader2 className="w-3.5 h-3.5 animate-spin text-[#f26522]" />}
              {data.total} task{data.total === 1 ? '' : 's'}
              {chips.map(([k, label, keys]) => (
                <span key={k} className="inline-flex items-center gap-1 rounded-full bg-[#0d2a44] text-white pl-2.5 pr-1.5 py-0.5 text-[11px] font-semibold">
                  {label}
                  <button type="button" onClick={() => clearFilter(...keys)} aria-label={`Clear filter: ${label}`} className="rounded-full hover:bg-white/20 p-0.5"><X className="w-3 h-3" /></button>
                </span>
              ))}
            </div>

            {!loading && data.total === 0 ? (
              <div className="py-16 text-center">
                <ListChecks className="w-10 h-10 mx-auto text-slate-300" />
                <p className="mt-2 font-bold text-slate-600">No tasks match your view</p>
                <p className="text-xs text-slate-400">Adjust search or filters{lookups?.can_create ? ', or create a new task' : ''}.</p>
              </div>
            ) : (
              <TaskTable groups={delayedFirst(data.groups)} onOpen={setOpenId} onTick={setTicked} />
            )}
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
