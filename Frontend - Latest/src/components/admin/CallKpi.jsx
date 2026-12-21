import React, { useEffect, useMemo, useState } from 'react';
import { PlayCircle, Loader2, Info, AlertTriangle, RotateCcw, FileSpreadsheet } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, inputCls } from '../kpilib/common';
import Select from '../ui/Select';
import { titleCase } from '../../lib/titleCase';
import { DataTable, Column, naturalSort } from '../ui/DataTable';

/**
 * Call KPI (Setup): pick a KPI, a place (State > Zone > Project > CI > DI > SDI, as deep as you choose) and a period
 * (day, week, month, quarter, half-year, year), then press Call KPI. The KPI's own formula from the KPI Library is
 * evaluated on the source data of that place and period; below it the same KPI is split one level down.
 */
const today = () => new Date().toISOString().slice(0, 10);
const nf = (v, d = 2) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }));
const show = (v, unit) => (v == null ? '–' : unit === 'INR' ? `₹${nf(v, 0)}` : unit === '%' ? `${nf(v)} %` : nf(v, Math.abs(+v) < 100 ? 2 : 0));
const EMPTY = { state: '', zone: '', tender: '', circle: '', division: '', subdivision: '' };

function Pick({ label, value, onChange, options, any = 'All', disabled }) {
  return (
    <Field label={label}>
      <Select className={inputCls(false, disabled)} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        <option value="">{any}</option>
        {options.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
      </Select>
    </Field>
  );
}

export default function CallKpi() {
  const [opts, setOpts] = useState(null);
  const [error, setError] = useState(null);
  const [kpi, setKpi] = useState('');
  const [sel, setSel] = useState(EMPTY);
  const [period, setPeriod] = useState('MONTH');
  const [on, setOn] = useState(today());
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const [callErr, setCallErr] = useState(null);

  const load = () => {
    setError(null);
    api.req('GET', '/kpi-call/options').then((o) => { setOpts(o); setKpi((k) => k || o.kpis[0]?.code || ''); })
      .catch((e) => setError(e.message || 'Could not load'));
  };
  useEffect(load, []);

  const pl = opts?.places;
  const lists = useMemo(() => {
    if (!pl) return {};
    const s = sel;
    return {
      zones: pl.zones.filter((z) => !s.state || z.state === s.state),
      projects: pl.projects.filter((p) => (!s.state || p.state === s.state) && (!s.zone || p.zone === s.zone)),
      circles: pl.circles.filter((c) => (!s.tender || c.tender === s.tender) && (!s.zone || c.zone === s.zone)),
      divisions: pl.divisions.filter((d) => d.tender === s.tender && d.circle === s.circle),
      subdivisions: pl.subdivisions.filter((x) => x.tender === s.tender && x.circle === s.circle && x.division === s.division),
    };
  }, [pl, sel]);

  const set = (k, v) => setSel((s) => {
    const n = { ...s, [k]: v };
    const order = ['state', 'zone', 'tender', 'circle', 'division', 'subdivision'];
    order.slice(order.indexOf(k) + 1).forEach((x) => { n[x] = ''; });
    return n;
  });

  const query = () => {
    const q = new URLSearchParams({ kpi, period, on });
    Object.entries(sel).forEach(([k, v]) => v && q.set(k, v));
    return q;
  };
  const call = () => {
    if (!kpi) return;
    setBusy(true); setCallErr(null);
    api.req('GET', `/kpi-call/run?${query()}`).then(setRes).catch((e) => { setRes(null); setCallErr(e.message || 'The call failed'); })
      .finally(() => setBusy(false));
  };
  // Excel report of the same KPI, place and period: KPI, selected filters, result, inputs and the split one level down.
  const [exporting, setExporting] = useState(false);
  const exportXlsx = async () => {
    if (!kpi) return;
    setExporting(true); setCallErr(null);
    try { await api.download(`/kpi-call/export?${query()}`, `CallKPI_${kpi}_${period}_${on}.xlsx`); }
    catch (e) { setCallErr(e.message || 'The Excel report could not be made'); }
    finally { setExporting(false); }
  };

  const k = opts?.kpis.find((x) => x.code === kpi);
  return (
    <div className="p-4 sm:p-6 space-y-4">
      {error && !opts && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-3 text-sm text-rose-700 flex flex-wrap items-center gap-3 break-words">
          <AlertTriangle className="w-4 h-4 shrink-0" /> {error} <Btn small icon={RotateCcw} onClick={load}>Try Again</Btn>
        </div>
      )}
      {!opts && !error && <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center"><Loader2 className="w-5 h-5 animate-spin" /> Loading…</div>}

      {opts && (
        <>
          <Card title="What to Call">
            <div className="p-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <Field label="KPI" className="lg:col-span-2" hint={k ? `${k.formula} · ${k.version}` : null}>
                  <Select className={inputCls()} value={kpi} onChange={(e) => setKpi(e.target.value)}>
                    {opts.kpis.map((x) => <option key={x.code} value={x.code}>{x.code} · {x.name}</option>)}
                  </Select>
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Period">
                    <Select className={inputCls()} value={period} onChange={(e) => setPeriod(e.target.value)}>
                      {opts.periods.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                    </Select>
                  </Field>
                  <Field label={period === 'DAY' ? 'Date' : 'Any Date in It'}>
                    <input type="date" className={inputCls()} value={on} onChange={(e) => setOn(e.target.value)} />
                  </Field>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <Pick label="State" value={sel.state} onChange={(v) => set('state', v)} options={pl.states} any="All states" />
                <Pick label="Zone" value={sel.zone} onChange={(v) => set('zone', v)} options={lists.zones} any="All zones" />
                <Pick label="Project" value={sel.tender} onChange={(v) => set('tender', v)} options={lists.projects} any="All projects" />
                <Pick label="CI (Circle)" value={sel.circle} onChange={(v) => set('circle', v)} options={lists.circles} any="All" disabled={!sel.tender} />
                <Pick label="DI (Division)" value={sel.division} onChange={(v) => set('division', v)} options={lists.divisions} any="All" disabled={!sel.circle} />
                <Pick label="SDI (Sub-Division)" value={sel.subdivision} onChange={(v) => set('subdivision', v)} options={lists.subdivisions} any="All" disabled={!sel.division} />
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Btn kind="primary" icon={busy ? Loader2 : PlayCircle} onClick={call} busy={busy} disabled={busy || !kpi}>{busy ? 'Calling…' : 'Call KPI'}</Btn>
                <Btn icon={FileSpreadsheet} onClick={exportXlsx} busy={exporting} disabled={exporting || !kpi} title="Excel report for this KPI with the selected filters">{exporting ? 'Preparing Excel…' : 'Download Excel'}</Btn>
                <Btn small onClick={() => { setSel(EMPTY); setRes(null); setCallErr(null); }}>Clear Place</Btn>
                <span className="text-xs text-slate-400">Everything you leave at "All" is included.</span>
              </div>
            </div>
          </Card>

          {callErr && <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{callErr}</div>}

          {res && (
            <>
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="min-w-0 sm:col-span-1 rounded-xl border border-slate-200 bg-white p-4">
                  <p className="text-[11px] font-bold text-slate-500 break-words">{res.kpi} · {titleCase(res.name)}</p>
                  <p className="text-4xl font-extrabold text-[#0d2a44] mt-1 [overflow-wrap:anywhere]">{show(res.value, res.unit)}</p>
                  {res.value == null && <p className="text-xs text-amber-700 mt-1">{res.message || 'No result'}</p>}
                  <p className="text-xs text-slate-500 mt-2 break-words">{res.place}</p>
                  <p className="text-xs text-slate-500">{res.period.label}</p>
                </div>
                <div className="min-w-0 sm:col-span-2 rounded-xl border border-slate-200 bg-white p-4 text-sm space-y-2 [overflow-wrap:anywhere]">
                  <p><b>Formula</b> <code className="text-xs bg-slate-100 rounded px-1.5 py-0.5">{res.formula}</code> <span className="text-xs text-slate-400">{res.version}</span></p>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(res.operands || {}).map(([n, v]) => (
                      <span key={n} className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs"><b>{n}</b> = {nf(v, 2)}</span>
                    ))}
                  </div>
                  <p className="text-xs text-slate-400">{res.period.start} to {res.period.end} · {res.projects.length} project{res.projects.length === 1 ? '' : 's'} · {res.seconds}s{res.cached ? ' (cached)' : ''}</p>
                </div>
              </div>
              {res.notes?.length > 0 && (
                <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
                  <Info className="w-4 h-4 shrink-0 mt-px" /><span>{res.notes.join(' ')}</span>
                </div>
              )}
              {res.breakdown_by && (
                <Card title={titleCase(`${res.name} by ${res.breakdown_by}`)}
                      actions={<Btn small icon={FileSpreadsheet} onClick={exportXlsx} busy={exporting} disabled={exporting}>Excel</Btn>}>
                  {res.breakdown.length === 0 ? <p className="p-4 text-sm text-slate-500">No data below this place for the period.</p> : (
                    <div className="overflow-x-auto">
                      <DataTable
                        value={res.breakdown}
                        dataKey="code"
                        className="text-sm"
                        rowClassName={() => 'border-b border-slate-50 hover:bg-slate-50'}
                      >
                        <Column
                          field="name"
                          header={titleCase(res.breakdown_by)}
                          sortable
                          headerClassName="px-4 py-2"
                          bodyClassName="px-4 py-2"
                          body={(r) => <>{r.name}{r.name !== r.code && <span className="text-xs text-slate-400"> · {r.code}</span>}</>}
                        />
                        <Column
                          field="value"
                          header={res.kpi}
                          sortable
                          alignHeader="right"
                          headerClassName="px-4 py-2 text-right"
                          bodyClassName="px-4 py-2 text-right font-semibold"
                          body={(r) => <span title={r.message || undefined}>{show(r.value, res.unit)}</span>}
                        />
                        {Object.keys(res.breakdown[0].operands || {}).map((n) => (
                          <Column
                            key={n}
                            header={n}
                            sortable
                            sortFunction={(e) => naturalSort({ data: e.data, field: (r) => r.operands?.[n], order: e.order })}
                            alignHeader="right"
                            headerClassName="px-4 py-2 text-right"
                            bodyClassName="px-4 py-2 text-right text-slate-600"
                            body={(r) => nf(r.operands?.[n], 2)}
                          />
                        ))}
                      </DataTable>
                    </div>
                  )}
                </Card>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
