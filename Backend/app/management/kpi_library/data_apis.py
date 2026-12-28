"""Data API administration: CRUD, preview and the public data endpoint used by KPI formulas."""
import json
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee
from app.models.kpi_library import DataApi, KpiVersion, KpiLibraryAudit
from app.management.kpi_library.datasets import (
    DATASETS, AGGS, FILTER_OPS, catalog, validate_api, run_api, parse_month, distinct_values,
)

CODE_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,59}$')


def jl(s, d):
    try:
        return json.loads(s) if s else d
    except (TypeError, ValueError):
        return d


class DataApiService:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str]):
        self.db, self.me, self.perms = db, me, perms
        self.manage = 'data_api:manage' in perms

    def _require_manage(self):
        if not self.manage:
            raise HTTPException(403, 'You do not have permission to manage Data APIs.')

    @staticmethod
    def _fail(errors: dict, message='Please correct the highlighted fields.'):
        raise HTTPException(422, {'message': message, 'errors': [{'field': k, 'message': v} for k, v in errors.items()]})

    async def _usage(self) -> dict[str, list[dict]]:
        used: dict[str, list[dict]] = {}
        for v in (await self.db.scalars(select(KpiVersion).where(
                KpiVersion.status.in_(('DRAFT', 'SUBMITTED', 'RETURNED', 'APPROVED', 'PUBLISHED'))))).all():
            for op in jl(v.operands, {}).values():
                lst = used.setdefault(op.get('api'), [])
                if not any(x['kpi_code'] == v.kpi_code and x['version_no'] == v.version_no for x in lst):
                    lst.append({'kpi_code': v.kpi_code, 'version_no': v.version_no, 'status': v.status, 'name': v.name})
        return used

    def _out(self, a: DataApi, usage=None):
        return {'id': a.id, 'code': a.code, 'name': a.name, 'description': a.description, 'dataset': a.dataset,
                'dataset_label': DATASETS.get(a.dataset, (None, a.dataset))[1], 'group_by': a.group_by,
                'filters': jl(a.filters, []), 'measures': jl(a.measures, []), 'is_active': a.is_active,
                'endpoint': f'/api/v1/data-apis/{a.code}/data', 'used_by': (usage or {}).get(a.code, []),
                'updated_by': a.updated_by, 'updated_at': a.updated_at.isoformat() if a.updated_at else None}

    async def lookups(self):
        return {'datasets': catalog(), 'aggregations': AGGS, 'filter_ops': FILTER_OPS, 'can_manage': self.manage}

    async def list(self):
        usage = await self._usage()
        rows = (await self.db.scalars(select(DataApi).order_by(DataApi.code))).all()
        return [self._out(a, usage) for a in rows]

    async def by_kpi(self):
        """One row per KPI: the Data API measures its formula reads (its newest live or open version)."""
        apis = {a.code: a for a in (await self.db.scalars(select(DataApi))).all()}
        versions = (await self.db.scalars(select(KpiVersion).order_by(KpiVersion.kpi_code, KpiVersion.version_no))).all()
        pick: dict[str, KpiVersion] = {}
        for v in versions:
            if v.status not in ('PUBLISHED', 'DRAFT', 'RETURNED', 'SUBMITTED', 'APPROVED'):
                continue
            pick[v.kpi_code] = v  # versions come oldest first, so the newest live or open one is kept
        out = []
        for code, v in sorted(pick.items()):
            ops = []
            for name, op in jl(v.operands, {}).items():
                a = apis.get(op.get('api'))
                ops.append({'name': name, 'api': op.get('api'), 'measure': op.get('measure'), 'rollup': op.get('rollup'),
                            'api_active': bool(a and a.is_active), 'api_name': a.name if a else None,
                            'endpoint': f'/api/v1/data-apis/{op.get("api")}/data'})
            out.append({'kpi_code': code, 'name': v.name, 'version_no': v.version_no, 'status': v.status, 'unit': v.unit,
                        'source_mode': v.source_mode, 'parent_code': v.parent_code, 'actual_formula': v.actual_formula,
                        'plan_mode': v.plan_mode, 'plan_formula': v.plan_formula, 'operands': ops})
        return out

    async def get(self, code: str) -> DataApi:
        a = await self.db.scalar(select(DataApi).where(DataApi.code == code))
        if not a:
            raise HTTPException(404, 'Data API not found')
        return a

    async def detail(self, code):
        return self._out(await self.get(code), await self._usage())

    def _clean(self, body: dict, existing: DataApi | None):
        errors = {}
        code = (body.get('code') or (existing.code if existing else '')).strip().lower()
        if not existing and not CODE_RE.match(code):
            errors['code'] = 'Use 3-60 lowercase letters, digits or hyphens (e.g. mi-plan-actual).'
        name = (body.get('name') or '').strip()
        if not name:
            errors['name'] = 'This field is required.'
        filters = body.get('filters') or []
        measures = body.get('measures') or []
        errors.update(validate_api(body.get('dataset'), body.get('group_by') or None, filters, measures))
        if errors:
            self._fail(errors)
        return code, name, filters, measures

    async def _audit(self, action, detail):
        self.db.add(KpiLibraryAudit(actor=self.me.full_name, action=action, detail=detail[:2000]))

    async def create(self, body: dict):
        self._require_manage()
        code, name, filters, measures = self._clean(body, None)
        if await self.db.scalar(select(DataApi.id).where(DataApi.code == code)):
            self._fail({'code': 'A Data API with this code already exists.'})
        a = DataApi(code=code, name=name, description=(body.get('description') or '').strip() or None,
                    dataset=body['dataset'], group_by=body.get('group_by') or None, filters=json.dumps(filters),
                    measures=json.dumps(measures), is_active=True, created_by=self.me.username, updated_by=self.me.username)
        self.db.add(a)
        await self._audit('DATA_API_CREATED', f'{code}: {name}')
        await self.db.commit()
        return await self.detail(code)

    async def update(self, code: str, body: dict):
        self._require_manage()
        a = await self.get(code)
        _, name, filters, measures = self._clean(body, a)
        used = (await self._usage()).get(code, [])
        removed = {m['name'] for m in jl(a.measures, [])} - {m['name'] for m in measures}
        broken = [u for u in used if u['status'] in ('PUBLISHED', 'APPROVED', 'SUBMITTED')]
        if removed and broken:
            self._fail({'measures': f'Measure(s) {", ".join(sorted(removed))} are used by '
                                    f'{", ".join(u["kpi_code"] for u in broken)}. Revise those KPIs first.'})
        a.name, a.description = name, (body.get('description') or '').strip() or None
        a.dataset, a.group_by = body['dataset'], body.get('group_by') or None
        a.filters, a.measures, a.updated_by = json.dumps(filters), json.dumps(measures), self.me.username
        await self._audit('DATA_API_UPDATED', f'{code}: {name}')
        await self.db.commit()
        return await self.detail(code)

    async def set_active(self, code: str, active: bool):
        self._require_manage()
        a = await self.get(code)
        if not active:
            live = [u for u in (await self._usage()).get(code, []) if u['status'] in ('PUBLISHED', 'APPROVED', 'SUBMITTED')]
            if live:
                raise HTTPException(409, 'Used by ' + ', '.join(u['kpi_code'] for u in live) + '; it cannot be deactivated.')
        a.is_active = active
        await self._audit('DATA_API_ACTIVATED' if active else 'DATA_API_DEACTIVATED', code)
        await self.db.commit()
        return await self.detail(code)

    async def preview(self, body: dict, start: str | None, end: str | None):
        errors = validate_api(body.get('dataset'), body.get('group_by') or None, body.get('filters') or [],
                              body.get('measures') or [])
        if errors:
            self._fail(errors)
        rows = await run_api(self.db, body['dataset'], body.get('group_by') or None, body.get('filters') or [],
                             body.get('measures') or [], parse_month(start) if start else None,
                             parse_month(end) if end else None)
        return {'rows': rows}

    async def data(self, code: str, start: str | None, end: str | None, group: str | None):
        a = await self.get(code)
        if not a.is_active:
            raise HTTPException(409, 'This Data API is inactive.')
        rows = await run_api(self.db, a.dataset, a.group_by, jl(a.filters, []), jl(a.measures, []),
                             parse_month(start) if start else None, parse_month(end) if end else None)
        if group:
            rows = [r for r in rows if r['group'] == group]
        return {'api': a.code, 'name': a.name, 'group_by': a.group_by, 'measures': [m['name'] for m in jl(a.measures, [])],
                'rows': rows}

    async def values(self, dataset: str, field: str):
        if dataset not in DATASETS:
            raise HTTPException(404, 'Dataset not found')
        return await distinct_values(self.db, dataset, field)
