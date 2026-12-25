"""Facts written out next to the numbers. Made-up data."""
from investment_agent.spelled_out import gap, how_long, large_holders, paid_by_manager, spell_out

HEAD = "投资者\n类别 \n序号 \n持有基金\n份额比例\n达到或者\n超过 20%\n的时间区\n间 \n期初份额 申购份额 赎回份额 持有份额 份额占 比 \n"
ONE, TWO = "机构 1 20260101 - 20260114 86,000,000.26 0.00 86,000,000.26 0.00 0.00% \n", "机构 2 20260421 - 20260525 30,000,000.36 0.00 0.00 30,000,000.36 17.80% \n"


def test_gap_says_who_is_ahead():
    assert gap(-17.67, 17.54, "合同基准") == "基金落后合同基准 35.21 个百分点" and gap(-5.0, -8.81, "沪深300") == "基金领先沪深300 3.81 个百分点" and "相同" in gap(1.0, 1.0, "x")


def test_time_in_office():
    assert how_long("2019-07-05", "2026-12-21") == "7 年 5 个月" and how_long("2024-10-22", "2026-12-21") == "2 年 1 个月" and how_long("2026-12-01", "2026-12-21") == "不到 1 个月" and how_long("2025-12-21", "2026-12-21") == "1 年"


def test_large_holders_are_told_one_by_one():
    s = large_holders(HEAD + ONE + TWO + "产品特有风险 其他"); assert s.count("达到或超过 20%") == 2 and "2026-01-01 到 2026-01-14" in s and "期末 0.00 份，占 0.00%，已全部赎回；第 2 位" in s and "占 17.80%，没有赎回" in s and "不是合计" in s


def test_a_table_that_cannot_be_read_with_certainty_is_left_as_it_is():
    assert large_holders(HEAD + "机构 - - - - - - - \n") is None and large_holders(HEAD + ONE + TWO.replace("30,000,000.36 17.80%", "30,000,0 00.36 17.80%")) is None
    assert large_holders(HEAD + TWO) is None and large_holders(HEAD + ONE.replace("0.00 0.00%", "5.00 0.00%")) is None


def test_costs_paid_by_the_manager():
    assert paid_by_manager("已报告。同时，自 2024 年 3 季度起，审计费等相关固定费\n用由基金管理人承担。§5") == "自2024年3季度起，审计费等相关固定费用由基金管理人承担" and paid_by_manager("没有这种情形。") is None and paid_by_manager(None) is None


def test_blocks_only_gain():
    line = lambda a, b: {"收益%": {"本基金": a, "其他基金的中位数": b, "名次": "3/31"}}
    b = {2: {"现任": {"张三": {"简历": "张三女士：硕士"}}}, 3: {"和合同基准比": {"收益率": {"过去三年": {"基金": -17.67, "合同基准": 17.54}}}, "按年收益率": {"2025": {"基金": 10.0, "沪深300": 4.0}, "2026": {"基金": "缺", "沪深300": 1.0}}, "区间收益率": {"近3年": {"基金": 1.0, "沪深300": 2.5}}, "现任经理任期内": [{"经理": "张三", "上任日期": "2024-10-17", "收益率%": {"基金": 4.03, "沪深300": 4.07}}]}, 8: {"同类比较": {"和最像的基金比": {"近1年": line(1, 2), "张三任期内": line(3, -7.18)}, "和全部主动股票基金比": {"近3年": line(1, 2)}}}}
    spell_out(b, [("张三", "2024-10-17", 5.0)], "2026-12-21"); near = b[8]["同类比较"]["和最像的基金比"]
    assert b[2]["现任"]["张三"]["称呼"] == "女士" and "2 年 2 个月" in b[2]["现任"]["张三"]["管理本基金的时间"] and b[3]["和合同基准比"]["收益率"]["过去三年"]["差距"].endswith("35.21 个百分点")
    x = b[3]["基金和指数的差距_百分点"]; assert x["按年"] == {"2025": {"沪深300": 6.0}} and x["区间"]["近3年"] == {"沪深300": -1.5} and x["任期内"]["张三"] == {"沪深300": -0.04}
    assert near["张三任期内"]["时间段"] == "2024-10-17 到 2026-12-21" and near["近1年"]["时间段"] == "2025-12-21 之后到 2026-12-21" and "没有做" in near["近3年"] and near["张三任期内"]["收益%"]["其他基金的中位数"] == -7.18


def test_missing_blocks_are_left_alone():
    b = {2: {"现任": "缺"}, 3: {"和合同基准比": "缺", "按年收益率": {}, "区间收益率": {}, "现任经理任期内": "缺"}, 8: {"同类比较": "缺"}}; spell_out(b, [], "2026-12-21"); assert b[2] == {"现任": "缺"} and b[8] == {"同类比较": "缺"}
