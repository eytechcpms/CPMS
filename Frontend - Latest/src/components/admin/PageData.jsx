import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Upload, Download, Trash2, Search, Info } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, inputCls, useToasts, fmtDateTime } from '../kpilib/common';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';

/**
 * Setup › Page data: the stored answers of the DK pages that have no live source in the system yet.
 * Each page shows sample data until someone uploads its JSON file here. Admins can upload any page for all projects or
 * one project; a CPM / EH can upload the field pages (forward plan, hindrances, recognition, money...) of a project
 * they lead. Removing an upload brings the sample back.
 */
const kb = (n) => (n == null ? '—' : n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`);

export default function PageData() {
  const [toast, toasts] = useToasts();
  const [data, setData] = useState(null);
  const [q, setQ] = useState('');
  const [onlyUploads, setOnlyUploads] = useState(false);
  const [target, setTarget] = useState({ name: '', tender_no: '' });
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);

  const load = useCallback(() => api.req('GET', '/dk-data').then((d) => {
    setData(d);
    setTarget((t) => (t.tender_no || d.admin ? t : { ...t, tender_no: d.projects[0] || '' }));
  }).catch((e) => toast('error', 'Could not load page data', e.message)), [toast]);
  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (data?.items || []).filter((r) => (!onlyUploads || r.source === 'UPLOAD')
      && (!s || r.name.includes(s) || (r.tender_no || '').toLowerCase().includes(s)));
  }, [data, q, onlyUploads]);

  const download = async (r) => {
    try {
      const d = await api.req('GET', `/dk-data/item?name=${encodeURIComponent(r.name)}${r.tender_no ? `&tender_no=${encodeURIComponent(r.tender_no)}` : ''}`);
      const blob = new Blob([JSON.stringify(d.payload, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${r.name.replace(/\//g, '_')}${r.tender_no ? `_${r.tender_no}` : ''}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e) { toast('error', 'Download failed', e.message); }
  };

  const upload = async (file) => {
    if (!file) return;
    const name = target.name.trim().toLowerCase().replace(/\.json$/, '');
    if (!name) { toast('error', 'Choose the page first', 'Pick a page name, then the file.'); return; }
    setBusy(true);
    try {
      const payload = JSON.parse(await file.text());
      const r = await api.req('PUT', '/dk-data/item', { name, tender_no: target.tender_no || null, payload, notes: `File ${file.name}` });
      toast('success', 'Uploaded', `${r.name}${r.tender_no ? ` · ${r.tender_no}` : ' · all projects'} (${kb(r.size)})`);
      load();
    } catch (e) {
      toast('error', 'Upload failed', e instanceof SyntaxError ? 'The file is not valid JSON.' : e.message);
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const remove = async (r) => {
    if (!window.confirm(`Remove the upload for ${r.name}${r.tender_no ? ` (${r.tender_no})` : ''}? The page shows the sample again.`)) return;
    try {
      await api.req('DELETE', `/dk-data/item?name=${encodeURIComponent(r.name)}${r.tender_no ? `&tender_no=${encodeURIComponent(r.tender_no)}` : ''}`);
      toast('success', 'Upload removed');
      load();
    } catch (e) { toast('error', 'Could not remove', e.message); }
  };

  const names = useMemo(() => [...new Set((data?.items || []).map((r) => r.name))].sort(), [data]);

  return (
    <div className="space-y-4">
      {toasts}
      <Card title="Upload Page Data" icon={Upload}>
        <div className="p-4 space-y-3">
          <p className="text-sm text-slate-600 flex gap-2 break-words"><Info className="w-4 h-4 mt-0.5 shrink-0 text-slate-400" />
            Pages without a live source show sample data. Download a page&apos;s file, fill in your figures and upload it back.
            {data && !data.admin && ' You can upload the field pages of the projects you lead.'}
          </p>
          <div className="grid gap-3 sm:grid-cols-3 items-end">
            <Field label="Page" required>
              <input list="dk-page-names" className={inputCls()} value={target.name} placeholder="e.g. hindrances"
                     onChange={(e) => setTarget({ ...target, name: e.target.value })} />
              <datalist id="dk-page-names">{(data?.admin ? names : data?.field_pages || []).map((n) => <option key={n} value={n} />)}</datalist>
            </Field>
            <Field label="Project">
              <Select className={inputCls()} value={target.tender_no} onChange={(e) => setTarget({ ...target, tender_no: e.target.value })}>
                {data?.admin && <option value="">All projects</option>}
                {(data?.projects || []).map((t) => <option key={t} value={t}>{t}</option>)}
              </Select>
            </Field>
            <div>
              <input ref={fileRef} type="file" accept=".json,application/json" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
              <Btn kind="primary" icon={Upload} busy={busy} disabled={busy || !data} onClick={() => fileRef.current?.click()}>Choose JSON File</Btn>
            </div>
          </div>
        </div>
      </Card>

      <Card title={`Stored Page Data${data ? ` (${rows.length})` : ''}`}
            actions={(
              <div className="flex flex-wrap items-center gap-3">
                <label className="text-xs text-slate-600 flex items-center gap-1">
                  <input type="checkbox" checked={onlyUploads} onChange={(e) => setOnlyUploads(e.target.checked)} /> Uploads Only
                </label>
                <div className="relative w-full sm:w-auto">
                  <Search className="w-3.5 h-3.5 absolute left-2 top-2 text-slate-400" />
                  <input className={`${inputCls()} pl-7 w-full sm:w-48`} placeholder="Search pages" value={q} onChange={(e) => setQ(e.target.value)} />
                </div>
              </div>
            )}>
        {!data ? <p className="p-6 text-sm text-slate-500 text-center">Loading…</p> : (
          <DataTable value={rows} className="text-sm" label="files" emptyMessage="Nothing matches.">
            <Column header="Page" sortable field="name" headerClassName="px-3" bodyClassName="px-3 py-1.5 font-mono text-xs" body={(r) => (
              <button type="button" className="hover:underline" onClick={() => setTarget({ name: r.name, tender_no: r.tender_no || (data.admin ? '' : target.tender_no) })}>{r.name}</button>
            )} />
            <Column header="Project" sortable field="tender_no" headerClassName="px-3" bodyClassName="px-3 py-1.5" body={(r) => r.tender_no || 'All projects'} />
            <Column header="Data" sortable field="source" headerClassName="px-3" bodyClassName="px-3 py-1.5" body={(r) => (
              <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${r.source === 'UPLOAD' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'}`}>
                {r.source === 'UPLOAD' ? 'Uploaded' : 'Sample'}
              </span>
            )} />
            <Column header="Size" sortable field="size" alignHeader="right" headerClassName="px-3 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums" body={(r) => kb(r.size)} />
            <Column header="By" sortable field="uploaded_by" headerClassName="px-3" bodyClassName="px-3 py-1.5 text-slate-600" body={(r) => r.uploaded_by || '—'} />
            <Column header="Updated" sortable field="updated_at" headerClassName="px-3" bodyClassName="px-3 py-1.5 text-slate-600" body={(r) => fmtDateTime(r.updated_at)} />
            <Column header="" bodyClassName="px-3 py-1.5 whitespace-nowrap text-right" body={(r) => (
              <>
                <Btn small icon={Download} onClick={() => download(r)}>File</Btn>{' '}
                {r.source === 'UPLOAD' && <Btn small icon={Trash2} onClick={() => remove(r)}>Remove</Btn>}
              </>
            )} />
          </DataTable>
        )}
      </Card>
    </div>
  );
}
