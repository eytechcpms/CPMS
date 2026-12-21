import sys
import os
import subprocess
import sqlite3
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# This script targets SQLite; env vars take precedence over .env in pydantic-settings.
os.environ['USE_SQLITE'] = 'true'

print(f'SQLite engine available (v{sqlite3.sqlite_version})')
try:
    import aiosqlite  # noqa: F401
except ImportError:
    print('aiosqlite missing, installing...')
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'aiosqlite'])

import asyncio
from app.db.base import Base
from app.db.session import engine
from app.core.config import settings
from app.models import *
async def main():
 async with engine.begin() as conn: await conn.run_sync(Base.metadata.create_all)
 await engine.dispose(); print(f'Tables created in {Path(settings.sqlite_path).resolve()}: {", ".join(Base.metadata.tables)}')
if __name__=='__main__': asyncio.run(main())
