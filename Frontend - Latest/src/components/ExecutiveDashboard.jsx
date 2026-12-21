import React, { useState, useEffect } from 'react';
import { LogOut, GitBranch, ChevronRight } from 'lucide-react';
import { Button, StatCard, KpiScorecardTable } from './ui';
import { api } from '../services/api';
import { desigCode } from '../lib/designation';
import AnalyticsBoard from './analytics/AnalyticsBoard';
import PageMeta from './common/PageMeta';
import IndividualScorecard from './analytics/IndividualScorecard';

export default function ExecutiveDashboard({ onNavigateView, onLogout, currentUser }) {
  const [hierarchyNodes, setHierarchyNodes] = useState([]);
  const [selectedNodeCode, setSelectedNodeCode] = useState(currentUser?.employeeCode || '');
  const [loadingKpis, setLoadingKpis] = useState(false);

  const loadData = () => {
    if (!currentUser?.token) return;
    setLoadingKpis(true);
    api.getHierarchyKpis()
      .then((nodes) => {
        if (Array.isArray(nodes)) {
          setHierarchyNodes(nodes);
          setSelectedNodeCode((prev) => prev || nodes[0]?.employee_code || '');
        }
      })
      .catch((err) => console.warn('Executive data fetch notice:', err.message))
      .finally(() => setLoadingKpis(false));
  };

  useEffect(() => {
    loadData();
  }, [currentUser?.token]);

  const activeNode = hierarchyNodes.find(n => n.employee_code === selectedNodeCode) || hierarchyNodes[0];
  const rootNode = hierarchyNodes[0];
  const k001 = rootNode?.kpis?.find(k => k.kpi_code === 'GEN_001');
  const k005 = rootNode?.kpis?.find(k => k.kpi_code === 'GEN_005');
  const k004 = rootNode?.kpis?.find(k => k.kpi_code === 'GEN_004');

  const canUpdateKpi = currentUser?.permissions?.includes('kpi:update');

  const handleRecordAchievement = async (kpi, delta) => {
    await api.recordAchievement({
      targetId: kpi.target_id,
      actualValue: delta,
      remarks: `Updated ${kpi.kpi_code} from CPM Executive Dashboard`,
    });
    loadData();
  };

  return (
    <div className="w-full max-w-none px-3 sm:px-4 lg:px-5 py-5 sm:py-6 space-y-6 sm:space-y-8">

      <PageMeta sub={`${currentUser?.section || 'State Smart Metering Rollout Scorecard'} · ${currentUser?.name || ''} (${currentUser?.employeeCode || ''} · ${currentUser?.roleCode || ''}) · ${hierarchyNodes.length} team members`} />
      {currentUser?.allowedViews?.includes('region') && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          <Button variant="navy" size="md" onClick={() => onNavigateView('region')}>
            Switch to CI Circle View &rarr;
          </Button>
        </div>
      )}

      {/* Key Highlights */}
      <div id="fy-targets" className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-5">
        <StatCard
          title={k001?.kpi_name || 'Monthly MI Plan'}
          value={k001?.achievement_percent != null ? `${Number(k001.achievement_percent).toFixed(1)}%` : '-'}
          badgeText=""
          badgeType="fy"
          progress={k001?.achievement_percent != null ? Number(k001.achievement_percent) : 0}
          progressLabel="Achievement"
        />

        <StatCard
          title="SLA Penalty"
          value={k005?.achievement_percent != null ? `${Number(k005.achievement_percent).toFixed(1)}%` : '-'}
          badgeText="Achievement"
          badgeType={k005?.achievement_percent >= 90 ? 'success' : k005?.achievement_percent >= 60 ? 'default' : 'error'}
          progress={k005?.achievement_percent != null ? Number(k005.achievement_percent) : 0}
          progressLabel="Achievement"
          footerText={k004?.achievement_percent != null ? `Never-comm achievement: ${Number(k004.achievement_percent).toFixed(1)}%` : ''}
        />
      </div>

      <IndividualScorecard />

      {/* KPI analytics: charts, period filter, reports */}
      <AnalyticsBoard title="KPI Analytics & Reports (CPM)" />

      {/* CPM > CI Interactive Hierarchy Tree */}
      <div id="hierarchy-section" className="bg-white rounded-xl shadow-xs border border-slate-200 p-5 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between mb-4 gap-2">
          <div className="min-w-0">
            <h3 className="font-bold text-base text-[#0d2a44] flex items-center gap-2">
              <GitBranch className="w-4 h-4 text-[#f26522]" />
              <span>CPM &gt; CI Organization &amp; KPI Tree</span>
            </h3>
            <p className="text-xs text-slate-500">
              Click any employee card below to inspect their KPIs and role-scoped modules.
            </p>
          </div>
          <span className="text-[11px] font-bold text-indigo-700 bg-indigo-50 px-2.5 py-1 rounded border border-indigo-200 w-fit">
            Click Employee to Inspect KPIs
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {hierarchyNodes.map((emp) => {
            const isSelected = selectedNodeCode === emp.employee_code;
            return (
              <div
                key={emp.id}
                onClick={() => setSelectedNodeCode(emp.employee_code)}
                className={`min-w-0 border-2 rounded-xl p-4 transition cursor-pointer ${isSelected
                  ? 'border-[#f26522] bg-orange-50/40 shadow-sm'
                  : 'border-slate-200 hover:border-slate-300 bg-[#fbfcfd]'
                  }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1.5 min-w-0">
                  <span className={`shrink-0 text-[10px] font-extrabold text-white px-2 py-0.5 rounded uppercase ${emp.badge_color}`}>
                    {desigCode(emp.employee_type)} • L{emp.hierarchy_level}
                  </span>
                  <span className="text-[11px] font-mono font-bold text-slate-500 truncate">{emp.employee_code}</span>
                </div>
                <h4 className="font-bold text-sm text-[#0d2a44] truncate" title={emp.full_name}>{emp.full_name}</h4>
                <p className="text-[11px] text-slate-500 mb-2 [overflow-wrap:anywhere]">{emp.section || emp.role_title}</p>
                {emp.reporting_manager_name && (
                  <p className="text-[10px] text-slate-400 mb-2">
                    Reports To: <strong className="text-slate-600">{emp.reporting_manager_name}</strong>
                  </p>
                )}
                <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 pt-2 border-t border-slate-200/80 text-[11px]">
                  <span className="font-bold text-[#195584]">{emp.kpis.length} KPIs • {emp.modules.length} Mods</span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onNavigateView(emp.allowed_views[0] || 'station');
                    }}
                    className="text-[#f26522] font-bold flex items-center gap-0.5 hover:underline"
                  >
                    <span>Open View</span>
                    <ChevronRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* KPI Scorecard for Selected Employee */}
      <KpiScorecardTable
        id="cpm-kpi-table"
        title={`KPI Scorecard — ${activeNode?.full_name || currentUser?.name}`}
        subtitle={`Employee ID: ${activeNode?.employee_code || ''} • Role: ${activeNode?.role_title || ''} • Section: ${activeNode?.section || ''}`}
        roleLabel={`${desigCode(activeNode?.employee_type) || ''} (${activeNode?.employee_code || ''})`}
        kpis={activeNode?.kpis || []}
        employeeName={activeNode?.full_name}
        employeeCode={activeNode?.employee_code}
        loading={loadingKpis}
        canUpdate={canUpdateKpi}
        onRecordAchievement={handleRecordAchievement}
      />

    </div>
  );
}
