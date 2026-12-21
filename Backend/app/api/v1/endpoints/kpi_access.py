from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management.kpi_access.service import KpiAccessService
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/kpi-access', tags=['KPI Access Master'])


class MatrixChange(BaseModel):
    designation: str
    kpi_id: str
    granted: bool


class MatrixIn(BaseModel):
    changes: list[MatrixChange] = Field(default_factory=list)


class DefaultsIn(BaseModel):
    defaults: dict[str, str]


class KpiAccessIn(BaseModel):
    kpi_id: str
    mode: str
    remarks: str | None = None


class WeightsIn(BaseModel):
    weights: dict[str, float | None] = Field(default_factory=dict)  # kpi_id -> % (blank = no weight)
    remarks: str | None = None


class TeamViewIn(BaseModel):
    scope: str
    remarks: str | None = None


def svc(db, p: Principal) -> KpiAccessService:
    return KpiAccessService(db, p.employee, p.permissions, p.roles)


ME = Depends(current_principal)


@router.get('/lookups')
async def lookups(db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).lookups()


@router.put('/designations')
async def save_matrix(body: MatrixIn, db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).save_matrix([c.model_dump() for c in body.changes])


@router.put('/team-defaults')
async def save_defaults(body: DefaultsIn, db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).save_team_defaults(body.defaults)


@router.get('/people')
async def people(db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).people()


@router.get('/people/{emp_id}')
async def person(emp_id: str, db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).person(emp_id)


@router.post('/people/{emp_id}/kpis')
async def set_kpi(emp_id: str, body: KpiAccessIn, db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).set_kpi(emp_id, body.kpi_id, body.mode, body.remarks)


@router.put('/people/{emp_id}/weights')
async def set_weights(emp_id: str, body: WeightsIn, db: AsyncSession = Depends(get_db), p: Principal = ME):
    """Weightage (%) of each of the person's KPIs in their score; must total 100, or {} to clear."""
    return await svc(db, p).set_weights(emp_id, body.weights, body.remarks)


@router.put('/people/{emp_id}/team-view')
async def set_team_view(emp_id: str, body: TeamViewIn, db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).set_team_view(emp_id, body.scope, body.remarks)


@router.get('/audit')
async def audit(db: AsyncSession = Depends(get_db), p: Principal = ME):
    return await svc(db, p).audit()
