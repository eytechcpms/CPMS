import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  X, UploadCloud, FileSpreadsheet, Download, CheckCircle2, AlertTriangle, XCircle, ArrowLeft, History, FileDown,
} from 'lucide-react';
import { Button } from '../ui';
import { SortableTable } from '../ui/sortable';
import { api } from '../../services/api';
import Portal from '../common/Portal';

const STATUS_STYLE = {
  valid: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  warning: 'bg-amber-50 text-amber-700 border-amber-200',
  error: 'bg-rose-50 text-rose-700 border-rose-200',
};
const STATUS_ICON = { valid: CheckCircle2, warning: AlertTriangle, error: XCircle };

function downloadCsv(rows, name) {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const lines = [['Row', 'Employee Code', 'Full name', 'Action', 'Status', 'Type', 'Field', 'Message'].map(esc).join(',')];
  rows.forEach((r) => {
    const issues = [...r.errors.map((i) => ['Error', i]), ...r.warnings.map((i) => ['Warning', i])];
    (issues.length ? issues : [['', { field: '', message: '' }]]).forEach(([t, i]) => {
      lines.push([r.row_number, r.employee_code, r.full_name, r.action, r.status, t, i.field, i.message].map(esc).join(','));
    });
  });
  const url = URL.createObjectURL(new Blob([lines.join('\r\n')], { type: 'text/csv' }));
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

export default function EmployeeImportModal({ open, onClose, onImported }) {
  const [step, setStep] = useState('upload');
  const [file, setFile] = useState(null);
  const [mode, setMode] = useState('upsert');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState(null);
  const [filter, setFilter] = useState('all');
  const [history, setHistory] = useState([]);
  const [drag, setDrag] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setStep('upload'); setFile(null); setPreview(null); setError(''); setFilter('all');
    api.employees.importHistory().then(setHistory).catch(() => setHistory([]));
  }, [open]);

  const rows = useMemo(() => (preview?.rows || []).filter((r) => filter === 'all' || r.status === filter), [preview, filter]);
  if (!open) return null;

  const pick = (f) => {
    if (!f) return;
    if (!/\.(xlsx|xlsm|csv)$/i.test(f.name)) { setError('Only .xlsx or .csv files are supported'); return; }
    setError(''); setFile(f);
  };

  const run = async (commit) => {
    setBusy(true); setError('');
    try {
      const res = await api.employees.importFile(file, { mode, commit });
      setPreview(res);
      setStep(commit ? 'done' : 'preview');
      if (commit && res.committed) onImported(res);
    } catch (e) {
      setError(e.message || 'Import failed');
    } finally {
      setBusy(false);
    }
  };

  const tiles = preview ? [
    ['Rows in File', preview.total_rows, 'text-[#0d2a44]'],
    ['Valid', preview.valid_rows, 'text-emerald-600'],
    ['With Warnings', preview.warning_rows, 'text-amber-600'],
    ['With Errors', preview.error_rows, 'text-rose-600'],
    ['To Create', preview.committed ? preview.created : preview.to_create, 'text-sky-700'],
    ['To Update', preview.committed ? preview.updated : preview.to_update, 'text-indigo-700'],
  ] : [];

  return (
    <Portal>
    <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl border border-slate-200 w-full max-w-5xl max-h-[92vh] flex flex-col overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between gap-3 bg-[#0d2a44] text-white">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-[#f26522] flex items-center justify-center"><FileSpreadsheet className="w-5 h-5" /></div>
            <div>
              <h3 className="font-bold">Bulk Import — Employee Master</h3>
              <p className="text-xs text-slate-300">Upload → validate → review → import</p>
            </div>
          </div>
          <div className="hidden sm:flex items-center gap-1 text-[11px] font-bold">
            {['upload', 'preview', 'done'].map((s, i) => (
              <React.Fragment key={s}>
                <span className={`px-2.5 py-1 rounded-full ${step === s ? 'bg-[#f26522] text-white' : 'bg-white/10 text-slate-300'}`}>{i + 1}. {s === 'upload' ? 'Upload' : s === 'preview' ? 'Validate' : 'Result'}</span>
                {i < 2 && <span className="text-slate-500">›</span>}
              </React.Fragment>
            ))}
          </div>
          <button onClick={onClose} className="p-1.5 rounded-md text-slate-300 hover:text-white hover:bg-white/10" aria-label="Close"><X className="w-5 h-5" /></button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
              <XCircle className="w-4 h-4 mt-0.5 shrink-0" /> {error}
            </div>
          )}

          {step === 'upload' && (
            <>
              <div
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files?.[0]); }}
                onClick={() => inputRef.current?.click()}
                className={`cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition ${drag ? 'border-[#f26522] bg-orange-50' : 'border-slate-300 hover:border-[#f26522] hover:bg-slate-50'}`}>
                <input ref={inputRef} type="file" accept=".xlsx,.xlsm,.csv" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
                <UploadCloud className="w-10 h-10 mx-auto text-[#f26522]" />
                {file ? (
                  <p className="mt-2 text-sm font-bold text-[#0d2a44]">{file.name} <span className="font-normal text-slate-500">({(file.size / 1024).toFixed(1)} KB)</span></p>
                ) : (
                  <p className="mt-2 text-sm text-slate-600"><strong className="text-[#0d2a44]">Click to browse</strong> or drag & drop the filled template</p>
                )}
                <p className="text-xs text-slate-400 mt-1">.xlsx or .csv · first sheet / “Employee Master” sheet · max 5,000 rows</p>
              </div>

              <div className="grid sm:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-200 p-4">
                  <p className="text-xs font-extrabold text-[#0d2a44] mb-2">Import Mode</p>
                  {[
                    ['upsert', 'Create & Update', 'New Employee Codes are created; existing ones are updated.'],
                    ['create_only', 'Create Only', 'Rows whose Employee Code already exists are rejected.'],
                  ].map(([v, l, d]) => (
                    <label key={v} className={`flex items-start gap-2 rounded-lg p-2 cursor-pointer ${mode === v ? 'bg-orange-50' : ''}`}>
                      <input type="radio" name="mode" value={v} checked={mode === v} onChange={() => setMode(v)} className="mt-1 accent-[#f26522]" />
                      <span><span className="text-sm font-bold text-slate-800">{l}</span><br /><span className="text-xs text-slate-500">{d}</span></span>
                    </label>
                  ))}
                </div>
                <div className="rounded-xl border border-slate-200 p-4 bg-slate-50/60">
                  <p className="text-xs font-extrabold text-[#0d2a44] mb-2">Before You Upload</p>
                  <ul className="text-xs text-slate-600 space-y-1 list-disc pl-4">
                    <li>Use the latest template — dropdowns are filled from master data.</li>
                    <li>Mandatory: Employee Code, Full name, State, Work email, Mobile, Company, Department, Designation.</li>
                    <li>Email & mobile must be unique; manager codes must exist or be in the same file.</li>
                    <li>Nothing is saved until you confirm the validated preview.</li>
                  </ul>
                  <Button size="sm" variant="secondary" icon={Download} className="mt-3" onClick={() => api.employees.downloadTemplate()}>Download Template</Button>
                </div>
              </div>

              {history.length > 0 && (
                <div className="rounded-xl border border-slate-200">
                  <p className="px-4 py-2.5 border-b border-slate-100 text-xs font-extrabold text-[#0d2a44] flex items-center gap-2"><History className="w-4 h-4 text-[#f26522]" /> Recent Imports</p>
                  <SortableTable rows={history} rowKey={(h) => h.id} className="w-full text-xs" headClass="text-slate-500 bg-slate-50" thClass="px-4 py-2"
                    initial={{ key: 'imported_at', dir: 'desc' }}
                    cols={[['file_name', 'File'], ['imported_at', 'When'], ['imported_by', 'By'], ['created', 'Created'], ['updated', 'Updated'], ['failed', 'Failed']]}
                    render={(h) => <>
                          <td className="px-4 py-2 font-semibold text-slate-700">{h.file_name}</td>
                          <td className="px-4 py-2 text-slate-500">{new Date(h.imported_at).toLocaleString()}</td>
                          <td className="px-4 py-2">{h.imported_by}</td>
                          <td className="px-4 py-2 text-emerald-700 font-bold">{h.created}</td>
                          <td className="px-4 py-2 text-indigo-700 font-bold">{h.updated}</td>
                          <td className="px-4 py-2 text-rose-700 font-bold">{h.failed}</td>
                    </>} />
                </div>
              )}
            </>
          )}

          {(step === 'preview' || step === 'done') && preview && (
            <>
              {step === 'done' && preview.committed && (
                <div className="flex items-center gap-3 rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3">
                  <CheckCircle2 className="w-6 h-6 text-emerald-600" />
                  <div>
                    <p className="font-bold text-emerald-800">Import Completed</p>
                    <p className="text-xs text-emerald-700">{preview.created} created · {preview.updated} updated · {preview.error_rows} skipped due to errors</p>
                  </div>
                </div>
              )}
              {preview.file_errors?.map((m) => (
                <div key={m} className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"><XCircle className="w-4 h-4 mt-0.5" />{m}</div>
              ))}
              {preview.file_warnings?.map((m) => (
                <div key={m} className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-700"><AlertTriangle className="w-4 h-4 mt-0.5" />{m}</div>
              ))}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {tiles.map(([l, v, c]) => (
                  <div key={l} className="min-w-0 rounded-xl border border-slate-200 px-3 py-2.5">
                    <p className="text-[10px] font-bold text-slate-400 truncate" title={l}>{l}</p>
                    <p className={`text-2xl font-extrabold ${c}`}>{v}</p>
                  </div>
                ))}
              </div>

              {preview.rows.length > 0 && (
                <div className="rounded-xl border border-slate-200 overflow-hidden">
                  <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-slate-100 bg-slate-50">
                    <div className="flex flex-wrap gap-1">
                      {['all', 'error', 'warning', 'valid'].map((f) => (
                        <button key={f} onClick={() => setFilter(f)}
                          className={`px-3 py-1 rounded-full text-xs font-bold ${filter === f ? 'bg-[#0d2a44] text-white' : 'text-slate-600 hover:bg-slate-200'}`}>
                          {f === 'all' ? 'All' : f === 'error' ? 'Errors' : f === 'warning' ? 'Warnings' : 'Valid'}
                          <span className="ml-1 opacity-70">{f === 'all' ? preview.rows.length : preview.rows.filter((r) => r.status === f).length}</span>
                        </button>
                      ))}
                    </div>
                    <Button size="sm" variant="ghost" icon={FileDown} onClick={() => downloadCsv(preview.rows, `validation_report_${preview.file_name}.csv`)}>Validation Report (CSV)</Button>
                  </div>
                  <div className="max-h-[40vh] overflow-y-auto">
                    <SortableTable rows={rows} rowKey={(r) => r.row_number} className="w-full text-xs" stickyHead
                      headClass="bg-white shadow-[0_1px_0_#e2e8f0] text-slate-500" thClass="px-3 py-2"
                      accessors={{ employee: (r) => r.full_name, status: (r) => ({ error: 0, warning: 1, valid: 2 }[r.status]),
                        messages: (r) => r.errors.length * 100 + r.warnings.length || null }}
                      rowProps={() => ({ className: 'align-top' })}
                      cols={[['row_number', 'Row'], ['employee', 'Employee'], ['designation', 'Designation'], ['action', 'Action'], ['status', 'Status'], ['messages', 'Validation Messages']]}
                      render={(r) => {
                          const Icon = STATUS_ICON[r.status];
                          return <>
                              <td className="px-3 py-2 font-mono text-slate-400">{r.row_number}</td>
                              <td className="px-3 py-2"><p className="font-bold text-slate-800">{r.full_name || '—'}</p><p className="font-mono text-slate-500">{r.employee_code || '—'}</p></td>
                              <td className="px-3 py-2 text-slate-600">{r.designation || '—'}</td>
                              <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded font-bold ${r.action === 'create' ? 'bg-sky-50 text-sky-700' : 'bg-indigo-50 text-indigo-700'}`}>{r.action === 'create' ? 'Create' : 'Update'}</span></td>
                              <td className="px-3 py-2"><span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-bold capitalize ${STATUS_STYLE[r.status]}`}><Icon className="w-3 h-3" />{r.status}</span></td>
                              <td className="px-3 py-2 space-y-0.5">
                                {r.errors.map((i, k) => <p key={`e${k}`} className="text-rose-700"><strong className="font-mono text-[10px] uppercase">{i.field}</strong> · {i.message}</p>)}
                                {r.warnings.map((i, k) => <p key={`w${k}`} className="text-amber-700"><strong className="font-mono text-[10px] uppercase">{i.field}</strong> · {i.message}</p>)}
                                {!r.errors.length && !r.warnings.length && <p className="text-emerald-700">Ready to import</p>}
                              </td>
                          </>;
                      }} />
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="px-6 py-3 border-t border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2">
          <div>
            {step === 'preview' && <Button variant="ghost" icon={ArrowLeft} onClick={() => setStep('upload')}>Back</Button>}
          </div>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose}>{step === 'done' ? 'Close' : 'Cancel'}</Button>
            {step === 'upload' && <Button disabled={!file} loading={busy} icon={CheckCircle2} onClick={() => run(false)}>Validate File</Button>}
            {step === 'preview' && (
              <Button disabled={!preview?.valid_rows || preview?.file_errors?.length > 0} loading={busy} icon={UploadCloud} onClick={() => run(true)}>
                Import {preview?.valid_rows || 0} valid row{preview?.valid_rows === 1 ? '' : 's'}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
    </Portal>
  );
}
