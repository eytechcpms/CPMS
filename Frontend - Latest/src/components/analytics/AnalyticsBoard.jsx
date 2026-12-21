import React, { useEffect, useState } from 'react';
import { BarChart3, Download, Loader2, RefreshCw } from 'lucide-react';
import { api } from '../../services/api';
import ChartCard from './ChartCard';
import { GRANULARITIES, exportAllCsv } from './chartUtils';
import Select from '../ui/Select';

export default function AnalyticsBoard({ id = 'analytics-section', title = 'KPI Analytics & Reports' }) {
  const [catalog, setCatalog] = useState(null);
  const [scope, setScope] = useState(null);
  const [granularity, setGranularity] = useState('month');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [data, setData] = useState([]);
  const [hidden, setHidden] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.getAnalyticsCatalog()
      .then((c) => { setCatalog(c); setScope(c.default_scope); })
      .catch((e) => setError(e.message));
  }, []);

  const load = () => {
    if (!scope) return;
    setLoading(true);
    setError('');
    api.getAnalyticsOverview({ granularity, scope, start, end })
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, [scope, granularity, start, end]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleKpi = (key) => setHidden((h) => (h.includes(key) ? h.filter((k) => k !== key) : [...h, key]));
  const shown = data.filter((s) => !hidden.includes(s.metric));
  const scopeLocked = catalog && catalog.scopes.length === 1;

  return (
    <section id={id} className="space-y-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4 sm:p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-bold text-base text-[#0d2a44] flex items-center gap-2">
              <BarChart3 className="w-4 h-4 shrink-0 text-[#f26522]" />{title}
            </h3>
            <p className="text-xs text-slate-500">
              Pick a period, then change any chart's type and download it as CSV, PNG or PDF.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={scope || ''} onChange={(e) => setScope(e.target.value)} disabled={scopeLocked}
              className="max-w-full text-xs font-semibold border border-slate-200 rounded-md px-2.5 py-1.5 bg-white text-slate-700 disabled:bg-slate-50">
              {(catalog?.scopes || []).map((s) => <option key={s} value={s}>{s === 'ALL' ? 'All circles (project)' : s}</option>)}
            </Select>
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)} title="From"
              className="text-xs border border-slate-200 rounded-md px-2 py-1.5 text-slate-700" />
            <span className="text-xs text-slate-400">to</span>
            <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} title="To"
              className="text-xs border border-slate-200 rounded-md px-2 py-1.5 text-slate-700" />
            {(start || end) && (
              <button onClick={() => { setStart(''); setEnd(''); }} className="text-xs text-[#f26522] font-semibold hover:underline">Clear</button>
            )}
            <button onClick={load} title="Refresh" className="p-1.5 rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
            </button>
            <button onClick={() => exportAllCsv(data, scope, granularity)} disabled={!data.length}
              className="flex items-center gap-1.5 text-xs font-bold bg-[#0d2a44] text-white rounded-md px-3 py-1.5 hover:bg-[#195584] disabled:opacity-40">
              <Download className="w-3.5 h-3.5" />Export All
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1 bg-slate-100 rounded-lg p-1 w-fit max-w-full">
          {GRANULARITIES.map((g) => (
            <button key={g.key} onClick={() => setGranularity(g.key)}
              className={`text-xs font-bold px-3 py-1.5 rounded-md transition ${granularity === g.key ? 'bg-white text-[#f26522] shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>
              {g.label}
            </button>
          ))}
        </div>

        {data.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-bold text-slate-500 mr-1">KPIs:</span>
            {data.map((s) => {
              const on = !hidden.includes(s.metric);
              return (
                <button key={s.metric} onClick={() => toggleKpi(s.metric)}
                  className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${on ? 'bg-[#0d2a44] text-white border-[#0d2a44]' : 'bg-white text-slate-500 border-slate-200'}`}>
                  {s.name}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {error && <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">{error}</div>}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {shown.map((s) => <ChartCard key={`${s.metric}-${s.scope}`} series={s} />)}
      </div>
    </section>
  );
}
