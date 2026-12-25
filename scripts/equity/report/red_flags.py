"""The three red flags a program checks: serious, and plain to see in what was published. Everything that needs weighing up is left to the analyst (skills/fund_analyst).

Pure function, no files. 有 rests on words that were published; what was not on file or could not be read is 没查到, never 没有."""
import re
from investment_agent.fund_facts import audit_opinion, distinct, section, warned

SMALL = r"(?:资产净值|净资产).{0,20}(?:低于|预警)|持有人.{0,12}(?:不满|不足|低于)"      # titles of notices about too few assets or holders
END = r"基金合同终止|终止基金合同|财产清算|清算报告|可能.{0,10}(?:终止|清算)"
NOT_YET = r"可能|或将|拟|触发|召开|审议|议案|资产净值.{0,20}低于"      # an end that is only feared or proposed is a warning; 提示 alone does not make it one


def red_flags(day, reports, dates, notices, size, people=None):
    """reports: {"2026Q3": its text without spaces, or None when it is not on file}, all published by day; dates: {"2026Q3": the day it was published};
    notices: [(day, title)]; size: (quarter end, net assets of the whole fund in yuan); people: (report day, number of holders)."""
    ago = f"{int(day[:4]) - 1}{day[4:]}"; known = [(d, t) for d, t in notices if d <= day]; put = lambda s, why, src: {"结果": s, "依据": why, "出处": src}; told = lambda x: "；".join(f"{d} 公告《{t}》" for d, t in x)
    low = [(d, t) for d, t in known if d >= ago and (re.search(SMALL, t) or re.search(END, t) and re.search(NOT_YET, t))]; ended = [(d, t) for d, t in known if re.search(END, t) and not re.search(NOT_YET, t)]
    out = {"已公告清盘或终止合同": put("有" if ended else "没有", told(ended) or "只看了公告标题，标题里没有基金合同已经终止或清算", "基金公告标题")}

    y = max((r for r in reports if r.endswith("FY")), default=None); s = audit_opinion(reports[y]) if y and reports[y] else None
    out["年报审计意见不是标准意见"] = put("没查到" if not s else "没有" if s == "标准无保留意见" else "有", f"{y} 年度报告的审计意见类型：{s}" if s else f"{y or '最近的年度报告'} 没有取到，或没有找到审计意见", "基金年度报告")

    due = {r: t for r, t in reports.items() if dates[r] >= ago}; lost = [r for r, t in due.items() if not t]; said = {r: section(t, "资产净值预警说明") or section(t, "资产净值预警情形的说明") for r, t in due.items() if t}
    found = {r: warned(s) for r, s in said.items() if s}; bad = {r: said[r] for r, k in found.items() if k == "有"}; unread = {r: said[r] for r, k in found.items() if not k}; silent = [r for r, s in said.items() if not s]
    state = "有" if bad or low else "没查到" if lost or unread or silent or not said else "没有"; why = [told(low)] if low else []
    why += [f"{'、'.join(r)} 报告原文" + (f"（文字取自 {r[0]}，其余相同或只是截止日期更早）" if len(r) > 1 else "") + f"：{x}" for r, x in distinct(bad)]
    if lost: why.append(f"{'、'.join(lost)} 的报告没有取到")
    if silent: why.append(f"{'、'.join(silent)} 里没找到预警说明这一节")
    if unread: why.append("程序认不出下面的说法是有还是没有，列出原文：" + "；".join(f"{r}：{s}" for r, s in unread.items()))
    if state == "没有": why.append(f"{'、'.join(said)} 的预警说明，都没有说基金出现过持有人不满 200 人或净资产低于 5,000 万元的情形，公告标题里也没有")
    why.append(f"查的是 {ago} 以来的报告和公告；{size[0]} 全基金净资产 {size[1] / 1e4:,.0f} 万元，{'低于' if size[1] < 5e7 else '不低于'}预警线 5,000 万元" + (f"；{people[0]} 持有人 {people[1]:,.0f} 户，{'低于' if people[1] < 200 else '不低于'}预警线 200 户" if people else ""))
    out["持有人数或净资产过低"] = put(state, "；".join(why), "基金报告；基金公告标题；7 规模和持有人"); return out
