"""Extract every saved quarterly PDF and check each field against (1) text read by a second PDF library, (2) arithmetic, (3) AKShare rows."""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pypdf
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.quarterly import FOOTER, HEADER, check_arithmetic, extract, squash
f2 = lambda x: "[-－]+" if x is None else re.escape(f"{x:,.2f}")


def title(first):
    """The fund's name as printed before the year on the cover, i.e. the page header without its date."""
    m = re.match(r"(.{4,70}?)20\d\d年", squash(first)); return m[1] if m else None


def no_headers(t, name):
    """Page headers and page numbers taken out of the running text, so that a field cut by a page end can be matched."""
    n = r"(?:第\d+页(?:[，,]?共\d+页)?[.。]?)?"
    return re.sub(n + re.escape(name) + r"20\d\d年(?:第[1-4一二三四]季度报告|中期报告|年度报告)" + n, "", t) if name else t


def cut(t, value):
    """The printed value, whole or in two parts with a page end between them. Only for figures that arithmetic checks as well."""
    if value[0] == "-" and re.search("-.{1,1500}?" + re.escape(value[1:]), t): return True                 # the sign stayed on the page before
    return value in t or any(re.search(re.escape(value[:i]) + r".{1,1500}?" + re.escape(value[i:]), t) for i in range(len(value) - 1, min(6, len(value) - 2), -1))


def around(t, value, label):
    """The value printed in order, with at most the label itself mixed in: a label centred next to a tall cell lands between its lines."""
    for m in re.finditer(re.escape(value[:6]), t):                          # value[:6] so that a hit is never by chance
        left, i = list(label), 0
        for ch in t[m.start():]:
            if ch == value[i]:
                i += 1
                if i == len(value): return True
            elif ch in left: left.remove(ch)
            else: break
    return False


def text_checks(r, path):
    """Each value must sit right next to its printed label in the text pypdf reads (its header/footer lines removed)."""
    t = ""
    for n, p in enumerate(pypdf.PdfReader(path).pages, 1):
        lines = [s for l in p.extract_text().splitlines() if (s := squash(l)) and not HEADER.match(s) and not (re.fullmatch(r"第\d+页(?:[，,]?共\d+页)?[.。]?", s))]
        if lines and lines[0] == str(n - 1) or lines and lines[0] == str(n): lines = lines[1:]          # printed page number
        if lines and lines[-1] in (str(n - 1), str(n)): lines = lines[:-1]
        t += "".join(lines)
    t = no_headers(t, title(pypdf.PdfReader(path).pages[0].extract_text())); t = re.sub("[①②③④]", "", re.sub(r"第\d+页[，,]?共\d+页", "", t))
    e = re.escape; res = {}
    def has(name, pat): res[name] = re.search(pat, t) is not None
    has("name", "基金简称" + e(r["name"])); has("code", "基金主代码" + r["code"]); y, m, d = r["start"].split("-"); has("start", f"基金合同生效日{y}年0?{int(m)}月0?{int(d)}日")
    has("benchmark", "业绩比较基准" + e(r["benchmark"]) + "风险收益特征"); res["risk_text"] = "风险收益特征" not in t if r["risk_text"] is None else re.search("风险收益特征" + e(r["risk_text"]) + "基金管理人", t) is not None
    for k, l in (("benchmark", "业绩比较基准"), ("risk_text", "风险收益特征")):
        if r[k]: res[k] = res[k] or around(t, r[k], l)
    has("company", "基金管理人" + e(r["company"]) + "基金托管人"); has("custodian", "基金托管人" + e(r["custodian"])); SPLIT = "下属(?:分|两)级基金的"
    single = r["classes"] == [r["name"]] and not re.search("下属(?:分|两)级基金", t); has("classes", "基金简称" + e(r["name"]) if single else SPLIT + "基金简称" + "".join(map(e, r["classes"])))
    has("shares_total", r"报告期末基金份额总额(?:[(（]份[)）])?" + f2(r["shares_total"]) + "份?"); has("class_shares", "基金份额总额" + f2(r["shares_total"]) if single else "报告期末" + SPLIT + r"份额总额(?:[(（]份[)）])?" + "".join(f2(x) + "份?" for x in r["class_shares"]))
    res["classes"] |= not single and all(sum(ch in t for ch in c) == len(c) for c in r["classes"]) and len(r["classes"]) == len(r["class_nav"]) and re.search("下属.{1,200}基金的?基金简", t) is not None      # names broken over lines beside each other
    res["class_shares"] |= re.search("报告期末下.{0,12}" + "".join(f2(x) + "份" for x in r["class_shares"]), t) is not None      # label cut by a page end
    has("class_nav", r"\d\.期末基金资产净值" + "".join(map(f2, r["class_nav"])))
    res["class_nav"] |= all(x is None or cut(t, f"{x:,.2f}") for x in r["class_nav"])
    if r["class_unit_nav"]: has("class_unit_nav", r"\d\.期末基金份额净值" + "".join("[-－]" if x is None else rf"{x}0*" for x in r["class_unit_nav"]))
    for k, v in r["returns"].items():
        if v["fund"] is not None: has(f"returns {k}", rf"{k}{v['fund']:.2f}\d*%-?[\d.]+%{v['benchmark']:.2f}\d*%") if r["class_unit_nav"] else has(f"returns {k}", rf"{k}{v['fund']:.4f}%-?[\d.]+%{v['benchmark']:.4f}%")
    for x in r["managers"]: has(f"manager {x['name']}", "(?:" + "|".join([e(x["name"]) + r".{1,900}?" + x["start"] + (x["left"] or "[-－]")] + [e(x["name"][:i]) + r"(?!" + e(x["name"][i]) + r").{1,900}?" + x["start"] + (x["left"] or "[-－]") + r".{1,900}?" + e(x["name"][i:]) for i in range(1, len(x["name"]))]) + ")")      # a page end may cut the name
    part = t[t.find("基金经理小组"):] if "基金经理小组" in t else t; part = part[:part.find("管理人对报告期内")] if "管理人对报告期内" in part else part
    for x in r["managers"]:                                                # name and dates centred beside a tall cell are not in reading order
        y, m, d = x["start"].split("-"); res[f"manager {x['name']}"] |= x["name"] in part and re.search(rf"{y}[-年]0?{int(m)}[-月](?:0?{int(d)}(?!\d)|.{{0,160}}?0?{int(d)}日)", part) is not None
    for k in ("assets", "bonds"):
        for x in r[k]: l = x["label"]; has(f"{k} {l}", "(?:" + "|".join(e(l[:i]).replace("（", "[（(]").replace("）", "[）)]") + f2(x["amount"]) + f2(x["pct"]) + e(l[i:]).replace("（", "[（(]").replace("）", "[）)]") for i in range(len(l), 3, -1)) + ")")
        for i, x in enumerate(r[k]):                                       # an amount printed on two lines has its own label between the halves
            if not res[f"{k} {x['label']}"] and x["amount"] is not None: res[f"{k} {x['label']}"] = around(t, f"{x['amount']:,.2f}", f"0123456789{x['label']}{x['pct']:.2f}")
        if r[k + "_total"]["amount"] is not None: has(f"{k} total", "合计" + f2(r[k + "_total"]["amount"]) + f2(r[k + "_total"]["pct"]))
    for k in ("stocks", "top_bonds"):
        for x in r[k]: has(f"{k} {x['table']}.{x['rank']}", f"{x['rank']}{e(x['code'])}{e(x['name'])}" + r"[\d,]+(?:\.00)?" + f2(x["amount"]) + f2(x["pct"]))
    for k in ("stocks", "top_bonds"):                                      # a row cut by a page end: name and amount found apart, the share is checked by arithmetic
        for x in r[k]: res[f"{k} {x['table']}.{x['rank']}"] |= x["code"] + x["name"] in t and cut(t, f"{x['amount']:,.2f}")
    if r["avg_remaining_days"] is not None: has("avg_remaining_days", f"报告期末投资组合平均剩余期限{r['avg_remaining_days']:.0f}报告期内")
    a, b = r["excerpt"][:40], r["excerpt"][-40:]; has("excerpt start", "运作分析" + e(a)); has("excerpt end", e(b) + r"4\.\d"); has("excerpt whole", e(r["excerpt"]))
    return res


def job(path):
    try: r = extract(path)
    except Exception as ex: return path.name, None, f"{type(ex).__name__}: {ex}", []
    return path.name, r, text_checks(r, path), check_arithmetic(r)


if __name__ == "__main__":
    import sqlite3
    db = sqlite3.connect(ROOT / "data/fund_pit.sqlite"); files = sorted((ROOT / "data/official").glob("eastmoney_*_20*Q*.pdf")); out = ROOT / "data/quarterly"; out.mkdir(exist_ok=True); totals = [0, 0, 0, 0]
    with ProcessPoolExecutor(4) as ex: results = list(ex.map(job, files))
    for name, r, text, bad in results:
        if r is None: print(name, "FAILED", text); continue
        code, q = re.match(r"eastmoney_(\d+)_(\d{4}Q\d)", name).groups(); (out / f"{code}_{q}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
        miss = [k for k, ok in text.items() if not ok]; hold = {}
        for ds, key in (("stock_holding", "stocks"), ("bond_holding", "top_bonds")):
            for p, in db.execute("SELECT payload FROM records WHERE dataset=? AND fund=? AND report_date=?", (ds, code, r["period"][1])):
                p = json.loads(p); hold[(key, str(p.get("code")))] = p["weight"]
        rows = [(k, x) for k in ("stocks", "top_bonds") for x in r[k]]; diff = [f"{x['code']} {x['pct']} vs {hold.get((k, x['code']))}" for k, x in rows if hold.get((k, x["code"])) is None or abs(hold[(k, x["code"])] - x["pct"]) > 0.0051]
        totals = [a + b for a, b in zip(totals, (len(text), len(miss), len(rows), len(diff)))]
        print(f"{code} {q} period {r['period'][1]} fields {len(text)} not found in text {miss} | arithmetic {bad} | holdings {len(rows)} AKShare differences {len(diff)} {diff[:4]}")
    names = {}
    for name, r, _, _ in results:
        for m in r["managers"] if r else []: names.setdefault((name.split("_")[1], m["start"]), {}).setdefault(m["name"], []).append(name.split("_")[2][:6])
    clash = {k: v for k, v in names.items() if any(a != b and (a in b) for a in v for b in v)}; print("manager names cut short in some reports:", clash or "none")
    print("TOTAL fields checked", totals[0], "missing", totals[1], "| holdings", totals[2], "differences", totals[3])
