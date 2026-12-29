import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Plus, Pencil, Play, Trash2, Copy, Power, Database, Search, Link2, Sigma, FunctionSquare } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, errMap, fmtNum, fmtDateTime } from './common';
import { Paginator } from 'primereact/paginator';
import { SortableTable } from '../ui/sortable';
import Select from '../ui/Select';

const blankApi = { code: '', name: '', description: '', dataset: '', group_by: '', filters: [], measures: [{ name: '', agg: 'SUM', field: '' }] };

function PreviewTable({ rows, measures }) {
  if (!rows) return null;
  if (!rows.length) return <p className="text-xs text-slate-400 py-3">No rows for this definition.</p>;
  const cols = measures.map((m) => m.name).filter(Boolean);
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 max-h-72">
      <SortableTable rows={rows} className="w-full text-xs" stickyHead
        accessors={Object.fromEntries(cols.map((c) => [`m:${c}`, (r) => r.values[c]]))}
        cols={[['period', 'Period'], ['group', 'Group'], ...cols.map((c) => [`m:${c}`, c, 'right']), ['source_rows', 'Rows', 'right']]}
        render={(r) => <>
              <td className="px-2 py-1 whitespace-nowrap">{r.period}</td>
              <td className="px-2 py-1 whitespace-nowrap">{r.group ?? '—'}</td>
              {cols.map((c) => <td key={c} className="px-2 py-1 text-right font-mono">{fmtNum(r.values[c], 4)}</td>)}
              <td className="px-2 py-1 text-right text-slate-400">{r.source_rows}</td>
        </>} />
    </div>
  );
}

function ApiEditor({ initial, lookups, onClose, onSaved, toast }) {
  const editing = Boolean(initial?.id);
  const [f, setF] = useState(() => ({ ...blankApi, ...(initial || {}), group_by: initial?.group_by || '' }));
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(null);
  const [values, setValues] = useState({});
  const ds = lookups.datasets.find((d) => d.key === f.dataset);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); setPreview(null); };
  const setRow = (key, i, patch) => set(key, f[key].map((r, j) => (j === i ? { ...r, ...patch } : r)));

  useEffect(() => {
    if (!ds) return;
    ds.dimensions.forEach((dim) => {
      if (values[`${ds.key}.${dim}`]) return;
      api.req('GET', `/data-apis/datasets/${ds.key}/values?field=${dim}`).then((v) => setValues((s) => ({ ...s, [`${ds.key}.${dim}`]: v }))).catch(() => {});
    });
  }, [ds]); // eslint-disable-line react-hooks/exhaustive-deps

  const body = () => ({ ...f, group_by: f.group_by || null, measures: f.measures.map((m) => (isExpr(m) ? { name: m.name, expr: m.expr || '' } : { name: m.name, agg: m.agg, field: m.agg === 'COUNT' ? null : m.field })) });

  const run = async () => {
    setBusy(true);
    try { setPreview((await api.req('POST', '/data-apis/preview', body())).rows); setErrors({}); }
    catch (e) { setErrors(errMap(e)); toast('error', 'Preview failed', e.message); } finally { setBusy(false); }
  };
  const save = async () => {
    setBusy(true);
    try {
      const saved = editing ? await api.req('PUT', `/data-apis/${initial.code}`, body()) : await api.req('POST', '/data-apis', body());
      onSaved(saved, editing);
    } catch (e) { setErrors(errMap(e)); toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };

  const isExpr = (m) => m.mode === 'expr' || (m.expr !== undefined && !m.agg);
  return (
    <Modal wide title={editing ? `Edit Data API · ${initial.code}` : 'Create Data API'} onClose={onClose}
           footer={<><Btn onClick={onClose}>Cancel</Btn><Btn icon={Play} onClick={run} busy={busy} disabled={!f.dataset}>Try It</Btn><Btn kind="primary" onClick={save} busy={busy}>{editing ? 'Save Changes' : 'Create API'}</Btn></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <Field label="API Code" required error={errors.code} hint="Becomes the endpoint: /data-apis/{code}/data">
            <input value={f.code} disabled={editing} onChange={(e) => set('code', e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '-'))} className={inputCls(errors.code, editing)} placeholder="e.g. mi-plan-actual" />
          </Field>
          <Field label="Name" required error={errors.name} className="md:col-span-2">
            <input value={f.name} onChange={(e) => set('name', e.target.value)} className={inputCls(errors.name)} placeholder="MI plan vs actual by circle" />
          </Field>
        </div>
        <Field label="Description"><input value={f.description || ''} onChange={(e) => set('description', e.target.value)} className={inputCls()} /></Field>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Field label="Source Dataset" required error={errors.dataset} hint={ds ? `Period: ${ds.period_field} (bucketed by month)` : 'Registered source tables only'}>
            <Select value={f.dataset} onChange={(e) => { set('dataset', e.target.value); setF((x) => ({ ...x, dataset: e.target.value, group_by: '', filters: [], measures: [{ name: '', agg: 'SUM', field: '' }] })); }} className={inputCls(errors.dataset)}>
              <option value="">Select dataset…</option>
              {lookups.datasets.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}
            </Select>
          </Field>
          <Field label="Group by (Dimension)" error={errors.group_by} hint="One row per period and group. Leave blank for one row per period.">
            <Select value={f.group_by} onChange={(e) => set('group_by', e.target.value)} className={inputCls(errors.group_by)} disabled={!ds}>
              <option value="">No grouping</option>
              {(ds?.dimensions || []).map((d) => <option key={d} value={d}>{d}</option>)}
            </Select>
          </Field>
        </div>

        <div>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
            <span className="text-[11px] font-bold text-slate-500">Filters</span>
            <Btn small icon={Plus} disabled={!ds} onClick={() => set('filters', [...f.filters, { field: ds.dimensions[0], op: 'eq', value: '' }])}>Add Filter</Btn>
          </div>
          {f.filters.length === 0 && <p className="text-xs text-slate-400">All rows of the dataset.</p>}
          {f.filters.map((r, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,110px)_minmax(0,1fr)_32px] gap-2 mb-1.5">
              <Select value={r.field} onChange={(e) => setRow('filters', i, { field: e.target.value })} className={inputCls(errors[`filters.${i}`])}>
                {[...(ds?.dimensions || []), ...(ds?.fields || [])].map((x) => <option key={x}>{x}</option>)}
              </Select>
              <Select value={r.op} onChange={(e) => setRow('filters', i, { op: e.target.value })} className={inputCls()}>
                {lookups.filter_ops.map((o) => <option key={o} value={o}>{{ eq: '=', ne: '≠', in: 'in (a,b)', gte: '≥', lte: '≤' }[o]}</option>)}
              </Select>
              <input list={`vals-${i}`} value={r.value} onChange={(e) => setRow('filters', i, { value: e.target.value })} className={inputCls(errors[`filters.${i}`])} placeholder="value" />
              <datalist id={`vals-${i}`}>{(values[`${f.dataset}.${r.field}`] || []).map((v) => <option key={v} value={v} />)}</datalist>
              <button onClick={() => set('filters', f.filters.filter((_, j) => j !== i))} aria-label="Remove filter" className="text-rose-500 hover:bg-rose-50 rounded"><Trash2 className="w-4 h-4 mx-auto" /></button>
              {errors[`filters.${i}`] && <p className="col-span-4 text-[11px] text-rose-600">{errors[`filters.${i}`]}</p>}
            </div>
          ))}
        </div>

        <div>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
            <span className="text-[11px] font-bold text-slate-500">Measures (Output Fields)</span>
            <div className="flex gap-1.5">
              <Btn small icon={Sigma} disabled={!ds} onClick={() => set('measures', [...f.measures, { name: '', agg: 'SUM', field: ds.fields[0] }])}>Aggregate</Btn>
              <Btn small icon={FunctionSquare} disabled={!ds} onClick={() => set('measures', [...f.measures, { name: '', mode: 'expr', expr: '' }])}>Formula</Btn>
            </div>
          </div>
          {errors.measures && <p className="text-[11px] text-rose-600 mb-1">{errors.measures}</p>}
          {f.measures.map((m, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,160px)_minmax(0,1fr)_32px] gap-2 mb-1.5 items-start">
              <input value={m.name} onChange={(e) => setRow('measures', i, { name: e.target.value.replace(/[^A-Za-z0-9_]/g, '_') })} className={inputCls(errors[`measures.${i}`])} placeholder="measure_name" />
              {isExpr(m) ? (
                <input value={m.expr || ''} onChange={(e) => setRow('measures', i, { expr: e.target.value, mode: 'expr' })} className={`${inputCls(errors[`measures.${i}`])} font-mono`} placeholder="e.g. safe_div(done, due) * 100 (uses earlier measures)" />
              ) : (
                <div className="grid grid-cols-[minmax(0,110px)_minmax(0,1fr)] gap-2">
                  <Select value={m.agg} onChange={(e) => setRow('measures', i, { agg: e.target.value })} className={inputCls()}>
                    {lookups.aggregations.map((a) => <option key={a}>{a}</option>)}
                  </Select>
                  <Select value={m.field || ''} disabled={m.agg === 'COUNT'} onChange={(e) => setRow('measures', i, { field: e.target.value })} className={inputCls(errors[`measures.${i}`], m.agg === 'COUNT')}>
                    <option value="">field…</option>
                    {(ds?.fields || []).map((x) => <option key={x}>{x}</option>)}
                  </Select>
                </div>
              )}
              <button onClick={() => set('measures', f.measures.filter((_, j) => j !== i))} aria-label="Remove measure" className="text-rose-500 hover:bg-rose-50 rounded h-8"><Trash2 className="w-4 h-4 mx-auto" /></button>
              {errors[`measures.${i}`] && <p className="col-span-3 text-[11px] text-rose-600 -mt-1">{errors[`measures.${i}`]}</p>}
            </div>
          ))}
        </div>
        {preview && <div><p className="text-[11px] font-bold text-slate-500 mb-1.5">Preview ({preview.length} Rows)</p><PreviewTable rows={preview} measures={f.measures} /></div>}
      </div>
    </Modal>
  );
}

/** One row per KPI: which Data API measures its formula reads, with a Call API button that fetches exactly that data. */
function KpiApiTable({ toast }) {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(null);
  const [data, setData] = useState({});
  useEffect(() => { api.req('GET', '/data-apis/by-kpi').then(setRows).catch((e) => { setRows([]); toast('error', 'Could not load', e.message); }); }, [toast]);

  const shown = useMemo(() => (rows || []).filter((r) => `${r.kpi_code} ${r.name} ${r.operands.map((o) => `${o.api} ${o.measure}`).join(' ')}`.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  const [per, setPer] = useState(10);
  const [first, setFirst] = useState(0);
  useEffect(() => { setFirst(0); setOpen(null); }, [q]);
  const start = first >= shown.length ? 0 : first;
  const visible = shown.slice(start, start + per);
  const call = async (r) => {
    if (open === r.kpi_code) { setOpen(null); return; }
    setOpen(r.kpi_code);
    if (data[r.kpi_code]) return;
    const codes = [...new Set(r.operands.map((o) => o.api))];
    try {
      const out = await Promise.all(codes.map((c) => api.req('GET', `/data-apis/${c}/data`).then((d) => ({ api: c, rows: d.rows.slice(-12), measures: r.operands.filter((o) => o.api === c).map((o) => ({ name: o.measure })) }))));
      setData((s) => ({ ...s, [r.kpi_code]: out }));
    } catch (e) { toast('error', 'Call failed', e.message); setOpen(null); }
  };
  const copy = (t) => { navigator.clipboard?.writeText(t); toast('success', 'Endpoint copied'); };

  return (
    <>
      <div className="relative max-w-md">
        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search KPI code, name, API or measure…" className="w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm" aria-label="Search KPIs" />
      </div>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[900px]">
          <thead className="bg-[#0b3558] text-left text-[11px] font-bold uppercase tracking-wide text-white">
            <tr><th className="px-4 py-3">KPI</th><th className="px-4 py-3">Data API and measure</th><th className="px-4 py-3">Formula</th><th className="px-4 py-3 text-right">Data</th></tr>
          </thead>
          <tbody>
            {!rows && <tr><td colSpan={4} className="px-4 py-10 text-center text-slate-400">Loading…</td></tr>}
            {rows && !shown.length && <tr><td colSpan={4} className="px-4 py-10 text-center text-slate-400">No KPIs found.</td></tr>}
            {visible.map((r) => (
              <React.Fragment key={r.kpi_code}>
                <tr className={`border-t border-slate-100 align-top hover:bg-orange-50/40 ${open === r.kpi_code ? 'bg-orange-50/40' : ''}`}>
                  <td className="px-4 py-3 min-w-[220px]">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="font-mono text-xs font-bold text-[#0d2a44]">{r.kpi_code}</span>
                      <span className={`text-[10px] font-bold rounded-full px-1.5 py-0.5 border ${r.status === 'PUBLISHED' ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-500 border-slate-200'}`}>v{r.version_no}{r.status !== 'PUBLISHED' ? ` ${r.status.toLowerCase()}` : ''}</span>
                    </div>
                    <div className="font-semibold text-slate-800 mt-0.5">{r.name}</div>
                  </td>
                  <td className="px-4 py-3">
                    {r.operands.length ? r.operands.map((o) => (
                      <div key={o.name} className="mb-1 last:mb-0 flex flex-wrap items-center gap-1.5">
                        <span className="text-[11px] font-mono rounded-md bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5"><b>{o.name}</b> = {o.api}.{o.measure}</span>
                        {!o.api_active && <span className="text-[10px] font-bold text-rose-600">API inactive</span>}
                        <button onClick={() => copy(o.endpoint)} title={`Copy GET ${o.endpoint}?start=YYYY-MM&end=YYYY-MM`} aria-label="Copy endpoint" className="text-slate-400 hover:text-[#f26522]"><Copy className="w-3 h-3" /></button>
                      </div>
                    )) : <span className="text-xs text-slate-400 italic">{r.source_mode === 'ROLLUP' ? 'Roll-up of its child KPIs' : 'No data source set'}</span>}
                  </td>
                  <td className="px-4 py-3 text-xs font-mono text-slate-700 [overflow-wrap:anywhere]">
                    {r.actual_formula ? <div><span className="font-sans font-bold text-slate-400">Actual </span>{r.actual_formula}</div> : null}
                    {r.plan_formula ? <div className="mt-0.5"><span className="font-sans font-bold text-slate-400">Plan </span>{r.plan_formula}</div> : null}
                    {!r.actual_formula && !r.plan_formula && <span className="text-slate-400">—</span>}
                  </td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    <Btn small kind={open === r.kpi_code ? 'dark' : 'secondary'} icon={Play} disabled={!r.operands.length} title={r.operands.length ? '' : 'This KPI reads no Data API'} onClick={() => call(r)}>{open === r.kpi_code ? 'Hide Data' : 'Call API'}</Btn>
                  </td>
                </tr>
                {open === r.kpi_code && (
                  <tr className="bg-slate-50"><td colSpan={4} className="px-4 py-3 space-y-3">
                    {!data[r.kpi_code] ? <p className="text-xs text-slate-400">Calling…</p> : data[r.kpi_code].map((d) => (
                      <div key={d.api}><p className="text-[11px] font-bold text-slate-500 mb-1">{d.api}</p><PreviewTable rows={d.rows} measures={d.measures} /></div>
                    ))}
                  </td></tr>
                )}
              </React.Fragment>
            ))}
          </tbody>
        </table>
        </div>
        {shown.length > 10 && (
          <div className="app-table">
            {/* the app's standard pager: 5 page numbers around the current page, so a long list never shows every page */}
            <Paginator first={start} rows={per} totalRecords={shown.length} rowsPerPageOptions={[10, 20, 50, 100]} pageLinkSize={5}
                       template="CurrentPageReport RowsPerPageDropdown PrevPageLink PageLinks NextPageLink"
                       currentPageReportTemplate="{first}–{last} of {totalRecords} KPIs"
                       onPageChange={(e) => { setFirst(e.first); setPer(e.rows); setOpen(null); }} />
          </div>
        )}
      </div>
    </>
  );
}

export default function DataApis() {
  const [view, setView] = useState('kpi');
  const [lookups, setLookups] = useState(null);
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState('');
  const [editor, setEditor] = useState(null);
  const [open, setOpen] = useState(null);
  const [sample, setSample] = useState({});
  const [toast, toasts] = useToasts();

  const load = useCallback(() => api.req('GET', '/data-apis').then(setRows).catch((e) => toast('error', 'Could not load Data APIs', e.message)), [toast]);
  useEffect(() => { api.req('GET', '/data-apis/lookups').then(setLookups).catch((e) => toast('error', 'Could not load', e.message)); load(); }, [load, toast]);

  const shown = useMemo(() => rows.filter((r) => `${r.code} ${r.name} ${r.dataset}`.toLowerCase().includes(q.toLowerCase())), [rows, q]);

  const tryEndpoint = async (r) => {
    setOpen(open === r.code ? null : r.code);
    if (sample[r.code]) return;
    try { setSample((s) => ({ ...s, [r.code]: null })); const d = await api.req('GET', `/data-apis/${r.code}/data`); setSample((s) => ({ ...s, [r.code]: d.rows.slice(-12) })); }
    catch (e) { toast('error', 'Call failed', e.message); }
  };
  const toggle = async (r) => {
    try { await api.req('PATCH', `/data-apis/${r.code}/active?active=${!r.is_active}`); toast('success', r.is_active ? 'API deactivated' : 'API activated', r.code); load(); }
    catch (e) { toast('error', 'Not changed', e.message); }
  };

  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-md border border-slate-300 bg-white p-0.5" role="tablist" aria-label="Data APIs view">
          {[['kpi', 'By KPI'], ['api', 'By Data API']].map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => setView(k)}
                    className={`text-xs font-bold px-3 py-1.5 rounded ${view === k ? 'bg-[#0b3558] text-white' : 'text-slate-600 hover:bg-slate-50'}`}>{l}</button>
          ))}
        </div>
        {view === 'api' && lookups?.can_manage && <Btn kind="primary" icon={Plus} onClick={() => setEditor({})}>Create Data API</Btn>}
      </div>

      <div className="flex items-center gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Database className="w-4 h-4 shrink-0" />
        <span className="min-w-0">Data flow: <b>Source table</b> → <b>Data API</b> (measures per month / group) → <b>KPI formula</b> (operands) → <b>Engine</b> → Scorecard plan / actual / achievement.</span>
      </div>

      {view === 'kpi' && <KpiApiTable toast={toast} />}

      {view === 'api' && <><div className="relative max-w-md">
        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search API code, name or dataset…" className="w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm" aria-label="Search Data APIs" />
      </div>

      <div className="space-y-3">
        {shown.map((r) => (
          <Card key={r.code}>
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-sm font-bold text-[#0d2a44]">{r.code}</span>
                  <span className={`text-[10px] font-bold rounded-full px-2 py-0.5 border ${r.is_active ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-500 border-slate-300'}`}>{r.is_active ? 'Active' : 'Inactive'}</span>
                  <span className="text-sm font-semibold text-slate-700">{r.name}</span>
                </div>
                <p className="text-xs text-slate-500 mt-0.5 break-words">{r.dataset_label}{r.group_by ? ` · grouped by ${r.group_by}` : ''}{r.filters.length ? ` · ${r.filters.map((x) => `${x.field} ${x.op} ${x.value}`).join(', ')}` : ''}</p>
                <div className="flex flex-wrap gap-1.5 mt-1.5">
                  {r.measures.map((m) => (
                    <span key={m.name} className="max-w-full text-[11px] font-mono rounded bg-slate-100 border border-slate-200 px-1.5 py-0.5 [overflow-wrap:anywhere]" title={m.expr || `${m.agg}(${m.field || '*'})`}>
                      {m.name} = {m.expr || `${m.agg}(${m.field || '*'})`}
                    </span>
                  ))}
                </div>
                <p className="text-[11px] text-slate-500 mt-1.5 flex items-center gap-1 min-w-0"><Link2 className="w-3 h-3 shrink-0" />
                  <code className="min-w-0 bg-slate-50 px-1 rounded [overflow-wrap:anywhere]">GET {r.endpoint}?start=YYYY-MM&amp;end=YYYY-MM</code>
                  <button onClick={() => { navigator.clipboard?.writeText(r.endpoint); toast('success', 'Endpoint copied'); }} aria-label="Copy endpoint" className="p-0.5 hover:text-[#f26522]"><Copy className="w-3 h-3" /></button>
                </p>
                <p className="text-[11px] text-slate-500 mt-1 break-words">Used by: {r.used_by.length ? r.used_by.map((u) => `${u.kpi_code} v${u.version_no}`).join(', ') : <span className="italic">not used yet</span>}</p>
              </div>
              <div className="flex flex-wrap gap-1.5 shrink-0">
                <Btn small icon={Play} onClick={() => tryEndpoint(r)}>{open === r.code ? 'Hide Data' : 'Call API'}</Btn>
                {lookups?.can_manage && <Btn small icon={Pencil} onClick={() => setEditor(r)}>Edit</Btn>}
                {lookups?.can_manage && <Btn small icon={Power} onClick={() => toggle(r)}>{r.is_active ? 'Deactivate' : 'Activate'}</Btn>}
              </div>
            </div>
            {open === r.code && <div className="mt-3">{sample[r.code] ? <PreviewTable rows={sample[r.code]} measures={r.measures} /> : <p className="text-xs text-slate-400">Calling…</p>}</div>}
            <p className="text-[10px] text-slate-400 mt-2">Updated {fmtDateTime(r.updated_at)} by {r.updated_by || '—'}</p>
          </Card>
        ))}
        {!shown.length && <p className="text-sm text-slate-400 text-center py-10">No Data APIs found.</p>}
      </div></>}

      {editor && lookups && (
        <ApiEditor initial={editor.id ? editor : null} lookups={lookups} toast={toast} onClose={() => setEditor(null)}
                   onSaved={(a, editing) => { setEditor(null); toast('success', editing ? 'Data API updated' : 'Data API created', a.endpoint); setSample({}); load(); }} />
      )}
      {toasts}
    </div>
  );
}
