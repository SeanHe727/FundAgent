"""Deterministic fund metrics over the point-in-time store. No model, no network.

compute(store, fund, as_of) reads only rows with available_at <= as_of. A metric that cannot be
justified has value None, status "missing" and a reason; it is never estimated.

Formulas (changing one means a new version string)
  return_v1    product of daily growth over (base, end] minus 1. NAV funds: nav * split / (previous nav - dividend),
               the convention that reproduces official reports. Money funds: 1 + income per 10,000 / 10,000, every calendar day.
  vol252_v1    sample standard deviation of trading-day returns * sqrt(252)        (NAV funds)
  vol365_v1    sample standard deviation of calendar-day returns * sqrt(365)       (money funds)
  mdd_v1       largest fall from a running peak inside the window, base day included
  recovery_v1  calendar days from the trough of that fall to the first day back at the earlier peak
  excess_v1    fund return minus benchmark return over the same dates (as in fund reports)
Window: end = last available value; base = last value on or before end minus 3/12/36 months
(month-end maps to month-end, as in fund reports).
"""
import bisect
import calendar
import dataclasses as dc
import datetime as dt
import hashlib
import json
import math
import re
import statistics

WINDOWS = {"3m": 3, "1y": 12, "3y": 36}
MAX_STALE_DAYS = 15       # the longest holiday closures leave gaps of up to about 11 days

# Benchmark = daily rebalanced sum of weight * index return, plus deposits at rate/360 (or /365) per calendar day.
# Only benchmarks that reproduce the figures printed in official quarterly reports are listed
# (scripts/verify_metrics.py). since = first date those checks support.
# until = last date the definition is known to hold.
WEALTH = "cbond_新综合_财富_总值"
BENCHMARKS = {
    "006662": dict(text="中债综合财富(1年以下)指数收益率", indices=[("cbond_综合_财富_1年以下", 1.0)], deposits=[], since="2020-09-30", until=None),
    "050027": dict(text="中债信用债总财富指数收益率*90%+1年期定期存款利率(税后)*10%", indices=[("cbond_信用债总_财富_总值", 0.9)], deposits=[(0.1, 0.015, 360)], since="2020-09-30", until=None),
    "000171": dict(text="中债新综合财富指数收益率*90%+沪深300指数收益率*10%", indices=[(WEALTH, 0.9), ("csi_000300", 0.1)], deposits=[], since="2020-09-30", until="2026-09-30"),
    "100038": dict(text="沪深300指数收益率*95%+1.5%(年收益率，按期间折算)", indices=[("csi_000300", 0.95)], deposits=[(1.0, 0.015, 365)], since="2020-06-30", until=None),
    "000009": dict(text="活期存款基准利率*(1-利息税税率)", indices=[], deposits=[(1.0, 0.0035, 360)], since="2020-03-31", until="2026-03-31"),
}


@dc.dataclass(frozen=True)
class Metric:
    id: str
    fund: str
    name: str
    window: str
    as_of: str
    formula: str
    unit: str
    value: float | None
    status: str                    # ok | missing | not_applicable | not_recovered
    reason: str = ""
    base_date: str | None = None
    end_date: str | None = None
    detail: dict = dc.field(default_factory=dict)
    sources: tuple = ()


def months_back(day, n):
    d = dt.date.fromisoformat(day); y, m = divmod(d.year * 12 + d.month - 1 - n, 12); m += 1
    last = calendar.monthrange(y, m)[1]
    eom = d.day == calendar.monthrange(d.year, d.month)[1]
    return dt.date(y, m, last if eom else min(d.day, last)).isoformat()


def _gap(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def _rows(store, dataset, fund, as_of):
    return [(r[0], json.loads(r[1])) for r in store.db.execute(
        "SELECT report_date, payload FROM records WHERE dataset=? AND fund=? AND available_at<=? ORDER BY report_date", (dataset, fund, as_of))]


def _source(dataset, fund, rows):
    """A reference that lets anyone re-select exactly these rows and check them."""
    return dict(dataset=dataset, fund=fund, first=rows[0][0], last=rows[-1][0], rows=len(rows),
                sha256=hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16])


def covered(store, values, day):
    """A money fund may publish a weekend or holiday as one sum with the next entry. True only if `day` is not a trading day and that next entry
    is about as large as all days since the previous entry together (at least 0.6 times the usual daily amount for each of them)."""
    if store.db.execute("SELECT 1 FROM calendar WHERE trade_date=?", (day,)).fetchone(): return False
    known = sorted(values); i = bisect.bisect(known, day)
    if not 0 < i < len(known): return False
    prev, nxt = known[i - 1], known[i]; window = known[max(0, i - 40):i]; near = [values[b] for a, b in zip(window, window[1:]) if _gap(a, b) == 1]
    return bool(near) and values[nxt] >= 0.6 * _gap(prev, nxt) * sorted(near)[len(near) // 2]


def _trading_days(store, after, to):
    return [r[0] for r in store.db.execute("SELECT trade_date FROM calendar WHERE trade_date>? AND trade_date<=? ORDER BY 1", (after, to))]


def dividend_per_share(p):
    m = re.fullmatch(r"每(\d+)份派现金([\d.]+)元", p["每10份分红"])
    if not m:
        raise ValueError(f"unsupported dividend {p}")
    return float(m[2]) / int(m[1])


class Series:
    """Daily growth factors of one fund as known on as_of."""

    def __init__(self, store, fund, as_of):
        self.money = store.db.execute("SELECT 1 FROM records WHERE dataset='money_yield' AND fund=? LIMIT 1", (fund,)).fetchone() is not None
        self.dataset, key = ("money_yield", "每万份收益") if self.money else ("nav", "单位净值")
        self.fund, self.rows = fund, _rows(store, self.dataset, fund, as_of)
        self.values = {d: p.get(key) for d, p in self.rows}
        self.dividends = _rows(store, "dividend", fund, as_of); self.splits = _rows(store, "split", fund, as_of)

    def growth(self, base, end):
        """[(date, factor)] over (base, end]; raises ValueError on a bad value or an action without a NAV."""
        days = [d for d in self.values if base <= d <= end]; vals = [self.values[d] for d in days]
        if any(v is None or not math.isfinite(v) or (not self.money and v <= 0) for v in vals):
            raise ValueError("invalid value in window")
        if self.money:
            return [(d, 1 + v / 10000) for d, v in zip(days[1:], vals[1:])]
        div, split = {}, {}
        for d, p in self.dividends:
            if base < d <= end: div[d] = div.get(d, 0) + dividend_per_share(p)
        for d, p in self.splits:
            if base < d <= end: split[d] = split.get(d, 1) * p["ratio"]
        if lost := (set(div) | set(split)) - set(days):
            raise ValueError(f"no NAV on ex-date {min(lost)}")
        if set(div) & set(split):
            raise ValueError("dividend and split on the same day")
        if any(div.get(d, 0) >= prev for d, prev in zip(days[1:], vals)):
            raise ValueError("dividend not smaller than NAV")
        return [(d, v * split.get(d, 1) / (prev - div.get(d, 0))) for d, v, prev in zip(days[1:], vals[1:], vals)]

    def sources(self, base, end):
        out = [_source(self.dataset, self.fund, [r for r in self.rows if base <= r[0] <= end])]
        for name, rows in (("dividend", self.dividends), ("split", self.splits)):
            if used := [r for r in rows if base < r[0] <= end]: out.append(_source(name, self.fund, used))
        return tuple(out)


def drawdown(base, growth):
    """(max drawdown <= 0, peak date, trough date, recovery date or None)."""
    level = peak = 1.0; peak_day = base; worst = (0.0, base, base, 1.0)
    path = [(base, 1.0)]
    for d, g in growth:
        level *= g; path.append((d, level))
        if level >= peak: peak, peak_day = level, d
        elif level / peak - 1 < worst[0]: worst = (level / peak - 1, peak_day, d, peak)
    value, top, low, need = worst
    back = next((d for d, x in path if d > low and x >= need * (1 - 1e-12)), None) if value < 0 else None
    return value, top, low, back


def benchmark_return(store, spec, base, end, as_of):
    """Benchmark return over (base, end]; raises ValueError when any trading day of any component is missing."""
    if base < spec["since"]:
        raise ValueError(f"benchmark only verified from {spec['since']}")
    if spec["until"] and end > spec["until"]:
        raise ValueError(f"benchmark definition only confirmed until {spec['until']}")
    days = _trading_days(store, base, end); start = store.db.execute("SELECT max(trade_date) FROM calendar WHERE trade_date<=?", (base,)).fetchone()[0]
    series, sources = [], []
    for key, w in spec["indices"]:
        rows = [r for r in _rows(store, "index", key, as_of) if start <= r[0] <= end]; v = {d: p["value"] for d, p in rows}
        if miss := [d for d in [start, *days] if not v.get(d)]:
            raise ValueError(f"index {key} missing {len(miss)} days, first {miss[0]}")
        series.append((w, v)); sources.append(_source("index", key, rows))
    level, prev = 1.0, start
    for d in days:
        r = sum(w * (v[d] / v[prev] - 1) for w, v in series)
        r += sum(w * rate / basis * _gap(max(prev, base), d) for w, rate, basis in spec["deposits"])
        level *= 1 + r; prev = d
    for w, rate, basis in spec["deposits"]:                       # days after the last trading day
        level *= 1 + w * rate / basis * _gap(max(prev, base), end)
    return level - 1, sources


def compute(store, fund, as_of, windows=WINDOWS, benchmarks=None):
    as_of = dt.date.fromisoformat(str(as_of)).isoformat(); spec = (BENCHMARKS if benchmarks is None else benchmarks).get(fund)
    s = Series(store, fund, as_of); out = []
    vol = "vol365_v1" if s.money else "vol252_v1"
    names = (("return", "return_v1", "ratio"), ("volatility", vol, "ratio_per_year"), ("max_drawdown", "mdd_v1", "ratio"),
             ("recovery_days", "recovery_v1", "days"), ("benchmark_return", "benchmark_v1", "ratio"), ("excess_return", "excess_v1", "ratio"))
    for w, months in windows.items():
        def put(name, value=None, status="ok", reason="", **kw):
            _, formula, unit = next(n for n in names if n[0] == name)
            out.append(Metric(f"{fund}.{name}.{w}@{as_of}", fund, name, w, as_of, formula, unit, value, status, reason, **kw))
        def all_missing(reason, only=None, **kw):
            for n in only or [n[0] for n in names]: put(n, status="missing", reason=reason, **kw)
        if not s.values:
            all_missing("no data available on this date"); continue
        end = max(s.values); target = months_back(end, months); earlier = [d for d in s.values if d <= target]
        if _gap(end, as_of) > MAX_STALE_DAYS:
            all_missing(f"last value is {end}, too old", end_date=end); continue
        if not earlier:
            all_missing(f"insufficient history: first value {min(s.values)}, needs {target}", end_date=end); continue
        base = max(earlier); at = dict(base_date=base, end_date=end)
        if _gap(base, target) > MAX_STALE_DAYS:
            all_missing(f"no value near window start {target}", **at); continue
        if s.money:
            need = [(dt.date.fromisoformat(base) + dt.timedelta(days=i)).isoformat() for i in range(1, _gap(base, end) + 1)]
        else:
            need = _trading_days(store, base, end)
        if s.money: need = [d for d in need if d in s.values or not covered(store, s.values, d)]
        if gaps := [d for d in need if d not in s.values]:
            all_missing(f"{len(gaps)} days without a value, first {gaps[0]}", **at); continue
        try:
            g = s.growth(base, end)
        except ValueError as e:
            all_missing(str(e), **at); continue
        at["sources"] = s.sources(base, end); total = math.prod(x for _, x in g) - 1
        put("return", total, **at)
        # Values on non-trading days (year-end) are folded into the next trading day
        daily, acc, wanted = [], 1.0, set(need)
        for d, x in g:
            acc *= x
            if d in wanted: daily.append(acc - 1); acc = 1.0
        put("volatility", statistics.stdev(daily) * math.sqrt(365 if s.money else 252), detail=dict(observations=len(daily)), **at)
        mdd, top, low, back = drawdown(base, g)
        put("max_drawdown", mdd, detail=dict(peak=top, trough=low) if mdd else {}, **at)
        if not mdd:
            put("recovery_days", status="not_applicable", reason="no drawdown in window", **at)
        elif back:
            put("recovery_days", _gap(low, back), detail=dict(trough=low, recovered=back), **at)
        else:
            put("recovery_days", status="not_recovered", reason=f"not recovered by {end}, {_gap(low, end)} days after trough {low}", **at)
        try:
            if not spec: raise ValueError("no verified benchmark series")
            b, src = benchmark_return(store, spec, base, end, as_of)
        except ValueError as e:
            all_missing(str(e), ("benchmark_return", "excess_return"), **at); continue
        put("benchmark_return", b, detail=dict(definition=spec["text"]), **(at | dict(sources=tuple(src))))
        put("excess_return", total - b, **(at | dict(sources=at["sources"] + tuple(src))))
    return out
