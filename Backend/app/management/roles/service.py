from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import (
    Role, RolePermission, RoleScope, RoleModule, ModuleMaster, Permission, KPI, KPIDesignation,
    Designation, DesignationModule, EmployeeRole, Employee
)
from sqlalchemy import func
from app.management.auth.service import build_user_profile_from_db


def _mods(rows):
    return [{'code': m.code, 'name': m.name, 'category': m.category, 'view_code': m.view_code} for m in rows]


class RoleManagementService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_roles_full(self):
        roles = list((await self.db.scalars(select(Role).where(Role.is_active == True).order_by(Role.rank.asc()))).all())
        out = []
        for r in roles:
            mods = list((await self.db.scalars(
                select(ModuleMaster).join(RoleModule, RoleModule.module_id == ModuleMaster.id)
                .where(RoleModule.role_id == r.id, RoleModule.can_view == True)
                .order_by(ModuleMaster.sort_order.asc())
            )).all())
            perms = list((await self.db.scalars(
                select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == r.id)
            )).all())
            members = await self.db.scalar(
                select(func.count()).select_from(EmployeeRole)
                .join(Employee, Employee.id == EmployeeRole.employee_id)
                .where(EmployeeRole.role_id == r.id, Employee.is_active == True)
            )
            out.append({
                'id': r.id, 'code': r.code, 'name': r.name, 'description': r.description, 'rank': r.rank,
                'modules': _mods(mods), 'permissions': sorted(perms), 'member_count': int(members or 0),
            })
        return out

    async def list_designations_full(self):
        rows = list((await self.db.scalars(
            select(Designation).where(Designation.is_active == True).order_by(Designation.sort_order.asc())
        )).all())
        out = []
        for d in rows:
            mods = list((await self.db.scalars(
                select(ModuleMaster).join(DesignationModule, DesignationModule.module_id == ModuleMaster.id)
                .where(DesignationModule.designation_id == d.id).order_by(ModuleMaster.sort_order.asc())
            )).all())
            kpis = list((await self.db.scalars(
                select(KPI.code).join(KPIDesignation, KPIDesignation.kpi_id == KPI.id)
                .where(KPIDesignation.designation_id == d.id).order_by(KPI.code.asc())
            )).all())
            out.append({
                'id': d.id, 'code': d.code, 'name': d.name, 'title': d.title,
                'aliases': [a.strip() for a in (d.aliases or '').split(',') if a.strip()],
                'hierarchy_level': d.hierarchy_level, 'default_view': d.default_view,
                'allowed_views': [v.strip() for v in (d.allowed_views or '').split(',') if v.strip()],
                'default_role_code': d.default_role_code, 'badge_color': d.badge_color,
                'modules': _mods(mods), 'kpi_codes': kpis,
            })
        return out

    async def my_modules(self, employee):
        prof = await build_user_profile_from_db(self.db, employee)
        return {
            'role_code': prof['role_code'],
            'role_title': prof['role_title'],
            'employee_type': prof['employee_type'],
            'default_view': prof['default_view'],
            'allowed_views': prof['allowed_views'],
            'allowed_modules': prof['allowed_modules'],
            'modules': prof['modules'],
            'permissions': prof['permissions'],
        }

    async def create(self, data: dict):
        obj = Role(**data)
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def assign_permissions(self, role_id: str, permission_ids: list[str]):
        self.db.add_all([RolePermission(role_id=role_id, permission_id=x) for x in permission_ids])
        await self.db.commit()

    async def add_scope(self, role_id: str, data: dict):
        obj = RoleScope(role_id=role_id, **data)
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj
