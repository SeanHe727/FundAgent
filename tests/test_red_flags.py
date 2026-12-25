"""The three red flags, from invented reports and notices. No data, no network."""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parents[1]; sys.path[:0] = [str(HERE), str(HERE / "scripts/equity/report")]
from investment_agent.fund_sheet import FLAGS
from red_flags import red_flags

ENDED, AUDIT, LOW = FLAGS; DAY = "2030-12-20"; OK = "报告期内，本基金未出现连续二十个工作日基金份额持有人数量不满二百人或者基金资产净值低于五千万元的情形。"
page = lambda s: f"5.9报告期内管理人对本基金持有人数或基金资产净值预警情形的说明{s}§6"; text = lambda s, opinion="标准无保留意见": page(s) + f"审计意见类型：{opinion}"
DATES = {"2029FY": "2030-03-30", "2030Q3": "2030-10-27"}


def go(reports=None, notices=(), size=2e8): return red_flags(DAY, {"2029FY": text(OK), "2030Q3": page(OK)} | (reports or {}), DATES, list(notices), ("2030-09-30", size), ("2030-06-30", 1000))
state = lambda x: [x[k]["结果"] for k in FLAGS]


def test_nothing_wrong(): x = go(); assert list(x) == list(FLAGS) and state(x) == ["没有"] * 3 and "20,000 万元，不低于预警线" in x[LOW]["依据"]


def test_a_report_that_says_so(): x = go({"2030Q3": page("报告期内，本基金出现连续六十个工作日基金资产净值低于五千万元的情形。")}, size=4.9e7); assert state(x) == ["没有", "没有", "有"] and "2030Q3 报告原文" in x[LOW]["依据"] and "4,900 万元，低于预警线" in x[LOW]["依据"]


def test_a_notice_counts_even_when_no_report_has_said_it_yet():
    for title in ("关于某基金资产净值连续低于5000万元的提示性公告", "关于某基金基金合同可能终止的提示性公告"): x = go(notices=[("2030-12-20", title)]); assert state(x) == ["没有", "没有", "有"] and title in x[LOW]["依据"]
    assert state(go(notices=[("2029-12-01", "关于某基金资产净值连续低于5000万元的提示性公告"), ("2030-12-21", "关于某基金基金合同终止的公告"), ("2030-05-01", "关于终止某公司办理销售业务的公告"), ("2030-06-01", "某基金基金份额净值估值调整的公告")])) == ["没有"] * 3      # too old, after the day, or about something else


def test_the_end_of_the_fund():
    for title in ("关于某基金基金合同终止及基金财产清算的公告", "关于某基金基金合同终止及基金财产清算的提示性公告", "某基金清算报告提示性公告"): assert state(go(notices=[("2030-11-01", title)])) == ["有", "没有", "没有"], title
    for title in ("关于某基金可能触发基金合同终止情形的提示性公告", "关于召开持有人大会审议终止基金合同有关事项的公告"): assert state(go(notices=[("2030-11-01", title)])) == ["没有", "没有", "有"], title


def test_the_opinion_of_the_auditor(): assert state(go({"2029FY": text(OK, "带强调事项段的无保留意见")}))[1] == "有"


def test_what_could_not_be_read_is_never_called_no():
    assert state(go({"2029FY": None})) == ["没有", "没查到", "没查到"] and state(go({"2030Q3": "没有这一节"}))[2] == "没查到" and state(go({"2030Q3": page("详见基金公告中关于规模的说明。")}))[2] == "没查到"
