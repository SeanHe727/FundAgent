"""Load the five validated funds, and the pool funds listed in data/pool/docs.csv once their files are there, from data/tables into data/fund_pit.sqlite (rebuilt each run)."""
import collections, functools, datetime as dt, json, sys, zoneinfo
import pandas as pd
from throttled import ak, ROOT, RAW          # throttle and cache must be installed before other ak use
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store, quarter_end, report_dates
from investment_agent.holdings import bond_holdings

T, DB = ROOT / "data" / "tables", ROOT / "data" / "fund_pit.sqlite"
FUNDS = ["006662", "050027", "000171", "100038", "000009"]
PEERS = {"债券型-中短债": "006662", "债券型-长债": "050027", "债券型-混合二级": "000171"}      # current type -> which fixed peer sample applies; other types have none
SH = zoneinfo.ZoneInfo("Asia/Shanghai")

def rd(n):
    try: return pd.read_csv(T / f"{n}.csv", dtype={k: str for k in ("股票代码", "债券代码", "基金代码")})
    except pd.errors.EmptyDataError: return pd.DataFrame()

def split_ratio(x):
    """'1:1.0123' -> 1.0123 units per old unit."""
    a, b = str(x).split(":"); return float(b) / float(a)


def hidden_dividends(nav):
    """Dividends read off the published series: accumulated minus unit NAV rises by the dividend on the ex-date. Used only when the site's dividend page is empty."""
    d = nav.dropna(subset=["单位净值", "累计净值"]).sort_values("净值日期"); step = (d["累计净值"] - d["单位净值"]).round(4).diff().round(4)
    if (step < -0.0002).any(): raise ValueError("accumulated NAV falls against unit NAV: a split, not a dividend")
    return [{"除息日": day, "权益登记日": day, "每10份分红": f"每1份派现金{x:.4f}元", "分红发放日": None, "来源": "由累计净值推算"} for day, x in zip(d["净值日期"], step) if x > 0.0002]


def fetched_day(*parts):
    """China date on which the raw response whose URL contains all parts was fetched."""
    for url, at in fetched_all():
        if all(p in url for p in parts): return dt.datetime.fromisoformat(at).astimezone(SH).date()


@functools.cache
def fetched_all(): return [(m["final_url"], m["fetched_at"]) for f in RAW.glob("*.json") for m in [json.loads(f.read_text())]]


def pool_funds():
    f = ROOT / "data/pool/docs.csv"
    return [c for c in pd.read_csv(f, dtype=str).code if c not in FUNDS and (ROOT / f"data/quarterly/{c}_2026Q3.json").exists()] if f.exists() else []

def main():
    DB.unlink(missing_ok=True)               # our own derived file
    s = Store(DB); s.set_calendar(pd.to_datetime(ak.calendar_trade_date_hist_sina()["trade_date"]).dt.date)
    buy = rd("all_purchase").set_index("基金代码"); buy_day = fetched_day("Fund_JJJZ_Data")
    cf = pd.read_csv(ROOT / "data/bond_confirmation.csv", dtype={"fund": str, "code": str}); cf = cf[cf.confirmed].groupby(["fund", "report_date"]).code.agg(set).to_dict()
    pool = pool_funds()
    for c in FUNDS + pool:
        money = (T / f"{c}_每万份收益.csv").exists()
        a, b = (rd(f"{c}_{n}") for n in (("每万份收益", "7日年化收益率") if money else ("单位净值走势", "累计净值走势")))
        for r in a.merge(b, on="净值日期", how="left").to_dict("records"):
            s.add("money_yield" if money else "nav", c, r["净值日期"], "", {k: v for k, v in r.items() if k != "净值日期"}, r["净值日期"], "assumed")
        div = rd(f"{c}_分红送配详情").to_dict("records")
        if not div and not money and rd(f"{c}_拆分详情").empty and (div := hidden_dividends(a.merge(b, on="净值日期"))): print(c, "dividend page empty,", len(div), "dividends read off the accumulated NAV, last", div[-1]["除息日"])
        for r in div: s.add("dividend", c, r["除息日"], "", r, r["除息日"], "assumed")
        if c in pool:
            for r in rd(f"{c}_拆分详情").to_dict("records"): s.add("split", c, r["拆分折算日"], "", {"ratio": split_ratio(r["拆分折算比例"])}, r["拆分折算日"], "assumed")
        rep = rd(f"{c}_reports")
        for r in rep.to_dict("records"):
            s.add("report", c, r["公告日期"], r["报告ID"], {"title": r["公告标题"]}, r["公告日期"], "announced")
        dates = report_dates(zip(rep["公告标题"], rep["公告日期"]))
        for y in (2025, 2026) if c in FUNDS else ():
            for kind, col in (("stock", "股票"), ("bond", "债券")):
                d = bond_holdings(c, y) if kind == "bond" else rd(f"{c}_stock_{y}")
                if d.empty: continue
                d["q"] = d["季度"].str.extract(r"(\d)季度")[0].astype(int)
                for q, g in d.groupby("q"):
                    s.add_holdings(c, kind, y, q, [dict(code=r[f"{col}代码"], name=r[f"{col}名称"], weight=r["占净值比例"], value=r["持仓市值"]) for r in g.to_dict("records")], dates,
                                   cf.get((c, quarter_end(y, q)), ()) if kind == "bond" else ())
        for folder, dataset in (("quarterly", "quarterly_extract"), ("bond_risk", "bond_risk")):          # figures read from the official PDFs
            for f in sorted((ROOT / "data" / folder).glob(f"{c}_*.json")):
                r = json.loads(f.read_text()); tag = f.stem.split("_")[1]; kind = {"A": "FY"}.get(tag[4:], tag[4:])
                s.add(dataset, c, r["period"][1] if dataset == "quarterly_extract" else r["period_end"], "", r, dates.get((int(tag[:4]), kind)), "announced")
        fd = fetched_day(f"jjfl_{c}")
        for f in sorted(T.glob(f"{c}_fee_*.csv")):
            s.add("fee", c, fd, f.stem.split("_fee_")[1], pd.read_csv(f, dtype=str).fillna("").to_dict("records"), fd, "snapshot")
        s.add("purchase_status", c, buy_day, "", buy.loc[c].to_dict(), buy_day, "snapshot")
    if (P := ROOT / "data/peers").exists():
        m = pd.read_csv(P / "members.csv", dtype=str)
        for c in pool:
            g = "100038" if "沪深300" in buy.loc[c, "基金简称"] and "增强" in buy.loc[c, "基金简称"] else PEERS.get(buy.loc[c, "基金类型"])
            for r in m[(m.status == "ok") & (m.for_fund == g) & (m.code != c)].to_dict("records"): s.add("peer_member", c, "2023-03-31", r["code"], {"name": r["name"]}, "2023-03-31", "assumed")
        for r in m[m.status == "ok"].to_dict("records"): s.add("peer_member", r["for_fund"], "2023-03-31", r["code"], {"name": r["name"]}, "2023-03-31", "assumed")
        for f in sorted(P.glob("[0-9]*.csv")):
            d = pd.read_csv(f, dtype={"code": str}); d = d[d.date >= "2024-06-01"]
            for r in d.itertuples(): s.add("peer_nav", r.code, r.date, "", {"nav": r.nav, "acc": r.acc}, r.date, "assumed")
    for f in sorted(T.glob("index_*.csv")):
        for r in pd.read_csv(f).to_dict("records"):
            s.add("index", f.stem.removeprefix("index_"), r["date"], "", {"value": r["value"]}, r["date"], "assumed")
    s.db.commit()
    print(pd.read_sql("""SELECT dataset, basis, count(*) n, sum(available_at IS NULL) never_available, min(report_date) first, max(report_date) last,
                         min(available_at) avail_from, max(available_at) avail_to FROM records GROUP BY 1,2""", s.db).to_string())
    print(pd.read_sql("SELECT dataset, fund, count(*) n, sum(available_at IS NULL) unknown FROM records WHERE dataset LIKE '%holding' GROUP BY 1,2", s.db).to_string())
    print(pd.read_sql("SELECT * FROM holdings_quality WHERE truncated", s.db).to_string())
if __name__ == "__main__":
    main()
