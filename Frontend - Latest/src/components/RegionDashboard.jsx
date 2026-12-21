import React, { useState, useEffect } from 'react';
import {
  AlertCircle,
  ArrowUpRight,
  RefreshCw,
  Search,
  Send,
  LogOut
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer
} from 'recharts';
import { Button, StatCard, StatusBadge, Modal, FormField, RedItemBanner, KpiScorecardTable } from './ui';
import { DataTable, Column } from './ui/DataTable';
import { api } from '../services/api';
import AnalyticsBoard from './analytics/AnalyticsBoard';
import PageMeta from './common/PageMeta';
import Select from './ui/Select';

export default function RegionDashboard({
  onSelectStation,
  onOpenFeedModal,
  currentUser,
  onLogout
}) {
  const [circles, setCircles] = useState([]);
  const [redItems, setRedItems] = useState([]);
  const [selectedCircleId, setSelectedCircleId] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [activeRedItemModal, setActiveRedItemModal] = useState(null);
  const [resolutionNote, setResolutionNote] = useState('');
  const [hierarchyNodes, setHierarchyNodes] = useState([]);
  const [loadingKpis, setLoadingKpis] = useState(false);

  const loadData = () => {
    if (!currentUser?.token) return;
    setLoadingKpis(true);
    Promise.all([api.getHierarchyKpis(), api.getOperationsOverview()])
      .then(([nodes, ops]) => {
        if (Array.isArray(nodes)) setHierarchyNodes(nodes);
        if (ops?.circles) {
          setCircles(ops.circles);
          setSelectedCircleId((prev) => {
            if (prev && ops.circles.some(c => c.id === prev)) return prev;
            const own = ops.circles.find(c => c.lead_code === currentUser?.employeeCode);
            return own?.id || ops.circles[0]?.id || '';
          });
        }
        if (ops?.red_items) setRedItems(ops.red_items);
      })
      .catch((err) => console.warn('Circle data fetch notice:', err.message))
      .finally(() => setLoadingKpis(false));
  };

  useEffect(() => {
    loadData();
  }, [currentUser?.token, currentUser?.employeeCode]);

  const currentCircle = circles.find(c => c.id === selectedCircleId) || circles[0];
  const ciNode = hierarchyNodes.find(n => n.employee_code === currentCircle?.lead_code)
    || hierarchyNodes.find(n => n.employee_code === currentUser?.employeeCode)
    || hierarchyNodes.find(n => n.employee_type === 'CI')
    || hierarchyNodes[0];
  const subordinateDis = hierarchyNodes.filter(n => n.employee_type === 'DI');
  const circleRedItems = redItems.filter(r => !currentCircle || r.circle_id === currentCircle.id);

  const filteredCircles = circles.filter(c => {
    if (statusFilter !== 'all' && c.status !== statusFilter) return false;
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      if (!c.name.toLowerCase().includes(q) && !c.lead_name.toLowerCase().includes(q)) {
        return false;
      }
    }
    return true;
  });

  const handleResolveRedItem = async (item) => {
    if (!item?.id) return;
    try {
      await api.resolveRedItem(item.id, resolutionNote || 'Resolved by Circle Incharge');
      setActiveRedItemModal(null);
      setResolutionNote('');
      loadData();
    } catch (err) {
      alert(err.message);
    }
  };

  const canUpdateKpi = currentUser?.permissions?.includes('kpi:update');
  const handleRecordAchievement = async (kpi, delta) => {
    await api.recordAchievement({
      targetId: kpi.target_id,
      actualValue: delta,
      remarks: `Updated ${kpi.kpi_code} from Circle Scorecard`,
    });
    loadData();
  };

  return (
    <div className="w-full max-w-none px-3 sm:px-4 lg:px-5 py-5 sm:py-6 space-y-6 sm:space-y-8">

      <PageMeta sub={`${currentCircle?.name || currentUser?.section || 'Circle Scorecard'} · Circle In-charge: ${currentCircle?.lead_name || currentUser?.name || ''} (${currentCircle?.lead_code || currentUser?.employeeCode || ''}) · Reports to: ${ciNode?.reporting_manager_name || currentUser?.reportingManagerName || 'Kapil Kulhari (CPM)'}`} />
      <div className="flex flex-wrap items-center justify-end gap-2">
          {currentCircle && (
            <StatusBadge
              status={currentCircle.status}
              label={currentCircle.status === 'on_track' ? 'On Plan' : 'Slow Week Lag'}
            />
          )}
          {circles.length > 1 && (
            <Select
              value={selectedCircleId}
              onChange={(e) => setSelectedCircleId(e.target.value)}
              className="max-w-full text-xs font-semibold bg-[#f8fafd] border border-slate-300 rounded-lg px-3 py-2 text-slate-700 focus:outline-none focus:ring-2 focus:ring-[#f26522]"
            >
              {circles.map(c => (
                <option key={c.id} value={c.id}>{c.name} ({c.lead_name})</option>
              ))}
            </Select>
          )}

          <Button variant="secondary" size="sm" onClick={onOpenFeedModal} icon={RefreshCw}>
            Feed Sync
          </Button>

          {currentUser?.allowedViews?.includes('station') && (
            <Button
              variant="primary"
              size="sm"
              onClick={() => onSelectStation('st-04')}
              icon={ArrowUpRight}
              iconPosition="right"
            >
              Drilldown to Station (DI)
            </Button>
          )}
      </div>

      {/* Circle Stat Cards */}
      {currentCircle && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
          <StatCard
            title="Today's Installation Rate"
            value={`${Math.min(100, currentCircle.target_daily ? (currentCircle.actual_daily / currentCircle.target_daily) * 100 : 0).toFixed(1)}%`}
            badgeText="Daily"
            badgeType="daily"
            progress={Math.min(100, currentCircle.target_daily ? (currentCircle.actual_daily / currentCircle.target_daily) * 100 : 0)}
            progressLabel="Achievement"
          />

          <StatCard
            title="Circle Month"
            value={`${Math.min(100, currentCircle.target_mtd ? (currentCircle.actual_mtd / currentCircle.target_mtd) * 100 : 0).toFixed(1)}%`}
            badgeText="Month"
            badgeType="fy"
            progress={Math.min(100, currentCircle.target_mtd ? (currentCircle.actual_mtd / currentCircle.target_mtd) * 100 : 0)}
            progressLabel="Achievement"
          />

          <StatCard
            title="Cellular Latching SLA"
            value={`${currentCircle.latched_percent}%`}
            badgeText="> 90% SLA"
            badgeType="success"
            footerText={`${currentCircle.old_meters_returned.toLocaleString()} legacy meters returned`}
          />

          <StatCard
            title="Active Red Items"
            value={circleRedItems.length}
            badgeText={`${circleRedItems.length} Open`}
            badgeType={circleRedItems.length > 0 ? 'error' : 'success'}
            footerText={circleRedItems[0]?.owner_label || 'All Clear'}
          />
        </div>
      )}

      {/* Circle Comparison Bar Chart */}
      {circles.length > 0 && (
        <div className="bg-white rounded-xl shadow-xs border border-slate-200 p-5 sm:p-6">
          <div className="flex items-center justify-between mb-4">
            <div className="min-w-0">
              <h3 className="font-bold text-sm text-[#0d2a44]">Accessible Circles Month Completion %</h3>
              <p className="text-xs text-slate-500">Scoped to your role hierarchy</p>
            </div>
          </div>
          <div className="h-[220px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={circles.map(c => ({ name: `${c.code} (${c.lead_name})`, rate: c.run_rate_percent }))}
                margin={{ top: 10, right: 10, left: -10, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={{ stroke: '#e2e8f0' }} />
                <YAxis tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} domain={[0, 110]} />
                <Tooltip formatter={(val) => [`${val}%`, 'Month Achievement']} />
                <Bar dataKey="rate" fill="#195584" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Red Item Banners */}
      <div id="red-items" className="space-y-3">
        {circleRedItems.map((item) => (
          <RedItemBanner
            key={item.id}
            title={`Active Bottleneck (${item.code}): ${item.title}`}
            owner={item.owner_label}
            deadline={`Age: ${item.age}`}
            zone={currentCircle?.name}
            actionText="Resolve / Dispatch"
            onAction={() => {
              setActiveRedItemModal(item);
              setResolutionNote(item.action_note || '');
            }}
            secondaryActionText={currentUser?.allowedViews?.includes('station') ? 'Inspect in Station →' : undefined}
            onSecondaryAction={() => onSelectStation('st-04')}
          />
        ))}
      </div>

      {/* KPI analytics */}
      <AnalyticsBoard title="Circle KPI Analytics & Reports" />

      {/* Circle KPI scorecard */}
      <KpiScorecardTable
        id="ci-kpi-table"
        title={`Circle KPI Scorecard — ${ciNode?.full_name || currentUser?.name}`}
        subtitle={`Employee ID: ${ciNode?.employee_code || currentUser?.employeeCode} • Role: ${ciNode?.role_title || currentUser?.roleTitle}`}
        roleLabel={`CI (${ciNode?.employee_code || currentUser?.employeeCode})`}
        kpis={ciNode?.kpis || []}
        employeeName={ciNode?.full_name}
        employeeCode={ciNode?.employee_code}
        loading={loadingKpis}
        canUpdate={canUpdateKpi}
        onRecordAchievement={handleRecordAchievement}
      />

      {/* Direct DI Subordinates Section (rendered when user has subordinate_management & DI reports) */}
      {subordinateDis.length > 0 && currentUser?.allowedModules?.includes('subordinate_management') && (
        <div id="ci-subordinates" className="bg-white rounded-xl shadow-xs border border-slate-200 p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div className="min-w-0">
              <h3 className="font-bold text-base text-[#0d2a44]">Direct Division Incharge (DI) Reports Under Your Circle</h3>
              <p className="text-xs text-slate-500">CI &gt; DI reporting line</p>
            </div>
            <span className="text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 px-2.5 py-1 rounded">
              {subordinateDis.length} Direct DI
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {subordinateDis.map((di) => (
              <div key={di.id} className="min-w-0 border border-emerald-200 bg-emerald-50/40 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="min-w-0">
                  <span className="text-[10px] font-extrabold bg-emerald-600 text-white px-2 py-0.5 rounded uppercase">
                    DI • {di.employee_code}
                  </span>
                  <h4 className="font-bold text-sm text-[#0d2a44] mt-1 truncate" title={di.full_name}>{di.full_name}</h4>
                  <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{di.section}</p>
                  <p className="text-[11px] text-emerald-700 font-semibold mt-1 [overflow-wrap:anywhere]">
                    {di.kpis?.length || 0} Assigned KPIs • Reports to {di.reporting_manager_name}
                  </p>
                </div>
                <Button variant="primary" size="sm" onClick={() => onSelectStation('st-04')}>
                  Open Station &rarr;
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Circles Table */}
      <div id="stations-list" className="bg-white rounded-xl shadow-xs border border-slate-200 overflow-hidden">
        <div className="p-5 sm:p-6 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0">
            <h3 className="text-base font-bold text-[#0d2a44]">Circles Hierarchy Scorecard</h3>
            <p className="text-xs text-slate-500">Scoped by logged-in role hierarchy</p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full sm:w-auto">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search circle or CI..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full sm:w-auto text-xs pl-8 pr-3 py-1.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-1 focus:ring-[#f26522]"
              />
            </div>

            <div className="flex items-center bg-slate-100 rounded-lg p-0.5 text-xs">
              <button
                onClick={() => setStatusFilter('all')}
                className={`px-2.5 py-1 rounded font-medium ${statusFilter === 'all' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600'}`}
              >
                All ({circles.length})
              </button>
              <button
                onClick={() => setStatusFilter('on_track')}
                className={`px-2.5 py-1 rounded font-medium ${statusFilter === 'on_track' ? 'bg-white text-emerald-700 shadow-xs' : 'text-slate-600'}`}
              >
                On Track
              </button>
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <DataTable
            value={filteredCircles}
            dataKey="id"
            label="circles"
            tableClassName="min-w-[640px]"
            rowClassName={(c) => `hover:bg-slate-50/70 transition ${c.id === selectedCircleId ? 'bg-sky-50/40' : ''}`}
          >
            <Column
              field="name"
              header="Circle"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(c) => (
                <>
                  <div className="font-bold text-slate-900">{c.name}</div>
                  <div className="text-[11px] text-slate-400">{c.stations_count} Stations • {c.active_installers} Installers</div>
                </>
              )}
            />
            <Column
              field="lead_name"
              header="Circle Incharge (CI)"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4 font-medium text-slate-800"
              body={(c) => <>{c.lead_name} ({c.lead_code})</>}
            />
            <Column
              field="actual_daily"
              header="Today Plan vs Act"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(c) => (
                <>
                  <span className="font-bold text-slate-900">{c.actual_daily.toLocaleString()}</span>
                  <span className="text-slate-400"> / {c.target_daily.toLocaleString()}</span>
                </>
              )}
            />
            <Column
              field="run_rate_percent"
              header="Month Run Rate"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(c) => (
                <span className={`font-bold ${c.run_rate_percent >= 80 ? 'text-emerald-600' : 'text-amber-600'}`}>
                  {c.run_rate_percent}%
                </span>
              )}
            />
            <Column
              field="latched_percent"
              header="Cellular Latch"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4 font-semibold text-slate-800"
              body={(c) => <>{c.latched_percent}%</>}
            />
            <Column
              field="red_items_count"
              header="Red Bottlenecks"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(c) => (c.red_items_count > 0 ? (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-rose-100 text-rose-800">
                  <AlertCircle className="w-3 h-3" />
                  {c.red_items_count} Open
                </span>
              ) : (
                <StatusBadge status="on_track" label="0 Issues" />
              ))}
            />
            <Column
              header="Action"
              alignHeader="right"
              headerClassName="py-3 px-4 text-right"
              bodyClassName="py-3 px-4 text-right"
              body={() => (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => onSelectStation('st-04')}
                  className="text-[#195584] hover:text-[#f26522] underline"
                >
                  View Station &rarr;
                </Button>
              )}
            />
          </DataTable>
        </div>
      </div>

      {/* Red Item Resolution Modal */}
      <Modal
        isOpen={Boolean(activeRedItemModal)}
        onClose={() => setActiveRedItemModal(null)}
        title="Corrective Action Dispatch"
        subtitle="Mark bottleneck as resolved"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setActiveRedItemModal(null)}>Cancel</Button>
            <Button variant="primary" size="sm" icon={Send} onClick={() => handleResolveRedItem(activeRedItemModal)}>
              Resolve &amp; Save
            </Button>
          </>
        }
      >
        {activeRedItemModal && (
          <div className="space-y-4">
            <div className="bg-rose-50 border border-rose-200 rounded-lg p-3 text-xs space-y-1">
              <div><strong>Issue:</strong> {activeRedItemModal.title}</div>
              <div><strong>Owner:</strong> {activeRedItemModal.owner_label}</div>
            </div>
            <FormField
              label="Intervention Action Note"
              type="textarea"
              rows={3}
              value={resolutionNote}
              onChange={(e) => setResolutionNote(e.target.value)}
              required
            />
          </div>
        )}
      </Modal>

    </div>
  );
}
