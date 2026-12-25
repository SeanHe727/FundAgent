"""Build what the analyst reads for one fund: eight of the nine blocks (not the manager's own words) and the red flags already checked by code, turned into a sheet of seven parts (investment_agent/fund_sheet.py). Offline; the packets are never changed.

Differences from the saved packets, listed in `changes`: the last trading day of share prices is given as the day really used; snapshots carry the day they were taken; gaps between returns, time in office and the days a comparison covers are written out next to the numbers they come from."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts/equity"))
import build10 as B
from investment_agent.fund_facts import denies_large_holder, in_office, readable, section
from investment_agent.fund_sheet import fund_sheet
from investment_agent.holding_risk import both_ways, longest_wait
from investment_agent.spelled_out import large_holders, paid_by_manager, spell_out
from red_flags import red_flags

TEN = ROOT / "data/equity/ten"; TAKEN = "2026-12-22 至 23"
PERIODS = lambda day: {f"近{n}年": f"{int(day[:4]) - n}{day[4:]}" for n in (1, 3, 5)}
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


def large_holder(code, day):
    """What the last half-yearly and the last quarterly report say about a single holder with 20% or more: a fact for the analyst, not a red flag."""
    ago = f"{int(day[:4]) - 1}{day[4:]}"; due = [r for d, r in published(code, day) if d >= ago]; last = [max((r for r in due if r[4:] in ks), default=None) for ks in (("H1", "FY"), ("Q1", "Q2", "Q3", "Q4"))]
    said = {r: section(report(code, r), "单一投资者持有基金份额比例达到或超过20%的情况") if on_file(code, r) else None for r in last if r}
    return {"结果": "没查到" if not said or any(s is None for s in said.values()) else "没有" if all(map(denies_large_holder, said.values())) else "有", "依据": "；".join(f"{r}：{(s and (s if denies_large_holder(s) else holders(code, r, s)) or ('没找到这一节' if on_file(code, r) else '报告没有取到'))}" for r, s in said.items())}


def closed(code, day):
    """Notices of the last three years that limit purchases and were not followed by a resumption; closures for Hong Kong holidays or bad weather end by themselves."""
    notes = [n for n in notices(code) if n[0] <= day]; back = [d for d, t in notes if "恢复" in t and "申购" in t]
    return [{"公布日期": d, "标题": t} for d, t in notes if d >= f"{int(day[:4]) - 3}" and re.search(r"(暂停|限制|调整).{0,12}(申购|大额)", t) and not re.search(r"港股通|恢复|日暂停|销售业务|\d日至", t) and not any(x >= d for x in back)]


def gaps(code, day, blocks):
    """What is missing for this fund, in words the analyst can repeat."""
    out = ["经理有没有受过处罚（没有核对过监管网站）"]; b4, b5, b8 = blocks[4], blocks[5], blocks[8]; lack = lambda x: x in (None, B.LACK, [], {})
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
    unit, _, paid, total = B.nav(code); levels(blocks[3], (unit, total), paid); blocks[3]["季末再投资净值"] = {q: float(total[total.index <= q].iloc[-1]) for q in blocks[7]["本份额每季规模"] if total.index[0] <= q}; changes.append("最大回撤旁边写出高点、低点和最后一天的数值")
    avg = next(k for k in B.IX if "偏股型基金指数" in k); index = B.IX[avg][B.IX[avg].index <= day]; tenure = blocks[3]["现任经理任期内"]; starts = {**({f"{t['经理']}任期内": t["上任日期"] for t in tenure} if isinstance(tenure, list) else {}), **{k: d for k, d in PERIODS(day).items() if total.index[0] <= d}}
    blocks[3]["指数上涨和没有上涨的月份"] = {k: x for k, d in starts.items() if index.index[0] <= d and (x := both_ways(total, index, d))}; blocks[3]["最长多久没有回到前高"] = {k: {"基金": longest_wait(total, d), **({avg: longest_wait(index, d)} if index.index[0] <= d else {})} for k, d in {**starts, f"有净值以来（{total.index[0]} 起）": total.index[0]}.items()}; changes.append("算出指数涨跌月份里的表现，和最长多久没有回到前高")
    blocks[7]["单个持有人占到 20% 以上"] = large_holder(code, day); blocks[1]["还没有恢复的限购公告"] = closed(code, day)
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
    size = blocks[7]["全基金净资产_元"]; q = max(size); n = blocks[7]["持有人结构"][0]; people = (n["报告期"], n["户数"]) if isinstance(n, dict) and n["户数"] else None
    red = red_flags(day, {r: report(code, r) if on_file(code, r) else None for _, r in published(code, day)}, {r: d for d, r in published(code, day)}, notices(code), (q, size[q]), people); assert not re.search(r"…|\.\.\.", dumps([red, blocks[7]["单个持有人占到 20% 以上"]])), f"{code}: a passage in the red flags was cut short"
    # The first version of the skill reads neither the manager's own words nor the regression, so the analyst does not get them.
    if not everything: del blocks[6]; blocks[9].pop("日收益回归", None); changes.append("不给经理原话和日收益回归")
    lack = gaps(code, day, blocks)
    parts, _ = fund_sheet({n: readable(b) for n, b in blocks.items()}, readable(red), [readable(x) for x in lack])
    return dict(code=code, name=blocks[1]["名称"], day=day, blocks=blocks, flags=red, gaps=lack, changes=changes, parts=parts, text="\n\n".join(parts.values()))


if __name__ == "__main__":
    for c in sys.argv[1:]:
        p = prepare(c); print("####", c, p["name"], p["day"], len(p["text"]), p["changes"]); [print(k, v) for k, v in p["flags"].items()]
