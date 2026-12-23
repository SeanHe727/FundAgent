"""Compare the returns printed in every quarterly report with returns computed from the site's own NAV. It finds a wrong share class, a wrong row or a missing table."""
import bisect, calendar, datetime as dt, json
from build_pool100 import series
from build_packets import ROOT, own_class


def month_end(d, back):
    y, m = divmod(d.year * 12 + d.month - 1 - back, 12); return dt.date(y, m + 1, calendar.monthrange(y, m + 1)[1])


if __name__ == "__main__":
    n = bad = 0; cache = {}
    for p in sorted((ROOT / "data/quarterly").glob("*.json")):
        c, q = p.stem.split("_"); r = json.loads(p.read_text()); i = own_class(r, c); got = r["class_returns"][i] if i else r["returns"]
        if c not in cache: s, _ = series(c); cache[c] = sorted((str(a)[:10], float(b)) for a, b in (s.items() if hasattr(s, "items") else s))
        days = [d for d, _ in cache[c]]; end = month_end(dt.date(int(q[:4]), int(q[5]) * 3, 1), 0)
        def at(d): k = bisect.bisect_right(days, str(d)); return cache[c][k - 1][1] if k else None
        for name, months in (("过去三个月", 3), ("过去一年", 12), ("过去三年", 36)):
            a, b, x = at(month_end(end, months)), at(end), got.get(name)
            if not a: continue
            if not x or x["fund"] is None: bad += 1; print(p.stem, name, "not read"); continue
            v = (b / a - 1) * 100; n += 1
            if abs(v - x["fund"]) > 0.06 + 0.002 * abs(v): bad += 1; print(p.stem, name, "report", x["fund"], "site", round(v, 2))
    print("returns compared", n, "problems", bad)
