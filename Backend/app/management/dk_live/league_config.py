"""League settings (Meter Installation league): the MI Achievement limits of the three classes and the display counts.
Held in the table league_setting, edited by an admin on the League page; the defaults apply until something is saved.

  Leading   MI Achievement >= leading_min          (default 105 %)
  Steady    steady_min <= MI Achievement < leading_min   (default 95 % to 104.99 %)
  Lagging   MI Achievement < steady_min
  MI Achievement = actual MI / planned MI x 100  (GEN_001, installed meters against the month's plan)
"""
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.models.dk_data import LeagueSetting

DEFAULTS = {'leading_min': 105.0, 'steady_min': 95.0, 'top_n': 3, 'page_size': 10}
LIMITS = {'leading_min': (1, 1000), 'steady_min': (0, 1000), 'top_n': (1, 20), 'page_size': (5, 100)}
_ready = False


async def _ensure_table():
    global _ready
    if _ready:
        return
    from app.db.session import engine
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: LeagueSetting.__table__.create(c, checkfirst=True))
    _ready = True


async def load(db) -> dict:
    out = dict(DEFAULTS)
    # before the table exists (it is created on the first save) the defaults apply
    if await db.scalar(text("SELECT OBJECT_ID('dbo.league_setting')")):
        for r in (await db.scalars(select(LeagueSetting))).all():
            if r.key in out:
                out[r.key] = r.value
    out['top_n'], out['page_size'] = int(out['top_n']), int(out['page_size'])
    return out


def classify(pct, cfg: dict) -> str | None:
    if pct is None:
        return None
    return 'leading' if pct >= cfg['leading_min'] else 'steady' if pct >= cfg['steady_min'] else 'lagging'


def validate(values: dict) -> dict:
    out = {}
    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        lo, hi = LIMITS[k]
        try:
            n = float(v)
        except (TypeError, ValueError):
            raise ValueError(f'{k}: a number is needed.')
        if not lo <= n <= hi:
            raise ValueError(f'{k}: between {lo} and {hi}.')
        out[k] = n
    return out


async def save(db, values: dict, by: str) -> dict:
    await _ensure_table()
    new = validate(values)
    cur = await load(db)
    merged = {**cur, **new}
    if merged['steady_min'] >= merged['leading_min']:
        raise ValueError('Steady from must be lower than Leading from.')
    rows = {r.key: r for r in (await db.scalars(select(LeagueSetting))).all()}
    for k, v in new.items():
        r = rows.get(k)
        if r is None:
            db.add(LeagueSetting(key=k, value=v, updated_by=by[:150], updated_at=datetime.now(timezone.utc)))
        else:
            r.value, r.updated_by, r.updated_at = v, by[:150], datetime.now(timezone.utc)
    await db.commit()
    return await load(db)
