import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Search, Save, RotateCcw, Users, Grid3X3, History, Eye, EyeOff, Plus, X, Network, ShieldCheck, Info, Scale,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, fmtDateTime } from '../kpilib/common';
import { Avatar } from '../actions/shared';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import StickySaveBar from '../common/StickySaveBar';
import Select from '../ui/Select';
import { ViewOnlyPill } from '../targets/MyPlan';
import { desigCode } from '../../lib/designation';

const SCOPE_TONE = { NONE: 'bg-slate-100 text-slate-600 border-slate-300', DIRECT: 'bg-sky-50 text-sky-700 border-sky-200', SUBTREE: 'bg-violet-50 text-violet-700 border-violet-200' };
const SCOPE_LABEL = { NONE: 'Own KPIs Only', DIRECT: 'Direct Reports', SUBTREE: 'Whole Team Below' };

function ScopeChip({ scope, source }) {
  return (
    <span className={`text-[10px] font-bold border rounded-full px-2 py-0.5 whitespace-nowrap ${SCOPE_TONE[scope]}`} title={source === 'override' ? 'Set for this person' : 'Designation default'}>
      {SCOPE_LABEL[scope]}{source === 'override' ? ' •' : ''}
    </span>
  );
}

// ---------------------------------------------------------------- Admin: designation × KPI matrix
function MatrixTab({ lookups, setLookups, toast }) {
  const [q, setQ] = useState('');
  const [scopeFilter, setScopeFilter] = useState('');
  const [pending, setPending] = useState({}); // `${desig}|${kpi}` -> bool
  const [busy, setBusy] = useState(false);
  const cols = lookups.designations;
  const has = (d, k) => {
    const key = `${d}|${k}`;
    return key in pending ? pending[key] : lookups.matrix[d]?.includes(k);
  };
  const setCell = (d, k, val) => {
    const key = `${d}|${k}`;
    const orig = Boolean(lookups.matrix[d]?.includes(k));
    setPending((p) => { const n = { ...p }; if (val === orig) delete n[key]; else n[key] = val; return n; });
  };
  // One row per KPI: circle copies (GEN_001.1 / .2 / .3 = CI1 / CI2 / CI3) collapse into their KPI (GEN_001).
  const families = useMemo(() => {
    const map = new Map();
    lookups.kpis.forEach((k) => {
      const code = k.code.replace(/\.\d+$/, '');
      if (!map.has(code)) map.set(code, { id: code, code, name: '', variants: [] });
      map.get(code).variants.push(k);
    });
    return [...map.values()].map((f) => {
      const base = f.variants.find((v) => v.code === f.code) || f.variants[0];
      return {
        ...f, name: base.name.replace(/\s+-\s+[^-]+$/, ''),
        in_scorecard: f.variants.some((v) => v.in_scorecard),
        scopes: [...new Set(f.variants.map((v) => v.scope).filter(Boolean))],
        labels: f.variants.map((v) => v.name.match(/\s+-\s+([^-]+)$/)?.[1] || v.scope || v.code),
      };
    });
  }, [lookups.kpis]);
  // KPIs a designation gets when its box is ticked: its own level's copies (all circles), else the top-level KPI.
  const targets = (d, f) => {
    const own = f.variants.filter((v) => v.scope === d);
    if (own.length) return own;
    return f.variants.filter((v) => v.code === f.code).length ? f.variants.filter((v) => v.code === f.code) : f.variants;
  };
  const famState = (d, f) => {
    const t = targets(d, f);
    const all = t.every((v) => has(d, v.id)) && f.variants.every((v) => t.includes(v) || !has(d, v.id));
    const any = f.variants.some((v) => has(d, v.id));
    return all ? 'on' : any ? 'partial' : 'off';
  };
  const setFam = (d, f, val) => {
    const t = targets(d, f);
    f.variants.forEach((v) => setCell(d, v.id, val && t.includes(v)));
  };
  const famChanged = (d, f) => f.variants.some((v) => `${d}|${v.id}` in pending);
  // PrimeReact keeps a row's cells as they were while its data object is the same, so a ticked box would not redraw.
  // Each row carries a signature of its unsaved ticks: it is a new object (and redraws) exactly when they change.
  const pendingSig = new Map();
  Object.entries(pending).forEach(([key, val]) => { const [d, k] = key.split('|'); pendingSig.set(k, `${pendingSig.get(k) || ''}${d}:${val};`); });
  const rows = families.map((f) => ({ ...f, _sig: f.variants.map((v) => pendingSig.get(v.id) || '').join('|') })).filter((f) => (!scopeFilter || (scopeFilter === 'SCORECARD' ? f.in_scorecard : f.scopes.includes(scopeFilter)))
    && `${f.code} ${f.name} ${f.variants.map((v) => v.code).join(' ')}`.toLowerCase().includes(q.toLowerCase()));
  // A designation column sorts ticked KPIs first, then partly ticked, then not ticked.
  const tickSort = (code) => (e) => naturalSort({ data: e.data, field: (f) => ({ on: 0, partial: 1, off: 2 }[famState(code, f)]), order: e.order });
  const stop = (fn) => (e) => { e.stopPropagation(); fn(); };
  const changes = Object.entries(pending).map(([key, granted]) => { const [designation, kpi_id] = key.split('|'); return { designation, kpi_id, granted }; });
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.req('PUT', '/kpi-access/designations', { changes });
      setLookups(r); setPending({});
      toast('success', 'Designation access saved', `${r.saved.granted} granted · ${r.saved.removed} removed. Users see the change immediately.`);
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };
  const count = (d) => families.filter((f) => famState(d, f) !== 'off').length;

  return (
    <Card title="KPI Access by Designation" icon={Grid3X3}
          actions={<>{changes.length > 0 && <span className="text-[11px] font-bold text-amber-700">{changes.length} unsaved change(s)</span>}
            <Btn small icon={RotateCcw} disabled={!changes.length} onClick={() => setPending({})}>Discard</Btn>
            <Btn small kind="primary" icon={Save} busy={busy} disabled={!changes.length} onClick={save}>Save Access</Btn></>}>
      {/* The matrix is tall: keep Save reachable wherever the user has scrolled, on every screen size. */}
      <StickySaveBar show={changes.length > 0} label={`${changes.length} unsaved change(s)`}>
        <Btn small icon={RotateCcw} onClick={() => setPending({})}>Discard</Btn>
        <Btn small kind="primary" icon={Save} busy={busy} onClick={save}>Save Access</Btn>
      </StickySaveBar>
      <p className="text-xs text-slate-500 mb-3">Tick which KPIs each designation (CPM, CI, DI…) can see. Ticking a KPI for a designation gives it to everyone with that designation across all circles; each person still sees only their own circle's data. Users see a KPI on their scorecard, dashboards, analytics and KPI Library only when their designation has it, unless a manager shared or hid it for them.</p>
      <div className="flex flex-wrap gap-2 mb-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search KPI code or name…" className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-1.5 text-sm" aria-label="Search KPIs" />
        </div>
        <Select value={scopeFilter} onChange={(e) => setScopeFilter(e.target.value)} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm" aria-label="Filter KPIs">
          <option value="">All KPIs</option><option value="SCORECARD">Scorecard KPIs only</option><option value="CPM">CPM-level</option><option value="CI">CI-level</option>
        </Select>
      </div>
      <div className="rounded-lg border border-slate-200 overflow-hidden">
        <DataTable value={rows} dataKey="id" pageSize={0} label="KPIs" className="text-sm" scrollable scrollHeight="62vh"
                   rowClassName={() => 'hover:bg-orange-50/30'} emptyMessage="No KPIs match your search.">
          <Column header="KPI Code" sortable field="code" frozen headerClassName="px-3 min-w-[130px]" bodyClassName="px-3 py-1.5 bg-white" style={{ width: 130, minWidth: 130 }} headerStyle={{ background: '#f1f5f9' }} bodyStyle={{ background: '#fff' }} body={(f) => (
            <>
              <span className="font-mono text-xs font-bold text-[#0d2a44]">{f.code}</span>
              {!f.in_scorecard && <span className="ml-1 text-[9px] text-slate-400 border border-slate-200 rounded px-1">Supporting</span>}
            </>
          )} />
          <Column header="Name" sortable field="name" frozen headerClassName="min-w-[220px]" bodyClassName="py-1.5 bg-white min-w-[220px]" style={{ width: 220, minWidth: 220 }} headerStyle={{ background: '#f1f5f9' }} bodyStyle={{ background: '#fff' }} body={(f) => (
            <>
              <span className="block text-xs text-slate-600 truncate max-w-[300px]" title={f.name}>{f.name}</span>
              {f.variants.length > 1 && (
                <span className="block text-[9px] text-slate-400 truncate max-w-[300px]" title={f.variants.map((v) => `${v.code} · ${v.name}`).join('\n')}>
                  Levels: {f.labels.join(' · ')}
                </span>
              )}
            </>
          )} />
          {cols.map((d) => (
            <Column key={d.code} sortable sortField={`d_${d.code}`} sortFunction={tickSort(d.code)} alignHeader="center"
                    headerClassName="px-2 text-center min-w-[78px] normal-case"
                    header={(
                      <div className="flex flex-col items-center" title={`${d.title || desigCode(d.code)}: sort puts KPIs ticked for ${desigCode(d.code)} first`}>
                        <span className="text-xs font-extrabold text-[#0d2a44]">{desigCode(d.code)}</span>
                        <span className="text-[10px] text-slate-400 font-normal">{count(d.code)} KPIs</span>
                        <span className="flex justify-center gap-1 mt-0.5">
                          <button type="button" onClick={stop(() => rows.forEach((f) => setFam(d.code, f, true)))} className="text-[9px] text-emerald-700 hover:underline" title="Tick all visible rows">All</button>
                          <button type="button" onClick={stop(() => rows.forEach((f) => setFam(d.code, f, false)))} className="text-[9px] text-rose-600 hover:underline" title="Untick all visible rows">None</button>
                        </span>
                      </div>
                    )}
                    bodyClassName={(f) => `text-center ${famChanged(d.code, f) ? 'bg-amber-50' : ''}`}
                    body={(f) => {
                      const st = famState(d.code, f);
                      return (
                        <input type="checkbox" checked={st === 'on'} ref={(el) => { if (el) el.indeterminate = st === 'partial'; }}
                               onChange={() => setFam(d.code, f, st !== 'on')} className="w-4 h-4 accent-[#f26522] cursor-pointer"
                               title={targets(d.code, f).map((v) => v.code).join(', ')}
                               aria-label={`${desigCode(d.code)} can see ${f.name}`} />
                      );
                    }} />
          ))}
        </DataTable>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- Admin: team visibility defaults
function DefaultsTab({ lookups, setLookups, toast }) {
  const [vals, setVals] = useState(lookups.team_defaults);
  const [busy, setBusy] = useState(false);
  const dirty = JSON.stringify(vals) !== JSON.stringify(lookups.team_defaults);
  const save = async () => {
    setBusy(true);
    try { setLookups(await api.req('PUT', '/kpi-access/team-defaults', { defaults: vals })); toast('success', 'Team visibility defaults saved'); }
    catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };
  return (
    <Card title="Team Visibility by Designation (Default)" icon={Network}
          actions={<Btn small kind="primary" icon={Save} busy={busy} disabled={!dirty} onClick={save}>Save Defaults</Btn>}>
      <p className="text-xs text-slate-500 mb-3">Whose KPI data a person can see below them. Managers can override this for individual people in their team from <b>Team KPI Access</b>.</p>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {lookups.designations.map((d) => (
          <div key={d.code} className="min-w-0 rounded-lg border border-slate-200 p-3 flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0"><p className="font-bold text-sm text-[#0d2a44]">{desigCode(d.code)}</p><p className="text-[11px] text-slate-500 truncate">{d.title}</p></div>
            <Select value={vals[d.code] || 'NONE'} onChange={(e) => setVals((v) => ({ ...v, [d.code]: e.target.value }))} className={`${inputCls()} max-w-[180px]`} aria-label={`Team visibility for ${desigCode(d.code)}`}>
              {lookups.scopes.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
            </Select>
          </div>
        ))}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- KPI weightage (manager sets it per person)
const toInputs = (w) => Object.fromEntries((w?.items || []).map((k) => [k.id, k.weight == null ? '' : String(k.weight)]));

function WeightageCard({ d, busy, onSave, showCode = true, readOnly = false }) {
  const w = d.weights || { items: [], total: 0, set: false, orphans: [] };
  const MIN = w.min ?? 10, MAX = w.max ?? 50;
  const possible = w.possible ?? true;
  const [vals, setVals] = useState(() => toInputs(w));
  useEffect(() => { setVals(toInputs(d.weights)); }, [d.weights]);
  const total = Math.round(Object.values(vals).reduce((s, v) => s + (parseFloat(v) || 0), 0) * 100) / 100;
  const dirty = JSON.stringify(vals) !== JSON.stringify(toInputs(w));
  const anyVal = Object.values(vals).some((v) => v !== '' && parseFloat(v) > 0);
  // Once any weight is entered, every KPI needs one between MIN and MAX.
  const rowErr = (v) => {
    if (!anyVal) return null;
    if (v === '' || Number.isNaN(parseFloat(v))) return 'Required';
    const n = parseFloat(v);
    return n < MIN ? `Min ${MIN}%` : n > MAX ? `Max ${MAX}%` : null;
  };
  const badRows = w.items.filter((k) => rowErr(vals[k.id] ?? '')).length;
  // The weights saved total 100%. Older weights that do not are shown with their share of the score (scaled to 100%).
  const savedTotal = Math.round(w.items.reduce((s, k) => s + (k.weight || 0), 0) * 100) / 100;
  const scaled = w.set && !dirty && savedTotal > 0 && Math.abs(savedTotal - 100) >= 0.005;
  const shareOf = (k) => (scaled && k.weight != null ? Math.round((k.weight * 10000) / savedTotal) / 100 : null);
  const ok = total === 100 && badRows === 0;
  const blocker = !anyVal ? '' : badRows ? `Each KPI needs ${MIN}–${MAX}% (${badRows} to fix)` : total !== 100 ? 'Weightage must total 100%' : '';
  const split = () => {
    const ids = w.items.map((k) => k.id);
    if (!ids.length) return;
    const base = Math.floor((100 / ids.length) * 100) / 100;
    const last = Math.round((100 - base * (ids.length - 1)) * 100) / 100;
    setVals(Object.fromEntries(ids.map((id, i) => [id, String(i === ids.length - 1 ? last : base)])));
  };
  const save = () => {
    const weights = Object.fromEntries(Object.entries(vals).map(([id, v]) => [id, v === '' ? null : parseFloat(v)]));
    onSave(weights, 'KPI weightage saved');
  };
  return (
    <Card title="KPI Weightage" icon={Scale}
          actions={w.items.length > 0 && !readOnly && <>
            <Btn small onClick={split} disabled={busy || !possible}>Split Equally</Btn>
            {(w.set || anyVal) && <Btn small icon={RotateCcw} disabled={busy} onClick={() => (w.set ? onSave({}, 'Weightage cleared — equal weighting') : setVals(toInputs(w)))}>{w.set ? 'Clear All' : 'Undo'}</Btn>}
            <Btn small kind="primary" icon={Save} busy={busy} disabled={!dirty || !possible || (anyVal && !ok)} onClick={save}
                 title={blocker}>Save Weightage</Btn>
          </>}>
      <p className="text-xs text-slate-500 mb-3">
        How much each KPI counts in <b>{d.person.name}</b>'s score. Each KPI gets <b>{MIN}–{MAX}%</b> and together they must total <b>100%</b>.
        {!w.set && ' Not set yet: every scored KPI counts equally.'}
      </p>
      {w.items.length > 0 && !possible && (
        <p className="mb-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          Weightage needs {Math.ceil(100 / MAX)} to {Math.floor(100 / MIN)} KPIs ({MIN}–{MAX}% each, 100% in all). {d.person.name} has {w.items.length}
          {w.items.length < Math.ceil(100 / MAX) ? ' — share more KPIs first.' : ' — remove some KPIs first.'} Until then every scored KPI counts equally.
        </p>
      )}
      {w.items.length === 0 ? <p className="text-xs text-slate-400">This person has no KPIs yet. Give KPI access first.</p> : (
        <>
          <div className="divide-y divide-slate-100 rounded-lg border border-slate-200">
            {w.items.map((k) => {
              const v = vals[k.id] ?? '';
              const n = parseFloat(v) || 0;
              const err = rowErr(v);
              const share = shareOf(k);
              return (
                <div key={k.id} className="flex items-center gap-3 px-3 py-2">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-slate-800 truncate" title={k.name}>{showCode && <><span className="font-mono text-xs">{k.code}</span> · </>}{k.name}</p>
                    <p className="text-[10px] text-slate-500">
                      {k.source === 'shared' ? 'Shared KPI' : 'From designation'}{k.in_scorecard === false ? ' · not in scorecard' : ''}
                      {k.set_by ? ` · set by ${k.set_by}${k.set_at ? `, ${fmtDateTime(k.set_at)}` : ''}` : ''}
                    </p>
                  </div>
                  <div className="hidden sm:block w-28 h-1.5 rounded-full bg-slate-100 overflow-hidden" aria-hidden="true">
                    <div className="h-full bg-[#f26522]" style={{ width: `${Math.min(100, n)}%` }} />
                  </div>
                  <div className="w-24 shrink-0">
                    <label className="relative block">
                      <input type="number" min={MIN} max={MAX} step="0.5" inputMode="decimal" value={v} disabled={busy || !possible || readOnly}
                             onChange={(e) => setVals((s) => ({ ...s, [k.id]: e.target.value }))}
                             className={`${inputCls(!!err)} pr-7 text-right tabular-nums`} aria-label={`Weightage for ${showCode ? k.code : k.name}`}
                             aria-invalid={!!err} placeholder={`${MIN}–${MAX}`} />
                      <span className="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-slate-400">%</span>
                    </label>
                    {err && <p className="mt-0.5 text-right text-[10px] font-bold text-rose-600">{err}</p>}
                    {!err && share != null && <p className="mt-0.5 text-right text-[10px] text-slate-500" title="Share of the score: the saved weights do not total 100%, so they are scaled">= {share}% of 100</p>}
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className={`font-bold ${!anyVal ? 'text-slate-400' : ok ? 'text-emerald-700' : 'text-rose-600'}`}>
              Total {total}%{anyVal && total !== 100 && ` — ${total < 100 ? `${Math.round((100 - total) * 100) / 100}% left to give` : `${Math.round((total - 100) * 100) / 100}% too much`}`}
              {anyVal && total === 100 && badRows > 0 && ` — ${blocker}`}
              {scaled && <span className="block text-[11px] font-normal text-slate-500">Saved weights total {savedTotal}%; each KPI's share of the score is shown scaled to 100%.</span>}
            </span>
            {w.orphans?.length > 0 && <span className="text-[11px] text-amber-700">Weightage kept for KPIs this person no longer has: {w.orphans.join(', ')}. Saving removes it.</span>}
          </div>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- people + person panel (admin & manager)
function PersonPanel({ personId, lookups, toast, onChanged, isAdmin, readOnly = false }) {
  const showCode = isAdmin;   // Team KPI access (manager mode) does not show KPI codes
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const [grant, setGrant] = useState(null);
  const [pickQ, setPickQ] = useState('');
  const load = useCallback(() => api.req('GET', `/kpi-access/people/${personId}`).then(setD).catch((e) => toast('error', 'Could not load', e.message)), [personId, toast]);
  useEffect(() => { setD(null); load(); }, [load]);
  const act = async (fn, msg) => {
    setBusy(true);
    try { setD(await fn()); toast('success', msg); onChanged(); return true; } catch (e) { toast('error', 'Not changed', e.message); return false; } finally { setBusy(false); }
  };
  const setKpi = (kpi_id, mode, remarks, msg) => act(() => api.req('POST', `/kpi-access/people/${personId}/kpis`, { kpi_id, mode, remarks }), msg);
  // Share several KPIs: one request each (the same audited grant as a single share), then one summary message.
  const shareMany = async (ids, remarks) => {
    setBusy(true);
    let last = null;
    const failed = [];
    for (const id of ids) {
      try { last = await api.req('POST', `/kpi-access/people/${personId}/kpis`, { kpi_id: id, mode: 'GRANT', remarks }); }
      catch (e) { failed.push(`${d.grantable_kpis.find((k) => k.id === id)?.code || id}: ${e.message}`); }
    }
    if (last) { setD(last); onChanged(); }
    const ok = ids.length - failed.length;
    if (ok) toast('success', ok === 1 ? 'KPI shared' : `${ok} KPIs shared`, `with ${d.person.name}`);
    if (failed.length) toast('error', `${failed.length} KPI(s) not shared`, failed.join(' · '));
    setBusy(false);
    return !failed.length;
  };
  if (!d) return <Card><p className="text-sm text-slate-400">Loading…</p></Card>;
  const p = d.person;
  const choices = d.grantable_kpis.filter((k) => `${k.code} ${k.name}`.toLowerCase().includes(pickQ.toLowerCase()));

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <Avatar name={p.name} size="w-11 h-11 text-sm" />
            <div className="min-w-0">
              <p className="font-extrabold text-[#0d2a44] break-words">{p.name}</p>
              <p className="text-xs text-slate-500 break-words">{p.employee_code} · {desigCode(p.designation_code) || 'No designation'}{p.manager ? ` · reports to ${p.manager}` : ''} · {p.reports} direct report(s)</p>
            </div>
          </div>
          <div className="md:text-right">
            <p className="text-[11px] font-bold text-slate-400">Can See</p>
            <p className="text-sm font-bold text-[#0d2a44]">{d.effective_kpi_codes.length} KPI(s)</p>
          </div>
        </div>
      </Card>

      <Card title={`From Designation ${desigCode(p.designation_code) || '—'}`} icon={ShieldCheck}>
        {d.designation_kpis.length === 0 ? <p className="text-xs text-slate-400">No KPIs are mapped to this designation.</p> : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-2">
            {d.designation_kpis.map((k) => (
              <div key={k.id} className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 ${k.revoked ? 'border-rose-200 bg-rose-50/50' : 'border-slate-200'}`}>
                <div className="min-w-0">
                  <p className={`text-sm font-semibold truncate ${k.revoked ? 'text-slate-400 line-through' : 'text-slate-800'}`} title={k.name}>{showCode && <><span className="font-mono text-xs">{k.code}</span> · </>}{k.name}</p>
                  {k.revoked && <p className="text-[10px] text-rose-600">Hidden by {k.revoked_by}{k.remarks ? ` — ${k.remarks}` : ''}</p>}
                </div>
                {readOnly ? null : k.revoked
                  ? <Btn small icon={Eye} busy={busy} onClick={() => setKpi(k.id, 'CLEAR', null, `${showCode ? k.code : k.name} visible again`)}>Show</Btn>
                  : <Btn small icon={EyeOff} busy={busy} onClick={() => setKpi(k.id, 'REVOKE', null, `${showCode ? k.code : k.name} hidden for ${p.name}`)}>Hide</Btn>}
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card title="Additional KPIs Shared with This Person" icon={Plus}
            actions={!readOnly && <Btn small kind="primary" icon={Plus} onClick={() => { setGrant({ ids: [], remarks: '' }); setPickQ(''); }} disabled={!d.grantable_kpis.length}>Share KPI</Btn>}>
        {d.granted_kpis.length === 0 ? <p className="text-xs text-slate-400">Nothing shared. {readOnly ? '' : isAdmin ?'Share any KPI with this person.' : 'You can share KPIs that you can see yourself.'}</p> : (
          <div className="divide-y divide-slate-100">
            {d.granted_kpis.map((k) => (
              <div key={k.id} className="flex items-center justify-between gap-2 py-2">
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-slate-800 truncate">{showCode && <><span className="font-mono text-xs">{k.code}</span> · </>}{k.name}</p>
                  <p className="text-[10px] text-slate-500">Shared by {k.granted_by} · {fmtDateTime(k.granted_at)}{k.remarks ? ` — ${k.remarks}` : ''}</p>
                </div>
                {k.can_remove && !readOnly && <Btn small icon={X} busy={busy} onClick={() => setKpi(k.id, 'CLEAR', null, `${showCode ? k.code : k.name} no longer shared`)}>Remove</Btn>}
              </div>
            ))}
          </div>
        )}
      </Card>

      <WeightageCard d={d} busy={busy} showCode={showCode} readOnly={readOnly} onSave={(weights, msg) => act(() => api.req('PUT', `/kpi-access/people/${personId}/weights`, { weights }), msg)} />

      <Card title="Team Visibility" icon={Network}>
        <div className="flex flex-col md:flex-row md:items-center gap-3">
          <p className="text-sm text-slate-600 flex-1">Whose KPIs <b>{p.name}</b> can see below them: <ScopeChip scope={d.team.scope} source={d.team.source} /> {d.team.source === 'designation' && <span className="text-[11px] text-slate-400">(designation default)</span>}</p>
          <Select value={d.team.source === 'override' ? d.team.scope : 'DEFAULT'} disabled={busy || readOnly}
                  onChange={(e) => act(() => api.req('PUT', `/kpi-access/people/${personId}/team-view`, { scope: e.target.value }), 'Team visibility updated')}
                  className={`${inputCls()} md:max-w-[260px]`} aria-label="Team visibility">
            <option value="DEFAULT">Designation default ({SCOPE_LABEL[d.team.default]})</option>
            {lookups.scopes.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
          </Select>
        </div>
        <p className="text-xs text-slate-500 mt-2">{d.team.visible_people.length ? `Sees: ${d.team.visible_people.map((x) => x.name).join(', ')}` : p.reports ? 'Sees only their own KPIs.' : 'Has no reportees yet — applies once people report to them.'}</p>
      </Card>

      {grant && (
        <Modal title={`Share KPIs with ${p.name}`} onClose={() => setGrant(null)}
               footer={<><Btn onClick={() => setGrant(null)}>Cancel</Btn><Btn kind="primary" busy={busy} disabled={!grant.ids.length}
                 onClick={async () => { if (await shareMany(grant.ids, grant.remarks)) setGrant(null); }}>
                 {grant.ids.length > 1 ? `Share ${grant.ids.length} KPIs` : 'Share'}</Btn></>}>
          <p className="text-sm text-slate-600 mb-3">{p.name} will see the selected KPIs in their KPI Library and in a “Shared with me” section of their scorecard (with your data). They are not added to their score.</p>
          <div className="relative mb-2">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input value={pickQ} onChange={(e) => setPickQ(e.target.value)} placeholder="Search KPI…" className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-1.5 text-sm" aria-label="Search KPI to share" />
          </div>
          {choices.length > 0 && (() => {
            const allOn = choices.every((k) => grant.ids.includes(k.id));
            const someOn = choices.some((k) => grant.ids.includes(k.id));
            return (
              <div className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs">
                <label className="flex items-center gap-2 font-semibold text-slate-700 cursor-pointer">
                  <input type="checkbox" checked={allOn} ref={(el) => { if (el) el.indeterminate = someOn && !allOn; }}
                         onChange={() => setGrant({ ...grant, ids: allOn ? grant.ids.filter((id) => !choices.some((k) => k.id === id))
                           : [...new Set([...grant.ids, ...choices.map((k) => k.id)])] })}
                         className="w-4 h-4 accent-[#f26522]" aria-label="Select all KPIs shown" />
                  Select All{pickQ ? ' Shown' : ''} ({choices.length})
                </label>
                <span className="text-slate-500">{grant.ids.length} selected</span>
              </div>
            );
          })()}
          <div className="max-h-64 overflow-y-auto rounded-md border border-slate-200 divide-y divide-slate-100 mb-3">
            {choices.map((k) => {
              const on = grant.ids.includes(k.id);
              return (
                <label key={k.id} className={`flex items-center gap-2 px-3 py-2 text-sm cursor-pointer hover:bg-orange-50 ${on ? 'bg-orange-50' : ''}`}>
                  <input type="checkbox" checked={on} className="w-4 h-4 accent-[#f26522]"
                         onChange={() => setGrant({ ...grant, ids: on ? grant.ids.filter((id) => id !== k.id) : [...grant.ids, k.id] })} />
                  {showCode && <span className="font-mono text-xs font-bold">{k.code}</span>}<span className="truncate">{k.name}</span>
                </label>
              );
            })}
            {!choices.length && <p className="px-3 py-3 text-xs text-slate-400">No more KPIs to share.</p>}
          </div>
          <Field label="Note (Optional)"><input value={grant.remarks} onChange={(e) => setGrant({ ...grant, remarks: e.target.value })} className={inputCls()} placeholder="Why this KPI is shared" /></Field>
        </Modal>
      )}
    </div>
  );
}

function PeopleTab({ lookups, toast, isAdmin, readOnly }) {
  const [people, setPeople] = useState(null);
  const [sel, setSel] = useState(null);
  const [q, setQ] = useState('');
  const load = useCallback(() => api.req('GET', '/kpi-access/people').then((r) => { setPeople(r); setSel((s) => s || r[0]?.id || null); }).catch((e) => toast('error', 'Could not load team', e.message)), [toast]);
  useEffect(() => { load(); }, [load]);
  const shown = useMemo(() => (people || []).filter((p) => `${p.name} ${p.employee_code} ${p.designation_code || ''}`.toLowerCase().includes(q.toLowerCase())), [people, q]);
  if (!people) return <p className="text-sm text-slate-400 p-4">Loading…</p>;
  if (!people.length) return <Card><p className="text-sm text-slate-500">{isAdmin ? 'No employees found.' : 'You have no team members below you yet.'}</p></Card>;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[330px_minmax(0,1fr)] gap-4 items-start">
      <aside className="rounded-xl border border-slate-200 bg-white overflow-hidden lg:sticky lg:top-20">
        <div className="p-2 border-b border-slate-100 relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={isAdmin ? 'Search employees…' : 'Search my team…'} className="w-full rounded border border-slate-200 pl-7 pr-2 py-1.5 text-sm" aria-label="Search people" />
        </div>
        <ul className="max-h-[65vh] overflow-y-auto divide-y divide-slate-100">
          {shown.map((p) => (
            <li key={p.id}>
              <button onClick={() => setSel(p.id)} className={`w-full text-left px-3 py-2.5 flex items-center gap-2.5 hover:bg-orange-50/60 ${sel === p.id ? 'bg-orange-50 border-l-4 border-[#f26522]' : 'border-l-4 border-transparent'}`}>
                <Avatar name={p.name} size="w-8 h-8 text-[11px]" />
                <span className="flex-1 min-w-0">
                  <span className="block text-sm font-semibold text-slate-800 truncate">{p.name}</span>
                  <span className="block text-[11px] text-slate-500 truncate">{desigCode(p.designation_code) || '—'} · {p.kpi_count} KPI(s){p.grants ? ` · +${p.grants} shared` : ''}{p.revokes ? ` · ${p.revokes} hidden` : ''}</span>
                </span>
                <ScopeChip scope={p.team_scope} source={p.team_source} />
              </button>
            </li>
          ))}
        </ul>
      </aside>
      {sel && <PersonPanel key={sel} personId={sel} lookups={lookups} toast={toast} isAdmin={isAdmin} readOnly={readOnly} onChanged={load} />}
    </div>
  );
}

function AuditTab() {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.req('GET', '/kpi-access/audit').then(setRows).catch(() => setRows([])); }, []);
  return (
    <Card title="Access Change History" icon={History}>
      {!rows ? <p className="text-xs text-slate-400">Loading…</p> : !rows.length ? <p className="text-xs text-slate-400">No changes yet.</p> : (
        <ol className="relative border-l border-slate-200 ml-2 space-y-2.5">
          {rows.map((a, i) => (
            <li key={i} className="ml-4">
              <span className="absolute -left-1.5 w-3 h-3 rounded-full bg-[#f26522] ring-2 ring-white" />
              <p className="text-sm text-slate-700"><b>{a.actor}</b> · {a.action.replace(/_/g, ' ').toLowerCase()} · <span className="text-slate-500">{a.subject}</span></p>
              {a.detail && <p className="text-xs text-slate-500 break-words">{a.detail}</p>}
              <p className="text-[10px] text-slate-400">{fmtDateTime(a.at)}</p>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

/** mode = 'admin' (KPI Access Master) or 'manager' (Team KPI Access). */
export default function KpiAccessMaster({ mode = 'admin' }) {
  const [lookups, setLookups] = useState(null);
  const [toast, toasts] = useToasts();
  const isAdmin = mode === 'admin';
  const [tab, setTab] = useState(isAdmin ? 'matrix' : 'people');
  useEffect(() => { api.req('GET', '/kpi-access/lookups').then(setLookups).catch((e) => toast('error', 'Could not load KPI access', e.message)); }, [toast]);
  if (!lookups) return <div className="p-10 text-center text-sm text-slate-500">Loading KPI access…</div>;
  const adminAllowed = isAdmin && lookups.permissions.manage;
  // Team KPI access with View but not Edit (kpi_access:delegate_read only): see the team, change nothing
  const readOnly = !lookups.permissions.delegate && !lookups.permissions.manage;
  const TABS = adminAllowed
    ? [['matrix', 'Designation Access', Grid3X3], ['defaults', 'Team Visibility Defaults', Network], ['people', 'People & Overrides', Users], ['audit', 'History', History]]
    : [['people', 'My Team', Users], ['audit', 'History', History]];
  const current = TABS.some(([k]) => k === tab) ? tab : TABS[0][0];

  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span>A person sees <b>KPIs of their designation</b> + <b>KPIs shared with them</b> − <b>KPIs hidden for them</b>, and the KPI data of <b>their team</b> per their team visibility. Enforced on the scorecard, dashboards, analytics and KPI Library.</span>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto" role="tablist">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={current === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 whitespace-nowrap ${current === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" />{l}
          </button>
        ))}
        {readOnly && <span className="ml-auto self-center shrink-0"><ViewOnlyPill title="You can see your team's KPI access but not change it (Module Access Master: Team KPI Access View without Edit)." /></span>}
      </div>
      {current === 'matrix' && <MatrixTab lookups={lookups} setLookups={setLookups} toast={toast} />}
      {current === 'defaults' && <DefaultsTab lookups={lookups} setLookups={setLookups} toast={toast} />}
      {current === 'people' && <PeopleTab lookups={lookups} toast={toast} isAdmin={adminAllowed} readOnly={readOnly} />}
      {current === 'audit' && <AuditTab />}
      {toasts}
    </div>
  );
}
