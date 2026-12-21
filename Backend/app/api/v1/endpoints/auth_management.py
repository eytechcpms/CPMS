from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.schemas.auth import LoginRequest, TokenResponse, UserProfile, DirectoryEmployeeItem, RefreshRequest
from app.management.auth.service import AuthManagementService
from app.services.access_control import current_principal, Principal

router = APIRouter(prefix='/auth', tags=['Auth Management'])


@router.post('/login', response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    return await AuthManagementService(db).login(body.username, body.password)


@router.post('/refresh', response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """Swap a refresh token for a new access token (5 h) and a new refresh token; the old one stops working."""
    return await AuthManagementService(db).refresh(body.refresh_token)


@router.post('/logout')
async def logout(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    return await AuthManagementService(db).logout(body.refresh_token)


@router.get('/me', response_model=UserProfile)
async def get_me(p: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    return await AuthManagementService(db).get_current_user_profile(p.employee.id)


@router.get('/directory', response_model=list[DirectoryEmployeeItem])
async def get_directory(limit: int = 10, offset: int = 0, q: str | None = None, db: AsyncSession = Depends(get_db),
                        p: Principal = Depends(current_principal)):
    """Active employees, a page at a time (limit <= 200, default 10) with an optional name / code search. Needs a
    signed-in user (it used to be open to anyone and built every employee's full profile - ~50 s)."""
    return await AuthManagementService(db).get_directory(min(max(limit, 1), 200), max(offset, 0), q)
