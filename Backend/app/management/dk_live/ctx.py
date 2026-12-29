"""Who is asking and what they may see, for every DK builder.

Scope = the areas the person owns in install_area_owner (EH -> projects, CPM -> project, CI -> circle,
DI -> division, SDI -> sub-division). A person with no area but with installation read access (admin) sees every
project. Anyone else sees nothing (scope.basis == 'none'); builders then return an empty answer with a message.
"""
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee
from app.models.location import LocationMaster, ProjectMaster
from app.models.meter_installation import InstallAreaOwner, MeterInstallInstallerDay as D
from app.models.meter_sources import WfmDayArea as W  # every WFM row per day and area
from app.management.installations import today as T
from app.services.access_control import Principal

LEVEL_RANK = {'PROJECT': 1, 'CIRCLE': 2, 'DIVISION': 3, 'SUBDIVISION': 4}
LEVEL_WORD = {'PROJECT': 'Project', 'CIRCLE': 'Circle', 'DIVISION': 'Division', 'SUBDIVISION': 'Sub-division'}


def reads_all(p: Principal) -> bool:
    return bool({'install_data:read', 'install_data:manage', '*'} & set(p.permissions))


@dataclass
class Ctx:
    db: AsyncSession
    p: Principal
    emp: Employee
    basis: str                      # seat | all | none
    owned: list = field(default_factory=list)   # InstallAreaOwner rows of the person
    tenders: list = field(default_factory=list)  # projects (tender numbers) the person can see
    today: date = field(default_factory=date.today)
    under: set | None = None        # (tender, level, code, inner level, inner code) pairs, filled on first use

    @property
    def none(self) -> bool:
        return self.basis == 'none'

    def area_filter(self, table=D):
        """SQL condition limiting an installation table with tender/circle/division/subdivision columns."""
        if self.basis == 'all':
            return None
        if not self.owned:
            return table.tender_no == '__none__'
        col = {'CIRCLE': 'circle_code', 'DIVISION': 'division_code', 'SUBDIVISION': 'subdivision_code'}
        conds = []
        for a in self.owned:
            c = [table.tender_no == a.tender_no]
            if a.level in col and hasattr(table, col[a.level]):
                c.append(getattr(table, col[a.level]) == a.area_code)
            conds.append(and_(*c))
        return or_(*conds)

    @property
    def top_level(self) -> str | None:
        """The widest level the person owns (PROJECT for a CPM, CIRCLE for a CI ...); None for 'all'."""
        if not self.owned:
            return None
        return min((a.level for a in self.owned), key=lambda l: LEVEL_RANK[l])


async def make_ctx(db: AsyncSession, p: Principal) -> Ctx:
    await T.load_calendar(db)   # weeks and working days from the Week calendar master (Setup)
    owned =list((await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id == p.employee.id))).all())
    T.set_scope([o.tender_no for o in owned])   # holidays: a single project's own (Month calendar) plus the 'ALL' ones
    if owned:
        return Ctx(db, p, p.employee, 'seat', owned, sorted({o.tender_no for o in owned}, key=_tkey))
    if reads_all(p):
        tenders = (await db.scalars(select(ProjectMaster.tender_no).where(ProjectMaster.is_active == True))).all()
        return Ctx(db, p, p.employee, 'all', [], sorted(set(tenders), key=_tkey))
    # CGM and above, and anyone else who owns no area but has people reporting to them: their scope is the areas of
    # everyone below them in the reporting line (Employee.manager_id), so Team and the Org Chart show their people.
    below = await _reporting_line(db, p.employee.id)
    if below:
        rows = list((await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id.in_(below)))).all())
        seen, owned = set(), []
        for o in rows:
            if (o.tender_no, o.level, o.area_code) not in seen:
                seen.add((o.tender_no, o.level, o.area_code))
                owned.append(o)
        if owned:
            T.set_scope([o.tender_no for o in owned])
            return Ctx(db, p, p.employee, 'seat', owned, sorted({o.tender_no for o in owned}, key=_tkey))
    return Ctx(db, p, p.employee, 'none')


async def _reporting_line(db: AsyncSession, emp_id: str) -> list[str]:
    """Ids of everyone below a person, however deep (active employees, by manager_id)."""
    kids: dict = {}
    for i, m in (await db.execute(select(Employee.id, Employee.manager_id).where(Employee.is_active == True))).all():  # noqa: E712
        if m:
            kids.setdefault(m, []).append(i)
    out, stack, seen = [], list(kids.get(emp_id, [])), {emp_id}
    while stack:
        i = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        out.append(i)
        stack.extend(kids.get(i, []))
    return out


def _tkey(t):
    return (0, int(t)) if str(t).isdigit() else (1, str(t))


async def projects(ctx: Ctx) -> list[dict]:
    """The projects the person can see: tender, code (TN-95), name, discom and state."""
    if not ctx.tenders:
        return []
    rows = (await ctx.db.scalars(select(ProjectMaster).where(ProjectMaster.tender_no.in_(ctx.tenders)))).all()
    by = {r.tender_no: r for r in rows}
    out = []
    for t in ctx.tenders:
        r = by.get(t)
        out.append({'id': t, 'tender_no': t, 'code': r.code if r else f'TN-{t}',
                    'name': (r.employee_project or r.name) if r else f'TN-{t}', 'agency': r.name if r else None,
                    'discom': r.discom if r else None, 'state': r.state_name if r else None,
                    'circles': r.circles if r else 0, 'divisions': r.divisions if r else 0,
                    'subdivisions': r.subdivisions if r else 0})
    return out


async def daily(ctx: Ctx, lo: date | None = None, hi: date | None = None, extra=None) -> dict[date, int]:
    """Installed meters (every WFM row) per day in the person's areas (optionally narrowed by `extra`, a SQL condition
    on WfmDayArea)."""
    q = select(W.work_date, func.sum(W.rows)).group_by(W.work_date)
    w = ctx.area_filter(W)
    if w is not None:
        q = q.where(w)
    if extra is not None:
        q = q.where(extra)
    if lo:
        q = q.where(W.work_date >= lo)
    if hi:
        q = q.where(W.work_date <= hi)
    return {d: int(n or 0) for d, n in (await ctx.db.execute(q)).all() if d}


async def latest_day(ctx: Ctx) -> date | None:
    q = select(func.max(D.work_date)).where(D.valid_mi > 0)
    w = ctx.area_filter()
    if w is not None:
        q = q.where(w)
    d = await ctx.db.scalar(q)
    return min(d, ctx.today) if d else None


async def month_plans(ctx: Ctx, emp: Employee | None = None) -> dict[date, float]:
    """Monthly GEN_001 targets (installation plans) of a person (default: the signed-in one)."""
    # T.month_plans answers (plans, where they came from); callers here want the plans only
    plans, _ = await T.month_plans(ctx.db, emp or ctx.emp, ctx.basis, ctx.owned)
    return plans


async def area_names(ctx: Ctx) -> dict[tuple, str]:
    """(tender, level, code) -> name, from the Location Master, for the person's projects."""
    if not ctx.tenders:
        return {}
    rows = (await ctx.db.execute(select(
        LocationMaster.tender_no, LocationMaster.circle_code, LocationMaster.circle_name,
        LocationMaster.division_code, LocationMaster.division_name,
        LocationMaster.subdivision_code, LocationMaster.subdivision_name).where(
        LocationMaster.tender_no.in_(ctx.tenders)))).all()
    out = {}
    for t, cc, cn, dc, dn, sc, sn in rows:
        if cc:
            out[(t, 'CIRCLE', cc)] = cn or cc
        if dc:
            out[(t, 'DIVISION', dc)] = dn or dc
        if sc:
            out[(t, 'SUBDIVISION', sc)] = sn or sc
    return out


async def owners_in_scope(ctx: Ctx) -> list[tuple[InstallAreaOwner, Employee]]:
    """Every area owner (and their employee) inside the person's projects, the person included."""
    if not ctx.tenders:
        return []
    rows = (await ctx.db.execute(select(InstallAreaOwner, Employee).join(
        Employee, Employee.id == InstallAreaOwner.employee_id).where(
        InstallAreaOwner.tender_no.in_(ctx.tenders), Employee.is_active == True))).all()
    if ctx.basis == 'all':
        return list(rows)
    mine = ctx.owned

    def inside(o: InstallAreaOwner) -> bool:
        for a in mine:
            if a.tender_no != o.tender_no:
                continue
            if a.level == 'PROJECT':
                return True
            if LEVEL_RANK[o.level] < LEVEL_RANK[a.level]:
                continue
            if o.level == a.level and o.area_code == a.area_code:
                return True
            # a narrower area is inside when the location master puts it under the owned one
            if (a.tender_no, a.level, a.area_code, o.level, o.area_code) in ctx.under:
                return True
        return False
    await _fill_under(ctx)
    return [(o, e) for o, e in rows if inside(o)]


async def _fill_under(ctx: Ctx):
    if ctx.under is not None:
        return
    rows = (await ctx.db.execute(select(LocationMaster.tender_no, LocationMaster.circle_code,
                                        LocationMaster.division_code, LocationMaster.subdivision_code).where(
        LocationMaster.tender_no.in_(ctx.tenders)))).all()
    s = set()
    for t, c, d, sd in rows:
        if c and d:
            s.add((t, 'CIRCLE', c, 'DIVISION', d))
        if c and sd:
            s.add((t, 'CIRCLE', c, 'SUBDIVISION', sd))
        if d and sd:
            s.add((t, 'DIVISION', d, 'SUBDIVISION', sd))
    ctx.under = s


def empty(ctx: Ctx, **shape) -> dict:
    """The answer for someone with no area: the page's own empty shape and a message."""
    return {**shape, 'message': 'No installation area is linked to you yet. An admin links people to areas in '
                                'Setup > Installation Data > Area owners.'}
