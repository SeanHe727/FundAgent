"""Candidate list and the rule-based control selection. No model. Everything uses values dated before the decision day.

universe  passes(): alive, >= 3 years old, share class >= 0.2 billion yuan at the newest visible quarter, one class per fund, no lock-up
top20     largest whole-fund size per type, at most 2 per company
control   average of three ranks inside the 20: 1-year return, 3-year return, 3-year maximum drawdown.
          Index funds use the same three on the fund divided by its own index: 1- and 3-year difference and the largest shortfall.
"""
import bisect
import datetime as dt
import re

UNIT = re.compile(r"(?:分红：每(\d*)份派现金([\d.]*)元|拆分：每份基金份额(?:折算|分拆)([\d.]*)份)")
TOLERANCE = 0.00012                      # the site rounds its daily growth to 0.01%


def growth(rows):
    """[(day, nav, note, site's own daily growth)] -> ([(day, growth factor)], days that disagree with the site).

    nav * split / (previous nav - dividend), as in the audited reports. When the note leaves out the amount, the site's growth is used.
    """
    out, odd = [], []
    for i, (day, nav, note, site) in enumerate(rows):
        if i == 0: out.append((day, 1.0)); continue
        if note and not (m := UNIT.fullmatch(note)): raise ValueError(f"unknown corporate action on {day}: {note}")
        if note and not (m[2] or m[3]):
            if site is None: raise ValueError(f"{day}: neither an amount nor a daily growth")
            out.append((day, 1 + site)); continue
        cash, split = (float(m[2] or 0) / float(m[1] or 1), float(m[3] or 1)) if note else (0.0, 1.0)
        g = nav * split / (rows[i - 1][1] - cash); out.append((day, g))
        if site is not None and abs(g - 1 - site) > TOLERANCE: odd.append((day, round(g - 1, 5), site))
    return out, odd


def levels(factors):
    x, out = 1.0, []
    for day, g in factors: x *= g; out.append((day, x))
    return out


def back(day, years):
    d = dt.date.fromisoformat(day)
    try: return d.replace(year=d.year - years).isoformat()
    except ValueError: return d.replace(year=d.year - years, day=28).isoformat()


def window(series, day, years):
    """Values from the last one on or before (end - years) up to the last one before `day`. None if history is too short."""
    days = [d for d, _ in series]; end = bisect.bisect_left(days, day)
    if not end: return None
    start = bisect.bisect_right(days, back(days[end - 1], years)) - 1
    return series[start:end] if start >= 0 else None


def total_return(w): return w[-1][1] / w[0][1] - 1


def drawdown(w):
    peak, worst = 0.0, 0.0
    for _, x in w: peak = max(peak, x); worst = min(worst, x / peak - 1)
    return worst


def relative(series, index):
    """Fund level divided by index level on days both have."""
    ix = dict(index); return [(d, x / ix[d]) for d, x in series if d in ix]


def largest(rows, n=20, per_company=2):
    """rows: dicts with size and company. An unknown company counts as its own."""
    out, used = [], {}
    for r in sorted(rows, key=lambda r: (-r["size"], r["code"])):
        k = r["company"] or r["code"]
        if used.get(k, 0) < per_company and len(out) < n: used[k] = used.get(k, 0) + 1; out.append(r)
    return out


def ranks(values):
    """1 = highest; equal values share the average rank."""
    s = sorted(values, reverse=True); return [s.index(v) + (s.count(v) + 1) / 2 for v in values]


def control(rows, n=10):
    """Adds `score` (average rank, lower is better) and returns the best n; ties go to the larger fund."""
    parts = [ranks([round(r[k], 8) for r in rows]) for k in ("r1", "r3", "dd3")]
    for r, *p in zip(rows, *parts): r["score"] = sum(p) / 3
    return sorted(rows, key=lambda r: (r["score"], -r["size"], r["code"]))[:n]
