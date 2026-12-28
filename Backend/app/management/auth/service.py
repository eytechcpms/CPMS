import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from app.repositories.users import UserRepository
from app.core.security import verify_password, create_access_token, new_refresh_token
from app.core.config import settings
from app.services.access_control import effective_roles
from app.services.user_access import load_overrides, apply_permissions, menu_changes
from app.models.entities import (
    Employee, EmployeeRole, Role, Designation, DesignationModule, RoleModule, ModuleMaster,
    RolePermission, Permission, KPITarget, KPI, KPIAchievement, RefreshToken
)


def _split(csv: str | None) -> list[str]:
    return [v.strip() for v in (csv or '').split(',') if v.strip()]


def _module_dict(m: ModuleMaster) -> dict:
    return {
        'code': m.code, 'name': m.name, 'category': m.category, 'view_code': m.view_code,
        'anchor': m.anchor, 'action_type': m.action_type, 'icon': m.icon,
        'badge_text': m.badge_text, 'badge_color': m.badge_color, 'sort_order': m.sort_order,
    }


HIDE_MODULES = {
    'hide_plan': ('dk_month_plan', 'dk_next_week', 'dk_year', 'dk_plan_setting'),   # Plan and Target
    'hide_performance': ('dk_mine', 'dk_mycard', 'dk_profile', 'dk_kpi_tree', 'dk_scoreboard', 'dk_briefing', 'my_plan'),   # My Performance
    'hide_team': ('dk_overview', 'dk_scorecards', 'dk_league', 'dk_hierarchy', 'dk_team', 'team_kpi_access', 'team_tree'),   # My Team Performance
    'hide_checkin': ('check_in',),
    'hide_command': ('dk_centre',),
    'hide_approvals': ('approvals',),
    'hide_setup': ('employee_master', 'location_master', 'kpi_library', 'data_apis', 'kpi_access', 'install_data', 'kpi_call',
                   'week_calendar', 'month_calendar', 'league_settings', 'role_master', 'role_assignment', 'module_access', 'page_data'),
    'hide_engagement': ('dk_quests', 'dk_wall', 'dk_recognition', 'dk_points', 'dk_practices'),
    'hide_monthend': ('dk_close', 'dk_figures', 'dk_money', 'dk_scoring'),   # the Month end place
}

async def build_user_profile_from_db(db: AsyncSession, user: Employee, acc=None) -> dict:
    """Build the user profile from DB.

    Designation (CPM, CI, DI, ...) drives dashboards, views and hierarchy level.
    Roles (ADMIN, FUNCTIONAL_ADMIN, LEADERSHIP, APPROVER, MANAGER, USER) drive permissions and admin modules.
    """
    designation = (
        await db.scalar(select(Designation).where(Designation.code == user.designation_code))
        if user.designation_code else None
    )
    roles = effective_roles(list((await db.scalars(
        select(Role)
        .join(EmployeeRole, EmployeeRole.role_id == Role.id)
        .where(EmployeeRole.employee_id == user.id, Role.is_active == True)
        .order_by(Role.rank.asc())
    )).all()))
    role_ids = [r.id for r in roles]
    primary_role = roles[0] if roles else None

    sub_codes = list(
        (await db.scalars(
            select(Employee.employee_code)
            .where(Employee.manager_id == user.id, Employee.is_active == True)
            .order_by(Employee.employee_code.asc())
        )).all()
    )

    # Modules: designation dashboards + role-granted (admin) modules
    # KPI dashboards only for people who can see at least one KPI (own, shared, or their team's) per the KPI Access Master.
    from app.services.kpi_access import KpiAccess, FULL_ROLES
    acc = acc or await KpiAccess(db).load()
    sees_kpis = bool({r.code for r in roles} & FULL_ROLES) or bool(acc.kpis_for(user)) \
        or any(acc.kpis_for(acc.emps[i]) for i in acc.team_of(user) if i in acc.emps)
    # The menu is exactly what Module Access Master ticks (View) for the person's roles. Designation defaults
    # (designation_module, designation.allowed_views) no longer add pages: they cannot be unticked there, so they
    # showed pages an administrator had switched off.
    mod_rows: list[ModuleMaster] = []
    if role_ids:
        mod_rows += list((await db.scalars(
            select(ModuleMaster)
            .join(RoleModule, RoleModule.module_id == ModuleMaster.id)
            .where(RoleModule.role_id.in_(role_ids), RoleModule.can_view == True, ModuleMaster.is_active == True)
        )).all())
    modules_list, seen = [], set()
    for m in sorted(mod_rows, key=lambda x: x.sort_order):
        # Admin / leadership see team pages without direct reports (they act on any team, e.g. Team targets).
        if m.code in seen or (m.requires_direct_reports and not sub_codes and not ({r.code for r in roles} & FULL_ROLES)):
            continue
        seen.add(m.code)
        modules_list.append(_module_dict(m))

    # Personal exceptions set in Module Access Master (Effective Access by User): View granted / denied to this person.
    overrides = [] if any(r.code == 'ADMIN' for r in roles) else await load_overrides(db, user.id)
    add_mods, drop_mods = menu_changes(overrides)
    if drop_mods:
        modules_list = [m for m in modules_list if m['code'] not in drop_mods]
        seen -= drop_mods
    extra = add_mods - seen
    if extra:
        for m in (await db.scalars(select(ModuleMaster).where(ModuleMaster.code.in_(extra), ModuleMaster.is_active == True))).all():
            modules_list.append(_module_dict(m))
        order = {c: i for i, c in enumerate(
            await db.scalars(select(ModuleMaster.code).order_by(ModuleMaster.sort_order)))}
        modules_list.sort(key=lambda m: order.get(m['code'], 9999))

    # "Hide" modules (Setup > Module Access Master, category HIDE FOR ROLE): a role that is given one of them does not
    # see the pages it names, whatever its other roles give. They are never menu entries themselves.
    hidden = {v for m in modules_list for v in HIDE_MODULES.get(m['code'], ())}
    if any(r.code == 'ADMIN' for r in roles):
        hidden -= {'module_access', 'role_master', 'role_assignment'}  # an Admin can hide pages, but never lock themselves out of these
    modules_list = [m for m in modules_list if m['code'] not in HIDE_MODULES and m['view_code'] not in hidden]
    allowed_views = []
    for m in modules_list:
        if m['view_code'] and m['view_code'] not in allowed_views:
            allowed_views.append(m['view_code'])
    default_view = (designation.default_view if designation and designation.default_view else None) \
        or (allowed_views[0] if allowed_views else 'station')
    if allowed_views and default_view not in allowed_views:
        default_view = allowed_views[0]

    perms = []
    if role_ids:
        perms = sorted(set(
            (await db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id.in_(role_ids))
            )).all()
        ))
        perms = sorted(apply_permissions(perms, overrides))

    etype = designation.code if designation else (primary_role.code if primary_role else 'USER')
    h_level = user.hierarchy_level if user.hierarchy_level is not None else (designation.hierarchy_level if designation else 0)
    role_code = primary_role.code if primary_role else 'USER'
    role_title = designation.title if designation else (primary_role.name if primary_role else etype)
    badge_color = designation.badge_color if designation else 'bg-slate-700'

    # 5. KPI & Target Summary from kpi_target + kpi_master + kpi_achievement. Read WITH (NOLOCK): a KPI
    # recalculation (after a plan / stock upload) can hold these tables for minutes, and sign-in must not wait on it.
    ach_sub = (
        select(
            KPIAchievement.target_id,
            func.coalesce(func.sum(KPIAchievement.actual_value), 0).label('actual_total'),
        )
        .with_hint(KPIAchievement, 'WITH (NOLOCK)', 'mssql')
        .where(KPIAchievement.target_id.in_(select(KPITarget.id).where(KPITarget.employee_id == user.id)
                                            .with_hint(KPITarget, 'WITH (NOLOCK)', 'mssql')))
        .group_by(KPIAchievement.target_id)
        .subquery()
    )
    kpi_rows_all = (
        await db.execute(
            select(KPI.code, KPITarget.target_value, func.coalesce(ach_sub.c.actual_total, 0), KPITarget.period_start)
            .join(KPITarget, KPITarget.kpi_id == KPI.id)
            .outerjoin(ach_sub, ach_sub.c.target_id == KPITarget.id)
            .where(KPITarget.employee_id == user.id, KPI.in_scorecard == True, KPI.is_active == True)
            .with_hint(KPITarget, 'WITH (NOLOCK)', 'mssql')
            .order_by(KPI.code.asc(), KPITarget.period_start.asc())
        )
    ).all()
    # Latest period per KPI
    kpi_rows = list({row[0]: row for row in kpi_rows_all}.values())

    mi_row = next((row for row in kpi_rows if row[0].startswith('GEN_001')), kpi_rows[0] if kpi_rows else None)
    total_target_meters = float(Decimal(mi_row[1])) if mi_row and mi_row[1] is not None else 0
    total_installed_meters = float(Decimal(mi_row[2])) if mi_row else 0
    if mi_row and mi_row[0] == 'GEN_001':   # the installed count (every WFM row), as every page shows it
        from app.services.installed import installed_of
        total_installed_meters = (await installed_of(db, [user.id])).get((user.id, mi_row[3]), total_installed_meters)
    completion_pct = round((total_installed_meters / total_target_meters * 100), 1) if total_target_meters else 0.0

    return {
        'id': user.id,
        'employee_code': user.employee_code or '',
        'username': user.username,
        'full_name': user.full_name,
        'email': user.email,
        'employee_type': etype,
        'designation_code': designation.code if designation else None,
        'designation_name': designation.name if designation else None,
        'hierarchy_level': h_level,
        'role_code': role_code,
        'roles': [{'code': r.code, 'name': r.name} for r in roles],
        'role_title': role_title,
        'badge_color': badge_color,
        'default_view': default_view,
        'allowed_views': allowed_views,
        'allowed_modules': [m['code'] for m in modules_list],
        'modules': modules_list,
        'permissions': perms,
        'direct_reports': sub_codes,
        'reporting_manager_id': user.reporting_manager_id,
        'reporting_manager_name': user.reporting_manager_name,
        'function_name': user.function_name,
        'department': user.department,
        'section': user.section,
        'target_summary': {
            'primary_kpi_code': mi_row[0] if mi_row else None,
            'total_target_meters': int(total_target_meters) if total_target_meters == int(total_target_meters) else total_target_meters,
            'total_installed_meters': int(total_installed_meters) if total_installed_meters == int(total_installed_meters) else total_installed_meters,
            'completion_percent': completion_pct,
            'kpi_count': len(kpi_rows),
            'kpi_codes': [row[0] for row in kpi_rows],
            'scope': user.section or 'Rajasthan Rollout',
        },
    }


class AuthManagementService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = UserRepository(db)

    async def login(self, username: str, password: str):
        user = await self.repo.by_username(username)
        if not user or not user.is_active or not verify_password(password, user.password_hash):
            raise HTTPException(401, 'Invalid credentials')

        return await self._issue(user, with_profile=True)

    async def _issue(self, user: Employee, with_profile: bool, old: RefreshToken | None = None) -> dict:
        """A new access token (settings.access_token_expire_minutes) and a new one-use refresh token; the old
        refresh token, if any, is revoked (rotation: a stolen refresh token stops working once the real one is used)."""
        profile = await build_user_profile_from_db(self.db, user)
        token = create_access_token(
            user.id,
            {'username': user.username, 'employee_type': profile['employee_type'], 'role_code': profile['role_code']}
        )
        now = datetime.now(timezone.utc)
        raw, digest = new_refresh_token()
        if old is not None:
            old.revoked = True
        await self.db.execute(delete(RefreshToken).where(RefreshToken.employee_id == user.id,
                                                         RefreshToken.expires_at < now))
        self.db.add(RefreshToken(employee_id=user.id, token_hash=digest, revoked=False,
                                 expires_at=now + timedelta(hours=settings.refresh_token_expire_hours)))
        await self.db.commit()
        return {
            'access_token': token,
            'token_type': 'bearer',
            'expires_in': settings.access_token_expire_minutes * 60,
            'refresh_token': raw,
            'user': profile if with_profile else None,
        }

    async def refresh(self, raw: str) -> dict:
        digest = hashlib.sha256((raw or '').encode()).hexdigest()
        rt = await self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))
        now = datetime.now(timezone.utc)
        exp = rt.expires_at if rt else None
        if exp is not None and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if not rt or rt.revoked or exp <= now:
            raise HTTPException(401, 'Session expired. Please sign in again.')
        user = await self.repo.by_id(rt.employee_id)
        if not user or not user.is_active:
            raise HTTPException(401, 'Inactive or missing user')
        return await self._issue(user, with_profile=False, old=rt)

    async def logout(self, raw: str) -> dict:
        digest = hashlib.sha256((raw or '').encode()).hexdigest()
        rt = await self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))
        if rt:
            rt.revoked = True
            await self.db.commit()
        return {'ok': True}

    async def get_current_user_profile(self, user_id: str):
        user = await self.repo.by_id(user_id)
        if not user or not user.is_active:
            raise HTTPException(404, 'User not found or inactive')
        return await build_user_profile_from_db(self.db, user)

    async def get_directory(self, limit: int = 50, offset: int = 0, q: str | None = None):
        stmt = select(Employee).where(Employee.is_active == True)
        if q and q.strip():
            like = f'%{q.strip()}%'
            stmt = stmt.where((Employee.full_name.like(like)) | (Employee.employee_code.like(like)) | (Employee.username.like(like)))
        employees = list(
            (await self.db.scalars(
                stmt.order_by(Employee.hierarchy_level.asc(), Employee.employee_code.asc()).offset(offset).limit(limit)
            )).all()
        )
        out = []
        from app.services.kpi_access import KpiAccess
        acc = await KpiAccess(self.db).load()
        for emp in employees:
            prof = await build_user_profile_from_db(self.db, emp, acc)
            out.append({
                'id': prof['id'],
                'employee_code': prof['employee_code'],
                'username': prof['username'],
                'full_name': prof['full_name'],
                'email': prof['email'],
                'employee_type': prof['employee_type'],
                'hierarchy_level': prof['hierarchy_level'],
                'role_code': prof['role_code'],
                'role_title': prof['role_title'],
                'badge_color': prof['badge_color'],
                'default_view': prof['default_view'],
                'allowed_views': prof['allowed_views'],
                'section': prof['section'],
                'reporting_manager_id': prof['reporting_manager_id'],
                'reporting_manager_name': prof['reporting_manager_name'],
                'direct_reports': prof['direct_reports'],
                'kpi_codes': prof['target_summary']['kpi_codes'],
                'kpi_count': prof['target_summary']['kpi_count'],
                'allowed_modules': prof['allowed_modules'],
                'modules': prof['modules'],
                'target_summary': prof['target_summary'],
            })
        return out



