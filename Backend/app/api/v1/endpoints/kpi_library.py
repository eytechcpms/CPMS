from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.kpi_library.data_apis import DataApiService
from app.management.kpi_library.service import KpiLibraryService
from app.management.kpi_library.upload import KpiUploadService, build_template
from app.services.access_control import Principal, require

router = APIRouter(prefix='/kpi-library', tags=['KPI Library'])
api_router = APIRouter(prefix='/data-apis', tags=['Data APIs'])

READ = Depends(require('kpi_library:read', 'KPI_LIBRARY'))
API_READ = Depends(require('data_api:read', 'KPI_LIBRARY'))


def svc(db, p: Principal) -> KpiLibraryService:
    return KpiLibraryService(db, p.employee, p.permissions, p.roles)


async def _recalc_in_worker(p: Principal, code):
    """The engine run happens in its own process, so the web server stays free for sign-ins and pages."""
    from app.core.offload import run_in_worker
    from app.api.v1.endpoints.installations import drop_caches
    out = await run_in_worker('kpi-library-recalc', employee_id=p.employee.id, permissions=sorted(p.permissions),
                              roles=sorted(p.roles or []), code=code)
    drop_caches()
    return out


def xlsx(data: bytes, name: str) -> Response:
    return Response(data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(name)}"})


class Body(BaseModel):
    model_config = {'extra': 'allow'}


class SubmitIn(BaseModel):
    reviewer_id: str | None = None


class DecisionIn(BaseModel):
    decision: str
    remarks: str | None = None


class LifecycleDecisionIn(BaseModel):
    approve: bool
    remarks: str | None = None


class LockIn(BaseModel):
    period: str
    locked: bool


# ---------------------------------------------------------------- library
@router.get('/lookups')
async def lookups(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).lookups()


@router.get('/kpis')
async def list_kpis(q: str | None = None, status: str | None = None, category: str | None = None,
                    frequency: str | None = None, page: int = 1, page_size: int = 20,
                    sort_by: str | None = None, sort_dir: str = Query('asc', pattern='^(asc|desc)$'),
                    db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).list(q=q, status=status, category=category, frequency=frequency, page=page, page_size=page_size,
                                 sort_by=sort_by, sort_dir=sort_dir)


@router.get('/kpis/export')
async def export(q: str | None = None, status: str | None = None, category: str | None = None,
                 frequency: str | None = None, sort_by: str | None = None, sort_dir: str = Query('asc', pattern='^(asc|desc)$'),
                 db: AsyncSession = Depends(get_db), p: Principal = READ):
    data = await svc(db, p).export(q=q, status=status, category=category, frequency=frequency, sort_by=sort_by, sort_dir=sort_dir)
    return xlsx(data, 'KPI_Library.xlsx')


@router.post('/kpis', status_code=201)
async def create(body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).create_draft(body.model_dump())


@router.get('/kpis/{code}')
async def detail(code: str, version_id: str | None = None, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).detail(code, version_id)


class ActiveIn(BaseModel):
    active: bool


@router.post('/kpis/{code}/active')
async def set_active(code: str, body: ActiveIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).set_active(code, body.active)


@router.delete('/kpis/{code}')
async def delete_kpi(code: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).delete_kpi(code)


@router.post('/kpis/{code}/revisions', status_code=201)
async def revise(code: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).create_revision(code, body.model_dump())


@router.get('/kpis/{code}/compare')
async def compare(code: str, a: str, b: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).compare(code, a, b)


@router.get('/kpis/{code}/dependencies')
async def dependencies(code: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).dependencies(code)


@router.post('/kpis/{code}/lifecycle')
async def request_lifecycle(code: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).request_lifecycle(code, body.model_dump())


@router.post('/kpis/{code}/recalculate')
async def recalc(code: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await _recalc_in_worker(p, code)


@router.post('/recalculate')
async def recalc_all(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await _recalc_in_worker(p, None)


@router.get('/kpis/{code}/change-requests')
async def crs(code: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).change_requests(code)


@router.post('/kpis/{code}/change-requests', status_code=201)
async def raise_cr(code: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).create_change_request(code, body.model_dump())


@router.get('/change-requests')
async def all_crs(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).change_requests()


@router.patch('/change-requests/{cr_id}')
async def resolve_cr(cr_id: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).resolve_change_request(cr_id, body.model_dump())


@router.put('/versions/{version_id}')
async def update(version_id: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).update_draft(version_id, body.model_dump())


@router.delete('/versions/{version_id}')
async def discard(version_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).discard_draft(version_id)


@router.get('/versions/{version_id}/readiness')
async def readiness(version_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    s = svc(db, p)
    return await s.readiness(await s._get(version_id))


@router.get('/versions/{version_id}/preview')
async def preview(version_id: str, start: str | None = None, end: str | None = None,
                  db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).preview(version_id, start, end)


@router.get('/versions/{version_id}/impact')
async def impact(version_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).impact(version_id)


@router.post('/versions/{version_id}/tests', status_code=201)
async def add_test(version_id: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).save_test(version_id, body.model_dump())


@router.put('/versions/{version_id}/tests/{test_id}')
async def edit_test(version_id: str, test_id: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).save_test(version_id, body.model_dump(), test_id)


@router.delete('/versions/{version_id}/tests/{test_id}')
async def delete_test(version_id: str, test_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).delete_test(version_id, test_id)


@router.post('/versions/{version_id}/tests/run')
async def run_tests(version_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).run_tests(version_id)


@router.post('/versions/{version_id}/submit')
async def submit(version_id: str, body: SubmitIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).submit(version_id, body.reviewer_id)


@router.post('/versions/{version_id}/decision')
async def decide(version_id: str, body: DecisionIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).decide(version_id, body.decision, body.remarks)


@router.post('/versions/{version_id}/publish')
async def publish(version_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).publish(version_id)


@router.post('/versions/{version_id}/lifecycle-decision')
async def lifecycle_decision(version_id: str, body: LifecycleDecisionIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).decide_lifecycle(version_id, body.approve, body.remarks)


@router.get('/locks')
async def locks(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).locks()


@router.post('/locks')
async def set_lock(body: LockIn, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await svc(db, p).set_lock(body.period, body.locked)


# ---------------------------------------------------------------- upload
@router.get('/upload/template')
async def template(_: Principal = READ):
    return xlsx(build_template(), 'KPI_Library_Template.xlsx')


@router.get('/upload/batches')
async def batches(db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await KpiUploadService(svc(db, p)).batches()


@router.post('/upload')
async def upload(file: UploadFile = File(...), db: AsyncSession = Depends(get_db), p: Principal = READ):
    content = await file.read(10 * 1024 * 1024 + 1)
    if len(content) > 10 * 1024 * 1024:
        from fastapi import HTTPException
        raise HTTPException(413, 'The file exceeds 10 MB.')
    return await KpiUploadService(svc(db, p)).validate(file.filename or 'upload.xlsx', content)


@router.get('/upload/{batch_id}')
async def batch(batch_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    u = KpiUploadService(svc(db, p))
    return u._out(await u.get(batch_id))


@router.get('/upload/{batch_id}/errors')
async def error_report(batch_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    name, data = await KpiUploadService(svc(db, p)).error_report(batch_id)
    return xlsx(data, name)


@router.post('/upload/{batch_id}/stage')
async def stage(batch_id: str, db: AsyncSession = Depends(get_db), p: Principal = READ):
    return await KpiUploadService(svc(db, p)).stage(batch_id)


# ---------------------------------------------------------------- data APIs
def dsvc(db, p: Principal) -> DataApiService:
    return DataApiService(db, p.employee, p.permissions)


@api_router.get('/lookups')
async def api_lookups(db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).lookups()


@api_router.get('')
async def list_apis(db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).list()


@api_router.get('/by-kpi')
async def apis_by_kpi(db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).by_kpi()


@api_router.post('', status_code=201)
async def create_api(body: Body, db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).create(body.model_dump())


@api_router.post('/preview')
async def preview_api(body: Body, start: str | None = None, end: str | None = None,
                      db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).preview(body.model_dump(), start, end)


@api_router.get('/datasets/{dataset}/values')
async def values(dataset: str, field: str = Query(...), db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).values(dataset, field)


@api_router.get('/{code}')
async def get_api(code: str, db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).detail(code)


@api_router.put('/{code}')
async def update_api(code: str, body: Body, db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).update(code, body.model_dump())


@api_router.patch('/{code}/active')
async def toggle_api(code: str, active: bool, db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).set_active(code, active)


@api_router.get('/{code}/data')
async def api_data(code: str, start: str | None = Query(None, description='YYYY-MM'), end: str | None = Query(None, description='YYYY-MM'),
                   group: str | None = None, db: AsyncSession = Depends(get_db), p: Principal = API_READ):
    return await dsvc(db, p).data(code, start, end, group)
