"""KPI calculation engine.

For every published KPI and reporting month it resolves the version effective in that month, pulls operand
values from Data APIs (or rolls up child KPIs), evaluates the plan / actual formulas, applies missing-data and
zero-denominator rules, precision and rounding, and writes the result to the live scorecard
(kpi_target / kpi_achievement) plus a traceable kl_calc_result row. Locked months are never rewritten.
"""
import json
import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_DOWN, ROUND_UP

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import KPI, KPITarget, KPIAchievement
from app.models.kpi_library import DataApi, KpiVersion, KpiCalcResult, KpiPeriodLock
from app.management.kpi_library.datasets import run_api, month_end, parse_month
from app.management.kpi_library.formula import evaluate, MissingOperand, ZeroDenominator, FormulaError
from app.services.scorecard import gps_achievement

ENGINE_SOURCE = 'KPI_ENGINE'
REPLACED_SOURCES = (ENGINE_SOURCE, 'KPI_LIBRARY_LOAD')
LIVE = ('PUBLISHED', 'SUPERSEDED')
ROUNDING = {'HALF_UP': ROUND_HALF_UP, 'HALF_EVEN': ROUND_HALF_EVEN, 'DOWN': ROUND_DOWN, 'UP': ROUND_UP}


def jload(s, default):
    try:
        return json.loads(s) if s else default
    except (TypeError, ValueError):
        return default


def rounded(v: float | None, precision: int, mode: str) -> float | None:
    if v is None:
        return None
    q = Decimal(1).scaleb(-max(0, min(int(precision or 0), 6)))
    return float(Decimal(str(v)).quantize(q, rounding=ROUNDING.get(mode, ROUND_HALF_UP)))


def achievement(v: KpiVersion, plan, actual) -> float | None:
    frac = gps_achievement(v.polarity_type, None, v.lower_limit, v.upper_limit, plan, actual)
    if frac is None:
        return None
    pct = frac * 100
    if v.floor_value is not None:
        pct = max(pct, float(v.floor_value))
    if v.cap_value is not None:
        pct = min(pct, float(v.cap_value))
    return round(pct, 4)


class Engine:
    def __init__(self, db: AsyncSession):
        self.db = db
        self._api_rows: dict[str, dict] = {}
        self._apis: dict[str, DataApi] | None = None
        self._versions: list[KpiVersion] | None = None

    async def apis(self) -> dict[str, DataApi]:
        if self._apis is None:
            self._apis = {a.code: a for a in (await self.db.scalars(select(DataApi))).all()}
        return self._apis

    async def versions(self) -> list[KpiVersion]:
        if self._versions is None:
            self._versions = list((await self.db.scalars(select(KpiVersion).where(KpiVersion.status.in_(LIVE)))).all())
        return self._versions

    async def effective(self, code: str, period: date) -> KpiVersion | None:
        cands = [v for v in await self.versions() if v.kpi_code == code and v.effective_from
                 and v.effective_from <= month_end(period) and (v.effective_to is None or v.effective_to >= period)]
        return max(cands, key=lambda v: (v.effective_from, v.version_no)) if cands else None

    async def api_data(self, code: str) -> dict:
        if code not in self._api_rows:
            api = (await self.apis()).get(code)
            data: dict = {}
            if api and api.is_active:
                for r in await run_api(self.db, api.dataset, api.group_by, jload(api.filters, []), jload(api.measures, [])):
                    data[(r['period'], r['group'])] = r['values']
            self._api_rows[code] = data
        return self._api_rows[code]

    async def operand_value(self, op: dict, period: str):
        data = await self.api_data(op.get('api', ''))
        rows = [(g, vals) for (p, g), vals in data.items() if p == period]
        flt = op.get('group')
        if flt not in (None, ''):
            rows = [(g, vals) for g, vals in rows if str(g) == str(flt)]
        vals = [vals.get(op.get('measure')) for _, vals in rows]
        vals = [v for v in vals if v is not None]
        if not vals:
            return None
        rollup = (op.get('rollup') or 'SUM').upper()
        if rollup == 'AVG':
            return sum(vals) / len(vals)
        if rollup == 'MIN':
            return min(vals)
        if rollup == 'MAX':
            return max(vals)
        if rollup == 'LAST':
            return vals[-1]
        return sum(vals)

    async def periods_for(self, v: KpiVersion, depth: int = 0) -> set[str]:
        out: set[str] = set()
        if v.source_mode == 'ROLLUP':
            if depth > 5:
                return out
            for child in await self.children(v.kpi_code):
                out |= await self.periods_for(child, depth + 1)
            return out
        for op in jload(v.operands, {}).values():
            out |= {p for (p, _) in (await self.api_data(op.get('api', ''))).keys()}
        return out

    async def children(self, code: str) -> list[KpiVersion]:
        latest: dict[str, KpiVersion] = {}
        for v in await self.versions():
            if v.parent_code == code and (v.kpi_code not in latest or v.version_no > latest[v.kpi_code].version_no):
                latest[v.kpi_code] = v
        return list(latest.values())

    async def _evaluate(self, v: KpiVersion, formula: str, values: dict) -> tuple[float | None, str | None]:
        try:
            return evaluate(formula, values), None
        except MissingOperand as exc:
            if v.missing_data_rule == 'ZERO':
                return await self._evaluate(v, formula, {**values, exc.name: 0.0})
            return None, f'Missing data for "{exc.name}"'
        except ZeroDenominator:
            if v.zero_denominator_rule == 'ZERO':
                return 0.0, 'Zero denominator → 0 (rule)'
            return None, 'Zero denominator'
        except FormulaError as exc:
            return None, str(exc)

    async def compute(self, v: KpiVersion, period: str, operand_override: dict | None = None, depth: int = 0) -> dict:
        """Result for one version and month: {plan, actual, achievement, status, message, operands}."""
        operands: dict = {}
        msgs: list[str] = []
        if v.source_mode == 'ROLLUP' and operand_override is None:
            kids = []
            pdate = parse_month(period)
            for child in await self.children(v.kpi_code):
                eff = await self.effective(child.kpi_code, pdate) or child
                if depth < 5:
                    kids.append((eff, await self.compute(eff, period, depth=depth + 1)))
            ok = [(c, r) for c, r in kids if r['status'] == 'OK']
            if not ok:
                return {'plan': None, 'actual': None, 'achievement': None, 'status': 'NO_RESULT',
                        'message': 'No child KPI results for this period', 'operands': {}}
            agg = (v.vertical_aggregation or 'SUM').upper()
            for c, r in ok:
                operands[c.kpi_code] = r['actual']
            if agg == 'RATIO_OF_SUMS':
                summed: dict[str, float] = {}
                for _, r in ok:
                    for k, val in r['operands'].items():
                        if val is not None:
                            summed[k] = summed.get(k, 0.0) + val
                plan_v = await self._plan(v, summed, msgs)
                actual_v, m = await self._evaluate(v, v.actual_formula or '', summed)
                operands = summed
            else:
                plans = [r['plan'] for _, r in ok if r['plan'] is not None]
                acts = [r['actual'] for _, r in ok if r['actual'] is not None]
                fn = (lambda xs: sum(xs) / len(xs)) if agg == 'AVERAGE' else sum
                plan_v = fn(plans) if plans else None
                if v.plan_mode == 'CONSTANT':
                    plan_v = float(v.plan_constant) if v.plan_constant is not None else None
                elif v.plan_mode == 'NONE':
                    plan_v = None
                actual_v, m = (fn(acts), None) if acts else (None, 'No child actuals')
            if len(ok) < len(kids):
                msgs.append(f'{len(kids) - len(ok)} child KPI(s) without a result')
        else:
            if operand_override is not None:
                operands = dict(operand_override)
            else:
                for name, op in jload(v.operands, {}).items():
                    operands[name] = await self.operand_value(op, period)
            plan_v = await self._plan(v, operands, msgs)
            actual_v, m = await self._evaluate(v, v.actual_formula or '', operands)
        if m:
            msgs.append(m)
        actual_v = rounded(actual_v, v.precision, v.rounding)
        plan_v = rounded(plan_v, v.precision, v.rounding)
        status = 'OK' if actual_v is not None else 'NO_RESULT'
        return {'plan': plan_v, 'actual': actual_v,
                'achievement': achievement(v, plan_v, actual_v) if status == 'OK' else None,
                'status': status, 'message': '; '.join(msgs) or None, 'operands': operands}

    async def _plan(self, v: KpiVersion, operands: dict, msgs: list) -> float | None:
        if v.plan_mode == 'CONSTANT':
            return float(v.plan_constant) if v.plan_constant is not None else None
        if v.plan_mode == 'FORMULA' and v.plan_formula:
            val, m = await self._evaluate(v, v.plan_formula, operands)
            if m:
                msgs.append('Plan: ' + m)
            return val
        return None

    # ------------------------------------------------------------------ write to the live scorecard
    async def apply(self, codes: list[str] | None = None, run_ref: str | None = None,
                    from_period: date | None = None) -> dict:
        run_ref = run_ref or f'RUN-{uuid.uuid4().hex[:10].upper()}'
        locked = {r.period_start for r in (await self.db.scalars(select(KpiPeriodLock))).all()}
        kpis = {k.code: k for k in (await self.db.scalars(select(KPI))).all()}
        latest: dict[str, KpiVersion] = {}
        for v in await self.versions():
            if (codes is None or v.kpi_code in codes) and (v.kpi_code not in latest or v.version_no > latest[v.kpi_code].version_no):
                latest[v.kpi_code] = v
        stats = {'run_ref': run_ref, 'kpis': 0, 'written': 0, 'no_result': 0, 'skipped_locked': 0}
        for code, v in sorted(latest.items()):
            kpi = kpis.get(code)
            if not kpi:
                continue
            stats['kpis'] += 1
            periods: set[str] = set()
            for ver in [x for x in await self.versions() if x.kpi_code == code]:
                periods |= await self.periods_for(ver)
            for period in sorted(periods):
                pdate = parse_month(period)
                if from_period and pdate < from_period:
                    continue
                if pdate in locked:
                    stats['skipped_locked'] += 1
                    continue
                eff = await self.effective(code, pdate)
                if not eff or not eff.owner_id:
                    continue
                r = await self.compute(eff, period)
                await self._write(kpi, eff, pdate, r, run_ref)
                stats['written' if r['status'] == 'OK' else 'no_result'] += 1
        await self.db.flush()
        return stats

    async def _write(self, kpi: KPI, v: KpiVersion, pdate: date, r: dict, run_ref: str):
        res = await self.db.scalar(select(KpiCalcResult).where(
            KpiCalcResult.kpi_code == kpi.code, KpiCalcResult.employee_id == v.owner_id, KpiCalcResult.period_start == pdate))
        res = res or KpiCalcResult(kpi_code=kpi.code, employee_id=v.owner_id, period_start=pdate)
        t = await self.db.scalar(select(KPITarget).where(
            KPITarget.kpi_id == kpi.id, KPITarget.employee_id == v.owner_id, KPITarget.period_start == pdate,
            KPITarget.period_end == month_end(pdate)))
        # A target set for the person by their manager (or an admin) is their plan; the calculated plan is not used.
        individual = bool(t and t.set_by_id and t.target_value is not None)
        if individual and r['actual'] is not None:
            r = {**r, 'plan': float(t.target_value), 'achievement': achievement(v, float(t.target_value), r['actual'])}
        res.version_id, res.run_ref, res.status, res.message = v.id, run_ref, r['status'], (r['message'] or '')[:500] or None
        res.plan_value = None if r['plan'] is None else Decimal(str(r['plan']))
        res.actual_value = None if r['actual'] is None else Decimal(str(r['actual']))
        res.achievement_pct = None if r['achievement'] is None else Decimal(str(r['achievement']))
        res.operand_values = json.dumps(r['operands'], default=str)
        self.db.add(res)

        if r['status'] != 'OK':
            # Never show a missing actual as zero: drop the engine/feed result so the scorecard falls back.
            if t:
                await self.db.execute(delete(KPIAchievement).where(KPIAchievement.target_id == t.id,
                                                                   KPIAchievement.source.in_(REPLACED_SOURCES)))
                if not individual and t.plan_value is None and not await self.db.scalar(
                        select(KPIAchievement.id).where(KPIAchievement.target_id == t.id).limit(1)):
                    await self.db.delete(t)
            return
        if not t:
            t = KPITarget(kpi_id=kpi.id, employee_id=v.owner_id, period_start=pdate, period_end=month_end(pdate))
            self.db.add(t)
        if not individual:
            t.target_value = None if r['plan'] is None else Decimal(str(r['plan']))
        await self.db.flush()
        await self.db.execute(delete(KPIAchievement).where(KPIAchievement.target_id == t.id,
                                                           KPIAchievement.source.in_(REPLACED_SOURCES)))
        self.db.add(KPIAchievement(target_id=t.id, achievement_date=month_end(pdate), actual_value=Decimal(str(r['actual'])),
                                   source=ENGINE_SOURCE, remarks=f'{kpi.code} v{v.version_no} · {run_ref}'[:500]))
