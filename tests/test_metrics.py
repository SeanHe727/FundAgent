"""Hand-computed metric cases on a synthetic calendar of 2024-2025 weekdays, plus checks on the real database."""
import datetime as dt
import math
import pathlib
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store
from investment_agent.metrics import compute, drawdown, months_back

DB = ROOT / "data" / "fund_pit.sqlite"
W = {"3m": 3}


def world(changes, start="2025-01-01", end="2025-04-30", skip=(), dividends=(), splits=(), index=None):
    """NAV is 1.0 until changed; changes = {date: new NAV}."""
    s = Store(); s.set_calendar([d.date() for d in pd.bdate_range("2024-01-01", "2025-12-31")]); nav = 1.0
    for d in pd.bdate_range(start, end):
        d = str(d.date()); nav = changes.get(d, nav)
        if d not in skip: s.add("nav", "F", d, "", {"单位净值": nav}, d, "assumed")
        s.add("index", "I", d, "", {"value": (index or {}).get(d, 100.0)}, d, "assumed")
    for ex, per10 in dividends: s.add("dividend", "F", ex, "", {"每10份分红": f"每10份派现金{per10}元"}, ex, "assumed")
    for ex, r in splits: s.add("split", "F", ex, "", {"ratio": r}, ex, "assumed")
    return s


def get(store, as_of="2025-05-01", **kw):
    return {m.name: m for m in compute(store, "F", as_of, W, **kw)}


@pytest.mark.parametrize("day,n,want", [("2025-09-30", 3, "2025-06-30"), ("2025-06-30", 3, "2025-03-31"), ("2025-10-28", 12, "2024-10-28"),
                                        ("2025-05-30", 3, "2025-02-28"), ("2024-02-29", 12, "2023-02-28"), ("2025-01-15", 3, "2024-10-15")])
def test_window_start(day, n, want):
    assert months_back(day, n) == want


def test_return_drawdown_and_recovery():
    # Window 01-31..04-30. 1.00 -> 1.10 (02-10) -> 0.99 (02-20) -> 1.10 (03-12) -> 1.21 (04-01)
    m = get(world({"2025-02-10": 1.10, "2025-02-20": 0.99, "2025-03-12": 1.10, "2025-04-01": 1.21}))
    assert (m["return"].base_date, m["return"].end_date) == ("2025-01-31", "2025-04-30")
    assert m["return"].value == pytest.approx(0.21)
    assert m["max_drawdown"].value == pytest.approx(-0.10) and m["max_drawdown"].detail == {"peak": "2025-02-19", "trough": "2025-02-20"}
    assert m["recovery_days"].value == 20                                      # 02-20 to 03-12


def test_volatility():
    # 63 trading-day returns after 01-31: one +10%, one -10%, 61 zeros. Mean 0; sample variance 0.02/62
    m = get(world({"2025-02-10": 1.10, "2025-02-20": 0.99}))["volatility"]
    assert m.detail["observations"] == 63 and m.value == pytest.approx(math.sqrt(0.02 / 62 * 252)) and m.formula == "vol252_v1"


def test_dividend_and_split_are_not_losses():
    # Ex-date 02-10: NAV 1.00 -> 0.95 with 0.05 paid: 0.95/(1.00-0.05) = 1. Split 2-for-1 on 03-10: 0.95 -> 0.475
    m = get(world({"2025-02-10": 0.95, "2025-03-10": 0.475}, dividends=[("2025-02-10", "0.5000")], splits=[("2025-03-10", 2)]))
    assert m["return"].value == pytest.approx(0) and m["max_drawdown"].value == pytest.approx(0)
    assert [s["dataset"] for s in m["return"].sources] == ["nav", "dividend", "split"]


def test_dividend_reinvested_grows():
    # 1.00 -> ex-date NAV 0.95 -> 1.045: 1 * 1.1
    assert get(world({"2025-02-10": 0.95, "2025-02-11": 1.045}, dividends=[("2025-02-10", "0.5000")]))["return"].value == pytest.approx(0.10)


def test_not_recovered():
    m = get(world({"2025-04-01": 0.9}))
    assert m["max_drawdown"].value == pytest.approx(-0.1) and m["recovery_days"].status == "not_recovered" and m["recovery_days"].value is None


def test_money_fund():
    # 1.0 per 10,000 every calendar day, 01-31..04-30 = 89 days compounded
    s = Store(); s.set_calendar([d.date() for d in pd.bdate_range("2024-01-01", "2025-12-31")])
    for d in pd.date_range("2025-01-01", "2025-04-30"): s.add("money_yield", "F", str(d.date()), "", {"每万份收益": 1.0}, str(d.date()), "assumed")
    m = get(s)
    assert m["return"].value == pytest.approx(1.0001 ** 89 - 1) and m["volatility"].value == pytest.approx(0, abs=1e-12)
    assert m["volatility"].formula == "vol365_v1" and m["recovery_days"].status == "not_applicable"
    s.db.execute("DELETE FROM records WHERE report_date='2025-03-08'")          # a Saturday
    assert get(s)["return"].reason == "1 days without a value, first 2025-03-08"


@pytest.mark.parametrize("kw,as_of,reason", [
    (dict(start="2025-02-03"), "2025-05-01", "insufficient history"), (dict(skip=("2025-03-10",)), "2025-05-01", "1 days without a value, first 2025-03-10"),
    ({}, "2025-07-01", "too old"), ({}, "2025-01-01", "no data"), (dict(changes={"2025-03-10": 0.0}), "2025-05-01", "invalid value")])
def test_missing_never_a_number(kw, as_of, reason):
    m = get(world(**({"changes": {}} | kw)), as_of)
    assert len(m) == 6 and all(x.value is None and x.status == "missing" and reason in x.reason for x in m.values())


def spec(**kw):
    return {"F": dict(text="t", indices=[("I", 0.5)], deposits=[(0.5, 0.036, 360)], since="2025-01-01", until=None) | kw}


def test_benchmark():
    # Index +10% on 02-10 only, weight 50%. Deposit 3.6%/360 * 50% = 0.00005 per calendar day, 89 days
    idx = {str(d.date()): 110.0 for d in pd.bdate_range("2025-02-10", "2025-04-30")}
    m = get(world({"2025-04-01": 1.2}, index=idx), benchmarks=spec()); want = 1.0
    for a, b in zip(pd.bdate_range("2025-01-31", "2025-04-30"), pd.bdate_range("2025-02-03", "2025-04-30")):
        want *= 1 + 0.00005 * (b - a).days + (0.05 if str(b.date()) == "2025-02-10" else 0)
    assert m["benchmark_return"].value == pytest.approx(want - 1) and m["excess_return"].value == pytest.approx(0.2 - want + 1)


def test_benchmark_missing_when_not_justified():
    s = world({})
    assert get(s, benchmarks={})["excess_return"].reason == "no verified benchmark series"
    assert "only verified from" in get(s, benchmarks=spec(since="2025-02-01"))["excess_return"].reason
    assert "only confirmed until" in get(s, benchmarks=spec(until="2025-04-01"))["excess_return"].reason
    s.db.execute("DELETE FROM records WHERE dataset='index' AND report_date='2025-03-10'"); m = get(s, benchmarks=spec())
    assert "missing 1 days" in m["excess_return"].reason and m["excess_return"].value is None and m["return"].status == "ok"


def test_drawdown_ignores_later_smaller_fall():
    assert drawdown("d0", [("d1", 0.8), ("d2", 1.25), ("d3", 0.9)]) == (pytest.approx(-0.2), "d0", "d1", "d2")


@pytest.fixture(scope="module")
def real():
    if not DB.exists(): pytest.skip("run scripts/load_db.py first")
    return Store(DB)


def test_no_future_data(real):
    """Deleting or corrupting everything not yet available must not change any metric."""
    for fund, day in (("006662", "2025-10-29"), ("000009", "2025-01-15"), ("100038", "2022-06-15")):
        s = Store(); real.db.backup(s.db); before = compute(s, fund, day)
        s.db.execute("UPDATE records SET payload='{\"单位净值\": 99, \"每万份收益\": 99, \"value\": 99}' WHERE available_at > ?", (day,))
        assert compute(s, fund, day) == before
        s.db.execute("DELETE FROM records WHERE available_at > ? OR available_at IS NULL", (day,))
        assert compute(s, fund, day) == before and any(m.status == "ok" for m in before)
        assert all(m.end_date < day for m in before if m.end_date)


# fund, day whose last value is the quarter end, window, fund return %, benchmark % as printed in the 2025 Q3 reports
@pytest.mark.parametrize("fund,window,ret,bench,dp", [
    ("006662", "3m", 0.36, 0.38, 2), ("006662", "1y", 1.73, 1.83, 2), ("006662", "3y", 6.78, 6.78, 2),
    ("050027", "3m", -1.05, 0.00, 2), ("050027", "1y", 2.12, 2.55, 2), ("050027", "3y", 9.16, 9.64, 2),
    ("000171", "3m", 3.51, 0.83, 2), ("000171", "1y", 7.28, 4.27, 2), ("000171", "3y", 15.64, 14.20, 2),
    ("100038", "3m", 15.28, 17.39, 2), ("100038", "1y", 14.71, 16.50, 2), ("100038", "3y", 25.75, 26.59, 2),
    ("000009", "3m", 0.2879, 0.0895, 4), ("000009", "1y", 1.3088, 0.3555, 4), ("000009", "3y", 4.9986, 1.0712, 4)])
def test_matches_official_reports(real, fund, window, ret, bench, dp):
    s = Store(); real.db.backup(s.db)                                          # cut holiday income after the quarter end
    s.db.execute("DELETE FROM records WHERE dataset='money_yield' AND report_date>'2025-09-30'")
    m = {(x.name, x.window): x for x in compute(s, fund, "2025-10-09")}
    assert m["return", window].end_date == "2025-09-30"
    assert m["return", window].value * 100 == pytest.approx(ret, abs=0.0051 if dp == 2 else 0.000051)
    assert m["benchmark_return", window].value * 100 == pytest.approx(bench, abs=0.0095 if dp == 2 else 0.000051)


def test_money_volatility_uses_calendar_days():
    # 89 calendar-day returns, alternating 0 and 0.0002 (45 zeros, 44 non-zero, starting with 0 on 02-01)
    s = Store(); s.set_calendar([d.date() for d in pd.bdate_range("2024-01-01", "2025-12-31")]); n = 0
    for d in pd.date_range("2025-01-01", "2025-04-30"):
        after = d > pd.Timestamp("2025-01-31"); s.add("money_yield", "F", str(d.date()), "", {"每万份收益": 2.0 * (n % 2) if after else 0.0}, str(d.date()), "assumed"); n += after
    m = get(s)["volatility"]; var = 0.0002 ** 2 * 45 * 44 / 89 / 88
    assert m.detail["observations"] == 89 and m.value == pytest.approx(math.sqrt(var * 365))


def test_value_on_non_trading_day_is_folded_into_next():
    # An extra NAV on Saturday 03-08 splits one +10% move in two; volatility must equal the single-move case
    one = world({"2025-03-10": 1.1}); two = world({"2025-03-10": 1.1}); two.add("nav", "F", "2025-03-08", "", {"单位净值": 1.05}, "2025-03-08", "assumed")
    a, b = get(one), get(two); assert b["volatility"].detail == a["volatility"].detail and b["volatility"].value == pytest.approx(a["volatility"].value)
    assert b["return"].value == pytest.approx(0.1)
