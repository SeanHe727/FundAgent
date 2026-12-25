"""Facts that a reader would otherwise have to work out or could easily misread, written next to the numbers they come from.
Nothing that is already in the blocks is changed or removed. Nothing here reads files or the network."""
import re
from datetime import date

INDEXES = ("沪深300", "中证1000", "中证偏股型基金指数 930950")
is_number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
points = lambda own, other: round(own - other, 2)


def gap(own, other, name):
    """Who is ahead, and by how much, in words: -17.67 against 17.54 -> 基金落后合同基准 35.21 个百分点."""
    d = points(own, other); return f"基金和{name}相同" if d == 0 else f"基金{'领先' if d > 0 else '落后'}{name} {abs(d):.2f} 个百分点"


def how_long(first, last):
    """Time in office in whole years and months: 2019-07-05 to 2026-12-21 -> 7 年 5 个月."""
    a, b = date.fromisoformat(first), date.fromisoformat(last); n = (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day); y, m = divmod(n, 12)
    return " ".join(x for x in (f"{y} 年" if y else "", f"{m} 个月" if m else "") if x) or "不到 1 个月"


def spell_out(blocks, serving, last):
    """Adds to the blocks of one fund. serving: [(name, first day, years in the trade)] of the managers in office."""
    who = blocks[2]["现任"]; start = {n: d for n, d, _ in serving if n}
    for n, w in who.items() if isinstance(who, dict) else ():
        if m := re.match(re.escape(n) + "(先生|女士)", w["简历"]): w["称呼"] = m[1]
        if n in start: w["管理本基金的时间"] = f"{start[n]} 到 {last}，{how_long(start[n], last)}"
    b = blocks[3]; goal = b["和合同基准比"]
    if isinstance(goal, dict):
        for x in goal["收益率"].values(): x["差距"] = gap(x["基金"], x["合同基准"], "合同基准")
    ahead = lambda row: {k: points(row["基金"], row[k]) for k in INDEXES if is_number(row.get("基金")) and is_number(row.get(k))}
    b["基金和指数的差距_百分点"] = {"说明": "基金收益减去指数收益；正数是基金领先，负数是基金落后", "按年": {f"{y}（到 {last}）" if y == last[:4] else y: d for y, r in b["按年收益率"].items() if (d := ahead(r))}, "区间": {n: d for n, r in b["区间收益率"].items() if (d := ahead(r))}, **({"任期内": {t["经理"]: d for t in b["现任经理任期内"] if (d := ahead(t["收益率%"]))}} if isinstance(b["现任经理任期内"], list) else {})}
    peers = blocks[8].get("同类比较")
    if isinstance(peers, dict):
        terms = {f"{t['经理']}任期内": t["上任日期"] for t in b["现任经理任期内"]} if isinstance(b["现任经理任期内"], list) else {}; year, rest = int(last[:4]), last[4:]
        near = peers["和最像的基金比"]; peers["相似度说明"] = "去掉大盘共同涨跌以后，每天涨跌的相似程度；1 是完全同步，0 是没有关系；写的是名单里最低到最高"
        for group in (near, peers["和全部主动股票基金比"]):
            for n, x in group.items():
                if not isinstance(x, dict): continue
                since = terms.get(n) and f"{terms[n]} 到 {last}" or ((m := re.fullmatch(r"近(\d)年", n)) and f"{year - int(m[1])}{rest} 之后到 {last}")
                if since: group[n] = {"时间段": since, **x}
        for n in ("近3年", "近5年"): near.setdefault(n, "没有做这一段的比较；别的时间段的数字不能用在这里")
    return blocks


AMOUNT = r"(\d{1,3}(?:,\d{3})*\.\d\d|-)"
HOLDER = re.compile(rf"(\d{{1,2}}) ((?:20\d{{6}} ?- ?20\d{{6}}[,，、]? ?)+) {AMOUNT} {AMOUNT} {AMOUNT} {AMOUNT} (\d+(?:\.\d+)?) ?%")


def large_holders(passage):
    """The table of holders that reached 20%, one sentence per holder, or None when a row cannot be read with certainty.
    passage: the section as extracted from the report, spaces kept."""
    t = re.sub(r"\s+", " ", passage).split("产品特有风险")[0]; rows = list(HOLDER.finditer(t))
    if not rows or len(re.findall(r"20\d{6} ?- ?20\d{6}", t)) != sum(len(re.findall(r"20\d{6} ?- ?20\d{6}", m[2])) for m in rows) or [int(m[1]) for m in rows] != list(range(1, len(rows) + 1)): return None
    out = []; iso = lambda d: f"{d[:4]}-{d[4:6]}-{d[6:]}"
    for m in rows:
        had, bought, sold, left = (0.0 if x == "-" else float(x.replace(",", "")) for x in m.group(3, 4, 5, 6))
        if abs(had + bought - sold - left) > 0.011: return None
        when = "、".join(f"{iso(a)} 到 {iso(b)}" for a, b in re.findall(r"(20\d{6}) ?- ?(20\d{6})", m[2]))
        out.append(f"第 {m[1]} 位持有人自己一家在 {when} 达到或超过 20%；期初 {had:,.2f} 份，期内申购 {bought:,.2f} 份、赎回 {sold:,.2f} 份，期末 {left:,.2f} 份，占 {m[7]}%" + ("，已全部赎回" if sold and not left else "，没有赎回" if not sold else ""))
    return "；".join(out) + ("。以上每位分开计算，不是合计；" if len(out) > 1 else "。") + "序号只在这一份报告里有效"


def paid_by_manager(passage):
    """The sentence that says the management company pays some of the fund's costs, or None."""
    m = re.search(r"[^。；]*由(?:本)?基金管理人(?:自行)?承担[^。；]*", re.sub(r"\s+", "", passage or "")); return m and re.sub(r"^(同时|此外|另外)，", "", m[0])
