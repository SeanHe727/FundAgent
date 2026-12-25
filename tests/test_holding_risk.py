"""Hand-computed cases for the worst fall, its recovery and the result of holding for one year."""
import pathlib, sys

import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from investment_agent.holding_risk import after_holding, common_days, risk

S = lambda **k: pd.Series({d.strip("d").replace("_", "-"): v for d, v in k.items()})


def test_recovered():
    x = risk(S(d2025_01_01=100., d2025_01_11=80., d2025_01_21=99., d2025_01_31=100., d2025_02_10=95.), "2025-01-01")
    assert (x["最大回撤%"], x["回撤前高点"], x["回撤最低日"], x["恢复日"], x["从前高点到恢复的天数"], x["从最低点到恢复的天数"]) == (-20.0, "2025-01-01", "2025-01-11", "2025-01-31", 30, 20)


def test_not_recovered():
    x = risk(S(d2025_01_01=100., d2025_01_11=80., d2025_01_21=90.), "2025-01-01")
    assert x["恢复日"] == "到 2025-01-21 还没有恢复" and x["最后一天比前高点低%"] == -10.0 and "从前高点到恢复的天数" not in x


def test_never_fell(): assert "恢复日" not in risk(S(d2025_01_01=100., d2025_01_11=101.), "2025-01-01")


def test_one_year():
    s = S(d2024_01_01=100., d2024_01_02=200., d2024_01_03=100., d2024_12_31=90., d2025_01_02=100., d2025_01_03=150., d2025_01_04=1.)
    # bought 01-01: last value on or before 2025-01-01 is 90, -10%; 01-02: 100/200, -50%; 01-03: 150/100, +50%; later purchases are not a year old
    x = after_holding(s, "2024-01-01", 1)
    assert x == {"买入日": "2024-01-01 到 2024-01-03", "买入日个数": 3, "亏钱的买入日占比%": 66.67, "亏钱时的平均收益%": -30.0, "最差一次收益%": -50.0}
    assert after_holding(s, "2024-01-03", 1)["亏钱时的平均收益%"] == "没有亏钱的买入日"
    assert after_holding(s, "2024-01-01", 3) is None


def test_later_values_do_not_change_earlier_purchases():
    s = S(d2024_01_01=100., d2025_01_01=90., d2025_06_01=500.)
    assert after_holding(s, "2024-01-01", 1)["亏钱时的平均收益%"] == -10.0


def test_high_reached_twice_counts_from_the_last_time():
    x = risk(S(d2024_01_01=100., d2024_12_14=100., d2024_12_15=90., d2024_12_16=100.), "2024-01-01")
    assert (x["回撤前高点"], x["恢复日"], x["从前高点到恢复的天数"]) == ("2024-12-14", "2024-12-16", 2)


def test_same_purchase_days_for_fund_and_index():
    index = S(d2024_01_01=100., d2024_01_02=100., d2025_01_01=110., d2025_01_02=110.); fund = pd.concat([index, S(d2024_01_03=130., d2025_01_03=110.)]).sort_index()
    x = common_days({"fund": fund, "index": index}); assert after_holding(x["fund"], "2024-01-01", 1) == after_holding(x["index"], "2024-01-01", 1)
    assert after_holding(x["fund"], "2024-01-01", 1)["买入日个数"] == 2
