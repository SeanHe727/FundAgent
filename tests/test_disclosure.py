import datetime as dt
import pathlib
import sqlite3
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from investment_agent import holdings
from investment_agent.disclosure import Store, holding_published_at, parse_report_title, report_dates

DB = ROOT / "data" / "fund_pit.sqlite"
DATES = {(2025, "Q2"): "2025-07-21", (2025, "H1"): "2025-08-30", (2025, "Q3"): "2025-10-28"}


def weekdays(a, b, closed=()):
    return [d.date() for d in pd.bdate_range(a, b) if str(d.date()) not in closed]


@pytest.fixture
def store():
    s = Store()
    s.set_calendar(weekdays("2025-01-01", "2025-12-31", {"2025-10-01", "2025-10-02", "2025-10-03", "2025-10-06", "2025-10-07", "2025-10-08"}))
    return s


def rows(n, w=1.0):
    return [dict(code=f"{i:06d}", name=f"s{i}", weight=round(w - i / 1000, 4), value=1.0) for i in range(n)]


@pytest.mark.parametrize("title,want", [
    ("X基金2025年第3季度报告", (2025, "Q3")), ("X基金二0二五年第2季度报告", (2025, "Q2")),
    ("X基金二〇二五年第四季度报告", (2025, "Q4")), ("X基金2025年中期报告", (2025, "H1")),
    ("X基金2019年半年度报告", (2019, "H1")), ("X基金2025年年度报告", (2025, "FY")), ("X基金2025年度报告", (2025, "FY")),
    ("X基金2025年中期报告摘要", None), ("X基金季度报告提示性公告", None), ("旗下基金2023年12月31日净值公告", None)])
def test_titles(title, want):
    assert parse_report_title(title) == want


def test_correction_uses_later_date():
    assert report_dates([("A2025年第3季度报告", "2025-10-28"), ("A2025年第3季度报告(更正)", "2025-11-05")]) == {(2025, "Q3"): "2025-11-05"}


@pytest.mark.parametrize("kind,q,rank,want", [
    ("stock", 2, 10, "2025-07-21"), ("stock", 2, 11, "2025-08-30"), ("stock", 3, 10, "2025-10-28"), ("stock", 3, 11, None),
    ("bond", 3, 5, "2025-10-28"), ("bond", 3, 6, None), ("bond", 2, 6, None), ("stock", 4, 11, None), ("stock", 1, 1, None)])
def test_holding_rule(kind, q, rank, want):
    assert holding_published_at(kind, 2025, q, rank, DATES) == want


def test_only_individually_confirmed_bonds_are_released(store):
    assert holding_published_at("bond", 2025, 3, 6, DATES, confirmed=True) == "2025-10-28"
    assert holding_published_at("stock", 2025, 3, 11, DATES, confirmed=True) is None
    store.add_holdings("f", "bond", 2025, 3, rows(8), DATES, confirmed={"000006"})
    assert [r["item"] for r in store.as_of("2025-10-29")] == ["000000", "000001", "000002", "000003", "000004", "000006"]


def test_available_is_next_trading_day(store):
    assert store.next_trading_day("2025-10-28") == "2025-10-29"
    assert store.next_trading_day("2025-08-30") == "2025-09-01"   # Saturday
    assert store.next_trading_day("2025-09-30") == "2025-10-09"   # holiday
    assert store.next_trading_day("2025-12-31") is None           # end of calendar
    assert store.next_trading_day("2020-01-01") is None           # before calendar


def test_unknown_or_uncovered_dates_are_never_available(store):
    store.add("x", "f", "2025-03-31", "a", {}, None, "announced")
    store.add("x", "f", "2025-03-31", "b", {}, "2025-12-31", "announced")
    assert store.as_of("2099-01-01") == []


def test_db_rejects_available_on_publication_day(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("INSERT INTO records VALUES ('x','f','2025-01-01','','{}','2025-01-02','2025-01-02','announced')")


def test_q2_stock_tail_waits_for_interim_report(store):
    store.add_holdings("f", "stock", 2025, 2, rows(26), DATES)
    n = lambda d: len(store.as_of(d, "f", "stock_holding"))
    assert [n(d) for d in ("2025-07-21", "2025-07-22", "2025-08-31", "2025-09-01")] == [0, 10, 10, 26]


def test_truncation_flag(store):
    assert store.add_holdings("f", "stock", 2025, 2, rows(100), DATES) is True
    assert store.add_holdings("g", "stock", 2025, 2, rows(99), DATES) is False
    assert [r[0] for r in store.db.execute("SELECT truncated FROM holdings_quality ORDER BY fund")] == [1, 0]


def test_strict_drops_assumed(store):
    store.add("nav", "f", "2025-10-27", "", {}, "2025-10-27", "assumed")
    assert len(store.as_of("2025-10-28")) == 1 and store.as_of("2025-10-28", strict=True) == []


def fake(monkeypatch, content, err):
    def boom(**_): raise err
    monkeypatch.setattr(holdings.ak, "fund_portfolio_bond_hold_em", boom)
    monkeypatch.setattr(holdings, "_get_fund_archives_data", lambda *a: {"content": content})


def test_empty_bond_table(monkeypatch):
    fake(monkeypatch, "", KeyError("占净值比例"))
    d = holdings.bond_holdings("100038", 2026)
    assert d.empty and list(d.columns) == holdings.BOND_COLUMNS


@pytest.mark.parametrize("content,err", [("<h4 class='t'>x</h4><table></table>", KeyError("占净值比例")), ("", KeyError("other"))])
def test_broken_bond_response_still_raises(monkeypatch, content, err):
    fake(monkeypatch, content, err)
    with pytest.raises(KeyError):
        holdings.bond_holdings("100038", 2026)


@pytest.fixture(scope="module")
def real():
    if not DB.exists(): pytest.skip("run scripts/load_db.py first")
    return Store(DB)


def test_006662_2025q3_visibility(real):
    q3 = lambda d: [r for r in real.as_of(d, "006662", "bond_holding") if r["report_date"] == "2025-09-30"]
    assert q3("2025-10-10") == [] and q3("2025-10-28") == []
    got = q3("2025-10-29")
    assert sorted((r["payload"]["weight"] for r in got), reverse=True) == [2.98, 2.98, 2.97, 2.97, 2.96]
    assert {(r["published_at"], r["available_at"], r["basis"]) for r in got} == {("2025-10-28", "2025-10-29", "announced")}
    assert all(r["report_date"] < "2025-09-30" for r in real.as_of("2025-10-28", "006662", "bond_holding"))


def test_real_db_has_no_lookahead(real):
    bad = "SELECT count(*) FROM records WHERE available_at <= published_at OR available_at <= report_date OR (published_at IS NULL) <> (available_at IS NULL)"
    assert real.db.execute(bad).fetchone()[0] == 0


def test_real_truncated_quarters(real):
    got = real.db.execute("SELECT fund, report_date FROM holdings_quality WHERE truncated ORDER BY 2").fetchall()
    assert [tuple(r) for r in got] == [("100038", "2025-06-30"), ("100038", "2025-12-31"), ("100038", "2026-06-30")]


def test_current_only_values_not_visible_in_past(real):
    assert not [r for r in real.as_of("2026-12-21") if r["basis"] == "snapshot"]
