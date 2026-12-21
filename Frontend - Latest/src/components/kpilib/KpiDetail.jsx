import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft, Save, Send, CheckCircle2, Undo2, XCircle, GitBranch, RefreshCw, PauseCircle, Archive, MessageSquarePlus,
  Trash2, Plus, Play, FlaskConical, Calculator, Layers, FileText, History, AlertTriangle, GitCompare, Activity, Inbox,
  Pencil, Lock, ShieldCheck, Info,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, StatusChip, inputCls, errMap, fmtNum, fmtDate, fmtDateTime } from './common';
import { ConfirmDialog } from '../checkins/ui';
import { SortableTable } from '../ui/sortable';
import { DataTable, Column } from '../ui/DataTable';
import Select from '../ui/Select';
import { titleCase } from '../../lib/titleCase';
import { desigCode } from '../../lib/designation';

const TABS = [
  ['definition', 'Definition', FileText], ['calculation', 'Calculation & Sources', Calculator], ['aggregation', 'Frequency & Aggregation', Layers],
  ['tests', 'Formula Tests', FlaskConical], ['results', 'Preview & Results', Activity], ['impact', 'Impact', AlertTriangle],
  ['audit', 'Audit', History], ['requests', 'Change Requests', Inbox],
];
const PAYLOAD_KEYS = ['name', 'definition', 'unit', 'category', 'owner_id', 'frequency', 'effective_from', 'source_mode', 'operands',
  'plan_mode', 'plan_constant', 'plan_formula', 'actual_formula', 'precision', 'rounding', 'missing_data_rule', 'zero_denominator_rule',
  'direction', 'polarity_type', 'lower_limit', 'upper_limit', 'floor_value', 'cap_value', 'boundary_inclusive',
  'horizontal_aggregation', 'vertical_aggregation', 'parent_code', 'contribution_pct', 'in_scorecard', 'remarks'];

const toRows = (ops) => Object.entries(ops || {}).map(([name, o]) => ({ name, api: o.api || '', measure: o.measure || '', group: o.group || '', rollup: o.rollup || 'SUM' }));
const toOps = (rows) => Object.fromEntries(rows.filter((r) => r.name).map((r) => [r.name, { api: r.api, measure: r.measure, ...(r.group ? { group: r.group } : {}), rollup: r.rollup || 'SUM' }]));

function Display({ value }) {
  return <div className="min-h-[34px] rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-sm text-slate-700 break-words">{value === null || value === undefined || value === '' ? <span className="text-slate-400">—</span> : String(value)}</div>;
}

export default function KpiDetail({ code, lookups, onBack, toast, onChanged }) {
  const [data, setData] = useState(null);
  const [versionId, setVersionId] = useState(null);
  const [form, setForm] = useState(null);
  const [opRows, setOpRows] = useState([]);
  const [errors, setErrors] = useState({});
  const [tab, setTab] = useState('definition');
  const [busy, setBusy] = useState(false);
  const [modal, setModal] = useState(null); // {type, ...}
  const [preview, setPreview] = useState(null);
  const [impact, setImpact] = useState(null);
  const [crs, setCrs] = useState([]);
  const [dirty, setDirty] = useState(false);

  const load = useCallback(async (vid) => {
    try {
      const d = await api.req('GET', `/kpi-library/kpis/${encodeURIComponent(code)}${vid ? `?version_id=${vid}` : ''}`);
      setData(d);
      setVersionId(d.selected.id);
      setForm({ ...d.selected });
      setOpRows(toRows(d.selected.operands));
      setErrors({});
      setDirty(false);
      setPreview(null);
      setImpact(null);
    } catch (e) { toast('error', 'Could not open KPI', e.message); onBack(); }
  }, [code, toast, onBack]);
  const loadCrs = useCallback(() => api.req('GET', `/kpi-library/kpis/${encodeURIComponent(code)}/change-requests`).then(setCrs).catch(() => {}), [code]);
  useEffect(() => { load(); loadCrs(); }, [load, loadCrs]);
  useEffect(() => {
    if (tab === 'impact' && versionId && !impact) api.req('GET', `/kpi-library/versions/${versionId}/impact`).then(setImpact).catch((e) => toast('error', 'Impact failed', e.message));
  }, [tab, versionId, impact, toast]);

  const sel = data?.selected;
  const editable = Boolean(data?.actions.edit);
  const perms = lookups.permissions;
  const issuesByField = useMemo(() => {
    const m = {};
    (data?.readiness?.issues || []).forEach((i) => { if (!m[i.field]) m[i.field] = i.message; });
    return m;
  }, [data]);
  const err = (k) => errors[k] || (editable ? issuesByField[k] : undefined);
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setDirty(true); setErrors((e) => ({ ...e, [k]: undefined })); };
  const apiByCode = Object.fromEntries(lookups.data_apis.map((a) => [a.code, a]));
  const opUp = (i, patch) => { setOpRows((rows) => rows.map((x, j) => (j === i ? { ...x, ...patch } : x))); setDirty(true); };

  const act = async (fn, ok, { reload = true, keepTab } = {}) => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast('success', ok);
      if (r && r.selected) { setData(r); setVersionId(r.selected.id); setForm({ ...r.selected }); setOpRows(toRows(r.selected.operands)); setDirty(false); setImpact(null); }
      else if (reload) await load(versionId);
      if (!keepTab) setModal(null);
      onChanged?.();
      return r || true;
    } catch (e) {
      setErrors(errMap(e));
      toast('error', 'Action not completed', e.errors?.length ? e.errors.map((x) => x.message).slice(0, 3).join(' · ') : e.message);
      return false;
    } finally { setBusy(false); }
  };

  const payload = () => Object.fromEntries(PAYLOAD_KEYS.map((k) => [k, k === 'operands' ? toOps(opRows) : form[k] === '' ? null : form[k]]));
  const saveDraft = () => act(() => api.req('PUT', `/kpi-library/versions/${versionId}`, payload()), 'Draft saved');

  if (!data || !form) return <div className="p-10 text-center text-sm text-slate-500">Loading KPI…</div>;

  const input = (k, props = {}) => (editable
    ? <input value={form[k] ?? ''} onChange={(e) => set(k, e.target.value)} className={inputCls(err(k))} {...props} />
    : <Display value={form[k]} />);
  const select = (k, options, props = {}) => (editable ? (
    <Select value={form[k] ?? ''} onChange={(e) => set(k, e.target.value)} className={inputCls(err(k))} {...props}>
      <option value="">Select…</option>
      {options.map((o) => (typeof o === 'string' ? <option key={o} value={o}>{o}</option> : <option key={o.code ?? o.id} value={o.code ?? o.id}>{o.label ?? o.name}</option>))}
    </Select>
  ) : <Display value={(options.find((o) => (o.code ?? o.id ?? o) === form[k])?.label) || (options.find((o) => (o.id) === form[k])?.name) || form[k]} />);
  const operandNames = opRows.map((r) => r.name).filter(Boolean);

  return (
    <div className="p-4 sm:p-6 space-y-4">
      {/* Header */}
      <div className="flex flex-col xl:flex-row xl:items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <button onClick={() => (dirty ? setModal({ type: 'leave' }) : onBack())} className="mt-1 p-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50" aria-label="Back to KPI Library"><ArrowLeft className="w-4 h-4" /></button>
          <div className="min-w-0">
            <p className="text-[11px] font-bold text-slate-400 break-words">KPI Library · {data.kpi_code}</p>
            <h1 className="text-xl font-extrabold text-[#0d2a44] break-words">{sel.name}</h1>
            <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-slate-600">
              <StatusChip status={sel.status} />
              <span>v{sel.version_no}</span>
              <span>Effective {fmtDate(sel.effective_from)}{sel.effective_to ? ` → ${fmtDate(sel.effective_to)}` : ''}</span>
              {sel.owner_name && <span>Owner <b>{sel.owner_name}</b></span>}
              {sel.reviewer && <span>Checker <b>{sel.reviewer}</b></span>}
              {sel.publication_ref && <span className="font-mono text-[10px] text-slate-400">{sel.publication_ref}</span>}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 xl:justify-end">
          {data.actions.edit && <Btn kind="dark" icon={Save} onClick={saveDraft} busy={busy} disabled={!dirty}>Save Draft</Btn>}
          {data.actions.submit && <Btn kind="primary" icon={Send} disabled={dirty || !data.readiness?.ready} title={dirty ? 'Save first' : data.readiness?.ready ? 'Submit for review' : 'Resolve the readiness issues first'} onClick={() => setModal({ type: 'submit', reviewer_id: '' })}>Submit for Review</Btn>}
          {data.actions.decide && <>
            <Btn kind="success" icon={CheckCircle2} onClick={() => setModal({ type: 'decide', decision: 'APPROVE', remarks: '' })}>Approve</Btn>
            <Btn icon={Undo2} onClick={() => setModal({ type: 'decide', decision: 'RETURN', remarks: '' })}>Return</Btn>
            <Btn kind="danger" icon={XCircle} onClick={() => setModal({ type: 'decide', decision: 'REJECT', remarks: '' })}>Reject</Btn>
          </>}
          {data.actions.self_review && <span className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-md px-2 py-1.5 flex items-center gap-1"><ShieldCheck className="w-3.5 h-3.5" /> Awaiting Independent Checker</span>}
          {data.actions.create_revision && <Btn icon={GitBranch} onClick={() => setModal({ type: 'revision', revision_reason: '', effective_from: '' })}>Create Revision</Btn>}
          {data.actions.publish_retry && <Btn kind="primary" icon={RefreshCw} onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/publish`), 'Publication retried')}>Retry Publication</Btn>}
          {data.actions.recalculate && <Btn icon={RefreshCw} busy={busy} onClick={() => act(() => api.req('POST', `/kpi-library/kpis/${encodeURIComponent(code)}/recalculate`), 'Recalculated from source data')}>Recalculate</Btn>}
          {data.actions.request_lifecycle && <Btn icon={PauseCircle} onClick={() => setModal({ type: 'lifecycle', action: 'SUSPEND', reason: '', effective_date: '', reviewer_id: '' })}>Suspend / Retire</Btn>}
          {data.actions.decide_lifecycle && <Btn kind="primary" icon={Archive} onClick={() => setModal({ type: 'lifecycle_decide', remarks: '' })}>Review {titleCase(sel.lifecycle_action?.toLowerCase() || '')} Request</Btn>}
          {data.actions.request_change && sel.status !== 'DRAFT' && <Btn icon={MessageSquarePlus} onClick={() => setModal({ type: 'cr', reason: '', reporting_period: '', evidence: '' })}>Request Change</Btn>}
          {data.actions.discard && <Btn kind="danger" icon={Trash2} onClick={() => setModal({ type: 'discard' })}>Discard Draft</Btn>}
        </div>
      </div>

      {/* Banners */}
      {sel.status === 'APPROVED' && <Banner tone="sky" icon={Info}>Approved and scheduled. It becomes selectable on <b>{fmtDate(sel.effective_from)}</b> and is published automatically.</Banner>}
      {sel.publication_error && <Banner tone="rose" icon={AlertTriangle}>Publication failed ({sel.publication_ref}): {sel.publication_error}</Banner>}
      {['RETURNED', 'REJECTED'].includes(sel.status) && sel.decision_remarks && <Banner tone="amber" icon={Undo2}>{sel.status === 'RETURNED' ? 'Returned' : 'Rejected'} by {sel.reviewer}: “{sel.decision_remarks}”</Banner>}
      {sel.lifecycle_status === 'PENDING' && <Banner tone="amber" icon={PauseCircle}>{sel.lifecycle_action} requested by {sel.lifecycle_requested_by} effective {fmtDate(sel.lifecycle_effective)}: {sel.lifecycle_reason}</Banner>}
      {!editable && ['PUBLISHED', 'SUPERSEDED', 'SUSPENDED', 'RETIRED'].includes(sel.status) && <Banner tone="slate" icon={Lock}>This version is read-only. {data.actions.create_revision ? 'Use Create revision to propose an effective-dated change.' : ''}</Banner>}

      {/* Versions */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-bold text-slate-400">Versions</span>
        {data.versions.map((v) => (
          <button key={v.id} onClick={() => (dirty ? setModal({ type: 'leave', next: v.id }) : load(v.id))}
                  className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${v.id === versionId ? 'border-[#f26522] bg-orange-50' : 'border-slate-200 bg-white hover:bg-slate-50'}`}>
            <b>v{v.version_no}</b><StatusChip status={v.status} small /><span className="text-[10px] text-slate-400">{fmtDate(v.effective_from)}</span>
          </button>
        ))}
        {data.versions.length > 1 && <Btn small icon={GitCompare} onClick={() => setModal({ type: 'compare', a: data.versions[data.versions.length - 2].id, b: data.versions[data.versions.length - 1].id, rows: null })}>Compare</Btn>}
      </div>

      {/* Readiness */}
      {editable && data.readiness && (
        <div className={`rounded-xl border px-4 py-3 ${data.readiness.ready ? 'border-emerald-200 bg-emerald-50' : 'border-amber-200 bg-amber-50'}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={`text-sm font-bold ${data.readiness.ready ? 'text-emerald-800' : 'text-amber-800'}`}>
              {data.readiness.ready ? 'Ready for submission' : `${data.readiness.issues.filter((i) => i.severity === 'ERROR').length} item(s) block submission`}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {data.readiness.tests.map((t) => <span key={t.type} className={`text-[10px] font-bold rounded-full px-2 py-0.5 border ${t.passed ? 'bg-emerald-100 text-emerald-800 border-emerald-200' : 'bg-white text-amber-800 border-amber-300'}`}>{t.passed ? '✓' : '•'} {t.label} Test</span>)}
            </div>
          </div>
          {data.readiness.issues.length > 0 && (
            <ul className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-0.5 text-xs">
              {data.readiness.issues.map((i, n) => <li key={n} className={i.severity === 'ERROR' ? 'text-rose-700' : 'text-amber-700'}>{i.severity === 'ERROR' ? '✕' : '!'} {i.message}</li>)}
            </ul>
          )}
        </div>
      )}

      {/* Tabs */}
      <div className="app-tabs" role="tablist" aria-label="KPI sections">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className="app-tab">
            <Icon className="w-4 h-4" />{l}{k === 'tests' && data.tests.length > 0 && <span className="app-tab-n">{data.tests.length}</span>}
            {k === 'requests' && crs.filter((c) => c.status === 'OPEN').length > 0 && <span className="app-tab-n hot">{crs.filter((c) => c.status === 'OPEN').length}</span>}
          </button>
        ))}
      </div>

      {tab === 'definition' && (
        <Card title="KPI Definition" icon={FileText}>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Field label="KPI Code" hint="Stable identifier across versions"><Display value={data.kpi_code} /></Field>
            <Field label="KPI Name" required error={err('name')} className="md:col-span-2">{input('name')}</Field>
            <Field label="Definition" required error={err('definition')} className="md:col-span-3">
              {editable ? <textarea rows={2} value={form.definition ?? ''} onChange={(e) => set('definition', e.target.value)} className={inputCls(err('definition'))} /> : <Display value={form.definition} />}
            </Field>
            <Field label="UOM" required error={err('unit')}>{select('unit', lookups.units)}</Field>
            <Field label="Category" required error={err('category')}>{select('category', lookups.categories)}</Field>
            <Field label="KPI Owner (Accountable)" required error={err('owner_id')} hint="Engine results are written to this person's scorecard">
              {editable ? (
                <Select value={form.owner_id ?? ''} onChange={(e) => set('owner_id', e.target.value)} className={inputCls(err('owner_id'))}>
                  <option value="">Select owner…</option>
                  {lookups.people.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.employee_code}{p.designation_code ? ` · ${desigCode(p.designation_code)}` : ''}</option>)}
                </Select>
              ) : <Display value={sel.owner_name} />}
            </Field>
            <Field label="Proposed Effective Date" required error={err('effective_from')}>{input('effective_from', { type: 'date' })}</Field>
            <Field label="In Scorecard">
              {editable ? (
                <Select value={form.in_scorecard ? 'Y' : 'N'} onChange={(e) => set('in_scorecard', e.target.value === 'Y')} className={inputCls()}>
                  <option value="Y">Yes – scored</option><option value="N">No – supporting KPI</option>
                </Select>
              ) : <Display value={form.in_scorecard ? 'Yes' : 'No'} />}
            </Field>
            {(form.revision_reason || sel.version_no > 1) && <Field label="Revision Reason"><Display value={form.revision_reason} /></Field>}
            {perms.full_scope && (
              <Field label="Remarks" hint="Notes only — remarks never override calculations, validations or workflow" className="md:col-span-3">
                {editable ? <input value={form.remarks ?? ''} onChange={(e) => set('remarks', e.target.value)} className={inputCls()} /> : <Display value={form.remarks} />}
              </Field>
            )}
          </div>
        </Card>
      )}

      {tab === 'calculation' && (
        <div className="space-y-4">
          <Card title="Sources & Operands" icon={Calculator}
                actions={editable && form.source_mode !== 'ROLLUP' && <Btn small icon={Plus} onClick={() => { setOpRows((r) => [...r, { name: '', api: '', measure: '', group: '', rollup: 'SUM' }]); setDirty(true); }}>Add Operand</Btn>}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
              <Field label="Source Mode" required error={err('source_mode')} hint="Formula over Data APIs, or roll-up of child KPIs">
                {select('source_mode', [{ code: 'FORMULA', label: 'Formula over Data APIs' }, { code: 'ROLLUP', label: 'Roll-up of child KPIs' }])}
              </Field>
              {form.source_mode === 'ROLLUP' && <Field label="Child KPIs" className="md:col-span-2"><Display value={data.children.join(', ') || 'None yet — set Parent KPI on the children'} /></Field>}
            </div>
            {form.source_mode !== 'ROLLUP' && (
              <>
                {err('operands') && <p className="text-[11px] text-rose-600 mb-2">{err('operands')}</p>}
                <div className="overflow-x-auto">
                  <DataTable value={opRows.map((r, i) => ({ ...r, __i: i }))} dataKey="__i" pageSize={0} label="operands" tableClassName="w-full text-sm min-w-[760px]"
                             emptyMessage={<span className="text-xs text-slate-400">No operands mapped. Add one per value the formula needs.</span>}>
                    <Column header="Operand Name" sortable field="name" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => (editable ? <input value={r.name} onChange={(e) => opUp(r.__i, { name: e.target.value.replace(/[^A-Za-z0-9_]/g, '_') })} className={`${inputCls()} font-mono`} placeholder="mi_actual" /> : <code className="font-bold">{r.name}</code>)} />
                    <Column header="Data API" sortable field="api" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => {
                              const a = apiByCode[r.api];
                              return editable ? (
                                <Select value={r.api} onChange={(e) => opUp(r.__i, { api: e.target.value, measure: '' })} className={inputCls(!a && r.api)}>
                                  <option value="">Select API…</option>
                                  {lookups.data_apis.map((x) => <option key={x.code} value={x.code}>{x.code}</option>)}
                                </Select>) : <code>{r.api}</code>;
                            }} />
                    <Column header="Measure" sortable field="measure" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => {
                              const a = apiByCode[r.api];
                              return editable ? (
                                <Select value={r.measure} onChange={(e) => opUp(r.__i, { measure: e.target.value })} className={inputCls()}>
                                  <option value="">measure…</option>
                                  {(a?.measures || []).map((m) => <option key={m}>{m}</option>)}
                                </Select>) : <code>{r.measure}</code>;
                            }} />
                    <Column header="Group Filter" sortable field="group" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => {
                              const a = apiByCode[r.api];
                              return editable ? <input value={r.group} onChange={(e) => opUp(r.__i, { group: e.target.value })} className={inputCls()} placeholder={a?.group_by ? `${a.group_by} value (blank = all)` : 'n/a'} disabled={!a?.group_by} /> : (r.group || <span className="text-slate-400">all</span>);
                            }} />
                    <Column header="Roll-Up" sortable field="rollup" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => (editable ? (
                              <Select value={r.rollup} onChange={(e) => opUp(r.__i, { rollup: e.target.value })} className={inputCls()} title="How several groups combine">
                                {lookups.rollups.map((x) => <option key={x}>{x}</option>)}
                              </Select>) : r.rollup)} />
                    <Column header="" headerClassName="px-2 py-1.5 text-left" bodyClassName="px-2 py-1.5"
                            body={(r) => editable && <button onClick={() => { setOpRows((rows) => rows.filter((_, j) => j !== r.__i)); setDirty(true); }} aria-label="Remove operand" className="text-rose-500 p-1 hover:bg-rose-50 rounded"><Trash2 className="w-4 h-4" /></button>} />
                  </DataTable>
                </div>
              </>
            )}
          </Card>
          <Card title="Plan & Actual Calculation" icon={Calculator}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <Field label="Plan Source" required error={err('plan_mode')}>{select('plan_mode', [{ code: 'FORMULA', label: form.source_mode === 'ROLLUP' ? 'Roll-up of child plans' : 'Formula' }, { code: 'CONSTANT', label: 'Constant' }, { code: 'NONE', label: 'None (information only)' }])}</Field>
              {form.plan_mode === 'CONSTANT' && <Field label="Plan Constant" required error={err('plan_constant')}>{input('plan_constant', { type: 'number', step: 'any' })}</Field>}
              {form.plan_mode === 'FORMULA' && form.source_mode !== 'ROLLUP' && (
                <Field label="Plan Formula" required error={err('plan_formula')} className="md:col-span-2">{input('plan_formula', { className: `${inputCls(err('plan_formula'))} font-mono`, placeholder: 'e.g. mi_plan' })}</Field>
              )}
              {(form.source_mode !== 'ROLLUP' || form.vertical_aggregation === 'RATIO_OF_SUMS') && (
                <Field label="Actual Formula" required error={err('actual_formula')} className="md:col-span-3"
                       hint={`Operands: ${operandNames.join(', ') || '—'} · Functions: ${lookups.functions.map((f) => f.signature).join(', ')}`}>
                  {input('actual_formula', { className: `${inputCls(err('actual_formula'))} font-mono`, placeholder: 'e.g. nc_cases / total_mi * 100' })}
                </Field>
              )}
              <Field label="Precision (Decimals)" error={err('precision')}>{input('precision', { type: 'number', min: 0, max: 6 })}</Field>
              <Field label="Rounding" error={err('rounding')}>{select('rounding', lookups.rounding)}</Field>
              <div />
              <Field label="Missing-Data Rule" required error={err('missing_data_rule')} hint="Missing actuals are never silently zero">{select('missing_data_rule', lookups.data_rules)}</Field>
              <Field label="Zero-Denominator Rule" error={err('zero_denominator_rule')} hint="Required for ratio KPIs">{select('zero_denominator_rule', lookups.data_rules)}</Field>
            </div>
          </Card>
          <Card title="Direction, Thresholds & Limits" icon={ShieldCheck}>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <Field label="Direction" required error={err('direction')}>{select('direction', lookups.directions)}</Field>
              <Field label="Polarity Type" required error={err('polarity_type')} hint="GPS achievement rule">{select('polarity_type', lookups.polarity_types)}</Field>
              <Field label="Lower Limit (LL)" error={err('lower_limit')} hint="Ratio of plan, e.g. 0.9">{input('lower_limit', { type: 'number', step: 'any' })}</Field>
              <Field label="Upper Limit (UL)" error={err('upper_limit')} hint="Ratio of plan, e.g. 1">{input('upper_limit', { type: 'number', step: 'any' })}</Field>
              <Field label="Floor %" error={err('floor_value')} hint="Minimum achievement %">{input('floor_value', { type: 'number', step: 'any' })}</Field>
              <Field label="Cap %" error={err('cap_value')} hint="Maximum achievement %">{input('cap_value', { type: 'number', step: 'any' })}</Field>
              <Field label="Boundary">
                {editable ? (
                  <Select value={form.boundary_inclusive ? 'Y' : 'N'} onChange={(e) => set('boundary_inclusive', e.target.value === 'Y')} className={inputCls()}>
                    <option value="Y">Inclusive (≥ / ≤)</option><option value="N">Exclusive (&gt; / &lt;)</option>
                  </Select>
                ) : <Display value={form.boundary_inclusive ? 'Inclusive' : 'Exclusive'} />}
              </Field>
            </div>
          </Card>
        </div>
      )}

      {tab === 'aggregation' && (
        <Card title="Frequency, Roll-Ups & Parent Links" icon={Layers}>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Field label="Reporting Frequency" required error={err('frequency')}>{select('frequency', lookups.frequencies)}</Field>
            <Field label="Horizontal (Time) Aggregation" required error={err('horizontal_aggregation')} hint="How periods combine into longer cycles">{select('horizontal_aggregation', lookups.horizontal_aggregations)}</Field>
            <Field label="Vertical (Hierarchy) Aggregation" error={err('vertical_aggregation')} hint="How child KPIs roll up (CI → CPM)">{select('vertical_aggregation', lookups.vertical_aggregations)}</Field>
            <Field label="Parent KPI" error={err('parent_code')} hint="This KPI rolls up into the parent">
              {editable ? (
                <Select value={form.parent_code ?? ''} onChange={(e) => set('parent_code', e.target.value)} className={inputCls(err('parent_code'))}>
                  <option value="">None</option>
                  {lookups.kpi_codes.filter((c) => c !== data.kpi_code).map((c) => <option key={c}>{c}</option>)}
                </Select>
              ) : <Display value={form.parent_code} />}
            </Field>
            <Field label="Contribution % to Parent" error={err('contribution_pct')} hint="Weighted composites must total 100%">{input('contribution_pct', { type: 'number', step: 'any' })}</Field>
            <Field label="Children Rolling Up Here"><Display value={data.children.join(', ')} /></Field>
          </div>
        </Card>
      )}

      {tab === 'tests' && (
        <Card title="Formula Tests (Isolated — Live Scores Are Never Changed)" icon={FlaskConical}
              actions={editable && <><Btn small icon={Plus} onClick={() => setModal({ type: 'test', name: '', case_type: 'NORMAL', target: 'ACTUAL', inputs: Object.fromEntries(operandNames.map((n) => [n, ''])), expected_value: '', expect_no_result: false })}>Add Test</Btn>
                <Btn small kind="primary" icon={Play} busy={busy} disabled={!data.tests.length || dirty} title={dirty ? 'Save the draft first' : ''} onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/tests/run`), 'Tests run')}>Run All Tests</Btn></>}>
          <div className="overflow-x-auto">
            {data.tests.length === 0 ? <p className="px-2 py-6 text-center text-xs text-slate-400">{perms.full_scope ? 'No tests yet. Add normal, boundary, missing-data and zero-denominator cases.' : 'Test evidence is visible to KPI administrators.'}</p> : (
            <SortableTable rows={data.tests} rowKey={(t) => t.id} className="w-full text-sm min-w-[820px]"
              accessors={{ case_type: (t) => ['NORMAL', 'BOUNDARY', 'MISSING', 'ZERO_DEN'].indexOf(t.case_type), inputs: (t) => Object.entries(t.inputs).map(([k, v]) => `${k}=${v ?? ''}`).join(','),
                expected_value: (t) => (t.expect_no_result ? null : t.expected_value), result: (t) => t.result || 'NOT RUN' }}
              cols={[['name', 'Test'], ['case_type', 'Type'], ['inputs', 'Inputs'], ['expected_value', 'Expected'], ['actual_value', 'Actual'], ['result', 'Result'], [null, '']]}
              render={(t) => <>
                    <td className="px-2 py-1.5 font-semibold">{t.name}<span className="block text-[10px] text-slate-400">{t.target}</span></td>
                    <td className="px-2 py-1.5 text-xs">{lookups.test_types.find((x) => x.code === t.case_type)?.label}</td>
                    <td className="px-2 py-1.5 font-mono text-[11px]">{Object.entries(t.inputs).map(([k, v]) => `${k}=${v ?? '∅'}`).join(', ')}</td>
                    <td className="px-2 py-1.5 font-mono">{t.expect_no_result ? 'no result' : fmtNum(t.expected_value, 6)}</td>
                    <td className="px-2 py-1.5 font-mono">{t.result ? (t.actual_value == null ? 'no result' : fmtNum(t.actual_value, 6)) : '—'}</td>
                    <td className="px-2 py-1.5">{t.result ? <span className={`text-[11px] font-bold rounded px-1.5 py-0.5 ${t.result === 'PASS' ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'}`}>{t.result}</span> : <span className="text-[11px] text-slate-400">not run</span>}
                      {t.message && <span className="block text-[10px] text-slate-500 max-w-[220px]">{t.message}</span>}</td>
                    <td className="px-2 py-1.5 whitespace-nowrap">{editable && <>
                      <button onClick={() => setModal({ type: 'test', id: t.id, ...t, inputs: { ...Object.fromEntries(operandNames.map((n) => [n, ''])), ...Object.fromEntries(Object.entries(t.inputs).map(([k, v]) => [k, v ?? ''])) }, expected_value: t.expected_value ?? '' })} className="p-1 hover:bg-slate-100 rounded" aria-label="Edit test"><Pencil className="w-3.5 h-3.5" /></button>
                      <button onClick={() => act(() => api.req('DELETE', `/kpi-library/versions/${versionId}/tests/${t.id}`), 'Test deleted')} className="p-1 hover:bg-rose-50 text-rose-500 rounded" aria-label="Delete test"><Trash2 className="w-3.5 h-3.5" /></button></>}</td>
              </>} />
            )}
          </div>
        </Card>
      )}

      {tab === 'results' && (
        <div className="space-y-4">
          <Card title="Dry Run Against Live Source Data (Nothing Is Written)" icon={Play}
                actions={<Btn small icon={Play} busy={busy} disabled={dirty} title={dirty ? 'Save the draft first' : ''} onClick={async () => { setBusy(true); try { setPreview((await api.req('GET', `/kpi-library/versions/${versionId}/preview`)).rows); } catch (e) { toast('error', 'Preview failed', e.message); } finally { setBusy(false); } }}>Run Preview</Btn>}>
            {preview ? <ResultTable rows={preview.map((r) => ({ ...r, period: r.period }))} /> : <p className="text-xs text-slate-400">Calculates this version for the latest 12 months of available data using the mapped Data APIs.</p>}
          </Card>
          <Card title="Engine Results on the Live Scorecard" icon={Activity}>
            {data.results.length ? <ResultTable rows={data.results} showVersion /> : <p className="text-xs text-slate-400">No engine results yet. Results are written when a version is published or recalculated.</p>}
          </Card>
        </div>
      )}

      {tab === 'impact' && (
        <Card title={`Impact of v${sel.version_no}${impact?.compared_to ? ` vs Published v${impact.compared_to}` : ''}`} icon={AlertTriangle}>
          {!impact ? <p className="text-xs text-slate-400">Calculating impact…</p> : (
            <div className="space-y-4 text-sm">
              {impact.blocking.length > 0 && <Banner tone="rose" icon={AlertTriangle}><b>Publication blocked:</b> {impact.blocking.join('; ')}</Banner>}
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                <Stat label="Affected Assignments" value={impact.assignments.length} sub={impact.assignments.join(', ') || '—'} />
                <Stat label="Targets from Effective Date" value={impact.targets} />
                <Stat label="Active Cycles" value={impact.active_cycles.length} sub={impact.active_cycles.join(', ') || '—'} />
                <Stat label="Locked Cycles (Unchanged)" value={impact.locked_cycles.length} sub={impact.locked_cycles.join(', ') || '—'} />
              </div>
              <p className="text-xs text-slate-500">Dependencies: parent <b>{impact.parent || '—'}</b> · children <b>{impact.children.join(', ') || '—'}</b></p>
              {impact.changed.length ? (
                <SortableTable rows={impact.changed} rowKey={(c) => c.field} className="w-full text-xs"
                  accessors={{ from: (c) => JSON.stringify(c.from), to: (c) => JSON.stringify(c.to), significant: (c) => (c.significant ? 0 : 1) }}
                  rowProps={(c) => ({ className: c.significant ? 'bg-amber-50/60' : '' })}
                  cols={[['label', 'Field'], ['significant', 'Impact'], ['from', 'Published'], ['to', 'Proposed']]}
                  render={(c) => <>
                    <td className="px-2 py-1.5 font-semibold">{c.label}</td>
                    <td className="px-2 py-1.5">{c.significant ? <span className="text-[9px] font-bold text-amber-700">Significant</span> : <span className="text-[10px] text-slate-400">minor</span>}</td>
                    <td className="px-2 py-1.5 font-mono text-rose-700 line-through decoration-rose-300">{JSON.stringify(c.from)}</td>
                    <td className="px-2 py-1.5 font-mono text-emerald-700">{JSON.stringify(c.to)}</td>
                  </>} />
              ) : <p className="text-xs text-slate-400">{impact.compared_to ? 'No field changes against the published version.' : 'First version — nothing published to compare.'}</p>}
            </div>
          )}
        </Card>
      )}

      {tab === 'audit' && (
        <Card title="Audit History" icon={History}>
          {data.audit.length === 0 ? <p className="text-xs text-slate-400">{perms.full_scope ? 'No entries.' : 'Visible to KPI administrators.'}</p> : (
            <ol className="relative border-l border-slate-200 ml-2 space-y-2.5">
              {data.audit.map((a, i) => (
                <li key={i} className="ml-4">
                  <span className={`absolute -left-1.5 w-3 h-3 rounded-full ring-2 ring-white ${a.action.includes('BLOCKED') || a.action.includes('FAILED') ? 'bg-rose-500' : 'bg-[#f26522]'}`} />
                  <p className="text-sm text-slate-700"><b>{a.actor}</b> · {a.action.replace(/_/g, ' ').toLowerCase()}</p>
                  {a.detail && <p className="text-xs text-slate-500 break-words">{a.detail}</p>}
                  <p className="text-[10px] text-slate-400">{fmtDateTime(a.at)}</p>
                </li>
              ))}
            </ol>
          )}
        </Card>
      )}

      {tab === 'requests' && (
        <Card title="Questions & Change Requests" icon={Inbox} actions={data.actions.request_change && <Btn small icon={MessageSquarePlus} onClick={() => setModal({ type: 'cr', reason: '', reporting_period: '', evidence: '' })}>Request Change</Btn>}>
          {crs.length === 0 ? <p className="text-xs text-slate-400">No change requests for this KPI.</p> : (
            <div className="divide-y divide-slate-100">
              {crs.map((c) => (
                <div key={c.id} className="py-2.5 flex flex-col md:flex-row md:items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm"><b>{c.code}</b> · v{c.version_no} · {c.reporting_period} · <span className="text-slate-500">{c.raised_by} → {c.assigned_to || 'owner'}</span></p>
                    <p className="text-sm text-slate-700 break-words">{c.reason}</p>
                    {c.evidence && <p className="text-xs text-slate-500">Evidence: {c.evidence}</p>}
                    {c.resolution && <p className="text-xs text-emerald-700">Resolution: {c.resolution}</p>}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <span className="text-[11px] font-bold rounded-full border px-2 py-0.5 bg-slate-50">{c.status.replace('_', ' ')}</span>
                    {c.can_resolve && !['RESOLVED', 'REJECTED'].includes(c.status) && <Btn small onClick={() => setModal({ type: 'resolve', id: c.id, status: 'RESOLVED', resolution: '' })}>Respond</Btn>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* ---------------- modals ---------------- */}
      {modal?.type === 'submit' && (
        <Modal title={`Submit ${data.kpi_code} v${sel.version_no} for Review`} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" icon={Send} busy={busy} onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/submit`, { reviewer_id: modal.reviewer_id }), 'Submitted for review')}>Submit</Btn></>}>
          <p className="text-sm text-slate-600 mb-3">The current fields and test evidence are locked as a review snapshot. The checker must be independent of everyone who edited this draft.</p>
          <Field label="Checker" required error={errors.reviewer_id}>
            <Select value={modal.reviewer_id} onChange={(e) => setModal({ ...modal, reviewer_id: e.target.value })} className={inputCls(errors.reviewer_id)}>
              <option value="">Select an eligible checker…</option>
              {lookups.approvers.filter((a) => !(sel.editors || []).includes(a.id)).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
          </Field>
        </Modal>
      )}
      {modal?.type === 'decide' && (
        <Modal title={`${{ APPROVE: 'Approve', RETURN: 'Return', REJECT: 'Reject' }[modal.decision]} ${data.kpi_code} v${sel.version_no}`} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind={modal.decision === 'REJECT' ? 'danger' : modal.decision === 'APPROVE' ? 'success' : 'primary'} busy={busy}
                 onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/decision`, { decision: modal.decision, remarks: modal.remarks }), { APPROVE: 'Approved', RETURN: 'Returned to maker', REJECT: 'Rejected' }[modal.decision])}>Confirm</Btn></>}>
          {modal.decision === 'APPROVE' && <p className="text-sm text-slate-600 mb-3">{sel.effective_from && new Date(sel.effective_from) <= new Date() ? 'The version will be published now and the engine will recalculate the scorecard from its effective date.' : `The version will be scheduled and published on ${fmtDate(sel.effective_from)}.`}</p>}
          <Field label="Remarks" required={modal.decision !== 'APPROVE'} error={errors.remarks}>
            <textarea rows={3} value={modal.remarks} onChange={(e) => setModal({ ...modal, remarks: e.target.value })} className={inputCls(errors.remarks)} />
          </Field>
        </Modal>
      )}
      {modal?.type === 'revision' && (
        <Modal title={`Create Revision of ${data.kpi_code}`} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" icon={GitBranch} busy={busy} onClick={() => act(() => api.req('POST', `/kpi-library/kpis/${encodeURIComponent(code)}/revisions`, { revision_reason: modal.revision_reason, effective_from: modal.effective_from }), 'Revision draft created')}>Create Revision</Btn></>}>
          <p className="text-sm text-slate-600 mb-3">The published definition is copied into a new draft with the same KPI Code. Historical results stay linked to the earlier version.</p>
          <div className="space-y-3">
            <Field label="Revision Reason" required error={errors.revision_reason}><textarea rows={2} value={modal.revision_reason} onChange={(e) => setModal({ ...modal, revision_reason: e.target.value })} className={inputCls(errors.revision_reason)} /></Field>
            <Field label="Proposed Effective Date" required error={errors.effective_from} hint={`Must be after ${fmtDate(sel.effective_from)}`}><input type="date" value={modal.effective_from} onChange={(e) => setModal({ ...modal, effective_from: e.target.value })} className={inputCls(errors.effective_from)} /></Field>
          </div>
        </Modal>
      )}
      {modal?.type === 'lifecycle' && (
        <LifecycleModal modal={modal} setModal={setModal} errors={errors} busy={busy} lookups={lookups} code={code}
                        onSubmit={() => act(() => api.req('POST', `/kpi-library/kpis/${encodeURIComponent(code)}/lifecycle`, modal), `${modal.action === 'SUSPEND' ? 'Suspension' : 'Retirement'} requested`)} />
      )}
      {modal?.type === 'lifecycle_decide' && (
        <Modal title={`${titleCase(sel.lifecycle_action?.toLowerCase() || '')} Request · ${data.kpi_code}`} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn>
                 <Btn kind="danger" busy={busy} onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/lifecycle-decision`, { approve: false, remarks: modal.remarks }), 'Request rejected')}>Reject</Btn>
                 <Btn kind="success" busy={busy} onClick={() => act(() => api.req('POST', `/kpi-library/versions/${versionId}/lifecycle-decision`, { approve: true, remarks: modal.remarks }), 'Request approved')}>Approve</Btn></>}>
          <p className="text-sm text-slate-600 mb-3">{sel.lifecycle_requested_by} requested to <b>{sel.lifecycle_action?.toLowerCase()}</b> this KPI from {fmtDate(sel.lifecycle_effective)}: “{sel.lifecycle_reason}”. History and references are preserved.</p>
          <Field label="Remarks" error={errors.remarks}><textarea rows={2} value={modal.remarks} onChange={(e) => setModal({ ...modal, remarks: e.target.value })} className={inputCls(errors.remarks)} /></Field>
        </Modal>
      )}
      {modal?.type === 'cr' && (
        <Modal title={`Request Change · ${data.kpi_code}`} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" busy={busy} onClick={async () => { const r = await act(() => api.req('POST', `/kpi-library/kpis/${encodeURIComponent(code)}/change-requests`, modal), 'Change request raised', { reload: false }); if (r) { setCrs(r); setTab('requests'); } }}>Raise Request</Btn></>}>
          <p className="text-sm text-slate-600 mb-3">The KPI owner is notified. Nothing in the formula, targets, actuals or scores changes until the owner acts through the approved workflow.</p>
          <div className="space-y-3">
            <Field label="Reporting Period" required error={errors.reporting_period}><input type="month" value={modal.reporting_period} onChange={(e) => setModal({ ...modal, reporting_period: e.target.value })} className={inputCls(errors.reporting_period)} /></Field>
            <Field label="Reason" required error={errors.reason}><textarea rows={3} value={modal.reason} onChange={(e) => setModal({ ...modal, reason: e.target.value })} className={inputCls(errors.reason)} placeholder="What looks wrong and why" /></Field>
            <Field label="Supporting Evidence" hint="Link, file reference or numbers"><input value={modal.evidence} onChange={(e) => setModal({ ...modal, evidence: e.target.value })} className={inputCls()} /></Field>
          </div>
        </Modal>
      )}
      {modal?.type === 'resolve' && (
        <Modal title="Respond to Change Request" onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" busy={busy} onClick={async () => { const r = await act(() => api.req('PATCH', `/kpi-library/change-requests/${modal.id}`, modal), 'Response saved', { reload: false }); if (r) setCrs(r); }}>Save</Btn></>}>
          <div className="space-y-3">
            <Field label="Status" error={errors.status}>
              <Select value={modal.status} onChange={(e) => setModal({ ...modal, status: e.target.value })} className={inputCls()}>
                <option value="IN_REVIEW">In review</option><option value="RESOLVED">Resolved</option><option value="REJECTED">Rejected</option>
              </Select>
            </Field>
            <Field label="Resolution Note" required={modal.status !== 'IN_REVIEW'} error={errors.resolution}><textarea rows={3} value={modal.resolution} onChange={(e) => setModal({ ...modal, resolution: e.target.value })} className={inputCls(errors.resolution)} /></Field>
          </div>
        </Modal>
      )}
      {modal?.type === 'test' && (
        <Modal title={modal.id ? 'Edit Test Case' : 'Add Test Case'} onClose={() => setModal(null)}
               footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" busy={busy}
                 onClick={() => act(() => api.req(modal.id ? 'PUT' : 'POST', `/kpi-library/versions/${versionId}/tests${modal.id ? `/${modal.id}` : ''}`, modal), 'Test saved')}>Save Test</Btn></>}>
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Name" required error={errors.name} className="col-span-2"><input value={modal.name} onChange={(e) => setModal({ ...modal, name: e.target.value })} className={inputCls(errors.name)} placeholder="80 of 100 due" /></Field>
              <Field label="Type" required><Select value={modal.case_type} onChange={(e) => setModal({ ...modal, case_type: e.target.value })} className={inputCls()}>{lookups.test_types.map((t) => <option key={t.code} value={t.code}>{t.label}</option>)}</Select></Field>
              <Field label="Checks"><Select value={modal.target} onChange={(e) => setModal({ ...modal, target: e.target.value })} className={inputCls()}><option value="ACTUAL">Actual formula</option><option value="PLAN">Plan</option></Select></Field>
            </div>
            <div>
              <p className="text-[11px] font-bold text-slate-500 mb-1">Input Operands (Blank = Missing)</p>
              <div className="grid grid-cols-2 gap-2">
                {Object.keys(modal.inputs).map((k) => (
                  <label key={k} className="flex items-center gap-2 text-sm"><code className="w-28 truncate">{k}</code>
                    <input type="number" step="any" value={modal.inputs[k]} onChange={(e) => setModal({ ...modal, inputs: { ...modal.inputs, [k]: e.target.value } })} className={inputCls(errors.inputs)} /></label>
                ))}
              </div>
              {errors.inputs && <p className="text-[11px] text-rose-600 mt-1">{errors.inputs}</p>}
            </div>
            <div className="grid grid-cols-2 gap-3 items-end">
              <Field label="Expected Result" error={errors.expected_value}><input type="number" step="any" disabled={modal.expect_no_result} value={modal.expected_value} onChange={(e) => setModal({ ...modal, expected_value: e.target.value })} className={inputCls(errors.expected_value, modal.expect_no_result)} /></Field>
              <label className="flex items-center gap-2 text-sm pb-2"><input type="checkbox" checked={modal.expect_no_result} onChange={(e) => setModal({ ...modal, expect_no_result: e.target.checked })} className="accent-[#f26522]" /> Expect No Result</label>
            </div>
          </div>
        </Modal>
      )}
      {modal?.type === 'compare' && <CompareModal modal={modal} setModal={setModal} versions={data.versions} code={code} toast={toast} />}
      {modal?.type === 'discard' && (
        <ConfirmDialog title={`Discard draft v${sel.version_no}?`} confirmLabel="Discard" busy={busy}
                       message="The draft and its test cases are removed. Published versions are never deleted."
                       onCancel={() => setModal(null)}
                       onConfirm={async () => { const r = await act(() => api.req('DELETE', `/kpi-library/versions/${versionId}`), 'Draft discarded', { reload: false }); if (r) (r.remaining ? load() : onBack()); }} />
      )}
      {modal?.type === 'leave' && (
        <ConfirmDialog title="Discard unsaved changes?" tone="warning" confirmLabel="Discard Changes" cancelLabel="Keep Editing"
                       message="You have edits that are not saved to the draft."
                       onCancel={() => setModal(null)} onConfirm={() => { const next = modal.next; setModal(null); if (next) load(next); else onBack(); }} />
      )}
    </div>
  );
}

function Banner({ tone, icon: Icon, children }) {
  const t = { sky: 'border-sky-200 bg-sky-50 text-sky-800', rose: 'border-rose-200 bg-rose-50 text-rose-800', amber: 'border-amber-200 bg-amber-50 text-amber-800', slate: 'border-slate-200 bg-slate-50 text-slate-600' }[tone];
  return <div className={`rounded-lg border px-4 py-2.5 text-sm flex items-start gap-2 ${t}`}><Icon className="w-4 h-4 mt-0.5 shrink-0" /><div>{children}</div></div>;
}

function Stat({ label, value, sub }) {
  return <div className="min-w-0 rounded-lg border border-slate-200 p-3"><p className="text-[10px] font-bold text-slate-500 break-words">{label}</p><p className="text-xl font-extrabold text-[#0d2a44] truncate">{value}</p>{sub && <p className="text-[11px] text-slate-500 truncate" title={sub}>{sub}</p>}</div>;
}

function ResultTable({ rows, showVersion }) {
  const cols = [['period', 'Period'], ...(showVersion ? [['employee', 'Owner'], ['version_no', 'Version']] : []),
    ['plan', 'Plan', 'right'], ['actual', 'Actual', 'right'], ['achievement', 'Achievement', 'right'], ['status', 'Status'], ['operands', 'Operand Values']];
  return (
    <div className="overflow-x-auto">
      <SortableTable rows={rows} className="w-full text-sm min-w-[760px]" accessors={{ operands: (r) => Object.values(r.operands || {})[0] }}
        cols={cols}
        render={(r) => <>
              <td className="px-2 py-1.5 whitespace-nowrap">{r.period}</td>
              {showVersion && <><td className="px-2 py-1.5 whitespace-nowrap">{r.employee}</td><td className="px-2 py-1.5">v{r.version_no}</td></>}
              <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.plan, 4)}</td>
              <td className="px-2 py-1.5 text-right font-mono font-semibold">{fmtNum(r.actual, 4)}</td>
              <td className="px-2 py-1.5 text-right font-mono">{r.achievement == null ? '—' : `${fmtNum(r.achievement, 1)}%`}</td>
              <td className="px-2 py-1.5"><span className={`text-[10px] font-bold rounded px-1.5 py-0.5 ${r.status === 'OK' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>{r.status}</span>{r.message && <span className="block text-[10px] text-slate-500">{r.message}</span>}</td>
              <td className="px-2 py-1.5 font-mono text-[10px] text-slate-500 max-w-[320px] truncate" title={JSON.stringify(r.operands)}>{Object.entries(r.operands || {}).map(([k, v]) => `${k}=${v == null ? '∅' : fmtNum(v, 4)}`).join(' · ')}</td>
        </>} />
    </div>
  );
}

function LifecycleModal({ modal, setModal, errors, busy, lookups, code, onSubmit }) {
  const [deps, setDeps] = useState(null);
  useEffect(() => { api.req('GET', `/kpi-library/kpis/${encodeURIComponent(code)}/dependencies`).then(setDeps).catch(() => {}); }, [code]);
  return (
    <Modal title={`Suspend or Retire ${code}`} onClose={() => setModal(null)}
           footer={<><Btn onClick={() => setModal(null)}>Cancel</Btn><Btn kind="primary" busy={busy} onClick={onSubmit}>Send for Approval</Btn></>}>
      <div className="space-y-3">
        {deps && (
          <div className={`rounded-lg border px-3 py-2 text-xs ${deps.blocking.length ? 'border-rose-200 bg-rose-50 text-rose-800' : 'border-slate-200 bg-slate-50 text-slate-600'}`}>
            <b>{deps.active_assignments}</b> active / future assignment(s) · children: {deps.children.join(', ') || 'none'}
            {deps.blocking.length > 0 && <p className="mt-1 font-semibold">Retirement blocked: {deps.blocking.join('; ')}</p>}
          </div>
        )}
        <Field label="Action" required error={errors.action}>
          <Select value={modal.action} onChange={(e) => setModal({ ...modal, action: e.target.value })} className={inputCls()}>
            <option value="SUSPEND">Suspend – stop future use temporarily</option><option value="RETIRE">Retire – permanently stop future use</option>
          </Select>
        </Field>
        <Field label="Reason" required error={errors.reason}><textarea rows={2} value={modal.reason} onChange={(e) => setModal({ ...modal, reason: e.target.value })} className={inputCls(errors.reason)} /></Field>
        <Field label="Proposed Effective Date" required error={errors.effective_date}><input type="date" value={modal.effective_date} onChange={(e) => setModal({ ...modal, effective_date: e.target.value })} className={inputCls(errors.effective_date)} /></Field>
        <Field label="Independent Approver" required error={errors.reviewer_id}>
          <Select value={modal.reviewer_id} onChange={(e) => setModal({ ...modal, reviewer_id: e.target.value })} className={inputCls(errors.reviewer_id)}>
            <option value="">Select approver…</option>
            {lookups.approvers.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </Select>
        </Field>
      </div>
    </Modal>
  );
}

function CompareModal({ modal, setModal, versions, code, toast }) {
  useEffect(() => {
    if (!modal.a || !modal.b || modal.a === modal.b) return;
    api.req('GET', `/kpi-library/kpis/${encodeURIComponent(code)}/compare?a=${modal.a}&b=${modal.b}`)
      .then((r) => setModal((m) => ({ ...m, result: r }))).catch((e) => toast('error', 'Compare failed', e.message));
  }, [modal.a, modal.b]); // eslint-disable-line react-hooks/exhaustive-deps
  const r = modal.result;
  return (
    <Modal wide title={`Compare Versions · ${code}`} onClose={() => setModal(null)}>
      <div className="flex flex-wrap gap-3 mb-3">
        {['a', 'b'].map((k) => (
          <Select key={k} value={modal[k]} onChange={(e) => setModal({ ...modal, [k]: e.target.value, result: null })} className={`${inputCls()} max-w-[220px]`}>
            {versions.map((v) => <option key={v.id} value={v.id}>v{v.version_no} · {v.status}</option>)}
          </Select>
        ))}
        {r && <span className="text-xs text-slate-500 self-center">{r.rows.filter((x) => x.changed).length} changed field(s) · v{r.a.version_no} {r.a.effective_from}→{r.a.effective_to || 'open'} vs v{r.b.version_no} {r.b.effective_from}→{r.b.effective_to || 'open'}</span>}
      </div>
      {r && (
        <SortableTable rows={r.rows} rowKey={(x) => x.field} className="w-full text-xs"
          accessors={{ a: (x) => (x.a === null ? null : typeof x.a === 'object' ? JSON.stringify(x.a) : x.a), b: (x) => (x.b === null ? null : typeof x.b === 'object' ? JSON.stringify(x.b) : x.b), changed: (x) => (x.changed ? 0 : 1) }}
          rowProps={(x) => ({ className: x.changed ? 'bg-amber-50' : '' })}
          cols={[['label', 'Field'], ['changed', 'Changed'], ['a', `v${r.a.version_no} (${r.a.status})`], ['b', `v${r.b.version_no} (${r.b.status})`]]}
          render={(x) => <>
                <td className="px-2 py-1.5 font-semibold whitespace-nowrap">{x.label}</td>
                <td className="px-2 py-1.5 text-[10px] font-bold">{x.changed ? <span className="text-amber-700">Yes</span> : <span className="text-slate-400">no</span>}</td>
                <td className={`px-2 py-1.5 font-mono break-all ${x.changed ? 'text-rose-700' : 'text-slate-500'}`}>{x.a === null ? '—' : typeof x.a === 'object' ? JSON.stringify(x.a) : String(x.a)}</td>
                <td className={`px-2 py-1.5 font-mono break-all ${x.changed ? 'text-emerald-700 font-semibold' : 'text-slate-500'}`}>{x.b === null ? '—' : typeof x.b === 'object' ? JSON.stringify(x.b) : String(x.b)}</td>
          </>} />
      )}
    </Modal>
  );
}
