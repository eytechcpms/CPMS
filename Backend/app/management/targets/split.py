"""Split a CPM's meter-installation target (GEN_001) among the CIs under them. Used by Plan and target setting."""


def split(total: float, shares: list[float | None]) -> list[int]:
    """Whole numbers that add up to `total`, in proportion to `shares` (equal when no share is positive)."""
    n = len(shares)
    if not n:
        return []
    total = int(round(total))
    w = [max(float(s or 0), 0.0) for s in shares]
    s = sum(w)
    if s <= 0:
        w, s = [1.0] * n, float(n)
    raw = [total * x / s for x in w]
    out = [int(r) for r in raw]
    for i in sorted(range(n), key=lambda i: raw[i] - out[i], reverse=True)[: total - sum(out)]:
        out[i] += 1
    return out
