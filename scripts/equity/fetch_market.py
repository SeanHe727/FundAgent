"""Indices and industry data that do not come from Eastmoney -> data/equity_pit.sqlite. Resumable: raw answers are kept in data/equity/raw.

index: close of broad, style, fund and Shenwan level-1 industry indices from 2020. industry_value: PE, PB, dividend yield of the 31 industries at each month end. industry_history: Shenwan class of each stock with start dates.
"""
import warnings
import net, akshare as ak, pandas as pd
from store import PATH
from investment_agent.disclosure import Store
warnings.filterwarnings("ignore"); START, END = "2020-01-01", "2026-12-21"
s = Store(PATH); s.set_calendar(pd.to_datetime(ak.calendar_trade_date_hist_sina()["trade_date"]).dt.date); days = {r[0] for r in s.db.execute("SELECT trade_date FROM calendar")}


def put(name, label, d, day, close):
    d = d.assign(day=pd.to_datetime(d[day]).dt.strftime("%Y-%m-%d")); d = d[d.day.between(START, END) & d.day.isin(days)].drop_duplicates("day"); assert d[close].notna().all() and (d[close] > 0).all(), name
    for r in d.itertuples(): s.add("index", name, r.day, "", {"value": float(getattr(r, close)), "name": label}, r.day, "assumed")
    s.db.commit(); want = sum(START <= x <= END for x in days); print(name, label, len(d), "of", want, "trading days", d.day.min(), d.day.max(), flush=True)


for c, n in (("930950", "中证偏股型基金"), ("000300", "沪深300"), ("000906", "中证800"), ("000905", "中证500"), ("000852", "中证1000")): put(f"csi_{c}", n, ak.index_hist_csindex(symbol=c, start_date="20200101", end_date="20261221"), "日期", "收盘")
for c, n in (("399370", "国证成长"), ("399371", "国证价值")): put(f"cni_{c}", n, ak.index_hist_cni(symbol=c, start_date="20200101", end_date="20261221"), "日期", "收盘价")
first = ak.index_first_info_sw(); codes = {r["行业代码"][:6]: r["行业名称"] for r in first.to_dict("records")}
for c, n in codes.items(): put(f"sw_{c}", n, ak.index_hist_sw(symbol=c, period="day"), "日期", "收盘")
h = ak.stock_industry_clf_hist_sw()
for r in h.to_dict("records"): s.add("industry_history", r["symbol"], r["start_date"], "", {"industry_code": r["industry_code"], "update_time": str(r["update_time"])}, r["start_date"], "assumed")
s.db.commit(); print("industry_history", len(h), h.symbol.nunique(), flush=True)
ends = sorted({m: d for d in sorted(days) if START <= d <= END for m in [d[:7]]}.values()); seen = {}
for d in ends:
    try: v = ak.index_analysis_daily_sw(symbol="一级行业", start_date=d.replace("-", ""), end_date=d.replace("-", ""))
    except Exception as e: print("industry_value", d, "none:", type(e).__name__, flush=True); continue
    for r in v.to_dict("records"): s.add("industry_value", f"sw_{r['指数代码']}", d, "", {"name": r["指数名称"], "pe": r["市盈率"], "pb": r["市净率"], "yield": r["股息率"]}, d, "assumed")
    s.db.commit(); seen[d] = len(v)
print("industry_value", len(seen), "months, industries per month", pd.Series(seen).value_counts().to_dict()); print("ALL DONE", flush=True)
