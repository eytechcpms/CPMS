"""Effective KPI access.

KPIs a person can see = KPIs of their designation (kpi_designation, set by Admin)
                       + KPIs granted to them by a manager / admin
                       - KPIs revoked for them.
People whose KPI data a viewer can see = themselves + their team, where the team scope (NONE / DIRECT / SUBTREE)
comes from a per-person override (set by a manager / admin) or else the designation default.
Admin, Leadership and KPI-access administrators see every KPI.
"""
import re
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee, KPI, KPIDesignation, Designation, KPITarget
from app.models.kpi_access import KpiUserAccess, TeamViewGrant, DesignationTeamView

CIRCLE_COPY = re.compile(r'\.\d+$')

SCOPES = ('NONE', 'DIRECT', 'SUBTREE')
# Each level sees only the level directly below: EH -> CPM, CPM -> CI, CI -> DI, DI -> SDI.
DEFAULT_TEAM_VIEW = {'EH': 'DIRECT', 'CPM': 'DIRECT', 'CI': 'DIRECT', 'DI': 'DIRECT'}
FULL_ROLES = {'ADMIN', 'LEADERSHIP', 'TOP_MANAGEMENT'}


_MEMO: dict = {}  # key -> (time, answer); emptied by any write (see KpiAccess.invalidate)


async def memo(key, ttl: float, make):
    """Short-lived per-user answer cache for heavy read endpoints; `make` is an async callable."""
    hit = _MEMO.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    if len(_MEMO) > 2000:
        _MEMO.clear()
    val = await make()
    _MEMO[key] = (time.monotonic(), val)
    return val


class KpiAccess:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.loaded = False

    # The loaded tables (every employee, KPI, grant, team view) are the same for every request, and reading them is
    # ~200 ms, so one snapshot is shared for SNAPSHOT_TTL seconds. Any write request clears it (RequestContextMiddleware),
    # and a change made outside this process (a script, the upload worker) shows within SNAPSHOT_TTL.
    SNAPSHOT_TTL = 30
    _snap: dict | None = None
    _snap_at = 0.0

    @classmethod
    def invalidate(cls) -> None:
        cls._snap = None
        _MEMO.clear()

    async def load(self):
        if self.loaded:
            return self
        cls = type(self)
        if cls._snap is not None and time.monotonic() - cls._snap_at < cls.SNAPSHOT_TTL:
            self.__dict__.update(cls._snap)
            self.loaded = True
            return self
        started = time.monotonic()
        await self._load_fresh()
        cls._snap = {k: v for k, v in self.__dict__.items() if k not in ('db', 'loaded')}
        cls._snap_at = started
        return self

    async def _load_fresh(self):
        db = self.db
        self.emps: dict[str, Employee] = {e.id: e for e in (await db.scalars(select(Employee))).all()}
        self.children: dict[str | None, list[str]] = {}
        for e in self.emps.values():
            if e.is_active:
                self.children.setdefault(e.manager_id, []).append(e.id)
        self.kpis: dict[str, KPI] = {k.id: k for k in (await db.scalars(select(KPI))).all()}
        self.code_to_id = {k.code: k.id for k in self.kpis.values()}
        self.by_designation: dict[str, set[str]] = {}
        for kpi_id, code in (await db.execute(select(KPIDesignation.kpi_id, Designation.code)
                                              .join(Designation, Designation.id == KPIDesignation.designation_id))).all():
            self.by_designation.setdefault(code, set()).add(kpi_id)
        self.user_rows: dict[str, list[KpiUserAccess]] = {}
        for r in (await db.scalars(select(KpiUserAccess))).all():
            self.user_rows.setdefault(r.employee_id, []).append(r)
        self.team_grants = {g.employee_id: g for g in (await db.scalars(select(TeamViewGrant))).all()}
        self.team_defaults = {**DEFAULT_TEAM_VIEW,
                              **{d.designation_code: d.scope for d in (await db.scalars(select(DesignationTeamView))).all()}}
        # Which circle copy of a KPI (GEN_001.1 / .2 / .3) belongs to whom: the person it is targeted at or accountable for.
        self.copy_owner: dict[str, set[str]] = {}
        by_name = {(e.full_name or '').strip().lower(): e.id for e in self.emps.values()}
        for kpi_id, emp_id in (await db.execute(select(KPITarget.kpi_id, KPITarget.employee_id).distinct())).all():
            self.copy_owner.setdefault(kpi_id, set()).add(emp_id)
        for k in self.kpis.values():
            owner = by_name.get((k.accountability or '').strip().lower())
            if owner:
                self.copy_owner.setdefault(k.id, set()).add(owner)
        self.family = {k.id: re.sub(r'\.\d+$', '', k.code) for k in self.kpis.values()}
        self.loaded = True
        return self

    # ------------------------------------------------------------------ KPIs
    def designation_kpis(self, emp: Employee) -> set[str]:
        """KPIs of the person's designation; for circle copies only the person's own circle (when one is linked to them)."""
        ids = set(self.by_designation.get(emp.designation_code or '', set()))
        owned = {i for i, who in self.copy_owner.items() if emp.id in who and i in self.kpis and CIRCLE_COPY.search(self.kpis[i].code)}
        mine_families = {self.family[i] for i in owned}
        my_circles = {CIRCLE_COPY.search(self.kpis[i].code).group() for i in owned}

        def keep(i):
            m = CIRCLE_COPY.search(self.kpis[i].code) if i in self.kpis else None
            if not m or i in owned:
                return True
            if self.family.get(i) in mine_families:
                return False
            return not my_circles or m.group() in my_circles
        return {i for i in ids if keep(i)}

    def grants(self, emp: Employee) -> list[KpiUserAccess]:
        return [r for r in self.user_rows.get(emp.id, []) if r.mode == 'GRANT']

    def revokes(self, emp: Employee) -> list[KpiUserAccess]:
        return [r for r in self.user_rows.get(emp.id, []) if r.mode == 'REVOKE']

    def kpis_for(self, emp: Employee) -> set[str]:
        """KPI ids this person may see (as their own KPIs)."""
        ids = self.designation_kpis(emp) | {r.kpi_id for r in self.grants(emp)}
        # sub-KPIs (a parent_code is set) only feed their main KPI; people never see them
        subs = {i for i in ids if i in self.kpis and self.kpis[i].parent_code}
        return ids - {r.kpi_id for r in self.revokes(emp)} - subs

    def codes_for(self, emp: Employee) -> set[str]:
        return {self.kpis[i].code for i in self.kpis_for(emp) if i in self.kpis}

    @staticmethod
    def is_full(roles: set[str] | None, perms: set[str] | None) -> bool:
        # Managing KPI access (kpi_access:manage) does not by itself grant visibility of KPI data.
        return bool((roles or set()) & FULL_ROLES)

    # ------------------------------------------------------------------ team
    def team_scope(self, emp: Employee) -> tuple[str, str]:
        """(scope, source) where source is 'override' or 'designation'."""
        g = self.team_grants.get(emp.id)
        if g:
            return g.scope, 'override'
        return self.team_defaults.get(emp.designation_code or '', 'NONE'), 'designation'

    def subtree(self, emp_id: str) -> list[str]:
        out, stack = [], list(self.children.get(emp_id, []))
        seen = set()
        while stack:
            c = stack.pop(0)
            if c in seen:
                continue
            seen.add(c)
            out.append(c)
            stack.extend(self.children.get(c, []))
        return out

    def team_of(self, emp: Employee) -> list[str]:
        scope, _ = self.team_scope(emp)
        if scope == 'SUBTREE':
            return self.subtree(emp.id)
        if scope == 'DIRECT':
            return list(self.children.get(emp.id, []))
        return []

    def can_view_person(self, viewer: Employee, emp_id: str) -> bool:
        return emp_id == viewer.id or emp_id in self.team_of(viewer)

    def shared_with(self, emp: Employee) -> list[KpiUserAccess]:
        """Granted KPIs that are not part of the person's own designation set (shown with the grantor's data)."""
        own = self.designation_kpis(emp)
        return [g for g in self.grants(emp) if g.kpi_id not in own]


async def access(db: AsyncSession) -> KpiAccess:
    return await KpiAccess(db).load()
