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
