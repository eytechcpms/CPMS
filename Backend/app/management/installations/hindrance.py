"""Open installation hindrances month by month, from the WC Consumer Exception Form (KPIs GEN_013 and GEN_014).

Rules (one consumer, many responses):
  * only Is Active = 1 responses count;
  * consumer = Consumer Number, else Consumer Meter No, else the Response ID itself;
  * at a cutoff, a consumer is blocked when the LATEST response with Survey Date <= cutoff is an Installation exception;
  * ageing days = cutoff - the consumer's earliest Installation Survey Date up to the cutoff.
A cutoff is the last day of a month (today for the current month). The result is one row per month, area and reason in
hindrance_area (basis 'FILE'), which the 'hindrance' Data API reads.
Not applied: "no successful MI for the same consumer" - the installation data does not hold a Consumer Number.
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import delete

from app.models.meter_sources import HindranceArea

BUCKETS = (('b0_7', 0, 7), ('b8_15', 8, 15), ('b16_30', 16, 30), ('b31_60', 31, 60), ('b_gt60', 61, 10 ** 9))
BAD_NUMBERS = {'', 'null', 'nan', 'na', 'n/a', '-', '0'}


def consumer_key(r: dict) -> str:
    n = (r.get('Consumer Number') or '').strip()
    if n.lower() not in BAD_NUMBERS and len(n) >= 4:
        return n
    m = (r.get('Consumer Meter No') or '').strip()
    return m or 'RESP:' + (r.get('Response ID') or '')


def record(r: dict, survey_date: date | None) -> dict | None:
    """One CSV row as a hindrance record, or None for an inactive row / one without a Survey Date."""
    if (r.get('Is Active') or '1').strip() in ('0', 'false', 'False') or survey_date is None:
        return None
    return {'key': consumer_key(r), 'date': survey_date, 'type': (r.get('WC Consumer Exception Type') or '').strip(),
            'discom': (r.get('Discom') or '').strip()[:30], 'circle': (r.get('Circle Code') or '').strip()[:40],
            'division': (r.get('Division Code') or '').strip()[:40], 'sub': (r.get('Sub-Division Code') or '').strip()[:40],
            'reason': (r.get('Exception Remark') or '').strip()[:120] or 'Not stated'}


def month_cutoffs(first: date, today: date):
    m = date(first.year, first.month, 1)
    while m <= date(today.year, today.month, 1):
        nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        yield m, min(nxt - timedelta(days=1), today)
        m = nxt


def snapshot_rows(tender: str, recs: list[dict], today: date | None = None) -> list[dict]:
    today = today or date.today()
    by_cons: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        by_cons[r['key']].append(r)
    for lst in by_cons.values():
        lst.sort(key=lambda x: x['date'])
    if not by_cons:
        return []
    first = min(l[0]['date'] for l in by_cons.values())
    out = []
    for month, cutoff in month_cutoffs(first, today):
        groups: dict[tuple, dict] = {}
        for lst in by_cons.values():
            seen = [x for x in lst if x['date'] <= cutoff]
            if not seen or seen[-1]['type'] != 'Installation':
                continue
            since = min(x['date'] for x in seen if x['type'] == 'Installation')
            age = (cutoff - since).days
            last = seen[-1]
            g = groups.setdefault((last['discom'], last['circle'], last['division'], last['sub'], last['reason']),
                                  {'n': 0, 'age': 0, 'max': 0, **{b: 0 for b, _, _ in BUCKETS}})
            g['n'] += 1
            g['age'] += age
            g['max'] = max(g['max'], age)
            for b, lo, hi in BUCKETS:
                if lo <= age <= hi:
                    g[b] += 1
        for (discom, circle, division, sub, reason), g in groups.items():
            out.append({'month_start': month, 'cutoff_date': cutoff, 'tender_no': tender, 'discom': discom, 'circle_code': circle,
                        'division_code': division, 'subdivision_code': sub, 'reason': reason, 'blocked_mi': g['n'],
                        'age_meter_days': g['age'], 'max_age_days': g['max'], 'basis': 'FILE',
                        **{b: g[b] for b, _, _ in BUCKETS}})
    return out


async def replace_snapshots(db, tender: str, recs: list[dict], today: date | None = None) -> int:
    """Replace the project's month-by-month snapshots (basis FILE) with the ones worked out from the file."""
    from app.db.session import engine
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: HindranceArea.__table__.create(c, checkfirst=True))
    rows = snapshot_rows(tender, recs, today)
    await db.execute(delete(HindranceArea).where(HindranceArea.tender_no == tender))
    for i in range(0, len(rows), 500):
        db.add_all([HindranceArea(**r) for r in rows[i:i + 500]])
        await db.flush()
    await db.commit()
    return len(rows)
