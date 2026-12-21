import React, { useState } from 'react';
import { Search, CheckCircle2, AlertTriangle, TrendingUp, TrendingDown } from 'lucide-react';
import MonthlyPerformanceModal from './MonthlyPerformanceModal';
import { DataTable, Column, naturalSort } from './DataTable';

export default function KpiScorecardTable({
  id,
  title,
  subtitle,
  kpis = [],
  employeeName,
  employeeCode,
  roleLabel,
  loading = false,
  canUpdate = false,
  onRecordAchievement
}) {
  const [search, setSearch] = useState('');
  const [monthlyTargetId, setMonthlyTargetId] = useState(null);

  const filtered = kpis.filter((k) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return (
      String(k.kpi_code || '').toLowerCase().includes(q) ||
      String(k.kpi_name || '').toLowerCase().includes(q)
    );
  });

  return (
    <div id={id} className="bg-white rounded-xl shadow-xs border border-slate-200 overflow-hidden">
      <div className="p-4 sm:p-6 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 mb-1">
            <h3 className="min-w-0 text-base sm:text-lg font-bold text-[#0d2a44] [overflow-wrap:anywhere]">{title}</h3>
            {roleLabel && (
              <span className="text-[10px] font-extrabold uppercase bg-indigo-50 text-indigo-700 border border-indigo-200 px-2 py-0.5 rounded">
                {roleLabel}
              </span>
            )}
            <span className="text-[10px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 px-2 py-0.5 rounded">
              {kpis.length} KPIs
            </span>
          </div>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
            {subtitle || `Owner: ${employeeName || 'Officer'} (${employeeCode || '-'})`}
          </p>
        </div>

        <div className="relative w-full sm:w-64 sm:shrink-0">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search KPI code or name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full text-xs pl-8 pr-3 py-1.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-1 focus:ring-[#f26522]"
          />
        </div>
      </div>

      {loading ? (
        <div className="p-8 text-center text-xs text-slate-500">Loading KPIs...</div>
      ) : filtered.length === 0 ? (
        <div className="p-8 text-center text-xs text-slate-500">No KPIs available.</div>
      ) : (
        <div className="overflow-x-auto">
        <DataTable value={filtered} className="text-xs text-slate-700" tableClassName="min-w-[760px]" label="KPIs"
                   rowClassName={() => 'hover:bg-slate-50/80 transition'}>
          <Column header="KPI Name" sortable field="kpi_name" headerClassName="py-3 px-4" bodyClassName="py-3 px-4" body={(kpi) => (
            <>
                      <button type="button" onClick={() => kpi.target_id && setMonthlyTargetId(kpi.target_id)} className="text-left hover:underline" title="View month-wise performance">
                        <div className="font-semibold text-[#0d2a44]">{kpi.kpi_name}</div>
                      </button>
                      {kpi.description && (
                        <div className="text-[11px] text-slate-400">{kpi.description}</div>
                      )}
            </>
          )} />
          <Column header="Freq / Unit" sortable sortField="frequency" sortFunction={(e) => naturalSort({ data: e.data, field: (k) => `${k.frequency || ''} ${k.unit || ''}`, order: e.order })}
                  headerClassName="py-3 px-4" bodyClassName="py-3 px-4" body={(kpi) => (
                      <div className="flex items-center gap-1.5">
                        <span className="bg-slate-100 text-slate-700 text-[10px] font-bold px-1.5 py-0.5 rounded">
                          {kpi.frequency}
                        </span>
                        <span className="text-[11px] text-slate-500">{kpi.unit}</span>
                        {kpi.polarity === 'NEGATIVE' ? (
                          <TrendingDown className="w-3 h-3 text-sky-600" title="Lower is better" />
                        ) : (
                          <TrendingUp className="w-3 h-3 text-emerald-600" title="Higher is better" />
                        )}
                      </div>
          )} />
          <Column header="Achievement %" sortable sortField="achievement_percent"
                  sortFunction={(e) => naturalSort({ data: e.data, field: (k) => (k.target == null || k.achievement_percent == null ? null : Number(k.achievement_percent)), order: e.order })}
                  headerClassName="py-3 px-4 w-56" bodyClassName="py-3 px-4" body={(kpi) => {
                const noTarget = kpi.target == null;
                const pct = Number(kpi.achievement_percent || 0);
                const cappedPct = Math.min(Math.max(pct, 0), 100);
                const isPass = pct >= 90;
                const isWarn = pct >= 60 && pct < 90;
                return (
                      noTarget || kpi.achievement_percent == null ? (
                        <span className="text-slate-400 font-semibold">—</span>
                      ) : (
                      <>
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span className={`font-bold flex items-center gap-1 ${
                          isPass ? 'text-emerald-700' : isWarn ? 'text-amber-700' : 'text-rose-700'
                        }`}>
                          {isPass ? <CheckCircle2 className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
                          {pct.toFixed(1)}%
                        </span>
                      </div>
                      <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            isPass ? 'bg-emerald-500' : isWarn ? 'bg-amber-500' : 'bg-rose-500'
                          }`}
                          style={{ width: `${cappedPct}%` }}
                        />
                      </div>
                      </>
                      )
                );
          }} />
          <Column header="B2B" alignHeader="right" headerClassName="py-3 px-4 text-right" bodyClassName="py-3 px-4 text-right" body={(kpi) => (
                      <button
                        type="button"
                        disabled={!kpi.target_id}
                        onClick={() => setMonthlyTargetId(kpi.target_id)}
                        title="Better than Before"
                        className="b2b-btn inline-flex items-center text-[10px] font-extrabold px-2.5 py-1 rounded bg-sky-100 text-[#195584] hover:bg-[#195584] hover:text-white transition-colors disabled:opacity-40"
                      >
                        B2B
                      </button>
          )} />
        </DataTable>
        </div>
      )}
      {monthlyTargetId && <MonthlyPerformanceModal targetId={monthlyTargetId} onClose={() => setMonthlyTargetId(null)} />}
    </div>
  );
}
