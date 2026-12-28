"""The DK pages' data, from this database only.

GET    /dk/<name>              one page's answer for the signed-in person: a live builder (app/management/dk_live)
                               when there is one, else the stored answer (dk_page_data: upload, else sample),
                               else 404 NOT_CONNECTED. Answers are cached in memory per person for a short time.
GET    /dk-data                stored page data the person may manage (admin: all; others: their projects)
GET    /dk-data/item           download one stored answer (?name=&tender_no=)
PUT    /dk-data/item           upload / replace one answer {name, tender_no, payload, notes}
DELETE /dk-data/item           remove an upload (?name=&tender_no=); the sample shows again

Who may upload: admins (and anyone with dk_data:manage) any page, any project; everyone else only the field pages
(FIELD_PAGES) and only for the projects of the areas they own.
"""
import json
import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.management import dk_live
from app.management.dk_live import store
from app.management.dk_live.ctx import make_ctx
from app.models.dk_data import DkPageData
from app.services.access_control import Principal, current_principal

router = APIRouter(prefix='/dk', tags=['DK pages (live)'])
data_router = APIRouter(prefix='/dk-data', tags=['DK page data (uploads)'])

FIELD_PAGES = ('forward', 'hindrances', 'hindrances-areas', 'hindrances-summary', 'hindrances-review',
               'recognition', 'practices', 'money')
NAME_RX = re.compile(r'^[a-z0-9][a-z0-9/_\-]{0,119}$')
MAX_BYTES = 5 * 1024 * 1024
_TTL = 900.0 # data changes with the daily upload; uploads here clear the cache at once
_answers: dict[tuple[str, str], tuple[float, object]] = {}  # (employee id, name) -> (time, answer)


# Heavy pages built ahead in the background on a person's first DK request, so that opening them is a cache hit.
PREWARM = ('scoreboard/month', 'centre/month', 'briefing', 'view/month/all', 'view/week/all', 'view/day/all',
           'view/quarter/all', 'view/ytd/all', 'year', 'team', 'people', 'forward', 'league/CI', 'scorecards/CI')
_warming: dict[str, float] = {}  # employee id -> when the last warm-up started


_AT_RX = re.compile(r'^(?P<name>.+)/at-(?P<on>\d{4}-\d{2}-\d{2})$')


async def _build(db: AsyncSession, p: Principal, name: str):
    ctx = await make_ctx(db, p)
    # `<name>/at-YYYY-MM-DD` (the period stepper on the DK pages): read the page as on that day, so a past month,
    # week, quarter or year is read to its last day. Never later than today.
    at = _AT_RX.match(name)
    if at:
        from datetime import date as _date
        try:
            ctx.today = min(_date.fromisoformat(at['on']), _date.today())
        except ValueError:
            pass
        name = at['name']
    fn, args = dk_live.find(name)
    if fn is not None:
        return await fn(ctx, **args)
    data, source = await store.stored_with_source(ctx, name)
    if data is None:
        raise HTTPException(404, 'NOT_CONNECTED: This page is not connected to data in the system yet.')
    return {**data, '_source': 'uploaded' if source == 'UPLOAD' else 'sample'} if isinstance(data, dict) else data


async def _warm(p: Principal) -> None:
    """Build the person's heavy pages one after another (one connection, so other requests are not crowded out)."""
    import asyncio
    from app.db.session import SessionLocal
    await asyncio.sleep(0.5)  # let the request that started it answer first
    try:
        async with SessionLocal() as db:
            for name in PREWARM:
                key = (p.employee.id, name)
                hit = _answers.get(key)
                if hit and time.perf_counter() - hit[0] < _TTL - 30:
                    continue
                try:
                    _answers[key] = (time.perf_counter(), await _build(db, p, name))
                except Exception:  # a page that fails here is simply built when it is opened
                    await db.rollback()
    except Exception:
        pass


def _start_warm(p: Principal) -> None:
    import asyncio
    if (p.employee.designation_code or '').upper() == 'INSTALLER':
        return  # an installer opens one light page; no heavy pages to build ahead
    now = time.perf_counter()
    if now - _warming.get(p.employee.id, -1e9) < _TTL - 30:
        return
    _warming[p.employee.id] = now
    asyncio.get_running_loop().create_task(_warm(p))


def _is_admin(p: Principal) -> bool:
    return bool({'*', 'dk_data:manage'} & set(p.permissions)) or bool({'ADMIN', 'FUNCTIONAL_ADMIN'} & set(p.roles or ()))


class LeagueCfgIn(BaseModel):
    leading_min: float | None = None
    steady_min: float | None = None
    top_n: int | None = None
    page_size: int | None = None


@data_router.get('/league-config')
async def get_league_config(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    from app.management.dk_live import league_config as LC
    return {'config': await LC.load(db), 'canEdit': _is_admin(p)}


@data_router.put('/league-config')
async def put_league_config(body: LeagueCfgIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    """Admin only: the MI Achievement limits of Leading / Steady / Lagging and the league's display counts."""
    from app.management.dk_live import league_config as LC
    if not _is_admin(p):
        raise HTTPException(403, 'Only an admin can change the league settings.')
    try:
        cfg = await LC.save(db, {k: v for k, v in body.model_dump().items() if v is not None},
                            f'{p.employee.full_name} ({p.employee.employee_code})')
    except ValueError as e:
        raise HTTPException(422, str(e))
    clear_answers()
    return {'saved': True, 'config': cfg}


@router.get('/{name:path}')
async def dk_page(name: str, response: Response, db: AsyncSession = Depends(get_db),
                  p: Principal = Depends(current_principal)):
    t0 = time.perf_counter()
    name = name.strip('/').removesuffix('.json')
    key = (p.employee.id, name)
    _start_warm(p)
    hit = _answers.get(key)
    if hit and time.perf_counter() - hit[0] < _TTL:
        response.headers['Server-Timing'] = f'cache;dur={(time.perf_counter() - t0) * 1000:.1f}'
        return hit[1]
    answer = await _build(db, p, name)
    if len(_answers) > 5000:
        _answers.clear()
        _warming.clear()
    _answers[key] = (time.perf_counter(), answer)
    response.headers['Server-Timing'] = f'build;dur={(time.perf_counter() - t0) * 1000:.1f}'
    return answer


def clear_answers() -> None:
    _answers.clear()
    _warming.clear()
    store.clear_cache()


# ---------- uploads ----------

class ItemIn(BaseModel):
    name: str
    tender_no: str | None = None
    payload: dict | list
    notes: str | None = None


async def _may_edit(db: AsyncSession, p: Principal, name: str, tender_no: str | None) -> None:
    if not NAME_RX.match(name or ''):
        raise HTTPException(422, 'Name: lower-case letters, digits, "/", "-" or "_" only.')
    if _is_admin(p):
        return
    if name.split('/')[0] not in FIELD_PAGES:
        raise HTTPException(403, 'Only an admin can upload data for this page.')
    if not tender_no:
        raise HTTPException(403, 'Choose your project: only an admin can upload data for every project.')
    ctx = await make_ctx(db, p)
    if not any(o.level == 'PROJECT' and o.tender_no == tender_no for o in ctx.owned):
        raise HTTPException(403, 'You can upload data only for a project you lead (CPM / SH).')


@data_router.get('')
async def list_data(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    admin = _is_admin(p)
    ctx = await make_ctx(db, p)
    q = select(DkPageData.name, DkPageData.tender_no, DkPageData.source, DkPageData.size_bytes,
               DkPageData.uploaded_by, DkPageData.notes, DkPageData.updated_at).order_by(DkPageData.name, DkPageData.tender_no)
    rows = (await db.execute(q)).all()
    out = []
    for n, t, s, size, by, notes, at in rows:
        if not admin and (n.split('/')[0] not in FIELD_PAGES or (t is not None and t not in ctx.tenders)):
            continue
        out.append({'name': n, 'tender_no': t, 'source': s, 'size': size, 'uploaded_by': by, 'notes': notes,
                    'updated_at': at.isoformat() if at else None})
    led = sorted({o.tender_no for o in ctx.owned if o.level == 'PROJECT'})
    return {'admin': admin, 'field_pages': list(FIELD_PAGES), 'projects': ctx.tenders if admin else led, 'items': out}


@data_router.get('/item')
async def get_item(name: str, tender_no: str | None = None, db: AsyncSession = Depends(get_db),
                   p: Principal = Depends(current_principal)):
    ctx = await make_ctx(db, p)
    if not _is_admin(p) and tender_no and tender_no not in ctx.tenders:
        raise HTTPException(403, 'Not your project.')
    rows = (await db.scalars(select(DkPageData).where(DkPageData.name == name, DkPageData.tender_no == tender_no if tender_no else DkPageData.tender_no.is_(None)))).all()
    row = next((r for r in rows if r.source == 'UPLOAD'), None) or next(iter(rows), None)
    if row is None and tender_no:  # nothing for the project yet: start from the all-projects answer
        rows = (await db.scalars(select(DkPageData).where(DkPageData.name == name, DkPageData.tender_no.is_(None)))).all()
        row = next((r for r in rows if r.source == 'UPLOAD'), None) or next(iter(rows), None)
    if row is None:
        raise HTTPException(404, 'No stored data for this page yet.')
    return {'name': row.name, 'tender_no': row.tender_no, 'source': row.source, 'payload': json.loads(row.payload)}


@data_router.put('/item')
async def put_item(body: ItemIn, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    name = body.name.strip('/').removesuffix('.json').lower()
    tender = (body.tender_no or '').strip() or None
    await _may_edit(db, p, name, tender)
    text = json.dumps(body.payload, ensure_ascii=False, separators=(',', ':'))
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise HTTPException(413, 'The file is larger than 5 MB.')
    cond = [DkPageData.name == name, DkPageData.source == 'UPLOAD',
            DkPageData.tender_no == tender if tender else DkPageData.tender_no.is_(None)]
    row = await db.scalar(select(DkPageData).where(*cond))
    if row is None:
        row = DkPageData(name=name, tender_no=tender, source='UPLOAD')
        db.add(row)
    row.payload, row.size_bytes = text, len(text.encode('utf-8'))
    row.uploaded_by = f'{p.employee.full_name} ({p.employee.employee_code})'
    row.notes = (body.notes or '')[:500] or None
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    clear_answers()
    return {'saved': True, 'name': name, 'tender_no': tender, 'size': row.size_bytes}


@data_router.delete('/item')
async def delete_item(name: str, tender_no: str | None = None, db: AsyncSession = Depends(get_db),
                      p: Principal = Depends(current_principal)):
    await _may_edit(db, p, name, tender_no)
    res = await db.execute(delete(DkPageData).where(
        DkPageData.name == name, DkPageData.source == 'UPLOAD',
        DkPageData.tender_no == tender_no if tender_no else DkPageData.tender_no.is_(None)))
    await db.commit()
    clear_answers()
    return {'deleted': res.rowcount or 0}
