"""Reads one fund report's text (already extracted from its PDF) and takes out the manager's words, the trading totals and the manager's own holding. No network."""
import collections, html, re
CN = r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef“”‘’]"


def clean(text):
    """Page headers, page numbers and the table of contents out. A header is a short line that ends in the report's name and comes back on at least three pages."""
    lines = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in text.splitlines()]; key = lambda l: re.sub(r"(?<=报告)第\d+页[，,]?共\d+页$", "", re.sub(r"\s+", "", l)); n = collections.Counter(map(key, lines))
    header = lambda l: len(key(l)) < 70 and re.search(r"20\d\d年?(年|第.季度|中期|半年度|年度)*报告(全文|正文)?$", key(l)) and n[key(l)] >= 3
    return "\n".join(l for l in lines if not re.fullmatch(r"第?\d+页?[，,]?(共|/)?\d*页?", key(l)) and not header(l) and "......" not in l)


def section(text, title, stop):
    """Text between the heading that matches `title` and the next heading that matches `stop`; None if there is no such heading."""
    a = re.search(rf"^\s*[\d.]+ ?{title}\s*$", text, re.M)
    b = a and re.compile(rf"^\s*{stop}", re.M).search(text, a.end())
    if not b: return None
    s = text[a.end():b.start()]; s = re.sub(r"[ \t]*\n[ \t]*", "\n", s.strip()); s = re.sub(rf"(?<={CN})\n(?={CN}|[A-Za-z0-9])|(?<=[A-Za-z0-9])\n(?={CN})", "", s)
    return re.sub(r"\n", " ", s)


money = lambda x: float(x.replace(",", ""))
def first(pattern, text): m = re.search(pattern, text); return m and money(m[1])


loose = lambda w: r"\s*".join(map(re.escape, w))      # a phrase that may be broken over lines
def between(t, a, b): m = re.search(a, t); n = m and re.compile(b).search(t, m.end()); return t[m.end():n.start()] if n else ""
def industries(t):
    x = re.sub(r"\s+", " ", between(t, r"\n\s*[\d.]+ ?报告期末按行业分类的(境内)?股票投资组合\s*\n(\s*[\d.]+ ?报告期末(按行业分类的境内|境内按行业分类的)股票投资组合\s*\n)?", r"\n\s*(合计 |[\d.]{3,} ?报告期末)"))
    return [(a, re.sub(r"\s", "", b), w) for a, b, w in re.findall(r"(?<!\S)([A-S]) ([\u4e00-\u9fff、，,\s]+?) [\d,]+\.\d\d ([\d.]+)(?!\S)", x) if float(w) > 0]
def holdings(t):
    """Stocks as printed, largest first: code, name, shares, value, share of net assets. All of them in half-year and annual reports, ten in quarterly ones. Hong Kong codes keep five digits (H00700 -> 00700). Names may be broken over lines."""
    x = re.sub(r"\s+", " ", between(t, r"\n\s*[\d.]+ ?(报告)?" + loose("期末按公允价值占基金资产净值比例大小排序的") + r"\s*(前十名|所有)\s*" + loose("股票投资明细") + r"[^\n]*\n", r"\n\s*[\d.]+ ?(报告期末积极投资|报告期内股票投资组合的重大变动|(报告)?期末按债券品种)"))
    out = [(int(i), c, n.replace(" ", ""), float(q.replace(",", "")), float(re.sub("[, ]", "", v)), float(w)) for i, c, n, q, v, w in re.findall(r"(?<!\S)(\d{1,3}) H?(\d{6}|\d{5}|[A-Z]{1,5})(?:\.HK)? (.{1,40}?) ([\d,]+(?:\.\d+)?) ([\d,]+\. ?\d ?\d) (\d+\.\d\d)(?!\S)", x)]
    return out
def trades(t):
    """(bought, sold) as printed, largest first: code, name, amount, share of net assets at the start. None when a table is not found or a row
    before the last could not be read, which shows as a gap in the numbering. Hong Kong codes keep five digits (H00700 -> 00700)."""
    head = [[m.end() for m in re.finditer(loose(f"累计{w}金额超出期初基金资产净值"), t)] for w in ("买入", "卖出")]
    if not all(head) or head[0][-1] > head[1][-1]: return None
    i, j = head[0][-1], head[1][-1]; end = re.compile(loose("买入股票") + r"\s*的?\s*" + loose("成本")).search(t, j); out = []
    if not end: return None
    for part in (t[i:j], t[j:end.start()]):
        x = re.findall(r"(?<!\S)(\d{1,4}) H?(\d{6}|\d{5})(?:\.HK)? ((?:(?! \d+\.\d\d ).){1,30}?) ([\d,]+\.\d\d) (\d+\.\d\d)(?!\S)", re.sub(r"\s+", " ", part))
        if not x or [int(r[0]) for r in x] != list(range(1, len(x) + 1)): return None
        out.append([(c, n.replace(" ", ""), money(v), float(w)) for _, c, n, v, w in x])
    return tuple(out)
def fund_page(page):
    """(steps of the purchase fee before discounts, scope of investment) from the HTML of Tonghuashun's page on one fund; None for what is not there."""
    clear = lambda s: re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", s))); after = lambda title: (m := re.search(rf'<p class="name">{title}</p>(.*?)(?:<p class="name">|\Z)', page, re.S)) and m[1] or ""
    steps = [[clear(v) for v in re.findall(r"<li.*?>(.*?)</li>", u, re.S)][:2] for u in re.findall(r'<ul class="data">(.*?)</ul>', after("申购费率（前端）"), re.S)]
    scope = re.search(r'<div class="g-article">(.*?)</div>', after("投资范围"), re.S); return steps or None, scope and clear(scope[1]) or None


def hk_industries(t):
    x = re.sub(r"\s+", " ", between(t, r"\n\s*[\d.]+ ?报告期末(按行业分类的港股通|港股通按行业分类的)投资?股票投资组合\s*\n", r"\n\s*(合计 |[\d.]{3,} ?报告期末)")); x = x[x.find("（%）") + 3:]
    return {re.sub(r"\s|^[A-Z] ", "", a): float(w) for a, w in re.findall(r"(?<!\S)((?:[A-Z] )?[\u4e00-\u9fff][\u4e00-\u9fff、\s]*?) [\d,]+\.\d\d ([\d.]+)(?!\S)", x) if float(w) > 0}


def read(text):
    t = clean(text); r = dict(
        运作分析=section(t, "报告期内基金的?投资策略和运作分析", r"4\.\d(\.\d)? ?报告期内基金的业绩表现"),
        展望=section(t, "管理人对宏观经济、证券市场及行业走势的简要展望", r"4\.6 "),
        买入股票总额=first(r"\n买入股票的?成本（成交）总额 ?([\d,.]+)", t), 卖出股票总额=first(r"\n卖出股票的?收入（成交）总额 ?([\d,.]+)", t),
        经理简介=section(t, r"基金经理[（(]或基金经理小组[）)](及基金经理助理)?的?简介", r"4\.(1\.[2-9]|2) ?\S"))
    m = re.search(loose("本基金基金经理持有") + r"(.*?)(?=\n\s*(?:§|[\d.]+ ?期末|[\d.]+ ?发起式|\d+ +开放式基金份额变动))", t, re.S); v = m and (re.search(r"合\s*计\s*(\S+)", m[1]) or re.fullmatch(r"\s*本\s*开\s*放\s*式\s*基\s*金\s*(\S+)\s*", m[1])); r["基金经理持有本基金_万份区间"] = v and ("0" if v[1] in ("-", "0", "0.00") else v[1])
    if not v and re.search(r"本基金的?基金经理均?未持有本基金", re.sub(r"\s", "", t)): r["基金经理持有本基金_万份区间"] = "0"
    m = re.search(r"^业绩比较基准\s+(.*?)\s*(?:风险收益\s*特征|基金管理人)", t, re.S | re.M); r["业绩比较基准"] = m and re.sub(r"\s+", "", m[1])
    r["披露收益率"] = {k: float(v) for k, v in reversed(re.findall(r"^\s*(过去三个月|过去六个月|过去一年|过去三年|过去五年) (-?[\d.]+)%", t, re.M))}      # the first table is the main share class
    r["行业"] = {k: float(v) for _, k, v in industries(t)}; h = holdings(t); r["股票"] = [x[1:] for x in h]; r["前十大"] = [x[1:] for x in h if x[0] <= 10];      # one company's A and H shares may share a rank
    r["港股行业"] = hk_industries(t)
    fee = first(r"当期发生的基金应支付的管理费 ([\d,.]+)", t); rate = re.search(r"管理费按前一日基金资产净值的 ?([\d.]+)%", t); day = re.search(r"(20\d\d) ?年 ?(中期|年度)报告", text)
    if fee and rate and day and r["买入股票总额"]:
        y = int(day[1]); full = 366 if y % 4 == 0 else 365; n = full if day[2] == "年度" else full - 184
        r["平均净资产_由管理费倒推"] = round(fee / (float(rate[1]) / 100) * full / n); r["换手率_单边%"] = round((r["买入股票总额"] + r["卖出股票总额"]) / 2 / r["平均净资产_由管理费倒推"] * 100, 1); r["期间天数"] = n
    return r


if __name__ == "__main__":
    import sys, pathlib, json
    for f in sys.argv[1:]: r = read(pathlib.Path(f).read_text()); print(pathlib.Path(f).stem, json.dumps({k: (f"{len(v)}字 {v[:45]} … {v[-45:]}" if isinstance(v, str) and len(v) > 60 else v) for k, v in r.items()}, ensure_ascii=False))
