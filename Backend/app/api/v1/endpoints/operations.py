from datetime import date
from decimal import Decimal
import random
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.models.entities import (
    CircleMaster, Site, StationGang, WorkOrder, RedItem, MonthlyFYProgress,
    Employee, KPITarget, KPI, KPIAchievement
)
from app.services.access_control import require, Principal
from app.management.kpi.service import KPIManagementService

router = APIRouter(prefix='/operations', tags=['Operations Telemetry'])


class WorkOrderCreate(BaseModel):
    consumer_id: str
    consumer_name: str
    address: str
    category: str = 'Domestic (1-Phase)'
    old_meter_no: str
    old_reading: str = '0.0 kWh'
    new_meter_no: str
    installer: str
    feeder: str = '11kV Feeder 9A'
    dtr: str = 'DTR-104 (250 kVA)'
    site_id: str | None = None


class RedItemResolveRequest(BaseModel):
    action_note: str


@router.get('/overview')
async def get_operations_overview(
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:read', 'KPI'))
):
    svc = KPIManagementService(db)
    inc_sub = any(s.include_subordinates for s in p.scopes)
    accessible_emps = await svc.accessible_employee_ids(p.employee, inc_sub)
    accessible_ids = {e.id for e in accessible_emps}
    emp_by_id = {e.id: e for e in accessible_emps}

    # FY Monthly Progress (for CPM / executive view)
    fy_rows = list((await db.scalars(select(MonthlyFYProgress).order_by(MonthlyFYProgress.month_order.asc()))).all())

    # Circles (CPM sees all; CI sees circles led by accessible employees)
    circle_q = select(CircleMaster).where(CircleMaster.is_active == True)
    if p.employee.hierarchy_level > 0:
        circle_q = circle_q.where(CircleMaster.lead_employee_id.in_(accessible_ids))
    circles = list((await db.scalars(circle_q.order_by(CircleMaster.code.asc()))).all())

    # Sites / Stations
    sites = list((await db.scalars(select(Site).where(Site.is_active == True).order_by(Site.code.asc()))).all())

    # Gangs
    gangs = list((await db.scalars(select(StationGang).order_by(StationGang.code.asc()))).all())

    # Work Orders (scoped by accessible employees or site)
    wo_q = select(WorkOrder)
    if p.employee.hierarchy_level > 0:
        wo_q = wo_q.where(WorkOrder.employee_id.in_(accessible_ids))
    work_orders = list((await db.scalars(wo_q.order_by(WorkOrder.created_at.desc()))).all())

    # Red Items
    circle_ids = {c.id for c in circles}
    red_q = select(RedItem).where(RedItem.resolved == False)
    if p.employee.hierarchy_level > 0:
        red_q = red_q.where((RedItem.owner_employee_id.in_(accessible_ids)) | (RedItem.circle_id.in_(circle_ids)))
    red_items = list((await db.scalars(red_q.order_by(RedItem.code.asc()))).all())

    # Look up lead names for circles
    all_leads = list((await db.scalars(select(Employee).where(Employee.is_active == True))).all())
    lead_map = {e.id: e for e in all_leads}

    return {
        'fy_progress': [
            {
                'month': r.month_name,
                'fy_label': r.fy_label,
                'target_k': r.target_k,
                'actual_k': r.actual_k,
            }
            for r in fy_rows
        ],
        'circles': [
            {
                'id': c.id,
                'code': c.code,
                'name': c.name,
                'lead_employee_id': c.lead_employee_id,
                'lead_name': lead_map[c.lead_employee_id].full_name if c.lead_employee_id in lead_map else 'Assigned CI',
                'lead_code': lead_map[c.lead_employee_id].employee_code if c.lead_employee_id in lead_map else '',
                'target_daily': c.target_daily,
                'actual_daily': c.actual_daily,
                'target_mtd': c.target_mtd,
                'actual_mtd': c.actual_mtd,
                'run_rate_percent': float(c.run_rate_percent),
                'latched_percent': float(c.latched_percent),
                'old_meters_returned': c.old_meters_returned,
                'stations_count': c.stations_count,
                'active_installers': c.active_installers,
                'status': c.status,
                'red_items_count': sum(1 for r in red_items if r.circle_id == c.id),
            }
            for c in circles
        ],
        'stations': [
            {
                'id': s.id,
                'code': s.code,
                'name': s.name,
                'in_charge': next((e.full_name for e in all_leads if e.site_id == s.id), 'Dhan Singh Rajput'),
                'in_charge_code': next((e.employee_code for e in all_leads if e.site_id == s.id), '109103'),
            }
            for s in sites
        ],
        'gangs': [
            {
                'id': g.id,
                'code': g.code,
                'name': g.name,
                'site_id': g.site_id,
                'lead_name': g.lead_name,
                'team_size': g.team_size,
                'today_target': g.today_target,
                'installed': g.installed,
                'latched': g.latched,
                'speed': g.speed,
                'status': g.status,
            }
            for g in gangs
        ],
        'work_orders': [
            {
                'id': w.id,
                'order_code': w.order_code,
                'site_id': w.site_id,
                'consumer_id': w.consumer_id,
                'consumer_name': w.consumer_name,
                'address': w.address,
                'category': w.category,
                'old_meter_no': w.old_meter_no,
                'old_reading': w.old_reading,
                'new_meter_no': w.new_meter_no,
                'new_reading': w.new_reading,
                'installer': w.installer,
                'feeder': w.feeder,
                'dtr': w.dtr,
                'latched': w.latched,
                'signal_strength': w.signal_strength,
                'installation_time': w.installation_time,
                'status': w.status,
                'voltage': w.voltage,
                'current': w.current,
                'power_factor': w.power_factor,
                'last_ping': w.last_ping,
            }
            for w in work_orders
        ],
        'red_items': [
            {
                'id': r.id,
                'code': r.code,
                'circle_id': r.circle_id,
                'site_id': r.site_id,
                'owner_employee_id': r.owner_employee_id,
                'owner_label': r.owner_label,
                'title': r.title,
                'age': r.age,
                'status': r.status,
                'action_note': r.action_note,
                'severity': r.severity,
                'resolved': r.resolved,
            }
            for r in red_items
        ],
    }


@router.post('/work-orders')
async def create_work_order(
    body: WorkOrderCreate,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:update', 'KPI'))
):
    site_id = body.site_id or p.employee.site_id
    if not site_id:
        first_site = await db.scalar(select(Site).where(Site.is_active == True))
        if not first_site:
            raise HTTPException(400, 'No active site found')
        site_id = first_site.id

    order_code = f'WO-{random.randint(1000, 9999)}'
    wo = WorkOrder(
        order_code=order_code,
        site_id=site_id,
        employee_id=p.employee.id,
        consumer_id=body.consumer_id,
        consumer_name=body.consumer_name,
        address=body.address,
        category=body.category,
        old_meter_no=body.old_meter_no,
        old_reading=body.old_reading,
        new_meter_no=body.new_meter_no,
        new_reading='0.0 kWh',
        installer=body.installer,
        feeder=body.feeder,
        dtr=body.dtr,
        latched=True,
        signal_strength='Strong (-74 dBm)',
        installation_time='Just Now',
        status='Completed & Latched',
        voltage='239.1 V',
        current='11.4 A',
        power_factor='0.97',
        last_ping='Just Now',
    )
    db.add(wo)

    # Also log +1 achievement against the employee's latest MI KPI (GEN_001 family)
    mi_target = await db.scalar(
        select(KPITarget)
        .join(KPI, KPI.id == KPITarget.kpi_id)
        .where(KPITarget.employee_id == p.employee.id, KPI.code.in_(['GEN_001', 'GEN_001.1', 'GEN_001.2', 'GEN_001.3']))
        .order_by(KPITarget.period_start.desc())
        .limit(1)
    )
    if mi_target:
        db.add(KPIAchievement(
            target_id=mi_target.id,
            achievement_date=date.today(),
            actual_value=Decimal('1'),
            source='STATION_LOG',
            remarks=f'Smart Meter {body.new_meter_no} installed for {body.consumer_name}',
        ))

    await db.commit()
    await db.refresh(wo)
    return {
        'id': wo.id,
        'order_code': wo.order_code,
        'consumer_id': wo.consumer_id,
        'consumer_name': wo.consumer_name,
        'address': wo.address,
        'category': wo.category,
        'old_meter_no': wo.old_meter_no,
        'old_reading': wo.old_reading,
        'new_meter_no': wo.new_meter_no,
        'new_reading': wo.new_reading,
        'installer': wo.installer,
        'feeder': wo.feeder,
        'dtr': wo.dtr,
        'latched': wo.latched,
        'signal_strength': wo.signal_strength,
        'installation_time': wo.installation_time,
        'status': wo.status,
        'voltage': wo.voltage,
        'current': wo.current,
        'power_factor': wo.power_factor,
        'last_ping': wo.last_ping,
    }


@router.patch('/red-items/{red_item_id}/resolve')
async def resolve_red_item(
    red_item_id: str,
    body: RedItemResolveRequest,
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('kpi:update', 'KPI'))
):
    item = await db.get(RedItem, red_item_id)
    if not item:
        raise HTTPException(404, 'Red item not found')
    item.resolved = True
    item.status = 'Resolved'
    item.action_note = body.action_note
    await db.commit()
    return {'id': item.id, 'status': item.status, 'resolved': item.resolved}

