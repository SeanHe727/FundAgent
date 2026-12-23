"""Extract a fund's quarterly report from its PDF. Works on the report's table cells; no model, no network.

extract(path) -> dict. A field that is not printed is None or an empty list; a dash in a table is kept as None
(= the report says there is none). Anything structurally unexpected raises ReportError instead of being guessed.
"""
import re

import pdfplumber                       # follows the printed table lines; deterministic

DASH = {"-", "－", "--", "－－", "—", ""}
HEADER = re.compile(r"^.{4,60}20\d\d年第[1-4一二三四]季度报告(第\d+页共\d+页)?\d*$")
BOND_IDS = {"国家债券": "gov", "央行票据": "cb", "金融债券": "fin", "其中：政策性金融债": "policy", "企业债券": "corp", "企业短期融资券": "cp", "中期票据": "mtn",
            "可转债（可交换债）": "conv", "同业存单": "ncd", "地方政府债": "local", "其他": "other"}


class ReportError(ValueError):
    pass


def squash(x): return re.sub(r"\s", "", x or "")
FOOTER = re.compile(r"\d{1,3}|第\d+页(?:[，,]?共\d+页)?")
def bond_label(x): return x.replace("(", "（").replace(")", "）")


def num(x):
    x = re.sub("[①②③④]", "", squash(x)).rstrip("份%％天")       # circled header digits can overlap the first row
    if x in DASH: return None
    if not re.fullmatch(r"-?[\d,]+(\.\d+)?", x): raise ReportError(f"not a number: {x!r}")
    return float(x.replace(",", ""))


def date(x):
    m = re.fullmatch(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?", squash(x))
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else None


def undouble(t):
    """Undo two drawing habits that shift header cells off their column. Any other table comes back unchanged except for empty columns at its right edge.

    double lines     every cell has narrow empty neighbours; the header starts in column 1 and the data in column 0, and a header cell is cut into several rows
    shifted header   one header cell sits one column to the right of its figures
    """
    w = len(t[0])
    if any(len(r) != w for r in t): return t
    while w > 4 and not any(r[w - 1] for r in t): t = [r[:w - 1] for r in t]; w -= 1
    used = lambda rows: {i for r in rows for i in range(w) if r[i]}
    lead = []
    for r in t:
        if r[0]: break
        lead.append(r)
    head, data = used(lead), used(r for r in t if r[0])
    if 1 in head and 0 in data and 1 not in data:
        groups = []
        for i in range(w):
            mark = all(r[i] in ("", ")", "）") for r in t)
            if groups and (mark or not any(any(r[k] for k in groups[-1]) and r[i] for r in t)): groups[-1].append(i)
            else: groups.append([i])
        rows, open_head = [], False
        for r in t:
            c = ["".join(r[k] for k in g) for g in groups]
            if not any(c): continue
            is_head = not r[0] and not used([r]) & (data - head)
            if is_head and open_head: rows[-1] = [a + b for a, b in zip(rows[-1], c)]
            else: rows.append(c)
            open_head = is_head
        return rows
    if t[0][0] == "序号":
        body = used(r for r in t if r[0].isdigit()); top = used(r for r in t if not r[0].isdigit()); drop = [i for i in range(1, w) if i in top - body and i - 1 in body - top]
        if drop: return [[r[i] + (r[i + 1] if i + 1 in drop else "") for i in range(w) if i not in drop] for r in t]
    return t


SPANS = ("过去三个月", "过去六个月", "过去一年", "过去三年", "过去五年")


def one(c): return [x for x in c if x]


def rejoin(t):
    """Put a number back together that is printed on two lines beside a one-line row: ['', '', '10,039,454,900', ''], ['6', '中期票据', '', '33.59'], ['', '', '.58', '']."""
    out = [list(r) for r in t]
    for a, b, c in zip(out, out[1:], out[2:]):
        k = [i for i, x in enumerate(a) if x]
        if len(k) == 1 and k == [i for i, x in enumerate(c) if x] and b[0].isdigit() and not b[k[0]] and re.fullmatch(r"-?[\d,.]+", a[k[0]]) and re.fullmatch(r"[\d,.]+", c[k[0]]): b[k[0]] = a[k[0]] + c[k[0]]; a[k[0]] = c[k[0]] = ""
    return out


def _tables(pages):
    """All rows in order as (page number, table number, cells)."""
    n = 0
    for page in pages:
        for t in page.extract_tables():
            n += 1
            for r in rejoin(undouble([[squash(c) for c in r] for r in t])): yield page.page_number, n, r


def _block(rows, is_header, is_row, stop=lambda c: False):
    """Rows of the first table whose header matches, following it across page breaks until a row no longer fits."""
    out, on, table = [], False, None
    for page, t, c in rows:
        if not on: on = is_header(c); table = t; continue
        if stop(c): out.append((page, c)); break
        if is_row(c): out.append((page, c)); table = t
        elif t != table and out: break
    return out


def managers(block):
    """Manager rows. A row cut by a page end continues on the next page, so its cells (even part of a name or date) are joined again."""
    rows = []
    for page, c in block:
        if rows and page != rows[-1][0] and not date(c[2]): rows[-1] = (page, [a + b for a, b in zip(rows[-1][1], c)])
        else: rows.append((page, c))
    return [dict(name=c[0], start=date(c[2]), left=date(c[3])) for _, c in rows if c[0] and date(c[2])]


def join_cut(rows, labels):
    """Put a row cut by a page end back together, but only if its two label halves make up one of `labels`."""
    out = []
    for page, t, c in rows:
        if out and page != out[-1][0] and len(c) == len(out[-1][2]) and c[0] and out[-1][2][0] and out[-1][2][0] not in labels and out[-1][2][0] + c[0] in labels: out[-1] = (out[-1][0], out[-1][1], [a + b for a, b in zip(out[-1][2], c)])
        elif out and page != out[-1][0] and len(c) == len(out[-1][2]) and len(one(c)) == 1 and re.fullmatch(r"\.?\d{1,2}", one(c)[0]) and re.fullmatch(r"-?[\d,]{5,}(\.\d?)?", x := out[-1][2][k := next(i for i, v in enumerate(c) if v)]) and re.fullmatch(r"-?[\d,]+\.\d\d", x + c[k]): out[-1][2][k] = x + c[k]      # the last decimals went to the next page
        else: out.append((page, t, list(c)))
    return out


BASICS = {"基金简称", "基金主代码", "业绩比较基准", "风险收益特征", "基金管理人", "基金托管人", "基金合同生效日", "报告期末基金份额总额", "下属分级基金的基金简称", "下属分级基金的交易代码", "报告期末下属分级基金的份额总额", *(f"{i}.期末基金{x}" for i in range(2, 7) for x in ("资产净值", "份额净值"))}


def _lines(pages):
    for page in pages:
        for line in (page.extract_text() or "").splitlines():
            s = squash(line)
            if s and not HEADER.match(s) and not FOOTER.fullmatch(s): yield s


def extract(path):
    with pdfplumber.open(path) as doc: rows = join_cut(list(_tables(doc.pages)), BASICS); text = "".join(_lines(doc.pages))
    out = {"pages": {}}

    # section 2: label / value rows; a row with an empty label continues the previous one across a page break
    basics, last = {}, None
    for page, _, c in rows:
        label, vals = re.sub(r"[(（]份[)）]$", "", c[0]).replace("下属两级基金", "下属分级基金"), one(c[1:])
        if label == "主要财务指标" or label.startswith("1.本期") or any(re.match(r"(?:报告期)?[（(]20", x) for x in c): break
        if label: last = label; basics.setdefault(label, (page, vals))
        elif last and vals:
            if last == "下属分级基金的交易代码": basics[last] = (basics[last][0], vals + basics[last][1])      # front/back-end code row sits underneath
            elif len(vals) == 1: basics[last] = (basics[last][0], [basics[last][1][0] + ("" if basics[last][1][0].endswith(vals[0]) else vals[0])])      # some reports print the last line again on the next page
    said = re.search(r"风险收益特征(本基金.{10,600}?。)基金管理人", text)
    if "风险收益特征" not in basics and said: basics["风险收益特征"] = (None, [said[1]])              # a row alone on its page is not drawn as a table
    if "风险收益特征" not in text: basics["风险收益特征"] = (None, [None])                              # some old funds do not print it
    if "下属分级基金的基金简称" not in basics and not re.search("下属.{0,4}基金", text): basics |= {"下属分级基金的基金简称": basics.get("基金简称"), "报告期末下属分级基金的份额总额": basics.get("报告期末基金份额总额")}      # one share class only
    def field(name, label, conv=lambda v: v[0]):
        if label not in basics: raise ReportError(f"missing {label}")
        out[name] = conv(basics[label][1]); out["pages"][name] = basics[label][0]
    for name, label in (("name", "基金简称"), ("code", "基金主代码"), ("benchmark", "业绩比较基准"), ("risk_text", "风险收益特征"), ("company", "基金管理人"), ("custodian", "基金托管人")): field(name, label)
    field("start", "基金合同生效日", lambda v: date(v[0])); field("shares_total", "报告期末基金份额总额", lambda v: num(v[0]))
    field("classes", "下属分级基金的基金简称", list); field("class_shares", "报告期末下属分级基金的份额总额", lambda v: [num(x) for x in v])
    n = len(out["classes"]); rest = (out["shares_total"] or 0) - sum(x or 0 for x in out["class_shares"])
    if len(out["class_shares"]) == n - 1 and rest > 0 and f"{rest:,.2f}" in text: out["class_shares"].append(round(rest, 2))      # last cell lost by the table reader but printed; shares x unit NAV checks it

    # section 3.1
    period = re.search(r"报告期[（(](20\d\d年\d+月\d+日)[-－—至](20\d\d年\d+月\d+日)[)）]", text)
    period = period or next((m for _, _, c in rows for x in c if (m := re.match(r"报告期[（(](20\d\d年\d+月\d+日)[-－—至](20\d\d年\d+月\d+日)[)）]", x))), None)      # the text layer mixes it with the class names
    if not period: raise ReportError("reporting period not found")
    out["period"] = [date(period[1]), date(period[2])]
    for name, label in (("class_nav", "期末基金资产净值"), ("class_unit_nav", "期末基金份额净值")):
        hit = [(p, one(c[1:])) for p, _, c in rows if re.fullmatch(r"\d\." + label, c[0])]
        out[name] = [num(x) for x in hit[0][1]] if hit else None
        if hit: out["pages"][name] = hit[0][0]
    if out["class_nav"] is None or not n == len(out["class_nav"]) == len(out["class_shares"]): raise ReportError("share classes do not line up")
    out["nav_total"] = round(sum(x or 0 for x in out["class_nav"]), 2)

    # section 3.2.1: one table per share class, in the order of the classes
    tables = []
    for page, _, c in rows:
        v = one(c[1:])                           # some tables have empty helper columns
        if c[0] in SPANS and len(v) == 6:
            if not tables or SPANS.index(c[0]) <= max(map(SPANS.index, tables[-1])): tables.append({}); out["pages"].setdefault("returns", page)            # periods start again: the next share class
            fund, bench, diff = num(v[0]), num(v[2]), num(v[4])
            if None not in (fund, bench, diff) and abs(fund - bench - diff) > 0.011: raise ReportError(f"{c[0]}: return minus benchmark is not the printed difference")
            tables[-1][c[0]] = dict(fund=fund, benchmark=bench)
    if not tables: raise ReportError("no return table found")
    out["returns"] = tables[0]; out["class_returns"] = tables if len(tables) == n else None
    codes = [x for x in basics.get("下属分级基金的交易代码", (0, []))[1] if re.fullmatch(r"\d{6}", x)]; out["class_codes"] = codes if len(codes) == n else None

    # section 4.1
    block = _block(rows, lambda c: c[0] == "姓名" and "职务" in c, lambda c: len(c) == 6)
    out["managers"] = managers(block)
    if not out["managers"]: raise ReportError("no manager found")
    out["pages"]["managers"] = block[0][0]

    # section 5
    total = lambda c: "合计" in c[:2]
    assets = _block(rows, lambda c: one(c)[:2] == ["序号", "项目"] and any("金额" in x for x in c), lambda c: len(c) == 4, total)
    bonds = _block(rows, lambda c: c[:2] == ["序号", "债券品种"], lambda c: len(c) == 4, total)
    for name, b in (("assets", assets), ("bonds", bonds)):
        if name == "bonds" and not b and re.search(r"按债券品种分类的债券投资组合注?[：:]?(?:无。|本基金本报告期末未持有债券)", text): out["bonds"], out["bonds_total"] = [], dict(amount=None, pct=None); continue
        if not b or not total(b[-1][1]): raise ReportError(f"{name} table has no total row")
        out[name] = []
        for _, c in b[:-1]:
            if c[1] and c[2:] == ["", ""] and out[name]: out[name][-1]["label"] += c[1]           # label broken by a page end
            elif c[1]: out[name].append(dict(label=c[1], amount=num(c[2]), pct=num(c[3]) if num(c[2]) is None else num(c[3]) or 0.0))      # a dash beside an amount means it rounds to zero; arithmetic checks that
        out[name + "_total"] = dict(amount=num(b[-1][1][2]), pct=num(b[-1][1][3])); out["pages"][name] = b[0][0]
    for x in out["bonds"]:
        x["label"] = bond_label(x["label"])
        if x["label"] not in BOND_IDS: raise ReportError(f"unknown bond type {x['label']}")
    holding = lambda c: len(c) == 6 and c[0].isdigit() and re.fullmatch(r"[0-9A-Z.]{4,12}", c[1]) is not None
    row = lambda c: dict(rank=int(c[0]), code=c[1], name=c[2], amount=num(c[4]), pct=num(c[5]))
    def listing(kind):
        res, seen, table, on = [], 0, None, False
        for page, t, c in rows:
            if len(c) > 6 and len(one(c)) == 6: c = one(c)                                          # header cut by a page end leaves empty columns
            # an enhanced index fund prints two stock tables: index part, then active part
            if one(c)[:2] == ["序号", kind + "代码"] and len(one(c)) >= 5 and any("数量" in x or "公允价值" in x or "摊余成本" in x for x in c) and not any("受限" in x or "限售" in x or "锁定" in x for x in c): seen += 1; on = True; table = t; out["pages"].setdefault(kind, page); continue
            if on and holding(c): res.append(row(c) | {"table": seen}); table = t
            elif on and c[0] == "序号": on = False                                                  # the next listing begins
            elif on and c[0] == "": table = t         # rest of a header broken by a page end
            elif on and t != table: on = False
        return res
    out["stocks"], out["top_bonds"] = listing("股票"), listing("债券")
    days = {c[0]: num(c[1]) for _, _, c in rows if c[0].startswith("报告期") and "投资组合平均剩余期限" in c[0]}
    out["avg_remaining_days"] = days.get("报告期末投资组合平均剩余期限")

    # section 4: the manager's own words
    found = [m for a in re.finditer(r"4\.\d(?:\.\d)?报告期内基金(?:的)?投资策略和运作分析", text) if (m := re.compile(r"(.*?)4\.\d(?:\.\d)?报告期内基金的?业绩表现").match(text, a.end())) and 100 < len(m[1]) < 8000 and "....." not in m[1]]; m = found[-1] if found else None      # the first hit can be the table of contents
    if not m: raise ReportError("operation excerpt not found")
    out["excerpt"] = m[1]
    return out


def check_arithmetic(r):
    """Identities the printed figures must satisfy; returns the ones that fail. Tolerances are rounding only."""
    bad = []
    def eq(name, a, b, tol):
        if a is None or b is None or abs(a - b) > tol: bad.append(f"{name}: {a} vs {b}")
    a, t = r["assets"], r["assets_total"]["amount"]; nav = r["nav_total"]; top = [x for x in a if not x["label"].startswith("其中") and x["label"] not in ("资产支持证券", "股票", "债券")]
    eq("asset rows add up", sum(x["amount"] or 0 for x in top), t, 0.02); eq("asset total %", r["assets_total"]["pct"], 100, 0)
    for x in a:
        if x["amount"] is not None: eq(f"asset % {x['label']}", x["amount"] / t * 100, x["pct"], 0.0051)
    b = [x for x in r["bonds"] if not x["label"].startswith("其中")]; bt = r["bonds_total"]["amount"] or 0
    eq("bond rows add up", sum(x["amount"] or 0 for x in b), bt, 0.02)
    for x in r["bonds"] + [dict(label="total", **r["bonds_total"])]:
        if x["amount"] is not None: eq(f"bond % {x['label']}", x["amount"] / nav * 100, x["pct"], 0.0051)
    held = next((x["amount"] for x in a if x["label"] == "其中：债券"), None); eq("bond table equals asset table", bt, held or 0, 0.02)
    for x in r["stocks"] + r["top_bonds"]: eq(f"holding % {x['code']}", x["amount"] / nav * 100, x["pct"], 0.0051)
    for i, (s, v) in enumerate(zip(r["class_shares"], r["class_nav"])):
        if s is None and v is None: continue                                                         # a class nobody holds yet
        u = r["class_unit_nav"][i] if r["class_unit_nav"] else 1.0; eq(f"class {i} shares x unit NAV", v / s, u, 0.00051)
    eq("class shares add up", sum(x or 0 for x in r["class_shares"]), r["shares_total"], 0.02)
    for kind in ("stocks", "top_bonds"):
        for n in {x["table"] for x in r[kind]}:
            ranks = [x["rank"] for x in r[kind] if x["table"] == n]
            if ranks[0] != 1 or any(x not in (ranks[i - 1], i + 1) for i, x in enumerate(ranks) if i): bad.append(f"{kind} ranks {ranks}")      # ties share a rank
    stock = next((x["amount"] for x in a if x["label"] == "其中：股票"), None)
    if stock and not r["stocks"]: bad.append("stocks held but none extracted")
    if r["bonds_total"]["amount"] and not r["top_bonds"]: bad.append("bonds held but none extracted")
    return bad
