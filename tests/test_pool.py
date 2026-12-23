import datetime as dt
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from count_pool import is_broad, verdict, visible_quarter


def fund(first="2020-01-01", last="2026-12-20", size=5.0):
    a, b = map(dt.date.fromisoformat, (first, last)); return dict(days=[(a + dt.timedelta(i)).isoformat() for i in range(0, (b - a).days + 1)], size={"2025-09-30": size, "2025-12-31": 0.4})


@pytest.mark.parametrize("day,q", [("2026-01-05", "2025-09-30"), ("2026-01-31", "2025-09-30"), ("2026-02-01", "2025-12-31"), ("2026-04-01", "2025-12-31"), ("2026-10-09", "2026-06-30"), ("2026-12-21", "2026-09-30")])
def test_only_reports_that_are_out(day, q): assert visible_quarter(day) == q


@pytest.mark.parametrize("p,day,want", [(fund(), "2026-01-05", "pass"), (fund(), "2026-04-01", "规模不足2亿"), (fund(first="2023-01-10"), "2026-01-05", "成立不足3年"), (fund(last="2025-12-01"), "2026-01-05", "已无净值"),
    (fund(size=1.99), "2026-01-05", "规模不足2亿"), (fund(), "2026-07-01", "规模未知"), (None, "2026-01-05", "已无净值")])
def test_rules(p, day, want): assert verdict(p, day, "某债券A", "纯债") == want


def test_later_closure_is_not_used(): assert verdict(fund(last="2026-01-04"), "2026-01-05", "", "纯债") == "pass"


def test_gap_and_broad_index():
    p = fund(); p["days"] = [d for d in p["days"] if not "2025-06-01" <= d <= "2025-06-20"]; assert verdict(p, "2026-01-05", "", "纯债") == "净值有缺口"
    assert verdict(fund(), "2026-01-05", "某中证白酒指数A", "股票指数") == "非宽基指数" and is_broad("某沪深300ETF联接A") and is_broad("某中证1000指数增强A") and not any(map(is_broad, ("某创业板医药指数", "某沪深300金融地产联接", "某中证全指通信设备ETF联接A", "某沪深300红利低波动ETF联接A")))
