from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.core.config import settings
if settings.use_sqlite:
    engine = create_async_engine(settings.database_url)
else:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow)

    # Never wait more than 10 s for a lock (e.g. a bulk reload holding a table): the request fails fast with
    # error 1222, answered as 503 "being reloaded" in app.main, instead of hanging and using up the pool.
    LOCK_TIMEOUT_MS = 10_000

    @event.listens_for(engine.sync_engine, 'connect')
    def _lock_timeout(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f'SET LOCK_TIMEOUT {LOCK_TIMEOUT_MS}')
        cur.close()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
async def get_db():
    async with SessionLocal() as session:
        yield session
