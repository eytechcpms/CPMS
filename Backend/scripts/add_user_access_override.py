"""Create the table for personal access exceptions (Module Access Master > Effective Access by User).

    python scripts/add_user_access_override.py

Safe to run again: only creates the table when it is missing.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.module_access import UserAccessOverride  # noqa: E402


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: UserAccessOverride.__table__.create(c, checkfirst=True))
    await engine.dispose()
    print('user_access_override table is ready')


asyncio.run(main())
