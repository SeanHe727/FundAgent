"""Official report extraction. Expected values were read from the PDFs, not produced by the extractor."""
import copy
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from investment_agent import long_report as L, quarterly as Q
from investment_agent.disclosure import Store

OFF = ROOT / "data/official"
pdf = pytest.mark.skipif(not OFF.exists(), reason="official PDFs not downloaded")


@pytest.fixture(scope="module")
def q3(): return {c: Q.extract(OFF / f"eastmoney_{c}_2025Q3.pdf") for c in ("000171", "100038", "000009")}


@pytest.fixture(scope="module")
def fy(): return L.extract_risk(OFF / "eastmoney_006662_2025A.pdf")


@pdf
def test_mixed_bond_fund(q3):
    r = q3["000171"]
    assert r["class_nav"] == [16969337797.98, 1635035356.94] and r["bonds_total"] == dict(amount=15376001335.16, pct=82.65)
    assert r["managers"] == [dict(name="张清华", start="2014-01-09", left=None), dict(name="张雅君", start="2017-07-28", left="2025-09-30")]
    assert len(r["stocks"]) == 10 and r["stocks"][9]["name"] == "瑞芯微" and r["top_bonds"][0]["pct"] == 4.07      # the stock table spans two pages
    assert r["returns"]["过去三年"] == dict(fund=15.64, benchmark=14.20)
    assert r["excerpt"].startswith(Q.squash(r["excerpt"][:5])) and "季度报告" not in r["excerpt"]


@pdf
def test_enhanced_index_fund(q3):
    r = q3["100038"]
    assert [x["table"] for x in r["stocks"]].count(1) == 10 and [x["table"] for x in r["stocks"]].count(2) == 5
    assert r["class_nav"][2] == 36265120.52 and next(x for x in r["bonds"] if x["label"] == "国家债券")["amount"] is None      # full-width dash


@pdf
def test_money_fund(q3):
    r = q3["000009"]
    assert len(r["class_nav"]) == 5 and r["class_unit_nav"] is None and r["avg_remaining_days"] == 114 and len(r["top_bonds"]) == 10
    assert r["returns"]["过去一年"] == dict(fund=1.3088, benchmark=0.3555)


@pdf
def test_annual_risk_block(fy):
    assert fy["net_assets"][0] == 6922980541.78 and fy["ratings"]["short_bond"]["未评级"] == [4580122841.11, 4578567404.97]
    assert (fy["rate_up"][0], fy["rate_down"][0]) == (-7846483.92, 7870501.69) and fy["repo"] == [None, 516037128.00]
    assert fy["buckets"][0]["liabilities"][-1] == 12470138.63                    # last digits are printed on the next page
    assert fy["issuers"] == ["北京市燃气集团有限责任公司", "浙商银行股份有限公司", "中国进出口银行", "中国农业发展银行"]
    d = L.derived(fy); assert d["repo_ratio"] == 0 and d["implied_duration"] == pytest.approx(0.45408, abs=1e-4) and d["abs_ratio"] == pytest.approx(0.0195, abs=1e-4)
    assert L.derived(fy, 1)["repo_ratio"] == pytest.approx(516037128 / 5440671006.42)


@pdf
def test_sensitivity_in_ten_thousands():
    r = L.extract_risk(OFF / "eastmoney_050027_2025A.pdf")
    assert r["rate_up"] == [-152590000, -94170000] and r["rate_down"] == [159020000, 96720000] and r["ratings"]["long_ncd"] == "none"


@pdf
@pytest.mark.parametrize("break_it,expect", [
    (lambda r: r["ratings"]["short_bond"]["未评级"].__setitem__(0, 1.0), "short_bond adds up"), (lambda r: r["buckets"][0]["gap"].__setitem__(-1, 5.0), "bucket gap"),
    (lambda r: r["repo"].__setitem__(0, 9.0), "bucket repo"), (lambda r: r["bond_mix"][2].__setitem__("pct", 1.0), "bond %"), (lambda r: r["rate_up"].__setitem__(0, 3.0), "unexpected signs"),
    (lambda r: r["ratings"].__setitem__("long_ncd", None), "match neither")])
def test_wrong_risk_figures_are_noticed(fy, break_it, expect):
    r = copy.deepcopy(fy); assert L.check_arithmetic(r) == []
    break_it(r); assert any(expect in b for b in L.check_arithmetic(r))


@pdf
def test_missing_holdings_are_noticed(q3):
    r = copy.deepcopy(q3["000009"]); assert Q.check_arithmetic(r) == []
    r["top_bonds"] = []; assert "bonds held but none extracted" in Q.check_arithmetic(r)


@pytest.mark.parametrize("x,v", [("1,234.50份", 1234.5), ("－", None), ("-0.05%", -0.05), ("①1.09%", 1.09), ("0④.01%", 0.01)])
def test_number(x, v): assert Q.num(x) == v


def test_bad_number_raises():
    with pytest.raises(Q.ReportError): Q.num("12,470,138.")


def test_latest_uses_publication_date():
    s = Store(); s.set_calendar(["2025-08-29", "2025-09-01", "2026-03-31", "2026-04-01", "2026-04-02"])
    s.add("bond_risk", "F", "2025-06-30", "", {"v": 1}, "2025-08-30", "announced"); s.add("bond_risk", "F", "2025-12-31", "", {"v": 2}, "2026-03-31", "announced")
    assert s.latest("2025-08-31", "F", "bond_risk") is None and s.latest("2026-03-31", "F", "bond_risk")["payload"] == {"v": 1} and s.latest("2026-04-01", "F", "bond_risk")["payload"] == {"v": 2}


@pytest.mark.skipif(not (ROOT / "data/fund_pit.sqlite").exists(), reason="store not built")
def test_real_store_hides_the_annual_report_until_published():
    s = Store(ROOT / "data/fund_pit.sqlite"); at = lambda day: s.latest(day, "006662", "bond_risk")["report_date"]
    assert (at("2026-03-31"), at("2026-04-01"), at("2026-08-31"), at("2026-09-01")) == ("2025-06-30", "2025-12-31", "2025-12-31", "2026-06-30")


@pytest.mark.skipif(not (ROOT / "data/fund_pit.sqlite").exists(), reason="store not built")
def test_builder_refuses_an_older_report_when_a_newer_one_is_out():
    import sqlite3
    sys.path.insert(0, str(ROOT / "scripts")); import build_packets as b
    s = Store(); sqlite3.connect(ROOT / "data/fund_pit.sqlite").backup(s.db); b.need_newest(s, "006662", "2026-04-30")
    s.db.execute("DELETE FROM records WHERE dataset='bond_risk' AND fund='006662' AND report_date='2025-12-31'")
    with pytest.raises(LookupError, match="2025-12-31 is published but not extracted"): b.need_newest(s, "006662", "2026-04-30")
    b.need_newest(s, "006662", "2026-03-31")                                    # not yet usable on that day, so nothing is missing


def test_manager_row_cut_by_a_page_end():
    from investment_agent.quarterly import managers
    head = (6, ["", "", "任职日期", "离任日期", "", ""]); a = (6, ["梁莹", "x", "2018-12-05", "-", "16年", "s"])
    assert [m["name"] for m in managers([head, a, (6, ["刘朝", "x", "2018-12-05", "-", "19年", "s"]), (7, ["阳", "y", "", "", "", "t"])])] == ["梁莹", "刘朝阳"]
    assert managers([head, (6, ["张清", "x", "2014-01-", "2025-09-", "18年", "s"]), (7, ["华", "y", "09", "30", "", "t"]), (7, ["张雅君", "x", "2017-07-28", "-", "16年", "s"])]) == [
        dict(name="张清华", start="2014-01-09", left="2025-09-30"), dict(name="张雅君", start="2017-07-28", left=None)]


def test_credit_share_survives_other_wording_and_page_headers(fy):
    assert fy["credit_bonds_pct"] == 70.27 and L.extract_risk(OFF / "eastmoney_006662_2025H1.pdf")["credit_bonds_pct"] == 106.74
