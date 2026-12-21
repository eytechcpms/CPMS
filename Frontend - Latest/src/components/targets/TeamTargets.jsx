import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Crosshair, ChevronDown, Info, Save, Undo2, Search, Lock } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, inputCls, useToasts, fmtNum, fmtDateTime } from '../kpilib/common';
import { usePaged } from '../ui/paging';
import { WeightCell, ViewOnlyPill, shownWeights } from './MyPlan';
import PeriodPicker, { PeriodNote, usePeriod } from '../common/PeriodPicker';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';
import { desigCode } from '../../lib/designation';

/**
 * Team targets (My team): a manager gives each direct report a monthly target for every KPI the person owns.
 * The target becomes that person's plan on their KPI tree, scorecard and results. Admin / leadership can open any
 * manager's team, and the people who have no reporting manager.
 */
const key = (e, k) => `${e}|${k}`;
const dp = (unit) => (unit === '#' ? 0 : 2);
const SOURCE = { MANAGER: 'Manager', ADMIN: 'Admin', DUMMY: 'Sample' };

function band(a) {
  if (a == null) return 'text-slate-400';
  if (a >= 90) return 'text-emerald-700';
  if (a >= 60) return 'text-amber-700';
  return 'text-rose-700';
}

export default function TeamTargets() {
  const [toast, toasts] = useToasts();
  const period = usePeriod();
  const info = period.info;
  const [managerId, setManagerId] = useState('');
  const [managers, setManagers] = useState([]);
  const [data, setData] = useState(null);
  const [edits, setEdits] = useState({});
  const [open, setOpen] = useState({});
  const [q, setQ] = useState('');
  const [saving, setSaving] = useState(false);
  const dirty = Object.keys(edits).length;

  const pKey = info ? `${info.type}|${info.key}` : null;
  const label = info?.label || '';
  const load = useCallback(() => {
    if (!pKey) return;
    const [ptype, key] = pKey.split('|');
    setData(null);
    api.req('GET', `/targets/team?period_type=${ptype}&period=${encodeURIComponent(key)}${managerId ? `&manager_id=${managerId}` : ''}`)
      .then((d) => { setData(d); setEdits({}); })
      .catch((e) => toast('error', 'Could not load team targets', e.message));
  }, [pKey, managerId, toast]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (data?.can_pick_manager && !managers.length) {
      api.req('GET', '/targets/managers').then(setManagers).catch(() => {});
    }
  }, [data, managers.length]);

  const change = (fn) => {
    if (dirty && !window.confirm('You have unsaved targets. Discard them?')) return;
    fn();
  };

  const people = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (data?.people || []).filter((p) => !s || `${p.name} ${p.employee_code} ${p.designation || ''}`.toLowerCase().includes(s));
  }, [data, q]);
  const { rows, pager } = usePaged(people, 10, 'people');

  const setVal = (p, k, v) => setEdits((ed) => {
    const next = { ...ed };
    const orig = k.target == null ? '' : String(k.target);
    if (v === orig) delete next[key(p.id, k.kpi_code)]; else next[key(p.id, k.kpi_code)] = v;
    return next;
  });

  const save = async () => {
    const items = [];
    for (const [k, v] of Object.entries(edits)) {
      const [employee_id, kpi_code] = k.split('|');
      const n = v.trim() === '' ? null : Number(v);
      if (n != null && (Number.isNaN(n) || n < 0)) { toast('error', 'Check the targets', `${kpi_code}: enter a number of 0 or more.`); return; }
      items.push({ employee_id, kpi_code, target_value: n });
    }
    setSaving(true);
    try {
      const r = await api.req('PUT', '/targets/team', { period: data.period, manager_id: managerId || null, items });
      toast('success', 'Targets saved', `${r.saved} target${r.saved === 1 ? '' : 's'} updated for ${label}.`);
      load();
    } catch (e) {
      toast('error', 'Targets not saved', e.message);
    } finally {
      setSaving(false);
    }
  };

  const scoredKpis = (data?.people || []).flatMap((p) => p.kpis || []).filter((k) => k.achievement != null);
  const measured = scoredKpis.length;   // KPIs with a target and an actual
  const met = scoredKpis.filter((k) => k.achievement >= 100).length;
  const editable = data?.can_edit;

  return (
    <div className="space-y-4">
      {toasts}
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span className="min-w-0">You give the <b>target</b>. Each person then enters their own <b>plan</b> against it in Plan › My plan, and you see it
          here. <b>Achievement</b> is the actual from the system, compared with your target. Targets marked <b>Sample</b> are
          placeholders until you set your own. Clear a box to remove a target.</span>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <PeriodPicker period={period} guard={() => !dirty || window.confirm('You have unsaved targets. Discard them?')} />
        {data?.can_pick_manager && (
          <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500 min-w-0 max-w-full">Team Of
            <Select className={`${inputCls()} w-full sm:w-72 font-normal text-slate-800`} value={managerId}
                    onChange={(e) => { const v = e.target.value; change(() => setManagerId(v)); }}>
              <option value="">My own team</option>
              <option value="none">People with no reporting manager (set by admin)</option>
              {managers.map((m) => <option key={m.id} value={m.id}>{m.name} · {desigCode(m.designation) || '—'} · {m.reports} report{m.reports === 1 ? '' : 's'}</option>)}
            </Select>
          </label>
        )}
        <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500 min-w-0 max-w-full">Find a Person
          <span className="relative">
            <Search className="w-4 h-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, code or designation"
                   className={`${inputCls()} w-full sm:w-60 pl-8 font-normal text-slate-800`} />
          </span>
        </label>
        {data?.read_only && <ViewOnlyPill title="You can see your team's targets but not change them (Module Access Master: Team Targets View without Edit)." />}
      </div>

      {data && (
        <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
          <Tile label="Team" value={data.manager?.name} small />
          <Tile label="Team members" value={fmtNum(data.people.length, 0)} />
          <Tile label="KPI Target Met" value={`${fmtNum(met, 0)} / ${fmtNum(measured, 0)}`} />
          <Tile label={info?.type === 'MONTH' ? 'Month' : 'Period'} value={info?.type !== 'MONTH' || data.read_only ? 'View only' : data.locked ? 'Locked' : 'Open'} small hint="What is Open in month? Open means the month is not locked yet, so targets can still be set or changed. Locked means targets can no longer change. View only is shown for periods other than a month." />
        </div>
      )}

      <Card title={`Targets · ${label}`} icon={Crosshair}>
        {!data ? <p className="p-6 text-sm text-slate-500 text-center">Loading…</p>
          : !data.people.length ? <p className="p-6 text-sm text-slate-500 text-center">No one reports to {managerId ? 'this manager' : 'you'} yet.</p>
          : (
            <>
              {data.locked && info?.type === 'MONTH' && <p className="flex items-center gap-2 px-4 py-2 text-xs text-amber-800 bg-amber-50 border-b border-amber-200"><Lock className="w-3.5 h-3.5" />{label} is locked: targets can no longer change.</p>}
              <PeriodNote info={info} />
              <ul className="divide-y divide-slate-100">
                {rows.map((p) => {
                  const isOpen = open[p.id] ?? rows.length <= 3;
                  return (
                    <li key={p.id}>
                      <button className="w-full flex items-center gap-3 px-4 py-3 text-left hover:bg-slate-50/70" onClick={() => setOpen((o) => ({ ...o, [p.id]: !isOpen }))}>
                        <ChevronDown className={`w-4 h-4 shrink-0 text-slate-400 transition-transform ${isOpen ? '' : '-rotate-90'}`} />
                        <span className="flex-1 min-w-0">
                          <b className="block truncate text-[#0d2a44]" title={p.name}>{p.name}</b>
                          <span className="block text-[11px] text-slate-500 truncate">{p.employee_code} · {desigCode(p.designation) || '—'}{p.project ? ` · ${p.project}` : ''}</span>
                        </span>
                        {p.kpi_count > 0 && (
                          <span className={`hidden sm:inline text-[10px] font-bold rounded-full border px-2 py-0.5 whitespace-nowrap ${p.weightage_set ? 'border-orange-200 bg-orange-50 text-[#c2410c]' : 'border-slate-200 bg-slate-50 text-slate-500'}`}
                                title={p.weightage_set ? 'KPI weightage set in Team KPI access' : 'No weightage set: every KPI counts equally'}>
                            {p.weightage_set ? 'Weightage Set' : 'Equal Weightage'}
                          </span>
                        )}
                        <span className={`text-xs font-bold whitespace-nowrap ${p.kpi_count && p.targets_set === p.kpi_count ? 'text-emerald-700' : 'text-amber-700'}`}>
                          {p.kpi_count ? `${p.targets_set}/${p.kpi_count} targets` : 'No KPIs assigned'}
                        </span>
                      </button>
                      {isOpen && p.kpis.length > 0 && (
                        <div className="overflow-x-auto px-4 pb-4">
                          {/* Target sorts on the saved target (k.target), not on what is being typed, so rows stay put while editing. */}
                          <DataTable value={p.kpis} dataKey="kpi_code" label="KPIs" tableClassName="w-full text-sm"
                                     rowClassName={(k) => (key(p.id, k.kpi_code) in edits ? 'bg-amber-50/60' : '')}>
                            <Column header="KPI" sortable field="kpi_name" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                                    body={(k) => <><b className="text-[#0d2a44]">{k.kpi_name}</b><span className="block text-[11px] text-slate-500">{k.kpi_code}</span></>} />
                            <Column header="UOM" sortable field="unit" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-slate-600" body={(k) => k.unit} />
                            <Column header="Weightage" sortable field="weight" alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right"
                                    body={(k) => <WeightCell w={shownWeights(p.kpis).by[k.kpi_code]} set={p.weightage_set} />} />
                            <Column header={<>Target<span className="block font-normal normal-case text-slate-400">you give</span></>} sortable field="target"
                                    alignHeader="right" headerClassName="px-3 py-2 text-right w-36" bodyClassName="px-3 py-2 text-right"
                                    body={(k) => {
                                      const kk = key(p.id, k.kpi_code);
                                      const val = kk in edits ? edits[kk] : (k.target == null ? '' : String(k.target));
                                      return (
                                        <input type="number" min="0" step="any" inputMode="decimal" value={val} disabled={!editable}
                                               aria-label={`Target for ${p.name}, ${k.kpi_name}`} placeholder="Not set"
                                               onChange={(e) => setVal(p, k, e.target.value)}
                                               className={`${inputCls()} w-32 text-right tabular-nums`} />
                                      );
                                    }} />
                            <Column header={<>Plan<span className="block font-normal normal-case text-slate-400">by {p.name.split(' ')[0]}</span></>} sortable field="plan"
                                    alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                                    body={(k) => (
                                      <span title={k.plan_remarks || ''}>
                                        {k.plan == null ? <span className="text-slate-400">Not entered</span> : fmtNum(k.plan, dp(k.unit))}
                                        {k.plan != null && k.plan_source === 'DUMMY' && <span className="block text-[11px] text-slate-400">sample</span>}
                                      </span>
                                    )} />
                            <Column header="Actual" sortable field="actual" alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                                    body={(k) => <span title={k.actual_note || ''}>{k.actual == null ? (k.actual_note ? <span className="text-[11px] text-slate-400">{k.actual_note}</span> : '—') : fmtNum(k.actual, dp(k.unit))}</span>} />
                            <Column header="Achievement" sortable field="achievement" alignHeader="right" headerClassName="px-3 py-2 text-right"
                                    bodyClassName={(k) => `px-3 py-2 text-right tabular-nums font-bold ${band(k.achievement)}`}
                                    body={(k) => (k.achievement == null ? '—' : `${fmtNum(k.achievement, 1)}%`)} />
                            <Column header="Set By" sortable field="set_by" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-xs text-slate-600 whitespace-nowrap"
                                    body={(k) => (
                                      <span title={k.remarks || ''}>
                                        {k.set_by ? <>{k.set_by}<span className={`ml-1.5 rounded px-1.5 py-0.5 text-[10px] font-bold ${k.set_source === 'DUMMY' ? 'bg-slate-100 text-slate-500' : 'bg-emerald-50 text-emerald-700'}`}>{SOURCE[k.set_source] || k.set_source}</span>
                                          <span className="block text-[11px] text-slate-400">{fmtDateTime(k.set_at)}</span></> : <span className="text-slate-400">—</span>}
                                      </span>
                                    )} />
                          </DataTable>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
              {pager}
            </>
          )}
      </Card>

      {dirty > 0 && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-lg">
          <span className="text-sm text-[#0d2a44]"><b>{dirty}</b> target{dirty === 1 ? '' : 's'} changed for {label}</span>
          <span className="flex flex-wrap gap-2">
            <Btn icon={Undo2} onClick={() => setEdits({})} disabled={saving}>Discard</Btn>
            <Btn kind="primary" icon={Save} onClick={save} disabled={saving}>{saving ? 'Saving…' : 'Save Targets'}</Btn>
          </span>
        </div>
      )}
    </div>
  );
}

function Tile({ label, value, small, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 min-w-0" title={hint}>
      <p className="text-[11px] font-bold text-slate-500 truncate" title={hint || label}>{label}</p>
      <p className={`${small ? 'text-base' : 'text-2xl'} font-extrabold text-[#0d2a44] tabular-nums truncate`} title={typeof value === 'string' ? value : undefined}>{value ?? '—'}</p>
    </div>
  );
}
