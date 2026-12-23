"""Data for about 100 active equity funds and the stocks they held. Downloads only; load.py turns data/equity/tables into data/equity_pit.sqlite.

Sample: rating list of 2025-12-31 (data/universe/fund_universe.csv), including funds that cannot be found today. One share class per fund. Names of index, enhanced-index and overseas funds are left out.
  Shuffled per type with SEED, then taken in that order until the quota is full: 股票型 25, 偏股混合 60, 灵活配置 15. Never chosen by return or size.
  The three types take turns, one fund each, so that a run cut short has all three. Each type keeps its own shuffled order, so the turns do not change which funds are chosen.
  A fund counts if its first NAV is on or before 2022-12-31. 灵活配置, and vanished funds whose type is only known from the name, also need an average stock share of 60% over the last 8 quarters.
Resumable: every raw answer is kept, so a restart asks nothing twice. An empty answer is put on data/equity/recheck.json and asked again after 30 minutes; only two empties mean 'none'.
Stops for good at the first refusal, dropped connection or check page from Eastmoney; net.py holds that rule and the one for timeouts. Steps run in this order: funds, recheck, pdf, prices, value, finance.
"""
import io, json, random, re, sys, time, traceback
import datetime as dt
import warnings; warnings.filterwarnings("ignore")
import net, akshare as ak, pandas as pd
from net import ROOT, requests
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import parse_report_title
OUT = ROOT / "data/equity"; T = OUT / "tables"; PDF = OUT / "pdf"; T.mkdir(exist_ok=True); PDF.mkdir(exist_ok=True)
SEED, QUOTA = 20261222, {"股票型": 25, "偏股混合": 60, "灵活配置": 15}; KIND = {"股票型": "股票型", "混合型-偏股": "偏股混合", "混合型-灵活": "灵活配置"}
SKIP = re.compile(r"指数|增强|ETF|QDII|全球|海外|美国|美元|纳斯达克|标普|亚洲|亚太|债|货币|FOF|养老"); RECHECK = OUT / "recheck.json"; UA = {"User-Agent": "Mozilla/5.0"}
say = lambda *a: print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)
load = lambda f, d: json.loads(f.read_text()) if f.exists() else d
state = load(RECHECK, {})       # name -> [first empty at, verdict]


def table(name, f, **kw):
    """Fetch once and keep as CSV. None while the answer is empty or unreadable; the reason is kept."""
    p = T / f"{name}.csv"
    if p.exists(): return pd.read_csv(p, dtype=str)
    if name in state and (state[name][1] == "none" or time.time() - state[name][0] < 1800): return None
    net.recent.clear(); why = "empty"
    try: d = f(**kw)
    except Exception as e: d, why = None, f"{type(e).__name__}: {str(e)[:100]}"
    if d is None or not len(d):
        net.forget(); state[name] = [state.get(name, [time.time()])[0], "none" if name in state else "recheck", why]; RECHECK.write_text(json.dumps(state, ensure_ascii=False, indent=0)); return None
    if name in state: state[name] = [state[name][0], "found on recheck", why]; RECHECK.write_text(json.dumps(state, ensure_ascii=False, indent=0))
    d.to_csv(p, index=False); return pd.read_csv(p, dtype=str)


def page(kind, c): return requests.get(f"https://fundf10.eastmoney.com/{kind}_{c}.html", headers=UA).content.decode("utf-8", "replace")
def tables(html, *need): return [t for t in pd.read_html(io.StringIO(html), converters={"基金代码": str}) if all(any(n in str(x) for x in t.columns) for n in need)]
def allocation(c): return tables(page("zcpz", c), "报告期", "股票占净比")[0]
def archive(c, kind, **kw):
    r = requests.get("https://fundf10.eastmoney.com/FundArchivesDatas.aspx", params=dict(type=kind, code=c, **kw), headers=UA | {"Referer": f"https://fundf10.eastmoney.com/{kind}_{c}.html"})
    return pd.read_html(io.StringIO(r.content.decode("utf-8", "replace")))[0]
def terms(c):
    html = page("jjjl", c); rows = re.search(r"基金经理变动一览.*?<tbody>(.*?)</tbody>", html, re.S)[1]
    return pd.DataFrame([dict(start=x[0], end=x[1], names=" ".join(re.findall(r">([^<>]+)</a>", x[2])), ids=" ".join(re.findall(r"manager/(\d+)", x[2]))) for x in (re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr>(.*?)</tr>", rows, re.S)) if len(x) > 2])
def career(c):
    out = []
    for name, body in re.findall(r"<label><a[^>]*>([^<]+)</a>历任基金一览</label></div>(<table.*?</table>)", page("jjjl", c), re.S): out.append(tables(body, "起始时间")[0].iloc[:, :5].assign(manager=name))
    return pd.concat(out) if out else None
def notices(c):
    out, n = [], 1
    while True:
        r = requests.get("https://api.fund.eastmoney.com/f10/JJGG", params=dict(fundcode=c, pageIndex=n, pageSize=100, type=0), headers=UA | {"Referer": "https://fundf10.eastmoney.com/"}).json(); out += r["Data"] or []
        if not r["Data"] or len(out) >= r["TotalCount"] or n > 30: break
        n += 1
    if len(out) < r["TotalCount"]: raise ValueError(f"{len(out)} of {r['TotalCount']} notices")
    return pd.DataFrame(out)[["PUBLISHDATEDesc", "NEWCATEGORY", "TITLE", "ID"]].drop_duplicates("ID")


def ordered():
    u = pd.read_csv(ROOT / "data/universe/fund_universe.csv", dtype=str); u = u[(u.last_seen == "2025-12-31") & ~u.last_seen_name.str.contains(SKIP)].copy(); gone = u.missing_now == "True"
    byname = lambda n: "股票型" if "股票" in n else "灵活配置" if "灵活" in n else "偏股混合" if "混合" in n else None
    u["type"] = [byname(n) if g else KIND.get(t) for n, g, t in zip(u.last_seen_name, gone, u.current_type)]; u["gone"] = gone; u = u[u.type.notna()]
    u["base"] = u.last_seen_name.str.replace(r"[A-Z]类?$", "", regex=True); u["order"] = [0 if n.endswith("A") or not re.search(r"[A-Z]类?$", n) else 1 for n in u.last_seen_name]
    u = u.sort_values(["base", "order", "code"]).drop_duplicates("base"); say("eligible by name", u.type.value_counts().to_dict(), "vanished", int(u.gone.sum()))
    for k in QUOTA:
        g = u[u.type == k].sort_values("code").to_dict("records"); random.Random(SEED).shuffle(g); yield k, g


def funds():
    done, seen = [], []; left = {k: iter(g) for k, g in ordered()}; n = dict.fromkeys(left, 0)
    while left:
        for k in list(left):
            while True:      # this type's turn lasts until one fund is chosen
                r = None if n[k] == QUOTA[k] else next(left[k], None)
                if r is None: del left[k]; break
                if take(k, r, seen): n[k] += 1; done.append(r["code"]); details(r["code"]); break
        if len(done) % 5 < 3: say("funds", len(done), "of", sum(QUOTA.values()), n)
    return done


def take(k, r, seen):
    c = r["code"]; nav = table(f"{c}_nav", ak.fund_open_fund_info_em, symbol=c, indicator="单位净值走势"); why = ""
    if nav is None: why = f"no NAV yet ({state[f'{c}_nav'][1]})"
    elif nav.iloc[0, 0] > "2022-12-31": why = f"started {nav.iloc[0, 0]}"
    elif k == "灵活配置" or r["gone"]:
        a = table(f"{c}_allocation", allocation, c=c); share = None if a is None else pd.to_numeric(a[next(x for x in a.columns if "股票占净比" in x)].str.rstrip("%"), errors="coerce").fillna(0).head(8)
        if share is None or len(share) < 8 or share.mean() < 60: why = "no allocation" if share is None else f"stock share {share.mean():.0f}% over {len(share)} quarters"
    seen.append(dict(code=c, name=r["last_seen_name"], type=k, gone=r["gone"], place=len(seen), chosen=not why, reason=why)); pd.DataFrame(seen).to_csv(OUT / "sample.csv", index=False); return not why


def details(c):
    start = int(pd.read_csv(T / f"{c}_nav.csv", dtype=str).iloc[0, 0][:4])
    table(f"{c}_accnav", ak.fund_open_fund_info_em, symbol=c, indicator="累计净值走势"); table(f"{c}_dividend", dividend, c=c); table(f"{c}_split", ak.fund_open_fund_info_em, symbol=c, indicator="拆分详情")
    for y in range(max(2020, start), 2027): table(f"{c}_stocks_{y}", ak.fund_portfolio_hold_em, symbol=c, date=str(y))
    table(f"{c}_terms", terms, c=c); table(f"{c}_career", career, c=c); table(f"{c}_size", archive, c=c, kind="gmbd", mode="0"); table(f"{c}_holders", archive, c=c, kind="cyrjg")
    table(f"{c}_notices", notices, c=c)
    for fee in ("运作费用", "申购费率", "申购费率（前端）", "赎回费率", "赎回费率（前端）", "申购与赎回金额"): 
        if not (fee.endswith("（前端）") and (T / f"{c}_fee_{fee[:4]}.csv").exists()): table(f"{c}_fee_{fee}", ak.fund_fee_em, symbol=c, indicator=fee)


def dividend(c):
    d = ak.fund_open_fund_info_em(symbol=c, indicator="分红送配详情"); return d if len(d) else pd.DataFrame({"none": ["the page says there were none"]})
chosen = lambda: (lambda s: s[s.chosen == "True"].code.tolist())(pd.read_csv(OUT / "sample.csv", dtype=str))
QUARTERS = [(2024, "Q4"), *[(2025, f"Q{i}") for i in (1, 2, 3, 4)], *[(2026, f"Q{i}") for i in (1, 2, 3)]]


def recheck():
    wait = [v[0] for v in state.values() if v[1] == "recheck"]
    if wait: say("recheck", len(wait), "empty answers"); time.sleep(max(0, max(wait) + 1805 - time.time())); funds()
    say("after recheck", pd.Series([v[1] for v in state.values()]).value_counts().to_dict() if state else {})


def pdf():
    lack = []
    for i, c in enumerate(chosen()):
        n = table(f"{c}_notices", notices, c=c); found = {}
        for r in ([] if n is None else n.sort_values("PUBLISHDATEDesc").to_dict("records")):
            if (k := parse_report_title(r["TITLE"])) in QUARTERS: found[k] = r["ID"]
        for k in QUARTERS:
            f = PDF / f"{c}_{k[0]}{k[1]}.pdf"
            if f.exists(): continue
            if k not in found: lack.append(f.stem); continue
            r = requests.get(f"https://pdf.dfcfw.com/pdf/H2_{found[k]}_1.pdf", headers=UA)
            if r.content.startswith(b"%PDF"): f.write_bytes(r.content)
            else: lack.append(f"{f.stem} not a PDF ({r.status_code})")
        if i % 10 == 9: say("pdf", i + 1, "funds,", len(list(PDF.glob("*.pdf"))), "files")
    say("pdf missing", len(lack), lack[:40])


def held():
    """Stocks that were ever among the ten largest of a chosen fund in a quarter, from 2020 Q4."""
    s = set()
    for c in chosen():
        for f in T.glob(f"{c}_stocks_*.csv"):
            d = pd.read_csv(f, dtype={"股票代码": str}); d = d[d.季度 >= "2020年4季度"]; d["r"] = d.groupby("季度").占净值比例.rank(ascending=False, method="first"); s |= set(d[d.r <= 10].股票代码)
    return sorted(s)


def prices():
    codes = held(); bad = []; say("stocks", len(codes), "Hong Kong", sum(len(c) == 5 for c in codes))
    for i, c in enumerate(codes):
        if len(c) == 5: a = [table(f"stock_{c}_{k}", ak.stock_hk_hist_sina, symbol=c, adjust=v) for k, v in (("raw", ""), ("hfq", "hfq"))]
        elif re.fullmatch(r"\d{6}", c): a = [table(f"stock_{c}_{k}", ak.stock_zh_a_hist_sina, symbol=("sh" if c[0] in "69" else "bj" if c[0] in "48" or c[:2] == "92" else "sz") + c, start_date="20200101", end_date="20261221", adjust=v) for k, v in (("raw", ""), ("hfq", "hfq"))]
        else: a = [None]
        if any(x is None for x in a): bad.append(c)
        if i % 100 == 99: say("prices", i + 1, "of", len(codes), "missing", len(bad))
    say("prices done, missing", bad)


def value():
    codes = held()
    for i, c in enumerate(codes):
        if len(c) == 5:
            for k in ("市盈率(TTM)", "市净率", "总市值"): table(f"value_{c}_{k}", ak.stock_hk_valuation_baidu, symbol=c, indicator=k, period="全部")
            table(f"finance_{c}", ak.stock_financial_hk_analysis_indicator_em, symbol=c, indicator="报告期")
        else: table(f"value_{c}", ak.stock_value_em, symbol=c)
        if i % 100 == 99: say("value", i + 1, "of", len(codes))


def finance():
    q = [f"{y}{m}" for y in range(2020, 2027) for m in ("0331", "0630", "0930", "1231") if f"{y}{m}" <= "20260930"]
    d = table("disclosed_20200331", ak.stock_yysj_em, symbol="沪深A股", date="20200331"); say("actual disclosure dates, trial quarter:", None if d is None else (len(d), d["实际披露时间"].notna().sum()))
    for x in q:
        a = table(f"results_{x}", ak.stock_yjbb_em, date=x); b = table(f"disclosed_{x}", ak.stock_yysj_em, symbol="沪深A股", date=x) if d is not None else None; say("finance", x, None if a is None else len(a), None if b is None else len(b))


if __name__ == "__main__":
    steps = sys.argv[2:] or ["funds", "recheck", "pdf", "prices", "value", "finance"]; until = dt.datetime.fromisoformat(sys.argv[1]); t0 = time.time()
    say("waiting until", until); time.sleep(max(0, until.timestamp() - time.time()))
    for s in steps:
        say("STEP", s); n = len(net.log)
        try: globals()[s]()
        except net.Refused as e: say("STOPPED by the site in step", s, "-", e, "| minutes", round((time.time() - t0) / 60)); sys.exit(1)
        except Exception: traceback.print_exc(); say("FAILED in step", s); sys.exit(2)
        say("END", s, "requests", len(net.log) - n)
    say("ALL DONE, minutes", round((time.time() - t0) / 60))
