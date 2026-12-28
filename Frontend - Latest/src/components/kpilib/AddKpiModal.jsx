import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, ArrowLeft, ArrowRight, Calculator, Check, CornerDownRight, FileText, GitBranch, Layers, ListChecks, Plus, Trash2, X,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Field, inputCls, errMap } from './common';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';
import { desigCode } from '../../lib/designation';
import Portal from '../common/Portal';

/**
 * Add KPI: the whole definition in one guided popup (the backend's create_draft accepts every field).
 * Step 1 chooses a main KPI or a sub-KPI; a sub-KPI picks its Parent KPI and inherits the parent's
 * unit, category, frequency and aggregation as a starting point.
 */
const STEPS = [
  ['basics', 'Basics & Hierarchy', FileText],
  ['source', 'Data Source & Formula', Calculator],
  ['aggregation', 'Aggregation & Scoring', Layers],
  ['review', 'Review', ListChecks],
];
const STEP_OF = {
  kpi_code: 'basics', name: 'basics', definition: 'basics', unit: 'basics', category: 'basics', owner_id: 'basics',
  effective_from: 'basics', in_scorecard: 'basics', parent_code: 'basics', contribution_pct: 'basics',
  source_mode: 'source', operands: 'source', plan_mode: 'source', plan_constant: 'source', plan_formula: 'source', actual_formula: 'source',
  missing_data_rule: 'source', zero_denominator_rule: 'source',
};
// Fields copied from the parent when a sub-KPI is started.
const INHERIT = ['unit', 'category', 'owner_id', 'frequency', 'effective_from', 'horizontal_aggregation', 'vertical_aggregation',
  'direction', 'polarity_type', 'precision', 'rounding', 'missing_data_rule', 'zero_denominator_rule'];

const firstOfNextMonth = () => {
  const d = new Date();
  const n = new Date(d.getFullYear(), d.getMonth() + 1, 1);
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-01`;
};
const blankOperand = () => ({ name: '', api: '', measure: '', group: '', rollup: 'SUM' });
const toOps = (rows) => Object.fromEntries(rows.filter((r) => r.name).map((r) => [r.name, { api: r.api, measure: r.measure, ...(r.group ? { group: r.group } : {}), rollup: r.rollup || 'SUM' }]));
const codeOf = (x) => (typeof x === 'string' ? x : x?.code);
const labelOf = (list, v) => (list.find((x) => codeOf(x) === v)?.label) || v;

/** Next free child code: GEN_004 with GEN_004A, GEN_004B taken -> GEN_004C. */
function suggestChildCode(parent, codes) {
  const taken = new Set(codes);
  for (let i = 0; i < 26; i++) {
    const c = `${parent}${String.fromCharCode(65 + i)}`;
    if (!taken.has(c)) return c;
  }
  return `${parent}_1`;
}

export default function AddKpiModal({ lookups, onClose, onCreated, onOpenExisting }) {
  const freqDefault = lookups.frequencies.includes('MONTHLY') ? 'MONTHLY' : lookups.frequencies[0];
  const [step, setStep] = useState('basics');
  const [kind, setKind] = useState('main'); // main | sub
  const [form, setForm] = useState({
    kpi_code: '', name: '', definition: '', unit: '', category: '', owner_id: '', effective_from: firstOfNextMonth(), in_scorecard: true,
    parent_code: '', contribution_pct: '',
    source_mode: 'FORMULA', plan_mode: 'FORMULA', plan_constant: '', plan_formula: '', actual_formula: '',
    missing_data_rule: 'NO_RESULT', zero_denominator_rule: 'NO_RESULT',
    frequency: freqDefault, horizontal_aggregation: 'SUM', vertical_aggregation: 'SUM', precision: 2, rounding: 'HALF_UP',
    direction: 'HIGHER', polarity_type: lookups.polarity_types[0] || '', lower_limit: '', upper_limit: '', floor_value: '', cap_value: '',
    boundary_inclusive: true, remarks: '',
  });
  const [ops, setOps] = useState([blankOperand()]);
  const [errors, setErrors] = useState({});
  const [existing, setExisting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [kpis, setKpis] = useState([]); // [{kpi_code, name, source_mode, unit}]
  const [parentInfo, setParentInfo] = useState(null);

  // Parent candidates with their names (the lookups only carry codes).
  useEffect(() => {
    let alive = true;
    (async () => {
      const all = [];
      for (let page = 1; page < 50; page++) {
        const r = await api.req('GET', `/kpi-library/kpis?page=${page}&page_size=100&sort_by=kpi_code`);
        all.push(...r.items);
        if (all.length >= r.total || !r.items.length) break;
      }
      if (alive) setKpis(all);
    })().catch(() => alive && setKpis(lookups.kpi_codes.map((c) => ({ kpi_code: c, name: '' }))));
    return () => { alive = false; };
  }, [lookups.kpi_codes]);

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); };
  const err = (k) => errors[k];
  const apiByCode = useMemo(() => Object.fromEntries(lookups.data_apis.map((a) => [a.code, a])), [lookups.data_apis]);
  const upOp = (i, patch) => { setOps((rows) => rows.map((x, j) => (j === i ? { ...x, ...patch } : x))); setErrors((e) => ({ ...e, operands: undefined })); };
  const operandNames = ops.map((r) => r.name).filter(Boolean);
  const rollup = form.source_mode === 'ROLLUP';

  const pickParent = async (code) => {
    set('parent_code', code);
    setParentInfo(null);
    if (!code) return;
    try {
      const d = await api.req('GET', `/kpi-library/kpis/${encodeURIComponent(code)}`);
      const p = d.selected || {};
      setParentInfo({ code, name: p.name, source_mode: p.source_mode, children: d.children || [] });
      setForm((f) => {
        const next = { ...f, parent_code: code };
        INHERIT.forEach((k) => { if (p[k] !== null && p[k] !== undefined && p[k] !== '') next[k] = p[k]; });
        if (!f.kpi_code) next.kpi_code = suggestChildCode(code, lookups.kpi_codes);
        return next;
      });
    } catch { /* parent detail is a convenience; the dropdown value still stands */ }
  };

  const payload = () => {
    const p = { ...form, operands: rollup ? {} : toOps(ops) };
    if (kind === 'main') { p.parent_code = null; p.contribution_pct = null; }
    Object.keys(p).forEach((k) => { if (p[k] === '') p[k] = null; });
    if (!p.remarks) delete p.remarks;
    return p;
  };

  // Light checks before moving on; the server re-validates everything.
  const check = (s) => {
    const e = {};
    if (s === 'basics') {
      if (!form.kpi_code) e.kpi_code = 'Required.';
      else if (!/^[A-Z][A-Z0-9_.-]{2,49}$/.test(form.kpi_code)) e.kpi_code = 'Start with a letter; 3-50 letters, digits, _ . or -.';
      if (!form.name.trim()) e.name = 'Required.';
      if (kind === 'sub' && !form.parent_code) e.parent_code = 'Choose the parent KPI.';
    }
    if (s === 'source' && !rollup) {
      const bad = ops.find((r) => r.name && (!r.api || !r.measure));
      if (bad) e.operands = `Operand "${bad.name}" needs a Data API and a measure.`;
      const names = ops.map((r) => r.name).filter(Boolean);
      if (new Set(names).size !== names.length) e.operands = 'Operand names must be unique.';
      if (form.plan_mode === 'CONSTANT' && form.plan_constant === '') e.plan_constant = 'Required.';
    }
    setErrors((x) => ({ ...x, ...e }));
    return !Object.keys(e).length;
  };

  const idx = STEPS.findIndex(([k]) => k === step);
  const go = (to) => { if (STEPS.findIndex(([k]) => k === to) <= idx || check(step)) setStep(to); };

  const create = async () => {
    if (!check('basics')) { setStep('basics'); return; }
    if (!check('source')) { setStep('source'); return; }
    setBusy(true);
    try {
      const d = await api.req('POST', '/kpi-library/kpis', payload());
      onCreated(d);
    } catch (e) {
      const m = errMap(e);
      setErrors(m);
      setExisting(e.status === 409);
      const first = Object.keys(m)[0];
      if (first) setStep(STEP_OF[first] || 'aggregation');
    } finally { setBusy(false); }
  };

  const sel = (k, list, extra = {}) => (
    <Select value={form[k] ?? ''} onChange={(e) => set(k, e.target.value)} className={inputCls(err(k))} {...extra}>
      {extra.placeholder !== undefined && <option value="">{extra.placeholder}</option>}
      {list.map((x) => <option key={codeOf(x)} value={codeOf(x)}>{typeof x === 'string' ? x : x.label}</option>)}
    </Select>
  );
  const inp = (k, extra = {}) => <input value={form[k] ?? ''} onChange={(e) => set(k, e.target.value)} className={inputCls(err(k))} {...extra} />;
  const parentName = kpis.find((k) => k.kpi_code === form.parent_code)?.name;
  const ownerName = lookups.people.find((p) => p.id === form.owner_id)?.name;

  return (
    <Portal>
    <div className="fixed inset-0 z-[70] flex items-start sm:items-center justify-center bg-slate-900/50 p-3 overflow-y-auto" role="dialog" aria-modal="true" aria-label="Add KPI"
         onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-4xl my-6 flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-200">
          <div>
            <h2 className="font-bold text-[#0d2a44]">Add KPI</h2>
            <p className="text-xs text-slate-500">Starts as a <b>Draft v1</b>; it can be assigned only after review, approval and publication.</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="p-1 rounded hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>

        {/* Stepper */}
        <ol className="flex gap-1 px-5 pt-3 overflow-x-auto">
          {STEPS.map(([k, l, Icon], i) => {
            const done = i < idx;
            const on = k === step;
            const bad = Object.entries(errors).some(([f, v]) => v && (STEP_OF[f] || 'aggregation') === k);
            return (
              <li key={k} className="flex-1 min-w-[150px]">
                <button type="button" onClick={() => go(k)}
                        className={`w-full flex items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-semibold border transition ${on ? 'border-[#f26522] bg-[#fff4ee] text-[#c2410c]' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
                  <span className={`w-6 h-6 shrink-0 rounded-full flex items-center justify-center text-[11px] ${bad ? 'bg-rose-500 text-white' : done ? 'bg-emerald-500 text-white' : on ? 'bg-[#f26522] text-white' : 'bg-slate-100 text-slate-500'}`}>
                    {bad ? '!' : done ? <Check className="w-3.5 h-3.5" /> : i + 1}
                  </span>
                  <Icon className="w-3.5 h-3.5 shrink-0 hidden sm:block" />{l}
                </button>
              </li>
            );
          })}
        </ol>

        <div className="px-5 py-4 max-h-[62vh] overflow-y-auto">
          {existing && (
            <p className="mb-3 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-md px-3 py-2 flex items-start gap-1.5">
              <AlertTriangle className="w-4 h-4 shrink-0" />This KPI Code already exists. Changes to an existing KPI are made through <b>Create revision</b>.
            </p>
          )}

          {/* STEP 1: basics and hierarchy */}
          {step === 'basics' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[['main', 'Main KPI', 'Stands on its own or is a parent of other KPIs', FileText], ['sub', 'Sub-KPI', 'Feeds into a parent KPI (e.g. GEN_004A under GEN_004)', GitBranch]].map(([k, t, d, Icon]) => (
                  <button key={k} type="button" onClick={() => { setKind(k); if (k === 'main') { set('parent_code', ''); setParentInfo(null); } }}
                          className={`text-left rounded-lg border-2 p-3 transition ${kind === k ? 'border-[#f26522] bg-[#fff4ee]' : 'border-slate-200 hover:border-slate-300'}`}>
                    <span className="flex items-center gap-2 font-bold text-sm text-[#0d2a44]"><Icon className="w-4 h-4 text-[#f26522]" />{t}</span>
                    <span className="block text-xs text-slate-500 mt-0.5">{d}</span>
                  </button>
                ))}
              </div>

              {kind === 'sub' && (
                <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 grid grid-cols-1 md:grid-cols-3 gap-3">
                  <Field label="Parent KPI" required error={err('parent_code')} className="md:col-span-2" hint="Unit, category, owner, frequency and aggregation are copied from the parent; change them if needed">
                    <Select value={form.parent_code} onChange={(e) => pickParent(e.target.value)} className={inputCls(err('parent_code'))}>
                      <option value="">Select parent KPI…</option>
                      {kpis.map((k) => <option key={k.kpi_code} value={k.kpi_code}>{k.kpi_code}{k.name ? ` — ${k.name}` : ''}</option>)}
                    </Select>
                  </Field>
                  <Field label="Contribution % to Parent" error={err('contribution_pct')} hint="Weighted children must total 100%">
                    {inp('contribution_pct', { type: 'number', step: 'any', min: 0, max: 100, placeholder: 'e.g. 50' })}
                  </Field>
                  {parentInfo && (
                    <div className="md:col-span-3 text-xs text-slate-600 flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="inline-flex items-center gap-1"><CornerDownRight className="w-3.5 h-3.5 text-slate-400" />Existing sub-KPIs: <b>{parentInfo.children.join(', ') || 'none'}</b></span>
                      {parentInfo.source_mode !== 'ROLLUP' && (
                        <span className="inline-flex items-center gap-1 text-amber-700"><AlertTriangle className="w-3.5 h-3.5" />
                          {parentInfo.code} calculates from its own formula. To total its sub-KPIs, set its source mode to <b>Roll-up</b> in a revision.</span>
                      )}
                    </div>
                  )}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <Field label="KPI Code" required error={err('kpi_code')} hint={kind === 'sub' ? 'Suggested from the parent; unique and stable' : 'Unique and stable, e.g. GEN_010'}>
                  <input value={form.kpi_code} onChange={(e) => { set('kpi_code', e.target.value.toUpperCase().replace(/\s/g, '_')); setExisting(false); }} className={`${inputCls(err('kpi_code'))} font-mono`} />
                </Field>
                <Field label="KPI Name" required error={err('name')} className="md:col-span-2">{inp('name', { placeholder: 'e.g. Never-Comm Meters' })}</Field>
                <Field label="Definition" error={err('definition')} className="md:col-span-3" hint="What is measured and why, in one or two lines">
                  <textarea rows={2} value={form.definition} onChange={(e) => set('definition', e.target.value)} className={inputCls(err('definition'))} />
                </Field>
                <Field label="Category" error={err('category')}>{sel('category', lookups.categories, { placeholder: 'Select…' })}</Field>
                <Field label="UOM" error={err('unit')}>{sel('unit', lookups.units, { placeholder: 'Select…' })}</Field>
                <Field label="Effective From" error={err('effective_from')}>{inp('effective_from', { type: 'date' })}</Field>
                <Field label="KPI Owner (Accountable)" error={err('owner_id')} className="md:col-span-2" hint="Engine results are written to this person's scorecard">
                  <Select value={form.owner_id} onChange={(e) => set('owner_id', e.target.value)} className={inputCls(err('owner_id'))}>
                    <option value="">Select owner…</option>
                    {lookups.people.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.employee_code}{p.designation_code ? ` · ${desigCode(p.designation_code)}` : ''}</option>)}
                  </Select>
                </Field>
                <Field label="In Scorecard">
                  <Select value={form.in_scorecard ? 'Y' : 'N'} onChange={(e) => set('in_scorecard', e.target.value === 'Y')} className={inputCls()}>
                    <option value="Y">Yes – scored</option><option value="N">No – supporting KPI</option>
                  </Select>
                </Field>
              </div>
            </div>
          )}

          {/* STEP 2: data source and formula */}
          {step === 'source' && (
            <div className="space-y-4">
              <Field label="Source Mode" required error={err('source_mode')}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[['FORMULA', 'Formula over Data APIs', 'Values come from source data (WFM, HES, MDM…)'], ['ROLLUP', 'Roll-up of sub-KPIs', 'Totals the KPIs that name this one as parent']].map(([k, t, d]) => (
                    <button key={k} type="button" onClick={() => set('source_mode', k)}
                            className={`text-left rounded-lg border-2 px-3 py-2 ${form.source_mode === k ? 'border-[#f26522] bg-[#fff4ee]' : 'border-slate-200 hover:border-slate-300'}`}>
                      <span className="block text-sm font-bold text-[#0d2a44]">{t}</span><span className="block text-xs text-slate-500">{d}</span>
                    </button>
                  ))}
                </div>
              </Field>

              {!rollup && (
                <div className="rounded-lg border border-slate-200">
                  <div className="flex items-center justify-between px-3 py-2 border-b border-slate-100">
                    <p className="text-xs font-bold text-slate-500">Data Sources (Operands)</p>
                    <Btn small icon={Plus} onClick={() => setOps((r) => [...r, blankOperand()])}>Add Data Source</Btn>
                  </div>
                  {err('operands') && <p className="px-3 pt-2 text-[11px] text-rose-600">{err('operands')}</p>}
                  {/* Rows carry their position (__i): edits and removal go to the right data source while the table is sorted. */}
                  <DataTable value={ops.map((r, i) => ({ ...r, __i: i }))} dataKey="__i" pageSize={0} className="text-sm" tableClassName="min-w-[720px]"
                             emptyMessage={<span className="text-xs text-slate-400">No data source yet. Add one per value the formula needs.</span>}>
                    <Column header="Operand Name" sortable field="name" bodyClassName="px-2 py-1.5"
                            body={(r) => <input value={r.name} onChange={(e) => upOp(r.__i, { name: e.target.value.replace(/[^A-Za-z0-9_]/g, '_') })} className={`${inputCls()} font-mono`} placeholder="mi_actual" />} />
                    <Column header="Data API" sortable field="api" bodyClassName="px-2 py-1.5" body={(r) => (
                      <Select value={r.api} onChange={(e) => upOp(r.__i, { api: e.target.value, measure: '' })} className={inputCls()} title={apiByCode[r.api]?.name}>
                        <option value="">Select API…</option>
                        {lookups.data_apis.map((x) => <option key={x.code} value={x.code}>{x.code}{x.name ? ` — ${x.name}` : ''}</option>)}
                      </Select>
                    )} />
                    <Column header="Measure" sortable field="measure" bodyClassName="px-2 py-1.5" body={(r) => {
                      const a = apiByCode[r.api];
                      return (
                        <Select value={r.measure} onChange={(e) => upOp(r.__i, { measure: e.target.value })} className={inputCls()} disabled={!a}>
                          <option value="">{a ? 'measure…' : 'pick API first'}</option>
                          {(a?.measures || []).map((m) => <option key={m}>{m}</option>)}
                        </Select>
                      );
                    }} />
                    <Column header="Group Filter" sortable field="group" bodyClassName="px-2 py-1.5" body={(r) => {
                      const a = apiByCode[r.api];
                      return <input value={r.group} onChange={(e) => upOp(r.__i, { group: e.target.value })} className={inputCls()} placeholder={a?.group_by ? `${a.group_by} (blank = all)` : 'n/a'} disabled={!a?.group_by} />;
                    }} />
                    <Column header="Roll-Up" sortable field="rollup" bodyClassName="px-2 py-1.5" body={(r) => (
                      <Select value={r.rollup} onChange={(e) => upOp(r.__i, { rollup: e.target.value })} className={inputCls()} title="How several groups combine">
                        {lookups.rollups.map((x) => <option key={x}>{x}</option>)}
                      </Select>
                    )} />
                    <Column header="" bodyClassName="px-2 py-1.5" body={(r) => (
                      <button type="button" onClick={() => setOps((rows) => rows.filter((_, j) => j !== r.__i))} aria-label="Remove data source" className="text-rose-500 p-1 hover:bg-rose-50 rounded"><Trash2 className="w-4 h-4" /></button>
                    )} />
                  </DataTable>
                  {lookups.data_apis.length === 0 && <p className="px-3 py-2 text-xs text-amber-700">No Data APIs are set up yet. Add them under Setup → Data APIs &amp; Formulas.</p>}
                </div>
              )}

              {rollup && (
                <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-md px-3 py-2">
                  This KPI will total its sub-KPIs using the <b>vertical aggregation</b> on the next step. Create the sub-KPIs with <b>Sub-KPI</b> and choose this KPI as their parent.
                </p>
              )}

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <Field label="Plan (Target) Source" error={err('plan_mode')}>
                  {sel('plan_mode', [{ code: 'FORMULA', label: rollup ? 'Roll-up of child plans' : 'Formula' }, { code: 'CONSTANT', label: 'Constant' }, { code: 'NONE', label: 'None (information only)' }])}
                </Field>
                {form.plan_mode === 'CONSTANT' && <Field label="Plan Constant" required error={err('plan_constant')}>{inp('plan_constant', { type: 'number', step: 'any' })}</Field>}
                {form.plan_mode === 'FORMULA' && !rollup && (
                  <Field label="Plan Formula" error={err('plan_formula')} className="md:col-span-2">{inp('plan_formula', { className: `${inputCls(err('plan_formula'))} font-mono`, placeholder: 'e.g. mi_plan' })}</Field>
                )}
                {(!rollup || form.vertical_aggregation === 'RATIO_OF_SUMS') && (
                  <Field label="Actual Formula" error={err('actual_formula')} className="md:col-span-3"
                         hint={`Operands: ${operandNames.join(', ') || '—'} · Functions: ${lookups.functions.map((f) => f.signature).join(', ')}`}>
                    {inp('actual_formula', { className: `${inputCls(err('actual_formula'))} font-mono`, placeholder: 'e.g. nc_cases / total_mi * 100' })}
                  </Field>
                )}
                <Field label="Missing-Data Rule" error={err('missing_data_rule')} hint="Missing actuals are never silently zero">{sel('missing_data_rule', lookups.data_rules)}</Field>
                <Field label="Zero-Denominator Rule" error={err('zero_denominator_rule')} hint="Needed for ratio KPIs">{sel('zero_denominator_rule', lookups.data_rules)}</Field>
              </div>
            </div>
          )}

          {/* STEP 3: aggregation and scoring */}
          {step === 'aggregation' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <Field label="Reporting Frequency" error={err('frequency')}>{sel('frequency', lookups.frequencies)}</Field>
                <Field label="Horizontal (Time) Aggregation" error={err('horizontal_aggregation')} hint="How days/weeks combine into the month">{sel('horizontal_aggregation', lookups.horizontal_aggregations)}</Field>
                <Field label="Vertical (Hierarchy) Aggregation" error={err('vertical_aggregation')} hint="How values roll up SDI → CI → CPM">{sel('vertical_aggregation', lookups.vertical_aggregations)}</Field>
                <Field label="Precision (Decimals)" error={err('precision')}>{inp('precision', { type: 'number', min: 0, max: 6 })}</Field>
                <Field label="Rounding" error={err('rounding')}>{sel('rounding', lookups.rounding)}</Field>
              </div>
              <div className="border-t border-slate-100 pt-4 grid grid-cols-1 md:grid-cols-4 gap-4">
                <Field label="Direction" error={err('direction')}>{sel('direction', lookups.directions)}</Field>
                <Field label="Polarity Type" error={err('polarity_type')} hint="Achievement rule">{sel('polarity_type', lookups.polarity_types)}</Field>
                <Field label="Lower Limit (LL)" error={err('lower_limit')} hint="Ratio of plan, e.g. 0.9">{inp('lower_limit', { type: 'number', step: 'any' })}</Field>
                <Field label="Upper Limit (UL)" error={err('upper_limit')} hint="Ratio of plan, e.g. 1">{inp('upper_limit', { type: 'number', step: 'any' })}</Field>
                <Field label="Floor %" error={err('floor_value')}>{inp('floor_value', { type: 'number', step: 'any' })}</Field>
                <Field label="Cap %" error={err('cap_value')}>{inp('cap_value', { type: 'number', step: 'any' })}</Field>
                <Field label="Boundary">
                  <Select value={form.boundary_inclusive ? 'Y' : 'N'} onChange={(e) => set('boundary_inclusive', e.target.value === 'Y')} className={inputCls()}>
                    <option value="Y">Inclusive (≥ / ≤)</option><option value="N">Exclusive (&gt; / &lt;)</option>
                  </Select>
                </Field>
              </div>
            </div>
          )}

          {/* STEP 4: review */}
          {step === 'review' && (
            <div className="space-y-3 text-sm">
              {[
                ['Basics & Hierarchy', 'basics', [
                  ['Type', kind === 'sub' ? 'Sub-KPI' : 'Main KPI'],
                  ...(kind === 'sub' ? [['Parent KPI', `${form.parent_code}${parentName ? ` — ${parentName}` : ''}`], ['Contribution %', form.contribution_pct]] : []),
                  ['KPI Code', form.kpi_code], ['KPI Name', form.name], ['Category', form.category], ['UOM', form.unit],
                  ['Owner', ownerName], ['Effective From', form.effective_from], ['In Scorecard', form.in_scorecard ? 'Yes' : 'No'],
                ]],
                ['Data Source & Formula', 'source', [
                  ['Source Mode', rollup ? 'Roll-up of sub-KPIs' : 'Formula over Data APIs'],
                  ...(!rollup ? [['Data Sources', ops.filter((r) => r.name).map((r) => `${r.name} = ${r.api}.${r.measure}${r.group ? ` [${r.group}]` : ''}`).join(' · ')]] : []),
                  ['Plan', form.plan_mode === 'CONSTANT' ? `Constant ${form.plan_constant}` : form.plan_mode === 'NONE' ? 'None' : (form.plan_formula || (rollup ? 'Roll-up' : ''))],
                  ['Actual Formula', form.actual_formula],
                ]],
                ['Aggregation & Scoring', 'aggregation', [
                  ['Frequency', form.frequency], ['Time Aggregation', form.horizontal_aggregation], ['Hierarchy Aggregation', form.vertical_aggregation],
                  ['Direction', labelOf(lookups.directions, form.direction)], ['Polarity', form.polarity_type],
                  ['Limits', [form.lower_limit && `LL ${form.lower_limit}`, form.upper_limit && `UL ${form.upper_limit}`, form.floor_value && `floor ${form.floor_value}%`, form.cap_value && `cap ${form.cap_value}%`].filter(Boolean).join(' · ')],
                ]],
              ].map(([title, k, rows]) => (
                <section key={k} className="rounded-lg border border-slate-200">
                  <div className="flex items-center justify-between px-3 py-2 border-b border-slate-100 bg-slate-50 rounded-t-lg">
                    <h3 className="min-w-0 text-xs font-bold text-slate-600">{title}</h3>
                    <button type="button" onClick={() => setStep(k)} className="text-xs font-semibold text-[#f26522] hover:underline">Edit</button>
                  </div>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5 px-3 py-2.5">
                    {rows.map(([l, v]) => (
                      <div key={l} className="flex gap-2 min-w-0">
                        <dt className="w-36 shrink-0 text-slate-500">{l}</dt>
                        <dd className="min-w-0 break-words text-[#0d2a44] font-medium">{v === '' || v === null || v === undefined ? <span className="text-slate-400 font-normal">—</span> : String(v)}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              ))}
              <Field label="Remarks" hint="Optional note for the reviewer">
                <input value={form.remarks} onChange={(e) => set('remarks', e.target.value)} className={inputCls()} />
              </Field>
              <p className="text-xs text-slate-500">After creating, add formula tests and submit the draft for approval from the KPI page.</p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 px-5 py-3 border-t border-slate-200 bg-slate-50 rounded-b-xl">
          <div>{idx > 0 && <Btn icon={ArrowLeft} onClick={() => setStep(STEPS[idx - 1][0])}>Back</Btn>}</div>
          <div className="flex gap-2">
            <Btn onClick={onClose}>Cancel</Btn>
            {existing
              ? <Btn kind="primary" onClick={() => onOpenExisting(form.kpi_code)}>Open {form.kpi_code} → Create revision</Btn>
              : idx < STEPS.length - 1
                ? <>
                    {step !== 'basics' && <Btn busy={busy} onClick={create}>Save Draft Now</Btn>}
                    <Btn kind="primary" onClick={() => go(STEPS[idx + 1][0])}>Next <ArrowRight className="w-4 h-4 inline -mt-0.5" /></Btn>
                  </>
                : <Btn kind="primary" busy={busy} icon={Check} onClick={create}>Create Draft</Btn>}
          </div>
        </div>
      </div>
    </div>
    </Portal>
  );
}
