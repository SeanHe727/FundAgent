import pytest

from investment_agent.fund_facts import audit_opinion, benchmark_returns, shares, size_class, starts, style, weighted_median


def test_first_table_and_third_column():
    t = """3.2.1 基金份额净值增长率
过去三个月 -1.10% 1.02% -0.50% 0.80% -0.60% 0.22%
过去一年 -3.24% 1.31% -5.38% 0.98% 2.14% 0.33%
自基金合同生效起至今 50.00% 1.31% 20.00% 0.98% 30.00% 0.33%
过去一年 -3.60% 1.31% -5.38% 0.98% 1.78% 0.33%"""
    assert benchmark_returns(t) == {"过去三个月": (-1.10, -0.50), "过去一年": (-3.24, -5.38)}


@pytest.mark.parametrize("text, kind", [
    ("审计意见类型 标准无保留意见\n审计报告标题", "标准无保留意见"), ("审计意见类型\n带强调事项段的无保留意见", "带强调事项段的无保留意见"), ("审计意见类型 保留意见", "保留意见"), ("没有这一节", None)])
def test_audit_opinion(text, kind): assert audit_opinion(text) == kind


def test_share_count_uses_the_figure_least_hurt_by_rounding():
    assert shares([(1.04e8, 0.01), (1.0e9, 0.1), (None, 1)]) == pytest.approx(1e10); assert shares([(1, 0), (None, None)]) is None
    assert shares([(-2e8, -0.2)]) == pytest.approx(1e9)      # a loss works as well


def test_sizes(): assert [size_class(x)[0] if x else None for x in (500, 499, 100, 99, None)] == ["大", "中", "中", "小", None]


def test_weighted_median(): assert weighted_median([(10, 1), (20, 1), (90, 5)]) == 90 and weighted_median([]) is None


def test_style_says_how_much_it_covers_and_keeps_losses_apart():
    c = lambda w, v, pe, g: {"占净值": w, "市值": v, "市盈率": pe, "市净率": 2.0 if v else None, "营收增长": g, "利润增长": g}
    x = style([c(10, 800, 30.0, 20.0), c(5, 50, -4.0, -10.0), c(20, None, None, None)])
    assert x["公司大小"] == {"覆盖占净值%": 15, "大（500 亿以上）": 10, "中（100 到 500 亿）": 0, "小（100 亿以下）": 5}
    assert x["市盈率"] == {"中位数": 30.0, "覆盖占净值%": 10, "亏损公司占净值%": 5} and x["营收增长率%"] == {"中位数": 20.0, "覆盖占净值%": 15}


def test_only_managers_still_serving(): assert starts("甲 基金经理 2024 年12 月31 日 - 10 年 乙 2020年1月2日 2023年3月4日 8年") == ["2024-12-31"]
