import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ClipboardList, Info, Save, Undo2, Lock, Eye } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, inputCls, useToasts, fmtNum, fmtDateTime } from '../kpilib/common';
import PeriodPicker, { PeriodNote, usePeriod } from '../common/PeriodPicker';
import { DataTable, Column } from '../ui/DataTable';
import ProjectSummary from './ProjectSummary';

/**
 * My plan (Plan): the signed-in person's KPIs for a month.
 *   Target       given by their reporting manager - read only here
 *   My plan      what the person plans to deliver against that target - entered here
 *   Achievement  the actual (e.g. meter installations completed), from the data
 */
const dp = (unit) => (unit === '#' ? 0 : 2);
const pctCls = (a) => (a == null ? 'text-slate-400' : a >= 90 ? 'text-emerald-700' : a >= 60 ? 'text-amber-700' : 'text-rose-700');

function MyKpisView() {
  const [toast, toasts] = useToasts();
  const period = usePeriod();
  const info = period.info;
  const pKey = info ? `${info.type}|${info.key}` : null;
  const label = info?.label || '';
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [edits, setEdits] = useState({});
  const [saving, setSaving] = useState(false);
  const [view, setView] = useState('table');   // table = one row per KPI (the default view); sheet = the scorecard layout, switched to on demand
  const dirty = Object.keys(edits).length;

  // A failed or stalled request shows why and a Retry, instead of "Loading…" for ever.
  const load = useCallback(() => {
    if (!pKey) return undefined;
    const [ptype, key] = pKey.split('|');
    setData(null);
    setLoadError(null);
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 30000);
    Promise.race([
      api.req('GET', `/targets/my?period_type=${ptype}&period=${encodeURIComponent(key)}`),
      new Promise((_, no) => ctl.signal.addEventListener('abort', () => no(new Error('The server took too long to answer.')))),
    ]).then((d) => { setData(d); setEdits({}); })
      .catch((e) => setLoadError(e.message || 'The server did not answer.'))
      .finally(() => clearTimeout(timer));
  }, [pKey]);
  useEffect(() => { load(); }, [load]);
  const setVal = (k, v) => setEdits((ed) => {
    const next = { ...ed };
    if (v === (k.plan == null ? '' : String(k.plan))) delete next[k.kpi_code]; else next[k.kpi_code] = v;
    return next;
  });
  const copyTargets = () => {
    const next = {};
    (data?.kpis || []).forEach((k) => { if (k.target != null && k.plan == null) next[k.kpi_code] = String(k.target); });
    setEdits((ed) => ({ ...ed, ...next }));
  };

  const save = async () => {
    const items = [];
    for (const [kpi_code, v] of Object.entries(edits)) {
      const n = v.trim() === '' ? null : Number(v);
      if (n != null && (Number.isNaN(n) || n < 0)) { toast('error', 'Check your plan', `${kpi_code}: enter a number of 0 or more.`); return; }
      items.push({ kpi_code, plan_value: n });
    }
    setSaving(true);
    try {
      const r = await api.req('PUT', '/targets/my-plan', { period: data.period, items });
      toast('success', 'Plan saved', `${r.saved} KPI plan${r.saved === 1 ? '' : 's'} saved for ${label}.`);
      load();
    } catch (e) {
      toast('error', 'Plan not saved', e.message);
    } finally {
      setSaving(false);
    }
  };

  // KPIs as a tree: each KPI sits under its parent KPI when the parent is also one of mine (depth = indent)
  const kpis = useMemo(() => {
    const list = data?.kpis || [];
    const byCode = new Map(list.map((k) => [k.kpi_code, k]));
    const kids = new Map();
    const roots = [];
    list.forEach((k) => {
      if (k.parent_code && k.parent_code !== k.kpi_code && byCode.has(k.parent_code)) kids.set(k.parent_code, [...(kids.get(k.parent_code) || []), k]);
      else roots.push(k);
    });
    const out = [];
    const walk = (k, depth, seen) => {
      if (seen.has(k.kpi_code)) return;
      out.push({ ...k, _depth: depth, _kids: (kids.get(k.kpi_code) || []).length });
      (kids.get(k.kpi_code) || []).forEach((c) => walk(c, depth + 1, new Set([...seen, k.kpi_code])));
    };
    roots.forEach((k) => walk(k, 0, new Set()));
    return out;
  }, [data]);
  const own = kpis.filter((k) => !k.extra);
  // weightage as shares of 100% (stored weights total 100; older data that does not is scaled for display)
  const wts = useMemo(() => shownWeights(data?.kpis), [data]);
  const scored = own.filter((k) => k.target != null && k.actual != null && k.achievement != null);
  const achieved = scored.filter((k) => k.achievement >= 100).length;
  const missed = scored.length - achieved;
  // can_plan = My plan Edit (plan:enter) in Module Access Master; without it the page is view only
  const viewOnly = data ? data.can_plan === false : false;
  const editable = data?.can_edit && !viewOnly;

  return (
    <div className="space-y-4">
      {toasts}
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span className="min-w-0"><b>Target</b> is set by {data?.manager ? <b>{data.manager.name}</b> : 'your manager'}. <b>My plan</b> is your own
          commitment for the month. <b>Achievement</b> is the actual from the system (for example meter installations completed),
          compared with the target and with your plan. <b>Weightage</b> is how much each KPI counts in your score, set by your manager
          {data && !data.weightage_set && ' (not set yet, so every KPI counts equally)'}.</span>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <PeriodPicker period={period} guard={() => !dirty || window.confirm('You have an unsaved plan. Discard it?')} />
        {editable && view === 'sheet' && kpis.some((k) => k.target != null && k.plan == null) && (
          <Btn small onClick={copyTargets} title="Fill empty plans with the target">Plan = Target for Empty Ones</Btn>
        )}
        {viewOnly && <ViewOnlyPill title="You can see your targets and plan but not enter a plan (Module Access Master: My Plan View without Edit)." />}
      </div>

      {data && (
        <div className="grid gap-3 grid-cols-3">
          <Tile label="KPIs" value={fmtNum(own.length, 0)} />
          <Tile label="Target Achieved KPIs" value={fmtNum(achieved, 0)} />
          <Tile label="Target Missed KPIs" value={fmtNum(missed, 0)} />
        </div>
      )}

      <Card title={`My KPIs · ${label}`} icon={ClipboardList}>
        {loadError ? (
          <div className="p-6 text-center text-sm">
            <p className="text-rose-700 font-semibold">Your plan could not be loaded.</p>
            <p className="text-slate-500 mt-1">{loadError}</p>
            <Btn small onClick={load} className="mt-3">Retry</Btn>
          </div>
        ) : !data ? <p className="p-6 text-sm text-slate-500 text-center">Loading…</p>
          : !kpis.length ? <p className="p-6 text-sm text-slate-500 text-center">No KPIs are assigned to you yet. Ask your administrator to add them in the KPI Access Master.</p>
          : (
            <>
              {data.locked && info?.type === 'MONTH' && <p className="flex items-center gap-2 px-4 py-2 text-xs text-amber-800 bg-amber-50 border-b border-amber-200"><Lock className="w-3.5 h-3.5" />{label} is locked: plans can no longer change.</p>}
              <PeriodNote info={info} editWord="plans" />
              <div className="flex justify-end gap-1 px-4 pt-3 text-xs">
                <button type="button" onClick={() => setView('sheet')} className={`px-2.5 py-1 rounded-md border ${view === 'sheet' ? 'bg-[#0d2a44] text-white border-[#0d2a44]' : 'border-slate-200 text-slate-600'}`}>Scorecard</button>
                <button type="button" onClick={() => setView('table')} className={`px-2.5 py-1 rounded-md border ${view === 'table' ? 'bg-[#0d2a44] text-white border-[#0d2a44]' : 'border-slate-200 text-slate-600'}`}>Table</button>
              </div>
              {view === 'sheet' && <ScoreSheet kpis={kpis} weightSet={data.weightage_set} weights={wts.by} editable={editable} edits={edits} setVal={setVal} title={`${data.name || 'My'} · ${label}`} />}
              <div className="overflow-x-auto" hidden={view === 'sheet'}>
                {/* Sorts on the saved plan (k.plan), not on what is being typed, so rows stay put while editing. */}
                <DataTable value={own} dataKey="kpi_code" label="KPIs" tableClassName="w-full text-sm"
                           rowClassName={(k) => (k.kpi_code in edits ? 'bg-amber-50/60' : '')}>
                  <Column header="KPI" field="kpi_name" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                          body={(k) => (
                            <div style={{ paddingLeft: (k._depth || 0) * 22 }} className="flex items-start gap-1.5">
                              {k._depth > 0 && <span className="text-slate-300 select-none" aria-hidden="true">└</span>}
                              <span><b className="text-[#0d2a44]">{k.kpi_name}</b>
                                <span className="block text-[11px] text-slate-500">{k.kpi_code} · {k.unit}{k._kids ? ` · ${k._kids} sub-KPI${k._kids === 1 ? '' : 's'}` : ''}</span></span>
                            </div>)} />
                  <Column header={<>Weightage<span className="block font-normal normal-case text-slate-400">{data.weightage_set ? 'share of 100%' : 'in your score'}</span></>} sortable field="weight"
                          alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right"
                          body={(k) => <WeightCell w={wts.by[k.kpi_code]} set={data.weightage_set} />} />
                  <Column header={<>Target<span className="block font-normal normal-case text-slate-400">from manager</span></>} sortable field="target"
                          alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                          body={(k) => (
                            <span title={k.set_by ? `Set by ${k.set_by}${k.set_source === 'DUMMY' ? ' (sample)' : ''}` : ''}>
                              {k.no_target ? <span className="text-slate-300">—</span> : k.target == null ? <span className="text-slate-400">Not given</span> : <b>{fmtNum(k.target, dp(k.unit))}{k.target_label ? <span className="ml-1 text-[11px] font-normal text-slate-500">{k.target_label}</span> : null}</b>}
                              {k.set_by && <span className="block text-[11px] text-slate-400">by {k.set_by}{k.set_source === 'DUMMY' ? ' · sample' : ''}</span>}
                            </span>
                          )} />
                  {/* My plan is shown read-only here (no input boxes), styled like the Target column. */}
                  <Column header={<>My Plan<span className="block font-normal normal-case text-slate-400">your plan</span></>} sortable field="plan"
                          alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                          body={(k) => {
                            if (k.no_plan || k.plan == null) return <span className="text-slate-300">—</span>;
                            const caption = k.plan_locked ? 'from upload'
                              : k.plan_set_at ? `${k.plan_source === 'DUMMY' ? 'Sample · ' : ''}${fmtDateTime(k.plan_set_at)}` : null;
                            return (
                              <span title={k.plan_remarks || ''}>
                                <b>{fmtNum(k.plan, dp(k.unit))}</b>
                                {caption && <span className="block text-[11px] text-slate-400">{caption}</span>}
                              </span>
                            );
                          }} />
                  <Column header={<>Achievement<span className="block font-normal normal-case text-slate-400">actual</span></>} sortable field="actual"
                          alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                          body={(k) => <span title={k.actual_note || ''}>{k.actual == null ? <span className={k.actual_note ? 'text-[11px] text-slate-400' : 'text-slate-400'}>{k.actual_note || '—'}</span> : fmtNum(k.actual, dp(k.unit))}</span>} />
                  <Column header="Vs Target" sortable field="achievement" alignHeader="right" headerClassName="px-3 py-2 text-right"
                          bodyClassName={(k) => `px-3 py-2 text-right tabular-nums font-bold ${pctCls(k.achievement)}`}
                          body={(k) => (k.achievement == null ? '—' : `${fmtNum(k.achievement, 1)}%`)} />
                  <Column header="Vs Plan" sortable field="plan_achievement" alignHeader="right" headerClassName="px-3 py-2 text-right"
                          bodyClassName={(k) => `px-3 py-2 text-right tabular-nums ${pctCls(k.plan_achievement)}`}
                          body={(k) => (k.plan_achievement == null ? '—' : `${fmtNum(k.plan_achievement, 1)}%`)} />
                </DataTable>
                {data.weightage_set && wts.scaled && (
                  <p className="px-4 py-2 text-[11px] text-slate-500">The weightage set for you totals {fmtNum(wts.stored, 2)}%; it is shown scaled to 100%.</p>
                )}
              </div>
            </>
          )}
      </Card>

      {data?.installer_days && <InstallerDays d={data.installer_days} label={label} />}

      {dirty > 0 && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-lg">
          <span className="text-sm text-[#0d2a44]"><b>{dirty}</b> plan{dirty === 1 ? '' : 's'} changed for {label}</span>
          <span className="flex flex-wrap gap-2">
            <Btn icon={Undo2} onClick={() => setEdits({})} disabled={saving}>Discard</Btn>
            <Btn kind="primary" icon={Save} onClick={save} disabled={saving}>{saving ? 'Saving…' : 'Save My Plan'}</Btn>
          </span>
        </div>
      )}
    </div>
  );
}

// Shown on pages the person may open but not change (Module Access Master: View ticked, Edit not).
export function ViewOnlyPill({ title }) {
  return (
    <span title={title} className="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-slate-100 px-2.5 py-0.5 text-[11px] font-bold text-slate-600 whitespace-nowrap">
      <Eye className="w-3 h-3" />View only
    </span>
  );
}

/**
 * Weightage as shown, by KPI code: the stored weights, which total 100%. If a person's stored weights do not add up
 * to 100 (older data), they are scaled to 100 for display (rounded to 2 decimals, the remainder on the largest), so
 * the column always reads as shares of the score. { by: {code: %}, stored: total stored, scaled: bool }.
 */
export function shownWeights(rows) {
  const list = (rows || []).filter((k) => k && k.weight != null && Number.isFinite(+k.weight));
  const stored = Math.round(list.reduce((s, k) => s + +k.weight, 0) * 100) / 100;
  const by = Object.fromEntries(list.map((k) => [k.kpi_code, +k.weight]));
  if (!list.length || stored <= 0 || Math.abs(stored - 100) < 0.005) return { by, stored, scaled: false };
  const out = Object.fromEntries(list.map((k) => [k.kpi_code, Math.round((+k.weight * 10000) / stored) / 100]));
  const big = list.reduce((a, k) => (+k.weight > +a.weight ? k : a), list[0]).kpi_code;
  const rest = Math.round((100 - Object.values(out).reduce((s, v) => s + v, 0)) * 100) / 100;
  out[big] = Math.round((out[big] + rest) * 100) / 100;
  return { by: out, stored, scaled: true };
}

// The KPI's weightage in the person's score (set by the manager in Team KPI access); "Equal" when none is set.
export function WeightCell({ w, set }) {
  if (!set) return <span className="text-xs text-slate-400" title="No weightage set: every scored KPI counts equally">Equal</span>;
  if (w == null) return <span className="text-slate-400" title="No weightage for this KPI">—</span>;
  return (
    <span className="inline-flex items-center gap-2 justify-end">
      <span className="hidden sm:block w-12 h-1.5 rounded-full bg-slate-100 overflow-hidden" aria-hidden="true">
        <span className="block h-full bg-[#f26522]" style={{ width: `${Math.min(100, w * 2)}%` }} />
      </span>
      <b className="tabular-nums text-[#0d2a44]">{fmtNum(w, w % 1 ? 2 : 0)}%</b>
    </span>
  );
}

function Tile({ label, value, small }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 min-w-0">
      <p className="text-[11px] font-bold text-slate-500 truncate" title={label}>{label}</p>
      <p className={`${small ? 'text-base' : 'text-2xl'} font-extrabold text-[#0d2a44] tabular-nums truncate`} title={typeof value === 'string' ? value : undefined}>{value ?? '—'}</p>
    </div>
  );
}


// ---- Scorecard layout: the project scorecard report (one block per parameter), paged ------------------------------
// column = [title, KPI code, field of that KPI's row, kind]   kind: p percent (default number)
const SHEET = [
  { title: 'Meter Installation', freq: 'Monthly', score: 'GEN_001', cols: [['Plan', 'GEN_001', 'plan'], ['Target', 'GEN_001', 'target'], ['Actual', 'GEN_001', 'actual'], ['% completed', 'GEN_001', 'plan_achievement', 'p']] },
  { title: 'SAT', freq: 'Monthly', score: 'GEN_002', cols: [['Plan', 'GEN_002', 'plan'], ['Actual', 'GEN_002', 'actual'], ['% completed', 'GEN_002', 'plan_achievement', 'p']] },
  { title: 'Meter Devolution', freq: 'Cumulative', score: 'GEN_003', cols: [['Scope (Cumulative N-1 MI - NSC)', 'GEN_003', 'plan'], ['Actual', 'GEN_003', 'actual'], ['% Devolved', 'GEN_003', 'plan_achievement', 'p']] },
  { title: 'MI Productivity', freq: 'Monthly', score: 'GEN_009', cols: [['Actual MI for the month', 'GEN_001', 'actual'], ['Project team count', 'GEN_009A', 'actual'], ['MI productivity', 'GEN_009', 'actual']] },
  { title: 'Inventory', freq: 'Cumulative', score: 'GEN_006', cols: [['Opening inventory at start of the month (A)', 'GEN_006A', 'actual'], ['Daily run rate (B)', 'GEN_006B', 'actual'], ['Inventory days C = (A-B) / daily run rate', 'GEN_006', 'actual']] },
  { title: 'SLA', freq: 'Cumulative', score: 'GEN_005', cols: [['SLA penalty', 'GEN_005', 'actual', 'p']] },
  { title: 'Installation cost per meter', freq: 'Cumulative', score: 'GEN_007', cols: [['Installation cost', 'GEN_007A', 'actual'], ['Cost per meter', 'GEN_007', 'actual']] },
  { title: 'O&M', freq: 'Cumulative', score: 'GEN_004', cols: [['Total MI', 'GEN_004B', 'actual'], ['Never-Comm meters', 'GEN_004A', 'actual'], ['Never-Comm %', 'GEN_004', 'actual', 'p'], ['Non-Comm %', 'GEN_010', 'actual', 'p'], ['Live %', 'GEN_011', 'actual', 'p']] },
  { title: 'Unmapped cases (HES vs WFM)', freq: 'Cumulative', score: 'GEN_012', cols: [['Meter count in HES', 'GEN_012A', 'actual'], ['Meter count in WFM', 'GEN_008A', 'actual'], ['Gap (unmapped)', 'GEN_012', 'actual']] },
];
const PER_PAGE = 4;
const TH = 'border border-slate-300 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700 text-left align-bottom';
const TD = 'border border-slate-300 px-2 py-1.5 text-right tabular-nums';

export function ScoreSheet({ kpis, weightSet, weights, editable, edits, setVal, title }) {
  const [page, setPage] = useState(0);
  const by = useMemo(() => new Map(kpis.map((k) => [k.kpi_code, k])), [kpis]);
  // every KPI that is not part of a fixed block above still gets a block of its own (Plan / Target / Actual / %), so none is missing
  const blocks = useMemo(() => {
    const used = new Set(SHEET.flatMap((b) => b.cols.map((c) => c[1])));
    const rest = kpis.filter((k) => !used.has(k.kpi_code)).map((k) => ({
      title: k.kpi_name, freq: 'Monthly', score: k.kpi_code,
      cols: [['Plan', k.kpi_code, 'plan'], ['Target', k.kpi_code, 'target'], ['Actual', k.kpi_code, 'actual'], ['% completed', k.kpi_code, 'achievement', 'p']],
    }));
    return [...SHEET, ...rest];
  }, [kpis]);
  const pages = Math.max(1, Math.ceil(blocks.length / PER_PAGE));
  const cur = Math.min(page, pages - 1);
  const shown = blocks.slice(cur * PER_PAGE, cur * PER_PAGE + PER_PAGE);

  const cell = ([, code, field, kind]) => {
    const k = by.get(code);
    const dash = <span className="text-slate-300">—</span>;
    if (!k) return dash;
    if ((field === 'plan' && k.no_plan) || (field === 'target' && k.no_target)) return dash;
    const v = k[field];
    if (field === 'plan' && editable && !k.extra && !k.plan_locked && !k.no_plan) {
      const val = k.kpi_code in edits ? edits[k.kpi_code] : (k.plan == null ? '' : String(k.plan));
      return <input type="number" min="0" step="any" value={val} onChange={(e) => setVal(k, e.target.value)} placeholder="Enter plan"
                    aria-label={`My plan for ${k.kpi_name}`} className={`${inputCls()} w-28 text-right tabular-nums`} />;
    }
    return (
      <>
        {v == null ? dash : kind === 'p' ? `${fmtNum(v, 1)}%` : fmtNum(v, dp(k.unit))}
        {field === 'actual' && k.target != null && k.target_label && <span className="block text-[10px] font-normal text-slate-400">Target {k.target_label}</span>}
        {field === 'actual' && k.limits && <span className="block text-[10px] font-normal text-slate-400">Limits {k.limits.lower != null ? `${k.limits.lower * 100}%` : '—'} to {k.limits.upper != null ? `${k.limits.upper * 100}%` : '—'}</span>}
      </>
    );
  };

  return (
    <div className="p-3">
      <div className="bg-[#0d2a44] text-white text-center text-sm font-bold py-1.5 rounded-t-md">{title}</div>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr><th className={`${TH} w-12`}>S.No.</th><th className={`${TH} w-36`}>Parameter</th><th className={TH}>Evaluation criteria</th><th className={`${TH} w-28`}>Score</th></tr>
        </thead>
        {shown.map((b, i) => {
          const sk = by.get(b.score);
          const n = cur * PER_PAGE + i + 1;
          const unit = sk?.unit === '#' ? 'Nos.' : sk?.unit || '';
          return (
            <tbody key={b.title + n}>
              <tr className="bg-slate-100"><td className="border border-slate-300 px-2 py-1 font-bold text-[#0d2a44]">{n}</td>
                <td colSpan={3} className="border border-slate-300 px-2 py-1 font-bold italic text-[#0d2a44]">{b.title}</td></tr>
              <tr>
                <td className="border border-slate-300" />
                <td className="border border-slate-300 px-2 py-1 text-xs font-semibold text-slate-600 align-top">{b.freq}</td>
                <td className="border border-slate-300 p-0">
                  <table className="w-full border-collapse">
                    <thead><tr>{b.cols.map((c) => <th key={c[0]} className={`${TH} border-t-0 border-l-0 last:border-r-0`}>{c[0]}</th>)}</tr></thead>
                    <tbody><tr>{b.cols.map((c) => <td key={`${c[0]}v`} className={`${TD} border-b-0 border-l-0 last:border-r-0 text-base`}>{cell(c)}</td>)}</tr></tbody>
                  </table>
                </td>
                <td className="border border-slate-300 px-2 py-1 align-top text-right">
                  <span className="block text-[11px] text-slate-500">{(() => { const w = sk ? (weights && weights[sk.kpi_code] != null ? weights[sk.kpi_code] : sk.weight) : null; return weightSet && w != null ? `(out of ${fmtNum(w, w % 1 ? 2 : 0)})` : '(out of —)'; })()}</span>
                  <span className="block text-lg font-bold text-slate-300">—</span>
                </td>
              </tr>
              <tr><td className="border border-slate-300" /><td className="border border-slate-300 px-2 py-0.5 text-xs text-slate-500">{unit}</td><td colSpan={2} className="border border-slate-300" /></tr>
            </tbody>
          );
        })}
      </table>
      <div className="flex flex-wrap items-center justify-between gap-2 pt-3 text-xs text-slate-600">
        <span>Parameters {cur * PER_PAGE + 1}–{Math.min(blocks.length, cur * PER_PAGE + PER_PAGE)} of {blocks.length}</span>
        <span className="flex items-center gap-1">
          <button type="button" disabled={cur === 0} onClick={() => setPage(cur - 1)} className="px-2.5 py-1 rounded-md border border-slate-200 disabled:opacity-40">Previous</button>
          {Array.from({ length: pages }, (_, p) => (
            <button key={p} type="button" onClick={() => setPage(p)} aria-label={`Page ${p + 1}`}
                    className={`w-7 py-1 rounded-md border ${p === cur ? 'bg-[#0d2a44] text-white border-[#0d2a44]' : 'border-slate-200'}`}>{p + 1}</button>
          ))}
          <button type="button" disabled={cur >= pages - 1} onClick={() => setPage(cur + 1)} className="px-2.5 py-1 rounded-md border border-slate-200 disabled:opacity-40">Next</button>
        </span>
      </div>
    </div>
  );
}


// Installer-days: why productivity is not "installers x days". It counts only the days an installer actually installed.
function InstallerDays({ d, label }) {
  const row = (k, v, hint) => (
    <div className="flex items-baseline justify-between gap-3 border-b border-slate-100 py-1.5 text-sm">
      <span className="text-slate-600">{k}{hint && <span className="block text-[11px] text-slate-400">{hint}</span>}</span>
      <b className="tabular-nums text-[#0d2a44]">{v}</b>
    </div>
  );
  return (
    <Card title={`Installer-days · ${label}`} icon={ClipboardList}>
      <div className="p-4 grid gap-4 md:grid-cols-2">
        <div>
          {row('Installers', fmtNum(d.installers, 0), 'Different installers with at least one valid meter')}
          {row('Days with installations', fmtNum(d.days_with_installs, 0), 'Dates that have at least one valid meter')}
          {row('Working days of the month so far', fmtNum(d.calendar_days, 0), 'Monday to Saturday, up to the day of the figures')}
          {row('Installers × days (if everyone worked every day)', fmtNum(d.full_attendance_days, 0))}
          {row('Installer-days actually worked', fmtNum(d.installer_days, 0), 'Each installer on each date they installed, counted once')}
          {row('Installer-days with no installation', fmtNum(d.absent_days, 0), 'An installer who did not install on a day')}
          {row('Attendance', d.attendance_pct == null ? '—' : `${fmtNum(d.attendance_pct, 1)}%`)}
        </div>
        <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600 space-y-2">
          <p><b className="text-[#0d2a44]">MI productivity</b> = {fmtNum(d.mi, 0)} valid meters ÷ {fmtNum(d.installer_days, 0)} installer-days = <b>{d.productivity == null ? '—' : fmtNum(d.productivity, 2)}</b> meters per installer per day.</p>
          <p>It is not installers × days of the month. An installer who was absent, on leave or idle on a day has no installation that day, so that day is left out of the divisor. Using installers × days ({fmtNum(d.full_attendance_days, 0)}) would give <b>{d.productivity_if_all_present == null ? '—' : fmtNum(d.productivity_if_all_present, 2)}</b>, which understates what a working installer does.</p>
          <p className="text-slate-400">Counted from the WFM installations up to {d.to}. An installer on duty who installed nothing is not visible in WFM, so cannot be counted.</p>
        </div>
      </div>
    </Card>
  );
}


/** My KPIs: the person's own KPIs (target / plan / actual) or the project summary report. */
export default function MyPlan({ summaryOnly = false }) {
  const [top, setTop] = useState(summaryOnly ? 'summary' : 'mine');   // a CPM sees the project summary only
  return (
    <div className="space-y-4">
      {!summaryOnly && <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs font-semibold" role="group" aria-label="My KPIs view">
        {[['mine', 'My KPIs'], ['summary', 'Project summary']].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={top === id} onClick={() => setTop(id)}
                  className={`px-3 py-1.5 rounded-md ${top === id ? 'bg-[#0d2a44] text-white' : 'text-slate-600'}`}>{label}</button>
        ))}
      </div>}
      {top === 'mine' && !summaryOnly ? <MyKpisView /> : <ProjectSummary />}
    </div>
  );
}

