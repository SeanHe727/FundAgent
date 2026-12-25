"""The sheet for the analyst, made from a small invented fund. No data, no network."""
import copy, importlib.util, pathlib, re

import pytest

from investment_agent.fund_sheet import PARTS, Sheet, biographies, fees, fund_sheet, months_before, rank, share_change, sources, turns

SOURCES = set("基金档案 基金经理 业绩和风险 持仓 持有的公司 规模和持有人 同类和大盘背景 程序估算 程序计算 基金公告标题 基金报告 基金年度报告".split()); LACK = "缺"; AVG = "中证偏股型基金指数 930950"
FEE = "管理费 托管费 销售服务费 1.20% 0.20% -- 申购费 申购-前端 申购-后端 0 100 500万 -- 1.50% 0.80% 1000元 -- 赎回费 0<=X<7天 1.50% 7<=X<365天 0.50% 1<=X<2年 0.30% 2<=X年 0.00%"


def stock(name, code, weight, shares, value, industry): return {"名称": name, "代码": code, "占净值": weight, "股数": shares, "市值（元）": value, "行业": industry}
def risk(fall): return {"年化波动%": 20.04, "最大回撤%": fall, "回撤最低日": "2030-05-10", "回撤前高点": "2030-05-01", "恢复日": "到 2030-12-20 还没有恢复", "最后一天比前高点低%": -3.33}
def placed(place): return {"时间段": "x", "共几只": 31, "相似度": "0.7 到 0.8", "中途消失": 2, **{k: {"其他基金的中位数": 1.25, "名次": place} for k in ("收益%", "最大回撤%", "年化波动%")}}


def fund():
    """(blocks, flags, gaps) of a fund with an earlier manager, two present ones, and a company held as A shares and in Hong Kong."""
    q1, q2 = "2030-06-30", "2030-09-30"; returns = {"基金": 10.06, "沪深300": 4.0, "中证1000": 3.0, AVG: 12.52, "国证成长": 1.0, "国证价值": 2.0}; size = lambda n, v: {"期末份额（份）": n, "申购（份）": 1e6, "赎回（份）": 2e6, "净资产（元，份额乘净值）": v}
    first = [stock("甲", "600001", 9.0, 100, 1000, "电子"), stock("乙", "000002", 5.0, 100, 1000, "汽车"), stock("乙", "00002", 4.0, 900, 9000, "港股，没有申万分类")]; second = [stock("乙", "00002", 6.0, 900, 9900, "港股，没有申万分类"), stock("乙", "000002", 5.5, 80, 900, "汽车"), stock("甲", "600001", 5.0, 200, 1010, "电子"), stock("丙", "600003", 2.0, 10, 100, None)]
    money = lambda r, profit: {"报告期": r, "营业总收入增长率": 5.0, "归属母公司净利润增长率": 6.0, "归母净利润": profit, "扣非净利润": profit / 2, "净资产收益率(ROE)": 8.0, "资产负债率": 40.0, "经营活动净现金/归属母公司的净利润": 1.1}; value = {"数值": 20.0, "在自己近5年正值里的分位%": 50.0, "日期": "2030-12-19"}
    job = {"基金": "某某成长混合A", "新浪分类": "激进混合型", "起": "2028-01-02", "止": "2029-01-02", "任期回报": "5.50%", "同期中证偏股型基金指数%": 3.0}; tally = lambda n: {"共几段": n, "赚钱": n, "亏钱": 0, "没有数字": 0, "能和同期指数比的": n, "其中高于指数": 0}
    serving = lambda start, jobs, n: {"称呼": "女士", "管理本基金的时间": f"{start} 到 2030-12-20，x", "任职记录": jobs, "管过的其他基金（合计）": {"已结束的任职": tally(n), "现在还在管的": tally(0)}, "简历": "x"}
    b = {1: {"截止日": "2030-12-20", "名称": "测试基金A", "代码": "000000", "新浪二级分类": "普通股票型", "管理人": "某公司", "成立日期": "2027/3/1", "投资目标": "目标。", "投资范围": "范围。", "业绩比较基准": [{"首见于报告": "2029年年报", "公布日期": "2030-03-30", "基准": "某指数"}], "基准变更公告": LACK, "分红": [{"日期": "2030-08-01", "每份": 0.1}], "费率": FEE, "费率取得日期": "2030-12-20"},
         2: {"现任": {"张一": serving("2030-01-31", [job], 1), "李二": serving("2030-07-01", LACK, 0)}, "现任经理和别人共同管理的时间": {"张一": {"共同管理": [{"从": "2030-07-01", "到": "2030-12-20，仍在共同管理", "和谁": "李二"}]}, "李二": {"共同管理": LACK}}, "离任经理": [{"经理": "王三", "任职日期": "2028-01-01", "离任日期": "2030-02-03"}],
             "最近一份报告里的简介": {"报告": "2030年三季报", "公布日期": "2030-10-27", "原文": "姓名 职务 任职日期张一 基金经理 2030 年 1 月 31 日 - 12 某大学硕士。李二 基金经理 2030- 07-01 - 8年 某大学博士。注：说明"}, "最早一份报告里的简介": {"报告": "2029年年报", "公布日期": "2030-03-30", "原文": "王三 总监 2028年1月1日 2030年2月3日 9 年 学士。"}, "基金经理持有本基金（万份区间）": {"2030年中报": "0"}, "变更公告": [{"公布日期": "2030-01-31", "标题": "变更公告"}]},
         3: {"区间收益率": {"近1年": returns}, "按年收益率": {"2028": {**returns, "基金": 10.0, AVG: 5.0}, "2029": {**returns, "基金": 20.0, AVG: -10.0}, "2030": returns}, "现任经理任期内": [{"经理": "张一", "上任日期": "2030-01-31", "收益率%": {k: returns[k] for k in ("基金", "沪深300", AVG)}, "风险": {"基金": risk(-10.55), "沪深300": risk(-9.0), AVG: risk(-8.0)}}], "风险": {"近1年": risk(-10.55)}, "指数风险": {"沪深300": {"近1年": risk(-9.0)}, AVG: {"近1年": risk(-8.0)}}, "持有满一定时间的结果": {"持有一年": {"基金": {"买入日": "2028-01-04 到 2029-12-20", "买入日个数": 400, "亏钱的买入日占比%": 0.0, "亏钱时的平均收益%": None, "最差一次收益%": 0.5}}}, "和合同基准比": {"报告": "2030年三季报", "截止日": q2, "收益率": {"过去三个月": {"基金": 1.0, "合同基准": 2.0, "差距": "落后 1.00 个百分点"}}}},
         4: {"每季前十大": [{"季度末": q2, "公布日期": "2030-10-27", "股票": second}, {"季度末": q1, "公布日期": "2030-07-20", "股票": first}], "最近一次完整持仓": {"季度末": q1, "公布日期": "2030-08-30", "行业占净值%": {"电子": 9.0, "汽车": 5.0, "港股，没有申万分类": 4.0}, "股票": first}, "近几期完整持仓": [{"季度末": q1, "只数": 3, "合计占净值%": 18.0, "前五大行业占净值%": {"电子": 9.0, "汽车": 5.0, "港股，没有申万分类": 4.0}}], "持仓稳定程度": [{"季度末": q1, "前十大占净值%": 18.0}, {"季度末": q2, "前十大占净值%": 18.5, "与上季重合只数": 3, "与上季重合权重%": 16.5}], "股票仓位": {q1: "90"}, "港股按全球行业分类占净值": {q1: {"工业": 4.0}, q2: "没有港股"}, "报告口径行业占净值": {q1: {"制造业": 14.0, "金融业": 0.5}},
             "买卖总额和换手率": [{"报告": "2030年中报", "公布日期": "2030-08-30", "期间": "上半年", "换手率（单边%）": 60.0, "买入股票总额": 1e8, "卖出股票总额": 2e8}], "买入前二十": {q1: [{"名称": "甲", "代码": "600001", "占期初净值": 3.0}]}, "卖出前二十": {q1: [{"名称": "乙", "代码": "000002", "占期初净值": 2.0}]}, "完整持仓的公司特征": {"公司大小": {"覆盖占净值%": 9.0}, "市盈率": {"亏损公司占净值%": 0.0}}},
         5: {"公司": [{"名称": "甲", "代码": "600001", "大小": "大（500 亿元以上）", "市值（亿元，估算）": 600.0, "PE": value, "PB": value, "股价（后复权）": {"近1年%": 1.0}, "财务": [money("20300930", 2e9), money("20291231", -1e9)]}, *({"名称": n, "代码": c, "财务": LACK} for n, c in (("乙", "00002"), ("乙", "000002"), ("丙", "600003")))]},
         7: {"全基金净资产（元）": {"2030-03-31": 3e8, q1: 2e8, q2: 3e8}, "本份额每季规模": {"2030-03-31": size(2e8, 2e8), q1: size(1e8, 1.1e8), q2: size(1e8, 1.1e8)}, "持有人结构": [{"报告期": q1, "户数": 1000, "机构%": 1.0, "个人%": 99.0, "员工%": 0.01, "管理人%": 0.0}]},
         8: {"A股前三大行业": [{"行业": "汽车", "占净值%": 5.0, "区间收益率%": {"近1年": 1.0}, "估值": LACK}], "同类比较": {"怎么挑的": "看涨跌", "和最像的基金比": {"近1年": placed("3/31"), "张一任期内": "没有做"}, "和全部主动股票基金比": {"近1年": placed("31/31")}, "近1年够像的基金数": 40, "近1年最像的十只": ["000009 别的基金A"]}},
         9: {"平均每季与上季重合只数": 3.0, "选股和择时拆分": LACK, "前十大加权市盈率": {"数值": 20.0, "覆盖占净值%": 5.0, "未计入": ["丙"]}}}
    return b, {"持有人数或净资产过低": {"结果": "有", "依据": "2030-09-30 全基金净资产 12,345 万元", "出处": "基金报告；7 规模和持有人"}}, ["申购费以外的一项"]


@pytest.fixture
def made(): return fund_sheet(*fund())


def test_seven_parts_in_order_and_none_is_empty(made):
    parts, worked = made; assert tuple(parts) == PARTS and all(len(x) > 80 for x in parts.values()) and worked and "None" not in "".join(parts.values()) and "没有%" not in "".join(parts.values())
    assert all(parts[k].startswith(f"## {k}、") for k in PARTS[1:]) and "分析日期 2030-12-20" in parts["开头"] and "现任经理：张一女士" in parts["开头"] and "相似程度 0.70 到 0.80" in parts["二"] and "申购费以外的一项" in parts["开头"]


def test_only_the_agreed_sources_without_numbers(made):
    found = {x for s in re.findall(r"〔(.+?)〕", "".join(made[0].values())) for x in re.split("；", s)}; assert found <= SOURCES, found - SOURCES


def test_the_input_is_not_changed():
    x = fund(); y = copy.deepcopy(x); fund_sheet(*x); assert x == y


def test_a_shares_and_hong_kong_shares_of_one_company_are_kept_apart(made):
    one = made[0]["一"]; assert "乙（港股） 6.0（没变）；乙 5.5（减少）；甲 5.0（不确定）；丙 2.0（新进）" in one and "共 3 次，后一个季末的股数和前一个季末比：增加 0 次、减少 1 次、没变 1 次、不确定 1 次" in one and "名单里只有 A 股，没有港股" in one and "丙" in one.split("没有财务资料的：")[1]


def test_worked_out_numbers(made):
    p = made[0]; assert "本基金收益 32.0%，同一时期偏股基金指数收益 -5.5%" in p["二"]                          # 1.1 × 1.2 and 1.05 × 0.9
    assert "比偏股基金指数低 2.5 个百分点" in p["二"] and "|上半年" not in p["一"] and "|2030 年上半年|跨前任和现任|60.0|1.00|2.00|" in p["一"]      # 12.52 − 10.06
    assert "2030-06-30 10.0，2030-09-30 9.1" in p["二"]                                        # 1.10 ÷ 1.00, then (1.10 + 0.10 paid out) ÷ 1.10
    assert "历时 9 天；到 2030-12-20 还没有回到 2030-05-01 的高点，比 2030-05-01 的高点低 3.3%" in p["三"] and "份额从 20000 万份变为 10000 万份，变化 -50.0%；单位净值从 1.0000 变为 1.1000，变化 10.0%" in p["四"] and "1.23 亿元" in p["六"]


def test_who_managed_the_fund(made):
    p = made[0]; assert "2030-07-01 起和李二共同管理，到现在" in p["开头"] and "王三 2028-01-01 到 2030-02-03。2028-01-01 以前是谁，资料没有写" in p["开头"] and "前任时期，王三，2028 到 2029 年" in p["二"] and "|2030 到 12-20|王三（到 2030-02-03）、张一（2030-01-31 起）、李二（2030-07-01 起）|" in p["二"]
    assert "李二管过的其他基金，没有已结束的" in p["四"] and "没有一段的任期收益高于偏股基金指数" in p["四"]



def test_a_manager_has_dates_only_when_not_there_the_whole_time():
    b, f, g = fund(); w = Sheet(b, f, g).who
    assert w("2030-07-01", "2030-12-20") == "张一、李二" and w("2030-06-25", "2030-12-20") == "张一、李二"                 # six days are not counted
    assert w("2030-05-01", "2030-12-20") == "张一、李二（2030-07-01 起）" and w("2028-06-01", "2030-01-10") == "王三" and w("2029-12-31", "2030-06-30") == "王三（到 2030-02-03）、张一（2030-01-31 起）"
    b[2]["离任经理"].append({"经理": "李二", "任职日期": "2029-01-01", "离任日期": "2029-06-30"}); assert w("2028-06-01", "2030-12-20", dates=False) == "王三、张一、李二"
    assert Sheet(b, f, g).who("2028-06-01", "2030-12-20") == "王三（到 2030-02-03）、李二（2029-01-01 到 2029-06-30；2030-07-01 起）、张一（2030-01-31 起）"


def test_the_size_stands_beside_the_warning_line(made):
    assert "最近一个季末 2030-09-30 的全基金规模是 3.00 亿元，比 0.50 亿元高 2.50 亿元。2030-03-31 到 2030-09-30 的 3 个季末里，没有一个低于 0.50 亿元" in made[0]["四"]
    b, f, g = fund(); b[7]["全基金净资产（元）"] = {"2030-03-31": 4.5e7, "2030-06-30": 5.2e7, "2030-09-30": 4.9e7}
    assert "是 0.49 亿元，比 0.50 亿元低 0.01 亿元。2030-03-31 到 2030-09-30 的 3 个季末里，全基金规模低于 0.50 亿元的有 2 个：2030-03-31 0.45 亿元、2030-09-30 0.49 亿元" in fund_sheet(b, f, g)[0]["四"]


def test_a_change_of_benchmark_says_whose_time_it_was():
    b, f, g = fund(); b[1]["基准变更公告"] = [{"公布日期": "2029-06-01", "标题": "变更"}, {"公布日期": "2030-06-01", "标题": "再变更"}]
    assert "2029-06-01《变更》（现任经理上任之前）；2030-06-01《再变更》（现任经理上任之后）" in fund_sheet(b, f, g)[0]["二"]


def test_nothing_points_back_to_another_place(made):
    """Every comparison names both sides where it stands."""
    text = "".join(made[0].values()); assert not [x for x in ("这组", "两边都", "两季", "在里面", "这条线", "见上表", "数字见上面", "仍比", "更高的", "上季", "上一期", "当季", "这段时间的经理", "单只最大", "发生时") if x in text]
    assert "|近1年（2029-12-20 到 2030-12-20）|10.1|1.3|8.8|3/31 接近最好|1.3|8.8|31/31 最差|" in text and "|近1年（2029-12-20 到 2030-12-20）|-10.6|1.3|-11.8|" in text      # the fund's own number stands in the row
    assert "2030-06-30（当时的经理是张一） 0" in text and "|过去三个月（2030-06-30 到 2030-09-30）|" in text and "|汽车|5.0|" in text and "|行业|2030-06-30 占净值 %|" in text


def test_a_fall_gives_the_values_on_its_days():
    b, f, g = fund(); r = b[3]["风险"]["近1年"]; r["数值"] = {"高点": 1.3925, "低点": 1.0, "最后": 1.0809, "叫法": "单位净值"}; b[3]["指数风险"]["沪深300"]["近1年"]["数值"] = {"高点": 5807.72, "低点": 3179.63, "最后": 4000.0, "叫法": "点"}; b[3]["现任经理任期内"] = LACK
    three = fund_sheet(b, f, g)[0]["三"]; assert "从 2030-05-01 的高点（单位净值 1.3925）到 2030-05-10 的低点（单位净值 1.0000），历时 9 天；到 2030-12-20（单位净值 1.0809）还没有回到 2030-05-01 的高点" in three
    assert "从 2030-05-01 的高点（5808 点）到 2030-05-10 的低点（3180 点）" in three


def test_an_industry_without_data_is_named(made): assert "有资料的几个大行业" in made[0]["三"] and "电子（占净值 9.0%）也在最大的三个行业里" in made[0]["三"]


def test_the_flags_are_three_and_an_unchecked_one_says_so(made):
    six = [x for x in made[0]["六"].splitlines() if x.startswith("- ")]; assert len(six) == 3 and six[0].startswith("- 已公告清盘或终止合同：没查到。程序没有查") and six[2].startswith("- 持有人数或净资产过低：有。2030-09-30 全基金净资产 1.23 亿元")


def test_missing_blocks_are_said_to_be_missing():
    b, f, g = fund(); b[2].update({"现任": LACK, "离任经理": LACK, "最近一份报告里的简介": LACK, "最早一份报告里的简介": LACK, "变更公告": LACK, "基金经理持有本基金（万份区间）": LACK, "现任经理和别人共同管理的时间": LACK}); b[3].update({"现任经理任期内": LACK, "和合同基准比": LACK}); b[8].update({"同类比较": LACK, "A股前三大行业": LACK})
    p, _ = fund_sheet(b, f, g); assert "现任经理：资料没有" in p["开头"] and "和合同基准的比较：资料没有" in p["二"] and "### 和同类基金比\n\n- 资料没有" in p["二"] and "None" not in "".join(p.values())


def test_fees():
    x = "\n".join(fees(FEE)); assert "合计 1.40%" in x and "不满 100 万元：1.50%" in x and "100 万元到不满 500 万元：0.80%" in x and "500 万元以上：1000元一笔" in x and "1 年到不满 2 年：0.30%" in x and "2 年以上：0" in x
    assert "申购费：页面没有写" in "\n".join(fees("申购费 申购-前端 申购-后端 -- 赎回费 0<=X天 0.00%")) and "\n".join(fees("读不出来")).count("读不出来") == 3


def test_biographies_in_the_layouts_seen():
    b = biographies("姓名 职务 说明张一 基金经理 2030- 04-28 - 11年 某大学硕士。李二 总监2030 年 1月 2 日2030年3月4日4某大学博士。注：说明", ["张一", "李二"])
    assert b == {"张一": "基金经理；2030-04-28 任职，证券从业 11 年。某大学硕士。", "李二": "总监；2030年1月2日 任职，2030年3月4日 离任，证券从业 4 年。某大学博士。"}


def test_small_rules():
    s = lambda n, price: {"股数": n, "市值（元）": n * price}; assert [share_change(s(100, 10), s(n, p)) for n, p in ((100, 5), (90, 10), (200, 5), (200, 10))] == ["没变", "减少", "不确定", "增加"]
    assert [rank(x).split()[1] for x in ("1/30", "3/30", "10/30", "20/30", "27/30", "28/30", "30/30")] == ["最好", "接近最好", "靠前", "中间", "靠后", "接近最差", "最差"]
    assert turns([("a", 10), ("b", 20), ("c", 15), ("d", 16)]) == [(("b", 20), "高点")] and months_before("2030-09-30", 3) == "2030-06-30" and months_before("2030-12-20", 12) == "2029-12-20" and sources("2 基金经理；程序按净值计算") == ("基金经理；程序计算", "")


def test_parts_are_frozen_and_older_versions_have_none(tmp_path, monkeypatch, made):
    spec = importlib.util.spec_from_file_location("equity_freeze", pathlib.Path(__file__).resolve().parents[1] / "scripts/equity/report/freeze.py"); F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F); monkeypatch.setattr(F, "HOME", tmp_path)
    p = dict(code="000000", name="测试基金", day="2030-12-20", flags={}, changes=[], parts=made[0], text="全文"); out = F.freeze("v2", {"daily": ["000000"]}, lambda c: p); back = F.load("v2", "000000"); assert back["parts"] == made[0] and list(back["parts"]) == list(PARTS)
    f = out / "000000/parts.json"; f.chmod(0o644); f.write_text("{}")
    with pytest.raises(ValueError): F.load("v2", "000000")
    monkeypatch.setattr(F, "FILES", F.FILES[:3]); F.freeze("v1", {"daily": ["000000"]}, lambda c: p); assert F.load("v1", "000000")["parts"] == {}


def test_the_program_writes_no_points_for_the_model(made): assert "先看这几条" not in "".join(made[0].values())


def test_units_of_the_whole_fund_stand_beside_the_ten_largest():
    b, f, g = fund(); b[7]["全基金净资产（元）"] = {"2030-03-31": 3e8, "2030-06-30": 2.2e8, "2030-09-30": 1.65e8}; one = fund_sheet(b, f, g)[0]["一"]      # units: 3e8, 2e8, 1.5e8
    assert "|2030-09-30|现任|-25.0|乙（港股）" in one and "|2030-06-30|现任|-33.3|甲" in one


def test_months_and_waits_are_shown_when_they_were_worked_out(made):
    b, f, g = fund(); side = lambda n, a, i, k: {"月数": n, "基金平均%": a, "指数平均%": i, "基金更好的月数": k}
    b[3]["指数上涨和没有上涨的月份"] = {"近1年": {"从": "2029-12-31", "到": "2030-11-29", "指数上涨的月份": side(7, 3.0, 2.0, 5), "指数没有上涨的月份": side(4, -3.5, -2.0, 1)}}; b[3]["最长多久没有回到前高"] = {"近1年": {"基金": {"从": "2030-02-01", "到": "2030-12-20", "天数": 322, "回到了": False}, AVG: None}, "有净值以来（2028-01-03 起）": {"基金": {"从": "2028-05-01", "到": "2029-05-01", "天数": 365, "回到了": True}}}
    p = fund_sheet(b, f, g)[0]; two, three = p["二"], p["三"]; assert "|近1年（2029-12-31 到 2030-11-29）|偏股基金指数上涨的月份|7|3.0|2.0|1.0|5|" in two and "|偏股基金指数没有上涨的月份|4|-3.5|-2.0|-1.5|1|" in two and "上涨的月份" not in three
    assert "近1年，本基金从 2030-02-01 的高点等到 2030-12-20，322 天，还没有回到这个高点；有净值以来（2028-01-03 起），本基金从 2028-05-01 的高点等到 2029-05-01，365 天，回到了这个高点〔" in three and "最长多久" not in made[0]["三"]


def test_a_limit_on_purchases_is_a_fact_in_the_chapter_on_costs(made):
    b, f, g = fund(); b[1]["还没有恢复的限购公告"] = [{"公布日期": "2030-05-01", "标题": "暂停大额申购"}]; assert "- 限购或暂停申购：2030-05-01 公告《暂停大额申购》，没有看到之后恢复的公告（只看了标题" in fund_sheet(b, f, g)[0]["五"] and "- 限购或暂停申购：资料没有（" in made[0]["五"]


def test_a_large_holder_is_named_in_the_fourth_chapter():
    b, f, g = fund(); b[7]["单个持有人占到 20% 以上"] = {"结果": "没有", "依据": "2030年中报：不存在。；2030年三季报：不存在。产品特有风险很长的一段"}
    assert "- 是否有单个持有人占到 20% 以上：没有。2030年中报：不存在；2030年三季报：不存在〔基金报告〕" in fund_sheet(b, f, g)[0]["四"]


def test_a_short_price_record_is_marked_beside_the_number():
    b, f, g = fund(); b[5]["公司"][0]["股价（后复权）"] = {"近1年%": LACK}; one = fund_sheet(b, f, g)[0]["一"]; assert "50（记录不满一年）" in one


def test_the_last_quarter_stands_in_the_opening(made): assert "最近一季（2030-09-30）只公布了前十大，合计占净值 18.5%" in made[0]["开头"]


def test_an_index_that_began_later_is_not_compared_over_the_term():
    b, f, g = fund(); b[3]["现任经理任期内"][0]["收益率%"][AVG] = None; p, _ = fund_sheet(b, f, g)
    assert "几乎一样" not in p["二"] and "|张一任期（2030-01-31 到 2030-12-20）|10.1|没有|没有做|-10.6|没有|没有做|" in p["开头"]


def test_few_peers_are_said_to_be_few(made):
    b, f, g = fund(); b[8]["同类比较"]["和最像的基金比"]["近1年"]["共几只"] = 6; assert "只有 5 只，参考价值低" in fund_sheet(b, f, g)[0]["二"] and "参考价值低" not in made[0]["二"]


def test_companies_without_a_valuation_are_counted(made): assert "前十大里没有财务资料的：乙（港股）、乙、丙" in made[0]["一"] and "港股，没有" not in "".join(made[0].values())


def test_what_a_company_does_is_given_when_the_data_have_it(made):
    b, f, g = fund(); b[5]["公司"][0]["主营业务"] = {"原文": "做零件。", "取得日期": "2030-12-20"}; one = fund_sheet(b, f, g)[0]["一"]
    assert "2030-12-20 取得，不是分析日期当时的）〔持有的公司〕：甲：做零件。没有取到的：乙（港股）、乙、丙" in one and "主营业务" not in made[0]["一"]


def test_a_payout_is_put_back_beside_the_change_in_unit_value(made): assert "变化 10.0%（期间分过红：2030-08-01 每份 0.1 元，分红会让单位净值变低；算上分红再投资，收益是 20.0%）" in made[0]["四"]


def test_a_best_year_names_the_years_it_was_picked_from():
    b, f, g = fund(); b[3]["按年收益率"]["2027"] = {**b[3]["按年收益率"]["2028"], "基金": 50.0, AVG: None}; two = fund_sheet(b, f, g)[0]["二"]
    assert "这 3 个年份里，本基金收益最高的是 2029 年" in two and "没有算进来的年份：2027 年本基金 50.0%，偏股基金指数没有这一年的数据" in two


def test_one_company_with_two_shares_is_counted_once(made): assert "|2030-09-30 前十大|乙|5.5|6.0|11.5|" in made[0]["一"]


def test_a_price_record_that_is_missing_is_not_called_short():
    b, f, g = fund(); b[5]["公司"][0]["股价（后复权）"] = LACK; assert "（记录不满" not in fund_sheet(b, f, g)[0]["一"]


def test_payouts_are_reinvested_on_their_own_day_when_daily_values_are_known():
    b, f, g = fund(); b[3]["季末再投资净值"] = {"2030-03-31": 1.0, "2030-06-30": 1.1, "2030-09-30": 1.21}; p = fund_sheet(b, f, g)[0]
    assert "算上分红再投资，收益是 21.0%" in p["四"] and "2030-06-30 10.0，2030-09-30 10.0" in p["二"]


def test_a_gap_that_rounds_to_nothing_is_called_almost_the_same():
    b, f, g = fund(); b[3]["现任经理任期内"][0]["收益率%"][AVG] = 10.03; assert "本基金比偏股基金指数几乎一样" not in (two := fund_sheet(b, f, g)[0]["二"]) and "本基金和偏股基金指数几乎一样" in two
