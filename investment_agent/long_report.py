"""Bond risk block from a fund's interim or annual report PDF. Table cells only; no model, no network.

extract_risk(path) -> dict with this period and, where printed, the previous year-end. "none" means the report says
there is none; a field that is simply not printed is None. Unexpected structure raises ReportError.
"""
import re

import pdfplumber

from .quarterly import BOND_IDS, FOOTER, HEADER, ReportError, _block, DASH, _tables, bond_label, one, rejoin, join_cut, num, squash, undouble

LONG_HEADER = re.compile(r"^.{4,60}20\d\d年(?:中期报告|年度报告)(?:第\d+页[，,]?共\d+页)?$")
RATING = re.compile(r"按(短期|长期)信用评级列示的(债券|资产支持证券|同业存单)投资")
KINDS = {"债券": "bond", "资产支持证券": "abs", "同业存单": "ncd"}
BUCKETS = {8: ["1个月以内", "1-3个月", "3个月-1年", "1-5年", "5年以上", "不计息", "合计"], 7: ["6个月以内", "6个月-1年", "1-5年", "5年以上", "不计息", "合计"], 6: ["1年以内", "1-5年", "5年以上", "不计息", "合计"]}
SHIFT = re.compile(r"利率(?:平行)?(上升|增加|上调|下降|减少|下调)(?:25个?基点|25基准点|25BP|0\.25%|0\.25个百分点)", re.I)      # wording differs by company
STEP = re.compile(r"利率(?:平行)?(上升|增加|上调|下降|减少|下调)(\d+(?:\.\d+)?)(%|个?基点)")                         # any other step size
NO_RATE_RISK = re.compile(r"(?:利率风险不是本基金的主要风险|本基金[^。]{0,60}?因此[^。]{0,20}?利率风险[^。]{0,20}?(?:不重大|较小|很小))。")
NOT_MATERIAL = re.compile(r"[^。]*(?:市场?利率|利率)[^。]*(?:无重大影响|不会发生重大变动)[^。]*。")                      # the statement printed in place of the table
NO_BONDS = re.compile(r"未持有[^。]{0,8}债券|未持有按")


def last_two(c):
    """This period and the previous one: the last two cells, or the last two filled ones if empty columns lie between or after them. The note number is not a figure."""
    v = c[-2:] if all(c[-2:]) else [x for x in c[1:] if x and not re.fullmatch(r"[67]\.4\.\d+(\.\d+)*", x)][-2:]
    return v if len(v) == 2 else ["", ""]


def _events(page):
    """Text lines and tables of a page in reading order; lines inside a table are dropped."""
    tables = page.find_tables(); boxes = [t.bbox for t in tables]
    ev = [(t.bbox[1], "table", rejoin(undouble([[squash(c) for c in r] for r in t.extract()]))) for t in tables]
    for l in page.extract_text_lines(return_chars=False):
        s = squash(l["text"]); mid = (l["top"] + l["bottom"]) / 2
        if s and not HEADER.match(s) and not (page.page_number > 3 and LONG_HEADER.match(s)) and not FOOTER.fullmatch(s) and not any(b[1] <= mid <= b[3] for b in boxes): ev.append((l["top"], "line", s))
    return [e[1:] for e in sorted(ev, key=lambda e: e[0])]


def _ratings(events):
    out, key, rows = {}, None, None
    def close():
        if key and key not in out: out[key] = None if rows is None else rows
    for _, kind, x in events:
        if kind == "line":
            m = RATING.search(x)
            if m and "注" not in x and len(x) < 40:
                close(); key, rows = f"{'short' if m[1] == '短期' else 'long'}_{KINDS[m[2]]}", None
            elif key and rows is None and (x.startswith("无") or re.search("均?未持有", x)): out[key] = "none"; key = None
            continue
        for c in x if key else ():
            if one(c) and one(c)[0].endswith("信用评级"): rows = rows or {}; continue
            if rows is None or len(c) < 3: continue
            if c[0]: rows[c[0]] = [num(x) for x in last_two(c)]
            if c[0] == "合计": out[key] = rows; key = None; break
    close()
    return out


ORG = re.compile(r"[\u4e00-\u9fa5（）()]{0,26}(?:公司|银行|国开行|农发行|进出口行|农商行|证券|人寿|财险|保险)")
NOT_ORG = re.compile("本基金|主体|管理人|托管人|报告|处罚|情形|监管|监督|人民银行|除|其他|其余|所持|以上|上述|分别|年")
NEGATIVE = re.compile("未|没有|不存在|无受到|无被|是否|除.{0,30}外|其他前十名|其余")


def _issuers(text):
    """(issuer names, printed passage, state) from the statement about penalised or investigated issuers. state: named | none (the report says so) | unread.

    Companies word this very differently, so: cut it into clauses, drop headings and denials, and take organisation names only from the grammatical
    subject of what is left (what stands before "was penalised"). A penalty without a readable name is "unread", never "none".
    """
    starts = [m.start() for m in re.finditer("前十名证券的?发行主体", text)]
    if not starts: return [], None, "unread"
    part = text[next((s for s in starts if "...." not in text[s:s + 200]), starts[-1]):][:9000]; end = re.search(r"\d\.\d+\.\d(?!\d)|备选股票库|其他各项资产构成|前十名股票", part[30:]); passage = part[:end.start() + 30] if end else part
    body = re.sub(r"^.{0,140}?(?:处罚|谴责)的?(?:情形|情况)?(?:的投资决策程序)?(?:说明)?(?=报告期内|本报告期内|本基金|基金投资|根据|\d{4}年|[\u4e00-\u9fa5]{2,20}(?:公司|银行)(?:在|于|出现))", "", passage) if re.match(r"前十名证券的?发行主体(?:本期|被监管)", passage) else passage
    names, penalty, denied = [], False, False
    for s in re.split("[。；;：]", body):
        if not re.search("处罚|谴责|立案|批评|警示|罚款", s): continue
        maker = re.search(r"发行人([^（(，]{2,30})", s) or re.search(r"给予([^，]{2,30}?)(?:\d|罚款|警告|行政)", s)
        if NEGATIVE.search(s) and not maker: denied = True; continue
        penalty = True
        subject = maker[1] if maker else re.split("主体中[，,]?|发行主体|年内，", re.split(r"(?:出现|具有)?在本?报告编制|报告编制日前一年内(?:曾)?受|(?:曾)?受到|收到|因|被|于\s?\d|于近日|发布", re.sub(r"^.{0,60}?报告编制日前一年内，", "", s))[0])[-1]
        for x in re.split("[、，,和与及]", re.sub(r"[【】]|^.*?\d日[，,]?", "", subject)):
            if ORG.fullmatch(x) and not NOT_ORG.search(x) and x not in names: names.append(x)
    return names, passage[:3000], "named" if names else "unread" if penalty or not denied else "none"


def extract_risk(path):
    with pdfplumber.open(path) as doc:
        ev = [(p.page_number, *e) for p in doc.pages for e in _events(p)]
    rows = [(p, i, c) for i, (p, kind, x) in enumerate(ev) if kind == "table" for c in x]; rows = join_cut(rows, {"卖出回购金融资产款", "利率敏感度缺口", "负债总计", "资产总计", "净资产合计", "负债合计"}); text = "".join(x for _, k, x in ev if k == "line"); out = {"pages": {}}
    title = re.search(r"(20\d\d|二[0〇零○]二[五六])年(年度报告|中期报告)", "".join(squash(c) for _, k, c in ev[:12] if k == "line"))
    if not title: raise ReportError("not an interim or annual report")
    year = title[1] if title[1].isdigit() else "202" + str("〇一二三四五六".index(title[1][-1])); out["period_end"] = f"{year}-{'12-31' if title[2] == '年度报告' else '06-30'}"

    # balance sheet: the two last cells are this period and the previous year-end
    bs = {}
    for page, _, c in rows:
        if len(c) >= 3 and c[0] in ("资产总计", "负债合计", "净资产合计", "卖出回购金融资产款", "资产支持证券投资", "其中：债券投资", "债券投资") and c[0] not in bs:
            v = last_two(c)
            if v == ["", ""]: continue
            try: bs[c[0]] = [num(v[0]), num(v[1])]; out["pages"].setdefault("balance", page)
            except ReportError: pass
        if "净资产合计" in bs: break
    if not {"资产总计", "负债合计", "净资产合计", "卖出回购金融资产款"} <= set(bs): raise ReportError(f"balance sheet incomplete: {list(bs)}")
    out["net_assets"], out["total_assets"], out["liabilities"], out["repo"] = (bs[k] for k in ("净资产合计", "资产总计", "负债合计", "卖出回购金融资产款"))
    out["abs"] = bs.get("资产支持证券投资"); out["bonds"] = bs.get("其中：债券投资") or bs.get("债券投资")

    out["ratings"] = _ratings(ev)
    m = re.search(r"除国债、.{0,90}?以外的债券占基金资产净值的比例为([\d.]+)%", text); out["credit_bonds_pct"] = float(m[1]) if m else None      # wording differs by year; a page header may sit inside
    if not m and "以外的债券占基金资产净值的比例为" in text: raise ReportError("credit bond share is printed but was not read")

    # repricing buckets, this period then previous year-end
    out["buckets"], cur = [], None; whole = []
    for page, i, c in rows:                            # a row cut by a page end continues in the first row of the next page's table
        if whole and page != whole[-1][0] and len(c) == len(whole[-1][2]) == 6 and "不计息" not in c and re.fullmatch(r"(敏感|度|缺|口|款|计|产|金|总){0,4}", c[0]) and all(re.fullmatch(r"[\d.,]*", x) for x in c[1:]):
            whole[-1] = (page, i, [a + b for a, b in zip(whole[-1][2], c)])
        else: whole.append((page, i, c))
    for page, _, c in whole:
        if "不计息" in c and one(c)[-1] == "合计" and "" in c[1:]:                            # headings printed vertically or on several lines: only some are readable
            cur = dict(labels=[], seen=[x for x in one(c) if x in BUCKETS[8] + BUCKETS[7] + BUCKETS[6]]); out["buckets"].append(cur); out["pages"].setdefault("buckets", page); continue
        if cur is not None and "seen" in cur and c[0] in ("货币资金", "银行存款", "资产总计") and len(one(c)) in BUCKETS:
            cur["labels"] = BUCKETS[len(one(c))]
            if set(cur.pop("seen")) - set(cur["labels"]): raise ReportError("repricing headings do not fit the number of columns")
        if cur is not None and len(c) > len(cur["labels"]) + 1 == len(one(c)): c = one(c)      # the continued table has empty columns; a full row prints a dash where there is nothing
        if "不计息" in c and c[-1] == "合计": cur = dict(labels=c[1:]); out["buckets"].append(cur); out["pages"].setdefault("buckets", page)
        elif cur is not None and (k := {"资产总计": "assets", "负债总计": "liabilities", "卖出回购金融资产款": "repo"}.get(c[0], "gap" if c[0].startswith("利率敏感") else None)) and k not in cur and len(c) == len(cur["labels"]) + 1:
            cur[k] = [num(x) for x in c[1:]]
            if k == "gap": cur = None

    for i, b in enumerate(out["buckets"][:2]):
        if "repo" not in b and not out["repo"][i]: b["repo"] = [None] * len(b["labels"])        # row left out because there is no repo
    note = NO_RATE_RISK.search(text)
    if not out["buckets"] and note: pass                                                # a feeder fund states that rate risk is not material and prints no table
    elif not out["buckets"] and any(c[0].startswith("本期末") and c[-1] == "合计" and "不计息" not in c and "1-5年" in c for _, _, c in rows): out["bucket_note"] = "报告的重新定价表没有合计行，未使用"
    elif any(not {"assets", "liabilities", "gap", "repo"} <= set(b) for b in out["buckets"]) or len(out["buckets"]) != 2: raise ReportError(f"repricing table incomplete: {[sorted(b) for b in out['buckets']]}")

    # sensitivity to 25 basis points
    out["rate_up"] = out["rate_down"] = None; out["rate_note"] = None
    where = [i for i, (_, _, c) in enumerate(rows) if any(SHIFT.search(x) for x in c)]
    if where:
        near = "".join("".join(c) for _, _, c in rows[max(0, where[0] - 12):where[0]]).replace("相关风险变量的变动", "").replace("相关风险变量", ""); unit = re.search(r"单位：人民币(万?)元", near)
        if not unit: raise ReportError("sensitivity unit not found")
        scale = 10000 if unit[1] else 1
        def val(x):
            if x in DASH: return None
            m = re.fullmatch(r"(减少|增加)?约?(-?[\d,.]+)", x)
            if not m: raise ReportError(f"sensitivity value {x!r}")
            return float(m[2].replace(",", "")) * scale * (-1 if m[1] == "减少" else 1)
        for i in where:
            page, _, c = rows[i]; way = next(m[1] for x in c if (m := SHIFT.search(x))); out["rate_up" if way in ("上升", "增加", "上调") else "rate_down"] = [val(x) for x in last_two(c)]; out["pages"]["sensitivity"] = page
        if out["rate_up"] and not out["rate_up"][0]: out["rate_up"] = out["rate_down"] = None; out["rate_note"] = "报告的敏感性分析表对本期写的是没有影响"
        out["rate_unit"] = "万元" if unit[1] else "元"
    elif m := re.search(r"利率风险的敏感性分析(.{0,40}未持有.{0,80}?。)", text): out["rate_note"] = m[1]
    elif note: out["rate_note"] = note[0]
    elif (part := re.search(r"利率风险的敏感性分析(?!\.)(.{10,700}?)\d\.\d\.\d+\.\d+\.2外汇风险", text)) and (said := NOT_MATERIAL.search(part[1])): out["rate_note"] = said[0]
    elif big := [c for _, _, c in rows if any(STEP.search(x) for x in c)]:       # another step size: kept as printed, never scaled
        s = STEP.search("".join(big[0])); step = f"{float(s[2]) if s[3] == '%' else int(s[2]) / 100:g} 个百分点"
        out["rate_note"] = f"报告只给出利率变动 {step} 时（而不是 0.25 个百分点）对净资产的影响：" + "，".join(f"{'上升' if STEP.search(''.join(c))[1] in ('上升', '增加', '上调') else '下降'}时 {num(c[-2]):,.2f} 元" for c in big)
    else: raise ReportError("sensitivity table not found")

    total = lambda c: "合计" in c[:2]
    mix = _block(rows, lambda c: c[:2] == ["序号", "债券品种"], lambda c: len(c) == 4, total)
    if mix and total(mix[-1][1]):
        out["bond_mix"] = []
        for _, c in mix[:-1]:
            if c[1] and c[2:] == ["", ""] and out["bond_mix"]: out["bond_mix"][-1]["label"] += c[1]
            elif c[1]: out["bond_mix"].append(dict(label=c[1], amount=num(c[2]), pct=num(c[3]) if num(c[2]) is None else num(c[3]) or 0.0))
        for x in out["bond_mix"]: x["label"] = bond_label(x["label"])
        if bad := [x["label"] for x in out["bond_mix"] if x["label"] not in BOND_IDS]: raise ReportError(f"unknown bond types {bad}")
        out["bond_mix_total"] = dict(amount=num(mix[-1][1][2]), pct=num(mix[-1][1][3])); out["pages"]["bond_mix"] = mix[0][0]
    elif re.search(r"期末按债券品种分类的债券投资组合注?[：:]?(?:无。|本基金本报告期末未持有债券)", text): out["bond_mix"], out["bond_mix_total"] = [], dict(amount=None, pct=None)
    else: raise ReportError("bond type table not found")
    out["issuers"], out["issuers_text"], out["issuers_state"] = _issuers(text)
    return out


def public_debt(r): return sum(x["amount"] or 0.0 for x in r["bond_mix"] if x["label"] in ("国家债券", "央行票据", "其中：政策性金融债"))


def rating_scope(r):
    """Which bonds the rating tables cover. Companies differ: "all" = every bond; "credit" = without treasury, central bank and policy bank bonds,
    so their "unrated" holds no government paper; "credit_no_local" = the same and without local government bonds (printed as "其他"). Decided by the amounts, which must match to the cent; None = neither fits, and the unrated figures must not be used."""
    z = lambda x: x or 0.0; tot = sum(z(v["合计"][0]) for k, v in r["ratings"].items() if isinstance(v, dict) and k.endswith(("bond", "ncd"))); gap = z(r["bond_mix_total"]["amount"]) - tot
    local = sum(z(x["amount"]) for x in r["bond_mix"] if x["label"] in ("其他", "地方政府债"))
    return "all" if abs(gap) <= 0.05 else "credit" if abs(gap - public_debt(r)) <= 0.05 else "credit_no_local" if abs(gap - public_debt(r) - local) <= 0.05 else None


def derived(r, i=0):
    """Figures computed from the printed ones. i=0 this period, i=1 previous year-end.

    implied_duration = mean of the two 25bp effects / (net assets * 0.0025): percent change in fund value per
    1 percentage point of interest rates. It is the fund's own estimate for a small parallel shift, not a maturity.
    """
    nav = r["net_assets"][i]; up, down = (r[k][i] if r[k] else None for k in ("rate_up", "rate_down"))
    sums = {k: (v["未评级"][i] or 0.0) if isinstance(v, dict) and "未评级" in v else 0.0 for k, v in r["ratings"].items()}
    return dict(repo_ratio=(r["repo"][i] or 0.0) / nav, abs_ratio=((r["abs"] or [0, 0])[i] or 0.0) / nav, implied_duration=(down - up) / 2 / (nav * 0.0025) if up is not None else None,
                rate_up_pct=up / nav if up is not None else None, unrated_ratio=(sums.get("short_bond", 0) + sums.get("long_bond", 0)) / nav)


def check_arithmetic(r):
    bad = []
    def eq(name, a, b, tol=0.02):
        if a is None or b is None or abs(a - b) > tol: bad.append(f"{name}: {a} vs {b}")
    z = lambda x: x or 0.0
    for i in (0, 1): eq(f"assets - liabilities [{i}]", r["total_assets"][i] - r["liabilities"][i], r["net_assets"][i])
    for k, v in r["ratings"].items():
        if isinstance(v, dict):
            for i in (0, 1): eq(f"{k} adds up [{i}]", sum(z(x[i]) for n, x in v.items() if n != "合计"), z(v["合计"][i]))
    tot = lambda key, i: z(v["合计"][i]) if isinstance(v := r["ratings"].get(key), dict) else 0.0
    bonds = sum(tot(k, 0) for k in ("short_bond", "long_bond", "short_ncd", "long_ncd"))
    if r["rate_up"] and r["ratings"] and rating_scope(r) is None: bad.append(f"rating tables {bonds} match neither all bonds {r['bond_mix_total']['amount']} nor credit bonds only")      # not asked of funds without bond risk
    rated, held = tot("short_abs", 0) + tot("long_abs", 0), z((r["abs"] or [0])[0])
    if rated > held + 0.02: bad.append(f"ABS rating tables {rated} above balance sheet {held}")                 # some companies rate only a part; the packet then leaves ABS ratings out
    for i, b in enumerate(r["buckets"][:2]):
        for k in ("assets", "liabilities", "gap") if b["gap"][-1] is not None else ("assets", "liabilities"): eq(f"bucket {k} adds up [{i}]", sum(z(x) for x in b[k][:-1]), z(b[k][-1]))
        eq(f"bucket gap equals net assets [{i}]", b["gap"][-1] if b["gap"][-1] is not None else z(b["assets"][-1]) - z(b["liabilities"][-1]), r["net_assets"][i]); eq(f"bucket repo equals balance sheet [{i}]", z(b["repo"][-1]), z(r["repo"][i]))
    main = [x for x in r["bond_mix"] if not x["label"].startswith("其中")]; eq("bond types add up", sum(z(x["amount"]) for x in main), z(r["bond_mix_total"]["amount"]))
    for x in r["bond_mix"]:
        if x["amount"] is not None: eq(f"bond % {x['label']}", x["amount"] / r["net_assets"][0] * 100, x["pct"], 0.0051)
    if r["rate_up"] and not (r["rate_up"][0] < 0 < r["rate_down"][0]): bad.append("rate effects have unexpected signs")
    return bad
