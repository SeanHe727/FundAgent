import sys
from pathlib import Path

import pytest

from investment_agent.pool import back, control, drawdown, growth, largest, levels, ranks, relative, total_return, window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def test_growth_with_dividend_and_split():
    g, odd = growth([("a", 1.0, "", 0), ("b", 1.0, "分红：每10份派现金0.2元", .0204), ("c", 0.5, "拆分：每份基金份额折算2.0份", 0), ("d", 0.4, "分红：每10份派现金元", .013), ("e", 0.5, "", 0.0)])
    assert g[1][1] == pytest.approx(1 / 0.98) and g[2][1] == pytest.approx(1.0) and g[3][1] == pytest.approx(1.013) and [d for d, *_ in odd] == ["e"]
    with pytest.raises(ValueError): growth([("a", 1.0, "", 0), ("b", 1.0, "something else", 0)])


S = [("2023-01-02", 1.0), ("2025-01-02", 1.2), ("2025-06-30", 0.9), ("2026-01-02", 1.5), ("2026-01-05", 9.0)]


def test_window_never_sees_the_decision_day():
    w = window(S, "2026-01-05", 1); assert w[0][0] == "2025-01-02" and w[-1][0] == "2026-01-02" and total_return(w) == pytest.approx(0.25) and drawdown(w) == pytest.approx(-0.25)
    assert window(S, "2026-01-05", 3)[0][0] == "2023-01-02" and window(S, "2025-07-01", 3) is None and window(S, "2023-01-02", 1) is None and back("2024-02-29", 1) == "2023-02-28"


def test_relative(): assert relative([("a", 2.0), ("b", 3.0), ("c", 4.0)], [("a", 1.0), ("c", 4.0)]) == [("a", 2.0), ("c", 1.0)]


def test_largest_respects_company_limit():
    rows = [dict(code=c, size=s, company=k) for c, s, k in (("1", 9, "X"), ("2", 8, "X"), ("3", 7, "X"), ("4", 6, ""), ("5", 5, ""), ("6", 4, ""))]
    assert [r["code"] for r in largest(rows, 4)] == ["1", "2", "4", "5"] and [r["code"] for r in largest(rows, 2, 9)] == ["1", "2"]


def test_control_by_hand():
    assert ranks([3, 1, 3]) == [1.5, 3, 1.5]
    rows = [dict(code="a", size=1, r1=.05, r3=.10, dd3=-.09), dict(code="b", size=1, r1=.03, r3=.09, dd3=-.01), dict(code="c", size=9, r1=.01, r3=.01, dd3=-.05), dict(code="d", size=5, r1=.03, r3=.09, dd3=-.01)]
    got = control(rows, 3); assert [r["code"] for r in got] == ["a", "d", "b"] and rows[0]["score"] == pytest.approx((1 + 1 + 4) / 3) and rows[2]["score"] == pytest.approx((4 + 4 + 3) / 3)


def test_one_class_per_fund():
    from build_pool100 import one_class
    r = lambda code, name, history: dict(code=code, name=name, history=history)
    got = one_class([r("2", "旧公司名C", (("q1", 31.4), ("q2", 30.0))), r("3", "新公司名A", (("q1", 31.4), ("q2", 30.0))), r("4", "另一只A", (("q1", 31.4), ("q2", 29.9))), r("5", "货币C", None), r("6", "货币A", None)])
    assert {x["code"] for x in got} == {"3", "4", "5", "6"}          # money classes carry no whole-fund size and are never merged


def test_split_ratio():
    from load_db import split_ratio
    assert split_ratio("1:1.25") == 1.25
