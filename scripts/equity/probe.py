"""Step 1: can each source be read, from when, and does it carry a publication date? 3 funds, 5 stocks. Saves nothing but the raw answers. Usage: probe.py PART"""
import sys, traceback
import net
import akshare as ak
import pandas as pd
pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_colwidth", 40)


def show(name, f, *a, **kw):   # f is looked up by the caller
    print(f"\n### {name} {a} {kw}", flush=True)
    try: d = f(*a, **kw)
    except net.Refused as e: print("REFUSED", e); sys.exit(1)
    except Exception as e: print("FAILED", type(e).__name__, str(e)[:200]); return None
    if isinstance(d, pd.DataFrame): print("rows", len(d), "columns", list(d.columns)); print(d.head(2).to_string()); print(d.tail(2).to_string())
    else: print(str(d)[:600])
    return d


F, S = ["163417", "001513", "005827"], ["600519", "300308", "002594", "688256"]
def funds():
    for c in F:
        for y in ("2020", "2025", "2026"):
            d = show("holdings", ak.fund_portfolio_hold_em, symbol=c, date=y)
            if d is not None and len(d): print(d.groupby("季度").agg(n=("股票代码", "size"), total=("占净值比例", "sum")).to_string())
    show("manager current", ak.fund_manager_em); show("personnel notices", ak.fund_announcement_personnel_em, symbol=F[0]); show("reports", ak.fund_announcement_report_em, symbol=F[0])
    show("holder structure all", ak.fund_hold_structure_em); show("scale change all", ak.fund_scale_change_em); show("nav", ak.fund_open_fund_info_em, symbol=F[0], indicator="单位净值走势")
    for page, kw in (("jjjl", {}), ("gmbd", dict(mode="0")), ("cyrjg", {})):        # the site's own per-fund tables: manager history, size history, holders
        u = f"https://fundf10.eastmoney.com/{page}_{F[0]}.html" if page == "jjjl" else "https://fundf10.eastmoney.com/FundArchivesDatas.aspx"
        r = net.requests.get(u, params=None if page == "jjjl" else dict(type=page, code=F[0], **kw), headers={"Referer": f"https://fundf10.eastmoney.com/{page}_{F[0]}.html", "User-Agent": "Mozilla/5.0"}); print("\n### page", page, r.status_code, len(r.content))
        try:
            for t in pd.read_html(__import__("io").StringIO(r.content.decode("utf-8", "replace")))[:4]: print(t.shape, t.head(3).to_string(), t.tail(1).to_string())
        except ValueError as e: print("no table", str(e)[:100], r.text[:200])
    for t in (0, 4, 5): r = net.requests.get("https://api.fund.eastmoney.com/f10/JJGG", params=dict(fundcode=F[0], pageIndex=1, pageSize=20, type=t), headers={"Referer": "https://fundf10.eastmoney.com/", "User-Agent": "Mozilla/5.0"}); print("\n### notices type", t, r.status_code, r.text[:500])


def stocks():
    for s in S[:2]:
        show("daily em", ak.stock_zh_a_hist_em, symbol=s, period="daily", start_date="20200101", end_date="20261221", adjust="hfq")
    show("daily sina", ak.stock_zh_a_hist_sina, symbol="sh600519", start_date="20200101", end_date="20261221", adjust="hfq")
    for s in S: show("value em", ak.stock_value_em, symbol=s)
    show("industry history sw", ak.stock_industry_clf_hist_sw); show("quarterly all", ak.stock_yjbb_em, date="20260930"); show("quarterly all old", ak.stock_yjbb_em, date="20200331")
    show("hk daily", ak.stock_hk_hist_em, symbol="00700", period="daily", start_date="20200101", end_date="20261221", adjust="hfq"); show("hk daily sina", ak.stock_hk_hist_sina, symbol="00700", adjust="hfq")
    show("hk finance", ak.stock_financial_hk_analysis_indicator_em, symbol="00700", indicator="报告期"); show("hk valuation", ak.stock_hk_valuation_baidu, symbol="00700", indicator="市盈率(TTM)", period="全部"); show("hk profile", ak.stock_hk_company_profile_em, symbol="00700")


def market():
    for c in ("930950", "000300", "000906"): show("csindex", ak.index_hist_csindex, symbol=c, start_date="20200101", end_date="20261221")
    for c in ("399370", "399371"): show("cni", ak.index_hist_cni, symbol=c, start_date="20200101", end_date="20261221")
    show("sw first", ak.index_first_info_sw); show("sw hist", ak.index_hist_sw, symbol="801080", period="day"); show("sw daily report", ak.index_analysis_daily_sw, symbol="一级行业", start_date="20261201", end_date="20261205"); show("sw daily report old", ak.index_analysis_daily_sw, symbol="一级行业", start_date="20200102", end_date="20200103")
    print([n for n in dir(ak) if "news" in n or "cctv" in n or "telegraph" in n or "global_" in n])


globals()[sys.argv[1]]()
print("\nrequests", pd.Series([h for h, _ in net.log]).value_counts().to_dict() if net.log else 0)
