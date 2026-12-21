import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Database, BarChart3, Users, Info, RefreshCw, Plus, Trash2, ChevronLeft, ChevronRight, UploadCloud, MapPin, Radio, Loader2,
  Gauge, WifiOff, SignalLow, Wifi, FolderKanban, Building2, CheckCircle2, XCircle, Network, Boxes, CalendarDays, TrendingUp, Zap, ShieldCheck, Percent,
} from 'lucide-react';
import StatCard from '../ui/StatCard';
import BulkUpload from './BulkUpload';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, fmtNum, fmtDate, fmtDateTime, errMap } from '../kpilib/common';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';
import { desigCode } from '../../lib/designation';

/**
 * Installation Data (Setup): meter installations imported from the WFM exports (DT, HTCT, LTCT per project),
 * the two installation KPIs by area, and who owns which area (CPM = project, CI = circle, DI = division,
 * SDI = sub-division). KPI1 = valid installations; KPI2 = valid installations / distinct installer-days.
 */
const LEVELS = [['PROJECT', 'Project'], ['CIRCLE', 'Circle'], ['DIVISION', 'Division'], ['SUBDIVISION', 'Sub-Division']];
const LEVEL_LABEL = Object.fromEntries(LEVELS);
const OWNER_OF = { PROJECT: 'CPM', CIRCLE: 'CI', DIVISION: 'DI', SUBDIVISION: 'SDI' };
const ym = (d) => d.toISOString().slice(0, 7);
const monthLabel = (s) => new Date(`${s}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
const shiftMonth = (s, n) => { const d = new Date(`${s}-01T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() + n); return ym(d); };
const LoadError = ({ message, onRetry }) => (
  <div className="flex flex-col items-center gap-3 p-10 text-center" role="alert">
    <p className="text-sm text-slate-600">{message || 'Could not load this data.'}</p>
    <Btn small onClick={onRetry}><RefreshCw className="w-4 h-4" />Try Again</Btn>
  </div>
);
const Loading = () => (
  <div className="flex justify-center p-10" role="status" aria-busy="true" aria-label="Loading">
    <Loader2 className="w-8 h-8 animate-spin text-[#f26522]" />
  </div>
);

export default function InstallationData({ currentUser }) {
  const [tab, setTab] = useState('projects');
  const [summary, setSummary] = useState(null);
  const [uploadScope, setUploadScope] = useState(null); // {tender_no, circle_code} chosen from the Projects tab
  const [stateSel, setStateSel] = useState(''); // '' = the server picks the first state with data
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState(null);
  const [toast, toasts] = useToasts();
  const canManage = (currentUser?.permissions || []).includes('install_data:manage');
  // One state at a time: the first load is the first state with data; picking another state loads that one.
  const load = useCallback(() => {
    setBusy(true);
    setLoadError(null);
    return api.req('GET', `/installations/summary${stateSel ? `?state=${encodeURIComponent(stateSel)}` : ''}`)
      .then(setSummary)
      .catch((e) => { setLoadError(e.message); toast('error', 'Could not load installation data', e.message); })
      .finally(() => setBusy(false));
  }, [toast, stateSel]);
  useEffect(() => { load(); }, [load]);
  const lastMonth = summary?.projects?.reduce((m, p) => (p.last_date && p.last_date > m ? p.last_date : m), '')?.slice(0, 7);

  const TABS = [['projects', 'Projects', Database], ['sources', 'Data Sources', Boxes], ['meters', 'HES, MDM & Inventory', Radio], ['locations', 'Location Master', MapPin],
    ['figures', 'KPI by Area', BarChart3], ['owners', 'Area Owners', Users], ['upload', 'Bulk Upload', UploadCloud]];
  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span><b>Meter installation (GEN_001)</b> counts each valid Response ID once, on its Installation Date &amp; Time.
          {' '}<b>MI productivity (GEN_009)</b> = valid installations ÷ distinct installer-days (installer ID from Created By, per day).
          {' '}<b>Daily run rate (GEN_006B)</b> = installations ÷ working days (GEN_006BA, distinct dates with an installation).
          {' '}<b>Meters in WFM (GEN_008A)</b> counts every Response ID, valid or not. <b>Installer count (GEN_009A)</b> = distinct installers.
          {' '}<b>Check meter % (GEN_011)</b> = check meters (GEN_011A) ÷ installations × 100.
          {' '}Not valid: duplicate or missing Response ID, Is Active = 0, no date, no installer ID, or Rejected at L1 / L2.
          {' '}Each person's figures come from the areas they own: CPM → project (Tender No), CI → circle, DI → division, SDI → sub-division.</span>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto" role="tablist">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 whitespace-nowrap ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" />{l}
          </button>
        ))}
      </div>
      {!summary ? (loadError ? <LoadError message={loadError} onRetry={load} /> : <Loading />) : (
        <>
          {tab === 'projects' && <ProjectsTab summary={summary} canManage={canManage} busy={busy} onState={setStateSel}
                                              onUpload={(scope) => { setUploadScope({ ...scope, at: Date.now() }); setTab('upload'); }} />}
          {tab === 'sources' && <DataSourcesTab toast={toast} canManage={canManage} onUpload={() => setTab('upload')} />}
          {tab === 'meters' && <MeterSourcesTab toast={toast} state={summary.state} onState={setStateSel} />}
          {tab === 'locations' && <LocationsTab toast={toast} state={summary.state} onState={setStateSel} />}
          {tab === 'figures' && <FiguresTab projects={summary.projects} initialMonth={lastMonth || ym(new Date())} toast={toast} />}
          {tab === 'owners' && <OwnersTab projects={summary.projects} canManage={canManage} toast={toast} onChanged={load}
                                          state={summary.state} states={summary.states} onState={setStateSel} />}
          {tab === 'upload' && <BulkUpload canManage={canManage} toast={toast} onDone={load} scope={uploadScope} />}
        </>
      )}
      {toasts}
    </div>
  );
}

/* ---------------------------------------------------------------- data sources (every source, every project) */
function DataSourcesTab({ toast, canManage, onUpload }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [view, setView] = useState('list'); // list | matrix
  const [q, setQ] = useState('');
  const [projF, setProjF] = useState('');
  const [groupF, setGroupF] = useState('');
  const [statusF, setStatusF] = useState('');
  useEffect(() => {
    setError(null);
    api.req('GET', '/installations/data-sources').then(setData)
      .catch((e) => { setError(e.message); toast('error', 'Could not load the data sources', e.message); });
  }, [toast, attempt]);
  const flat = useMemo(() => (data?.projects || []).flatMap((p) => p.sources.map((s) => ({
    ...s, id: `${p.tender_no}-${s.key}`, tender_no: p.tender_no, project: p.project, name: p.name, discom: p.discom, state_name: p.state_name,
  }))), [data]);
  if (error && !data) return <LoadError message={error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!data) return <Loading />;
  const groups = [...new Set(data.sources.map((s) => s.group))];
  const keep = (r) => (!projF || r.tender_no === projF) && (!groupF || r.group === groupF)
    && (!statusF || (statusF === 'loaded' ? r.loaded : !r.loaded))
    && (!q || `${r.project} ${r.name || ''} ${r.discom || ''} ${r.label} ${r.file || ''}`.toLowerCase().includes(q.toLowerCase()));
  const rows = flat.filter(keep);
  const loadedN = flat.filter((r) => r.loaded).length;
  const statusChip = (r) => (r.loaded
    ? <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 text-emerald-700 text-[11px] font-bold px-2 py-0.5"><CheckCircle2 className="w-3 h-3" />Loaded</span>
    : <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 text-rose-700 text-[11px] font-bold px-2 py-0.5"><XCircle className="w-3 h-3" />Missing</span>);
  const filters = (
    <div className="flex flex-wrap items-center gap-3">
      <div className="w-full sm:w-64"><input className={inputCls()} placeholder="Search project, source, file" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" /></div>
      <div className="w-full sm:w-48">
        <Select className={inputCls()} value={projF} onChange={(e) => setProjF(e.target.value)} aria-label="Project">
          <option value="">All projects</option>
          {data.projects.map((p) => <option key={p.tender_no} value={p.tender_no}>{p.project}{p.name ? ` · ${p.name}` : ''}</option>)}
        </Select>
      </div>
      <div className="w-full sm:w-44">
        <Select className={inputCls()} value={groupF} onChange={(e) => setGroupF(e.target.value)} aria-label="Source type">
          <option value="">All source types</option>{groups.map((g) => <option key={g}>{g}</option>)}
        </Select>
      </div>
      <div className="w-full sm:w-40">
        <Select className={inputCls()} value={statusF} onChange={(e) => setStatusF(e.target.value)} aria-label="Status">
          <option value="">Loaded and missing</option><option value="loaded">Loaded</option><option value="missing">Missing</option>
        </Select>
      </div>
      <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-sm font-bold" role="group" aria-label="View">
        {[['list', 'List'], ['matrix', 'Matrix']].map(([k, l]) => (
          <button key={k} onClick={() => setView(k)} aria-pressed={view === k} className={`px-3 py-2 ${view === k ? 'bg-[#0d2a44] text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`}>{l}</button>
        ))}
      </div>
      <Btn small icon={RefreshCw} onClick={() => { setData(null); setAttempt((n) => n + 1); }}>Refresh</Btn>
      {canManage && <Btn small icon={UploadCloud} onClick={onUpload}>Upload</Btn>}
    </div>
  );
  return (
    <div className="space-y-4">
      {filters}
      <div className="stat-grid">
        <Stat label="Projects" value={fmtNum(data.projects.length, 0)} icon={FolderKanban} />
        <Stat label="Data Sources" value={fmtNum(data.sources.length, 0)} icon={Database} tone="violet" />
        <Stat label="Loaded" value={`${fmtNum(loadedN, 0)} of ${fmtNum(flat.length, 0)}`} icon={CheckCircle2} tone="good" pct={pctTxt(flat.length ? (loadedN * 100) / flat.length : null)} />
        <Stat label="Missing" value={fmtNum(flat.length - loadedN, 0)} icon={XCircle} tone={flat.length - loadedN ? 'bad' : 'good'} />
      </div>
      <Card title={view === 'list' ? `All data sources by project · ${fmtNum(rows.length, 0)}` : 'Data sources by project'} icon={Boxes}>
        {!rows.length ? <p className="p-6 text-sm text-slate-500 text-center">Nothing matches the filters.</p> : view === 'list' ? (
          <div className="overflow-x-auto">
            <DataTable value={rows} dataKey="id" tableClassName="w-full text-sm" label="data sources" rowClassName={(r) => `hover:bg-slate-50/60 ${r.loaded ? '' : 'bg-rose-50/30'}`}>
              <Column header="Project" sortable sortField="tender_no" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap"
                      sortFunction={(e) => naturalSort({ data: e.data, field: (r) => r.tender_no, order: e.order })}
                      body={(r) => <><b className="text-[#0d2a44]">{r.project}</b><span className="block text-[11px] text-slate-500">{r.name || '—'}</span></>} />
              <Column header="Data Source" field="label" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap"
                      body={(r) => <>{r.label}<span className="block text-[11px] text-slate-400">{r.group}</span></>} />
              <Column header="Status" field="loaded" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2" body={statusChip} />
              <Column header="Records" field="records" sortable alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                      body={(r) => (r.loaded ? <>{fmtNum(r.records, 0)}{r.note && <span className="block text-[11px] text-slate-500 text-right">{r.note}</span>}</> : '—')} />
              <Column header={<span title="Latest installation / report / month date found in the data">Data Up To</span>} field="latest" sortable headerClassName="px-3 py-2 text-left"
                      bodyClassName="px-3 py-2 whitespace-nowrap" body={(r) => (r.latest ? fmtDate(r.latest) : '—')} />
              <Column header="Loaded On" field="loaded_at" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap text-xs text-slate-500"
                      body={(r) => (r.loaded_at ? fmtDateTime(r.loaded_at) : '—')} />
              <Column header="File" field="file" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-[11px] text-slate-500 max-w-xs truncate"
                      body={(r) => <span title={r.file || ''}>{r.file || '—'}</span>} />
            </DataTable>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[11px] text-slate-500">
                <th className="px-3 py-2">Project</th>
                {data.sources.filter((s) => !groupF || s.group === groupF).map((s) => <th key={s.key} className="px-3 py-2 whitespace-nowrap">{s.label}</th>)}
              </tr></thead>
              <tbody>
                {data.projects.filter((p) => (!projF || p.tender_no === projF)
                  && (!q || `${p.project} ${p.name || ''} ${p.discom || ''}`.toLowerCase().includes(q.toLowerCase()))).map((p) => (
                  <tr key={p.tender_no} className="border-t border-slate-100 hover:bg-slate-50/60 align-top">
                    <td className="px-3 py-2 whitespace-nowrap"><b className="text-[#0d2a44]">{p.project}</b><span className="block text-[11px] text-slate-500">{p.name || '—'}</span></td>
                    {p.sources.filter((s) => !groupF || s.group === groupF).map((s) => (
                      <td key={s.key} className={`px-3 py-2 ${s.loaded ? '' : 'bg-rose-50/40'}`}>
                        {s.loaded ? (
                          <span title={`${s.file || ''}${s.loaded_at ? ` · loaded ${fmtDateTime(s.loaded_at)}` : ''}`}>
                            <span className="flex items-center gap-1 font-bold tabular-nums text-emerald-700"><CheckCircle2 className="w-3 h-3" />{fmtNum(s.records, 0)}</span>
                            <span className="block text-[11px] text-slate-500">{s.latest ? `to ${fmtDate(s.latest)}` : s.note || ''}</span>
                          </span>
                        ) : <span className="flex items-center gap-1 text-rose-600 text-xs font-bold"><XCircle className="w-3 h-3" />Missing</span>}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="text-[11px] text-slate-400">Records = rows held for that project (WFM: every Response ID, valid or not; HES / MDM: meters; Hindrances: consumers; Plan: months).
        Data Up To = the latest installation, report or month date in the data. A source marked Missing has nothing for that project yet — upload it in Bulk Upload.</p>
    </div>
  );
}

/* ---------------------------------------------------------------- HES, MDM & inventory */
const pctTxt = (v) => (v == null ? '—' : `${fmtNum(v, 2)}%`);
const loadFiles = (l) => [l.hes?.file, l.mdm?.file].filter(Boolean).join(' · ');
const COMM_COLS = [
  ['total_mi', 'Total MI', 'GEN_004B · valid Response IDs installed on or before the HES report date'],
  ['never_comm', 'Never-Comm', 'GEN_004A · not in HES, not registered (blank / #), activation False, or True with no last communication'],
  ['never_comm_pct', 'Never-Comm %', 'GEN_004 · never-comm ÷ total MI × 100', true],
  ['comm_ever', 'Communicated Ever', 'Activation True with a last communication date'],
  ['live', 'Live (≤ 3 Days)', 'Communicated ever, last communication within 3 days of the report date'],
  ['non_comm', 'Non-Comm', 'GEN_010A · activation True, last communication more than 3 days before the report date'],
  ['non_comm_pct', 'Non-Comm %', 'GEN_010 · non-comm ÷ total MI × 100 (target ≤ 2%)', true],
  ['total_mi_n3', 'MI (N-3)', 'GEN_010B · valid Response IDs installed on or before report date − 3 days'],
];
const GAP_COLS = [
  ['hes_installed', 'In HES', 'GEN_012A · meters registered in HES (activation True or False)'],
  ['missing_in_hes', 'Missing in HES', 'Valid WFM meters not registered in HES'],
  ['missing_in_wfm_hes', 'In HES, Not WFM', 'HES-registered meters with no valid Response ID'],
  ['wfm_hes_gap_pct', 'WFM–HES Gap %', 'GEN_012 · missing in HES ÷ total MI × 100 (target 0)', true],
  ['mdm_meters', 'In MDM', 'GEN_008B · meters in the MDM SAT lists'],
  ['missing_in_mdm', 'Missing in MDM', 'Valid WFM meters (installed by the MDM report date) not in MDM'],
  ['missing_in_wfm_mdm', 'In MDM, Not WFM', 'MDM meters with no valid Response ID'],
  ['wfm_mdm_gap', 'WFM–MDM Gap', 'GEN_008 · missing in MDM + missing in WFM (target 0)'],
  ['wfm_mdm_gap_pct', 'Gap %', 'WFM–MDM gap ÷ WFM meters × 100', true],
];

function MeterSourcesTab({ toast, state, onState }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [q, setQ] = useState('');
  const [discomF, setDiscomF] = useState('');
  const [projF, setProjF] = useState('');
  useEffect(() => {
    setError(null);
    api.req('GET', '/installations/meter-sources').then(setData)
      .catch((e) => { setError(e.message); toast('error', 'Could not load HES / MDM figures', e.message); });
  }, [toast, attempt]);
  // Same state as the Projects tab; discom, project and search are this tab's own (all filter every table here).
  const stateF = state && state !== 'ALL' ? state : '';
  const inState = (p) => !stateF || p.state_name === stateF;
  const universe = useMemo(() => {
    const m = new Map();
    [...(data?.loads || []), ...(data?.projects || [])].forEach((p) => m.set(p.tender_no, p));
    return [...m.values()].sort((a, b) => (Number(a.tender_no) || 999) - (Number(b.tender_no) || 999));
  }, [data]);
  const discoms = useMemo(() => [...new Set(universe.filter(inState).map((p) => p.discom).filter(Boolean))].sort(),
    [universe, stateF]); // eslint-disable-line react-hooks/exhaustive-deps
  const projOpts = universe.filter((p) => inState(p) && (!discomF || p.discom === discomF));
  const keep = (p) => inState(p) && (!discomF || p.discom === discomF) && (!projF || p.tender_no === projF)
    && (!q || `${p.project} ${p.name || ''} ${p.discom || ''}`.toLowerCase().includes(q.toLowerCase()));
  if (error && !data) return <LoadError message={error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!data) return <Loading />;
  const calculated = data.projects.length > 0;
  const ps = data.projects.filter(keep);
  const loads = (data.loads || []).filter(keep);
  const filtered = q || discomF || projF;
  const filters = (
    <div className="flex flex-wrap items-center gap-3">
      <div className="w-full sm:w-72">
        <input className={inputCls()} placeholder="Search project, name, discom" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search projects" />
      </div>
      <div className="w-full sm:w-44">
        <Select className={inputCls()} value={state || 'ALL'} aria-label="State"
                onChange={(e) => { setDiscomF(''); setProjF(''); onState(e.target.value); }}>
          {(data.states || []).map((s) => <option key={s} value={s}>{s}</option>)}
          <option value="ALL">All states</option>
        </Select>
      </div>
      <div className="w-full sm:w-40">
        <Select className={inputCls()} value={discomF} aria-label="Discom" onChange={(e) => { setDiscomF(e.target.value); setProjF(''); }}>
          <option value="">All discoms</option>{discoms.map((d) => <option key={d}>{d}</option>)}
        </Select>
      </div>
      <div className="w-full sm:w-52">
        <Select className={inputCls()} value={projF} onChange={(e) => setProjF(e.target.value)} aria-label="Project">
          <option value="">All projects</option>
          {projOpts.map((p) => <option key={p.tender_no} value={p.tender_no}>{p.project}{p.name ? ` · ${p.name}` : ''}</option>)}
        </Select>
      </div>
      {filtered && <Btn small onClick={() => { setQ(''); setDiscomF(''); setProjF(''); }}>Clear</Btn>}
    </div>
  );
  const loadsCard = (
    <Card title="Loaded from HES and MDM" icon={Database}>
      {!loads.length ? <p className="p-6 text-sm text-slate-500 text-center">No HES or MDM files loaded yet.</p> : (
        <div className="overflow-x-auto">
          <DataTable value={loads} dataKey="tender_no" tableClassName="w-full text-sm" label="projects" rowClassName={() => 'hover:bg-slate-50/60'}>
            <Column header="Project" field="project" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 font-bold text-[#0d2a44]" />
            <Column header={<span title="Distinct meter numbers in the HES extract">HES Meters</span>} sortable sortField="hes.meters" alignHeader="right"
                    headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(l) => (l.hes ? fmtNum(l.hes.meters, 0) : '—')} />
            <Column header={<span title="Activation True or False (blank / # = not registered)">Registered</span>} sortable sortField="hes.registered" alignHeader="right"
                    headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(l) => (l.hes?.registered != null ? fmtNum(l.hes.registered, 0) : '—')} />
            <Column header={<span title="Latest last-communication date in the extract">HES Report Date</span>} sortable sortField="hes.report_date"
                    headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap" body={(l) => (l.hes ? fmtDate(l.hes.report_date) : '—')} />
            <Column header={<span title="Distinct meter numbers in the MDM SAT list">MDM Meters</span>} sortable sortField="mdm.meters" alignHeader="right"
                    headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(l) => (l.mdm ? fmtNum(l.mdm.meters, 0) : '—')} />
            <Column header={<span title="Latest installation date in the SAT list">MDM Report Date</span>} sortable sortField="mdm.report_date"
                    headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap" body={(l) => (l.mdm ? fmtDate(l.mdm.report_date) : '—')} />
            <Column header="Files" sortable sortFunction={(e) => naturalSort({ data: e.data, field: loadFiles, order: e.order })}
                    headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-[11px] text-slate-500 max-w-xs truncate"
                    body={(l) => <span title={loadFiles(l)}>{loadFiles(l)}</span>} />
          </DataTable>
        </div>
      )}
    </Card>
  );
  if (!calculated) {
    return (
      <div className="space-y-4">
        {filters}
        {loads.length > 0 && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            <Info className="w-4 h-4 shrink-0 mt-px" />
            <span>HES and MDM are loaded (below). The comparison with WFM installations (never-comm, non-comm, WFM–HES and
              WFM–MDM gaps) is being calculated and appears here when it is ready.</span>
          </div>
        )}
        {loadsCard}
      </div>
    );
  }
  const sum = (k) => ps.reduce((a, p) => a + (p[k] || 0), 0);
  const tot = { total_mi: sum('total_mi'), never_comm: sum('never_comm'), non_comm: sum('non_comm'), live: sum('live') };
  const cell = (p, [k, , , isPct]) => (isPct ? pctTxt(p[k]) : fmtNum(p[k], 0));
  const table = (title, cols, extra, extraField) => (
    <Card title={title} icon={Radio}>
      <div className="overflow-x-auto">
        <DataTable value={ps} dataKey="tender_no" tableClassName="w-full text-sm" label="projects" rowClassName={() => 'hover:bg-slate-50/60'}>
          <Column header="Project" field="project" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 font-bold text-[#0d2a44] whitespace-nowrap" />
          {extra && <Column header="Report Date" sortable sortField={extraField} headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap" body={(p) => extra(p)} />}
          {cols.map((c) => (
            <Column key={c[0]} header={<span title={c[2]}>{c[1]}</span>} field={c[0]} sortable alignHeader="right" headerClassName="px-3 py-2 text-right"
                    bodyClassName={`px-3 py-2 text-right tabular-nums ${c[3] ? 'font-bold' : ''}`} body={(p) => cell(p, c)} />
          ))}
        </DataTable>
      </div>
    </Card>
  );
  const inv = ps.filter((p) => p.inventory);
  return (
    <div className="space-y-4">
      {filters}
      <div className="stat-grid">
        <Stat label="Total MI at the Report Date" value={fmtNum(tot.total_mi, 0)} code="GEN_004B" icon={Gauge} />
        <Stat label="Never-Comm" value={fmtNum(tot.never_comm, 0)} pct={pctTxt(tot.total_mi ? (tot.never_comm * 100) / tot.total_mi : null)} code="GEN_004"
              icon={WifiOff} tone={tot.never_comm ? 'bad' : 'good'} />
        <Stat label="Non-Comm (> 3 Days)" value={fmtNum(tot.non_comm, 0)} pct={pctTxt(tot.total_mi ? (tot.non_comm * 100) / tot.total_mi : null)} code="GEN_010" hint="Target ≤ 2%"
              icon={SignalLow} tone={tot.total_mi && (tot.non_comm * 100) / tot.total_mi > 2 ? 'warn' : 'good'} sub="Target ≤ 2%" />
        <Stat label="Live (≤ 3 Days)" value={pctTxt(tot.total_mi ? (tot.live * 100) / tot.total_mi : null)} icon={Wifi} tone="good" sub={`${fmtNum(tot.live, 0)} meters`} />
      </div>
      {table('Communication (HES) at the Report Date', COMM_COLS, (p) => (
        <span title={p.check_ok ? 'Never-comm + communicated ever = total MI' : 'Check failed: never-comm + communicated ever ≠ total MI'}>
          {fmtDate(p.report_date)}{p.check_ok ? '' : ' ⚠'}
        </span>
      ), 'report_date')}
      {table('WFM vs HES and WFM vs MDM', GAP_COLS, (p) => <span>MDM {fmtDate(p.mdm_report_date)}</span>, 'mdm_report_date')}
      {loadsCard}
      <Card title="Inventory Days (Stock Ledger)" icon={Database}>
        {!inv.length ? <p className="p-6 text-sm text-slate-500 text-center">No stock ledger loaded.</p> : (
          <div className="overflow-x-auto">
            <DataTable value={inv} dataKey="tender_no" tableClassName="w-full text-sm" label="projects">
              <Column header="Project" field="project" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 font-bold text-[#0d2a44]" />
              <Column header="Month" sortable sortField="inventory.month" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                      body={(p) => monthLabel(p.inventory.month.slice(0, 7))} />
              <Column header={<span title="GEN_006A · signed value before the month">Opening Value</span>} sortable sortField="inventory.opening" alignHeader="right"
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(p) => <>₹{fmtNum(p.inventory.opening, 0)}</>} />
              <Column header="Closing Value" sortable sortField="inventory.closing" alignHeader="right"
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(p) => <>₹{fmtNum(p.inventory.closing, 0)}</>} />
              <Column header={<span title="Issues to contractors (MIN / CTI)">Consumption</span>} sortable sortField="inventory.consumption" alignHeader="right"
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(p) => <>₹{fmtNum(p.inventory.consumption, 0)}</>} />
              <Column header="Days" sortable sortField="inventory.days" alignHeader="right"
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums" body={(p) => p.inventory.days} />
              <Column header={<span title="GEN_006 · average inventory ÷ average daily consumption">Inventory Days</span>} sortable sortField="inventory.inventory_days" alignHeader="right"
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums font-bold"
                      body={(p) => (p.inventory.inventory_days == null ? '—' : fmtNum(p.inventory.inventory_days, 1))} />
            </DataTable>
          </div>
        )}
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- projects */
const invalidOf = (p) => {
  const invalid = {};
  Object.values(p.categories).forEach((c) => Object.entries(c.invalid).forEach(([k, n]) => { invalid[k] = (invalid[k] || 0) + n; }));
  return invalid;
};
const importedOf = (p) => Object.values(p.categories).map((c) => c.imported_at).filter(Boolean).sort().pop();

function ProjectsTab({ summary, canManage, onUpload, onState, busy }) {
  const all = summary.projects;
  const stateF = summary.state || 'ALL';
  const [q, setQ] = useState('');
  const [discomF, setDiscomF] = useState('');
  const [dataF, setDataF] = useState('');
  const [open, setOpen] = useState(null);
  const statesList = summary.states || [];
  const discoms = useMemo(() => [...new Set(all.map((p) => p.discom).filter(Boolean))].sort(), [all]);
  const ps = useMemo(() => all.filter((p) => {
    if (discomF && p.discom !== discomF) return false;
    if (dataF === 'with' && !p.rows) return false;
    if (dataF === 'without' && p.rows) return false;
    if (!q) return true;
    const hay = `${p.project} ${p.tender_no} ${p.name || ''} ${p.discom || ''} ${p.employee_project || ''} ${(p.circles || []).map((c) => `${c.code} ${c.name || ''}`).join(' ')}`;
    return hay.toLowerCase().includes(q.toLowerCase());
  }), [all, q, discomF, dataF]);
  const tot = ps.reduce((a, p) => ({ rows: a.rows + p.rows, valid: a.valid + p.valid, circles: a.circles + (p.circles?.length || 0) }), { rows: 0, valid: 0, circles: 0 });
  const filtered = q || discomF || dataF;
  const filters = (
    <div className="flex flex-wrap items-center gap-3">
      <div className="w-full sm:w-72">
        <input className={inputCls()} placeholder="Search project, name, circle" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search projects" />
      </div>
      <div className="w-full sm:w-44">
        <Select className={inputCls(false, busy)} value={stateF} disabled={busy} aria-label="State"
                onChange={(e) => { setDiscomF(''); onState(e.target.value); }}>
          {statesList.map((s) => <option key={s} value={s}>{s}</option>)}
          <option value="ALL">All states</option>
        </Select>
      </div>
      <div className="w-full sm:w-40">
        <Select className={inputCls()} value={discomF} onChange={(e) => setDiscomF(e.target.value)} aria-label="Discom">
          <option value="">All discoms</option>{discoms.map((d) => <option key={d}>{d}</option>)}
        </Select>
      </div>
      <div className="w-full sm:w-52">
        <Select className={inputCls()} value={dataF} onChange={(e) => setDataF(e.target.value)} aria-label="Installation data">
          <option value="">With and without data</option><option value="with">With installations</option><option value="without">No installations yet</option>
        </Select>
      </div>
      {filtered && <Btn small onClick={() => { setQ(''); setDiscomF(''); setDataF(''); }}>Clear</Btn>}
      {busy && <Loader2 className="w-4 h-4 animate-spin text-[#f26522]" aria-label="Loading" />}
    </div>
  );
  if (!all.length) {
    return <div className="space-y-4">{filters}<Card><p className="p-6 text-sm text-slate-500 text-center">No projects in this state yet. Add them in Setup › Location Master, or run <code>scripts/import_wfm_installations.py</code> with the WFM folder.</p></Card></div>;
  }
  return (
    <div className="space-y-4">
      {filters}
      <div className="stat-grid">
        <Stat label={stateF === 'ALL' ? 'Projects' : `Projects · ${stateF}`} value={`${ps.length}${filtered ? ` of ${all.length}` : ''}`} icon={FolderKanban} />
        <Stat label="Circles" value={fmtNum(tot.circles, 0)} icon={Building2} tone="violet" />
        <Stat label="Rows Imported" value={fmtNum(tot.rows, 0)} icon={Database} tone="teal" />
        <Stat label="Valid Installations" value={fmtNum(tot.valid, 0)} icon={CheckCircle2} tone="good"
              pct={tot.rows ? pctTxt((tot.valid * 100) / tot.rows) : null} />
        <Stat label="Not Valid" value={fmtNum(tot.rows - tot.valid, 0)} icon={XCircle} tone={tot.rows - tot.valid ? 'bad' : 'good'}
              pct={tot.rows ? pctTxt(((tot.rows - tot.valid) * 100) / tot.rows) : null} />
      </div>
      <Card title={`Projects · ${ps.length}`} icon={Database}>
        {!ps.length ? <p className="p-6 text-sm text-slate-500 text-center">No project matches the filters.</p> : (
          <div className="overflow-x-auto">
            <DataTable value={ps} dataKey="project" tableClassName="w-full text-sm" label="projects"
                       rowClassName={(p) => `hover:bg-slate-50/60 align-top ${open === p.project ? 'bg-orange-50/40' : ''}`}
                       expandedRows={open ? { [open]: true } : null}
                       rowExpansionTemplate={(p) => (
                         <div className="bg-slate-50/60 px-3 py-3">
                           <CircleTable p={p} canManage={canManage} onUpload={onUpload} />
                         </div>
                       )}>
              <Column header="Project" sortable sortField="project" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 min-w-[220px]"
                      body={(p) => {
                        const isOpen = open === p.project;
                        return (
                          <button onClick={() => setOpen(isOpen ? null : p.project)} className="text-left" aria-expanded={isOpen}>
                            <span className="flex items-center gap-1 font-bold text-[#0d2a44]"><ChevronRight className={`w-4 h-4 text-slate-400 transition-transform ${isOpen ? 'rotate-90' : ''}`} />{p.project}</span>
                            <span className="block pl-5 text-[11px] text-slate-600">{p.name || <span className="text-amber-700">Not in Location Master</span>}</span>
                            <span className="block pl-5 text-[11px] text-slate-400">Tender No {p.tender_no}{p.employee_project ? ` · ${p.employee_project}` : ''}</span>
                          </button>
                        );
                      }} />
              <Column header="Discom · State" sortable sortField="discom" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap"
                      body={(p) => <>{p.discom || '—'}<span className="block text-[11px] text-slate-500">{p.state_name || '—'}</span></>} />
              <Column header={<span title="Circles · divisions · sub-divisions in the Location Master">Circles · Div · Sub-Div</span>} sortable alignHeader="right"
                      sortFunction={(e) => naturalSort({ data: e.data, field: (p) => p.circle_count ?? p.circles?.length, order: e.order })}
                      headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums whitespace-nowrap"
                      body={(p) => <>{fmtNum(p.circle_count ?? p.circles?.length, 0)} · {fmtNum(p.division_count, 0)} · {fmtNum(p.subdivision_count, 0)}</>} />
              {['DT', 'HTCT', 'LTCT', 'WC'].map((c) => (
                <Column key={c} header={`${c} Valid`} sortable sortField={`categories.${c}.valid`} alignHeader="right"
                        headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                        body={(p) => (p.categories[c] ? fmtNum(p.categories[c].valid, 0) : '—')} />
              ))}
              <Column header="Valid" field="valid" sortable alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums font-bold"
                      body={(p) => fmtNum(p.valid, 0)} />
              <Column header="Not Valid" sortable alignHeader="right" headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                      sortFunction={(e) => naturalSort({ data: e.data, field: (p) => p.rows - p.valid, order: e.order })}
                      body={(p) => {
                        const invalid = invalidOf(p);
                        return (
                          <div title={Object.entries(invalid).map(([k, n]) => `${k}: ${n}`).join('\n') || 'None'}>
                            {fmtNum(p.rows - p.valid, 0)}
                            {Object.keys(invalid).length > 0 && <span className="block text-[10px] text-slate-500">{Object.entries(invalid).map(([k, n]) => `${k} ${n}`).join(' · ')}</span>}
                          </div>
                        );
                      }} />
              <Column header="Installed from – To" sortable sortField="first_date" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap text-slate-600"
                      body={(p) => (p.first_date ? `${fmtDate(p.first_date)} – ${fmtDate(p.last_date)}` : '—')} />
              <Column header="Imported" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap text-slate-500 text-xs"
                      sortFunction={(e) => naturalSort({ data: e.data, field: importedOf, order: e.order })}
                      body={(p) => fmtDateTime(importedOf(p))} />
              <Column headerClassName="px-3 py-2" bodyClassName="px-3 py-2 text-right"
                      body={(p) => canManage && p.in_master && <Btn small icon={UploadCloud} onClick={() => onUpload({ tender_no: p.tender_no, circle_code: '' })} title={`Upload WFM data for ${p.project}`}>Upload</Btn>} />
            </DataTable>
          </div>
        )}
      </Card>
      <p className="text-[11px] text-slate-400">Projects and circles come from Setup › Location Master. Open a project to see its circles; Upload sends a WFM export for that project or circle only.</p>
    </div>
  );
}

const circleLabel = (c) => c.name || (c.code ? 'Not in Location Master' : 'No circle in the data');

function CircleTable({ p, canManage, onUpload }) {
  const cs = p.circles || [];
  if (!cs.length) return <p className="text-sm text-slate-500">No circles for {p.project} in the Location Master yet.</p>;
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <DataTable value={cs} tableClassName="w-full text-sm" label="circles">
        <Column header="Circle" sortable headerClassName="px-3 py-1.5 text-left" bodyClassName="px-3 py-1.5"
                sortFunction={(e) => naturalSort({ data: e.data, field: circleLabel, order: e.order })}
                body={(c) => <><b className="text-[#0d2a44]">{circleLabel(c)}</b><span className="block text-[11px] text-slate-500">{c.code || '—'}</span></>} />
        <Column header="Zone" field="zone" sortable headerClassName="px-3 py-1.5 text-left" bodyClassName="px-3 py-1.5 text-slate-600" body={(c) => c.zone || '—'} />
        <Column header="Divisions" field="divisions" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums"
                body={(c) => fmtNum(c.divisions, 0)} />
        <Column header="Sub-Divisions" field="subdivisions" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums"
                body={(c) => fmtNum(c.subdivisions, 0)} />
        <Column header="Valid Installations" field="valid" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums font-bold"
                body={(c) => fmtNum(c.valid, 0)} />
        <Column header="Not Valid" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums"
                sortFunction={(e) => naturalSort({ data: e.data, field: (c) => c.rows - c.valid, order: e.order })}
                body={(c) => fmtNum(c.rows - c.valid, 0)} />
        <Column headerClassName="px-3 py-1.5" bodyClassName="px-3 py-1.5 text-right"
                body={(c) => canManage && p.in_master && !c.not_in_master && c.code && <Btn small icon={UploadCloud} onClick={() => onUpload({ tender_no: p.tender_no, circle_code: c.code })} title={`Upload WFM data for circle ${c.name}`}>Upload</Btn>} />
      </DataTable>
    </div>
  );
}

/* ---------------------------------------------------------------- location master (drill-down) */
// State (sidebar) › Discom › Project › Circle (CI) › Division (DI) › Sub-division (SDI). Only the selected state's
// rows are loaded; every click below the state is worked out here, so it is instant.
const FILE_ROWS = [['dt_rows', 'DT'], ['htct_rows', 'HTCT'], ['ltct_rows', 'LTCT'], ['gateway_rows', 'Gateway'], ['nic_rows', 'NIC'], ['wc_rows', 'WC']];
const fileRows = (r) => FILE_ROWS.reduce((a, [k]) => a + (r[k] || 0), 0);
const LOC_PATH = [
  { key: 'discom', label: 'Discom', plural: 'Discoms', code: (r) => r.discom || '', name: (r) => r.discom || 'No discom' },
  { key: 'project', label: 'Project', plural: 'Projects', code: (r) => r.tender_no || '', name: (r) => r.project_code || `TN-${r.tender_no}`, sub: (r) => r.project_name },
  { key: 'circle', label: 'Circle (CI)', plural: 'Circles', code: (r) => r.circle_code || '', name: (r) => r.circle_name || r.circle_code || 'No circle code', sub: (r) => [r.circle_code, r.zone_name && `Zone ${r.zone_name}`].filter(Boolean).join(' · ') },
  { key: 'division', label: 'Division (DI)', plural: 'Divisions', code: (r) => r.division_code || '', name: (r) => r.division_name || r.division_code || 'No division code', sub: (r) => r.division_code },
  { key: 'subdivision', label: 'Sub-Division (SDI)', plural: 'Sub-Divisions', code: (r) => r.subdivision_code || '', name: (r) => r.subdivision_name || r.subdivision_code || 'No sub-division code', sub: (r) => r.subdivision_code },
];

function LocationsTab({ toast, state, onState }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [path, setPath] = useState([]); // picked codes: [discom, tender, circle, division]
  const [q, setQ] = useState('');
  const [stateQ, setStateQ] = useState('');
  const [onlyWithProjects, setOnlyWithProjects] = useState(false);
  const [allStates, setAllStates] = useState(null); // every state of the Location Master, with its project count
  useEffect(() => {
    api.req('GET', '/location-master/states').then(setAllStates).catch(() => setAllStates(null));
  }, []);
  useEffect(() => {
    setBusy(true);
    setError(null);
    api.req('GET', `/installations/locations?state=${encodeURIComponent(state || 'ALL')}`)
      .then((d) => { setData(d); setPath([]); })
      .catch((e) => { setError(e.message); toast('error', 'Could not load the location master', e.message); })
      .finally(() => setBusy(false));
  }, [toast, state, attempt]);
  useEffect(() => { setQ(''); }, [path]);

  const scoped = useMemo(() => (data?.rows || []).filter((r) => path.every((c, i) => LOC_PATH[i].code(r) === c)), [data, path]);
  const level = LOC_PATH[Math.min(path.length, LOC_PATH.length - 1)];
  const below = LOC_PATH.slice(path.length + 1);
  const items = useMemo(() => {
    const m = new Map();
    scoped.forEach((r) => {
      const c = level.code(r);
      const it = m.get(c) || { code: c, first: r, rows: [], substations: 0, feeders: 0, dts: 0, file_rows: 0 };
      it.rows.push(r);
      it.substations += r.substations || 0;
      it.feeders += r.feeders || 0;
      it.dts += r.dts || 0;
      it.file_rows += fileRows(r);
      m.set(c, it);
    });
    return [...m.values()].map((it) => ({
      ...it,
      name: level.name(it.first),
      sub: level.sub ? level.sub(it.first) : null,
      counts: Object.fromEntries(below.map((l) => [l.key, new Set(it.rows.map((r) => l.code(r)).filter(Boolean)).size])),
    })).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  }, [scoped, level, below]);
  const shown = useMemo(() => items.filter((it) => !q || `${it.code} ${it.name} ${it.sub || ''}`.toLowerCase().includes(q.toLowerCase())), [items, q]);

  if (error && !data) return <LoadError message={error} onRetry={() => setAttempt((n) => n + 1)} />;
  if (!data) return <Loading />;
  const leaf = path.length >= LOC_PATH.length - 1;
  const stateName = data.state === 'ALL' ? 'All states' : data.state;
  const crumbs = [{ label: 'State', name: stateName, depth: 0 },
    ...path.map((c, i) => {
      const r = scoped[0] || (data.rows || []).find((x) => LOC_PATH[i].code(x) === c) || {};
      return { label: LOC_PATH[i].label, name: LOC_PATH[i].name(r), depth: i + 1 };
    })];
  const projInfo = Object.fromEntries((data.projects || []).map((p) => [p.tender_no, p]));
  const tiles = LOC_PATH.slice(path.length).map((l) => [l.plural, new Set(scoped.map((r) => l.code(r)).filter(Boolean)).size]);
  const states = (allStates
    ? allStates.filter((s) => s.is_active).map((s) => ({ name: s.name, code: s.code, projects: s.project_count || 0 }))
    : (data.state_counts || []))
    .filter((s) => (!onlyWithProjects || s.projects) && (!stateQ || `${s.code || ''} ${s.name}`.toLowerCase().includes(stateQ.toLowerCase())));

  return (
    <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
      <Card title="States" icon={MapPin}>
        <div className="p-3 space-y-2 border-b border-slate-100">
          <input className={inputCls()} placeholder="Search state" value={stateQ} onChange={(e) => setStateQ(e.target.value)} aria-label="Search state" />
          <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={onlyWithProjects} onChange={(e) => setOnlyWithProjects(e.target.checked)} />Only States with Projects</label>
        </div>
        <ul className="max-h-[260px] lg:max-h-[620px] overflow-y-auto divide-y divide-slate-100">
          {states.map((s) => (
            <li key={s.name}>
              <button onClick={() => (s.name === data.state ? setPath([]) : onState(s.name))} disabled={busy}
                      className={`w-full text-left px-3 py-2 flex items-center gap-2 hover:bg-slate-50 ${s.name === data.state ? 'bg-orange-50' : ''}`}>
                {s.code && <span className="w-9 shrink-0 text-[11px] font-bold text-slate-500">{s.code}</span>}
                <span className={`flex-1 min-w-0 truncate text-sm ${s.name === data.state ? 'font-bold text-[#f26522]' : 'text-slate-800'}`}>{s.name}</span>
                {s.projects > 0 && <span className="text-[11px] tabular-nums font-bold text-[#0d2a44] bg-slate-100 rounded px-1.5" title="Projects">{s.projects}</span>}
              </button>
            </li>
          ))}
          <li>
            <button onClick={() => (data.state === 'ALL' ? setPath([]) : onState('ALL'))} disabled={busy}
                    className={`w-full text-left px-3 py-2 text-sm hover:bg-slate-50 ${data.state === 'ALL' ? 'bg-orange-50 font-bold text-[#f26522]' : 'text-slate-500'}`}>All states</button>
          </li>
        </ul>
      </Card>

      <div className="space-y-4 min-w-0">
        <nav className="flex flex-wrap items-center gap-1 text-sm" aria-label="Breadcrumb">
          {crumbs.map((c, i) => (
            <React.Fragment key={`${c.depth}-${c.name}`}>
              {i > 0 && <ChevronRight className="w-4 h-4 text-slate-300" />}
              <button onClick={() => setPath(path.slice(0, c.depth))} disabled={i === crumbs.length - 1}
                      className={`rounded px-1.5 py-0.5 ${i === crumbs.length - 1 ? 'font-bold text-[#0d2a44]' : 'text-[#f26522] hover:underline'}`}>
                <span className="text-[10px] text-slate-400 mr-1">{c.label}</span>{c.name}
              </button>
            </React.Fragment>
          ))}
          {busy && <Loader2 className="w-4 h-4 animate-spin text-[#f26522] ml-1" aria-label="Loading" />}
        </nav>

        <div className="stat-grid">
          {tiles.map(([l, n], i) => <Stat key={l} label={l} value={fmtNum(n, 0)} icon={TILE_ICONS[i % TILE_ICONS.length]} tone={TILE_TONES[i % TILE_TONES.length]} />)}
        </div>

        {!data.rows.length ? (
          <Card><p className="p-6 text-sm text-slate-500 text-center">No locations in {stateName}. If the location master is empty, run <code>scripts/import_location_master.py --root &lt;WFM folder&gt;</code>.</p></Card>
        ) : (
          <Card title={`${level.plural} in ${crumbs[crumbs.length - 1].name} · ${fmtNum(items.length, 0)}`} icon={MapPin}>
            <div className="p-3 border-b border-slate-100">
              <div className="max-w-sm">
                <input className={inputCls()} placeholder={`Search ${level.plural.toLowerCase()} by code or name`} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search this list" />
              </div>
            </div>
            {!shown.length ? <p className="p-8 text-center text-sm text-slate-500">Nothing matches your search.</p> : (
              <div className="overflow-x-auto">
                <DataTable key={level.key} value={shown} dataKey="code" tableClassName="w-full text-sm" label={level.plural.toLowerCase()}
                           rowClassName={() => 'hover:bg-slate-50/60'}>
                  <Column header={level.label} field="name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                          body={(it) => (
                            <div title={leaf ? it.first.name_variants || undefined : undefined}>
                              {leaf ? <b className="text-[#0d2a44]">{it.name}</b> : (
                                <button onClick={() => setPath([...path, it.code])} className="text-left font-bold text-[#0d2a44] hover:text-[#f26522]">{it.name}</button>
                              )}
                              {it.sub && <span className="block text-[11px] text-slate-500">{it.sub}</span>}
                            </div>
                          )} />
                  {level.key === 'project' && (
                    <Column header="Employee Master" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-slate-600"
                            sortFunction={(e) => naturalSort({ data: e.data, field: (it) => projInfo[it.code]?.employee_project, order: e.order })}
                            body={(it) => projInfo[it.code]?.employee_project || <span className="text-amber-700">No match</span>} />
                  )}
                  {below.map((l) => (
                    <Column key={l.key} header={l.plural} sortable sortField={`counts.${l.key}`} alignHeader="right"
                            headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums"
                            body={(it) => fmtNum(it.counts[l.key], 0)} />
                  ))}
                  <Column header={<span title="Distinct substations / feeders / DTs">Subst. · Feeders · DTs</span>} sortable sortField="substations" alignHeader="right"
                          headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums whitespace-nowrap"
                          body={(it) => <>{fmtNum(it.substations, 0)} · {fmtNum(it.feeders, 0)} · {fmtNum(it.dts, 0)}</>} />
                  <Column header={<span title="Rows in the WFM files (DT, HTCT, LTCT, Gateway, NIC, WC)">Rows in Files</span>} sortable field="file_rows" alignHeader="right"
                          headerClassName="px-3 py-2 text-right" bodyClassName="px-3 py-2 text-right tabular-nums whitespace-nowrap"
                          body={(it) => (
                            <span title={FILE_ROWS.map(([k, l]) => `${l}: ${fmtNum(it.rows.reduce((a, r) => a + (r[k] || 0), 0), 0)}`).join('\n')}>
                              {fmtNum(it.file_rows, 0)}
                            </span>
                          )} />
                  {!leaf && (
                    <Column headerClassName="px-3 py-2" bodyClassName="px-3 py-2 text-right"
                            body={(it) => <Btn small icon={ChevronRight} onClick={() => setPath([...path, it.code])} title={`Open its ${below[0]?.plural.toLowerCase()}`}>Open</Btn>} />
                  )}
                </DataTable>
              </div>
            )}
          </Card>
        )}
        {data.totals?.updated_at && <p className="text-[11px] text-slate-500">From every WFM file (DT, HTCT, LTCT, Gateway, NIC and WC consumer). Loaded {fmtDateTime(data.totals.updated_at)}.</p>}
      </div>
    </div>
  );
}

// The installation KPIs shown per area: key in /installations/figures, KPI code, labels and decimals.
const FIGURES = [
  { key: 'meters_in_wfm', icon: Database, tone: 'teal', code: 'GEN_008A', label: 'Meters in WFM', short: 'In WFM', dp: 0, hint: 'Distinct Response IDs in the month, valid or not' },
  { key: 'mi', icon: Gauge, code: 'GEN_001', label: 'Meter Installations', short: 'Installed', dp: 0, bold: true, hint: 'Distinct valid Response IDs' },
  { key: 'working_days', icon: CalendarDays, tone: 'violet', code: 'GEN_006BA', label: 'Working Days', short: 'Work Days', dp: 0, hint: 'Distinct installation dates with at least one valid meter' },
  { key: 'run_rate', icon: TrendingUp, tone: 'accent', code: 'GEN_006B', label: 'Daily Run Rate', short: 'Run Rate', dp: 2, bold: true, hint: 'Installations ÷ working days' },
  { key: 'installers', icon: Users, tone: 'teal', code: 'GEN_009A', label: 'Installer Count', short: 'Installers', dp: 0, hint: 'Distinct installers (Created By) with a valid installation' },
  { key: 'productivity', icon: Zap, tone: 'accent', code: 'GEN_009', label: 'MI per Man per Day', short: 'MI/Man/Day', dp: 2, bold: true, hint: 'Installations ÷ distinct installer-days' },
  { key: 'check', icon: ShieldCheck, tone: 'good', code: 'GEN_011A', label: 'Check Meters Installed', short: 'Check Meters', dp: 0, hint: 'Valid installations marked Check Meter / Yes in "Is OLD Meter as Check Meter?"' },
  { key: 'check_pct', icon: Percent, tone: 'good', code: 'GEN_011', label: 'Check Meter Installation', short: 'Check %', dp: 2, pct: true, bold: true, hint: 'Check meters ÷ installations × 100' },
];

// Status cards: the shared StatCard (icon, tone, % chip, KPI code chip).
const Stat = StatCard;
const TILE_ICONS = [FolderKanban, Building2, Network, MapPin, Boxes];
const TILE_TONES = [undefined, 'violet', 'teal', 'accent', 'good'];

/* ---------------------------------------------------------------- KPI figures by area */
function FiguresTab({ projects, initialMonth, toast }) {
  const [month, setMonth] = useState(initialMonth);
  const [level, setLevel] = useState('PROJECT');
  const [tender, setTender] = useState('');
  const [data, setData] = useState(null);
  useEffect(() => {
    setData(null);
    api.req('GET', `/installations/figures?period=${month}&level=${level}${tender ? `&tender=${tender}` : ''}`)
      .then(setData).catch((e) => toast('error', 'Could not load the figures', e.message));
  }, [month, level, tender, toast]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
          <button onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Previous month" className="p-2 hover:bg-slate-50 rounded-l-lg"><ChevronLeft className="w-4 h-4" /></button>
          <span className="px-3 text-sm font-bold text-[#0d2a44] min-w-[130px] text-center">{monthLabel(month)}</span>
          <button onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Next month" className="p-2 hover:bg-slate-50 rounded-r-lg"><ChevronRight className="w-4 h-4" /></button>
        </div>
        <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500">By
          <Select className={`${inputCls()} w-44 normal-case tracking-normal font-normal text-slate-800`} value={level} onChange={(e) => setLevel(e.target.value)}>
            {LEVELS.map(([k, l]) => <option key={k} value={k}>{l} ({OWNER_OF[k]})</option>)}
          </Select>
        </label>
        <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500">Project
          <Select className={`${inputCls()} w-40 normal-case tracking-normal font-normal text-slate-800`} value={tender} onChange={(e) => setTender(e.target.value)}>
            <option value="">All projects</option>
            {projects.map((p) => <option key={p.tender_no} value={p.tender_no}>{p.project}</option>)}
          </Select>
        </label>
      </div>
      {data && (
        <div className="stat-grid">
          {FIGURES.map((f) => <Stat key={f.key} label={f.label} code={f.code} hint={f.hint} icon={f.icon} tone={f.tone}
                                     value={fmtNum(data.total[f.key], f.dp) + (f.pct && data.total[f.key] != null ? '%' : '')} />)}
        </div>
      )}
      <Card title={`${LEVEL_LABEL[level]} Figures · ${monthLabel(month)}`} icon={BarChart3}>
        {!data ? <Loading /> : !data.rows.length
          ? <p className="p-6 text-sm text-slate-500 text-center">No valid installations in {monthLabel(month)}.</p> : (
          <div className="overflow-x-auto">
            <DataTable value={data.rows} tableClassName="w-full text-sm" label="areas" rowClassName={() => 'hover:bg-slate-50/60'}>
              <Column header={LEVEL_LABEL[level]} field="name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                      body={(r) => <><b className="text-[#0d2a44]">{r.name}</b>
                        {level !== 'PROJECT' && <span className="block text-[11px] text-slate-500">{r.project} · {r.code || 'no code'}</span>}</>} />
              <Column header={`Owner (${OWNER_OF[level]})`} sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-slate-600"
                      sortFunction={(e) => naturalSort({ data: e.data, field: (r) => r.owners.join(', '), order: e.order })}
                      body={(r) => (r.owners.length ? r.owners.join(', ') : <span className="text-amber-700">Not assigned</span>)} />
              {FIGURES.map((f) => (
                <Column key={f.key} field={f.key} sortable alignHeader="right" headerClassName="px-3 py-2 text-right whitespace-nowrap"
                        header={<span title={f.hint}>{f.short}<span className="block font-normal normal-case text-slate-400">{f.code}</span></span>}
                        bodyClassName={`px-3 py-2 text-right tabular-nums ${f.bold ? 'font-bold' : ''}`}
                        body={(r) => (
                          <span title={f.key === 'mi' ? `DT ${r.dt} · HTCT ${r.htct} · LTCT ${r.ltct}` : undefined}>
                            {fmtNum(r[f.key], f.dp)}{f.pct && r[f.key] != null ? '%' : ''}
                          </span>
                        )} />
              ))}
            </DataTable>
          </div>
        )}
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- area owners */
const ownerSetBy = (o) => (o.source === 'AUTO' ? 'Automatic (Employee Master project)' : o.updated_by);

function OwnersTab({ projects, canManage, toast, onChanged, state, states, onState }) {
  const [owners, setOwners] = useState(null);
  const [error, setError] = useState(null);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState('');
  const [discomF, setDiscomF] = useState('');
  const [projF, setProjF] = useState('');
  const [levelF, setLevelF] = useState('');
  const [sourceF, setSourceF] = useState('');
  const load = useCallback(() => {
    setError(null);
    return api.req('GET', '/installations/owners').then(setOwners)
      .catch((e) => { setError(e.message); toast('error', 'Could not load area owners', e.message); });
  }, [toast]);
  useEffect(() => { load(); }, [load]);
  // The projects of the selected state (the page loads one state at a time); discom and project narrow it down.
  const inState = useMemo(() => new Map(projects.map((p) => [p.tender_no, p])), [projects]);
  const discoms = useMemo(() => [...new Set(projects.map((p) => p.discom).filter(Boolean))].sort(), [projects]);
  const projOpts = projects.filter((p) => !discomF || p.discom === discomF);
  const list = useMemo(() => (owners || []).filter((o) => {
    const p = inState.get(o.tender_no);
    if (state !== 'ALL' && !p) return false;
    if (discomF && p?.discom !== discomF) return false;
    if (projF && o.tender_no !== projF) return false;
    if (levelF && o.level !== levelF) return false;
    if (sourceF && (sourceF === 'AUTO') !== (o.source === 'AUTO')) return false;
    return !q || `${o.employee_name} ${o.employee_code} ${o.designation} ${o.area_name} ${o.area_code} TN-${o.tender_no}`.toLowerCase().includes(q.toLowerCase());
  }), [owners, q, inState, state, discomF, projF, levelF, sourceF]);
  const filtered = q || discomF || projF || levelF || sourceF;

  const remove = async (o) => {
    try { await api.req('DELETE', `/installations/owners/${o.id}`); toast('success', 'Owner removed', `${o.employee_name} · ${o.area_name}`); load(); } catch (e) { toast('error', 'Could not remove', e.message); }
  };
  const recalc = async () => {
    setBusy(true);
    try {
      const r = await api.req('POST', '/installations/recalculate');
      toast('success', 'KPIs recalculated', `${r.people} people · ${r.months} months · ${r.written} results${r.skipped_locked ? ` · ${r.skipped_locked} locked month(s) skipped` : ''}`);
      load(); onChanged?.();
    } catch (e) { toast('error', 'Could not recalculate', e.message); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-64">
          <input className={inputCls()} placeholder="Search person, code or area" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search owners" />
        </div>
        <div className="w-full sm:w-40">
          <Select className={inputCls()} value={state || 'ALL'} aria-label="State"
                  onChange={(e) => { setDiscomF(''); setProjF(''); onState(e.target.value); }}>
            {(states || []).map((s) => <option key={s} value={s}>{s}</option>)}
            <option value="ALL">All states</option>
          </Select>
        </div>
        <div className="w-full sm:w-36">
          <Select className={inputCls()} value={discomF} aria-label="Discom" onChange={(e) => { setDiscomF(e.target.value); setProjF(''); }}>
            <option value="">All discoms</option>{discoms.map((d) => <option key={d}>{d}</option>)}
          </Select>
        </div>
        <div className="w-full sm:w-36">
          <Select className={inputCls()} value={projF} aria-label="Project" onChange={(e) => setProjF(e.target.value)}>
            <option value="">All projects</option>{projOpts.map((p) => <option key={p.tender_no} value={p.tender_no}>{p.project}</option>)}
          </Select>
        </div>
        <div className="w-full sm:w-40">
          <Select className={inputCls()} value={levelF} aria-label="Owns" onChange={(e) => setLevelF(e.target.value)}>
            <option value="">Owns any level</option>
            {LEVELS.map(([k, l]) => <option key={k} value={k}>{l} ({OWNER_OF[k]})</option>)}
          </Select>
        </div>
        <div className="w-full sm:w-36">
          <Select className={inputCls()} value={sourceF} aria-label="Set by" onChange={(e) => setSourceF(e.target.value)}>
            <option value="">Set any way</option><option value="AUTO">Automatic</option><option value="MANUAL">Set by a person</option>
          </Select>
        </div>
        {filtered && <Btn small onClick={() => { setQ(''); setDiscomF(''); setProjF(''); setLevelF(''); setSourceF(''); }}>Clear</Btn>}
        {canManage && (
          <div className="flex flex-wrap gap-2 sm:ml-auto">
            <Btn icon={RefreshCw} onClick={recalc} busy={busy} title="Rewrite GEN_001, GEN_009A and GEN_009 for every owner and month">Recalculate KPIs</Btn>
            <Btn kind="primary" icon={Plus} onClick={() => setAdding(true)}>Add Owner</Btn>
          </div>
        )}
      </div>
      <Card title={owners ? `Who Owns Which Area · ${fmtNum(list.length, 0)}` : 'Who Owns Which Area'} icon={Users}>
        {error && !owners ? <LoadError message={error} onRetry={load} /> : !owners ? <Loading /> : !list.length
          ? <p className="p-6 text-sm text-slate-500 text-center">{owners.length ? 'No owner matches these filters.' : 'No area owners yet. CPMs are linked to their project automatically when the project in Employee Master matches a Tender No; add CIs, DIs and SDIs here.'}</p> : (
          <div className="overflow-x-auto">
            <DataTable value={list} dataKey="id" tableClassName="w-full text-sm" label="owners" rowClassName={() => 'hover:bg-slate-50/60'}>
              <Column header="Person" field="employee_name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                      body={(o) => <><b className="text-[#0d2a44]">{o.employee_name}</b><span className="block text-[11px] text-slate-500">{o.employee_code} · {desigCode(o.designation) || '—'}</span></>} />
              <Column header="Owns" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                      sortFunction={(e) => naturalSort({ data: e.data, field: (o) => LEVEL_LABEL[o.level], order: e.order })}
                      body={(o) => LEVEL_LABEL[o.level]} />
              <Column header="Area" field="area_name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                      body={(o) => <>{o.area_name}{o.area_code && <span className="block text-[11px] text-slate-500">{o.area_code}</span>}</>} />
              <Column header="Project" field="tender_no" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap"
                      body={(o) => <>TN-{o.tender_no}</>} />
              <Column header="Set By" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-xs text-slate-500"
                      sortFunction={(e) => naturalSort({ data: e.data, field: ownerSetBy, order: e.order })}
                      body={(o) => ownerSetBy(o) || '—'} />
              {canManage && (
                <Column headerClassName="px-3 py-2" bodyClassName="px-3 py-2 text-right"
                        body={(o) => <Btn small icon={Trash2} onClick={() => remove(o)} title="Remove this owner">Remove</Btn>} />
              )}
            </DataTable>
          </div>
        )}
      </Card>
      <p className="text-[11px] text-slate-400">After changing owners, press Recalculate KPIs so the people's scorecards and KPI tree pick up the new areas.</p>
      {adding && <AddOwner projects={projects} toast={toast} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
    </div>
  );
}

function AddOwner({ projects, toast, onClose, onSaved }) {
  const [people, setPeople] = useState([]);
  const [areas, setAreas] = useState([]);
  const [form, setForm] = useState({ employee_id: '', tender_no: projects[0]?.tender_no || '', area_code: '' });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.req('GET', '/installations/people').then(setPeople).catch(() => {});
    api.req('GET', '/installations/areas').then(setAreas).catch(() => {});
  }, []);
  const person = people.find((p) => p.id === form.employee_id);
  const level = person?.level;
  const options = useMemo(() => {
    if (!level || level === 'PROJECT') return [];
    const key = { CIRCLE: 'circle', DIVISION: 'division', SUBDIVISION: 'subdivision' }[level];
    const seen = new Map();
    areas.filter((a) => a.tender_no === form.tender_no).forEach((a) => {
      const code = a[`${key}_code`];
      if (!seen.has(code)) seen.set(code, { code, name: a[`${key}_name`] || code, parent: level === 'SUBDIVISION' ? a.division_name : level === 'DIVISION' ? a.circle_name : null });
    });
    return [...seen.values()].sort((a, b) => String(a.name).localeCompare(String(b.name)));
  }, [areas, level, form.tender_no]);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v, ...(k !== 'area_code' ? { area_code: '' } : {}) }));
  const save = async () => {
    setBusy(true); setErrors({});
    try { await api.req('POST', '/installations/owners', form); toast('success', 'Owner added', `${person?.name}`); onSaved(); } catch (e) { setErrors(errMap(e)); toast('error', 'Could not add', e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Add Area Owner" onClose={onClose} footer={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" onClick={save} busy={busy} disabled={!form.employee_id || (level !== 'PROJECT' && !form.area_code)}>Add Owner</Btn></>}>
      <div className="space-y-3">
        <Field label="Person (CPM, CI, DI or SDI)" required error={errors.employee_id}>
          <Select className={inputCls(errors.employee_id)} value={form.employee_id} onChange={(e) => set('employee_id', e.target.value)}>
            <option value="">Select…</option>
            {['CPM', 'CI', 'DI', 'SDI'].map((d) => (
              <optgroup key={d} label={d}>
                {people.filter((p) => p.designation === d).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.code}{p.project ? ` · ${p.project}` : ''}</option>)}
              </optgroup>
            ))}
          </Select>
        </Field>
        <Field label="Project (Tender No)" required>
          <Select className={inputCls()} value={form.tender_no} onChange={(e) => set('tender_no', e.target.value)}>
            {projects.map((p) => <option key={p.tender_no} value={p.tender_no}>{p.project}</option>)}
          </Select>
        </Field>
        {level && level !== 'PROJECT' && (
          <Field label={LEVEL_LABEL[level]} required error={errors.area_code} hint={`${options.length} in TN-${form.tender_no}`}>
            <Select className={inputCls(errors.area_code)} value={form.area_code} onChange={(e) => set('area_code', e.target.value)}>
              <option value="">Select…</option>
              {options.map((o) => <option key={o.code} value={o.code}>{o.name} · {o.code}{o.parent ? ` (${o.parent})` : ''}</option>)}
            </Select>
          </Field>
        )}
        {level === 'PROJECT' && <p className="text-xs text-slate-500">A CPM owns the whole project.</p>}
      </div>
    </Modal>
  );
}
