import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { UploadCloud, FileSpreadsheet, X, RefreshCw, CheckCircle2, XCircle, Loader2, Download, Trash2 } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, inputCls, fmtNum, fmtDateTime, errMap } from '../kpilib/common';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';

/**
 * Bulk upload (Installation Data): WFM DT / HTCT / LTCT installation exports, the meter devolution sheet, HES / MDM
 * extracts, the installation plan, and the inventory files (stock ledger, warehouse report, material at in-house
 * installers / contractor stores), .csv or .xlsx up to 2 GB. The file is sent in 1 MB chunks
 * (each retried up to 3 times); the server writes each chunk to disk and, after the last one, processes the file in
 * the background. Inventory kinds offer header-only .csv templates with the columns the server expects.
 */
const INVENTORY = ['STOCK', 'WAREHOUSE', 'MAT_INSTALLER', 'MAT_VENDOR'];
const limitMb = (kind) => 2048;
const XLSX_ONLY = ['MDM', 'TARGETS'];
const KIND_LABEL = {
  HINDRANCE: 'Hindrances (WC Consumer Exception Form)', HES: 'HES (communication)', MDM: 'MDM (SAT meter list)', PLAN: 'Installation plan (SDI roll-up)',
  TARGETS: 'MI target & SAT plan (by project)',
  STOCK: 'Stock ledger', WAREHOUSE: 'Warehouse report (meter serials)',
  MAT_INSTALLER: 'Material at in-house installers', MAT_VENDOR: 'Material at contractor stores',
};
const csvCell = (v) => (/[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
const downloadTemplate = (t) => {
  const blob = new Blob([`\ufeff${t.columns.map(csvCell).join(',')}\r\n`], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = t.file_name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
const mb = (b) => `${(b / 1048576).toFixed(b < 10 * 1048576 ? 1 : 0)} MB`;
const STATUS = {
  UPLOADING: ['Uploading', 'bg-sky-50 text-sky-700 border-sky-200'],
  QUEUED: ['Queued', 'bg-slate-50 text-slate-700 border-slate-200'],
  PROCESSING: ['Processing', 'bg-amber-50 text-amber-800 border-amber-200'],
  DONE: ['Done', 'bg-emerald-50 text-emerald-700 border-emerald-200'],
  FAILED: ['Failed', 'bg-rose-50 text-rose-700 border-rose-200'],
  CANCELLED: ['Cancelled', 'bg-slate-50 text-slate-500 border-slate-200'],
};
const PARALLEL_CHUNKS = 4;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const guessCategory = (name) => {
  const n = name.toLowerCase();
  if (n.includes('htct')) return 'HTCT';
  if (n.includes('ltct')) return 'LTCT';
  if (/(^|[^a-z])wc[^a-z]/.test(n) || n.includes('wc consumer')) return 'WC';
  if (n.includes('dt meter')) return 'DT';
  return '';
};

// Uploads whose saved records can be downloaded (the stock / material files replace a whole table, so they cannot).
const SAVED_KINDS = ['WFM', 'MDM', 'HES', 'TARGETS', 'DEVOLUTION', 'HINDRANCE'];

export default function BulkUpload({ canManage, toast, onDone, scope = null }) {
  const [kind, setKind] = useState('WFM');
  const [category, setCategory] = useState('');
  // Where the file's rows go: state > project > circle > division > sub-division ('' = all). From the Location Master.
  const [areas, setAreas] = useState([]);
  const [sel, setSel] = useState({ state: '', tender: scope?.tender_no || '', circle: scope?.circle_code || '', division: '', subdivision: '' });
  useEffect(() => { api.req('GET', '/installations/areas').then(setAreas).catch(() => setAreas([])); }, []);
  useEffect(() => {
    if (scope) { setKind('WFM'); setSel({ state: '', tender: scope.tender_no || '', circle: scope.circle_code || '', division: '', subdivision: '' }); }
  }, [scope]);
  const choose = (k, v) => setSel((s) => {
    const order = ['state', 'tender', 'circle', 'division', 'subdivision'];
    const next = { ...s, [k]: v };
    order.slice(order.indexOf(k) + 1).forEach((x) => { next[x] = ''; });
    return next;
  });
  const uniq = (rows, key, label) => [...new Map(rows.filter((r) => r[key]).map((r) => [r[key], label(r)])).entries()]
    .sort((a, b) => String(a[1]).localeCompare(String(b[1])));
  const stateOf = useMemo(() => Object.fromEntries(areas.map((a) => [a.tender_no, a.state_code])), [areas]);
  const state = sel.state || (sel.tender ? stateOf[sel.tender] || '' : '');
  const inState = areas.filter((a) => !state || a.state_code === state);
  const inProject = inState.filter((a) => a.tender_no === sel.tender);
  const inCircle = inProject.filter((a) => a.circle_code === sel.circle);
  const inDivision = inCircle.filter((a) => a.division_code === sel.division);
  const opts = {
    state: uniq(areas, 'state_code', (r) => r.state_name || r.state_code),
    tender: uniq(inState, 'tender_no', (r) => `${r.project_code}${r.project_name ? ` · ${r.project_name}` : ''}`),
    circle: uniq(inProject, 'circle_code', (r) => `${r.circle_name || r.circle_code} (${r.circle_code})`),
    division: uniq(inCircle, 'division_code', (r) => `${r.division_name || r.division_code} (${r.division_code})`),
    subdivision: uniq(inDivision, 'subdivision_code', (r) => `${r.subdivision_name || r.subdivision_code} (${r.subdivision_code})`),
  };
  const nameOf = (k, v) => (opts[k].find(([c]) => c === v) || [null, v])[1];
  const scopeText = [state && nameOf('state', state), sel.tender && nameOf('tender', sel.tender).split(' · ')[0],
    sel.circle && nameOf('circle', sel.circle), sel.division && nameOf('division', sel.division),
    sel.subdivision && nameOf('subdivision', sel.subdivision)].filter(Boolean).join(' › ');
  const [year, setYear] = useState(new Date().getFullYear());
  const [file, setFile] = useState(null);
  const [errors, setErrors] = useState({});
  const [sending, setSending] = useState(null); // {job, sent, total}
  const [jobs, setJobs] = useState(null);
  const cancelRef = useRef(false);
  const inputRef = useRef(null);
  const [templates, setTemplates] = useState({});
  useEffect(() => {
    api.req('GET', '/installations/uploads/templates').then((r) => setTemplates(r.templates || {})).catch(() => setTemplates({}));
  }, []);
  const isInv = INVENTORY.includes(kind);

  const dl = (j, what) => api.download(`/installations/uploads/${j.id}/${what}.csv`,
    `${j.file_name.replace(/\.[^.]+$/, '')}_${what === 'success' ? 'saved' : 'error'}_records.csv`)
    .catch((e) => toast('error', 'Download failed', e.message));
  const load = useCallback(() => api.req('GET', '/installations/uploads').then(setJobs).catch(() => setJobs([])), []);
  useEffect(() => { load(); }, [load]);
  // Follow jobs that are still being processed.
  const [projFilter, setProjFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [nameFilter, setNameFilter] = useState('');
  const projectsOf = (j) => [...new Set([...(j.projects ? String(j.projects).split(',') : []), j.scope_tender ? `TN-${j.scope_tender}` : ''].map((x) => x.trim().replace(/^TN[\s-]*/i, '').replace(/^0+(?=\d)/, '')).filter(Boolean).map((x) => (/^\d+$/.test(x) ? `TN-${x}` : x)))];
  const projectOptions = useMemo(
    () => [...new Set((jobs || []).flatMap(projectsOf))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })), [jobs]);
  const shownJobs = useMemo(() => (jobs || []).filter((j) => (!projFilter || projectsOf(j).includes(projFilter))
    && (!statusFilter || j.status === statusFilter)
    && (!nameFilter || j.file_name.toLowerCase().includes(nameFilter.trim().toLowerCase()))), [jobs, projFilter, statusFilter, nameFilter]);
  const active = (jobs || []).some((j) => j.status === 'QUEUED' || j.status === 'PROCESSING');
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(async () => {
      const before = (jobs || []).filter((j) => j.status === 'QUEUED' || j.status === 'PROCESSING').map((j) => j.id);
      const fresh = await api.req('GET', '/installations/uploads').catch(() => null);
      if (!fresh) return;
      setJobs(fresh);
      fresh.filter((j) => before.includes(j.id) && (j.status === 'DONE' || j.status === 'FAILED')).forEach((j) => {
        toast(j.status === 'DONE' ? 'success' : 'error', j.status === 'DONE' ? `${j.file_name} processed` : `${j.file_name} failed`, j.message);
        if (j.status === 'DONE') onDone?.();
      });
    }, 2000);
    return () => clearInterval(t);
  }, [active, jobs, toast, onDone]);

  const pick = (f) => {
    setErrors({});
    if (!f) { setFile(null); return; }
    const errs = {};
    if (XLSX_ONLY.includes(kind) ? !/\.xlsx$/i.test(f.name) : !/\.(csv|xlsx)$/i.test(f.name)) {
      errs.file = XLSX_ONLY.includes(kind) ? 'Upload a .xlsx file.' : 'Upload a .csv or .xlsx file.';
    } else if (f.size > limitMb(kind) * 1048576) errs.file = `The file is ${mb(f.size)}; the limit is ${limitMb(kind)} MB.`;
    else if (!f.size) errs.file = 'The file is empty.';
    setErrors(errs);
    setFile(errs.file ? null : f);
    if (!errs.file && kind === 'WFM') setCategory(guessCategory(f.name));
  };

  const putWithRetry = async (jobId, i, blob) => {
    for (let attempt = 1; ; attempt += 1) {
      try { return await api.putBytes(`/installations/uploads/${jobId}/chunks/${i}`, blob); } catch (e) {
        if (attempt >= 3 || e.status === 409 || e.status === 404) throw e;
        await sleep(500 * attempt);
      }
    }
  };

  const upload = async () => {
    if (!file) return;
    setErrors({});
    cancelRef.current = false;
    let job;
    try {
      job = await api.req('POST', '/installations/uploads', {
        file_name: file.name, size: file.size, kind, category: kind === 'WFM' ? category || null : null,
        year: kind === 'DEVOLUTION' ? Number(year) : null,
        ...(kind === 'WFM' ? {
          state_code: state || null, tender_no: sel.tender || null, circle_code: sel.circle || null,
          division_code: sel.division || null, subdivision_code: sel.subdivision || null,
        } : {}),
        ...(kind === 'HES' || kind === 'MDM' ? { tender_no: sel.tender || null } : {}),
      });
    } catch (e) { setErrors(errMap(e)); toast('error', 'Could not start the upload', e.message); return; }
    setSending({ job, sent: 0, total: job.total_chunks });
    try {
      // several chunks travel at once (each one is a separate request the server writes straight into place)
      let next = 0, sent = 0, cancelled = false;
      const lane = async () => {
        while (next < job.total_chunks) {
          if (cancelRef.current) { cancelled = true; return; }
          const i = next; next += 1;
          const blob = file.slice(i * job.chunk_size, Math.min(file.size, (i + 1) * job.chunk_size)); // only this chunk is read
          await putWithRetry(job.id, i, blob);
          sent += 1; setSending({ job, sent, total: job.total_chunks });
        }
      };
      await Promise.all(Array.from({ length: Math.min(PARALLEL_CHUNKS, job.total_chunks) }, lane));
      if (cancelled) {
        await api.req('DELETE', `/installations/uploads/${job.id}`).catch(() => {});
        toast('warning', 'Upload cancelled', file.name);
        setSending(null); load(); return;
      }
      await api.req('POST', `/installations/uploads/${job.id}/complete`);
      toast('success', 'Upload complete', `${file.name} is queued and processed in the background, one file at a time.`);
      setFile(null); if (inputRef.current) inputRef.current.value = '';
    } catch (e) {
      toast('error', 'Upload stopped', `${e.message}. Start the upload again.`);
      await api.req('DELETE', `/installations/uploads/${job.id}`).catch(() => {});
    } finally {
      setSending(null); load();
    }
  };

  const pct = sending ? Math.round((sending.sent / sending.total) * 100) : 0;
  return (
    <div className="space-y-4">
      {canManage && (
        <Card title="Upload a File" icon={UploadCloud}>
          <div className="p-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Data" required>
                <Select className={inputCls()} value={kind} disabled={!!sending} onChange={(e) => { setKind(e.target.value); setErrors({}); setFile(null); if (inputRef.current) inputRef.current.value = ''; }}>
                  <option value="WFM">Meter installation (WFM export)</option>
                  <option value="DEVOLUTION">Meter devolution</option>
                  <option value="HES">HES (communication)</option>
                  <option value="MDM">MDM (SAT meter list)</option>
                  <option value="PLAN">Installation plan (SDI roll-up)</option>
                  <option value="TARGETS">MI target &amp; SAT plan (by project)</option>
                  <option value="HINDRANCE">Hindrances (WC Consumer Exception Form)</option>
                  <optgroup label="Inventory">
                    <option value="STOCK">Stock ledger</option>
                    <option value="WAREHOUSE">Warehouse report (meter serials)</option>
                    <option value="MAT_INSTALLER">Material at in-house installers</option>
                    <option value="MAT_VENDOR">Material at contractor stores</option>
                  </optgroup>
                </Select>
              </Field>
              {kind === 'WFM' ? (
                <Field label="Installation File" required error={errors.category} hint="Read from the file name when it says DT, HTCT, LTCT or WC">
                  <Select className={inputCls(errors.category)} value={category} disabled={!!sending} onChange={(e) => setCategory(e.target.value)}>
                    <option value="">From the file name</option>
                    <option value="DT">DT meter installation</option>
                    <option value="HTCT">HTCT consumer installation</option>
                    <option value="LTCT">LTCT consumer installation</option>
                    <option value="WC">WC consumer installation</option>
                  </Select>
                </Field>
              ) : null}
              {kind === 'DEVOLUTION' && (
                <Field label="Year of the Month Headings" required error={errors.year} hint='Used when a heading says only "(Aug Month)"'>
                  <input type="number" className={inputCls(errors.year)} value={year} min={2000} max={2100} disabled={!!sending} onChange={(e) => setYear(e.target.value)} />
                </Field>
              )}
              {(kind === 'HES' || kind === 'MDM') && (
                <Field label="Project" required error={errors.tender_no} hint="The project this file is for">
                  <Select className={inputCls(errors.tender_no)} value={sel.tender} disabled={!!sending} onChange={(e) => choose('tender', e.target.value)}>
                    <option value="">— choose a project —</option>
                    {uniq(areas, 'tender_no', (r) => `${r.project_code}${r.project_name ? ` · ${r.project_name}` : ''}`).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
                  </Select>
                </Field>
              )}
              <Field label={XLSX_ONLY.includes(kind) ? 'File (.xlsx, up to 2 GB)' : 'File (.csv or .xlsx, up to 2 GB)'} required error={errors.file}>
                <input ref={inputRef} type="file" accept={XLSX_ONLY.includes(kind) ? '.xlsx' : '.csv,.xlsx'} disabled={!!sending}
                       className="block w-full text-sm text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-3 file:py-1.5 file:text-sm file:font-semibold hover:file:bg-slate-200"
                       onChange={(e) => pick(e.target.files?.[0])} />
              </Field>
            </div>
            {(isInv || kind === 'WFM') && (templates[kind] || []).length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 space-y-2">
                <p className="text-[11px] font-bold text-slate-500">Templates (header row only; the columns of the export)</p>
                {templates[kind].map((t) => (
                  <div key={t.file_name} className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <Btn small icon={Download} onClick={() => downloadTemplate(t)}>{t.name}</Btn>
                    <span>From <b className="text-[#0d2a44]">{t.source}</b> · {t.columns.length} columns · must have: {t.required.join(', ')}</span>
                  </div>
                ))}
              </div>
            )}
            {kind === 'TARGETS' && (
              <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 space-y-2">
                <p className="text-[11px] font-bold text-slate-500">Template</p>
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                  <Btn small icon={Download} onClick={() => api.download('/installations/uploads/templates/plan-targets.xlsx', 'MI_Target_SAT_Plan_Template.xlsx')}>MI target &amp; SAT plan template (.xlsx)</Btn>
                  <span>One <b className="text-[#0d2a44]">MI Target</b> row and one <b className="text-[#0d2a44]">SAT Plan</b> row per project, a column per month (Apr to Mar). A month with no figure is saved as 0.</span>
                </div>
              </div>
            )}
            {kind === 'WFM' && (
              <fieldset className="rounded-lg border border-slate-200 p-3">
                <legend className="px-1 text-[11px] font-bold text-slate-500">Upload for (Optional Filters)</legend>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  {[
                    ['state', 'State', 'state_code', 'All states', null],
                    ['tender', 'Project', 'tender_no', state ? 'All projects of the state' : 'All projects in the file', null],
                    ['circle', 'Circle', 'circle_code', 'All circles', 'tender'],
                    ['division', 'Division', 'division_code', 'All divisions', 'circle'],
                    ['subdivision', 'Sub-division', 'subdivision_code', 'All sub-divisions', 'division'],
                  ].map(([k, label, field, all, parent]) => {
                    const off = !!sending || (parent && !sel[parent]);
                    const value = k === 'state' ? state : sel[k];
                    return (
                      <Field key={k} label={label} error={errors[field]}>
                        <Select className={inputCls(errors[field], off)} value={value} disabled={off} onChange={(e) => choose(k, e.target.value)}>
                          <option value="">{off && !sending ? `— choose the ${parent === 'tender' ? 'project' : parent} first` : all}</option>
                          {opts[k].map(([code, name]) => <option key={code} value={code}>{name}</option>)}
                          {!opts[k].length && !off && <option disabled>None in the Location Master</option>}
                        </Select>
                      </Field>
                    );
                  })}
                </div>
                <p className="mt-2 text-[11px] text-slate-500">
                  {scopeText
                    ? <>Only rows for <b className="text-[#0d2a44]">{scopeText}</b> are saved. Rows outside it are skipped and counted.</>
                    : 'No filter: every project (Tender No) in the file is saved. A Response ID that is already stored is skipped (never duplicated) and listed in the error file.'}
                </p>
              </fieldset>
            )}
            {file && !sending && (
              <p className="flex items-center gap-2 text-xs text-slate-600"><FileSpreadsheet className="w-4 h-4 text-[#f26522]" />
                {file.name} · {mb(file.size)} · {Math.ceil(file.size / (file.size > 900 * 1048576 ? 4 : 1) / 1048576)} chunk(s) of {file.size > 900 * 1048576 ? 4 : 1} MB</p>
            )}
            {sending && (
              <div className="space-y-1.5" aria-live="polite">
                <div className="flex justify-between text-xs text-slate-600">
                  <span>Uploading {sending.job.file_name} · chunk {sending.sent} of {sending.total}</span><span className="tabular-nums font-bold">{pct}%</span>
                </div>
                <div className="h-2 rounded-full bg-slate-100 overflow-hidden" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                  <div className="h-full bg-[#f26522] transition-all" style={{ width: `${pct}%` }} />
                </div>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Btn kind="primary" icon={UploadCloud} onClick={upload} disabled={!file || !!sending
                || (kind === 'WFM' && !category && !guessCategory(file?.name || ''))
                || ((kind === 'HES' || kind === 'MDM') && !sel.tender)}>Upload</Btn>
              {sending && <Btn icon={X} onClick={() => { cancelRef.current = true; }}>Cancel</Btn>}
              <p className="text-[11px] text-slate-500">
                {kind === 'WFM'
                  ? 'Installer-days and the KPIs are recalculated after the file is processed.'
                  : kind === 'DEVOLUTION'
                  ? 'Month headings like "(Aug Month)", rows DT meter / Consumer meter / Total; column D = actual MI, column G = actual devolution. Each project and month is replaced.'
                  : kind === 'HES'
                  ? 'Columns: Meter Number, Activation Status, Last Communication Date, Communication Sessions, Circle, Division. Replaces this project\'s HES rows; communication figures are then rebuilt for it.'
                  : kind === 'MDM'
                  ? 'The SAT meter list workbook (meter, installation date, circle/division/sub-division, type, SAT no, communication type). Replaces this project\'s MDM rows; communication figures are then rebuilt for it.'
                  : kind === 'HINDRANCE'
                  ? 'The WC Consumer Exception Form export of one project (.csv). The project is read from the file name ("... Form 32", "... Form33", "... - TN-58"). Each Exception Remark becomes a hindrance category, counted per circle; this project\'s earlier rows are replaced and the Hindrances page updates.'
                  : kind === 'STOCK'
                  ? 'Every stock movement (MIN, CTI, GRN, ...). Replaces the whole stock ledger, then rebuilds the monthly inventory (opening, closing, consumption) and the stock KPIs. The project comes from the store name (e.g. "Harmada -TN-95").'
                  : kind === 'WAREHOUSE'
                  ? 'One row per meter serial, GRN to installation. Replaces the whole warehouse table; a repeated serial keeps its last row.'
                  : kind === 'MAT_INSTALLER'
                  ? 'The at_installer file: every item issued to an in-house installer, with its status. Replaces the whole table.'
                  : kind === 'MAT_VENDOR'
                  ? 'Upload at_contractor first (replaces the whole table), then available_at_installer from the same folder (marks which items the contractor has passed to an installer). The file type is told from its columns.'
                  : 'Columns: Project name, Circle Code, Division Code, Sub Division Code and a "<Month> Month MI Plan" total. Sets the target for every SDI, and rolls up into their DI, CI and CPM automatically; a manager\'s own target is left alone.'}
              </p>
            </div>
          </div>
        </Card>
      )}

      <Card title="Uploads" icon={FileSpreadsheet} actions={<Btn small icon={RefreshCw} onClick={load}>Refresh</Btn>}>
        {!jobs ? <p className="p-6 text-sm text-slate-500 text-center">Loading…</p> : !jobs.length
          ? <p className="p-6 text-sm text-slate-500 text-center">No uploads yet.</p> : (
          <div className="overflow-x-auto">
            <div className="flex flex-wrap items-end gap-3 px-3 pt-3 pb-1">
              <label className="text-xs font-semibold text-slate-600">
                Project
                <select className={`${inputCls} mt-1 block min-w-[160px]`} value={projFilter} onChange={(e) => setProjFilter(e.target.value)}>
                  <option value="">All projects</option>
                  {projectOptions.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </label>
              <label className="text-xs font-semibold text-slate-600">
                Status
                <select className={`${inputCls} mt-1 block min-w-[140px]`} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <option value="">All</option>
                  {Object.entries(STATUS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
                </select>
              </label>
              <label className="text-xs font-semibold text-slate-600">
                File name
                <input className={`${inputCls} mt-1 block min-w-[200px]`} placeholder="Search file name" value={nameFilter} onChange={(e) => setNameFilter(e.target.value)} />
              </label>
              {(projFilter || statusFilter || nameFilter) && (
                <Btn small onClick={() => { setProjFilter(''); setStatusFilter(''); setNameFilter(''); }}>Clear</Btn>
              )}
              <span className="text-[11px] text-slate-500 ml-auto">{shownJobs.length} of {jobs.length} uploads</span>
            </div>
            <DataTable
              value={shownJobs}
              dataKey="id"
              label="uploads"
              className="text-sm"
              rowClassName={() => 'align-top hover:bg-slate-50/60'}
            >
              <Column
                field="file_name"
                header="File"
                sortable
                headerClassName="px-3 py-2 text-left"
                bodyClassName="px-3 py-2 min-w-[280px]"
                body={(j) => (
                  <>
                    <b className="text-[#0d2a44] break-words">{j.file_name}</b>
                    <span className="block text-[11px] text-slate-500">
                      {j.kind === 'WFM' ? `Meter installation · ${j.category}`
                        : j.kind === 'DEVOLUTION' ? `Meter devolution · ${j.year}`
                        : KIND_LABEL[j.kind] || j.kind}
                      {' · '}{mb(j.size_bytes)}{j.projects ? ` · ${j.projects}` : ''}
                    </span>
                    {j.scope && <span className="mt-0.5 inline-block rounded bg-orange-50 border border-orange-200 px-1.5 text-[10px] font-bold text-[#c2410c]">Only {j.scope}</span>}
                  </>
                )}
              />
              <Column
                header="Status"
                sortable
                sortFunction={(e) => naturalSort({ data: e.data, field: (j) => (STATUS[j.status] || [j.status])[0], order: e.order })}
                headerClassName="px-3 py-2 text-left"
                bodyClassName="px-3 py-2 whitespace-nowrap"
                body={(j) => {
                  const [label, cls] = STATUS[j.status] || [j.status, ''];
                  const busy = j.status === 'PROCESSING' || j.status === 'QUEUED';
                  return (
                    <>
                      <span className={`inline-flex items-center gap-1 text-[11px] font-bold rounded-full border px-2 py-0.5 ${cls}`}>
                        {busy ? <Loader2 className="w-3 h-3 animate-spin" /> : j.status === 'DONE' ? <CheckCircle2 className="w-3 h-3" /> : j.status === 'FAILED' ? <XCircle className="w-3 h-3" /> : null}{label}
                      </span>
                      {j.status === 'UPLOADING' && <span className="block text-[11px] text-slate-500">{j.received_chunks}/{j.total_chunks} chunks</span>}
                    </>
                  );
                }}
              />
              <Column
                field="rows_read"
                header="Rows"
                sortable
                alignHeader="right"
                headerClassName="px-3 py-2 text-right"
                bodyClassName="px-3 py-2 text-right tabular-nums"
                body={(j) => fmtNum(j.rows_read, 0)}
              />
              <Column
                field="rows_valid"
                header="Saved"
                sortable
                alignHeader="right"
                headerClassName="px-3 py-2 text-right"
                bodyClassName="px-3 py-2 text-right tabular-nums font-bold"
                body={(j) => (
                  <span className="inline-flex items-center gap-1.5 justify-end">
                    {fmtNum(j.rows_valid, 0)}
                    {SAVED_KINDS.includes(j.kind) && j.rows_valid > 0 && ['DONE', 'FAILED', 'CANCELLED'].includes(j.status) && (
                      <button type="button" title="Download the saved records (CSV)" aria-label="Download saved records" onClick={() => dl(j, 'success')}
                        className="p-1 rounded text-[#c2410c] hover:bg-orange-50"><Download className="w-3.5 h-3.5" /></button>
                    )}
                  </span>
                )}
              />
              <Column
                field="rows_invalid"
                header="Not Valid"
                sortable
                alignHeader="right"
                headerClassName="px-3 py-2 text-right"
                bodyClassName="px-3 py-2 text-right tabular-nums"
                body={(j) => (
                  <div title={Object.entries(j.invalid || {}).map(([k, n]) => `${k}: ${n}`).join('\n')}>
                    <span className="inline-flex items-center gap-1.5 justify-end">
                      {fmtNum(j.rows_invalid, 0)}
                      {j.rows_invalid > 0 && ['DONE', 'FAILED', 'CANCELLED'].includes(j.status) && (
                        <button type="button" title="Download the error records with the reason (CSV)" aria-label="Download error records" onClick={() => dl(j, 'errors')}
                          className="p-1 rounded text-[#c2410c] hover:bg-orange-50"><Download className="w-3.5 h-3.5" /></button>
                      )}
                    </span>
                    {Object.keys(j.invalid || {}).length > 0 && <span className="block text-[10px] text-slate-500">{Object.entries(j.invalid).map(([k, n]) => `${k} ${n}`).join(' · ')}</span>}
                  </div>
                )}
              />
              <Column
                field="message"
                header="Result"
                sortable
                headerClassName="px-3 py-2 text-left"
                bodyClassName="px-3 py-2 text-xs text-slate-600 min-w-[280px] max-w-[420px]"
                body={(j) => (j.message
                  ? <span className="line-clamp-3" title={j.message}>{j.message}</span>
                  : '—')}
              />
              <Column
                header="Actions"
                headerClassName="px-3 py-2 text-left"
                bodyClassName="px-3 py-2 whitespace-nowrap"
                body={(j) => {
                  const wfm = j.kind === 'WFM';
                  const live = ['UPLOADING', 'QUEUED', 'PROCESSING'].includes(j.status);
                  const run = async (fn, okMsg) => {
                    try { await fn(); toast('success', okMsg, j.file_name); load(); onDone?.(); } catch (e) { toast('error', 'Action failed', e.message); }
                  };
                  return (
                    <div className="flex items-center gap-1">
                      {live && (!(j.status === 'PROCESSING') || wfm) && (
                        <button type="button" title="Cancel this upload" aria-label="Cancel" className="p-1.5 rounded text-slate-600 hover:bg-slate-100"
                          onClick={() => run(() => api.req('DELETE', `/installations/uploads/${j.id}`), 'Cancelled')}><X className="w-4 h-4" /></button>
                      )}
                      {j.status !== 'PROCESSING' && canManage !== false && (
                        <button type="button" title="Delete" aria-label="Delete" className="p-1.5 rounded text-rose-600 hover:bg-rose-50" onClick={() => {
                          if (!window.confirm(`Remove "${j.file_name}" from the list?`)) return;
                          const withData = wfm && j.status === 'DONE' && j.rows_valid > 0
                            && window.confirm(`Also delete the ${fmtNum(j.rows_valid, 0)} installations this file saved?\n\nOK = delete them as well, Cancel = keep the data and remove only the list entry.`);
                          run(() => api.req('POST', `/installations/uploads/${j.id}/remove?with_data=${withData}`), withData ? 'Deleted with its data' : 'Removed');
                        }}><Trash2 className="w-4 h-4" /></button>
                      )}
                    </div>
                  );
                }}
              />
              <Column
                field="created_at"
                header="Uploaded"
                sortable
                headerClassName="px-3 py-2 text-left"
                bodyClassName="px-3 py-2 text-xs text-slate-500 whitespace-nowrap"
                body={(j) => <>{fmtDateTime(j.created_at)}<span className="block">{j.uploaded_by}</span></>}
              />
            </DataTable>
          </div>
        )}
      </Card>
    </div>
  );
}
