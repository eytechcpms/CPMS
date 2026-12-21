import asyncio
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.management.employees import excel
from app.management.employees.service import EmployeeMasterService
from app.schemas.employee_master import EmployeeMasterIn, StatusChange
from app.services.access_control import Principal, require

router = APIRouter(prefix='/employees', tags=['Employee Master'])
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _svc(db: AsyncSession, p: Principal) -> EmployeeMasterService:
    return EmployeeMasterService(db, p.employee, p.roles)


def _xlsx(content: bytes, name: str) -> Response:
    return Response(content, media_type=XLSX, headers={'Content-Disposition': f'attachment; filename="{name}"'})


@router.get('/lookups')
async def lookups(db: AsyncSession = Depends(get_db), p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    return await _svc(db, p).lookups()


@router.get('/template')
async def template(db: AsyncSession = Depends(get_db), p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    return _xlsx(excel.build_template(await _svc(db, p).lookups()), 'Employee_Master_Template.xlsx')


@router.get('/export')
async def export(status: str = Query('all', pattern='^(all|active|inactive)$'), db: AsyncSession = Depends(get_db),
                 p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    return _xlsx(excel.build_export(await _svc(db, p).export_rows(status)), f'Employee_Master_{status}.xlsx')


@router.get('/imports')
async def import_history(db: AsyncSession = Depends(get_db), p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    return await _svc(db, p).import_history()


@router.post('/import')
async def import_file(
    file: UploadFile = File(...),
    mode: str = Form('upsert', pattern='^(upsert|create_only)$'),
    commit: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    p: Principal = Depends(require('employee:import', 'EMPLOYEES')),
):
    content = await file.read()
    if len(content) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(413, f'File exceeds {settings.max_upload_size_mb} MB')
    rows, errors, warnings = await asyncio.to_thread(excel.parse_upload, file.filename or 'upload', content)
    return await _svc(db, p).import_rows(file.filename or 'upload', rows, errors, warnings, mode=mode, commit=commit)


@router.get('')
async def list_employees(
    q: str | None = None, designation: str | None = None, state_id: str | None = None,
    status: str = Query('all', pattern='^(all|active|inactive)$'), department: str | None = None,
    project: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
    sort_by: str = 'employee_code', sort_dir: str = Query('asc', pattern='^(asc|desc)$'),
    db: AsyncSession = Depends(get_db), p: Principal = Depends(require('employee:read', 'EMPLOYEES')),
):
    return await _svc(db, p).list(q=q, designation=designation, state_id=state_id, status=status,
                                  department=department, project=project, page=page, page_size=page_size,
                                  sort_by=sort_by, sort_dir=sort_dir)


@router.get('/summary')
async def summary(db: AsyncSession = Depends(get_db), p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    """Headcount figures only (Today page): counted in SQL, no employee rows loaded."""
    return await _svc(db, p).summary()


@router.get('/{employee_id}')
async def get_employee(employee_id: str, db: AsyncSession = Depends(get_db),
                       p: Principal = Depends(require('employee:read', 'EMPLOYEES'))):
    return await _svc(db, p).get(employee_id)


@router.post('', status_code=201)
async def create_employee(body: EmployeeMasterIn, db: AsyncSession = Depends(get_db),
                          p: Principal = Depends(require('employee:manage', 'EMPLOYEES'))):
    return await _svc(db, p).create(body.model_dump(exclude={'password'}), body.password)


@router.put('/{employee_id}')
async def update_employee(employee_id: str, body: EmployeeMasterIn, db: AsyncSession = Depends(get_db),
                          p: Principal = Depends(require('employee:manage', 'EMPLOYEES'))):
    return await _svc(db, p).update(employee_id, body.model_dump(exclude={'password'}), body.password)


@router.patch('/{employee_id}/status')
async def change_status(employee_id: str, body: StatusChange, db: AsyncSession = Depends(get_db),
                        p: Principal = Depends(require('employee:manage', 'EMPLOYEES'))):
    return await _svc(db, p).set_status(employee_id, body.is_active)


@router.delete('/{employee_id}', status_code=204)
async def delete_employee(employee_id: str, db: AsyncSession = Depends(get_db),
                          p: Principal = Depends(require('employee:manage', 'EMPLOYEES'))):
    await _svc(db, p).delete(employee_id)
    return Response(status_code=204)
