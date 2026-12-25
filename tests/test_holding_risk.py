"""Hand-computed cases for the worst fall, its recovery and the result of holding for one year."""
import pathlib, sys

import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from investment_agent.holding_risk import after_holding, both_ways, common_days, longest_wait, risk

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


def test_the_longest_wait_for_an_earlier_high():
    s = S(d2025_01_01=100., d2025_01_03=90., d2025_01_05=100., d2025_01_06=110., d2025_01_07=105., d2025_01_09=108.)
    assert longest_wait(s, "2025-01-01") == {"从": "2025-01-01", "到": "2025-01-05", "天数": 4, "回到了": True}
    assert longest_wait(pd.concat([s, S(d2025_03_01=90.)]), "2025-01-01") == {"从": "2025-01-06", "到": "2025-03-01", "天数": 54, "回到了": False}
    assert longest_wait(S(d2025_01_01=100., d2025_02_01=101.), "2025-01-01") is None and longest_wait(s, "2025-01-06")["从"] == "2025-01-06"


def test_months_are_split_by_what_the_index_did():
    ends = [d.strftime("%Y-%m-%d") for d in pd.date_range("2024-01-01", "2025-02-28", freq="BME")]; index, fund = [100.], [100.]
    for i in range(13): index.append(index[-1] * (1.02 if i % 2 else .96)); fund.append(fund[-1] * (1.03 if i % 2 else .95))
    f, x = pd.Series(fund, ends), pd.Series(index, ends); r = both_ways(f, x, "2024-01-15")
    assert r["从"] == ends[0] and r["到"] == ends[-1] and r["指数上涨的月份"] == {"月数": 6, "基金平均%": 3.0, "指数平均%": 2.0, "基金更好的月数": 6} and r["指数没有上涨的月份"] == {"月数": 7, "基金平均%": -5.0, "指数平均%": -4.0, "基金更好的月数": 0}
    more = lambda s: pd.concat([s, pd.Series({"2025-03-20": 1.})]); assert both_ways(more(f), more(x), "2024-01-15") == r      # March is not over
    assert both_ways(f, x, "2024-06-01") is None      # fewer than twelve whole months
