"""One fund's data blocks turned into the sheet the analyst reads: seven parts of Markdown, one for each chapter and one that goes in front of all of them.

Pure functions, no files, no network, no model. The rules are fixed and hold for any fund: field names are said once, in table heads; texts are kept
word for word; percentages have one decimal; long lists keep their largest entries and say what the rest adds up to. Nothing is estimated: what the
data do not have is written as 没有. Differences and sums are worked out from the unrounded numbers, and every worked-out number is returned with its sum.
"""
import datetime as dt
import html
import re
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

PARTS = ("开头", "一", "二", "三", "四", "五", "六")
FEW = 20      # fewer alike funds than this make a weak comparison
TURN, SAME_VALUE, HANDOVER, SHOWN, MOST = .2, .05, 10, 80, 50      # a turning point; shares up and price down alike; days in a period that count as managing; holdings listed up to this share of the fund; and never more than this many
LINE = 5e7      # yuan; a fund below it for long has to say so in its reports
MONTHS = {"过去三个月": 3, "过去六个月": 6, "过去一年": 12, "过去三年": 36, "过去五年": 60, "过去七年": 84, "过去十年": 120}
FLAGS = {"R1": "已公告清盘或终止合同", "R2": "年报审计意见不是标准意见", "R3": "经理因投资行为被立案或严重处罚", "R4": "持有人数或净资产过低的预警", "R5": "现任经理任职不到一年", "R6": "连续两期持仓和合同方向明显不符", "R7": "最近一年改过业绩比较基准", "R8": "规模一年内翻倍以上", "R9": "大跌的季度换经理，接手的人从业不到两年", "R10": "单个持有人占 20% 以上", "R11": "前十大里有 ST 公司", "R12": "限购或暂停申购"}
FIRST = "### 先看这几条\n\n由程序算好，对象、日期和比较都写全了，可以照用；后面是明细。\n"
NOT_CHECKED = {"R3": "程序没有查。资料里没有处罚记录，也没有核对过监管网站", "R6": "程序没有查。对照开头的投资目标、投资范围原文和第一章的行业表判断"}
RISK, HOLD, SPAN = "最大回撤%", "占净值", "近5年"
day = dt.date.fromisoformat
number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
rows_of = lambda x: x if isinstance(x, list) else []
fields = lambda x: x if isinstance(x, dict) else {}


def rounded(v, digits=1): return str(Decimal(str(v)).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP))
def show(v, digits=1, none="没有"): return rounded(v, digits) if number(v) else none
def alike(s): return re.sub(r"\d\.\d+", lambda m: rounded(m[0], 2), s)      # "0.7 到 0.78" -> "0.70 到 0.78"
def percent(v): return f"{show(v)}%" if number(v) else "没有"
def iso(d): return "-".join(x.zfill(2) for x in re.split(r"[/-]", d))
def share(s): return s["名称"], len(s["代码"]) == 5      # one share: a company's Hong Kong shares (five digits) are not its A shares; a new code of the same company is no new share


def months_before(d, months):
    """The same day some months earlier; the end of a month stays the end of a month."""
    d = day(d); y, m = divmod(d.year * 12 + d.month - 1 - months, 12); last = (dt.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1) - dt.timedelta(1)).day
    return str(dt.date(y, m + 1, last if (d + dt.timedelta(1)).day == 1 else min(d.day, last)))


def rank(s):
    """"30/31" with the word its place stands for."""
    a, n = map(int, s.split("/")); p = a / n
    return f"{s} " + ("最好" if a == 1 else "最差" if a == n else "接近最好" if p <= .1 else "靠前" if p <= 1 / 3 else "中间" if p <= 2 / 3 else "靠后" if p <= .9 else "接近最差")


def turns(pairs):
    """[((day, value), "高点" or "低点")]: every extreme after which the series went back by more than TURN."""
    p = sorted(pairs); top, way, out = p[0], 0, []
    for q in p[1:]:
        if way >= 0 and q[1] >= top[1] or way <= 0 and q[1] <= top[1]: way = way or (1 if q[1] > top[1] else -1); top = q
        elif top[1] and abs(q[1] / top[1] - 1) >= TURN: out.append((top, "高点" if way > 0 else "低点")); way = -way; top = q
    return out


def table(head, rows):
    return "\n".join("|" + "|".join(map(str, r)) + "|" for r in (head, ["-"] * len(head), *rows)) + "\n"


def share_change(before, now):
    """How the number of shares moved between two quarters. More shares at a price lower in the same proportion can be a split, which the data do not record."""
    n0, n1 = before["股数"], now["股数"]; p0, p1 = before["市值（元）"] / n0, now["市值（元）"] / n1
    return "没变" if n0 == n1 else "减少" if n1 < n0 else "不确定" if p1 < p0 and abs(n1 * p1 / (n0 * p0) - 1) <= SAME_VALUE else "增加"


def biographies(text, names):
    """{name: biography} from a report's table of managers: without the table head, the notes and stray spaces, the dates and years of the table named, the rest word for word."""
    t = re.sub(r"(?<=[\u4e00-\u9fff\d；，。、（）])\s+(?=[\u4e00-\u9fff\d；，。、（）])", "", text.split("注：")[0]); at = sorted((t.find(n), n) for n in set(names) if n in t); out = {}; date = r"(\d{4} ?[年-] ?\d{1,2} ?[月-] ?\d{1,2}日?)"
    for (a, n), b in zip(at, [x[0] for x in at[1:]] + [len(t)]):
        s = t[a + len(n):b].strip(); m = re.match(rf"(.*?){date}\s*(?:-|{date})\s*(\d{{1,2}})(?!\d)\s*年?(.*)", s, re.S)
        out[n] = f"{m[1].strip()}；{m[2].replace(' ', '')} 任职，" + (f"{m[3].replace(' ', '')} 离任，" if m[3] else "") + f"证券从业 {m[4]} 年。{m[5].strip()}" if m else s
    return out


def purchase(other):
    """The purchase fee from a second page: {档位: [[amount, rate], ...], 来源, 取得日期}. None when an amount or a rate has another form."""
    out = []
    for amount, rate in fields(other).get("档位") or []:
        a = re.fullmatch(r"(\d+)万元以下|(\d+)万元\(包含\)-(\d+)万元|(\d+)万元以上\(包含\)", amount); r = re.fullmatch(r"([\d.]+%)|(\d+元)/笔", rate)
        if not a or not r: return None
        out.append(f"  - {f'不满 {a[1]} 万元' if a[1] else f'{a[2]} 万元到不满 {a[3]} 万元' if a[2] else f'{a[4]} 万元以上'}：{r[1] or r[2] + '一笔'}")
    return [f"- 申购费（标准价，按一次买入的金额，销售平台可能打折；取自{other['来源']}，{other['取得日期']} 取得）〔基金档案〕：", *out] if out else None


def fees(page, other=None):
    """Lines on what the fund costs, read from the text of its fee page; the purchase fee from another page (see purchase) when this one leaves it
    out. A page that cannot be read says so; nothing is guessed."""
    t = html.unescape(page or ""); out = []; m = re.search(r"销售服务费 ([\d.]+)% ([\d.]+)% (?:([\d.]+)%|--)", t); year = [x for x in m.groups() if x] if m else []
    out.append(f"- 每年：管理费 {m[1]}%，托管费 {m[2]}%，销售服务费{f' {m[3]}%' if m[3] else '没有'}；合计 {rounded(sum(map(Decimal, year)), 2)}%〔基金档案〕" if m else "- 每年的费率：页面读不出来，不知道〔基金档案〕")
    m = re.search(r"申购费 申购-前端 申购-后端 (.*?) 赎回费 (.*)", t); buy = m[1].split() if m else []; steps = [x.rstrip("万") for x in buy if re.fullmatch(r"\d+万?", x)]; rates = [x for x in buy if re.fullmatch(r"[\d.]+%|\d+元", x)]
    if steps and len(steps) == len(rates):
        out.append("- 申购费（页面标准价，按一次买入的金额，销售平台可能打折）〔基金档案〕："); last = len(steps) - 1
        out += [f"  - {'不论金额' if not last else f'不满 {steps[1]} 万元' if not i else f'{steps[i]} 万元以上' if i == last else f'{steps[i]} 万元到不满 {steps[i + 1]} 万元'}：{x}{'一笔' if x.endswith('元') else ''}" for i, x in enumerate(rates)]
    elif more := purchase(other): out += more
    else: out.append("- 申购费：页面没有写，不知道〔基金档案〕" if m and not steps and not rates else "- 申购费：页面读不出来，不知道〔基金档案〕")
    sell = re.findall(r"(\d+)<=X(?:<(\d+))?(天|个月|月|年) ([\d.]+)%", m[2]) if m else []
    if sell and len(sell) == m[2].count("%"):
        out.append("- 赎回费，按持有时间〔基金档案〕："); out += [f"  - {f'不满 {b} {u}' if a == '0' and b else f'{a} {u}到不满 {b} {u}' if b else f'{a} {u}以上'}：{f'{x}%' if float(x) else 0}" for a, b, u, x in sell]
    else: out.append("- 赎回费：页面读不出来，不知道〔基金档案〕")
    return out


def sources(s):
    """(the names of the sources without block numbers, a remark that stood in brackets)."""
    note = re.search(r"（(.+?)）", s); names = [re.sub(r"^\d ", "", x) for x in re.sub(r"（.+?）", "", s).split("；")]
    return "；".join("程序计算" if x.startswith("程序") else x for x in names), note[1] if note else ""


class Sheet:
    def __init__(self, blocks, flags, gaps):
        self.a, self.m, self.y, self.h, self.f, self.g, self.x, self.e = (blocks[n] for n in (1, 2, 3, 4, 5, 7, 8, 9)); self.flags, self.gaps, self.worked = flags, gaps, []
        self.now = self.a["截止日"]; self.indices = [k for k in next(iter(self.y["区间收益率"].values())) if k != "基金"]; self.avg = next(k for k in self.indices if "偏股型基金指数" in k)
        self.short = lambda k: "偏股基金指数" if k == self.avg else k
        self.serving = {n: v for n, v in fields(self.m["现任"]).items() if isinstance(v, dict)}; self.start = {n: v["管理本基金的时间"][:10] for n, v in self.serving.items() if re.match(r"\d{4}-\d\d-\d\d", str(v.get("管理本基金的时间")))}
        self.left = sorted(((l["任职日期"], l["离任日期"], l["经理"]) for l in rows_of(self.m["离任经理"]) if isinstance(l, dict) and re.match(r"\d{4}-", str(l["任职日期"])) and re.match(r"\d{4}-", str(l["离任日期"]))), reverse=True)
        self.terms = sorted(self.left + [(s, self.now, n) for n, s in self.start.items()]); self.since = min(self.start.values(), default=None)
        self.tops = {q["季度末"]: q for q in self.h["每季前十大"]}; self.quarters = sorted(self.tops); self.full = self.h["最近一次完整持仓"]; self.fulls = sorted(self.h["近几期完整持仓"], key=lambda z: z["季度末"])
        self.trades = sorted(self.h["买卖总额和换手率"], key=lambda z: z["公布日期"]); self.tenures = rows_of(self.y["现任经理任期内"]); peers = fields(self.x.get("同类比较")); self.peers = peers; self.like, self.all = fields(peers.get("和最像的基金比")), fields(peers.get("和全部主动股票基金比"))
        every = {share(s) for q in (*self.tops.values(), self.full) for s in q["股票"]}; self.label = lambda k: k[0] + ("（港股）" if k[1] and (k[0], False) in every else "")
        self.size = self.g["本份额每季规模"]; self.ends = sorted(k for k, v in self.size.items() if v["期末份额（份）"] and v["净资产（元，份额乘净值）"]); self.units = {k: self.size[k]["期末份额（份）"] for k in self.ends}; self.nav = {k: self.size[k]["净资产（元，份额乘净值）"] / self.units[k] for k in self.ends}

    # ---- helpers
    def calc(self, v, how, digits=1):
        s = rounded(round(v, 6), digits); self.worked.append((s, how)); return s
    def total(self, values, digits=1): return self.calc(sum(values), "＋".join(map(str, values)) or "0", digits)
    def yi(self, v): return self.calc(v / 1e8, f"{v:.0f}÷1 亿", 2) if number(v) else "没有"
    def wan(self, values): return self.calc(sum(values) / 1e4, "＋".join(f"{v:.0f}" for v in values) + " ÷1 万", 0) if values and all(map(number, values)) else "没有"
    def count(self, x, how="计数"): return self.calc(len(x), how, 0)
    def at(self, d): return "不详" if not self.since else "前任" if d < self.since else "交接当天" if d == self.since else "现任"
    def over(self, a, b): return "不详" if not self.since else "前任" if b <= self.since else "现任" if a >= self.since else "跨前任和现任"
    def who(self, a, b, dates=True):
        """Everyone who managed the fund for at least HANDOVER days of the period, or for all of a shorter one. Whoever came or left HANDOVER days or more inside it gets the date."""
        need = min(HANDOVER, (day(b) - day(a)).days); names = {}
        for s, e, n in self.terms:
            if (min(day(e), day(b)) - max(day(s), day(a))).days < need: continue
            late, early = (day(s) - day(a)).days >= HANDOVER, (day(b) - day(e)).days >= HANDOVER; names.setdefault(n, []).append(f"{s} 到 {e}" if late and early else f"{s} 起" if late else f"到 {e}" if early else "")
        when = lambda x: f"（{'；'.join(x)}）" if dates and any(x) else ""
        return "、".join((["更早的不详"] if self.terms and (min(day(self.terms[0][0]), day(b)) - day(a)).days >= max(need, 1) else []) + [n + when(x) for n, x in names.items()]) or "不详"
    def course(self, pairs, f, unit="", served=False):
        """First, last, highest and lowest value of a series, among which days, and where it turned; served adds who managed at the highest and the lowest."""
        p = sorted(pairs); hi, lo = max(p, key=lambda z: z[1]), min(p, key=lambda z: z[1]); t = turns(p); one = lambda z: f"{z[0]} {f(z[1])}{unit}"
        by = lambda z: f"（当时的经理是{self.who(z[0], z[0])}）" if served else ""
        return f"最早 {one(p[0])}，最近 {one(p[-1])}；这 {self.count(p, '季末的个数')} 个季末里，最高 {one(hi)}{by(hi)}，最低 {one(lo)}{by(lo)}；" + ("转折：" + "、".join(f"{d} {w} {f(v)}{unit}" for (d, v), w in t) if t else "没有转折")
    def chain(self, years, key):
        """Several calendar years in a row, compounded."""
        v = [self.y["按年收益率"][y][key] for y in years]; p = 1
        for r in v: p *= 1 + r / 100
        return show(v[0]) if len(v) == 1 else self.calc((p - 1) * 100, "各年(1＋收益)连乘减 1：" + "、".join(map(str, v)))
    def minus(self, a, b): return self.calc(a - b, f"{a}−({b})") if number(a) and number(b) else "没有"
    def year_end(self, y): return self.now if y == self.now[:4] else f"{y}-12-31"
    def ago(self, k): return months_before(self.now, 12 * int(re.search(r"\d+", k)[0]))      # "近3年" -> the day three years earlier
    def periods(self):
        """(label with its first and last day, key in the comparisons, returns, risks) for each manager's term and the last one, three and five years."""
        return [(f"{t['经理']}任期（{t['上任日期']} 到 {self.now}）", f"{t['经理']}任期内", t["收益率%"], {j: x for j, x in t["风险"].items() if j == "基金" or number(t["收益率%"].get(j))}) for t in self.tenures] + [(f"{k}（{self.ago(k)} 到 {self.now}）", k, v, {"基金": self.y["风险"][k], **{j: r.get(k) for j, r in self.y["指数风险"].items()}}) for k, v in self.y["区间收益率"].items()]
    def compared(self, what):
        """The fund against the funds most like it and against all active equity funds, with its own number in the same row."""
        rows = []
        for label, k, r, risk in self.periods():
            a, b = (x.get(k) if isinstance(x.get(k), dict) else None for x in (self.like, self.all)); rows.append((label, show(r["基金"] if what == "收益%" else fields(risk["基金"]).get(what)), *(z for x in (a, b) for z in ((show(x[what]["其他基金的中位数"]), rank(x[what]["名次"])) if x else ("没有做", "没有做")))))
        return table(("时间段", "本基金", "最像的基金中位数", "本基金在最像的基金里的名次", "全部主动股票基金中位数", "本基金在全部主动股票基金里的名次"), rows)

    # ---- the part that goes in front of every chapter
    def head(self):
        a, w = self.a, []; w += [f"# {a['名称']}：处理后的资料\n", "## 每章都带的开头\n", f"- 基金：{a['名称']}（{a['代码']}），{a['新浪二级分类']}，{a['管理人']}，{a['成立日期']} 成立。分析日期 {self.now}〔基金档案〕", f"- 投资目标（原文）：{a['投资目标']}〔基金档案〕", f"- 投资范围（原文）：{a['投资范围']}〔基金档案〕" + (f"（{a['投资范围取自']}，不是分析日期当时的）" if a.get("投资范围取自") else "")]
        together = fields(self.m.get("现任经理和别人共同管理的时间"))
        for n, v in self.serving.items():
            c = [x for x in rows_of(fields(together.get(n)).get("共同管理")) if isinstance(x, dict)]
            w.append(f"- 现任经理：{n}{v.get('称呼', '')}，{v.get('管理本基金的时间', '任职日期不详')}。" + ("；".join(f"{x['从']} 起和{x['和谁']}共同管理，到现在" if "仍在" in x["到"] else f"{x['从']} 到 {x['到']} 和{x['和谁']}共同管理" for x in c) or "没有和别人共同管理的记录") + "〔基金经理〕")
        if not self.serving: w.append("- 现任经理：资料没有〔基金经理〕")
        w.append(f"- 之前的经理：{'；'.join(f'{n} {s} 到 {e}' for s, e, n in self.left) or '资料没有'}。" + (f"{self.terms[0][0]} 以前是谁，资料没有写" if self.terms and self.terms[0][0] > iso(a["成立日期"]) else "") + "〔基金经理〕")
        if self.since: w.append(f'- 下面表里的"时期"：{self.since} 以前写"前任"，当天写"交接当天"，以后写"现任"。前任时期的结果不算现任经理的' + ("。现任不止一位，从最早上任的一位算起" if len(self.start) > 1 else ""))
        w.append("- 缺的资料：" + "；".join([*self.gaps, "投资目标和投资范围以外的合同条款" + ("" if "比例" in str(a["投资范围"]) else "，例如投资比例和行业限制"), f"{min(x['季度末'] for x in self.fulls)} 以前的完整持仓和前十大", *(["选股和择时的拆分"] if self.e.get("选股和择时拆分") == "缺" else [])]))
        w += ['- 名次：第一名是收益最高、回撤最小或波动最小。前 10% 写"接近最好"，前三分之一"靠前"，中间三分之一"中间"，后三分之一"靠后"，后 10%"接近最差"', '- "转折"：一组数字从前一个高点或低点反向变化超过两成', '- "偏股基金指数"是中证偏股型基金指数，代表主动基金的平均水平；"最像的基金"是每天涨跌和本基金最接近的一组主动股票基金', f"- 写经理是谁的地方，名字后面没有日期，表示整段时间都在管；中途接手或离开的写了日期，差不到 {HANDOVER} 天的不写", "- 百分比取一位小数；费率、员工持有比例和相似程度保留两位。差距和合计先用原数算、再取整，和表里的数相减可能差 0.1", "\n### 全篇都要用到的几个数\n", "同一行里都是同一段时间，单位 %〔业绩和风险；同类和大盘背景〕：\n"]
        rows = []
        for label, k, r, risk in self.periods():
            q = self.like.get(k); place = lambda what: rank(q[what]["名次"]) if isinstance(q, dict) else "没有做"; fall = lambda z: show(fields(z).get(RISK)); rows.append((label, show(r["基金"]), show(r[self.avg]), place("收益%"), fall(risk["基金"]), fall(risk.get(self.avg)), place(RISK)))
        w.append(table(("时间段", "本基金收益", "偏股基金指数收益", "收益在最像的基金里的名次", "本基金最大回撤", "偏股基金指数最大回撤", "回撤在最像的基金里的名次"), rows))
        year = [x for x in self.trades if x["期间"] == "全年"][-1:]; half = [x for x in self.trades[-1:] if x not in year]
        w.append("- 换手率（单边）：" + "；".join(f"{x['报告'][:4]} 年{x['期间']} {show(x['换手率（单边%）'])}%" for x in year + half) + ("（上半年没有折成一年）" if half else "") + "〔持仓〕")
        p = self.fulls[-1]; w.append(f"- 最近一次完整持仓（{p['季度末']}）的前三大行业：{'、'.join(f'{k} {show(v)}%' for k, v in list(p['前五大行业占净值%'].items())[:3])}〔持仓〕")
        q = self.quarters[-1]
        if q != p["季度末"]: w.append(f"- 最近一季（{q}）只公布了前十大，合计占净值 {self.tops_share(q)}%，前十大里最多的三个行业：{self.most(q)}（占净值 %）〔持仓〕")
        return w

    def tops_share(self, k): return show(next(x["前十大占净值%"] for x in self.h["持仓稳定程度"] if x["季度末"] == k))
    def most(self, k):
        """The three largest industries among the ten largest holdings."""
        d = {}
        for s in self.tops[k]["股票"]: d.setdefault(s["行业"] or "没有分类", []).append(s[HOLD])
        return "、".join(f"{n} {self.total(v) if len(v) > 1 else show(v[0])}" for n, v in sorted(d.items(), key=lambda z: -sum(z[1]))[:3])
    def first(self, points):
        """What a chapter is most likely to need, in whole sentences that can be used as they stand."""
        points = [x for x in points if x]; return [FIRST, *(f"- {x}" for x in points), ""] if points else []

    # ---- 一
    def holdings(self):
        h, w = self.h, ["## 一、它持有什么\n", *self.first([self.last_season(), self.dear()]), "### 集中程度和仓位\n"]; steady = {x["季度末"]: x for x in h["持仓稳定程度"]}
        w += [f"- 前十大合计占净值：{self.course([(k, v['前十大占净值%']) for k, v in steady.items()], show, '%')}〔持仓〕", "\n每个季末（单位：占净值 %；最后一列只看前十大）〔持仓〕：\n"]
        w.append(table(("季末", "时期", "前十大合计", "前十大里和上一个季末相同的只数", "相同的公司占净值", "股票仓位", "前十大里最多的三个行业"), [(k, self.at(k), show(steady[k]["前十大占净值%"]), steady[k].get("与上季重合只数", "没有"), show(steady[k].get("与上季重合权重%")), h["股票仓位"].get(k, "没有"), self.most(k)) for k in self.quarters]))
        hk = h["港股按全球行业分类占净值"]; w.append("- 港股" + ("：各季都没有港股" if set(map(str, hk.values())) == {"没有港股"} else "（全球行业分类，占净值，只写最大的五个行业）：" + "；".join(f"{k} " + (v if isinstance(v, str) else f"合计 {self.total(list(v.values()))}%，" + "、".join(f"{n} {show(x)}%" for n, x in sorted(v.items(), key=lambda z: -z[1])[:5])) for k, v in sorted(hk.items()))) + "〔持仓〕")
        w.append("\n### 行业\n\n各期完整持仓的前五大行业（占净值 %，申万行业）〔持仓〕：\n"); rows = []
        for x in self.fulls: d = x["前五大行业占净值%"]; rows.append((x["季度末"], self.at(x["季度末"]), x["只数"], show(x["合计占净值%"]), "、".join(f"{n} {show(v)}" for n, v in d.items()), self.total(list(d.values())), show(x.get("和上一期相同的公司占净值%"))))
        w += [table(("日期", "时期", "只数", "股票合计", "前五大行业", "五项合计", "和上一次完整持仓相同的公司占净值"), rows), "- 行业占净值变了，可能是买卖，也可能是股价涨跌或基金规模变化；资料没有按行业列股数，分不出来", "- 占比最大的行业依次是：" + " → ".join(f"{next(iter(x['前五大行业占净值%']))}（{x['季度末']}）" for x in self.fulls) + "〔持仓〕"]
        rest = sorted(self.full["行业占净值%"].items(), key=lambda z: -z[1])[5:]; big, small = [x for x in rest if x[1] >= 1], [x for x in rest if x[1] < 1]
        w.append(f"- 最近一次完整持仓（{self.full['季度末']}）里，第五大行业以后的：{'、'.join(f'{n} {show(v)}%' for n, v in big) or '没有占到 1% 的'}" + (f"；另有 {self.count(small, '占比不到 1 的行业计数')} 个行业各不到 1%，合计 {self.total([v for _, v in small], 2)}%" if small else "") + "〔持仓〕")
        return w + self.by_quarter() + self.last_full() + self.trading()

    def changes(self):
        """{(quarter, share): how its number of shares moved since the quarter before}."""
        how = {}
        for a, b in zip([None] + self.quarters, self.quarters):
            old = {share(s): s for s in self.tops[a]["股票"]} if a else {}
            for s in self.tops[b]["股票"]: how[b, share(s)] = share_change(old[share(s)], s) if share(s) in old else "新进" if a else ""
        return how

    def last_season(self):
        """Whether the ten largest grew because more was bought: by the number of shares, not by their part of the fund."""
        if len(self.quarters) < 2: return None
        a, b = self.quarters[-2:]; v = [x for (q, _), x in self.changes().items() if q == b]; n = lambda k: self.calc(v.count(k), "计数", 0); both = self.calc(len(v) - v.count("新进"), "计数", 0)
        moved = "、".join(f"{k} {n(k)} 只" for k in ("增加", "减少", "没变", "不确定") if k in v)
        return f"前十大合计占净值从 {a} 的 {self.tops_share(a)}% 变为 {b} 的 {self.tops_share(b)}%。{a} 和 {b} 都在前十大的股票有 {both} 只{f'，{b} 的股数和 {a} 比，{moved}' if moved else ''}；另有 {n('新进')} 只 {a} 不在前十大、{b} 进了前十大{'。股数没变的股票，占比变化来自股价或基金规模，不是买卖' if '没变' in v else ''}〔持仓；程序计算〕"

    def record_of(self, c):
        """How short the price record of a company is, when it is too short for its place in five years."""
        p = fields(c.get("股价（后复权）")) if c else {}; return "" if not p else "不满一年" if not number(p.get("近1年%")) else "不满三年" if not number(p.get("近3年%")) else ""

    def dear(self):
        """How many of the ten largest are high or low in their own history, on both measures, and for which that says little."""
        q = self.quarters[-1]; by = {share(c): c for c in self.f["公司"]}; own = [(self.label(share(s)), by.get(share(s), {})) for s in self.tops[q]["股票"]]; place = "在自己近5年正值里的分位%"; out = []; seen = max((str(fields(c.get("PB")).get("日期") or "") for _, c in own), default="")
        for k, word in (("PE", "市盈率"), ("PB", "市净率")):
            v = [fields(c.get(k)).get(place) for _, c in own]; v = [x for x in v if number(x)]; none = len(own) - len(v)
            if v: out.append(f"{word}位置低于 50 的 {self.calc(sum(x < 50 for x in v), '计数', 0)} 只、50 以上的 {self.calc(sum(x >= 50 for x in v), '计数', 0)} 只" + (f"、没有数据的 {self.calc(none, '计数', 0)} 只" if none else ""))
        short = [f"{n}（{self.record_of(c)}）" for n, c in own if self.record_of(c) and any(number(fields(c.get(k)).get(place)) for k in ("PE", "PB"))]
        return f"{q} 前十大股票，拿每只{f' {seen} 前后' if seen else '现在'}的市盈率、市净率，和同一家公司在这之前五年里的数值比（位置 0 是最低、100 是最高）：{'；'.join(out)}" + (f"。股价记录短、位置参考价值低的：{'、'.join(short)}" if short else "") + "〔持有的公司；程序计算〕" if out else None

    def by_quarter(self):
        w = ["### 每季前十大和股数变化\n"]; how = self.changes()
        n = lambda k: self.calc(sum(v == k for v in how.values()), "计数", 0); w += ['- 写法：公司 占净值 %（这个季末的股数和上一个季末比）。"新进"是上一个季末不在前十大，不一定是刚买；"不确定"是股数增加而股价同比例下跌，像买入也像送转股，资料没有送转记录。"没变"的公司占比变了，是股价或基金规模在变，不是买卖']
        if number(self.e.get("平均每季与上季重合只数")): w.append(f"- 每个季末的前十大和上一个季末相同的只数，平均 {show(self.e['平均每季与上季重合只数'])} 只〔程序估算〕")
        w += [f"- {self.quarters[0]} 到 {self.quarters[-1]}{'（包含前任时期）' if self.since and self.quarters[0] < self.since else ''}，相邻两个季末都在前十大的共 {self.calc(sum(v in ('增加', '减少', '没变', '不确定') for v in how.values()), '计数', 0)} 次，后一个季末的股数和前一个季末比：增加 {n('增加')} 次、减少 {n('减少')} 次、没变 {n('没变')} 次、不确定 {n('不确定')} 次〔程序计算〕", "\n各季前十大〔持仓〕：\n", table(("季末", "时期", "前十大"), [(k, self.at(k), "；".join(f"{self.label(share(s))} {show(s[HOLD])}" + (f"（{how[k, share(s)]}）" if how[k, share(s)] else "") for s in self.tops[k]["股票"])) for k in reversed(self.quarters)])]
        w += self.twice()
        kind = {self.label(share(s)): s["行业"] or "没有分类" for k in self.quarters for s in self.tops[k]["股票"]}; group = {}
        for name, v in kind.items(): group.setdefault(v, []).append(name)
        return w + ["- 这些公司的行业：" + "；".join(f"{k}：{'、'.join(v)}" for k, v in sorted(group.items(), key=lambda z: -len(z[1]))) + "〔持仓〕"]

    def twice(self):
        """Companies held as A shares and in Hong Kong on the same day: two rows, but one company and one bet."""
        out = []
        for k, held in [*((f"{q} 前十大", self.tops[q]["股票"]) for q in reversed(self.quarters)), (f"{self.full['季度末']} 完整持仓", self.full["股票"])]:
            by = {}
            for s in held: by.setdefault(s["名称"], {})[share(s)[1]] = s[HOLD]
            if x := [f"{n} A 股 {show(v[False])}%、港股 {show(v[True])}%，合计 {self.total([v[False], v[True]])}%" for n, v in by.items() if len(v) == 2]: out.append(f"{k}，{'，'.join(x)}")
        return [f"- 同一家公司的 A 股和港股在表里各占一行，行业也分开算，数公司时算一家。同时持有的：{'；'.join(out)}〔持仓；程序计算〕"] if out else []

    def last_full(self):
        s = sorted(self.full["股票"], key=lambda z: -z[HOLD]); cut = run = 0
        while cut < min(len(s), MOST) and run < SHOWN: run += s[cut][HOLD]; cut += 1
        rest = s[cut:]; w = [f"\n### 最近一次完整持仓（{self.full['季度末']}，{self.full['公布日期']} 公布）\n"]
        if cut > 10: w.append(f"- 前十名见上面“各季前十大”表里 {self.full['季度末']} 那一行。第 11 到 {self.calc(cut, '列到的名次', 0)} 名，占净值 %〔持仓〕：" + "；".join(f"{self.label(share(x))}（{x['行业'] or '没有分类'}）{show(x[HOLD])}" for x in s[10:cut]))
        return w + [f"- 前 {cut} 只合计占净值 {self.calc(run, f'前 {cut} 名占净值相加')}%。" + (f"第 {self.calc(cut + 1, '前面列到的名次＋1', 0)} 名以后的 {self.count(rest)} 只合计占净值 {self.calc(sum(x[HOLD] for x in rest), '其余各只占净值相加')}%，其中占比最大的一只占净值 {show(rest[0][HOLD])}%" if rest else "没有其他持仓") + "〔持仓〕"]

    def trading(self):
        w, rows = ["\n### 买卖和换手\n"], []
        for x in self.trades:
            y = x["报告"][:4]; m, end = (12, "12-31") if x["期间"] == "全年" else (6, "06-30"); r = x["换手率（单边%）"]
            rows.append((f"{y} 年{x['期间']}", self.over(f"{int(y) - 1}-12-31", f"{y}-{end}"), show(r), self.calc(m / (r / 100), f"{m} 个月÷({r}÷100)") if number(r) and r else "没有", self.yi(x["买入股票总额"]), self.yi(x["卖出股票总额"])))
        w += ["换手率（单边，没有折成一年；全年包含上半年）和折合的平均持有时间（这段月数除以换手倍数）。换手率用的平均净资产是估算〔持仓〕：\n", table(("期间", "时期", "换手率 %", "折合持有月数", "买入 亿元", "卖出 亿元"), rows), "现任经理时期，每期买入最大的五笔和卖出最大的五笔。买入、卖出是占期初净值 %，期初是上一年 12 月 31 日；股数取期初和期末的持仓。“前二十没有”是没进这一期的买入（或卖出）前二十名单，不等于没有买卖；“不在前十大”是那一天只查得到前十大，不等于没有持有〔持仓〕：\n"]
        shares = {share(s): s["股数"] for s in self.full["股票"]}; rows, both = [], []; turned = {f"{x['报告'][:4]} 年{x['期间']}": x["换手率（单边%）"] for x in self.trades}
        def held(d, n):
            if d == self.full["季度末"]: return f"{shares[n]:.0f}" if n in shares else "没有持有"
            return next((f"{s['股数']:.0f}" for s in self.tops[d]["股票"] if share(s) == n), "不在前十大") if d in self.tops else "没有资料"
        for d in sorted(self.h["买入前二十"], reverse=True):
            b, s = ({share(x): x["占期初净值"] for x in rows_of(self.h[k][d]) if isinstance(x, dict)} for k in ("买入前二十", "卖出前二十")); label = f"{d[:4]} 年{'上半年' if d.endswith('06-30') else '全年'}"; first = f"{int(d[:4]) - 1}-12-31"
            if self.over(first, d) == "前任": continue
            top = lambda z: sorted(z, key=lambda n: -z[n])[:5]
            if not b and not s: rows.append((label, self.over(first, d), *["没有资料"] * 5)); continue
            both.append(f"{label} {self.count(b.keys() & s.keys(), '两份名单重合计数')} 家" + (f"（{label}的换手率 {show(turned[label])}%）" if number(turned.get(label)) else "")); rows += [(label, self.over(first, d), self.label(n), show(b.get(n), none="前二十没有"), show(s.get(n), none="前二十没有"), held(first, n), held(d, n)) for n in dict.fromkeys(top(b) + top(s))]
        return w + [table(("期间", "时期", "公司", "买入", "卖出", "期初股数", "期末股数"), rows), "- 同一期既在买入前二十、又在卖出前二十的公司数：" + ("；".join(reversed(both)) or "没有资料") + "〔程序计算〕", *(["- 资料的买卖名单里只有 A 股，没有港股，所以名单不完整，上面的公司数也只算了 A 股"] if self.has_hk() and not any(share(x)[1] for k in ("买入前二十", "卖出前二十") for v in self.h[k].values() for x in rows_of(v) if isinstance(x, dict)) else []), *self.companies()]

    def companies(self):
        q = self.quarters[-1]; by = {self.label(share(c)): c for c in self.f["公司"]}; names = [self.label(share(s)) for s in self.tops[q]["股票"]]; have = [n for n in names if rows_of(by.get(n, {}).get("财务"))]; lost = [n for n in names if n not in have]; w = ["\n### 持有的公司\n"]
        spell = lambda r: f"{r[:4]} 年" + {"0331": "一季度", "0630": "上半年", "0930": "前三季度", "1231": "全年"}[r[4:]]; val = lambda n, k, f="数值": fields(by.get(n, {}).get(k)).get(f)
        price = lambda n, k: show(fields(by.get(n, {}).get("股价（后复权）")).get(k), 0); place = "在自己近5年正值里的分位%"; lossy = lambda f: number(f["归母净利润"]) and f["归母净利润"] < 0
        spot = lambda n, k: show(val(n, k, place), 0) + (f"（记录{r}）" if (r := self.record_of(by.get(n))) and number(val(n, k, place)) else "")
        if have:
            new = max(by[n]["财务"][0]["报告期"] for n in have); rows = []
            for n in names:
                f = by[n]["财务"][0] if n in have else {}; pe = val(n, "PE"); size = by.get(n, {}).get("大小"); loss = bool(f) and lossy(f)
                if not f and not number(pe) and not number(val(n, "PB")): continue
                rows.append((n + (f"（{spell(f['报告期'])}）" if f and f["报告期"] != new else ""), f"{size.split('（')[0]} {show(by[n].get('市值（亿元，估算）'), 0)}" if size and size != "缺" else "没有", show(f.get("营业总收入增长率")), "亏损" if loss else show(f.get("归属母公司净利润增长率")), "亏损" if number(pe) and pe < 0 else show(pe), spot(n, "PE"), show(val(n, "PB")), spot(n, "PB"),
                             show(f.get("净资产收益率(ROE)")), show(f.get("资产负债率")), show(f.get("经营活动净现金/归属母公司的净利润"), 2, "亏损，不算" if loss else "没有"), price(n, "近1年%"), price(n, "近3年%")))
            w += [f"最近一季前十大（{q}，{self.tops[q]['公布日期']} 公布，占净值见上面“各季前十大”表）。增速、净资产收益率、负债率和现金流取自 {spell(new)}（累计，没有折成一年）；市盈率、市净率取自 {max((str(val(n, 'PB', '日期') or '') for n in names))} 前后；位置是上面这个日期的市盈率、市净率，在同一家公司之前五年数值里的高低，0 最低、100 最高；股价涨跌算到 {self.now}〔持有的公司〕：\n", table(("公司", "大小和市值（亿元，估算）", "收入增速 %", "利润增速 %", "市盈率", "市盈率位置", "市净率", "市净率位置", "净资产收益率 %", "负债率 %", "经营现金流÷净利润", "股价近一年 %", "股价近三年 %"), rows)]
        does = [(n, by[n]["主营业务"]) for n in names if isinstance(by.get(n, {}).get("主营业务"), dict)]
        if does: w += [f"- 主营业务（公司现在的介绍，{max(x['取得日期'] for _, x in does)} 取得，不是分析日期当时的）〔持有的公司〕：" + "；".join(f"{n}：{x['原文'].rstrip('。')}" for n, x in does) + (f"。没有取到的：{'、'.join(n for n in names if n not in dict(does))}" if len(does) < len(names) else "")]
        if lost: w.append(f"- 前十大里没有财务资料的：{'、'.join(lost)}〔持有的公司〕")
        if have:
            w.append('- 大小：大是市值 500 亿元以上，中是 100 到 500 亿元，小是 100 亿元以下。估值位置后面写了“记录不满一年”或“不满三年”的，参考价值低'); gain = [(n, by[n]["财务"][0]) for n in have if number(by[n]["财务"][0]["归母净利润"]) and by[n]["财务"][0]["归母净利润"] > 0 and number(by[n]["财务"][0].get("扣非净利润"))]
            w.append("- 利润里一次性收益多的（扣掉一次性收益以后，利润少两成以上）：" + ("；".join(f"{n}，{spell(f['报告期'])}净利润 {self.yi(f['归母净利润'])} 亿元，扣掉一次性收益后 {self.yi(f['扣非净利润'])} 亿元" for n, f in gain if f["扣非净利润"] < .8 * f["归母净利润"]) or f"{len(gain)} 家盈利公司里没有") + "〔持有的公司〕")
            terms = sorted({f["报告期"] for n in have for f in by[n]["财务"]}); at = lambda n, r: next((f for f in by[n]["财务"] if f["报告期"] == r), {}); profit = lambda v: self.calc(v / 1e8, f"{v:.0f}÷1 亿") if number(v) else "没有"
            w += ["\n各年净利润，亿元（看有没有亏损年份、利润是否处在特别高或特别低的一年）〔持有的公司〕：\n", table(("公司", *map(spell, terms)), [(n, *(profit(at(n, r).get("归母净利润")) for r in terms)) for n in have])]
            def middle(k, r, digits=1): v = [x for n in have if number(x := at(n, r).get(k))]; return self.calc(median(v), "中位数：" + "、".join(map(str, v)), digits) if v else "没有"
            w.append(f"- 前十大里有财务资料的 {self.count(have)} 家公司的中位数（每家一票）：" + "；".join(f"{spell(r)} 净资产收益率 {middle('净资产收益率(ROE)', r)}%、负债率 {middle('资产负债率', r)}%、经营现金流÷净利润 {middle('经营活动净现金/归属母公司的净利润', r, 2)}" for r in dict.fromkeys([new, *[r for r in terms if r.endswith("1231")][-1:]])) + "〔持有的公司〕")
        def weighted(k):
            x = fields(self.e.get(k)); return f"{show(x['数值'])}（覆盖占净值 {show(x['覆盖占净值%'])}%" + (f"，没有计入{'、'.join(x['未计入'])}" if x.get("未计入") else "") + "）" if number(x.get("数值")) else "没有"
        w.append(f"- {q} 前十大按占比加权（市盈率、市净率取自 {max((str(val(n, 'PB', '日期') or '') for n in names))} 前后）：市盈率 {weighted('前十大加权市盈率')}，市净率 {weighted('前十大加权市净率')}。大盘和同类基金的市盈率、市净率，资料没有，所以这两个数是高是低没有可以比的〔程序估算〕"); c = self.h["完整持仓的公司特征"]; s = c["公司大小"]; mid = lambda k: show(fields(c.get(k)).get("中位数")); part = lambda word: percent(next((v for k, v in s.items() if k.startswith(word)), None))
        return w + [f"- 整只基金的特征（持仓按 {self.full['季度末']}，公司数据取自 {self.now} 以前最近一次公布，中位数按占净值加权；大盘和同类基金的同样数字，资料没有，不能说偏高或偏低）：有资料的公司占净值 {show(s['覆盖占净值%'])}%，其余不知道。大公司占净值 {part('大')}，中等 {part('中')}，小 {part('小')}；收入增速中位数 {percent(fields(c.get('营收增长率%')).get('中位数'))}，利润增速 {percent(fields(c.get('净利润增长率%')).get('中位数'))}，市盈率 {mid('市盈率')}（亏损公司占净值 {show(fields(c.get('市盈率')).get('亏损公司占净值%'))}%，不计入），市净率 {mid('市净率')}〔持仓〕", f"- 大小、增长和估值只能算 {self.full['季度末']} 这一次。更早几次完整持仓在当时的市值和估值、和规模相近公司的比较，资料都没有"]

    # ---- 二
    def against(self):
        """The result of each manager's term and of the last one, three and five years, beside the index and the funds most like it, with how alike they are and who managed."""
        out, told = [], False
        for label, k, r, _ in self.periods():
            q = self.like.get(k); mine, index = r["基金"], r.get(self.avg)
            if not number(mine): continue
            t = f"{label}{'' if k.endswith('任期内') else f'，经理是{self.who(self.ago(k), self.now)}'}：本基金收益 {show(mine)}%，"
            t += f"同一时期偏股基金指数收益 {show(index)}%，本基金比偏股基金指数{'高' if mine >= index else '低'} {self.minus(max(mine, index), min(mine, index))} 个百分点；" if number(index) else "偏股基金指数没有这么早的数据；"
            if not isinstance(q, dict): out.append(t + "没有和最像的基金比〔业绩和风险〕"); continue
            n = q["共几只"] - 1; t += f"同一时期，和本基金最像的另外 {self.calc(n, str(n + 1) + '−1', 0)} 只基金收益中位数 {show(m := q['收益%']['其他基金的中位数'])}%，本基金比这个中位数{'高' if mine >= m else '低'} {self.minus(max(mine, m), min(mine, m))} 个百分点；加上本基金共 {q['共几只']} 只，本基金的收益从高到低排 {rank(q['收益%']['名次'])}。这 {n} 只最像的基金和本基金的相似程度是 {alike(q['相似度'])}" + ("" if told else "（1 是完全同步，0 是没有关系）") + (f"，而且只有 {n} 只，参考价值低" if n < FEW else ""); told = True
            out.append(t + "〔业绩和风险；同类和大盘背景〕")
        return out

    def results(self):
        yearly, avg = self.y["按年收益率"], self.avg; years = [y for y in sorted(yearly) if number(yearly[y]["基金"]) and number(yearly[y][avg])]; w = ["## 二、业绩怎么样\n", *self.first(self.against()), "### 分经理看\n"]; runs = []
        by = lambda y: self.who(f"{int(y) - 1}-12-31", self.year_end(y))
        for y in years:
            if self.over(f"{int(y) - 1}-12-31", self.year_end(y)) != "前任": continue
            names = self.who(f"{int(y) - 1}-12-31", self.year_end(y), dates=False)
            if runs and runs[-1][0] == names: runs[-1][1].append(y)
            else: runs.append((names, [y]))
        w += [f"- 前任时期，{self.who(f'{int(l[0]) - 1}-12-31', self.year_end(l[-1]))}，{l[0]}" + (f" 到 {l[-1]} 年" if len(l) > 1 else " 年") + f"：本基金收益 {self.chain(l, '基金')}%，同一时期偏股基金指数收益 {self.chain(l, avg)}%（按每年收益计算，不到 {HANDOVER} 天的交接不计）〔程序计算〕" for _, l in runs]
        for t in self.tenures:
            r = t["收益率%"]; w.append(f"- 现任时期，{t['经理']}，{t['上任日期']} 到 {self.now}：本基金收益 {percent(r['基金'])}，" + "，".join(f"同一时期{self.short(k)} {percent(v)}" for k, v in r.items() if k != "基金") + (f"，本基金比偏股基金指数{'高' if r['基金'] >= r[avg] else '低'} {self.minus(max(r['基金'], r[avg]), min(r['基金'], r[avg]))} 个百分点" if number(r["基金"]) and number(r[avg]) else "") + "〔业绩和风险〕"); l = [y for y in years if y > t["上任日期"][:4]]
            if t["上任日期"].endswith("12-31") and l: w.append(f"  - 本基金收益 {percent(r['基金'])} 包含 {t['上任日期']} 接任当天的涨跌；只把 {l[0]} 到 {l[-1]} 年各年连起来，本基金收益是 {self.chain(l, '基金')}%")
        if not self.tenures: w.append("- 现任时期的收益：资料没有")
        w.append("\n### 逐年和各时间段\n\n收益 %。年中行业、年末行业是这一年 6 月 30 日、12 月 31 日完整持仓里的前三大，写“没有”是那一天的持仓资料没有〔业绩和风险；持仓〕：\n"); lead = {x["季度末"]: "、".join(list(x["前五大行业占净值%"])[:3]) for x in self.fulls}; names = [self.short(k) for k in self.indices]; gap = "本基金减偏股基金指数（百分点）"
        w.append(table(("年份", "谁在管理", "本基金", gap, *names, "年中行业", "年末行业"), [(y + (f" 到 {self.now[5:]}" if y == self.now[:4] else ""), by(y), show(r["基金"]), self.minus(r["基金"], r[avg]), *(show(r[k]) for k in self.indices), lead.get(f"{y}-06-30", "没有"), lead.get(f"{y}-12-31", "还没到" if y == self.now[:4] else "没有")) for y, r in sorted(yearly.items()) if number(r["基金"])]))
        w.append(table(("时间段", "谁在管理", "本基金", gap, *names), [(f"{k}（{self.ago(k)} 到 {self.now}）", self.who(self.ago(k), self.now), show(r["基金"]), self.minus(r["基金"], r[avg]), *(show(r[j]) for j in self.indices)) for k, r in self.y["区间收益率"].items()]))
        if len(years) > 1: b = max(years, key=lambda y: yearly[y]["基金"]); l = [y for y in years if y != b]; w.append(f"- {years[0]} 年到 {self.now} 累计：本基金收益 {self.chain(years, '基金')}%，同一时期偏股基金指数收益 {self.chain(years, avg)}%。在 {years[0]} 年到 {self.now} 这 {self.count(years, '年数')} 个年份里，本基金收益最高的是 {b} 年（经理是{by(b)}；本基金 {show(yearly[b]['基金'])}%，偏股基金指数 {show(yearly[b][avg])}%）；本基金和偏股基金指数都去掉 {b} 年，本基金累计收益 {self.chain(l, '基金')}%，偏股基金指数累计收益 {self.chain(l, avg)}%" + (f"。没有算进来的年份：{'、'.join(f'{y} 年本基金 {show(yearly[y]['基金'])}%' for y in early)}，偏股基金指数没有{'这一年' if len(early) == 1 else '这几年'}的数据" if (early := [y for y in sorted(yearly) if number(yearly[y]["基金"]) and not number(yearly[y][avg])]) else "") + "〔程序计算〕")
        w += self.seasons(); div = rows_of(self.a["分红"]); w.append("- 收益都按分红再投资计算；指数是价格指数，不含分红。资料里的分红：" + ("；".join(f"{x['日期']} 每份 {x['每份']} 元" for x in div) or "没有") + "〔业绩和风险；基金档案〕"); return w + self.benchmark() + self.alike()

    def season(self, b):
        """One quarter's return from the size and number of units, with dividends of the quarter put back: (return %, how)."""
        a = self.ends[self.ends.index(b) - 1]; paid = sum(x["每份"] for x in rows_of(self.a["分红"]) if a < x["日期"] <= b); return ((self.nav[b] + paid) / self.nav[a] - 1) * 100, f"{b} 的单位净值 {self.nav[b] + paid:.6f}÷上季末 {self.nav[a]:.6f} 减 1"

    def with_payouts(self, a, b):
        """The rise from quarter end a to b with payouts put back in: a payout lowers the unit value, so its change alone says too little."""
        paid = [x for x in rows_of(self.a["分红"]) if a < x["日期"] <= b]; p = 1
        if not paid: return ""
        for k in self.ends[self.ends.index(a) + 1:self.ends.index(b) + 1]: p *= 1 + self.season(k)[0] / 100
        return f"（期间分过红：{'、'.join(f'{x['日期']} 每份 {x['每份']} 元' for x in paid)}，分红会让单位净值变低；算上分红再投资，收益是 {self.calc((p - 1) * 100, '各季(1＋收益)连乘减 1')}%）"

    def seasons(self):
        q = [k for k in self.ends[1:] if self.since and k > self.since][-8:]; this = [k for k in self.ends[1:] if k[:4] == self.now[:4]]; r = self.y["按年收益率"].get(self.now[:4], {}).get("基金"); p = 1
        if not q: return []
        for k in this: p *= 1 + self.season(k)[0] / 100
        tail = f"；{self.ends[-1]} 到 {self.now} {self.calc(((1 + r / 100) / p - 1) * 100, '今年收益÷今年已有各季收益连乘')}" if number(r) and this and this[0][5:] == "03-31" else ""
        return ["- 现任时期" + ("最近八季" if len([k for k in self.ends if k > self.since]) > 8 else "各季") + "本基金收益 %（每个数是从上一个季末到写出的这个季末；用规模除以份额得到单位净值再算；指数的单季收益，资料没有）：" + "，".join(f"{k} {self.calc(*self.season(k))}" for k in q) + tail + "〔程序计算〕"]

    def benchmark(self):
        w = ["\n### 和合同基准比\n", "- 合同基准（原文）：" + ("；".join(f"{x['首见于报告']}（{x['公布日期']} 公布）起写 {x['基准']}" for x in rows_of(self.a["业绩比较基准"])) or "没有") + "〔基金档案〕", "- 基准变更公告：" + ("；".join(f"{x['公布日期']}《{x['标题']}》" + {"前任": "（现任经理上任之前）", "现任": "（现任经理上任之后）", "交接当天": "（换经理当天）"}.get(self.at(x["公布日期"]), "") for x in rows_of(self.a["基准变更公告"])) or "资料里没有") + "〔基金档案〕"]; b = self.y["和合同基准比"]
        if not isinstance(b, dict): return w + ["- 和合同基准的比较：资料没有"]
        def lead(s): m = re.search(r"(领先|落后)\D*([\d.]+)", str(s)); return f"{m[1]} {show(float(m[2]))}" if m else s
        return w + [f"\n收益 %，取自{b['报告']}，只算到 {b['截止日']}，不包含之后的涨跌〔业绩和风险〕：\n", table(("时间段", "谁在管理", "本基金", "合同基准", "本基金领先或落后合同基准（百分点）"), [(f"{k}（{months_before(b['截止日'], MONTHS[k])} 到 {b['截止日']}）" if k in MONTHS else k, self.who(months_before(b["截止日"], MONTHS[k]), b["截止日"]) if k in MONTHS else "没有算", show(x["基金"]), show(x["合同基准"]), lead(x["差距"])) for k, x in b["收益率"].items()])]

    def alike(self):
        if not self.peers: return ["### 和同类基金比\n", "- 资料没有"]
        w = ["### 和同类基金比\n", f"- 怎么挑的（原文）：{self.peers['怎么挑的']}〔同类和大盘背景〕"]; w += [f"- 最像的基金，{k}：" + (f"{q['时间段']}，另外 {self.calc(q['共几只'] - 1, f"{q['共几只']}−1", 0)} 只，加上本基金共 {q['共几只']} 只，和本基金的相似程度 {alike(q['相似度'])}（1 是完全同步，0 是没有关系）〔同类和大盘背景〕" if isinstance(q, dict) else "没有做这一段的比较") for k, q in self.like.items()]
        ten = rows_of(self.peers.get("近1年最像的十只")); w.append((f"- 近 1 年够像的基金一共 {self.peers['近1年够像的基金数']} 只。" if number(self.peers.get("近1年够像的基金数")) else "- ") + f"近 1 年和本基金最像的十只：{'、'.join(x.split(' ', 1)[1] for x in ten) or '没有'}。其他时间段的名单，资料没有列出〔同类和大盘背景〕")
        return w + ["\n收益 %，同一行里都是同一段时间〔业绩和风险；同类和大盘背景〕：\n", self.compared("收益%"), "- 全部主动股票基金里包括中途消失的：" + "；".join(f"{k} {q['中途消失']} 只" for _, k, *_ in self.periods() if isinstance(q := self.all.get(k), dict)) + "〔同类和大盘背景〕"]

    # ---- 三
    def fell(self):
        """The deepest fall under the present manager beside the funds most like it and the index."""
        out = []; deeper = lambda a, b: f"{'多' if a < b else '少'}跌 {self.minus(max(a, b), min(a, b))} 个百分点"
        for label, k, _, r in self.periods()[:max(len(self.tenures), 1)]:
            q = self.like.get(k); mine, index = (fields(r.get(x)).get(RISK) for x in ("基金", self.avg)); when = lambda x: f"（{r[x]['回撤前高点']} 到 {r[x]['回撤最低日']}）"
            if number(mine): out.append(f"{label}：本基金最大回撤 {show(mine)}%{when('基金')}，" + (f"同一时期和本基金最像的另外 {self.calc(q['共几只'] - 1, str(q['共几只']) + '−1', 0)} 只基金最大回撤中位数 {show(m := q[RISK]['其他基金的中位数'])}%，本基金比这个中位数{deeper(mine, m)}，最大回撤从小到大排 {rank(q[RISK]['名次'])}，" if isinstance(q, dict) else "") + (f"同一时期偏股基金指数最大回撤 {show(index)}%{when(self.avg)}，本基金比偏股基金指数{deeper(mine, index)}" if number(index) else "偏股基金指数没有这么早的数据"))
        return "；".join(out) + "〔业绩和风险；同类和大盘背景〕" if out else None

    def lost_days(self):
        """How often a buyer lost money, beside a buyer of the index on the same days."""
        out = []
        for k, v in self.y["持有满一定时间的结果"].items():
            a, b = (fields(fields(v).get(x)) for x in ("基金", self.avg)); mine, index = (x.get("亏钱的买入日占比%") for x in (a, b)); mean = lambda x: f"（亏钱时平均收益 {show(x['亏钱时的平均收益%'])}%）" if number(x.get("亏钱时的平均收益%")) else ""
            if number(mine) and number(index): out.append(f"{k}：在 {a['买入日']} 的每个交易日各买一次，共 {show(a['买入日个数'], 0)} 次，每次都持有满期（{a['买入日'][:10]} 到 {self.now} 的经理是{self.who(a['买入日'][:10], self.now)}）。买本基金，有 {show(mine)}% 的买入日亏钱{mean(a)}；同样这些日子买偏股基金指数，有 {show(index)}% 的买入日亏钱{mean(b)}。亏钱的买入日占比，" + (f"本基金比偏股基金指数{'高' if mine > index else '低'} {self.minus(max(mine, index), min(mine, index))} 个百分点" if mine != index else "本基金和偏股基金指数一样") + "〔业绩和风险〕")
        return out

    def risks(self):
        w = ["## 三、承担了什么风险\n", *self.first([self.fell(), *self.lost_days()]), "### 最大回撤（从高点跌到低点的最大幅度）\n"]; periods = self.periods(); drawn = list(self.y["指数风险"])
        for key in ("基金", *drawn):
            seen = {}
            for _, k, _, r in periods:
                if x := fields(r.get(key)): seen.setdefault((x["回撤前高点"], x["回撤最低日"], x[RISK]), (x, []))[1].append(k)
            for (a, b, v), (x, ks) in seen.items():
                back = str(x["恢复日"]); at = lambda k: "" if not (z := fields(x.get("数值"))) else f"（{show(z[k], 0)} 点）" if z["叫法"] == "点" else f"（{z['叫法']} {show(z[k], 4)}）"; w.append(f"- {'本基金' if key == '基金' else self.short(key)}在{'、'.join(ks)}跌得最多的一次：最大回撤 {show(v)}%，从 {a} 的高点{at('高点')}到 {b} 的低点{at('低点')}，历时 {self.calc((day(b) - day(a)).days, f'{b} 减 {a}', 0)} 天；" + (f"到 {self.now}{at('最后') or ' '}还没有回到 {a} 的高点，比 {a} 的高点低 {show(-x['最后一天比前高点低%'])}%" if "没有恢复" in back else f"{back} 回到 {a} 的高点，从 {a} 算 {x['从前高点到恢复的天数']} 天，从 {b} 算 {x['从最低点到恢复的天数']} 天") + (f"。{a} 到 {b} 下跌期间的经理是{self.who(a, b)}" if key == "基金" else "") + "〔业绩和风险〕")
        vol = lambda x: show(fields(x).get("年化波动%")); w += ["\n最大回撤 %，和同一时间段的同类基金比〔业绩和风险；同类和大盘背景〕：\n", self.compared(RISK), "### 年化波动（净值每天起伏的大小，折成一年）\n\n单位 %〔业绩和风险〕：\n", table(("时间段", "本基金", *map(self.short, drawn)), [(label, vol(r["基金"]), *(vol(r.get(j)) for j in drawn)) for label, _, _, r in periods]), "年化波动 %，和同一时间段的同类基金比〔业绩和风险；同类和大盘背景〕：\n", self.compared("年化波动%"), "### 过去随便哪天买、持有满期的结果\n\n每个交易日各买一次，持有满期后看盈亏〔业绩和风险〕：\n"]
        cases = [(k, j, d) for k, v in self.y["持有满一定时间的结果"].items() if isinstance(v, dict) for j, d in v.items() if isinstance(d, dict)]
        if cases: w += [table(("持有多久", "买入日", "买入日个数", "买什么", "亏钱的买入日占比 %", "亏钱时平均收益 %", "最差一次 %"), [(k, d["买入日"], d["买入日个数"], "本基金" if j == "基金" else self.short(j), show(d["亏钱的买入日占比%"]), show(d["亏钱时的平均收益%"], none="没有亏过"), show(d["最差一次收益%"])) for k, j, d in cases]), f"- 说的是过去，不是以后亏钱的概率；没有扣申购费和赎回费；相邻买入日的结果很相近，不是独立的样本。{(early := min(d['买入日'][:10] for _, _, d in cases))} 到 {self.now} 的经理是{self.who(early, self.now)}"]
        else: w.append("- 资料没有")
        big = [x for x in rows_of(self.x.get("A股前三大行业")) if isinstance(x, dict)]; mine = self.full["行业占净值%"]
        lost = [k for k in sorted((k for k in mine if "没有" not in k), key=lambda k: -mine[k])[:3] if k not in [x["行业"] for x in big]]; w.append(f"\n### {'有资料的几个大行业' if lost else '三个最大行业'}现在的情况\n")
        if lost: w.append(f"- {'、'.join(f'{k}（占净值 {show(mine[k])}%）' for k in lost)}也在最大的三个行业里，但资料没有{'、'.join(lost)}的涨跌和估值\n")
        if not big: return w + ["- 资料没有"]
        spans = list(big[0]["区间收益率%"]); v = lambda i, k, n=1: show(fields(i.get("估值")).get(k), n); days = [fields(i.get("估值")).get("日期") for i in big]; first = [d for i in big if (d := fields(i.get("估值")).get("从"))]; since = f" {min(first)} 以来" if first else "近几年"
        return w + [f"估值日期 {max(filter(None, days), default='没有')}。{'只看 A 股。' if self.has_hk() else ''}位置是行业在估值日期的市盈率、市净率，在同一个行业{since}各月末（最后一个是估值日期）的数值里的高低，0 最低、100 最高；收益是行业指数，算到 {self.now}。基金不是一直持有这些行业，见第一章〔同类和大盘背景〕：\n", table(("行业", f"{self.full['季度末']} 占净值 %", "市盈率", "市盈率位置", "市净率", "市净率位置", "用了几个月末", *(f"{k}（{self.ago(k)} 起）%" for k in spans)), [(i["行业"], show(i["占净值%"]), v(i, "市盈率"), v(i, "市盈率分位%", 0), v(i, "市净率"), v(i, "市净率分位%", 0), v(i, "月末个数", 0) + ("（不到三年，位置参考价值低）" if number(z := fields(i.get("估值")).get("月末个数")) and z < 36 else ""), *(show(i["区间收益率%"][k]) for k in spans)) for i in big]), "- 同样几段时间偏股基金指数的收益：" + "，".join(f"{k} {percent(fields(self.y['区间收益率'].get(k)).get(self.avg))}" for k in spans) + "〔业绩和风险〕"]

    def has_hk(self): return any(isinstance(v, dict) for v in self.h["港股按全球行业分类占净值"].values())

    # ---- 四
    def management(self):
        w = ["## 四、谁在管理\n", "### 现任时期\n"]; known = [*self.serving, *(n for _, _, n in self.left)]; new, old = (fields(self.m[k]) for k in ("最近一份报告里的简介", "最早一份报告里的简介")); note = "开头几项取自表格，其余是原文"
        w += [f"- {n}简介（{new['报告']}，{new['公布日期']} 公布；{note}）：{x}〔基金经理〕" for n, x in (biographies(new["原文"], known) if new else {}).items() if n in self.serving]
        for n, v in self.serving.items(): w += self.record(n, v)
        own = self.m["基金经理持有本基金（万份区间）"]; w += ["- 经理本人持有本基金（万份；资料没有分到每位经理）：" + ("；".join(f"{self.held_on(k)} {x}" for k, x in reversed(own.items())) if isinstance(own, dict) and own else "没有") + "〔基金经理〕", "\n### 前任时期\n"]
        w += [f"- {n}简介（{old['报告']}；{note}）：{x}〔基金经理〕" for n, x in (biographies(old["原文"], known) if old else {}).items() if n not in self.serving]
        w.append('- 前任的业绩见第二章"分经理看"，持仓见第一章里标"前任"和"交接当天"的几行' if self.left else "- 资料里没有离任的经理"); notes = rows_of(self.m["变更公告"])
        w += ["\n### 经理变更公告\n", f"共 {self.count(notes, '公告逐条计数')} 份，份数不等于换经理的次数〔基金经理〕：" + "；".join(f"{x['公布日期']}《{x['标题']}》" for x in notes) if notes else "资料里没有", "- 例行公告：原资料没有收录，不知道数量"]; return [w[0], *self.first([self.large_holder()]), *w[1:], *self.scale()]

    def held_on(self, report):
        """The day a yearly or half-yearly report is about and who managed the fund then: a former manager's holding is not the present one's."""
        d = report[:4] + ("-12-31" if "年报" in report else "-06-30"); return f"{d}（当时的经理是{self.who(d, d)}）"

    def large_holder(self):
        x = self.flags.get("R10"); return f"是否有单个持有人占到 20% 以上：{x['结果']}。{self.evidence(x)}〔基金报告〕" if x else None

    def record(self, name, v):
        """What one manager did with other funds."""
        w = []; own = self.a["名称"]; jobs = [z for z in rows_of(v.get("任职记录")) if isinstance(z, dict) and z["基金"] != own]; made = lambda z: float(z["任期回报"].strip("%")) if re.fullmatch(r"-?[\d.]+%", str(z["任期回报"])) else None; all_jobs = fields(v.get("管过的其他基金（合计）"))
        def above(word, n):
            """The names of the jobs that did better than the index, when the list has as many as were counted."""
            x = [z["基金"] for z in jobs if (z["止"] == "至今") == (word != "已结束") and number(made(z)) and number(i := z["同期中证偏股型基金指数%"]) and made(z) > i]; return f"（{'、'.join(x)}）" if len(x) == n else ""
        for word, k in (("已结束", "已结束的任职"), ("现在还在管", "现在还在管的")):
            if (e := fields(all_jobs.get(k))) and not e["共几段"]: w.append(f"- {name}管过的其他基金，没有{word}的〔基金经理〕")
            elif e: w.append(f"- {name}管过的其他基金，{word}的 {e['共几段']} 段：{e['赚钱']} 段赚钱、{e['亏钱']} 段亏钱" + (f"、{e['没有数字']} 段没有收益资料" if e["没有数字"] else "") + (f"；能和同一任职时期的偏股基金指数比的 {e['能和同期指数比的']} 段里，" + (f"{e['其中高于指数']} 段的任期收益高于偏股基金指数{above(word, e['其中高于指数'])}" if e["其中高于指数"] else "没有一段的任期收益高于偏股基金指数") if e["能和同期指数比的"] else "；没有能和同一任职时期的偏股基金指数比的") + "〔基金经理〕")
        done = [z for z in jobs if z["止"] != "至今"]; paid = [z for z in done if made(z) is not None]
        if paid:
            spans = []
            for a, b in sorted((z["起"], z["止"]) for z in done):
                if spans and a <= spans[-1][1]: spans[-1][1] = max(b, spans[-1][1])
                else: spans.append([a, b])
            told = lambda z: f"{z['基金']}（{z['起']} 到 {z['止']}，任期收益 {show(made(z))}%，同期偏股基金指数 {percent(z['同期中证偏股型基金指数%'])}）"; hi, lo = max(paid, key=made), min(paid, key=made); w.append(f"  - {name}已结束、又有收益资料的 {self.count(paid, '有收益资料的任职段数')} 段任职里，任期收益最高的是{told(hi)}，最低的是{told(lo)}；{name}已结束的任职覆盖 {'、'.join(f'{a} 到 {b}' for a, b in spans)}" + ("，中间的空档没有记录" if len(spans) > 1 else ""))
        if jobs: w += [f"\n{name}管过的其他基金，收益 %〔基金经理〕：\n", table(("基金", "分类", "起", "止", "任期收益", "同期偏股基金指数", "任期收益减偏股基金指数（百分点）"), [(z["基金"], z["新浪分类"], z["起"], z["止"], show(made(z)), show(z["同期中证偏股型基金指数%"]), self.minus(made(z), z["同期中证偏股型基金指数%"])) for z in jobs])]
        core = lambda t: re.sub(r"(混合|股票|型|证券投资基金|发起式|[A-Z]$)", "", t)
        for y, m, d, title in re.findall(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:起|至今|起至今)?担任([^；。]*?基金)基金经理", v.get("简历", "")):
            z = next((z for z in rows_of(v.get("任职记录")) if isinstance(z, dict) and core(z["基金"]) == core(title)), None)
            if z and z["起"] != f"{y}-{int(m):02d}-{int(d):02d}": w.append(f"- 两处不一致：{z['基金']}的开始日期，任职记录写 {z['起']}，简历写 {y}年{m}月{d}日〔基金经理〕")
        return w

    def above_the_line(self, size):
        """The size of the fund beside the 50 million yuan below which its reports have to give a warning."""
        ends = sorted(size); q = ends[-1]; v = size[q]; low = [k for k in ends if size[k] < LINE]; gap = self.calc(abs(v - LINE) / 1e8, f"{max(v, LINE):.0f}−{min(v, LINE):.0f}，÷1 亿", 2)
        return f"- 全基金规模和 5,000 万元（0.50 亿元）的预警线比：最近一个季末 {q} 的全基金规模是 {self.yi(v)} 亿元，比 0.50 亿元{'低' if v < LINE else '高'} {gap} 亿元。{ends[0]} 到 {q} 的 {self.count(ends, '季末的个数')} 个季末里，" + (f"全基金规模低于 0.50 亿元的有 {self.count(low, '低于 5,000 万元的季末个数')} 个：" + "、".join(f"{k} {self.yi(size[k])} 亿元" for k in low[-6:]) + ("（只列最近六个）" if len(low) > 6 else "") if low else "没有一个低于 0.50 亿元") + "。只比了季末，季中的情况看第六部分的红旗〔规模和持有人；程序计算〕"

    def scale(self):
        size, units, e = self.g["全基金净资产（元）"], self.units, self.ends; w = ["\n### 规模和持有人\n", f"- 全基金规模（亿元）：{self.course(size.items(), self.yi, served=True)}〔规模和持有人〕", f"- 本份额的份额（万份）：{self.course(units.items(), lambda v: self.wan([v]))}〔规模和持有人〕"]
        w.append(self.above_the_line(size))
        base = max((k for k in e if self.since and k <= self.since), default=e[0]); move = lambda a, b: f"{b} 和 {a} 比，份额从 {self.wan([units[a]])} 万份变为 {self.wan([units[b]])} 万份，变化 {self.calc((units[b] / units[a] - 1) * 100, f'{units[b]:.0f}÷{units[a]:.0f} 减 1')}%；单位净值从 {self.calc(self.nav[a], f'{a} 的净资产÷份额', 4)} 变为 {self.calc(self.nav[b], f'{b} 的净资产÷份额', 4)}，变化 {self.calc((self.nav[b] / self.nav[a] - 1) * 100, f'{b} 的单位净值 {self.nav[b]:.6f}÷上季末 {self.nav[a]:.6f} 减 1')}%" + self.with_payouts(a, b)
        w.append(f"- 规模变化来自申购赎回还是涨跌（只算本份额）：{f"现任经理最早 {self.since} 上任，{base} 是{'这之前最近的' if base <= self.since else '资料里最早的'}季末。" if self.since else ""}{move(base, e[-1])}" + (f"。最近两个季度：{move(e[-3], e[-2])}；{move(e[-2], e[-1])}" if len(e) > 2 else "") + "〔程序计算〕"); rows = []; flow = lambda ks: [self.wan([self.size[k][c] for k in ks]) for c in ("申购（份）", "赎回（份）")]
        cut = max(self.since or "", f"{int(self.now[:4]) - 2}-12-31"); early = [k for k in e if k <= cut]
        for y in sorted({k[:4] for k in early}): ks = [k for k in early if k[:4] == y]; z = ks[-1]; rows.append((f"{z}（{y} 年{'全年' if len(ks) == 4 else f' {len(ks)} 个季度'}）", self.at(z), self.yi(size.get(z)), self.wan([units[z]]), *flow(ks)))
        rows += [(f"{k}（单季）", self.at(k), self.yi(size.get(k)), self.wan([units[k]]), *flow([k])) for k in e if k > cut]; word = "前任时期写年末值和全年申购、赎回合计，现任时期写每季" if cut == self.since else f"{cut} 和以前写年末值和全年申购、赎回合计，以后写每季"
        w += [f"\n{word}〔规模和持有人〕：\n", table(("时间", "时期", "全基金规模 亿元", "本份额 万份", "申购 万份", "赎回 万份"), rows), "持有人（占份额 %）〔规模和持有人〕：\n"]; people = sorted((x for x in rows_of(self.g["持有人结构"]) if isinstance(x, dict)), key=lambda z: z["报告期"])
        return w + [table(("日期", "时期", "户数", "机构", "个人", "公司员工", "基金公司自己"), [(z["报告期"], self.at(z["报告期"]), show(z["户数"], 0), show(z["机构%"]), show(z["个人%"]), show(z["员工%"], 2), show(z["管理人%"])) for z in people])]

    # ---- 五 and 六
    def costs(self):
        paid = fields(self.a.get("由基金管理人承担的费用")); return ["## 五、成本有多高\n", *fees(self.a["费率"], self.a.get("另一来源的申购费")), *([f"- 由基金公司承担的费用（{paid['报告']}原文）：{paid['原文']}〔基金报告〕"] if paid else []), f"- 费率取得日期 {self.a['费率取得日期']}", "- 换手率见开头“换手率（单边）”那一行。买卖股票花掉的费用金额，资料没有", "- 第二章的收益已经扣掉每年的费用，没有扣申购费和赎回费", "- 其他份额和同类基金的费率资料没有，不能比较高低"]

    def evidence(self, x):
        """What a red flag rests on, without the general warnings a report adds after it."""
        t = re.sub(r"\[([\d., ]+)\]", lambda m: m[1].replace(", ", "、"), x["依据"]); return re.sub(r"。?产品特有风险.*?(?=；\d{4}年[^；：]{2,4}报：|$)", "", t).replace("。；", "；").strip().rstrip("。")

    def red_flags(self):
        w = ["## 六、红旗\n"]
        for k, name in FLAGS.items():
            if not (x := self.flags.get(k)): w.append(f"- {k[1:]}. {name}：{NOT_CHECKED.get(k, '程序没有查')}"); continue
            t = self.evidence(x); t = re.sub(r"(\d[\d,]*) 万元", lambda m: self.calc((v := int(m[1].replace(",", ""))) / 1e4, f"{v} 万元÷1 万", 2) + " 亿元", t); names, note = sources(x["出处"]); w.append(f"- {k[1:]}. {name}：{x['结果']}。{t}{f'（{note}）' if note else ''}〔{names}〕")
        return w


def fund_sheet(blocks, flags, gaps):
    """(parts, worked): the seven parts in order, and every number the program worked out, as (number, how)."""
    s = Sheet(blocks, flags, gaps); made = (s.head, s.holdings, s.results, s.risks, s.management, s.costs, s.red_flags)
    return {k: re.sub(r"\n{3,}", "\n\n", "\n".join(f())).strip().replace("港股，没有申万分类", "港股（没有申万行业）") for k, f in zip(PARTS, made)}, s.worked
