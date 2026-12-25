import pandas as pd, pytest

from investment_agent.fund_facts import audit_opinion, benchmark_returns, denies_large_holder, in_office, left, predecessors, readable, section, shares, side_by_side, size_class, style, tally, terms, weighted_median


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


HEAD = "姓名 职务任本基金的基金经理（助理）期限 证券从业年限 说明 任职日期 离任日期"
@pytest.mark.parametrize("bio, rows", [
    (HEAD + "甲乙丙权益投资部执行总经理兼基金经理2024 年12 月 31日 - 19 年某大学硕士；具有基金从业资格。丁戊 本基金基 金经理 2024 年 1 月 3 日 2025 年 4 月 10 日 14 年某大学硕士。", [("丁戊", "2024-01-03", "2025-04-10")]),
    (HEAD + "丁戊己 副总经理 2021- 08-24 2025- 08-09 18年某大学硕士。甲乙 基金经理 2025- 04-28 - 10年某大学硕士。", [("丁戊己", "2021-08-24", "2025-08-09")]),
    (HEAD + "甲乙 基金经理 2023 年 5 月 30 日 2024年12月26日 4某大学硕士，现任基金经理。丙丁戊基 金 经理、副总经理、首席 投 资官2018 年 9 月28 日 2024年10月17日 13金融学硕士。", [("甲乙", "2023-05-30", "2024-12-26"), ("丙丁戊", "2018-09-28", "2024-10-17")]),
    (HEAD + "甲乙 基金经理 2018-08-0 2 - 15年某大学硕士。", []),
    ("某大学硕士具有基金从业资格 甲乙 2020-01-02 2023-03-04 8年", [(None, "2020-01-02", "2023-03-04")])])
def test_managers_who_left(bio, rows): assert left(bio) == rows


def test_predecessors_come_from_all_reports_and_must_agree():
    row = lambda n, a, b: f"{HEAD}{n} 基金经理 {a} {b} 9年某大学硕士。"
    got = predecessors([("2024FY", row("丙丁", "2020-01-01", "2024-06-01")), ("2025Q1", row("甲乙", "2023-01-01", "2025-03-01")), ("2025H1", row("甲乙", "2023-01-01", "2025-03-01") + row("戊己", "2023-01-01", "2026-12-30"))], "2026-12-21")
    assert [(r["经理"], r["离任日期"], r["见于"]) for r in got] == [("甲乙", "2025-03-01", ["2025Q1", "2025H1"]), ("丙丁", "2024-06-01", ["2024FY"])]
    with pytest.raises(ValueError): predecessors([("a", row("甲乙", "2023-01-01", "2025-03-01")), ("b", row("甲乙", "2023-01-01", "2025-03-02"))], "2026-12-21")
    assert [r["经理"] for r in predecessors([("a", row("甲乙", "2023-01-01", "2025-03-01")), ("b", row("甲乙丙", "2023-01-01", "2025-03-01"))], "2026-12-21")] == ["甲乙丙"]


def test_time_shared_with_others():
    gone = [{"经理": "旧", "任职日期": "2023-01-01", "离任日期": "2025-04-10"}, {"经理": "更旧", "任职日期": "2020-01-01", "离任日期": "2023-01-01"}]
    assert side_by_side([("新", "2024-12-31")], gone, "2026-12-21") == {"新": [{"和谁": "旧", "从": "2024-12-31", "到": "2025-04-10"}]}
    assert side_by_side([("甲", "2020-01-01"), ("乙", "2022-01-01")], [], "2026-12-21")["乙"] == [{"和谁": "甲", "从": "2022-01-01", "到": "2026-12-21，仍在共同管理"}] and side_by_side([("甲", "2020-01-01")], [], "2026-12-21") == {"甲": "没有和别人共同管理过"}


def test_other_funds_are_counted_over_all_of_them():
    r = lambda f, b, g, i=1.0, a="2020-01-01": {"基金": f, "起": a, "止": b, "任期回报": g, "同期中证偏股型基金指数%": i}
    got = tally([r("本A", "至今", "-9%"), r("甲A", "2021-01-01", "23.02%", 30.0), r("甲C", "2021-01-01", "22.88%", 30.0), r("乙", "2021-01-01", "-4.00%", -9.0), r("丙", "2021-01-01", "缺"), r("丁", "至今", "-38.52%", "缺")], "本C", lambda n: n.rstrip("AC"))
    assert got == {"已结束的任职": {"共几段": 3, "赚钱": 1, "亏钱": 1, "没有数字": 1, "能和同期指数比的": 2, "其中高于指数": 1}, "现在还在管的": {"共几段": 1, "赚钱": 0, "亏钱": 1, "没有数字": 0, "能和同期指数比的": 0, "其中高于指数": 0}}


def test_a_passage_is_given_whole_or_not_at_all():
    long = "本基金出现超过连续60个工作日基金资产净值低于5000万元的情形，" * 30 + "相关固定费用由基金管理人承担。"
    assert section("4.9报告期内管理人对本基金持有人数或基金资产净值预警说明" + long + "§5托管人报告", "资产净值预警说明") == long
    assert section("8.1单一投资者持有基金份额比例达到或超过20%的情况" + long + "8.2影响投资者决策的其他重要信息", "单一投资者持有基金份额比例达到或超过20%的情况") == long
    assert section("4.9资产净值预警说明" + long, "资产净值预警说明") is None and section("没有这一节", "资产净值预警说明") is None


def test_wordings_of_no_large_holder():
    assert all(map(denies_large_holder, ("本基金本报告期内无单一投资者持有基金份额比例达到或超过20%的情况。", "本基金本报告期内未发生单一投资者持有的基金份额比例达到或超过20%的情况。", "无。")))
    assert not denies_large_holder("投资者类别报告期内持有基金份额变化情况报告期末持有基金情况序号持有基金份额比例达到或者超过20%的时间区间期初份额申购份额赎回份额持有份额份额占比机构120260101-20260114")


def test_names_are_written_for_a_reader():
    assert readable({"全基金净资产_元": {"2026-09-30": 1.0}, "市值_亿元_估算": 5, "换手率_单边%": 3, "报告": "2026Q3", "2025FY": "0", "代码": "168104"}) == {"全基金净资产（元）": {"2026-09-30": 1.0}, "市值（亿元，估算）": 5, "换手率（单边%）": 3, "报告": "2026年三季报", "2025年年报": "0", "代码": "168104"}
    assert readable("2026H1：本基金；2026Q3：本基金") == "2026年中报：本基金；2026年三季报：本基金"
