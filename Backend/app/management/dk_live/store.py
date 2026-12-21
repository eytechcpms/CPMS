"""Stored DK page data (table dk_page_data): uploads first, then samples; the person's project first, then all.

Reads are served from memory: the whole table index (name, project, source -> row id) and each payload once parsed
are cached, and any upload or delete clears the cache, so a page answer costs microseconds after the first read.
"""
import json
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dk_data import DkPageData

_TTL = 300.0  # seconds; uploads clear the cache at once, this only bounds staleness from other processes
_index: dict | None = None      # (name, tender or None, source) -> id
_index_at = 0.0
_payloads: dict[str, dict] = {}  # id -> parsed payload


def clear_cache() -> None:
    global _index, _payloads
    _index, _payloads = None, {}


async def _load_index(db: AsyncSession) -> dict:
    global _index, _index_at
    if _index is None or time.monotonic() - _index_at > _TTL:
        rows = (await db.execute(select(DkPageData.id, DkPageData.name, DkPageData.tender_no, DkPageData.source))).all()
        _index = {(n, t, s): i for i, n, t, s in rows}
        _index_at = time.monotonic()
        _payloads.clear()
    return _index


async def pick(db: AsyncSession, name: str, tenders: list[str]) -> tuple[str, str] | None:
    """(row id, source) of the best stored answer for a page and the person's projects, or None."""
    idx = await _load_index(db)
    for source in ('UPLOAD', 'SAMPLE'):
        for t in list(tenders or []) + [None]:
            i = idx.get((name, t, source))
            if i:
                return i, source
    return None


async def payload(db: AsyncSession, row_id: str) -> dict | None:
    if row_id not in _payloads:
        text = await db.scalar(select(DkPageData.payload).where(DkPageData.id == row_id))
        if text is None:
            return None
        _payloads[row_id] = json.loads(text)
    return _payloads[row_id]


async def stored(ctx, name: str) -> dict | None:
    """The stored answer of a page for the signed-in person (uploaded, else sample), or None. Do not mutate it."""
    hit = await pick(ctx.db, name, ctx.tenders)
    if not hit:
        return None
    return await payload(ctx.db, hit[0])


async def stored_with_source(ctx, name: str):
    hit = await pick(ctx.db, name, ctx.tenders)
    if not hit:
        return None, None
    return await payload(ctx.db, hit[0]), hit[1]
