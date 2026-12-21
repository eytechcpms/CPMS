import React, { useState, useEffect } from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  Plus,
  Search,
  Radio,
  Wifi,
  ArrowLeft,
  Phone,
  Gauge,
  Barcode,
  LogOut
} from 'lucide-react';
import { Button, StatCard, StatusBadge, Modal, FormField, RedItemBanner, KpiScorecardTable } from './ui';
import { DataTable, Column, naturalSort } from './ui/DataTable';
import { api } from '../services/api';
import PageMeta from './common/PageMeta';

export default function StationPage({
  stationId = 'st-04',
  openAddSignal = 0,
  onBackToRegion,
  currentUser,
  onLogout
}) {
  const [stationMeta, setStationMeta] = useState(null);
  const [gangs, setGangs] = useState([]);
  const [workOrders, setWorkOrders] = useState([]);
  const [redItems, setRedItems] = useState([]);
  const [stationKpis, setStationKpis] = useState([]);
  const [loadingKpis, setLoadingKpis] = useState(false);

  const [filterStatus, setFilterStatus] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [showAddModal, setShowAddModal] = useState(false);
  const [selectedOrder, setSelectedOrder] = useState(null);

  const [isLatchingTesting, setIsLatchingTesting] = useState(false);
  const [latchingStep, setLatchingStep] = useState(0);
  const [formData, setFormData] = useState({
    consumerId: 'CA-2009849',
    consumerName: '',
    address: '',
    category: 'Domestic (1-Phase)',
    oldMeterNo: '',
    oldReading: '4392.5 kWh',
    newMeterNo: '',
    installer: 'Ramesh Patel (Gang Alpha)',
    feeder: '11kV Feeder 9A',
    dtr: 'DTR-104 (250 kVA)'
  });

  const loadStationData = () => {
    if (!currentUser?.token) return;
    setLoadingKpis(true);
    Promise.all([api.getHierarchyKpis(), api.getOperationsOverview()])
      .then(([nodes, ops]) => {
        if (Array.isArray(nodes)) {
          const diNode = nodes.find(n => n.employee_code === currentUser?.employeeCode)
            || nodes.find(n => n.employee_type === 'DI')
            || nodes[0];
          if (diNode?.kpis) setStationKpis(diNode.kpis);
        }
        if (ops?.stations?.length) setStationMeta(ops.stations[0]);
        if (ops?.gangs) setGangs(ops.gangs);
        if (ops?.work_orders) setWorkOrders(ops.work_orders);
        if (ops?.red_items) setRedItems(ops.red_items);
      })
      .catch((err) => console.warn('Station data fetch notice:', err.message))
      .finally(() => setLoadingKpis(false));
  };

  useEffect(() => {
    loadStationData();
  }, [currentUser?.token, currentUser?.employeeCode]);

  useEffect(() => {
    if (openAddSignal > 0) setShowAddModal(true);
  }, [openAddSignal]);

  const filteredOrders = workOrders.filter(wo => {
    if (filterStatus === 'completed' && !String(wo.status).includes('Completed')) return false;
    if (filterStatus === 'pending' && !String(wo.status).includes('Latching') && !String(wo.status).includes('Locked')) return false;
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      return (
        String(wo.consumer_name).toLowerCase().includes(q) ||
        String(wo.consumer_id).toLowerCase().includes(q) ||
        String(wo.new_meter_no).toLowerCase().includes(q) ||
        String(wo.installer).toLowerCase().includes(q)
      );
    }
    return true;
  });

  const handleStartLatchingTest = (e) => {
    e.preventDefault();
    if (!formData.consumerName || !formData.newMeterNo) return;

    setIsLatchingTesting(true);
    setLatchingStep(1);

    setTimeout(() => {
      setLatchingStep(2);
      setTimeout(() => {
        setLatchingStep(3);
        api.createWorkOrder({
          consumer_id: formData.consumerId,
          consumer_name: formData.consumerName,
          address: formData.address,
          category: formData.category,
          old_meter_no: formData.oldMeterNo,
          old_reading: formData.oldReading,
          new_meter_no: formData.newMeterNo,
          installer: formData.installer,
          feeder: formData.feeder,
          dtr: formData.dtr,
          site_id: stationMeta?.id,
        })
          .then(() => loadStationData())
          .catch((err) => alert(err.message))
          .finally(() => {
            setIsLatchingTesting(false);
            setShowAddModal(false);
            setLatchingStep(0);
            setFormData({
              consumerId: `CA-200${Math.floor(1000 + Math.random() * 9000)}`,
              consumerName: '',
              address: '',
              category: 'Domestic (1-Phase)',
              oldMeterNo: '',
              oldReading: '4392.5 kWh',
              newMeterNo: '',
              installer: 'Ramesh Patel (Gang Alpha)',
              feeder: '11kV Feeder 9A',
              dtr: 'DTR-104 (250 kVA)'
            });
          });
      }, 600);
    }, 600);
  };

  const k018 = stationKpis.find(k => k.kpi_code === 'GEN_001' || k.kpi_code?.startsWith('GEN_001.'));
  const todayTarget = gangs.reduce((acc, g) => acc + Number(g.today_target || 0), 0);
  const todayInstalled = gangs.reduce((acc, g) => acc + Number(g.installed || 0), 0);
  const canUpdateKpi = currentUser?.permissions?.includes('kpi:update');

  const handleRecordAchievement = async (kpi, delta) => {
    await api.recordAchievement({
      targetId: kpi.target_id,
      actualValue: delta,
      remarks: `Updated ${kpi.kpi_code} from Station Cockpit`,
    });
    loadStationData();
  };

  return (
    <div className="w-full max-w-none px-3 sm:px-4 lg:px-5 py-5 sm:py-6 space-y-6 sm:space-y-8">

      <PageMeta sub={`${stationMeta?.name || currentUser?.section || 'Station 04 - Metro North Sub-Division'} · Division Incharge: ${stationMeta?.in_charge || currentUser?.name || ''} (${stationMeta?.in_charge_code || '109103'})${currentUser?.email ? ` · ${currentUser.email}` : ''}`} />
      {((currentUser?.allowedViews ? currentUser.allowedViews.includes('region') : false) || currentUser?.allowedModules?.includes('log_installation')) && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {(currentUser?.allowedViews ? currentUser.allowedViews.includes('region') : false) && (
            <button
              onClick={onBackToRegion}
              className="flex items-center gap-1.5 text-xs font-semibold text-[#195584] hover:text-[#0b3558] transition"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Circle Scorecard (CI View)</span>
            </button>
          )}
          {currentUser?.allowedModules?.includes('log_installation') && (
            <Button variant="primary" size="md" icon={Plus} onClick={() => setShowAddModal(true)}>
              Log Meter Installation
            </Button>
          )}
        </div>
      )}

      {/* Station Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 sm:gap-5">
        <StatCard
          title="Today's Gang Run Rate"
          value={`${Math.min(100, todayTarget ? (todayInstalled / todayTarget) * 100 : 0).toFixed(1)}%`}
          badgeText="Daily"
          badgeType="daily"
          progress={Math.min(100, todayTarget ? (todayInstalled / todayTarget) * 100 : 0)}
          progressLabel="Achievement"
        />

        <StatCard
          title="Station Month Plan"
          value={k018?.achievement_percent != null ? `${Number(k018.achievement_percent).toFixed(1)}%` : '-'}
          badgeText="Month"
          badgeType="fy"
          progress={Number(k018?.achievement_percent || 0)}
          progressLabel="Achievement"
        />

        <StatCard
          title="Field Gangs On Duty"
          value={gangs.length}
          badgeText="Active"
          badgeType="success"
          footerText={`${gangs.reduce((a, g) => a + Number(g.team_size || 0), 0)} active technicians`}
        />

        <StatCard
          title="Station Bottlenecks"
          value={redItems.length}
          badgeText={redItems.length > 0 ? `${redItems.length} Red Items` : 'All Cleared'}
          badgeType={redItems.length > 0 ? 'error' : 'success'}
          footerText="Active bottlenecks"
        />
      </div>

      {/* Deployment Gangs */}
      <div id="gangs-section" className="bg-white rounded-xl shadow-xs border border-slate-200 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="min-w-0">
            <h3 className="font-bold text-sm text-[#0d2a44]">Deployment Gangs Real-Time Telemetry</h3>
            <p className="text-xs text-slate-500">Live meters/hour speed &amp; cellular latch rate</p>
          </div>
          <span className="text-[11px] font-bold text-slate-400">{gangs.length} Teams Active</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {gangs.map((gang) => (
            <div key={gang.id} className="min-w-0 border rounded-lg p-3 border-slate-200 bg-slate-50/60">
              <div className="flex items-center justify-between gap-2 mb-1 min-w-0">
                <span className="font-bold text-xs text-slate-900 truncate" title={gang.name}>{gang.name}</span>
                <StatusBadge status={gang.status} label={gang.status} />
              </div>
              <div className="text-[11px] text-slate-500 mb-2 truncate" title={gang.lead_name}>Lead: {gang.lead_name}</div>
              <div className="space-y-1 text-xs">
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Installed / Plan:</span>
                  <strong className="text-slate-800">{gang.installed} / {gang.today_target}</strong>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Speed:</span>
                  <strong className="text-slate-700 truncate">{gang.speed}</strong>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Red Items */}
      {redItems.length > 0 && (
        <div className="space-y-3">
          {redItems.map((item) => (
            <RedItemBanner
              key={item.id}
              title={item.title}
              owner={item.owner_label}
              deadline={`Age: ${item.age}`}
              actionText="Resolve"
              onAction={() => {
                api.resolveRedItem(item.id, 'Dispatched field team & resolved at station')
                  .then(() => loadStationData())
                  .catch((e) => alert(e.message));
              }}
            />
          ))}
        </div>
      )}

      {/* KPIs (K018 - K032) */}
      <KpiScorecardTable
        id="station-kpi-table"
        title="Division / Station KPI Scorecard"
        subtitle={`Station In-Charge: ${stationMeta?.in_charge || currentUser?.name} • Plan vs Achievement`}
        roleLabel={`DI (${stationMeta?.in_charge_code || currentUser?.employeeCode || '109103'})`}
        kpis={stationKpis}
        employeeName={stationMeta?.in_charge || currentUser?.name}
        employeeCode={stationMeta?.in_charge_code || currentUser?.employeeCode}
        loading={loadingKpis}
        canUpdate={canUpdateKpi}
        onRecordAchievement={handleRecordAchievement}
      />

      {/* Work Orders Table */}
      <div id="work-orders" className="bg-white rounded-xl shadow-xs border border-slate-200 overflow-hidden">
        <div className="p-5 sm:p-6 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0">
            <h3 className="text-base font-bold text-[#0d2a44]">Consumer Smart Meter Work Orders</h3>
            <p className="text-xs text-slate-500">Live installation records</p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full sm:w-auto">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search consumer, meter, installer..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full sm:w-auto text-xs pl-8 pr-3 py-1.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-1 focus:ring-[#f26522]"
              />
            </div>

            <div className="flex items-center bg-slate-100 rounded-lg p-0.5 text-xs">
              <button
                onClick={() => setFilterStatus('all')}
                className={`px-2.5 py-1 rounded font-medium ${filterStatus === 'all' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600'}`}
              >
                All ({workOrders.length})
              </button>
              <button
                onClick={() => setFilterStatus('completed')}
                className={`px-2.5 py-1 rounded font-medium ${filterStatus === 'completed' ? 'bg-white text-emerald-700 shadow-xs' : 'text-slate-600'}`}
              >
                Completed
              </button>
              <button
                onClick={() => setFilterStatus('pending')}
                className={`px-2.5 py-1 rounded font-medium ${filterStatus === 'pending' ? 'bg-white text-amber-700 shadow-xs' : 'text-slate-600'}`}
              >
                Exceptions
              </button>
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <DataTable
            value={filteredOrders}
            dataKey="id"
            label="work orders"
            tableClassName="min-w-[700px]"
            rowClassName={() => 'hover:bg-slate-50/70 transition'}
          >
            <Column
              field="order_code"
              header="Order ID & Consumer"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (
                <>
                  <span className="font-bold text-slate-900 block">{wo.order_code}</span>
                  <span className="text-[11px] text-slate-500 font-medium">{wo.consumer_name}</span>
                  <span className="text-[10px] text-slate-400 block">{wo.consumer_id}</span>
                </>
              )}
            />
            <Column
              field="address"
              header="Address & Category"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4 max-w-xs"
              body={(wo) => (
                <>
                  <div className="truncate text-slate-800">{wo.address}</div>
                  <span className="inline-block bg-slate-100 text-slate-600 text-[10px] px-1.5 py-0.5 rounded mt-0.5">
                    {wo.category}
                  </span>
                </>
              )}
            />
            <Column
              field="old_meter_no"
              header="Legacy Meter"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (
                <>
                  <div className="font-semibold text-slate-800">{wo.old_meter_no}</div>
                  <div className="text-[11px] text-slate-500">{wo.old_reading}</div>
                </>
              )}
            />
            <Column
              field="new_meter_no"
              header="New Smart Meter"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (
                <>
                  <div className="font-bold text-[#0d2a44]">{wo.new_meter_no}</div>
                  <div className="text-[11px] text-slate-400">Start: {wo.new_reading}</div>
                </>
              )}
            />
            <Column
              field="feeder"
              header="Feeder / DTR"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (
                <>
                  <div className="text-slate-800 font-medium">{wo.feeder}</div>
                  <div className="text-[11px] text-slate-400">{wo.dtr}</div>
                </>
              )}
            />
            <Column
              field="installer"
              header="Installer Gang"
              sortable
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (
                <>
                  <div className="font-medium text-slate-800">{wo.installer}</div>
                  <div className="text-[10px] text-slate-400">{wo.installation_time}</div>
                </>
              )}
            />
            <Column
              header="Cellular Telemetry"
              sortable
              sortField="latched"
              sortFunction={(e) => naturalSort({ data: e.data, field: (wo) => (wo.latched ? 0 : 1), order: e.order })}
              headerClassName="py-3 px-4"
              bodyClassName="py-3 px-4"
              body={(wo) => (wo.latched ? (
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded">
                  <Wifi className="w-3 h-3 text-emerald-600" />
                  Latched ({String(wo.signal_strength).split(' ')[0]})
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-rose-700 bg-rose-50 px-2 py-0.5 rounded">
                  <AlertTriangle className="w-3 h-3 text-rose-600" />
                  {wo.status}
                </span>
              ))}
            />
            <Column
              header="Inspection"
              alignHeader="right"
              headerClassName="py-3 px-4 text-right"
              bodyClassName="py-3 px-4 text-right"
              body={(wo) => (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setSelectedOrder(wo)}
                  className="text-[#195584] hover:text-[#f26522] underline"
                >
                  Inspect &rarr;
                </Button>
              )}
            />
          </DataTable>
        </div>
      </div>

      {/* LOG NEW METER INSTALLATION MODAL */}
      <Modal
        isOpen={showAddModal}
        onClose={() => !isLatchingTesting && setShowAddModal(false)}
        title="Log Smart Meter Installation"
        icon={Barcode}
      >
        {isLatchingTesting ? (
          <div className="py-8 text-center space-y-5">
            <div className="w-16 h-16 rounded-full bg-orange-50 border-2 border-orange-200 text-[#f26522] flex items-center justify-center mx-auto">
              <Radio className="w-8 h-8 animate-pulse" />
            </div>
            <div>
              <h4 className="font-bold text-sm text-[#0d2a44]">Saving Work Order &amp; Updating MI Achievement</h4>
            </div>
            <div className="max-w-xs mx-auto space-y-2 text-xs text-left">
              <div className={`flex items-center gap-2 p-2 rounded ${latchingStep >= 1 ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-50 text-slate-400'}`}>
                <CheckCircle2 className="w-4 h-4" />
                <span>Step 1: Cellular Tower Latch (-74 dBm)</span>
              </div>
              <div className={`flex items-center gap-2 p-2 rounded ${latchingStep >= 2 ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-50 text-slate-400'}`}>
                <CheckCircle2 className="w-4 h-4" />
                <span>Step 2: Persisting WorkOrder + KPI Achievement</span>
              </div>
            </div>
          </div>
        ) : (
          <form onSubmit={handleStartLatchingTest} className="space-y-3.5 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <FormField label="Consumer CA Number" value={formData.consumerId} onChange={(e) => setFormData({...formData, consumerId: e.target.value})} required />
              <FormField label="Consumer Name" placeholder="e.g. Suresh Oberoi" value={formData.consumerName} onChange={(e) => setFormData({...formData, consumerName: e.target.value})} required />
            </div>
            <FormField label="Address" placeholder="e.g. House 41, Sector 15" value={formData.address} onChange={(e) => setFormData({...formData, address: e.target.value})} required />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <FormField label="Old Meter No" placeholder="e.g. OLD-77123" value={formData.oldMeterNo} onChange={(e) => setFormData({...formData, oldMeterNo: e.target.value})} required />
              <FormField label="New Smart Meter Barcode" placeholder="e.g. SM-2026-99419" value={formData.newMeterNo} onChange={(e) => setFormData({...formData, newMeterNo: e.target.value})} required />
            </div>
            <div className="flex justify-end gap-2 pt-3 border-t border-slate-200">
              <Button variant="secondary" size="sm" onClick={() => setShowAddModal(false)}>Cancel</Button>
              <Button variant="primary" size="sm" type="submit">Save Installation</Button>
            </div>
          </form>
        )}
      </Modal>

      {/* AMR TELEMETRY MODAL */}
      <Modal
        isOpen={Boolean(selectedOrder)}
        onClose={() => setSelectedOrder(null)}
        title={`AMR Telemetry: ${selectedOrder?.order_code}`}
        icon={Gauge}
        maxWidth="max-w-md"
        footer={<Button variant="navy" size="sm" onClick={() => setSelectedOrder(null)}>Close</Button>}
      >
        {selectedOrder && (
          <div className="space-y-3 text-xs">
            <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 space-y-1 [overflow-wrap:anywhere]">
              <div><strong>Consumer:</strong> {selectedOrder.consumer_name} ({selectedOrder.consumer_id})</div>
              <div><strong>Address:</strong> {selectedOrder.address}</div>
              <div><strong>Category:</strong> {selectedOrder.category}</div>
            </div>
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="p-2.5 rounded bg-sky-50 border border-sky-100">
                <span className="text-[10px] text-sky-700 block font-semibold">Voltage</span>
                <strong className="text-sm text-[#0d2a44]">{selectedOrder.voltage}</strong>
              </div>
              <div className="p-2.5 rounded bg-sky-50 border border-sky-100">
                <span className="text-[10px] text-sky-700 block font-semibold">Current</span>
                <strong className="text-sm text-[#0d2a44]">{selectedOrder.current}</strong>
              </div>
              <div className="p-2.5 rounded bg-sky-50 border border-sky-100">
                <span className="text-[10px] text-sky-700 block font-semibold">Power Factor</span>
                <strong className="text-sm text-[#0d2a44]">{selectedOrder.power_factor}</strong>
              </div>
            </div>
          </div>
        )}
      </Modal>

    </div>
  );
}
