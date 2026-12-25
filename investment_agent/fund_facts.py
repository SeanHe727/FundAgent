"""Small facts about a fund, worked out from data already at hand. Nothing here reads files or the network."""
import re
from datetime import date, timedelta

BIG, SMALL, ENOUGH = 500, 100, 50      # market value in 亿元; only for telling big, middle and small companies apart. ENOUGH: below this share of net assets nothing is said about the whole fund


def size_class(value):
    return None if value is None else "大（500 亿以上）" if value >= BIG else "中（100 到 500 亿）" if value >= SMALL else "小（100 亿以下）"


def shares(reports):
    """Number of shares = net profit / earnings per share on the latest share count. `reports`: (profit, eps), newest first. The largest eps of the last four loses least to rounding."""
    x = [(p, e) for p, e in reports[:4] if p and e and p * e > 0]
    return None if not x else (lambda b: b[0] / b[1])(max(x, key=lambda b: abs(b[1])))


def weighted_median(pairs):
    """Value at which half of the weight is reached. pairs: (value, weight)."""
    x = sorted((v, w) for v, w in pairs if v is not None and w > 0); half = sum(w for _, w in x) / 2; run = 0
    for v, w in x:
        run += w
        if run >= half: return v
    return None


def style(companies):
    """What the companies of one full holding have in common. companies: dicts with 占净值, 市值 (亿元), 市盈率, 市净率, 营收增长, 利润增长; None where unknown. Every figure says how much of net assets it covers."""
    r2 = lambda x: None if x is None else round(x, 2); weight = lambda rows: r2(sum(c["占净值"] for c in rows)); out = {}
    known = [c for c in companies if c["市值"] is not None]; few = lambda rows: weight(rows) < ENOUGH; out["公司大小"] = {"覆盖占净值%": weight(known), **({"分布": "覆盖不到一半，不给"} if few(known) else {k: weight([c for c in known if size_class(c["市值"]) == k]) for k in map(size_class, (BIG, SMALL, 0))})}
    for name, key in (("营收增长率%", "营收增长"), ("净利润增长率%", "利润增长"), ("市净率", "市净率"), ("市盈率", "市盈率")):
        rows = [c for c in companies if c[key] is not None]; use = [c for c in rows if c[key] > 0] if key in ("市盈率", "市净率") else rows
        out[name] = {"中位数": "覆盖不到一半，不给" if few(rows) else r2(weighted_median([(c[key], c["占净值"]) for c in use])), "覆盖占净值%": weight(use)}
        if key == "市盈率": out[name]["亏损公司占净值%"] = weight([c for c in rows if c[key] <= 0])
    return out


def benchmark_returns(text):
    """{period: (fund %, contract benchmark %)} from the first performance table of a report, the main share class. Columns: fund, its deviation, benchmark, its deviation, then differences."""
    row = r"^\s*(过去三个月|过去六个月|过去一年|过去三年|过去五年|过去七年|过去十年)\s+(-?[\d.]+)%\s+[\d.]+%\s+(-?[\d.]+)%\s+[\d.]+%"; out = {}
    for k, a, b in re.findall(row, text, re.M): out.setdefault(k, (float(a), float(b)))
    return out


def audit_opinion(text):
    """The kind of audit opinion printed in an annual report, or None."""
    kind = r"((?:带[^意]{0,12}的)?(?:标准)?(?:无保留|保留|否定|无法表示)意见)"; t = re.sub(r"\s+", "", text)
    m = re.search(r"审计意见类型[:：]?" + kind, t) or re.search(r"出具了?" + kind + r"的?审计报告", t); return m and m[1]


def warned(s):
    """Whether the passage on too few holders (200) or too few assets (50 million) says that it happened: 有, 没有, or None when the words are not known.
    没有 needs a plain denial for each of the two matters, or one that covers the whole passage."""
    s = re.sub(r"\s+", "", s); low = r"(?:(?:低于|不足|少于|不满)(?:人民币)?(?:5,?000|五千)万|(?:低于|不足|少于|不满)(?:200|二百)[人户名个])"; no = r"(?:未曾?|没有|不曾?|无)(?:出现|存在|发生)"
    if re.search(r"(?:出现|存在|发生|(?<!未)(?<!不)曾)[^。]{0,40}" + low, re.sub(no + r"[^；。]*", "", s)): return "有"
    if re.fullmatch(r"[^。；]{0,12}(?:无|不适用)[。；]?", s): return "没有"
    lines = [x for x in re.split("[。；]", s) if x]; told = [x for x in lines if re.search(low, x)]
    if any(not re.search(no, x) or re.search(r"但|不过|(?<!未)(?<!不)曾", x) for x in told): return None
    if not told: return "没有" if lines and all(re.search(no, x) for x in lines) else None
    return "没有" if all(any(re.search(k, x) for x in told) for k in (r"(?:200|二百)[人户名个]", r"(?:5,?000|五千)万")) else None


SERVING = re.compile(r"(20\d\d) ?[年-] ?(\d{1,2}) ?[月-] ?(\d{1,2}) ?日? ?-(?!\d)(?! ?20\d\d ?[年-]) ?(?:(\d{1,2}(?:\.\d+)?) ?年?(?![\d月日]))?")      # first day, no last day, then years in the trade


def in_office(bio, names=()):
    """[(name, first day, years in the trade)] of the managers still serving, from the manager table of a report. Names and dates are matched by where they stand in the table, not by order; [] when that is not certain."""
    x = [(m.start(), "%s-%02d-%02d" % (m[1], int(m[2]), int(m[3])), m[4] and float(m[4])) for m in SERVING.finditer(bio)]
    if not names: return [(None, d, y) for _, d, y in x] if len(x) == 1 else []
    place = lambda n: (lambda m: m and m.start())(re.search(r"\s*".join(map(re.escape, n)), bio)); at = sorted((place(n), n) for n in names if place(n) is not None)
    if len(at) != len(names) or len(x) != len(names): return []
    got = {n: next(((d, y) for p, d, y in x if a < p and (i + 1 == len(at) or p < at[i + 1][0])), None) for i, (a, n) in enumerate(at)}
    return [(n, *got[n]) for n in names] if all(got.values()) else []


def terms(records, last, series):
    """A manager's record as it stood on the last day. The website's return of a job still held runs to the day the page was fetched, so it
    is replaced by our own up to the last day, 缺 when the fund's values are not on file. Finished jobs keep the website's figure.
    records: dicts with 基金, 起, 止, 任期回报. series: name -> total return by day, or None. The base is the last value before the first day, as elsewhere."""
    out = []
    for r in records:
        r = {**r, "止": r["止"].replace("/", "-")}
        if r["起"] > last: continue
        if r["止"] == "至今" or r["止"] > last:
            s = series(r["基金"]); s = None if s is None else s[s.index <= last]; r = {**r, "止": "至今", "任期回报": "缺"}
            if s is not None and len(s) > 1:
                before = s[s.index < r["起"]]; new = s.index[0] <= (date.fromisoformat(r["起"]) + timedelta(days=15)).isoformat()      # in office before the first value of a new fund
                if len(before) or new: r["任期回报"] = f"{(s.iloc[-1] / (before.iloc[-1] if len(before) else s.iloc[0]) - 1) * 100:.2f}%"; r["算到"] = s.index[-1]
        out.append(r)
    return out


DAY = r"20\d\d(?:年\d{1,2}月\d{1,2}日|-\d\d-\d\d)"
JOB = r"本基金|该基金|基金经理|副总|总经理|总监|执行|首席|权益|投资|研究|量化|固定收益|固收|债券|指数|多元|股票|宏观|策略|行业|资产|公司|资深|高级|联席|[/（(、]"


def row_name(t, at):
    """The name at the head of the table row whose first date stands at `at`, in a text without spaces; None when it cannot be read."""
    row = re.split(r"。|离任日期|\d", t[:at])[-1]; m = re.match(rf"(?!年)([\u4e00-\u9fff]{{2,4}}?)(?:{JOB})", row); return m and m[1]


def sole_name(bio):
    """The name of the only manager in office, read from the manager table when it is not known from elsewhere."""
    t = re.sub(r"\s+", "", bio); x = list(re.finditer(f"{DAY}-", t)); return row_name(t, x[0].start()) if len(x) == 1 else None


def left(bio):
    """[(name or None, first day, last day)] of the managers who had left, from the manager table of a report. A name that cannot be read is None, never guessed."""
    t = re.sub(r"\s+", "", bio); iso = lambda d: "%s-%02d-%02d" % tuple(map(int, re.findall(r"\d+", d))); out = []
    for m in re.finditer(f"({DAY})({DAY})", t):
        out.append((row_name(t, m.start()), iso(m[1]), iso(m[2])))
    return out


def predecessors(reports, last):
    """Everyone the reports show as having left by the last day: [{经理, 任职日期, 离任日期, 见于}], latest first. reports: (name of the report, its manager table).
    Reports that disagree about a person raise an error."""
    got = {}
    for title, bio in reports:
        for name, a, b in left(bio):
            if b > last: continue
            key = (name or "姓名没有读到", a if name is None else ""); row = got.setdefault(key, {"经理": key[0], "任职日期": a, "离任日期": b, "见于": []})
            if (row["任职日期"], row["离任日期"]) != (a, b): raise ValueError(f"{title}: {name} {a} {b}, but {row}")
            row["见于"].append(title)
    out = sorted(got.values(), key=lambda r: (r["离任日期"], r["任职日期"]), reverse=True); known = {(r["任职日期"], r["离任日期"]) for r in out if r["经理"] != "姓名没有读到"}
    out = [r for r in out if not any(o is not r and o["经理"].startswith(r["经理"]) and (o["任职日期"], o["离任日期"]) == (r["任职日期"], r["离任日期"]) for o in out)]      # a name broken over two lines of the table
    return [r for r in out if r["经理"] != "姓名没有读到" or (r["任职日期"], r["离任日期"]) not in known]


def side_by_side(serving, gone, last, since, changes=()):
    """For each manager in office, the time shared with others, and the part of the time in office that the reports at hand do not cover.
    serving: (name, first day); gone: rows of predecessors(); since: first day covered by the reports; changes: days of notices about managers."""
    others = [(r["经理"], r["任职日期"], r["离任日期"]) for r in gone] + [(n, a, last) for n, a in serving]; out = {}
    for n, a in serving:
        x = [{"和谁": o, "从": max(a, b), "到": e if e < last else f"{last}，仍在共同管理"} for o, b, e in others if o != n and max(a, b) < e]; out[n] = {"共同管理": x or "没有"}
        if a < since:
            seen = [d for d in sorted(changes) if a < d < since]; out[n] |= {"共同管理": x or "手上的报告里没有", "没查到": f"{a} 到 {since} 的报告不在手上，这段时间和谁共同管理没有查到" + (f"；其间有基金经理变更公告：{'、'.join(seen)}" if seen else "")}
    return out


def first_day(title):
    """First day that a report covers: 2024Q3 -> 2024-07-01."""
    return title[:4] + {"Q2": "-04-01", "Q3": "-07-01", "Q4": "-10-01"}.get(title[4:], "-01-01")


def distinct(passages):
    """[(reports, text)], newest first, from {report: text}. A passage that only repeats a newer one with an earlier end date is not given twice; one about another stretch of time is."""
    date = r"20\d\d年\d{1,2}月\d{1,2}日"; key = lambda s: re.sub(date, "日期", s); days = lambda s: [tuple(map(int, re.findall(r"\d+", d))) for d in re.findall(date, s)]; out = []
    for title in sorted(passages, reverse=True):
        s = passages[title]; same = next((x for x in out if key(x[1]) == key(s) and (days(x[1]) == days(s) or days(x[1])[:-1] == days(s)[:-1] and len(days(s)) > 1 and days(x[1])[-1] >= days(s)[-1])), None)
        if same: same[0].append(title)
        else: out.append(([title], s))
    return out


def tally(records, own, bare):
    """How a manager's other funds turned out, counted over all of them, so that nobody has to pick examples. Share classes of one fund count once; the fund under study is left out."""
    seen, out = set(), {}
    for kind, now in (("已结束的任职", False), ("现在还在管的", True)):
        rows = []
        for r in records:
            key = (bare(r["基金"]), r["起"], r["止"])
            if (r["止"] == "至今") != now or key[0] == bare(own) or key in seen: continue
            seen.add(key); rows.append(r)
        value = lambda r: float(r["任期回报"].rstrip("%")) if re.fullmatch(r"-?[\d.]+%", r["任期回报"]) else None; known = [value(r) for r in rows if value(r) is not None]; pair = [(value(r), r["同期中证偏股型基金指数%"]) for r in rows if value(r) is not None and isinstance(r.get("同期中证偏股型基金指数%"), (int, float))]
        out[kind] = {"共几段": len(rows), "赚钱": sum(v > 0 for v in known), "亏钱": sum(v < 0 for v in known), "没有数字": len(rows) - len(known), "能和同期指数比的": len(pair), "其中高于指数": sum(v > i for v, i in pair)}
    return out


REPORTS = {"Q1": "一季报", "Q2": "二季报", "Q3": "三季报", "Q4": "四季报", "H1": "中报", "FY": "年报"}
def section(t, title, end=r"§\d|\d+\.\d+影响投资者"):
    """The whole of the last section with this title, never a part of it. None when there is no such heading or no end to it."""
    at = [m.end() for m in re.finditer(r"\d+\.\d+[^。；§]{0,30}?" + re.escape(title), t)]      # a numbered heading, not the same words in a sentence
    if not at: return None
    x = t[at[-1]:]; m = re.search(end, x); return x[:m.start()] if m else None


def readable(x):
    """Names as a reader would write them: 全基金净资产_元 -> 全基金净资产（元）, 2026Q3 -> 2026年三季报. They end up in the report's citations."""
    if isinstance(x, dict): return {readable(k): readable(v) for k, v in x.items()}
    if isinstance(x, list): return [readable(v) for v in x]
    if not isinstance(x, str): return x
    x = re.sub(r"^([\u4e00-\u9fffA-Z]+)_([\u4e00-\u9fff%_]+)$", lambda m: f"{m[1]}（{m[2].replace('_', '，')}）", x)
    return re.sub(r"(20\d\d)(Q[1-4]|H1|FY)(?![0-9A-Za-z])", lambda m: f"{m[1]}年{REPORTS[m[2]]}", x)


def denies_large_holder(passage):
    """Does the report say that no single holder reached 20%? A report that lists one starts with a table instead."""
    return bool(re.search(r"无需要披露的|不存在|未发生|未出现|未有|没有|^无|[，,：:内中]无单一投资者", passage[:60]))
