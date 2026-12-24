import pandas as pd, pytest

from investment_agent.fund_facts import audit_opinion, benchmark_returns, in_office, shares, size_class, style, terms, weighted_median


def test_first_table_and_third_column():
    t = """3.2.1 基金份额净值增长率
过去三个月 -1.10% 1.02% -0.50% 0.80% -0.60% 0.22%
过去一年 -3.24% 1.31% -5.38% 0.98% 2.14% 0.33%
自基金合同生效起至今 50.00% 1.31% 20.00% 0.98% 30.00% 0.33%
过去一年 -3.60% 1.31% -5.38% 0.98% 1.78% 0.33%"""
    assert benchmark_returns(t) == {"过去三个月": (-1.10, -0.50), "过去一年": (-3.24, -5.38)}


@pytest.mark.parametrize("text, kind", [
    ("审计意见类型 标准无保留意见\n审计报告标题", "标准无保留意见"), ("审计意见类型\n带强调事项段的无保留意见", "带强调事项段的无保留意见"), ("审计意见类型 保留意见", "保留意见"), ("为本基金出具了标准无保留意见的审计报告", "标准无保留意见"), ("没有这一节", None)])
def test_audit_opinion(text, kind): assert audit_opinion(text) == kind


def test_share_count_uses_the_figure_least_hurt_by_rounding():
    assert shares([(1.04e8, 0.01), (1.0e9, 0.1), (None, 1)]) == pytest.approx(1e10); assert shares([(1, 0), (None, None)]) is None
    assert shares([(-2e8, -0.2)]) == pytest.approx(1e9)      # a loss works as well


def test_sizes(): assert [size_class(x)[0] if x else None for x in (500, 499, 100, 99, None)] == ["大", "中", "中", "小", None]


def test_weighted_median(): assert weighted_median([(10, 1), (20, 1), (90, 5)]) == 90 and weighted_median([]) is None


def test_style_says_how_much_it_covers_and_keeps_losses_apart():
    c = lambda w, v, pe, g: {"占净值": w, "市值": v, "市盈率": pe, "市净率": 2.0 if v else None, "营收增长": g, "利润增长": g}
    x = style([c(50, 800, 30.0, 20.0), c(5, 50, -4.0, -10.0), c(20, None, None, None)])
    assert x["公司大小"] == {"覆盖占净值%": 55, "大（500 亿以上）": 50, "中（100 到 500 亿）": 0, "小（100 亿以下）": 5}
    assert x["市盈率"] == {"中位数": 30.0, "覆盖占净值%": 50, "亏损公司占净值%": 5} and x["营收增长率%"] == {"中位数": 20.0, "覆盖占净值%": 55}


def test_managers_are_matched_by_name_not_by_order():
    bio = "黄小虎 本基金基金经理 2022 年07 月29 日 - 14年 黄小虎先生 董梁 本基金基金经理 2019年7月5日 - 20 年 董梁先生"
    assert in_office(bio, ["董梁", "黄小虎"]) == [("董梁", "2019-07-05", 20), ("黄小虎", "2022-07-29", 14)] and in_office(bio, ["董梁"]) == []


@pytest.mark.parametrize("bio, day, years", [("甲乙 经理 2025- 04-28 - 11年", "2025-04-28", 11), ("甲乙 经理 2025-03-26 - 21.9", "2025-03-26", 21.9), ("甲 乙 经理 2018- 08-02 - 15.5", "2018-08-02", 15.5)])
def test_dates_with_dashes(bio, day, years): assert in_office(bio, ["甲乙"]) == [("甲乙", day, years)] and in_office(bio) == [(None, day, years)]


def test_managers_who_left_are_not_serving(): assert in_office("甲乙 2024 年12 月31 日 - 10 年 丙丁 2020年1月2日 2023年3月4日 8年", ["甲乙"]) == [("甲乙", "2024-12-31", 10)] and in_office("丙丁 2020-01-02 - 2023-03-04 8年") == []


def test_no_median_when_less_than_half_is_known():
    x = style([{"占净值": 20, "市值": 800, "市盈率": 30.0, "市净率": 2.0, "营收增长": 5.0, "利润增长": 5.0}]); assert "不给" in x["市盈率"]["中位数"] and "不给" in x["公司大小"]["分布"]


def test_a_job_still_held_is_counted_only_up_to_the_last_day():
    s = pd.Series([1.0, 1.1, 1.21, 9.0], ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]); job = lambda f, a, b: {"基金": f, "公司": "x", "起": a, "止": b, "任期回报": "700%"}
    got = terms([job("甲", "2026-01-06", "至今"), job("甲", "2026-01-02", "至今"), job("乙", "2026-01-06", "至今"), job("甲", "2020-01-01", "2025/01/01"), job("甲", "2026-01-06", "2026/01/08"), job("甲", "2026-01-08", "至今"), job("甲", "2025-06-01", "至今")], "2026-01-07", lambda n: s if n == "甲" else None)
    assert [(r["止"], r["任期回报"], r.get("算到")) for r in got] == [("至今", "21.00%", "2026-01-07"), ("至今", "21.00%", "2026-01-07"), ("至今", "缺", None), ("2025-01-01", "700%", None), ("至今", "21.00%", "2026-01-07"), ("至今", "缺", None)]
