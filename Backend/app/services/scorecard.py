from datetime import date
import re
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import Employee, KPI, KPITarget, KPIAchievement, Polarity
from app.models.kpi_data import MIPlanActual

BANDS = [(90, 'on_track', 'On track'), (60, 'watch', 'Watch'), (0, 'critical', 'Needs attention')]
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
_ROLE_SUFFIX = re.compile(r'\s+-\s+C[I]?\d+\s*$')


def with_circle(name: str, circle: str | None) -> str:
    """KPI library names end in a role tag (e.g. '- CI2'); show the employee's circle instead."""
    if not _ROLE_SUFFIX.search(name or ''):
        return name
    base = _ROLE_SUFFIX.sub('', name)
    circle = re.sub(r'\s*Circle\s*$', '', circle or '').strip()
    return f'{base} - {circle}' if circle else base


def band(score):
    if score is None:
        return 'no_data', 'No scored KPIs'
    for floor, key, label in BANDS:
        if score >= floor:
            return key, label


PLAN_RATED = ('GEN_002', 'GEN_003')   # rated actual / plan (SAT plan, devolution plan), not against a manager target


def gps_achievement(polarity_type, polarity, ll, ul, plan, actual):
    """GPS % Ach as a fraction (1 = 100%), or None when blank. See the GPS calculation method."""
    if plan is None or actual is None:
        return None
    p, a = float(plan), float(actual)
    ptype = (polarity_type or '').strip()
    kind = ptype[:1].upper() if ptype else 'A'
    positive = (ptype[-1] == '+') if ptype[-1:] in '+-' and ptype else (
        getattr(polarity, 'value', polarity) == 'POSITIVE')
    lo = float(ll) if ll is not None else 0.0
    hi = float(ul) if ul is not None else 1.0

    if kind == 'V' and not positive:  # Variance -
        if p == 0:
            return min(hi, 1.0) if a <= 0 else 0.0
        return max(0.0, min(hi, 1 + (p - a) / abs(p)))

    if positive and p == 0:
        return None
    if not positive and a == 0:
        return 1.0
    ratio = a / p if positive else p / a
    if ratio < 0:
        return None
    if kind == 'B':
        return 1.0 if ratio >= 1 else 0.0
    if kind == 'L':
        if ratio < lo:
            return 0.0
        return min(1.0, (ratio - lo) / (hi - lo)) if hi > lo else 1.0
    return 0.0 if ratio < lo else min(hi, ratio)


def achievement_pct(kpi, target, actual):
    frac = gps_achievement(kpi.polarity_type, kpi.polarity, kpi.lower_limit, kpi.upper_limit, target, actual)
    return None if frac is None else frac * 100


def month_label(d: date):
    return f'{MONTHS[d.month - 1]} {d.year}'


async def available_months(db: AsyncSession):
    mtd = {r[0] for r in (await db.execute(
        select(MIPlanActual.month_start).where(MIPlanActual.is_mtd == True))).all()}  # noqa: E712
    rows = (await db.execute(
        select(KPITarget.period_start).join(KPI, KPI.id == KPITarget.kpi_id)
        .where(KPI.in_scorecard == True, KPITarget.target_value.is_not(None)).distinct()  # noqa: E712
    )).all()
    months = sorted({r[0] for r in rows})
    return [dict(month=m.strftime('%Y-%m'), label=month_label(m) + (' (MTD)' if m in mtd else ''), is_mtd=m in mtd)
            for m in months]


async def _employee_scores(db: AsyncSession, emp_ids: list[str], as_of: date):
    """Per employee: each scorecard KPI's latest period <= as_of, with achievement %."""
    ach = (select(KPIAchievement.target_id, func.coalesce(func.sum(KPIAchievement.actual_value), 0).label('a'),
                  func.count(KPIAchievement.target_id).label('n'))
           .group_by(KPIAchievement.target_id).subquery())
    q = (select(KPITarget, KPI, func.coalesce(ach.c.a, 0), func.coalesce(ach.c.n, 0))
         .join(KPI, KPI.id == KPITarget.kpi_id)
         .outerjoin(ach, ach.c.target_id == KPITarget.id)
         .where(KPITarget.employee_id.in_(emp_ids), KPI.in_scorecard == True, KPI.is_active == True,  # noqa: E712
                KPITarget.period_start <= as_of)
         .order_by(KPI.code, KPITarget.period_start))
    latest: dict[tuple, tuple] = {}
    for t, k, a, n in (await db.execute(q)).all():
        latest[(t.employee_id, k.code)] = (t, k, a, n)
    from decimal import Decimal
    from app.services.installed import KPI_MI, installed_of   # GEN_001 on the installed count (every WFM row)
    inst = await installed_of(db, emp_ids)
    for key, (t, k, a, n) in list(latest.items()):
        if k.code == KPI_MI and (t.employee_id, t.period_start) in inst:
            latest[key] = (t, k, Decimal(str(inst[(t.employee_id, t.period_start)])), n)

    sections = {e.id: e.section for e in (await db.scalars(select(Employee).where(Employee.id.in_(emp_ids)))).all()}
    weights = await person_weights(db, emp_ids)
    out: dict[str, list] = {e: [] for e in emp_ids}
    for (emp_id, _), (t, k, a, n) in latest.items():
        # No actual reported for the period = no data: not scored. (Before, a missing actual counted as 0, so every
        # lower-is-better KPI - Never-Comm, SLA penalty, cost... - scored 100 % in a month with no data at all.)
        no_data = not n
        pct = None if no_data else achievement_pct(k, t.target_value, a)
        w = weights.get(emp_id)
        wt = (w.get(k.id, 0.0) if w is not None else None)  # None = no weightage set for this person
        out[emp_id].append(dict(
            weight=wt, no_data=no_data,
            counts=wt is None or wt > 0,   # a KPI with weight 0 is shown but does not count in the score
            flag=('No target' if t.target_value is None else 'No data' if no_data else None),
            kpi_code=k.code, kpi_name=with_circle(k.name, sections.get(emp_id)), unit=k.unit, polarity=k.polarity.value,
            period=t.period_start.strftime('%Y-%m'), period_label=month_label(t.period_start),
            stale=(t.period_start.year, t.period_start.month) != (as_of.year, as_of.month),
            target=float(t.target_value) if t.target_value is not None else None,
            actual=None if no_data else float(a),
            achievement_pct=round(pct, 2) if pct is not None else None,
            scored=pct is not None,
            _rm=dict(given=t.set_by_id is not None and t.target_value is not None, plan=t.plan_value,
                     plan_source=t.plan_source, remarks=t.remarks),
        ))
    await _plan_rules(db, out, as_of)
    return out


async def _plan_rules(db, out: dict, as_of: date):
    """Targets as the Plan module reads them (targets/rules.py): a KPI with no target there (GEN_002, 003, 005, 006,
    007, 009 ...) has none here and is not scored; GEN_004 / 010 / 011 use their fixed value; every other KPI uses the
    target a manager GAVE (a row without one is "No target"), never a carried-over or empty one. GEN_003 is rated
    actual / plan from the devolution sheet. Rewrites target, actual, achievement, scored and flag in place."""
    from app.management.targets import rules as R
    from app.management.targets import service as tg
    month = date(as_of.year, as_of.month, 1)
    # the actual is the one My KPIs shows: the calculated result of the month, else the recorded achievements
    acts = await tg.actuals(db, list(out), month)
    for eid, lst in out.items():
        for r in lst:
            if r['period'] == f'{month:%Y-%m}' and (eid, r['kpi_code']) in acts:
                r['actual'], r['no_data'] = acts[(eid, r['kpi_code'])], False
            elif r['period'] != f'{month:%Y-%m}':
                # a figure of an earlier month is not this month's (My KPIs / the Plan module show none): no target, no actual
                r['actual'], r['no_data'], r['_rm']['given'] = None, True, False
    rows_by = {eid: [dict(kpi_code=r['kpi_code'], target=r['target'], actual=r['actual'], achievement=r['achievement_pct'],
                          plan=float(r['_rm']['plan']) if r['_rm']['plan'] is not None else None,
                          plan_source=r['_rm']['plan_source'], remarks=r['_rm']['remarks'], _src=r) for r in lst]
               for eid, lst in out.items()}
    await R.apply(db, [], month, rows_by)
    for lst in rows_by.values():
        for rr in lst:
            r = rr['_src']
            rule = R.RULES.get(rr['kpi_code'])
            # shown on the card where the KPI has no target of its own: GEN_003 is rated against its plan; a fixed
            # target (GEN_004, 010, 011) carries its label ("≤ 2 %")
            # the plan column: an uploaded or set plan only; a placeholder (DUMMY) plan is no plan
            r['plan'] = rr.get('plan') if (rr['kpi_code'] in ('GEN_001', 'GEN_002', 'GEN_003') or (rr.get('plan_source') or 'DUMMY') != 'DUMMY') else None
            r['target_label'] = (rule or {}).get('label')
            if rule is None:
                if not r['_rm']['given']:   # a manager has not given this KPI a target
                    r['target'], r['achievement_pct'], r['scored'] = None, None, False
                    r['flag'] = 'No target'
                continue
            tgt = rr.get('target')
            pct = rr.get('plan_achievement') if rr['kpi_code'] in PLAN_RATED else (rr.get('achievement') if tgt is not None else None)
            if rr['kpi_code'] in PLAN_RATED and pct is not None:
                r['actual'], r['no_data'] = rr.get('actual'), False
            elif rule['target'] == 'manager' and not r['_rm']['given']:
                tgt, pct = None, None
            if r.get('no_data') and rr['kpi_code'] not in PLAN_RATED:
                pct = None
            r['target'] = tgt
            r['achievement_pct'] = round(pct, 2) if pct is not None else None
            r['scored'] = pct is not None
            r['flag'] = 'No target' if tgt is None and rr['kpi_code'] not in PLAN_RATED else ('No data' if r.get('no_data') else None)
    for lst in out.values():
        for r in lst:
            r.pop('_rm', None)


async def person_weights(db: AsyncSession, emp_ids: list[str]) -> dict[str, dict]:
    """{employee_id: {kpi_id: weight %}} for people whose manager set a KPI weightage."""
    from app.models.kpi_access import KpiPersonWeight
    out: dict[str, dict] = {}
    if not emp_ids:
        return out
    for r in (await db.scalars(select(KpiPersonWeight).where(KpiPersonWeight.employee_id.in_(emp_ids)))).all():
        out.setdefault(r.employee_id, {})[r.kpi_id] = float(r.weight)
    return out


def counted(kpis):
    """The KPIs that count in the score: those with a weight (when a weightage is set), else all."""
    return [k for k in kpis if k.get('counts', True)]


def scored_count(kpis):
    """(scored, counted): KPIs that are scored this month / KPIs that count - the honest "X of Y KPIs"."""
    c = counted(kpis)
    return sum(1 for k in c if k['scored']), len(c)


def _score(kpis):
    """Plain average of capped achievement over scored KPIs, or, when the manager set a weightage,
    the weighted average re-based on the weight of the KPIs that are scored this month."""
    scored = [k for k in kpis if k['scored']]
    if not scored:
        return None
    if any(k.get('weight') is not None for k in kpis):
        wsum = sum(k['weight'] or 0 for k in scored)
        if wsum <= 0:
            return None
        return round(sum(min(k['achievement_pct'], 100.0) * (k['weight'] or 0) for k in scored) / wsum, 1)
    return round(sum(min(k['achievement_pct'], 100.0) for k in scored) / len(scored), 1)


async def kpi_monthly(db: AsyncSession, target_id, principal_emp: Employee, roles=None, perms=None):
    from app.services.kpi_access import KpiAccess
    acc = await KpiAccess(db).load()
    t0 = await db.get(KPITarget, target_id)
    if not t0:
        return None
    owner = acc.emps.get(t0.employee_id)
    full = KpiAccess.is_full(roles, perms)
    shared = {g.kpi_id for g in acc.shared_with(principal_emp)}
    visible = full or (owner is not None and acc.can_view_person(principal_emp, owner.id) and t0.kpi_id in acc.kpis_for(owner)) \
        or t0.kpi_id in shared
    if not visible:
        return None
    kpi = await db.get(KPI, t0.kpi_id)
    emp = await db.get(Employee, t0.employee_id)
    months = await _b2b_months(db, kpi, emp, t0.period_start)
    weeks = await _b2b_weeks(db, kpi, emp, months) if kpi.code == 'GEN_001' else None
    from app.models.kpi_library import KpiVersion
    ver = await db.scalar(select(KpiVersion).where(KpiVersion.kpi_code == kpi.code, KpiVersion.status == 'PUBLISHED'))
    last = next((m for m in reversed(months) if m['actual'] is not None), None)
    anchor = date.fromisoformat(last['key'] + '-01') if last else t0.period_start
    fy = anchor.year if anchor.month >= 4 else anchor.year - 1
    return dict(kpi_code=kpi.code, kpi_name=with_circle(kpi.name, emp.section), unit=kpi.unit, polarity=kpi.polarity.value,
                kra=(ver.category if ver is not None else None) or None,
                employee_name=emp.full_name, year=t0.period_start.year, selected=f'{t0.period_start:%Y-%m}',
                fy_start=f'{fy}-04', fy_label=f'FY {fy}-{str(fy + 1)[2:]}',
                has_plan=any(m['plan'] is not None for m in months), months=months, weeks=weeks,
                weeks_note=None if weeks is not None else 'Weekly figures exist only for meter installation',
                source='Same figures as My KPIs: target = the individual target, plan = My plan (GEN_001: the uploaded '
                       'installation plan; other KPIs: the own plan, placeholders excluded), actual = the KPI engine result.')


def _short(d: date) -> str:
    return f"{MONTHS[d.month - 1]}'{d.year % 100:02d}"


def _add_months(d: date, n: int) -> date:
    k = d.year * 12 + d.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


async def _b2b_months(db: AsyncSession, kpi: KPI, emp: Employee, chosen: date) -> list[dict]:
    """The 12 months ending at the latest month with an actual (or the chosen target's month, whichever is later,
    never past this month), plus the next month as the forecast slot. Each month's target / plan / actual are the
    My KPIs row (targets.service.row + rules.apply), so the chart reads exactly what My KPIs shows."""
    from app.management.targets import service as tg, rules as kpi_rules
    from app.models.kpi_library import KpiCalcResult
    this_month = date.today().replace(day=1)
    latest = await db.scalar(select(func.max(KpiCalcResult.period_start)).where(
        KpiCalcResult.employee_id == emp.id, KpiCalcResult.kpi_code == kpi.code, KpiCalcResult.status == 'OK',
        KpiCalcResult.period_start <= this_month))
    latest_ach = await db.scalar(select(func.max(KPITarget.period_start)).join(
        KPIAchievement, KPIAchievement.target_id == KPITarget.id).where(
        KPITarget.employee_id == emp.id, KPITarget.kpi_id == kpi.id, KPITarget.period_start <= this_month))
    end = max([d for d in (chosen.replace(day=1), latest, latest_ach) if d] or [this_month])
    end = min(end, max(this_month, chosen.replace(day=1)))
    names = {}
    out = []
    for i in range(-11, 2):
        m = _add_months(end, i)
        targets = await tg.targets_of(db, [emp.id], m)
        t = targets.get((emp.id, kpi.code))
        actual = (await tg.actuals(db, [emp.id], m)).get((emp.id, kpi.code)) if i <= 0 else None
        if t is not None and t.set_by_id and t.set_by_id not in names:
            setter = await db.get(Employee, t.set_by_id)
            names[t.set_by_id] = setter.full_name if setter else None
        r = tg.row(kpi, t, actual, names)
        await kpi_rules.apply(db, [emp], m, {emp.id: [r]})
        plan = r.get('plan')
        # Plan = My plan only: a placeholder (DUMMY) plan is no plan (GEN_001 is already the uploaded plan only).
        if kpi.code not in kpi_rules.RULES and r.get('plan_source') == 'DUMMY':
            plan = None
        target, actual = r.get('target'), r.get('actual')
        base, basis = (plan, 'plan') if plan is not None else (target, 'target')
        pct = achievement_pct(kpi, base, actual) if base is not None and actual is not None else None
        fy = m.year if m.month >= 4 else m.year - 1
        out.append(dict(key=f'{m:%Y-%m}', month=_short(m), label=month_label(m),
                        quarter=f'Q{((m.month - 4) % 12) // 3 + 1}', fy=f'FY {fy}-{str(fy + 1)[2:]}',
                        forecast=i > 0, target=target, plan=plan, actual=actual,
                        attainment=round(pct, 1) if pct is not None else None,
                        attainment_basis=basis if pct is not None else None))
    return out


async def _b2b_weeks(db: AsyncSession, kpi: KPI, emp: Employee, months: list[dict]) -> list[dict]:
    """GEN_001 by week (Week calendar weeks): actual from the daily installations of the person's areas, plan and
    target = the month's value spread over the week's working days in that month."""
    from datetime import timedelta
    from app.management.installations.today import areas_of, daily, load_calendar, month_wdays, wdays, week_of
    await load_calendar(db)
    by_key = {m['key']: m for m in months}
    # up to this week (daily data arrives before the month's KPI result), never past the chart's last month
    month_last = _add_months(date.fromisoformat(months[-1]['key'] + '-01'), 1) - timedelta(days=1)
    anchor = min(date.today(), month_last)
    spans = []
    d = anchor
    for _ in range(12):
        lo, hi, label = week_of(d)
        spans.append((lo, hi, label))
        d = lo - timedelta(days=1)
    spans.reverse()
    basis, owned = await areas_of(db, emp, False)
    days = await daily(db, owned, spans[0][0], spans[-1][1]) if basis == 'seat' else {}

    def spread(key, lo, hi):
        total, got = 0.0, False
        m = lo.replace(day=1)
        while m <= hi:
            row = by_key.get(f'{m:%Y-%m}')
            v = row.get(key) if row else None
            if v is not None:
                a, b = max(lo, m), min(hi, _add_months(m, 1) - timedelta(days=1))
                mw = month_wdays(m) or 1
                total += v * wdays(a, b) / mw
                got = True
            m = _add_months(m, 1)
        return round(total, 1) if got else None

    # weeks after the last day with daily figures have no data yet (shown as the forecast slot, not as zero)
    data_to = max((dd for dd, n in days.items() if n), default=None)
    out = []
    for lo, hi, label in spans:
        future = lo > date.today() or data_to is None or lo > data_to
        actual = None if basis != 'seat' or future else float(sum(n for dd, n in days.items() if lo <= dd <= hi))
        target, plan = spread('target', lo, hi), spread('plan', lo, hi)
        base, b = (plan, 'plan') if plan is not None else (target, 'target')
        pct = achievement_pct(kpi, base, actual) if base is not None and actual is not None else None
        wk = label.split(',')[0].replace('Week ', 'W')
        out.append(dict(key=lo.isoformat(), month=f"{wk} {_short(lo)}", label=f'{label} ({lo:%d %b}–{hi:%d %b})',
                        start=lo.isoformat(), end=hi.isoformat(), forecast=actual is None and data_to is not None and lo > data_to,
                        target=target, plan=plan,
                        actual=actual, attainment=round(pct, 1) if pct is not None else None,
                        attainment_basis=b if pct is not None else None))
    return out


async def scorecard(db: AsyncSession, principal_emp: Employee, month: str | None, roles=None, perms=None):
    from app.services.kpi_access import KpiAccess
    acc = await KpiAccess(db).load()
    months = await available_months(db)
    complete = [m for m in months if not m['is_mtd']]
    chosen = month if month in {m['month'] for m in months} else (complete[-1]['month'] if complete else (months[-1]['month'] if months else None))
    if not chosen:
        return dict(months=[], month=None, me=None, team=[], shared=[])
    y, mo = map(int, chosen.split('-'))
    as_of = date(y, mo, 1)
    prev = date(y - 1, 12, 1) if mo == 1 else date(y, mo - 1, 1)

    # Team visibility (designation default or manager override) and per-person KPI access.
    team_ids = set(acc.team_of(principal_emp))
    people = [e for e in acc.emps.values() if e.is_active and (e.id == principal_emp.id or e.id in team_ids)]
    ids = [p.id for p in people]
    allowed = {p.id: acc.codes_for(p) for p in people}
    cur = {k: [x for x in v if x['kpi_code'] in allowed[k]] for k, v in (await _employee_scores(db, ids, as_of)).items()}
    old = {k: [x for x in v if x['kpi_code'] in allowed[k]] for k, v in (await _employee_scores(db, ids, prev)).items()}

    rows = []
    for p in people:
        kp = cur[p.id]
        s = _score(kp)
        ps = _score(old[p.id])
        key, label = band(s)
        rows.append(dict(
            employee_id=p.id, employee_code=p.employee_code, name=p.full_name, employee_type=p.designation_code or '',
            section=p.section, email=p.email, phone=p.contact_no, is_me=p.id == principal_emp.id,
            score=s, previous_score=ps, delta=round(s - ps, 1) if s is not None and ps is not None else None,
            band=key, band_label=label, scored_kpis=scored_count(kp)[0], counted_kpis=scored_count(kp)[1],
            kpis=sorted(kp, key=lambda k: (k['achievement_pct'] is None, k['achievement_pct'] or 0)),
        ))
    team = sorted([r for r in rows if not r['is_me']],
                  key=lambda r: (r['score'] is None, r['score'] if r['score'] is not None else 0))
    for i, r in enumerate(team, 1):
        r['priority'] = i  # 1 = lowest score = connect first
        r['action'] = ('Connect now' if r['band'] == 'critical' else 'Follow up' if r['band'] == 'watch'
                       else 'Recognise' if r['band'] == 'on_track' else 'Check data')
    me = next((r for r in rows if r['is_me']), None)
    # KPIs shared with me by a manager / admin (not part of my designation): shown with the grantor's data, not scored.
    shared = []
    for g in acc.shared_with(principal_emp):
        kpi = acc.kpis.get(g.kpi_id)
        if not kpi:
            continue
        holders = [g.granted_by_id] + [t for t in (await db.scalars(
            select(KPITarget.employee_id).where(KPITarget.kpi_id == kpi.id).distinct())).all() if t != g.granted_by_id]
        for h in holders:
            row = next((x for x in (await _employee_scores(db, [h], as_of))[h] if x['kpi_code'] == kpi.code), None)
            if row:
                owner = acc.emps.get(h)
                grantor = acc.emps.get(g.granted_by_id)
                shared.append({**row, 'weight': None, 'owner_name': owner.full_name if owner else None,
                               'shared_by': grantor.full_name if grantor else None, 'remarks': g.remarks})
                break
        else:
            grantor = acc.emps.get(g.granted_by_id)
            shared.append({'kpi_code': kpi.code, 'kpi_name': kpi.name, 'unit': kpi.unit, 'target': None, 'actual': None,
                           'achievement_pct': None, 'scored': False, 'period_label': None, 'stale': False,
                           'owner_name': None, 'shared_by': grantor.full_name if grantor else None, 'remarks': g.remarks})
    team_scope, _ = acc.team_scope(principal_emp)
    return dict(months=months, month=chosen, month_label=month_label(as_of), me=me, team=team, shared=shared,
                team_scope=team_scope,
                method='Score = average GPS achievement % of the KPIs that have a plan, weighted by the KPI weightage '
                       'your manager set (equal weights if none); blank KPIs are shown but not scored. '
                       'Each KPI follows its polarity (Achievement, Consistency, Limit Loss) with its LL/UL limits.')


# ------------------------------------------------------------------------------------------------ DK scorecard
async def dk_scores(db: AsyncSession, emps: list, month: date, acc) -> dict[str, list]:
    """The rows of each person's DK card for a month: the scored rows of _employee_scores, plus every other KPI the
    person has a weight for (whether or not KPI access lists it) (shown as "No target", it earns 0), so the weights always add up to 100. A GEN_001 with
    an uploaded plan but no manager target is rated against that plan."""
    ids = [e.id for e in emps]
    if not ids:
        return {}
    res = await _employee_scores(db, ids, month)
    weights = await person_weights(db, ids)
    kpis = {k.id: k for k in (await db.scalars(select(KPI).where(KPI.is_active == True))).all()}  # noqa: E712
    by_code = {k.code: k for k in kpis.values()}
    out = {}
    for e in emps:
        allowed = acc.codes_for(e)
        rows = [r for r in res.get(e.id, []) if r['kpi_code'] in allowed and r.get('counts', True) and not r['stale']]
        for r in rows:
            if r['kpi_code'] == 'GEN_001' and r['target'] is None and r.get('plan') and r['actual'] is not None:
                r['achievement_pct'], r['scored'], r['flag'] = round(r['actual'] / r['plan'] * 100, 2), True, 'Rated against plan'
        # Achievement by the GPS method with each KPI's own type, lower limit (LL) and upper limit (UL): GEN_003 against its
        # plan, GEN_001 against its target (else its plan), the others against their target.
        for r in rows:
            k = by_code.get(r['kpi_code'])
            base = (r.get('plan') if r['kpi_code'] in PLAN_RATED or (r['kpi_code'] == 'GEN_001' and r['target'] is None) else r['target'])
            if k is None or base is None or r['actual'] is None or not (r.get('scored') or r['kpi_code'] in PLAN_RATED):
                continue
            frac = gps_achievement(k.polarity_type, k.polarity, k.lower_limit, k.upper_limit, base, r['actual'])
            if frac is not None:
                r['achievement_pct'], r['scored'] = round(frac * 100, 2), True
        have = {r['kpi_code'] for r in rows}
        for kid, w in (weights.get(e.id) or {}).items():
            k = kpis.get(kid)
            if not k or not w or w <= 0 or k.code in have or k.code not in allowed:
                continue   # a KPI the designation's KPI access does not list is not shown, whatever its weight
            rows.append(dict(weight=w, no_data=True, counts=True, flag='No target', kpi_code=k.code,
                             kpi_name=with_circle(k.name, e.section), unit=k.unit, polarity=k.polarity.value,
                             period=f'{month:%Y-%m}', period_label=month_label(month), stale=False, target=None, actual=None,
                             achievement_pct=None, scored=False, plan=None, target_label=None))
        # A KPI the admin selected for the designation but with no weight yet (e.g. Inventory Days) is still listed, with a
        # weight of 0 (shown, not counted) until a weight is set, so every page lists the same KPIs.
        if weights.get(e.id):
            have = {r['kpi_code'] for r in rows}
            for code in sorted(allowed):
                k = by_code.get(code)
                if not k or code in have or not k.in_scorecard:
                    continue
                rows.append(dict(weight=0.0, no_data=True, counts=False, flag='No target', kpi_code=k.code,
                                 kpi_name=with_circle(k.name, e.section), unit=k.unit, polarity=k.polarity.value,
                                 period=f'{month:%Y-%m}', period_label=month_label(month), stale=False, target=None, actual=None,
                                 achievement_pct=None, scored=False, plan=None, target_label=None))
        # With KPIs left out by KPI access, the weights of those shown are re-based so they still add up to 100.
        wsum = sum((r.get('weight') or 0) for r in rows)
        if wsum > 0 and abs(wsum - 100.0) > 0.01:
            for r in rows:
                if r.get('weight') is not None:
                    r['weight'] = round(r['weight'] * 100.0 / wsum, 2)
        out[e.id] = rows
    return out


def dk_points(rows: list[dict]) -> dict:
    """Points of each KPI: its capped achievement x its weight / 100 (a KPI that is not scored earns 0). With no weights
    set, the KPIs share the 100 equally."""
    weighted = any(r.get('weight') is not None for r in rows)
    n = len(rows) or 1
    out = {}
    for r in rows:
        w = (r.get('weight') or 0) if weighted else 100.0 / n
        out[r['kpi_code']] = round(min(r['achievement_pct'], 100.0) * w / 100.0, 2) if r.get('scored') else None
    return out


def dk_score(rows: list[dict]):
    """The score out of 100: the points added up. None when no KPI is scored."""
    if not any(r.get('scored') for r in rows):
        return None
    return round(sum(v for v in dk_points(rows).values() if v is not None), 1)


