from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import KPI, KPIDesignation, Designation, KPITarget, KPIAchievement, Polarity, Employee
from app.management.auth.service import build_user_profile_from_db
from app.services.scorecard import with_circle, achievement_pct


class KPIManagementService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_kpis_with_roles(self):
        kpis = list((await self.db.scalars(select(KPI).where(KPI.is_active == True).order_by(KPI.code.asc()))).all())
        links = (
            await self.db.execute(
                select(KPIDesignation.kpi_id, Designation.code)
                .join(Designation, Designation.id == KPIDesignation.designation_id)
            )
        ).all()
        role_map: dict[str, list[str]] = {}
        for kpi_id, d_code in links:
            role_map.setdefault(kpi_id, []).append(d_code)
        return [
            {
                'id': k.id,
                'code': k.code,
                'name': k.name,
                'description': k.description,
                'unit': k.unit,
                'frequency': k.frequency,
                'polarity': k.polarity,
                'module_code': k.module_code,
                'is_active': k.is_active,
                'formula': k.formula,
                'accountability': k.accountability,
                'scope': k.scope,
                'parent_code': k.parent_code,
                'horizontal_aggregation': k.horizontal_aggregation,
                'vertical_aggregation': k.vertical_aggregation,
                'polarity_type': k.polarity_type,
                'lower_limit': k.lower_limit,
                'upper_limit': k.upper_limit,
                'in_scorecard': k.in_scorecard,
                'designations': sorted(role_map.get(k.id, [])),
            }
            for k in kpis
        ]

    async def kpis_by_designation(self, designation_code: str):
        kpis = list(
            (await self.db.scalars(
                select(KPI)
                .join(KPIDesignation, KPIDesignation.kpi_id == KPI.id)
                .join(Designation, Designation.id == KPIDesignation.designation_id)
                .where(Designation.code == designation_code, KPI.is_active == True)
                .order_by(KPI.code.asc())
            )).all()
        )
        return kpis

    async def create_kpi(self, data: dict, designation_codes: list[str]):
        obj = KPI(**data)
        self.db.add(obj)
        await self.db.flush()
        if designation_codes:
            ids = (await self.db.scalars(select(Designation.id).where(Designation.code.in_(designation_codes)))).all()
            self.db.add_all([KPIDesignation(kpi_id=obj.id, designation_id=d) for d in ids])
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def create_target(self, data: dict):
        obj = KPITarget(**data)
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def record_achievement(self, data: dict):
        obj = KPIAchievement(**data)
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def dashboard(self, employee_id: str):
        ach_sub = (
            select(
                KPIAchievement.target_id,
                func.coalesce(func.sum(KPIAchievement.actual_value), 0).label('actual_total'),
            )
            .group_by(KPIAchievement.target_id)
            .subquery()
        )
        q = (
            select(KPITarget, KPI, func.coalesce(ach_sub.c.actual_total, 0))
            .join(KPI, KPI.id == KPITarget.kpi_id)
            .outerjoin(ach_sub, ach_sub.c.target_id == KPITarget.id)
            .where(KPITarget.employee_id == employee_id, KPI.in_scorecard == True, KPI.is_active == True)
            .order_by(KPI.code.asc(), KPITarget.period_start.asc())
        )
        rows = (await self.db.execute(q)).all()
        # One row per KPI: the latest period that has a target.
        latest = {}
        for row in rows:
            latest[row[1].code] = row
        emp = await self.db.get(Employee, employee_id)
        circle = emp.section if emp else None
        result = []
        from app.services.installed import KPI_MI, installed_of   # GEN_001 on the installed count (every WFM row)
        inst = await installed_of(self.db, [employee_id])
        for target, kpi, actual in latest.values():
            actual = Decimal(actual)
            if kpi.code == KPI_MI and (employee_id, target.period_start) in inst:
                actual = Decimal(str(inst[(employee_id, target.period_start)]))
            target_value = Decimal(target.target_value) if target.target_value is not None else None
            pct = achievement_pct(kpi, target_value, actual)
            result.append({
                'target_id': target.id,
                'kpi_id': kpi.id,
                'kpi_code': kpi.code,
                'kpi_name': with_circle(kpi.name, circle),
                'description': kpi.description,
                'unit': kpi.unit,
                'frequency': kpi.frequency,
                'target': target_value,
                'actual': actual,
                'achievement_percent': Decimal(str(round(pct, 2))) if pct is not None else None,
                'polarity': kpi.polarity,
                'period_start': target.period_start,
                'period_end': target.period_end,
            })
        return result

    async def accessible_employee_ids(self, root_employee: Employee, include_subordinates: bool) -> list[Employee]:
        all_emps = list(
            (await self.db.scalars(
                select(Employee)
                .where(Employee.is_active == True)
                .order_by(Employee.hierarchy_level.asc(), Employee.employee_code.asc())
            )).all()
        )
        if not include_subordinates:
            return [e for e in all_emps if e.id == root_employee.id]

        children_map: dict[str | None, list[Employee]] = {}
        for emp in all_emps:
            children_map.setdefault(emp.manager_id, []).append(emp)

        visited_ids: set[str] = set()
        ordered: list[Employee] = []
        queue = [root_employee]
        while queue:
            curr = queue.pop(0)
            if curr.id in visited_ids:
                continue
            visited_ids.add(curr.id)
            ordered.append(curr)
            for child in children_map.get(curr.id, []):
                if child.id not in visited_ids:
                    queue.append(child)
        return ordered

    async def hierarchy_dashboard(self, root_employee: Employee, include_subordinates: bool, roles=None, perms=None):
        from app.services.kpi_access import KpiAccess
        acc = await KpiAccess(self.db).load()
        if KpiAccess.is_full(roles, perms):
            emps = await self.accessible_employee_ids(root_employee, include_subordinates)
        else:
            # Team visibility follows the designation default or the manager's override (KPI Access Master).
            visible = set(acc.team_of(root_employee)) if include_subordinates else set()
            emps = [e for e in await self.accessible_employee_ids(root_employee, True) if e.id == root_employee.id or e.id in visible]
        nodes = []
        for emp in emps:
            prof = await build_user_profile_from_db(self.db, emp, acc)
            codes = acc.codes_for(emp)
            kpis = [k for k in await self.dashboard(emp.id) if k['kpi_code'] in codes]
            nodes.append({
                'id': emp.id,
                'employee_code': emp.employee_code,
                'username': emp.username,
                'full_name': emp.full_name,
                'employee_type': prof['employee_type'],
                'hierarchy_level': prof['hierarchy_level'],
                'role_code': prof['role_code'],
                'role_title': prof['role_title'],
                'badge_color': prof['badge_color'],
                'section': emp.section,
                'manager_id': emp.manager_id,
                'reporting_manager_id': emp.reporting_manager_id,
                'reporting_manager_name': emp.reporting_manager_name,
                'direct_reports': prof['direct_reports'],
                'allowed_views': prof['allowed_views'],
                'allowed_modules': prof['allowed_modules'],
                'modules': prof['modules'],
                'kpis': kpis,
            })
        return nodes
