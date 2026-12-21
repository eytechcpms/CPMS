import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Users, UserPlus, UploadCloud, Download, FileSpreadsheet, Search, Eye, Pencil, Power, Trash2, ChevronUp,
  ChevronDown, ChevronLeft, ChevronRight, UserCheck, UserX, Link2Off, RotateCcw, CheckCircle2, AlertTriangle, XCircle, BadgeCheck,
} from 'lucide-react';
import { Button, Modal } from '../ui';
import { api } from '../../services/api';
import EmployeeFormDrawer from './EmployeeFormDrawer';
import EmployeeImportModal from './EmployeeImportModal';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';
import StatCard from '../ui/StatCard';
import { desigCode } from '../../lib/designation';

const DESIG_COLORS = {
  EH: 'bg-violet-100 text-violet-700', CPM: 'bg-indigo-100 text-indigo-700',
  CI: 'bg-sky-100 text-sky-700', DI: 'bg-emerald-100 text-emerald-700', SDI: 'bg-teal-100 text-teal-700',
  TECHNICIAN: 'bg-slate-200 text-slate-700', HR: 'bg-pink-100 text-pink-700', MIS: 'bg-cyan-100 text-cyan-700',
};

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function Toasts({ items, onDismiss }) {
  const style = { success: 'border-emerald-300 bg-emerald-50 text-emerald-800', warning: 'border-amber-300 bg-amber-50 text-amber-800', error: 'border-rose-300 bg-rose-50 text-rose-800' };
  const Icon = { success: CheckCircle2, warning: AlertTriangle, error: XCircle };
  return (
    <div className="fixed bottom-5 right-5 z-[60] space-y-2 w-[360px] max-w-[calc(100vw-2.5rem)]">
      {items.map((t) => {
        const I = Icon[t.type];
        return (
          <div key={t.id} className={`flex items-start gap-2 rounded-lg border shadow-lg px-3 py-2.5 text-sm ${style[t.type]}`}>
            <I className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1"><p className="font-bold">{t.title}</p>{t.body && <p className="text-xs mt-0.5 whitespace-pre-line">{t.body}</p>}</div>
            <button onClick={() => onDismiss(t.id)} className="text-xs opacity-60 hover:opacity-100">✕</button>
          </div>
        );
      })}
    </div>
  );
}

const areaText = (a) => [a.circle && `Circle ${a.circle}`, a.division && `Division ${a.division}`, a.subdivision && `Sub-division ${a.subdivision}`].filter(Boolean).join(' › ') || `Whole project ${a.project}`;

/** The areas a person owns: the first three, and the rest named on a click ("+2 more" alone told nothing). */
function AreaLines({ areas }) {
  const [all, setAll] = useState(false);
  const shown = all ? areas : areas.slice(0, 3);
  const rest = areas.length - 3;
  return (
    <>
      {shown.map((a, i) => <span key={i} className="block text-[11px] text-slate-600">{areaText(a)}</span>)}
      {rest > 0 && (
        <button type="button" onClick={() => setAll((v) => !v)} aria-expanded={all}
                title={areas.slice(3).map(areaText).join('\n')}
                className="block text-[11px] font-semibold text-[#f26522] hover:underline">
          {all ? 'Show less' : `+${rest} more: ${areas.slice(3, 5).map(areaText).join('; ')}${rest > 2 ? '…' : ''}`}
        </button>
      )}
    </>
  );
}

export default function EmployeeMaster({ currentUser }) {
  const perms = currentUser?.permissions || [];
  const canManage = perms.includes('employee:manage');
  const canImport = perms.includes('employee:import');

  const [lookups, setLookups] = useState(null);
  const [data, setData] = useState({ items: [], total: 0, summary: null });
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [search, setSearch] = useState('');
  const [filters, setFilters] = useState({ designation: '', status: 'all', department: '', project: '' });
  const [sort, setSort] = useState({ by: 'employee_code', dir: 'asc' });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [drawer, setDrawer] = useState({ open: false, mode: 'create', employee: null });
  const [importOpen, setImportOpen] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [toasts, setToasts] = useState([]);
  const q = useDebounced(search);

  const toast = useCallback((type, title, body) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, type, title, body }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), type === 'error' ? 9000 : 5500);
  }, []);

  const loadLookups = useCallback(() => api.employees.lookups().then(setLookups).catch((e) => toast('error', 'Could not load master data', e.message)), [toast]);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      setData(await api.employees.list({
        q, ...filters, page, page_size: pageSize, sort_by: sort.by, sort_dir: sort.dir,
      }));
    } catch (e) {
      setLoadError(e.message);
    } finally {
      setLoading(false);
    }
  }, [q, filters, page, pageSize, sort]);

  useEffect(() => { loadLookups(); }, [loadLookups]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setPage(1); }, [q, filters, pageSize]);

  const refresh = () => { load(); loadLookups(); };
  const s = data.summary;
  const pages = Math.max(1, Math.ceil(data.total / pageSize));
  const desigName = useMemo(() => Object.fromEntries((lookups?.designations || []).map((d) => [d.code, d.name])), [lookups]);

  const setFilter = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const filtersActive = search || filters.designation || filters.department || filters.project || filters.status !== 'all';

  const onSaved = (saved, verb) => {
    setDrawer({ open: false, mode: 'create', employee: null });
    const warns = (saved.warnings || []).map((w) => `• ${w.message}`).join('\n');
    toast(warns ? 'warning' : 'success', `${saved.full_name} (${saved.employee_code}) ${verb}`, warns || undefined);
    refresh();
  };

  const runConfirm = async () => {
    const { kind, emp } = confirm;
    setConfirm((c) => ({ ...c, busy: true }));
    try {
      if (kind === 'delete') {
        await api.employees.remove(emp.id);
        toast('success', `${emp.full_name} deleted permanently`);
      } else {
        await api.employees.setStatus(emp.id, kind === 'activate');
        toast('success', `${emp.full_name} ${kind === 'activate' ? 'activated' : 'deactivated'}`);
      }
      setConfirm(null);
      refresh();
    } catch (e) {
      setConfirm(null);
      toast('error', 'Action blocked', e.message);
    }
  };

  // Fixed widths: a native <Select> otherwise grows to its longest option and breaks the filter row.
  const selectCls = 'w-full sm:w-44 2xl:w-52 truncate rounded-md border border-slate-300 bg-white text-sm pl-3 pr-8 py-2 focus:outline-none focus:ring-2 focus:ring-[#f26522]/50';

  return (
    <div className="w-full px-3 sm:px-5 py-5 space-y-5">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="secondary" icon={FileSpreadsheet} onClick={() => api.employees.downloadTemplate().catch((e) => toast('error', 'Download failed', e.message))}>Template</Button>
        <Button variant="secondary" icon={Download} onClick={() => api.employees.exportExcel(filters.status).catch((e) => toast('error', 'Export failed', e.message))}>Export</Button>
        {canImport && <Button variant="navy" icon={UploadCloud} onClick={() => setImportOpen(true)}>Bulk Import</Button>}
        {canManage && <Button icon={UserPlus} onClick={() => setDrawer({ open: true, mode: 'create', employee: null })}>Add Employee</Button>}
      </div>

      {/* KPI tiles */}
      <div className="stat-grid">
        <StatCard label="Total Employees" value={s?.total ?? '—'} icon={Users} active={filters.status === 'all'}
                  onClick={() => setFilters((f) => ({ ...f, status: 'all' }))} sub="Everyone in the master" />
        <StatCard label="Active" value={s?.active ?? '—'} icon={UserCheck} tone="good" active={filters.status === 'active'}
                  pct={s?.total ? `${Math.round((s.active * 100) / s.total)}%` : null}
                  onClick={() => setFilters((f) => ({ ...f, status: 'active' }))} sub="Can sign in" />
        <StatCard label="Inactive" value={s?.inactive ?? '—'} icon={UserX} tone="bad" active={filters.status === 'inactive'}
                  pct={s?.total ? `${Math.round((s.inactive * 100) / s.total)}%` : null}
                  onClick={() => setFilters((f) => ({ ...f, status: 'inactive' }))} sub="Left or switched off" />
        <StatCard label="Unlinked Reporting Lines" value={s?.unlinked_managers ?? '—'} icon={Link2Off} tone={s?.unlinked_managers ? 'warn' : 'good'}
                  sub="Manager code not in the master" />
      </div>

      {s?.by_designation && <DesignationPanel counts={s.by_designation} names={desigName} selected={filters.designation}
        onPick={(code) => setFilters((f) => ({ ...f, designation: f.designation === code ? '' : code }))} />}

      {/* Table card */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="p-3 border-b border-slate-200 flex flex-col xl:flex-row gap-2 xl:items-center">
          <div className="relative flex-1 min-w-0 xl:min-w-[200px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search code, name, email, mobile or manager…"
              className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
          </div>
          <div className="flex flex-wrap xl:flex-nowrap items-center gap-2 xl:shrink-0">
            <Select value={filters.designation} onChange={setFilter('designation')} className={selectCls}>
              <option value="">All designations</option>
              {(lookups?.designations || []).map((d) => <option key={d.code} value={d.code}>{d.name} ({desigCode(d.code)})</option>)}
            </Select>
            <Select value={filters.department} onChange={setFilter('department')} className={selectCls}>
              <option value="">All departments</option>
              {(lookups?.distinct?.department || []).map((d) => <option key={d} value={d}>{d}</option>)}
            </Select>
            <Select value={filters.project} onChange={setFilter('project')} className={selectCls}>
              <option value="">All projects</option>
              {(lookups?.distinct?.project || []).map((d) => <option key={d} value={d}>{d}</option>)}
            </Select>
            <div className="inline-flex shrink-0 rounded-md border border-slate-300 overflow-hidden text-sm">
              {['all', 'active', 'inactive'].map((st) => (
                <button key={st} onClick={() => setFilters((f) => ({ ...f, status: st }))}
                  className={`px-3 py-2 capitalize font-semibold ${filters.status === st ? 'bg-[#0d2a44] text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`}>{st}</button>
              ))}
            </div>
            {filtersActive && (
              <Button variant="ghost" icon={RotateCcw} onClick={() => { setSearch(''); setFilters({ designation: '', status: 'all', department: '', project: '' }); }}>Reset</Button>
            )}
          </div>
        </div>

        {/* Sorting and paging run on the server (sort_by / page), so the whole list is sorted, not just this page. */}
        <DataTable value={data.items} dataKey="id" pageSize={0} lazy className="text-sm" tableClassName="min-w-[1100px]"
                   sortField={sort.by} sortOrder={sort.dir === 'desc' ? -1 : 1}
                   onSort={(ev) => setSort(ev.sortOrder ? { by: ev.sortField, dir: ev.sortOrder === -1 ? 'desc' : 'asc' } : { by: 'employee_code', dir: 'asc' })}
                   rowClassName={(e) => `hover:bg-orange-50/30 ${!e.is_active ? 'bg-slate-50/70 text-slate-500' : ''} ${loading ? 'opacity-60' : ''}`}
                   emptyMessage={loading
                     ? <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <div key={i} className="h-6 rounded bg-slate-100 animate-pulse" />)}</div>
                     : loadError
                       ? <div className="py-6 text-center text-rose-600">{loadError}</div>
                       : <div className="py-10 text-center">
                           <Users className="w-10 h-10 mx-auto text-slate-300" />
                           <p className="mt-2 font-bold text-slate-600">No employees match your filters</p>
                           <p className="text-xs text-slate-400">Adjust the filters, add an employee, or bulk import the template.</p>
                         </div>}>
          <Column header="Employee" sortable sortField="full_name" headerClassName="px-3" bodyClassName="px-3 py-2.5" body={(e) => (
                    <button onClick={() => setDrawer({ open: true, mode: 'view', employee: e })} className="flex items-center gap-2.5 text-left group">
                      <span className={`w-8 h-8 rounded-full flex items-center justify-center text-[11px] font-extrabold shrink-0 ${e.is_active ? 'bg-[#0d2a44] text-white' : 'bg-slate-300 text-white'}`}>
                        {e.full_name.split(' ').map((p) => p[0]).join('').slice(0, 2).toUpperCase()}
                      </span>
                      <span className="min-w-0">
                        <span className="block font-bold text-[#0d2a44] group-hover:text-[#f26522] truncate">{e.prefix ? `${e.prefix} ` : ''}{e.full_name}</span>
                        <span className="block text-[11px] text-slate-500 truncate"><span className="font-mono">{e.employee_code}</span> · {e.work_email}</span>
                      </span>
                    </button>
          )} />
          <Column header="Designation" sortable sortField="designation" headerClassName="px-3" bodyClassName="px-3 py-2.5" body={(e) => (
            <>
                    {e.designation_code ? (
                      <span className={`inline-block text-[11px] font-bold px-2 py-0.5 rounded ${DESIG_COLORS[e.designation_code] || 'bg-slate-100 text-slate-600'}`} title={desigName[e.designation_code]}>
                        {desigCode(e.designation_code)}
                      </span>
                    ) : <span className="text-slate-300">—</span>}
                    <span className="block text-[11px] text-slate-500 mt-0.5">{e.designation || ''}{e.grade ? ` · ${e.grade}` : ''}</span>
            </>
          )} />
          <Column header="Department" sortable sortField="department" headerClassName="px-3" bodyClassName="px-3 py-2.5"
                  body={(e) => <><span className="block">{e.department || '—'}</span><span className="block text-[11px] text-slate-500">{e.sub_department || ''}</span></>} />
          <Column header="Project / Location" sortable sortField="project" headerClassName="px-3" bodyClassName="px-3 py-2.5" body={(e) => (
            <>
                    <span className="block">{e.project || '—'}</span>
                    {(e.areas || []).length > 0
                      ? <AreaLines areas={e.areas} />
                      : (['CI', 'DI', 'SDI'].includes(e.designation_code)
                        ? <span className="block text-[11px] font-semibold text-amber-700">No area assigned (Location Master)</span>
                        : <span className="block text-[11px] text-slate-500">{[e.location, e.region].filter(Boolean).join(' · ')}</span>)}
            </>
          )} />
          <Column header="Reporting Manager" sortable sortField="reporting_manager" headerClassName="px-3" bodyClassName="px-3 py-2.5" body={(e) => (
                    e.reporting_manager_code ? (
                      <>
                        <span className="block">{e.reporting_manager || '—'}</span>
                        <span className={`text-[11px] inline-flex items-center gap-1 ${e.reporting_manager_linked ? 'text-slate-500' : 'text-amber-600'}`} title={e.reporting_manager_linked ? 'Linked to master record' : 'Manager code not found in Employee Master'}>
                          {!e.reporting_manager_linked && <Link2Off className="w-3 h-3" />}<span className="font-mono">{e.reporting_manager_code}</span>
                        </span>
                      </>
                    ) : <span className="text-[11px] text-slate-400">Top of hierarchy</span>
          )} />
          {/* Roles: the server has no sort for this (a list per person), so it is the one column that does not sort. */}
          <Column header="Roles" headerClassName="px-3" bodyClassName="px-3 py-2.5" body={(e) => (
                    <div className="flex flex-wrap gap-1">
                      {e.roles.map((r) => (
                        <span key={r} className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${r === 'ADMIN' ? 'bg-[#f26522] text-white' : r === 'USER' ? 'bg-slate-100 text-slate-600' : 'bg-[#0d2a44] text-white'}`}>{r.replace('_', ' ')}</span>
                      ))}
                    </div>
          )} />
          <Column header="Status" sortable sortField="status" headerClassName="px-3 whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap" style={{ minWidth: 130 }} body={(e) => (
                    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-[11px] font-bold px-2.5 py-1 rounded-full ${e.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                      <span className={`w-1.5 h-1.5 rounded-full ${e.is_active ? 'bg-emerald-500' : 'bg-rose-500'}`} />{e.status}
                    </span>
          )} />
          <Column header="Updated" sortable sortField="updated_at" headerClassName="px-3" bodyClassName="px-3 py-2.5 text-[11px] text-slate-500 whitespace-nowrap" body={(e) => (
            <>
                    {e.updated_at ? new Date(e.updated_at).toLocaleDateString() : '—'}
                    <span className="block">{e.last_modified_by || ''}</span>
            </>
          )} />
          <Column header="Actions" alignHeader="right" headerClassName="px-3 text-right" bodyClassName="px-3 py-2.5" body={(e) => (
                    <div className="flex justify-end gap-1">
                      <button title="View" onClick={() => setDrawer({ open: true, mode: 'view', employee: e })} className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100 hover:text-[#0d2a44]"><Eye className="w-4 h-4" /></button>
                      {canManage && <>
                        <button title="Edit" onClick={() => setDrawer({ open: true, mode: 'edit', employee: e })} className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100 hover:text-[#f26522]"><Pencil className="w-4 h-4" /></button>
                        <button title={e.is_active ? 'Deactivate' : 'Activate'} onClick={() => setConfirm({ kind: e.is_active ? 'deactivate' : 'activate', emp: e })}
                          className={`p-1.5 rounded-md hover:bg-slate-100 ${e.is_active ? 'text-slate-500 hover:text-amber-600' : 'text-emerald-600'}`}><Power className="w-4 h-4" /></button>
                        <button title="Delete" onClick={() => setConfirm({ kind: 'delete', emp: e })} className="p-1.5 rounded-md text-slate-500 hover:bg-rose-50 hover:text-rose-600"><Trash2 className="w-4 h-4" /></button>
                      </>}
                    </div>
          )} />
        </DataTable>

        <div className="px-4 py-2.5 border-t border-slate-200 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-slate-600">
          <span>
            {data.total ? `Showing ${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, data.total)} of ${data.total}` : 'No records'}
          </span>
          <div className="flex flex-wrap items-center justify-center gap-2">
            <span>Rows per Page</span>
            <Select value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))} className="rounded border border-slate-300 px-2 py-1">
              {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}
            </Select>
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="p-1.5 rounded border border-slate-300 disabled:opacity-40 hover:bg-slate-50"><ChevronLeft className="w-4 h-4" /></button>
            <span className="font-semibold">Page {page} / {pages}</span>
            <button disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="p-1.5 rounded border border-slate-300 disabled:opacity-40 hover:bg-slate-50"><ChevronRight className="w-4 h-4" /></button>
          </div>
        </div>
      </div>

      <EmployeeFormDrawer
        open={drawer.open}
        mode={drawer.mode}
        employee={drawer.employee}
        lookups={lookups}
        canManage={canManage}
        onClose={() => setDrawer({ open: false, mode: 'create', employee: null })}
        onEdit={() => setDrawer((d) => ({ ...d, mode: 'edit' }))}
        onSaved={onSaved}
      />

      <EmployeeImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onImported={(res) => {
          toast(res.error_rows ? 'warning' : 'success', 'Import completed',
            `${res.created} created · ${res.updated} updated${res.error_rows ? ` · ${res.error_rows} rows skipped` : ''}`);
          refresh();
        }}
      />

      <Modal
        isOpen={!!confirm}
        onClose={() => !confirm?.busy && setConfirm(null)}
        title={confirm?.kind === 'delete' ? 'Delete employee permanently?' : confirm?.kind === 'activate' ? 'Activate employee?' : 'Deactivate employee?'}
        subtitle={confirm ? `${confirm.emp.full_name} · ${confirm.emp.employee_code}` : ''}
        icon={confirm?.kind === 'delete' ? Trash2 : Power}
        maxWidth="max-w-md"
        footer={<>
          <Button variant="secondary" onClick={() => setConfirm(null)} disabled={confirm?.busy}>Cancel</Button>
          <Button variant={confirm?.kind === 'delete' ? 'danger' : confirm?.kind === 'activate' ? 'navy' : 'primary'} loading={confirm?.busy} onClick={runConfirm}>
            {confirm?.kind === 'delete' ? 'Delete' : confirm?.kind === 'activate' ? 'Activate' : 'Deactivate'}
          </Button>
        </>}
      >
        <p className="text-sm text-slate-600">
          {confirm?.kind === 'delete'
            ? 'This permanently removes the employee and their role assignments. Employees with KPI targets, work orders, circles or reportees cannot be deleted — deactivate them instead.'
            : confirm?.kind === 'activate'
              ? 'The employee will be able to sign in again and will appear in dashboards and hierarchies.'
              : 'The employee will no longer be able to sign in and will be hidden from dashboards. Employees with active direct reports must have them reassigned first.'}
        </p>
      </Modal>

      <Toasts items={toasts} onDismiss={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
    </div>
  );
}

// Colour of each designation in the "Active by Designation" panel (the dot and the share bar).
const DESIG_HEX = { EH: '#7c3aed', CPM: '#4f46e5', CI: '#0284c7', DI: '#059669', SDI: '#0d9488', TECHNICIAN: '#64748b', HR: '#db2777', MIS: '#0891b2', NONE: '#94a3b8' };

/** Active people per designation: a card per designation with its count and its share of everyone active; click to filter. */
function DesignationPanel({ counts, names = {}, selected, onPick }) {
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  const total = rows.reduce((s, [, n]) => s + n, 0) || 1;
  const max = rows[0]?.[1] || 1;
  return (
    <section className="desig-card" aria-label="Active by Designation">
      <div className="desig-head">
        <h3><span className="ic"><BadgeCheck aria-hidden="true" /></span>Active by Designation <small>{total.toLocaleString('en-IN')} people</small></h3>
        {selected && <button type="button" className="desig-clear" onClick={() => onPick(selected)}>Clear Filter</button>}
      </div>
      <div className="desig-grid">
        {rows.map(([code, n]) => {
          const label = code === 'NONE' ? 'No Designation' : desigCode(code);
          return (
            <button key={code} type="button" className="desig-item" aria-pressed={selected === code} onClick={() => onPick(code)}
                    style={{ '--c': DESIG_HEX[code] || '#0051ac' }} title={names[code] ? `${names[code]} · ${n}` : `${label} · ${n}`}>
              <span className="desig-top">
                <span className="desig-name"><i aria-hidden="true" /><span>{label}</span></span>
                <span className="desig-n">{n.toLocaleString('en-IN')}</span>
              </span>
              <span className="desig-bar" aria-hidden="true"><b style={{ width: `${Math.max(4, (n * 100) / max)}%` }} /></span>
              <span className="desig-pct">{Math.round((n * 100) / total)}% of active{names[code] ? ` · ${names[code]}` : ''}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}