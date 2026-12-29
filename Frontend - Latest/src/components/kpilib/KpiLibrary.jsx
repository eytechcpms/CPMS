import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  BookOpen, Plus, Search, RotateCcw, Download, FileSpreadsheet, UploadCloud, Inbox, Lock, Unlock, ChevronLeft, ChevronRight,
  RefreshCw, Layers, AlertTriangle, CheckCircle2, FileWarning, Calculator, Pencil, Trash2,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, StatusChip, inputCls, useToasts, errMap, fmtDate, fmtDateTime } from './common';
import KpiDetail from './KpiDetail';
import AddKpiModal from './AddKpiModal';
import { useSort, SortableTable } from '../ui/sortable';
import { DataTable, Column } from '../ui/DataTable';
import Select from '../ui/Select';

function useDebounced(v, ms = 300) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

function LibraryList({ lookups, onOpen, toast, version }) {
  const [q, setQ] = useState('');
  const [filters, setFilters] = useState({ status: '', category: '', frequency: '' });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const { sort, setSort } = useSort({ key: 'kpi_code', dir: 'asc' });
  const dq = useDebounced(q);
  const params = new URLSearchParams(Object.entries({ q: dq, ...filters, ...(sort ? { sort_by: sort.key, sort_dir: sort.dir } : {}) }).filter(([, v]) => v));

  useEffect(() => { setPage(1); }, [dq, filters, sort]); // filters / sort reset to page one
  useEffect(() => {
    api.req('GET', `/kpi-library/kpis?${params}&page=${page}&page_size=10`).then(setData).catch((e) => toast('error', 'Could not load KPI Library', e.message));
  }, [dq, filters, page, version, sort]); // eslint-disable-line react-hooks/exhaustive-deps

  const canManage = !!lookups.permissions.manage;
  const [busy, setBusy] = useState(null);
  const [del, setDel] = useState(null);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (reload) api.req('GET', `/kpi-library/kpis?${params}&page=${page}&page_size=10`).then(setData).catch(() => {});
  }, [reload]); // eslint-disable-line react-hooks/exhaustive-deps
  const setActive = async (r, active) => {
    setBusy(r.kpi_code);
    try {
      await api.req('POST', `/kpi-library/kpis/${encodeURIComponent(r.kpi_code)}/active`, { active });
      setData((d) => d && { ...d, items: d.items.map((x) => (x.kpi_code === r.kpi_code ? { ...x, is_active: active } : x)) });
      toast('success', active ? `${r.kpi_code} activated` : `${r.kpi_code} deactivated`, active ? 'It is back on scorecards and plans.' : 'It no longer appears on scorecards, plans or check-ins. History is kept.');
    } catch (e) { toast('error', 'Not changed', e.message); } finally { setBusy(null); }
  };
  const doDelete = async () => {
    setBusy(del.kpi_code);
    try {
      await api.req('DELETE', `/kpi-library/kpis/${encodeURIComponent(del.kpi_code)}`);
      toast('success', `${del.kpi_code} deleted`);
      setDel(null); setReload((n) => n + 1);
    } catch (e) { toast('error', 'Could not delete', e.message); setDel(null); } finally { setBusy(null); }
  };

  const setF = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const any = q || Object.values(filters).some(Boolean);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <div className="space-y-3">
      <div className="flex flex-col lg:flex-row gap-2">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by KPI Code or KPI Name…" aria-label="Search KPIs"
                 className="w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
        </div>
        <Select value={filters.status} onChange={setF('status')} aria-label="Filter by status" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All statuses</option>{lookups.statuses.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
        </Select>
        <Select value={filters.category} onChange={setF('category')} aria-label="Filter by category" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All categories</option>{lookups.categories.map((c) => <option key={c}>{c}</option>)}
        </Select>
        <Select value={filters.frequency} onChange={setF('frequency')} aria-label="Filter by frequency" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All frequencies</option>{lookups.frequencies.map((c) => <option key={c}>{c}</option>)}
        </Select>
        {any && <Btn icon={RotateCcw} onClick={() => { setQ(''); setFilters({ status: '', category: '', frequency: '' }); }}>Reset</Btn>}
        {lookups.permissions.export && <Btn icon={Download} onClick={() => api.download(`/kpi-library/kpis/export?${params}`, 'KPI_Library.xlsx').catch((e) => toast('error', 'Export failed', e.message))}>Export</Btn>}
      </div>

      {data && Object.keys(data.counts).length > 0 && (
        <div className="flex flex-wrap gap-2">
          {Object.entries(data.counts).map(([s, n]) => (
            <button key={s} onClick={() => setFilters((f) => ({ ...f, status: f.status === s ? '' : s }))}
                    className={`inline-flex items-center gap-1 rounded-full ${filters.status === s ? 'ring-2 ring-[#f26522] ring-offset-1' : ''}`} title={`Filter: ${s}`}>
              <StatusChip status={s} /><span className="text-[11px] text-slate-500 font-bold pr-1">{n}</span>
            </button>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="overflow-x-auto">
          {/* Server-side sort and paging: lazy DataTable reports the sort, the API returns the sorted page. */}
          <DataTable value={data?.items || []} dataKey="kpi_code" pageSize={0} label="KPIs" tableClassName="w-full text-sm min-w-[980px]"
                     lazy sortField={sort?.key} sortOrder={sort ? (sort.dir === 'desc' ? -1 : 1) : 0}
                     onSort={(e) => setSort(e.sortField && e.sortOrder ? { key: e.sortField, dir: e.sortOrder === -1 ? 'desc' : 'asc' } : null)}
                     rowClassName={() => 'cursor-pointer hover:bg-orange-50/40 focus:outline-none focus:bg-orange-50'}
                     onRowClick={(e) => onOpen(e.data.kpi_code)}
                     pt={{ bodyRow: ({ context }) => ({ tabIndex: 0, onKeyDown: (e) => { const r = data?.items[context.index]; if (e.key === 'Enter' && r) onOpen(r.kpi_code); } }) }}
                     emptyMessage={!data ? <div className="px-4 py-10 text-center text-slate-400">Loading…</div> : (
                       <div className="px-4 py-12 text-center">
                         <BookOpen className="w-8 h-8 text-slate-300 mx-auto mb-2" />
                         <p className="text-sm text-slate-600 font-semibold">No KPIs match your search.</p>
                         <p className="text-xs text-slate-400">{any ? 'Clear the search or filters to see all KPIs in your scope.' : lookups.permissions.manage ? 'Use Add KPI or Bulk Upload to create definitions.' : 'No KPIs are assigned to you yet.'}</p>
                       </div>
                     )}>
            <Column header="KPI Code" sortable field="kpi_code" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 font-mono text-xs font-bold text-[#0d2a44] whitespace-nowrap"
                    body={(r) => <>{r.kpi_code}{r.parent_code && <span className="block text-[10px] font-normal text-slate-400">↳ {r.parent_code}</span>}</>} />
            <Column header="KPI Name" sortable field="name" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 min-w-[240px]"
                    body={(r) => <><span className="font-semibold text-slate-800">{r.name}</span>
                      {r.source_mode === 'ROLLUP' && <span className="ml-1.5 text-[10px] font-bold text-sky-700 bg-sky-50 border border-sky-200 rounded px-1">Roll-Up</span>}</>} />
            <Column header="Category" sortable field="category" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap" body={(r) => r.category || '—'} />
            <Column header="Frequency" sortable field="frequency" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap" body={(r) => r.frequency || '—'} />
            <Column header="UOM" sortable field="unit" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5" body={(r) => r.unit || '—'} />
            <Column header="Owner" sortable field="owner_name" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap" body={(r) => r.owner_name || '—'} />
            <Column header="Version" sortable field="published_version" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap"
                    body={(r) => <>{r.published_version ? `v${r.published_version}` : '—'}{r.latest_version !== r.published_version && <span className="text-[10px] text-slate-400"> (latest v{r.latest_version})</span>}</>} />
            <Column header="Effective" sortable field="effective_from" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap" body={(r) => fmtDate(r.effective_from)} />
            <Column header="Status" sortable field="status" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5"
                    body={(r) => <div className="flex flex-wrap gap-1">
                      {r.published_version && r.status !== 'PUBLISHED' && <StatusChip status="PUBLISHED" small />}
                      <StatusChip status={r.status} small />
                      {r.lifecycle && <span className="text-[10px] font-bold text-orange-700">{r.lifecycle}</span>}
                    </div>} />
            <Column header="Active" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap"
                    body={(r) => (
                      <button type="button" role="switch" aria-checked={r.is_active} disabled={!canManage || busy === r.kpi_code}
                              title={!canManage ? (r.is_active ? 'Active' : 'Inactive') : r.is_active ? 'Active: click to deactivate' : 'Inactive: click to activate'}
                              onClick={(e) => { e.stopPropagation(); setActive(r, !r.is_active); }}
                              className="inline-flex items-center gap-1.5 disabled:opacity-60">
                        <span className={`relative inline-block w-8 h-[18px] rounded-full transition ${r.is_active ? 'bg-emerald-500' : 'bg-slate-300'}`}>
                          <span className={`absolute top-[2px] w-[14px] h-[14px] rounded-full bg-white shadow transition-all ${r.is_active ? 'left-[16px]' : 'left-[2px]'}`} />
                        </span>
                        <span className={`text-[11px] font-bold ${r.is_active ? 'text-emerald-700' : 'text-slate-500'}`}>{r.is_active ? 'Active' : 'Inactive'}</span>
                      </button>
                    )} />
            {canManage && (
              <Column header="Actions" headerClassName="px-3 py-2.5 font-bold whitespace-nowrap" bodyClassName="px-3 py-2.5 whitespace-nowrap"
                      body={(r) => (
                        <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
                          <Btn small icon={Pencil} title="Open this KPI to edit it or create a new revision" onClick={() => onOpen(r.kpi_code)}>Edit</Btn>
                          <Btn small kind="danger" icon={Trash2} title="Delete this KPI (only if it was never submitted or published)" onClick={() => setDel(r)}>Delete</Btn>
                        </div>
                      )} />
            )}
          </DataTable>
        </div>
        {data && data.total > data.page_size && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-t border-slate-100 text-xs text-slate-500">
            <span>{(data.page - 1) * data.page_size + 1}–{Math.min(data.page * data.page_size, data.total)} of {data.total}</span>
            <div className="flex gap-1">
              <Btn small icon={ChevronLeft} disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Prev</Btn>
              <Btn small disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next <ChevronRight className="w-3.5 h-3.5" /></Btn>
            </div>
          </div>
        )}
      </div>
      {del && (
        <Modal title={`Delete ${del.kpi_code}?`} onClose={() => setDel(null)}
               footer={<><Btn onClick={() => setDel(null)}>Cancel</Btn><Btn kind="danger" icon={Trash2} busy={busy === del.kpi_code} onClick={doDelete}>Delete KPI</Btn></>}>
          <p className="text-sm text-slate-700"><b>{del.name}</b> and its draft versions will be removed permanently. This cannot be undone.</p>
          <p className="text-xs text-slate-500 mt-2">A KPI that has been submitted, published, or assigned to a designation or person cannot be deleted; deactivate it instead.</p>
        </Modal>
      )}
    </div>
  );
}

function UploadTab({ toast, onStaged }) {
  const [batch, setBatch] = useState(null);
  const [history, setHistory] = useState([]);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const fileRef = useRef(null);
  const loadHistory = useCallback(() => api.req('GET', '/kpi-library/upload/batches').then(setHistory).catch(() => {}), []);
  useEffect(() => { loadHistory(); }, [loadHistory]);

  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    try { const b = await api.uploadFile('/kpi-library/upload', file); setBatch(b); if (b.duplicate) toast('warning', 'Identical file already staged', `${b.batch_code} — no duplicate drafts were created.`); loadHistory(); }
    catch (e) { toast('error', 'Upload failed', e.message); } finally { setBusy(false); if (fileRef.current) fileRef.current.value = ''; }
  };
  const stage = async () => {
    setBusy(true);
    try { const b = await api.req('POST', `/kpi-library/upload/${batch.id}/stage`); setBatch(b); toast('success', 'Drafts staged', `${b.staged_count} draft version(s) created from ${b.batch_code}`); loadHistory(); onStaged(); }
    catch (e) { toast('error', 'Staging failed', e.message); } finally { setBusy(false); }
  };
  const ACTION_STYLE = { CREATE: 'bg-emerald-50 text-emerald-700 border-emerald-200', REVISE: 'bg-sky-50 text-sky-700 border-sky-200', NO_CHANGE: 'bg-slate-50 text-slate-500 border-slate-200' };

  return (
    <div className="space-y-4">
      <Card title="Bulk Upload KPI Definitions" icon={UploadCloud}
            actions={<Btn small icon={FileSpreadsheet} onClick={() => api.download('/kpi-library/upload/template', 'KPI_Library_Template.xlsx')}>Download Template</Btn>}>
        <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
             onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files[0]); }}
             className={`rounded-xl border-2 border-dashed p-8 text-center transition ${drag ? 'border-[#f26522] bg-orange-50' : 'border-slate-300 bg-slate-50/50'}`}>
          <UploadCloud className="w-10 h-10 mx-auto text-slate-400" />
          <p className="text-sm font-semibold text-slate-700 mt-2">Drag &amp; drop the filled template here</p>
          <p className="text-xs text-slate-500">or</p>
          <div className="mt-2"><Btn kind="dark" busy={busy} onClick={() => fileRef.current?.click()}>Browse…</Btn></div>
          <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={(e) => upload(e.target.files[0])} aria-label="Choose KPI template file" />
          <p className="text-[11px] text-slate-400 mt-3">Uploads only stage <b>draft</b> versions after validation. Nothing is published from a file.</p>
        </div>
      </Card>

      {batch && (
        <Card title={`Batch ${batch.batch_code}`} icon={batch.status === 'INVALID' ? FileWarning : CheckCircle2}
              actions={<>
                {batch.errors.length > 0 && <Btn small icon={Download} onClick={() => api.download(`/kpi-library/upload/${batch.id}/errors`, `${batch.batch_code}_errors.xlsx`)}>Error Report</Btn>}
                <Btn small kind="primary" icon={Layers} busy={busy} disabled={!batch.can_stage} title={batch.can_stage ? '' : 'Fix blocking errors first'} onClick={stage}>Stage Drafts</Btn>
              </>}>
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-slate-600 mb-3">
            <span>File <b>{batch.file_name}</b></span><span>Template <b>{batch.template_version || '—'}</b></span>
            <span>Status <b className={batch.status === 'INVALID' ? 'text-rose-600' : 'text-emerald-700'}>{batch.status}</b></span>
            <span>{batch.summary.rows || 0} row(s): <b className="text-emerald-700">{batch.summary.create || 0} create</b> · <b className="text-sky-700">{batch.summary.revise || 0} revise</b> · {batch.summary.no_change || 0} no change</span>
            <span><b className="text-rose-600">{batch.summary.errors || 0} error(s)</b> · <b className="text-amber-600">{batch.summary.warnings || 0} warning(s)</b></span>
            {batch.status === 'STAGED' && <span className="text-emerald-700 font-bold">{batch.staged_count} draft(s) staged</span>}
          </div>
          {batch.rows.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mb-3">
              {batch.rows.map((r) => <span key={r.row} className={`text-[11px] font-bold border rounded-full px-2 py-0.5 ${ACTION_STYLE[r.action]}`}>Row {r.row} · {r.kpi_code || '?'} · {r.action.replace('_', ' ')}</span>)}
            </div>
          )}
          {batch.errors.length > 0 && (
            <div className="overflow-x-auto max-h-80">
              <SortableTable rows={batch.errors} className="w-full text-xs min-w-[760px]" stickyHead
                cols={[['row', 'Row'], ['kpi_code', 'KPI Code'], ['field', 'Field'], ['rule', 'Rule'], ['severity', 'Severity'], ['guidance', 'Correction Guidance']]}
                render={(e) => <>
                  <td className="px-2 py-1.5">{e.row ?? '—'}</td><td className="px-2 py-1.5 font-mono">{e.kpi_code || '—'}</td><td className="px-2 py-1.5">{e.field}</td>
                  <td className="px-2 py-1.5">{e.rule}</td>
                  <td className="px-2 py-1.5"><span className={`font-bold ${e.severity === 'ERROR' ? 'text-rose-600' : 'text-amber-600'}`}>{e.severity}</span></td>
                  <td className="px-2 py-1.5 text-slate-500">{e.guidance}</td>
                </>} />
            </div>
          )}
        </Card>
      )}

      <Card title="Recent Upload Batches" icon={FileSpreadsheet}>
        {history.length === 0 ? <p className="text-xs text-slate-400">No uploads yet.</p> : (
          <SortableTable rows={history} rowKey={(b) => b.id} accessors={{ rows: (b) => b.summary.rows }}
            rowProps={(b) => ({ className: 'cursor-pointer hover:bg-slate-50', onClick: () => api.req('GET', `/kpi-library/upload/${b.id}`).then(setBatch) })}
            cols={[['batch_code', 'Batch'], ['file_name', 'File'], ['status', 'Status'], ['rows', 'Rows'], ['staged_count', 'Staged'], ['created_by', 'By'], ['created_at', 'When']]}
            render={(b) => <>
              <td className="px-2 py-1.5 font-mono">{b.batch_code}</td><td className="px-2 py-1.5">{b.file_name}</td><td className="px-2 py-1.5 font-bold">{b.status}</td>
              <td className="px-2 py-1.5">{b.summary.rows}</td><td className="px-2 py-1.5">{b.staged_count}</td><td className="px-2 py-1.5">{b.created_by}</td><td className="px-2 py-1.5">{fmtDateTime(b.created_at)}</td>
            </>} />
        )}
      </Card>
    </div>
  );
}

function RequestsTab({ onOpen }) {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.req('GET', '/kpi-library/change-requests').then(setRows).catch(() => setRows([])); }, []);
  return (
    <Card title="KPI Questions & Change Requests" icon={Inbox}>
      {!rows ? <p className="text-xs text-slate-400">Loading…</p> : rows.length === 0 ? <p className="text-xs text-slate-400">No change requests.</p> : (
        <SortableTable rows={rows} className="w-full text-sm" rowKey={(c) => c.id} initial={{ key: 'created_at', dir: 'desc' }}
          rowProps={(c) => ({ className: 'cursor-pointer hover:bg-orange-50/40', onClick: () => onOpen(c.kpi_code) })}
          cols={[['code', 'Request'], ['kpi_code', 'KPI'], ['reporting_period', 'Period'], ['reason', 'Reason'], ['raised_by', 'Raised By'], ['assigned_to', 'Owner'], ['status', 'Status'], ['created_at', 'Raised On']]}
          render={(c) => <>
            <td className="px-2 py-1.5 font-mono text-xs">{c.code}</td><td className="px-2 py-1.5 font-mono text-xs font-bold">{c.kpi_code} v{c.version_no}</td>
            <td className="px-2 py-1.5">{c.reporting_period}</td><td className="px-2 py-1.5 max-w-[320px] truncate" title={c.reason}>{c.reason}</td>
            <td className="px-2 py-1.5 whitespace-nowrap">{c.raised_by}</td><td className="px-2 py-1.5 whitespace-nowrap">{c.assigned_to}</td>
            <td className="px-2 py-1.5"><span className="text-[11px] font-bold border rounded-full px-2 py-0.5 bg-slate-50">{c.status.replace('_', ' ')}</span></td>
            <td className="px-2 py-1.5 whitespace-nowrap text-xs text-slate-500">{fmtDateTime(c.created_at)}</td>
          </>} />
      )}
    </Card>
  );
}

function CyclesTab({ lookups, toast }) {
  const [locks, setLocks] = useState([]);
  const [period, setPeriod] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.req('GET', '/kpi-library/locks').then(setLocks).catch(() => {}); }, []);
  const set = async (p, locked) => {
    setBusy(true);
    try { setLocks(await api.req('POST', '/kpi-library/locks', { period: p, locked })); toast('success', locked ? `Cycle ${p} locked` : `Cycle ${p} unlocked`); setPeriod(''); }
    catch (e) { toast('error', 'Not changed', e.message); } finally { setBusy(false); }
  };
  const recalc = async () => {
    setBusy(true);
    try { const s = await api.req('POST', '/kpi-library/recalculate'); toast('success', 'Scorecard recalculated', `${s.written} result(s) written, ${s.no_result} without result, ${s.skipped_locked} locked skipped · ${s.run_ref}`); }
    catch (e) { toast('error', 'Recalculation failed', e.message); } finally { setBusy(false); }
  };
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <Card title="Locked Reporting Cycles" icon={Lock}>
        <p className="text-xs text-slate-500 mb-3">The engine never rewrites results for a locked month; they stay linked to the KPI version used when the cycle was closed.</p>
        {lookups.permissions.manage && (
          <div className="flex flex-wrap gap-2 mb-3">
            <input type="month" value={period} onChange={(e) => setPeriod(e.target.value)} className={`${inputCls()} max-w-[200px]`} aria-label="Cycle to lock" />
            <Btn kind="dark" icon={Lock} busy={busy} disabled={!period} onClick={() => set(period, true)}>Lock Cycle</Btn>
          </div>
        )}
        {locks.length === 0 ? <p className="text-xs text-slate-400">No locked cycles.</p> : (
          <ul className="divide-y divide-slate-100">
            {locks.map((l) => (
              <li key={l.period} className="py-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="min-w-0 break-words"><b>{l.period}</b> <span className="text-xs text-slate-500">locked by {l.locked_by} · {fmtDateTime(l.at)}</span></span>
                {lookups.permissions.manage && <Btn small icon={Unlock} busy={busy} onClick={() => set(l.period, false)}>Unlock</Btn>}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Calculation Engine" icon={Calculator}>
        <p className="text-sm text-slate-600">Source tables → Data APIs → KPI formulas → plan / actual / achievement on the live scorecard. Runs automatically on publication; run it manually after loading new source data.</p>
        {lookups.permissions.manage && <div className="mt-3"><Btn kind="primary" icon={RefreshCw} busy={busy} onClick={recalc}>Recalculate All Published KPIs</Btn></div>}
      </Card>
    </div>
  );
}

export default function KpiLibrary({ openCode, onOpened }) {
  const [lookups, setLookups] = useState(null);
  const [tab, setTab] = useState('library');
  const [code, setCode] = useState(null);
  const [version, setVersion] = useState(0);
  const [add, setAdd] = useState(null);
  const [toast, toasts] = useToasts();

  const loadLookups = useCallback(() => api.req('GET', '/kpi-library/lookups').then(setLookups).catch((e) => toast('error', 'Could not load KPI Library', e.message)), [toast]);
  useEffect(() => { loadLookups(); }, [loadLookups]);
  useEffect(() => { if (openCode) { setCode(openCode); onOpened?.(); } }, [openCode, onOpened]);

  if (!lookups) return <div className="p-10 text-center text-sm text-slate-500">Loading KPI Library…</div>;
  if (code) {
    return (
      <>
        <KpiDetail key={code} code={code} lookups={lookups} toast={toast} onBack={() => { setCode(null); setVersion((v) => v + 1); }} onChanged={loadLookups} />
        {toasts}
      </>
    );
  }
  const TABS = [['library', 'Library', BookOpen], ...(lookups.permissions.manage ? [['upload', 'Bulk Upload', UploadCloud]] : []),
    ['requests', 'Change Requests', Inbox], ...(lookups.permissions.full_scope ? [['cycles', 'Cycles & Engine', Lock]] : [])];

  return (
    <div className="p-4 sm:p-6 space-y-4">
      {/* Tabs on the left, the page's buttons at the far right of the same row (they wrap below on a phone). */}
      <div className="app-tabs-row">
        <div className="app-tabs" role="tablist" aria-label="KPI Library sections">
          {TABS.map(([k, l, Icon]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className="app-tab">
              <Icon className="w-4 h-4" />{l}
            </button>
          ))}
        </div>
        {lookups.permissions.manage && (
          <div className="app-tabs-acts">
            <Btn icon={FileSpreadsheet} onClick={() => api.download('/kpi-library/upload/template', 'KPI_Library_Template.xlsx')}>Template</Btn>
            <Btn kind="primary" icon={Plus} onClick={() => setAdd(true)}>Add KPI</Btn>
          </div>
        )}
      </div>

      {tab === 'library' && <LibraryList lookups={lookups} onOpen={setCode} toast={toast} version={version} />}
      {tab === 'upload' && <UploadTab toast={toast} onStaged={() => { setVersion((v) => v + 1); loadLookups(); }} />}
      {tab === 'requests' && <RequestsTab onOpen={setCode} />}
      {tab === 'cycles' && <CyclesTab lookups={lookups} toast={toast} />}

      {add && (
        <AddKpiModal
          lookups={lookups}
          onClose={() => setAdd(null)}
          onOpenExisting={(c) => { setAdd(null); setCode(c); }}
          onCreated={async (d) => {
            setAdd(null);
            toast('success', 'Draft created', `${d.kpi_code} v1 — add formula tests, then submit for approval.`);
            await loadLookups();
            setCode(d.kpi_code);
          }}
        />
      )}
      {toasts}
    </div>
  );
}
