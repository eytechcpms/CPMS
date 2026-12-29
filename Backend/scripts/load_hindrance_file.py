import asyncio, sys
from app.db.session import SessionLocal
from app.management.installations.uploads import iter_records, _dmy_date
from app.management.installations import hindrance as hind
from app.management.installations.meter_kpis import compute_meter_kpis
async def main(path, tender):
    recs = [x for r in iter_records(path) if (x := hind.record(r, _dmy_date(r.get('Survey Date'))))]
    async with SessionLocal() as db:
        print('responses', len(recs), 'rows', await hind.replace_snapshots(db, tender, recs))
    print(await compute_meter_kpis())
asyncio.run(main(sys.argv[1], sys.argv[2]))
