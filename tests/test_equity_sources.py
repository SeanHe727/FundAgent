"""Reading trades from a report and fee and scope from a fund page, with made-up text. No data, no network."""
import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts/equity"))
import report_text as R
from investment_agent.fund_sheet import fees, purchase

HEAD = "8.4.{} 累计{}金额超出期初基金资产净值2%或前20名的股票明细\n金额单位：人民币元\n序号 股票代码 股票名称 本期累计{}金额 占期初基金资产净值比例（％）\n"
TEXT = HEAD.format(1, "买入", "买入") + "1 600001 甲公司 1,200.00 3.10\n2 H00700 乙\n控股 2,300,000.50 5.20\n注：不考虑交易费用。\n" + HEAD.format(2, "卖出", "卖出") + "1 000002 丙 A 900.00 1.00\n8.4.3 买入股票的成本总额及卖出股票的收入总额\n单位：人民币元\n买入股票的成本（成交）总额 9,999.00\n"


def test_trades_largest_first_with_hong_kong():
    bought, sold = R.trades(TEXT)
    assert sorted(bought, key=lambda r: -r[2]) == [("00700", "乙控股", 2300000.5, 5.2), ("600001", "甲公司", 1200.0, 3.1)] and sold == [("000002", "丙A", 900.0, 1.0)]


def test_trades_with_a_row_that_cannot_be_read_are_not_used():
    assert R.trades(TEXT.replace("1,200.00", "1,200")) is None and R.trades("没有这两张表") is None and R.trades(TEXT.split("8.4.3")[0]) is None


row = lambda *v: '<ul class="data">' + "".join(f'<li class="">{x}</li>' for x in v) + "</ul>"
title = lambda s: f'<div class="o-title"><p class="name">{s}</p></div>'
PAGE = title("投资范围") + '<div class="g-article"><p>　　股票占\n基金资产的80％－95％。</p></div>' + title("申购费率（前端）") + row("100万元以下", "1.50%", "0.15%") + row("100万元(包含)-250万元", "1.20%", "0.12%") + row("250万元以上(包含)", "1000元/笔", "1000元/笔") + title("赎回费率") + row("7天以下", "1.50%")


def test_fund_page_keeps_the_fee_before_discounts_and_not_the_redemption_fee():
    steps, scope = R.fund_page(PAGE)
    assert steps == [["100万元以下", "1.50%"], ["100万元(包含)-250万元", "1.20%"], ["250万元以上(包含)", "1000元/笔"]] and scope == "股票占基金资产的80％－95％。" and R.fund_page("<p>别的</p>") == (None, None)


def test_second_page_is_used_only_when_the_first_leaves_the_fee_out():
    other = {"档位": R.fund_page(PAGE)[0], "来源": "同花顺基金页面", "取得日期": "2030-12-24"}; year = "销售服务费 1.20% 0.20% -- "; blank = year + "申购费 申购-前端 申购-后端 -- -- 赎回费 0<=X天 0.00%"; full = year + "申购费 申购-前端 申购-后端 0 100万 -- 1.60% 0.90% -- 赎回费 0<=X天 0.00%"
    text = "\n".join(fees(blank, other)); assert "取自同花顺基金页面，2030-12-24 取得" in text and "不满 100 万元：1.50%" in text and "100 万元到不满 250 万元：1.20%" in text and "250 万元以上：1000元一笔" in text and "不知道" not in text
    assert "1.60%" in "\n".join(fees(full, other)) and "同花顺" not in "\n".join(fees(full, other)); assert purchase(None) is None and purchase({**other, "档位": [["7天以下", "1.50%"]]}) is None
