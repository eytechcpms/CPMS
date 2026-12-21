import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
from sqlalchemy import text
from app.db.session import engine
async def main():
 async with engine.connect() as conn: print('SQL Server test query result:',await conn.scalar(text('SELECT 1')))
 await engine.dispose()
if __name__=='__main__': asyncio.run(main())
