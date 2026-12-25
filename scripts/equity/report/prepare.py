"""Build what the analyst reads for one fund: eight of the nine blocks (not the manager's own words) and the red flags already checked by code, turned into a sheet of seven parts (investment_agent/fund_sheet.py). Offline; the packets are never changed.

Differences from the saved packets, listed in `changes`: the last trading day of share prices is given as the day really used; snapshots carry the day they were taken; gaps between returns, time in office and the days a comparison covers are written out next to the numbers they come from."""
import json, re, sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts/equity"))
import build10 as B
from investment_agent.fund_facts import audit_opinion, denies_large_holder, distinct, in_office, readable, section
from investment_agent.fund_sheet import fund_sheet
from investment_agent.spelled_out import large_holders, paid_by_manager, spell_out

TEN = ROOT / "data/equity/ten"; TAKEN = "2026-12-22 至 23"
NAMES = {1: "基金档案", 2: "基金经理", 3: "业绩和风险", 4: "持仓", 5: "持有的公司", 6: "经理原话", 7: "规模和持有人", 8: "同类和大盘背景", 9: "程序估算"}
squeeze = lambda s: re.sub(r"\s+", "", s)
dumps = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def on_file(code, kind): return (TEN / f"text/{code}/{kind}.txt").exists()
def report(code, kind): return squeeze(B.R.clean((TEN / f"text/{code}/{kind}.txt").read_text()))


def holders(code, kind, s):
    """The section on holders above 20% (s, without spaces) with its table written out, or as it is when the table cannot be read with certainty."""
    t = B.R.clean((TEN / f"text/{code}/{kind}.txt").read_text()); at = [m.end() for m in re.finditer(r"\s*".join("达到或超过20%的情况"), t)]; x = at and large_holders(t[at[-1]:]); rest = s.split("产品特有风险", 1)
    return x + ("。产品特有风险" + rest[1] if len(rest) == 2 else "") if x else s


def published(code, day):
    """Every periodic report made public by the analysis date, oldest first: (date, "2026Q3"). Some may not be on file."""
    return sorted((d, f"{y}{k}") for (y, k), d in B.published(code).items() if d <= day)


def notices(code):
    return sorted((r["fbsj"][:10], r["title"]) for r in B.rows(B.saved(f"sina/{code}/notices.json")))


def flags(code, day, blocks):
    """R1 R2 R4 R5 R7 R8 R9 R10 R11 R12, from data only. A report that was published but is not on file means 没查到, never 没有."""
    out = {}; put = lambda k, s, why, src: out.__setitem__(k, {"结果": s, "依据": why, "出处": src}); ago = f"{int(day[:4]) - 1}{day[4:]}"
    b = {n: blocks[n] for n in blocks}; due = [r for d, r in published(code, day) if d >= ago]; recent = [r for r in due if on_file(code, r)]; lost = [r for r in due if r not in recent]; gap = f"{'、'.join(lost)} 的报告没有取到；" if lost else ""; last = {k: max((r for r in due if r[4:] in ks), default=None) for k, ks in (("season", ("Q1", "Q2", "Q3", "Q4")), ("half", ("H1", "FY")))}
    # R1: the notice that ends the fund itself, not one that ends a seller's service
    end = [(d, t) for d, t in notices(code) if d <= day and re.search(r"基金合同终止|财产清算|清算报告", t)]; may = [x for x in end if re.search("可能|提示", x[1])]; done = [x for x in end if x not in may]; x = done or may
    put("R1", "有" if done else "没有", "；".join(f"{d} 公告《{t}》" for d, t in x) + ("；只是提示可能终止，还没有公告终止" if may and not done else "") or "只看了公告标题，标题里没有基金合同终止或清算", "基金公告标题")
    # R2
    y = max((r for d, r in published(code, day) if r.endswith("FY")), default=None); s = audit_opinion(report(code, y)) if y and on_file(code, y) else None
    put("R2", "没查到" if not s else "没有" if s == "标准无保留意见" else "有", f"{y} 年度报告的审计意见类型：{s}" if s else f"{y or '最近的年度报告'} 没有取到，或没有找到审计意见", "基金年度报告")
    # R4
    said = {r: section(report(code, r), "资产净值预警说明") or section(report(code, r), "资产净值预警情形的说明") for r in recent}; bad = {r: s for r, s in said.items() if s and re.search(r"(出现|存在|发生)[^。]{0,40}(低于5000万元|低于5,000万元|低于五千万元|不满200人|不满二百人)", re.sub(r"(未|没有|不)(出现|存在|发生)[^；。]*", "", s))}
    unread = {r: s for r, s in said.items() if s and r not in bad and not re.search("未|没有|无|不存在", s)}    # words this program does not know: neither 有 nor 没有
    size = b[7]["全基金净资产_元"]; q = max(size); n = b[7]["持有人结构"][0]; tail = f"{q} 全基金净资产 {size[q] / 1e4:,.0f} 万元（预警线 5,000 万元）" + (f"；{n['报告期']} 持有人 {n['户数']:,.0f} 户（预警线 200 人）" if isinstance(n, dict) and n["户数"] else "")
    put("R4", "有" if bad else "没查到" if lost or unread or not said or any(s is None for s in said.values()) else "没有", gap + (f"{'；'.join(f"{'、'.join(r)} 报告原文" + (f'（文字取自 {r[0]}，其余相同或只是截止日期更早）' if len(r) > 1 else '') + f'：{x}' for r, x in distinct(bad))}；" if bad else f"程序认不出下面的说法是有还是没有，列出原文：{'；'.join(f'{r}：{s}' for r, s in unread.items())}；" if unread else f"{'、'.join(said)} 的预警说明，都没有说基金出现过持有人不满 200 人或净资产低于 5,000 万元的情形；") + tail, "基金报告；7 规模和持有人")
    # R5 and R9: people still serving, from the latest report
    bio = b[2]["最近一份报告里的简介"]; bio = bio["原文"] if isinstance(bio, dict) else ""; people = list(b[2]["现任"]) if isinstance(b[2]["现任"], dict) else []; serving = in_office(bio, people); starts = [d for _, d, _ in serving]; known = bool(serving)
    put("R5", "没查到" if not known else "有" if max(starts) > ago else "没有", f"现任经理 {'、'.join(people) or '姓名没有取到'}，任职日期 {'、'.join(starts) or '没有取到'}；{ago} 以后上任的才算不到一年", "2 基金经理")
    total = B.nav(code)[3]; season = {}
    for s in starts:
        y, k = int(s[:4]), (int(s[5:7]) - 1) // 3; a = total[total.index < f"{y}-{3 * k + 1:02d}-01"]; z = total[total.index <= f"{y}-{3 * k + 3:02d}-31"]; season[s] = (z.iloc[-1] / a.iloc[-1] - 1) * 100
    then = [(n, d, y, y is not None and y - (date.fromisoformat(q) - date.fromisoformat(d)).days / 365.25) for n, d, y in serving]; hit = [x for x in then if season[x[1]] < -15]    # the report gives years in the trade today; the flag asks about the day of taking over
    put("R9", "没查到" if not known or any(y is None for _, _, y, _ in then) else "有" if any(t < 2 for *_, t in hit) else "没有", "；".join(f"{n or '现任经理'} {s} 接任，接任的这一季（{s[:4]} 年第 {(int(s[5:7]) - 1) // 3 + 1} 季度）基金收益 {season[s]:.2f}%，跌 15% 以上才算大跌" + ("；从业年限没有取到" if y is None else f"；最近一份报告写从业 {y:g} 年，往回推，接任时约 {max(t, 0):.1f} 年，不到 2 年才算新手") for n, s, y, t in then), "2 基金经理；程序按净值计算")
    # R7
    notes = [n for n in notices(code) if n[0] <= day]; x = [(d, t) for d, t in notes if ago < d <= day and "业绩比较基准" in t]; put("R7", "有" if x else "没有", "；".join(f"{d} 公告《{t}》" for d, t in x) or f"只看了公告标题，{ago} 之后的标题里没有调整业绩比较基准", "1 基金档案；基金公告标题")
    # R8
    old = f"{int(q[:4]) - 1}{q[4:]}"; r = size.get(old) and size[q] / size[old]; put("R8", "没查到" if not r else "有" if r >= 2 else "没有", (f"全基金净资产 {old} 是 {size[old] / 1e4:,.0f} 万元，" if r else f"没有 {old} 的规模，") + f"{q} 是 {size[q] / 1e4:,.0f} 万元" + (f"，是 {old} 的 {r:.2f} 倍，2 倍以上才算翻倍" if r else ""), "7 规模和持有人")
    # R10
    said = {r: section(report(code, r), "单一投资者持有基金份额比例达到或超过20%的情况") if on_file(code, r) else None for r in (last["half"], last["season"]) if r}
    put("R10", "没查到" if not said or any(s is None for s in said.values()) else "没有" if all(map(denies_large_holder, said.values())) else "有", "；".join(f"{r}：{(s and (s if denies_large_holder(s) else holders(code, r, s)) or ('没找到这一节' if on_file(code, r) else '报告没有取到'))}" for r, s in said.items()), "基金报告")
    # R11
    top = b[4]["每季前十大"][0]; x = [s["名称"] for s in top["股票"] if "ST" in s["名称"].upper()]; put("R11", "有" if x else "没有", f"{top['季度末']} 前十大" + ("里有 " + "、".join(x) if x else "的名称里没有 ST"), "4 持仓")
    # R12: a limit not followed by a resumption; closures for Hong Kong holidays or bad weather end by themselves
    lim = [(d, t) for d, t in notes if re.search(r"(暂停|限制|调整).{0,12}(申购|大额)", t) and not re.search(r"港股通|恢复|日暂停|销售业务|\d日至", t)]; res = [d for d, t in notes if "恢复" in t and "申购" in t]; x = [y for y in lim if not any(d >= y[0] for d in res) and y[0] >= f"{int(day[:4]) - 3}"]; hol = [(d, t) for d, t in notes if ago < d <= day and "港股通" in t and "暂停" in t]
    put("R12", "有" if x else "没有", ("；".join(f"{d} 公告《{t}》" for d, t in x) if x else "公告标题里没有仍有效的限购或暂停申购") + ("；港股通休市日会按惯例暂停申购" if hol else ""), "基金公告标题（只看标题，未核对销售页面）")
    return out


def gaps(code, day, blocks):
    """What is missing for this fund, in words the analyst can repeat."""
    out = []; b4, b5, b8 = blocks[4], blocks[5], blocks[8]; lack = lambda x: x in (None, B.LACK, [], {})
    due = [r for _, r in published(code, day)]; first = next((i for i, r in enumerate(due) if on_file(code, r)), 0); lost = [r for r in due[first:] if not on_file(code, r)]
    if lost: out.append(f"{'、'.join(lost)} 的定期报告已经公布，但没有取到")
    if re.search(r"申购-后端(?: --)+ 赎回费", str(blocks[1]["费率"])) and not blocks[1].get("另一来源的申购费"): out.append("申购费")
    if lack(blocks[2]["现任"]): out.append("现任经理的履历和管过的其他基金")
    for k, w in (("现任经理任期内", "现任经理任期内的收益和风险"), ("和合同基准比", "和合同基准的比较")):
        if lack(blocks[3][k]): out.append(w)
    x = blocks[3]["和合同基准比"]
    end = lambda r: r[:4] + {"H1": "Q2", "FY": "Q4"}.get(r[4:], r[4:])      # reports of the same day
    if not lack(x) and end(x["报告"]) < max(map(end, due)): out.append(f"和合同基准的比较只到 {x['报告']}，不是最近的表现")
    c = b4["完整持仓的公司特征"]["公司大小"]["覆盖占净值%"]; out.append(f"完整持仓里，有公司资料的只占净资产 {c}%，其余公司没有财务和估值" + ("；所以整只基金持有的公司偏大还是偏小、偏贵还是便宜，都不能判断" if c < 50 else ""))
    if lack(blocks[2]["离任经理"]) or any(r["经理"] == "姓名没有读到" for r in blocks[2]["离任经理"] if isinstance(r, dict)): out.append("有离任经理的姓名没有读到")
    x = [f["名称"] for f in b5["公司"] if lack(f["财务"])]
    if x: out.append(f"前十大里没有财务的公司：{'、'.join(x)}")
    if lack(b8.get("同类比较")): out.append("同类基金的收益、风险和排名")
    return out


def levels(b, fund, paid):
    """The value at the high, at the low and on the last day beside every fall in block 3, so that the sheet can name both sides of the comparison. fund: unit
    NAV and total return; the unit NAV is what people know, but a payout since the high makes it wrong for this."""
    unit, total = fund; falls = [("基金", x) for x in b["风险"].values()] + [(k, x) for k, v in b["指数风险"].items() for x in v.values()] + [(k, x) for t in (b["现任经理任期内"] if isinstance(b["现任经理任期内"], list) else []) for k, x in t["风险"].items()]
    for k, x in falls:
        if not isinstance(x, dict) or "恢复日" not in x: continue
        high, low = x["回撤前高点"], x["回撤最低日"]; plain = k == "基金" and not len(paid[paid.index > high]); s = B.IX[k][B.IX[k].index <= total.index[-1]] if k != "基金" else unit if plain else total
        assert abs((s[low] / s[high] - 1) * 100 - x["最大回撤%"]) < .02, f"{k}: the fall from {high} to {low} does not come out the same"
        x["数值"] = {"高点": round(float(s[high]), 4), "低点": round(float(s[low]), 4), "最后": round(float(s.iloc[-1]), 4), "叫法": "点" if k != "基金" else "单位净值" if plain else "按分红再投资算的净值"}


def prepare(code, everything=False):
    blocks = {n: json.loads((B.OUT / f"{code}/{n}_{t}.json").read_text()) for n, t in NAMES.items()}; day = blocks[1]["截止日"]; changes = []
    for f in blocks[5]["公司"]:
        if isinstance(f["股价_后复权"], dict): p = B.price(f["代码"]); f["股价_后复权"]["最后交易日"] = p.index[p.index <= day][-1]
    changes.append(f"股价涨跌本来就算到 {day}，只把标注的最后交易日改对"); blocks[1]["费率取得日期"] = TAKEN; blocks[1]["新浪现在的基准取得日期"] = TAKEN; blocks[2]["现任经理名单取得日期"] = TAKEN; changes.append("费率、新浪现在的基准、现任经理名单注明取得日期")
    bio = blocks[2]["最近一份报告里的简介"]; now = blocks[2]["现任"]; spell_out(blocks, in_office(bio["原文"], list(now)) if isinstance(bio, dict) and isinstance(now, dict) else [], day); changes.append("写出基金和指数、合同基准的差距，经理任职多久，同类比较各是哪段时间")
    r = max((r for _, r in published(code, day) if on_file(code, r)), key=lambda r: r[:4] + {"H1": "Q2", "FY": "Q4"}.get(r[4:], r[4:]), default=None); x = r and paid_by_manager(section(report(code, r), "资产净值预警说明") or section(report(code, r), "资产净值预警情形的说明"))
    if x: blocks[1]["由基金管理人承担的费用"] = {"报告": r, "原文": x}
    unit, _, paid, total = B.nav(code); levels(blocks[3], (unit, total), paid); changes.append("最大回撤旁边写出高点、低点和最后一天的数值")
    late = []      # nothing published after the analysis date, block by block
    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("公布日期", "日期", "最后交易日", "最后净值日", "算到") and isinstance(v, str) and (m := re.fullmatch(r"(\d{4})-?(\d\d)-?(\d\d)", v)) and "-".join(m.groups()) > day: late.append((path + "/" + k, v))
                if re.fullmatch(r"\d{4}-\d\d-\d\d", k) and k > day: late.append((path, k))
                walk(v, path + "/" + k)
        elif isinstance(x, list): [walk(v, path) for v in x]
    for n, b in blocks.items(): walk(b, str(n))
    assert not late, late
    red = flags(code, day, blocks); assert not re.search(r"…|\.\.\.", dumps(red)), f"{code}: a passage in the red flags was cut short"
    # The first version of the skill reads neither the manager's own words nor the regression, so the analyst does not get them.
    if not everything: del blocks[6]; blocks[9].pop("日收益回归", None); changes.append("不给经理原话和日收益回归")
    lack = gaps(code, day, blocks)
    parts, _ = fund_sheet({n: readable(b) for n, b in blocks.items()}, readable(red), [readable(x) for x in lack])
    return dict(code=code, name=blocks[1]["名称"], day=day, blocks=blocks, flags=red, gaps=lack, changes=changes, parts=parts, text="\n\n".join(parts.values()))


if __name__ == "__main__":
    for c in sys.argv[1:]:
        p = prepare(c); print("####", c, p["name"], p["day"], len(p["text"]), p["changes"]); [print(k, v) for k, v in p["flags"].items()]
