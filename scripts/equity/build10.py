"""Nine blocks of material for each fund of the ten-fund run, from saved files only (no network). What is not there is written as 缺, with the reason; nothing is filled in or guessed.

Where Sina and the fund's own report give the same item, the report decides and the difference is listed in checks_v5.json. Earlier packets stay as they were; these go to packets_v5. What companies do, the purchase fee and the scope of investment come from fetch_extra.py.
"""
import ast, io, json, re, sqlite3, sys
import numpy as np, pandas as pd
import steady as S, report_text as R, compare_peers as P
from fetch10 import FUNDS, quarters, halves, saved, is_a, market, stocks, parse_report_title
from investment_agent.fund_facts import benchmark_returns, first_day, in_office, predecessors, shares, side_by_side, size_class, sole_name, style, tally, terms
from investment_agent.holding_risk import after_holding, common_days, risk
from select10 import ASOF, text, plain, rows, about, share
LACK = "缺"; OUT = S.HOME / "packets_v5"; EXTRA = S.ROOT / "data/equity/extra"; T = S.HOME / "text"; KIND = {"03-31": ("Q1",), "06-30": ("Q2", "H1"), "09-30": ("Q3",), "12-31": ("Q4", "FY")}; DAY = "2026-12-22 至 23 取得"
r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)
con = sqlite3.connect(f"file:{S.ROOT}/data/equity_pit.sqlite?mode=ro", uri=True)
index = lambda code: pd.Series({d: json.loads(p)["value"] for d, p in con.execute("select report_date,payload from records where dataset='index' and fund=? order by 1", (code,))})
IX = {k: index(v) for k, v in {"沪深300": "csi_000300", "中证1000": "csi_000852", "中证偏股型基金指数 930950": "csi_930950", "国证成长": "cni_399370", "国证价值": "cni_399371"}.items()}
CODES = "11 22 23 24 27 28 33 34 35 36 37 41 42 43 45 46 48 49 51 61 62 63 64 65 71 72 73 74 75 76 77".split(); NAMES = "农林牧渔 基础化工 钢铁 有色金属 电子 汽车 家用电器 食品饮料 纺织服饰 轻工制造 医药生物 公用事业 交通运输 房地产 商贸零售 社会服务 银行 非银金融 综合 建筑材料 建筑装饰 电力设备 机械设备 国防军工 计算机 传媒 通信 煤炭 石油石化 环保 美容护理".split(); SW = dict(zip(CODES, NAMES))
SECTOR = {json.loads(p)["name"]: f for f, p in con.execute("select fund,payload from records where dataset='index' and fund like 'sw_%' group by fund")}      # present names; industry_value has the old ones before December 2021
NEW_CLASSES = "2021-12-01"      # Shenwan regrouped its industries; earlier month ends of the same code describe other companies
def industry(code, day): x = con.execute("select payload from records where dataset='industry_history' and fund=? and report_date<=? order by report_date desc limit 1", (code, day)).fetchone(); return SW.get(json.loads(x[0])["industry_code"][:2], LACK) if x else ("港股，没有申万分类" if not is_a(code) else LACK)
def span(s, a, b=ASOF):
    if s.index[0] > a: return None
    x = s[s.index <= b]; base = s[s.index < a]; return r2((x.iloc[-1] / (base.iloc[-1] if len(base) else s.iloc[0]) - 1) * 100)
COMPARE = ("沪深300", "中证偏股型基金指数 930950")
body = lambda c, k: (lambda x: x[x.find("查看旗下全部基金") + 9 if "查看旗下全部基金" in x else 0:x.find("*注：新浪财经提醒")])(plain(text(saved(f"sina/{c}/{k}.html"))))
number = lambda x: None if x in ("-", "--", "") else float(x.replace(",", ""))


def nav(c):
    """Unit NAV, accumulated NAV and a total-return series, up to ASOF. A step in accumulated minus unit NAV is a payout, reinvested on that day."""
    d = pd.DataFrame(rows(saved(f"sina/{c}/nav.json"))); d["day"] = d.fbrq.str[:10]; d = d.drop_duplicates("day").set_index("day").sort_index(); d = d[d.index <= ASOF]; u, a = d.jjjz.astype(float), d.ljjz.astype(float); paid = (a.diff() - u.diff()).round(4); paid = paid.where(paid.abs() > 0.00051, 0).fillna(0)
    return u, a, paid[paid != 0], ((u + paid) / u.shift()).fillna(1).cumprod()


def fetched(name):
    """An answer kept by fetch_extra.py and the day it was fetched; (None, None) if there is none."""
    global DAYS
    if "DAYS" not in globals(): f = EXTRA / "requests.jsonl"; DAYS = {x["name"]: x["at"][:10] for x in map(json.loads, f.read_text().splitlines()) if x["kind"] == "ok"} if f.exists() else {}
    f = EXTRA / "raw" / name; return (f.read_bytes(), DAYS[name]) if f.exists() and name in DAYS else (None, None)


def business(code):
    """What a company says it does, today's wording; None if not on file."""
    b, day = fetched(f"company/{code}.json"); x = json.loads(b)["records"] if b else []
    return {"原文": x[0]["F015V"].strip(), "取得日期": day} if x and x[0]["ASECCODE"] == code and (x[0].get("F015V") or "").strip() else None


def fund_page(c):
    """Purchase fee and scope of investment from Tonghuashun's page: (steps, scope, day fetched)."""
    b, day = fetched(f"fund/{c}.html")
    if not b: return None, None, None
    return *R.fund_page(b.decode("utf-8", "replace")), day


def trade_lists(c, d, text_):
    """The twenty largest purchases and sales of a half-year or year from the fund's own report, Hong Kong shares included; LACK without the report."""
    x = R.trades(text_) if text_ else None
    return [[{"代码": q, "名称": n, "金额_元": v, "占期初净值": w} for q, n, v, w in sorted(l, key=lambda r: -r[2])[:20]] for l in x] if x else [LACK, LACK]


def published(c):
    """(year, kind) -> date, from Sina's notice list; Tonghuashun's list is the check."""
    out = {}
    for r in sorted(rows(saved(f"sina/{c}/notices.json")), key=lambda r: r["fbsj"]):
        if k := parse_report_title(r["title"]): out.setdefault(k, r["fbsj"][:10])
    return out


def other_fund(name, last):
    """Total return of another fund by its name, from the values fetched for the peer comparison; None when it is not there."""
    global CODE_OF
    if "CODE_OF" not in globals():
        U = pd.read_csv(P.HOME / "universe.csv", dtype=str) if (P.HOME / "universe.csv").exists() else pd.DataFrame({"代码": [], "名称": []}); L = [pd.read_csv(f, dtype=str) for f in sorted((S.ROOT / "data/equity/lists").glob("*/names.csv"))[-1:]]; CODE_OF = {}      # a name can belong to a code without values, so only codes with values count
        for x in (*L, U):
            for c, n in zip(x.代码, x.名称.fillna("")):
                if (P.HOME / "nav" / f"{c}.json").exists(): CODE_OF[P.bare(n)] = c
    c = CODE_OF.get(P.bare(name)); return P.growth(P.HOME / "nav" / f"{c}.json", last) if c else None


def holders(c, d, first):
    x = body(c, "CYRJG" if first else f"CYRJG_{d}"); g = lambda k: (lambda m: m and number(m[1]))(re.search(re.escape(k) + r" ([\d,.]+|-)", x)); return {"报告期": d, **{a: g(b) for a, b in (("机构%", "机构投资者持有占总份额比(%)"), ("个人%", "个人投资者持有占总份额比(%)"), ("员工%", "基金公司员工持有比例(%)"), ("管理人%", "基金管理人持有比例(%)"), ("户数", "基金份额持有人户数(户)"))}} if x else LACK


def close(c):
    """Closing prices as traded."""
    global js
    k = saved(f"stock/{c}/kline.js")
    if not k: return None
    if "js" not in globals():
        import py_mini_racer; from akshare.stock.cons import hk_js_decode; js = py_mini_racer.MiniRacer(); js.eval(hk_js_decode)
    d = pd.DataFrame(js.call("d", text(k).split("=")[1].split(";")[0].replace('"', ""))); p = pd.Series(d.close.astype(float).values, pd.to_datetime(d.date).dt.strftime("%Y-%m-%d")); return p[~p.index.duplicated()].sort_index()


def price(c):
    """Close times Sina's dividend factor."""
    p, h = close(c), saved(f"stock/{c}/hfq.js")
    if p is None or not h: return None
    f = pd.DataFrame(ast.literal_eval(text(h).split("=")[1].split("\n")[0])["data"]).iloc[:, :2]; f = pd.Series(f.iloc[:, 1].astype(float).values, f.iloc[:, 0].astype(str)).sort_index(); f = f.reindex(sorted(set(f.index) | set(p.index))).ffill().reindex(p.index); return (p * f).dropna()


KEEP = ["营业总收入", "归母净利润", "扣非净利润", "经营现金流量净额", "营业总收入增长率", "归属母公司净利润增长率", "净资产收益率(ROE)", "毛利率", "资产负债率", "商誉", "经营活动净现金/归属母公司的净利润"]
def disclosed():
    out = {}
    for d in ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"):
        b = saved(f"stock/disclosed_{d}.json")
        for x in (json.loads(b)["prbookinfos"] if b else []): out[(x["seccode"], d.replace("-", ""))] = str(x.get("f006d_0102") or "")[:10].replace("-", "")
    return out


def brief(code, last):
    """Size, growth and valuation of one company on the last day; None where there is nothing on file."""
    out = dict.fromkeys(("市值", "市盈率", "市净率", "营收增长", "利润增长")); b = saved(f"stock/{code}/figures.json") if is_a(code) else b""
    if b:
        rep = {p: {x["item_title"]: x["item_value"] for x in reversed(v["data"])} for p, v in json.loads(b)["result"]["data"]["report_list"].items() if str(v["publish_date"]) <= last.replace("-", "")}
        of = lambda v, k: float(v[k]) if v.get(k) not in (None, "", "--") else None; rows_ = [rep[p] for p in sorted(rep, reverse=True)]
        if rows_: out["营收增长"], out["利润增长"] = of(rows_[0], "营业总收入增长率"), of(rows_[0], "归属母公司净利润增长率")
        n = shares([(of(v, "归母净利润"), of(v, "摊薄每股收益_最新股数")) for v in rows_]); p = close(code)
        if n and p is not None and len(p := p[p.index <= last]): out["市值"] = n * p.iloc[-1] / 1e8
    for name, k in (("市盈率", "PE"), ("市净率", "PB")):
        v = ratio(code, k, last) if is_a(code) else None
        if v is not None and len(v): out[name] = float(v.value.iloc[-1])
    return out


def ratio(code, k, last):
    b = saved(f"stock/{code}/{k}.json")
    if not b: return None
    v = pd.DataFrame(json.loads(b.decode("gb18030", "replace"))["Result"][0]["DisplayData"]["resultData"]["tplData"]["result"]["chartInfo"][0]["body"]).iloc[:, :2]; v.columns = ["date", "value"]; v.value = pd.to_numeric(v.value, errors="coerce"); return v[v.date.astype(str) <= last].dropna()


def firm(code, name, w, last, dates, check):
    f = {"代码": code, "名称": name, "占净值%": w}
    if not is_a(code): return {**f, "财务": LACK, "PE": LACK, "PB": LACK, "股价_后复权": LACK, "原因": "不是 A 股代码"}
    b = saved(f"stock/{code}/figures.json"); f["财务"] = LACK
    if b:
        rep = {p: v for p, v in json.loads(b)["result"]["data"]["report_list"].items() if str(v["publish_date"]) <= last.replace("-", "")}; per = sorted(rep, reverse=True); pick = [x for x in per[:1] + [f"{y}1231" for y in range(2025, 2021, -1)] if x in rep]; f["财务"] = []
        for p in dict.fromkeys(pick): v = {x["item_title"]: x["item_value"] for x in reversed(rep[p]["data"])}; f["财务"].append({"报告期": p, "公布日期": str(rep[p]["publish_date"]), **{k: r2(v[k]) if v.get(k) not in (None, "", "--") else LACK for k in KEEP}})
        num = lambda v, k: r2(v[k]) if v.get(k) not in (None, "", "--") else LACK; f["近几期累计同比增长%"] = [{"报告期": p, "营业总收入": num(v, "营业总收入增长率"), "归母净利润": num(v, "归属母公司净利润增长率")} for p in per[:6] for v in [{x["item_title"]: x["item_value"] for x in reversed(rep[p]["data"])}]]
        check += [(code, p, str(rep[p]["publish_date"]), dates[(code, p)]) for p in rep if dates.get((code, p))]
    for k in ("PE", "PB"):
        v = ratio(code, k, last); f[k] = LACK
        if v is not None and len(v): x = v.value.iloc[-1]; good = v.value[v.value > 0]; f[k] = {"数值": r2(x), "日期": str(v.date.iloc[-1]), "在自己近5年正值里的分位%": r2((good <= x).mean() * 100) if x > 0 else "为负，不适用"}
    if does := business(code): f["主营业务"] = does
    value = brief(code, last)["市值"]; f["市值_亿元_估算"], f["大小"] = (round(value, -1 if value >= 100 else 0), size_class(value)) if value else (LACK, LACK)
    p = price(code); f["股价_后复权"] = LACK
    if p is not None and len(p): f["股价_后复权"] = {"近1年%": span(p, "2025-12-22", last), "近3年%": span(p, "2023-12-22", last), "最后交易日": p.index[-1]}
    return f


def build(fund, dates, checks):
    c, gone = fund["code"], fund["gone"] == "True"; out = OUT / c; out.mkdir(parents=True, exist_ok=True); done = {}
    def write(n, title, **b): (out / f"{n}_{title}.json").write_text(json.dumps({"资料": title, "截止日": last, **b}, ensure_ascii=False, indent=1, default=str)); done[title] = b
    u, a, paid, total = nav(c); last = min(ASOF, u.index[-1]); pub = published(c); when = lambda d, k: pub.get((int(d[:4]), k), LACK); rep = {}
    page = halves(c)[0]; Q = [d for d in quarters(c) if when(d, KIND[d[5:]][0]) <= last]; H = [d for d in halves(c) if when(d, KIND[d[5:]][1]) <= last]      # only what was public on the last day; `page` is the half-year that Sina's undated pages show
    for d in Q:
        for k in KIND[d[5:]]:
            f = T / c / f"{d[:4]}{k}.txt"
            if f.exists() and when(d, k) <= last: rep[(d, k)] = R.read(f.read_text()); rep[(d, k)]["和基准比"] = benchmark_returns(R.clean(f.read_text()))
    ab = about(saved(f"sina/{c}/JJGK.html")); q = Q[0]; ck = dict(code=c, industry_wrong_date=[], industry_diff=[], top_diff=[], ret=[], dates=[], split=[]); checks.append(ck)
    seen = {}
    for x in rows(saved(f"ths/{c}/reports.json")):
        if k := parse_report_title(x["title"]): seen[k] = min(seen.get(k, "9"), x["pubtime"][:10])
    ck["dates"] = [(f"{y}{k}", pub.get((y, k)), v) for (y, k), v in seen.items() if (y, k) in pub and pub[(y, k)] != v]; ck["dates_same"] = sum(pub.get(k) == v for k, v in seen.items())

    # 1
    bench = []
    for (d, k), r in sorted(rep.items()):
        if r["业绩比较基准"] and (not bench or bench[-1]["基准"] != r["业绩比较基准"].rstrip("。")): bench.append({"首见于报告": f"{d[:4]}{k}", "公布日期": when(d, k), "基准": r["业绩比较基准"].rstrip("。")})
    notes = [{"公布日期": r["fbsj"][:10], "标题": r["title"]} for r in rows(saved(f"sina/{c}/notices.json")) if "业绩比较基准" in r["title"] and r["fbsj"][:10] <= last]
    steps, scope, taken = fund_page(c)
    write(1, "基金档案", 名称=ab["基金简称"], 全称=ab["基金全称"], 代码=c, 基金类型=fund["type"], 新浪二级分类=ab.get("二级分类"), 成立日期=ab["成立日期"], 最后净值日=u.index[-1], 管理人=ab["基金管理人"], 投资目标=ab.get("投资目标"), 投资范围=scope or ab.get("投资范围"), 业绩比较基准=bench or LACK, 新浪现在的基准=ab.get("基金比较基准"), 基准变更公告=notes, 分红=[{"日期": d, "每份": v} for d, v in paid.items() if d >= "2020"] or "2020 年以来没有", 费率=body(c, "JJFL") or LACK, **({"投资范围取自": f"同花顺基金页面，{taken} 取得"} if scope else {}), **({"另一来源的申购费": {"档位": steps, "来源": "同花顺基金页面", "取得日期": taken}} if steps else {}), 公布日期="费率是取得当日的快照", 来源=f"新浪基金页面，{DAY}；基金报告原文（同花顺）")
    # 2
    who = {}
    for m in re.findall(r"mInfo\.php\?mid=(\d+)", text(saved(f"sina/{c}/JJGK.html"))):
        x = plain(text(saved(f"sina/{c}/manager_{m}.html"))).replace("&nbsp;", " ")
        if "简历" in x: n = re.search(r"基金经理 (\S+) 年龄", x); who[n[1] if n else m] = dict(简历=re.sub(r"\s*…… 详细&gt;&gt;\s*", "", x[x.index("简历 ") + 3:x.index("历史业绩")]).strip(), 任职记录=[dict(基金=p, 公司=o, 新浪分类=t_, 起=s0.replace("/", "-"), 止=e, 任期回报=g) for p, o, t_, s0, e, g in re.findall(r"(?<=\s)(\S+) (\S+基金|\S+) (\S+型) (20\d\d/\d\d/\d\d) *- *(至今|20\d\d/\d\d/\d\d) (-?[\d.]+%|--)", x[x.index("历史业绩"):])])
    for w in who.values(): w["任职记录"] = terms(w["任职记录"], last, lambda n: total if P.bare(n) == P.bare(ab["基金简称"]) else other_fund(n, last))
    for w in who.values():
        for r in w["任职记录"]: r["同期中证偏股型基金指数%"] = (span(IX[COMPARE[1]], r["起"], r.get("算到") or r["止"]) if r["止"] != "至今" or "算到" in r else None) or LACK
        w["管过的其他基金_合计"] = tally(w["任职记录"], ab["基金简称"], P.bare)
    own = {f"{d[:4]}{k}": rep[(d, k)]["基金经理持有本基金_万份区间"] for d, k in rep if k in ("H1", "FY")}
    bios = []
    for (d, k), r in sorted(rep.items()):
        if r["经理简介"]: bios.append({"报告": f"{d[:4]}{k}", "公布日期": when(d, k), "原文": r["经理简介"]})
    serving = [(n or sole_name(bios[-1]["原文"]), d, y) for n, d, y in in_office(bios[-1]["原文"], list(who))] if bios else []; changes = [{"公布日期": r["fbsj"][:10], "标题": r["title"]} for r in rows(saved(f"sina/{c}/notices.json")) if r["fbsj"][:10] <= last and re.search("基金经理", r["title"]) and re.search("变更|增聘|离任|解聘|调整|增加", r["title"])]
    gone = predecessors([(b["报告"], b["原文"]) for b in bios], last)
    write(2, "基金经理", 现任=who or LACK, 最近一份报告里的简介=bios[-1] if bios else LACK, 最早一份报告里的简介=bios[0] if bios else LACK, 任期回报说明=f"已结束的任期是新浪的数字；至今的由程序用净值算到 {last}，电脑里没有净值的写缺", 变更公告=changes, 基金经理持有本基金_万份区间=own or LACK, 离任经理=gone or "手上的报告里没有人离任", 现任经理和别人共同管理的时间=(side_by_side([(n, d) for n, d, _ in serving if n], gone, last, first_day(bios[0]["报告"]), {x["公布日期"] for x in changes}) if bios else {}) or LACK, 离任经理说明=f"取自手上 {bios[0]['报告']} 以来报告里的经理表，更早离任的人不在里面" if bios else LACK, 合计说明="同一只基金的不同份额只算一次，不含本基金；同期指数是价格指数，债券基金和行业基金不适合和它比", 来源=f"新浪，{DAY}；基金报告原文")
    # 3
    per = {"近1年": "2025-12-22", "近3年": "2023-12-22", "近5年": "2021-12-22"} if not gone else {f"近{n}年": str((pd.Timestamp(last) - pd.DateOffset(years=n) + pd.Timedelta(days=1)).date()) for n in (1, 3, 5)}
    buy = max(list(per.values())[-1], total.index[0]); same = {k: v[v.index <= last] for k, v in common_days({"基金": total, **{k: IX[k] for k in COMPARE}}).items()}      # same purchase days for the fund and the indices
    shown = next((k for k in sorted(rep, reverse=True) if rep[k]["和基准比"]), None); own_goal = {"报告": f"{shown[0][:4]}{shown[1]}", "公布日期": when(*shown), "收益率": {n: {"基金": a_, "合同基准": b_} for n, (a_, b_) in rep[shown]["和基准比"].items()}, "截止日": shown[0], "说明": f"取自报告原文，只算到 {shown[0]}；第 3 块其他收益算到 {last}，两者相差这段时间的涨跌；是主份额的数字"} if shown else LACK
    tenure = [{"经理": n or LACK, "上任日期": d, "收益率%": {"基金": span(total, d, last), **{k: span(IX[k], d, last) for k in COMPARE}}, "风险": {"基金": risk(total, d), **{k: risk(IX[k][IX[k].index <= last], d) for k in COMPARE}}} for n, d, _ in serving if total.index[0] <= d]
    year = lambda s, y: span(s, f"{y}-01-01", min(f"{y}-12-31", last)) if f"{y}-01-01" <= last else None
    write(3, "业绩和风险", 按年收益率={str(y): {"基金": year(total, y), **{k: year(v, y) for k, v in IX.items()}} for y in range(2020, 2027)}, 区间收益率={n: {"基金": span(total, d, last), **{k: span(v, d, last) for k, v in IX.items()}} for n, d in per.items()}, 风险={n: risk(total, d) if total.index[0] <= d else None for n, d in per.items()}, 指数风险={k: {n: risk(IX[k][IX[k].index <= last], d) for n, d in per.items()} for k in COMPARE}, 现任经理任期内=tenure or LACK, 和合同基准比=own_goal, 持有满一定时间的结果={n: {k: after_holding(v, buy, y) for k, v in same.items()} for n, y in (("持有一年", 1), ("持有三年", 3))}, 持有结果说明="假设在这段时间里，基金和指数都有数值的每一天各买一次，持有满期后看盈亏；相邻的买入日结果很相近，不是独立的样本；说的是过去，不是以后亏钱的概率；可能跨越不同的经理；没有扣申购费和赎回费", 说明=f"收益按分红再投资计算；指数为价格指数，不含分红；数字到 {last}", 来源=f"新浪净值，{DAY}；中证、国证指数", 公布日期="净值按净值日，假定次日可用")
    for (d, k), r in rep.items():
        for n, m in (("过去三个月", 3), ("过去一年", 12), ("过去三年", 36), ("过去五年", 60)):
            start = str((pd.Timestamp(d) - pd.DateOffset(months=m) + pd.offsets.MonthEnd(0)).date())
            if n in r["披露收益率"] and total.index[0] <= start: x, y = total[total.index <= d], total[total.index <= start]; ck["ret"].append((f"{d[:4]}{k}", n, r["披露收益率"][n], r2((x.iloc[-1] / y.iloc[-1] - 1) * 100)))
    # 4
    whole = {pd.Timestamp(d).strftime("%Y-%m-%d"): number(z) for d, z in re.findall(r"(20\d\d/\d+/\d+) (?:[\d,]+|-) (?:[\d,]+|-) (?:[\d,]+|-) ([\d,]+|-) (?:\d+%|-)", body(c, "ZCPZ"))}
    top = {}
    for d in Q:
        k = KIND[d[5:]][0]; s = {x["symbol"]: x for x in rows(saved(f"sina/{c}/top10_{d}.json"))}; p = rep.get((d, k), {}).get("前十大") or []
        lone = [x for x in s if x not in {y[0] for y in p}]; new = {y[0]: m[0] for y in p if y[0] not in s and len(m := [x for x in lone if float(s[x]["jzb"]) == y[4] and float(s[x]["ccgs"]) == y[2]]) == 1}      # the Beijing exchange renumbered its shares in 2025: same weight and same number of shares, so the code used today
        if new: ck.setdefault("renumbered", {}).update(new)
        p = [(new.get(y[0], y[0]), *y[1:]) for y in p]; a_, b_ = {x: float(v["jzb"]) for x, v in s.items()}, {x[0]: x[4] for x in p}
        hk = {x for x in b_ if not is_a(x)} - set(a_); ck.setdefault("hk_left_out", {}).update({d: r2(sum(b_[x] for x in hk))} if hk else {}); b_ = {x: w for x, w in b_.items() if x not in hk}
        if a_ and b_ and a_ != b_: ck["top_diff"].append((d, {x: (a_.get(x), b_.get(x)) for x in set(a_) | set(b_) if a_.get(x) != b_.get(x)}))
        ck["top_same"] = ck.get("top_same", 0) + bool(a_ and a_ == b_); names = {x: v["name"] for x, v in s.items()}
        top[d] = [dict(代码=x, 名称=names.get(x, m), 占净值=w, 股数=n, 市值_元=v) for x, m, n, v, w in p] or [dict(代码=x, 名称=v["name"], 占净值=float(v["jzb"]), 股数=float(v["ccgs"]), 市值_元=float(v["ccsz"])) for x, v in s.items()]
        I = saved(f"sina/{c}/industry_{d}.json"); j = json.loads(text(I))["result"]["data"] if I else {}; r = rep.get((d, k), {}).get("行业") or {}
        if j and j.get("date") != d: ck["industry_wrong_date"].append((d, j.get("date")))
        elif j and r: x = sorted(float(y["zjzb"]) for y in j["data"] if y["code"] != "ZZZ" and float(y["zjzb"]) > 0); ck["industry_diff"] += [(d, x, sorted(r.values()))] if x != sorted(r.values()) else []; ck["industry_same"] = ck.get("industry_same", 0) + (x == sorted(r.values()))
    stable = [{"季度末": d, "公布日期": when(d, KIND[d[5:]][0]), "前十大占净值%": r2(sum(x["占净值"] for x in top[d])), **({"与上季重合只数": len({x["代码"] for x in top[d]} & {x["代码"] for x in top[p]}), "与上季重合权重%": r2(sum(min(x["占净值"], y["占净值"]) for x in top[d] for y in top[p] if x["代码"] == y["代码"]))} if p else {})} for p, d in zip([None] + Q[::-1], Q[::-1])]
    def whole_list(d):
        z = rows(saved(f"sina/{c}/full_{d}.json")); y = rep.get((d, KIND[d[5:]][1]), {}).get("股票") or []
        return [dict(代码=x, 名称=n, 占净值=w, 股数=q_, 行业=industry(x, d)) for x, n, q_, v, w in y] if len(y) >= len(z) else [dict(代码=x["symbol"], 名称=x["name"], 占净值=float(x["jzb"]), 股数=float(x["ccgs"]), 行业=industry(x["symbol"], d)) for x in z]
    h = H[0]; fk = KIND[h[5:]][1]; lists = {d: whole_list(d) for d in H}; full = lists[h]; F = pd.DataFrame(full)
    by = lambda x: pd.DataFrame(x).groupby("行业").占净值.sum().round(2).sort_values(ascending=False).to_dict() if x else LACK
    periods = [{"季度末": d, "公布日期": when(d, KIND[d[5:]][1]), "只数": len(lists[d]), "合计占净值%": r2(sum(x["占净值"] for x in lists[d])), "前五大行业占净值%": dict(list(by(lists[d]).items())[:5]) if lists[d] else LACK, **({"和上一期相同的公司占净值%": r2(sum(x["占净值"] for x in lists[d] if x["代码"] in {y["代码"] for y in lists[p]}))} if p and lists[p] else {})} for d, p in zip(H, H[1:] + [None])]
    common = {**style([{**x, **brief(x["代码"], last)} for x in full]), "说明": f"持仓取自 {h}，公司数据取自 {last} 以前最近一次公布；中位数按占净值加权；只算电脑里有资料的公司，其余没有计入；市值是估算，只用来分大中小"}
    ck["full"] = {}
    for d in H: z, y = rows(saved(f"sina/{c}/full_{d}.json")), rep.get((d, KIND[d[5:]][1]), {}).get("股票") or []; m = {ck.get("renumbered", {}).get(x[0], x[0]): x[4] for x in y}; ck["full"][d] = dict(sina=len(z), report=len(y), sina_sum=r2(sum(float(x["jzb"]) for x in z)), report_sum=r2(sum(x[4] for x in y)), share=dict(share(c, lambda s, n, *a: saved(n))).get(d), hk=r2(sum(x[4] for x in y if not is_a(x[0]))), different=[(x["symbol"], float(x["jzb"]), m.get(x["symbol"])) for x in z if m.get(x["symbol"]) != float(x["jzb"])][:6])
    said = {d: f.read_text() for d in H if (f := T / c / f"{d[:4]}{KIND[d[5:]][1]}.txt").exists()}; traded = {d: trade_lists(c, d, R.clean(said[d]) if d in said else None) for d in H}
    for d in H:      # every trade Sina gives must be in the report, to the six digits Sina keeps
        z = [(x["symbol"], float(x["bdje"])) for w in ("bought", "sold") for x in rows(saved(f"sina/{c}/{w}_{d}.json"))] if d != page else [(q, number(v)) for q, v in re.findall(r"(\d{6}) .{1,12}? ([\d,]+) [\d.]+(?= )", body(c, "CCBH"))]; full_ = [(q, v) for l in (R.trades(R.clean(said[d])) or () if d in said else ()) for q, _, v, _ in l]; ren = ck.get("renumbered", {})
        ck.setdefault("trades_in_report", {})[d] = (sum(any(ren.get(q, q) == ren.get(s, s) and abs(v - a_) <= 1e-5 * v + 1 for s, a_ in full_) for q, v in z), len(z))
    flow = []
    for (d, k), r in rep.items():
        if k not in ("H1", "FY") or not r["买入股票总额"]: continue
        ends = [f"{int(d[:4]) - 1}-12-31", f"{d[:4]}-03-31", f"{d[:4]}-06-30"] + ([f"{d[:4]}-09-30", f"{d[:4]}-12-31"] if k == "FY" else []); z = [whole[e] for e in ends if whole.get(e)]; avg = sum(z) / len(z) if len(z) == len(ends) else None
        flow.append({"报告": f"{d[:4]}{k}", "公布日期": when(d, k), "期间": "全年" if k == "FY" else "上半年", "买入股票总额": r["买入股票总额"], "卖出股票总额": r["卖出股票总额"], "平均净资产_估算": round(avg) if avg else LACK, "换手率_单边%": r2((r["买入股票总额"] + r["卖出股票总额"]) / 2 / avg * 100) if avg else LACK})
    write(4, "持仓", 每季前十大=[{"季度末": d, "公布日期": when(d, KIND[d[5:]][0]), "股票": [{**x, "行业": industry(x["代码"], d)} for x in top[d]]} for d in Q], 最近一次完整持仓={"季度末": h, "公布日期": when(h, fk), "只数": len(full), "合计占净值%": r2(F.占净值.sum()) if len(F) else None, "行业占净值%": by(full), "股票": full}, 完整持仓的公司特征=common, 近几期完整持仓=periods, 持仓稳定程度=stable, 股票仓位={d: p for d, p in share(c, lambda s, n, *a: saved(n))[:8]}, 港股按全球行业分类占净值={d: rep.get((d, KIND[d[5:]][0]), {}).get("港股行业") or "没有港股" for d in Q}, 报告口径行业占净值={d: rep.get((d, KIND[d[5:]][0]), {}).get("行业") or LACK for d in Q}, 买入前二十={d: v[0] for d, v in traded.items()}, 卖出前二十={d: v[1] for d, v in traded.items()}, 买卖总额和换手率=flow or LACK, 换手率算法="（买入＋卖出）÷2÷平均净资产；没有年化；平均净资产取期初和各季末全基金净资产的平均，是估算", 来源=f"基金报告原文；新浪，{DAY}；申万行业分类历史")
    # 5
    pairs = []; firms = [firm(x["代码"], x["名称"], x["占净值"], last, dates, pairs) for x in top[q]]; ck["company_dates"] = (sum(p[2] == p[3] for p in pairs), len(pairs), [p for p in pairs if p[2] != p[3]][:5])
    write(5, "持有的公司", 范围=f"{q} 前十大持仓", 公司=firms, 单位="金额为元，比率为%；财务为当年累计数", 注意="财务数字是来源现在的数值，公布后可能修订过", 来源=f"财务和股价：新浪；估值：百度；{DAY}")
    # 6
    words = [{"报告": f"{d[:4]}{k}", "公布日期": when(d, k), "运作分析": r["运作分析"] or LACK, "展望": r["展望"] or ("季报没有这一节" if k[0] == "Q" else LACK)} for (d, k), r in sorted(rep.items(), key=lambda x: (x[0][0], x[0][1] in ("H1", "FY")), reverse=True)]; ck["words"] = [(w["报告"], len(w["运作分析"]), len(w["展望"])) for w in words]
    write(6, "经理原话", 说明="以下是基金报告里的原文，是经理自己的说法，不是事实核实", 内容=words or LACK, 来源="基金报告原文（PDF 取自同花顺）")
    # 7
    sg = re.findall(r"(20\d\d/\d+/\d+) ([\d,]+|-) ([\d,]+|-) ([\d,]+|-) ([\d,]+|-) (-?[\d,]+|-) (-?[\d.]+%|-)", body(c, "SGSH")); size = {}
    for d, b0, e0, i0, o0, *_ in sg:
        d = pd.Timestamp(d).strftime("%Y-%m-%d"); n = number(e0)
        if d >= "2020" and n and (d not in size or (number(i0) or 0) < size[d]["申购_份"]): v = u[u.index <= d]; size[d] = {"期末份额_份": n, "申购_份": number(i0) or 0, "赎回_份": number(o0) or 0, "净资产_元_份额乘净值": round(n * v.iloc[-1]) if len(v) else LACK}
    write(7, "规模和持有人", 本份额每季规模=size or LACK, 全基金净资产_元={d: v for d, v in whole.items() if d >= "2020"} or LACK, 持有人结构=[holders(c, d, d == page) for d in H], 说明="同一期末有季度、半年和全年几行时，用申购额最小的一行（季度）；公布日期用对应报告的公告日", 来源=f"新浪，{DAY}")
    # 8
    main = []
    for name, w in [x for x in (done["持仓"]["最近一次完整持仓"]["行业占净值%"].items() if len(F) else []) if x[0] in SECTOR][:3]:
        iv = pd.DataFrame([dict(date=d, **json.loads(p)) for d, p in con.execute("select report_date,payload from records where dataset='industry_value' and fund=? and report_date between ? and ? order by 1", (SECTOR[name], NEW_CLASSES, last))]); s_ = index(SECTOR[name]); val = {"行业": name, "占净值%": w, "区间收益率%": {n: span(s_, d, last) for n, d in per.items()} if len(s_) else LACK, "估值": LACK}
        if len(iv): val["估值"] = {"日期": iv.date.iloc[-1], "市盈率": iv.pe.iloc[-1], "市净率": iv.pb.iloc[-1], "市盈率分位%": r2((iv.pe <= iv.pe.iloc[-1]).mean() * 100), "市净率分位%": r2((iv.pb <= iv.pb.iloc[-1]).mean() * 100), "月末个数": len(iv), "从": iv.date.iloc[0]}
        main.append(val)
    write(8, "同类和大盘背景", 指数区间收益率={k: {n: span(v, d, last) for n, d in per.items()} for k, v in IX.items()}, A股前三大行业=main or LACK, 同类比较=(peers := P.for_packet(c, last)) or LACK, 来源="中证、国证、申万" + ("；同类由程序按新浪净值计算" if peers else ""))
    # 9
    good = lambda k: [f for f in firms if isinstance(f[k], dict) and f[k]["数值"] and f[k]["数值"] > 0]; mean = lambda k: {"数值": r2(sum(f["占净值%"] for f in good(k)) / sum(f["占净值%"] / f[k]["数值"] for f in good(k))) if good(k) else LACK, "覆盖占净值%": r2(sum(f["占净值%"] for f in good(k))), "未计入": [f["名称"] for f in firms if f not in good(k)]}
    Z = pd.DataFrame({"fund": total, **{k: IX[k] for k in ("沪深300", "国证成长", "国证价值")}}).dropna(); W = Z[Z.index >= per[list(per)[1]]].pct_change().dropna(); X = np.c_[np.ones(len(W)), W.iloc[:, 1:]]; b = np.linalg.lstsq(X, W.fund, rcond=None)[0]
    write(9, "程序估算", 提示="以下都是程序估算，不是披露的数字", 前十大加权市盈率=mean("PE"), 前十大加权市净率=mean("PB"), 日收益回归={"区间": list(per)[1], "系数": dict(zip(W.columns[1:], map(r2, b[1:]))), "解释比例%": r2(100 * (1 - ((W.fund - X @ b) ** 2).sum() / ((W.fund - W.fund.mean()) ** 2).sum())), "天数": len(W), "注意": "剩余部分不等于经理能力；指数不含分红"}, 平均每季与上季重合只数=r2(np.mean([x["与上季重合只数"] for x in stable[1:]])), 选股和择时拆分=LACK, 来源="由第 3、4、5、8 块计算")
    ck["chars"] = {p.stem: len(p.read_text()) for p in sorted(out.glob("*.json"))}; return done


if __name__ == "__main__":
    checks, dates = [], disclosed(); lack = {}
    for f in FUNDS if len(sys.argv) < 2 else [x for x in FUNDS if x["code"] in sys.argv[1:]]:
        try: d = build(f, dates, checks)
        except Exception as e: import traceback; print("FAILED", f["code"], traceback.format_exc()[-700:]); continue
        lack[f["code"]] = {t: [k for k, v in b.items() if v == LACK or v == []] for t, b in d.items()}
    (S.HOME / "checks_v5.json").write_text(json.dumps(dict(checks=checks, lack=lack), ensure_ascii=False, indent=1, default=str)); print("built", len(checks))
