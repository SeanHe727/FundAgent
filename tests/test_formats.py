"""Rules added while reading 50 funds' reports from many companies (2026-12-22). Expected values are worked out by hand."""
import sys
from decimal import Decimal as D
from pathlib import Path
import pandas as pd
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from investment_agent.disclosure import Store
from investment_agent.ledger import LedgerError, parse_fee_tables
from investment_agent.long_report import STEP, SHIFT, last_two, rating_scope
from investment_agent.metrics import covered
from investment_agent.quarterly import join_cut, rejoin


def test_number_printed_on_two_lines():
    t = [["", "", "10,039,454,900", ""], ["6", "中期票据", "", "33.59"], ["", "", ".58", ""]]
    assert rejoin(t)[1] == ["6", "中期票据", "10,039,454,900.58", "33.59"]
    keep = [["", "", "金额", ""], ["6", "中期票据", "", "33.59"], ["", "", "x", ""]]; assert rejoin(keep) == keep


def test_decimals_on_the_next_page():
    row = [8, 1, ["4", "230413", "23农发13", "1,700,000", "172,968,712.", "1.51"]]; tail = lambda x: [9, 2, ["", "", "", "", x, ""]]
    assert join_cut([row, tail("33")], set())[0][2][4] == "172,968,712.33"
    assert len(join_cut([row, tail("333")], set())) == 2                       # not a cent amount: left alone


def test_figures_with_empty_columns():
    assert last_two(["资产总计", "", "3.00", "", "", "2.00", ""]) == ["3.00", "2.00"] and last_two(["其他资产", "6.4.7.8", "-", "", "", "-", ""]) == ["-", "-"]
    assert last_two(["a", "x", "3.00", "2.00"]) == ["3.00", "2.00"] and last_two(["a", "", "", ""]) == ["", ""]


def test_other_step_sizes_are_not_taken_for_25_basis_points():
    for x in ("市场利率下降1%", "市场利率平行上升50个基点", "基准点利率增加0.1%"): assert STEP.search(x) and not SHIFT.search(x)
    assert SHIFT.search("利率减少25基准点") and SHIFT.search("市场利率上升25个基点")


def test_rating_scope_by_amount():
    r = lambda total: dict(ratings={"long_bond": {"合计": [total, 0]}}, bond_mix=[dict(label="国家债券", amount=10.0), dict(label="其他", amount=5.0)], bond_mix_total=dict(amount=100.0))
    assert [rating_scope(r(x)) for x in (100.0, 90.0, 85.0, 95.0)] == ["all", "credit", "credit_no_local", None]


def test_fee_periods_in_months_and_open_bounds():
    sell = lambda *rows: parse_fee_tables([], [{"适用期限": a, "赎回费率": b} for a, b in rows])[1]
    assert sell(("小于7天", "1.50%"), ("大于等于7天，小于6个月", "0.50%"), ("大于等于6个月", "0.00%")) == ((0, D("0.015")), (7, D("0.005")), (180, D("0")))
    assert [d for d, _ in sell(("小于7天", "1.50%"), ("大于等于7天，小于等于1年", "0.10%"), ("大于1年，小于等于2年", "0.05%"), ("大于2年", "0.00%"))] == [0, 7, 366, 731]
    with pytest.raises(LedgerError): parse_fee_tables([{"适用金额": "大于100万元", "费率": "0.1%"}], [])


def test_dividends_read_off_the_accumulated_nav():
    from load_db import hidden_dividends
    f = lambda cum: pd.DataFrame({"净值日期": ["2026-01-05", "2026-01-06", "2026-01-07"], "单位净值": [1.10, 1.05, 1.06], "累计净值": cum})
    got = hidden_dividends(f([1.30, 1.31, 1.32])); assert [(x["除息日"], x["每10份分红"], x["分红发放日"]) for x in got] == [("2026-01-06", "每1份派现金0.0600元", None)]
    assert hidden_dividends(f([1.30, 1.25, 1.26])) == []
    with pytest.raises(ValueError): hidden_dividends(f([1.30, 1.20, 1.21]))


def test_weekend_published_as_one_sum():
    import datetime as dt
    s = Store(":memory:"); s.set_calendar([dt.date(2026, 1, d) for d in (5, 6, 7, 8, 9, 12)])      # Monday to Friday, then Monday
    v = {"2026-01-05": 0.3, "2026-01-06": 0.3, "2026-01-07": 0.3, "2026-01-08": 0.3, "2026-01-09": 0.3, "2026-01-11": 0.6, "2026-01-12": 0.3}
    assert covered(s, v, "2026-01-10") and not covered(s, v | {"2026-01-11": 0.3}, "2026-01-10")      # one day's income only: Saturday is missing
    assert not covered(s, {k: x for k, x in v.items() if k != "2026-01-07"}, "2026-01-07")             # a trading day is never assumed


def test_return_table_belongs_to_the_first_share_class():
    from investment_agent.quarterly import extract
    root = Path(__file__).parents[1] / "data/official"
    assert extract(root / "eastmoney_470010_2026Q1.pdf")["returns"]["过去六个月"] == dict(fund=0.72, benchmark=-0.08)          # class C's rows go on after the page break
    assert extract(root / "eastmoney_004322_2026Q3.pdf")["returns"]["过去一年"] == dict(fund=3.28, benchmark=1.48)             # this table has empty helper columns


def test_the_fund_code_decides_the_share_class():
    from build_packets import own_class
    from investment_agent.quarterly import extract
    r = extract(Path(__file__).parents[1] / "data/official/eastmoney_110051_2026Q3.pdf"); i = own_class(r, "110051")
    assert i == 1 and r["class_nav"][i] == 13388316273.29 and r["class_returns"][i]["过去一年"]["fund"] == 2.05 and own_class(r, "000001") == 0
