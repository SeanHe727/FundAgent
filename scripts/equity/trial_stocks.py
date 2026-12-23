"""Part B of the one-fund trial: the ten largest holdings of 001717 in its latest quarter. Prices and key figures from Sina, valuation from Baidu, actual disclosure dates from cninfo. No Eastmoney."""
import warnings; warnings.filterwarnings("ignore")
import trial as t, akshare as ak, pandas as pd, json
OUT = t.HOME / "stocks"; OUT.mkdir(exist_ok=True)


def key_figures(code):
    """Sina's key indicators as rows: period, first published, updated, item, value."""
    r = t.requests.get("https://quotes.sina.cn/cn/api/openapi.php/CompanyFinanceService.getFinanceReport2022", params=dict(paperCode=code, source="gjzb", type="0", page="1", num="1000"), headers=t.UA)
    return pd.DataFrame([dict(period=p, published=v["publish_date"], updated=pd.Timestamp(v["update_time"], unit="s", tz="Asia/Shanghai").date() if v.get("update_time") else None, item=x["item_title"], value=x["item_value"]) for p, v in r.json()["result"]["data"]["report_list"].items() for x in v["data"]])


def save(name, f, **kw):
    if (OUT / f"{name}.csv").exists(): return
    try: d = f(**kw)
    except t.net.Refused as e: print("STOPPED", name, e, flush=True); return
    except Exception as e: print("FAILED", name, type(e).__name__, str(e)[:120], flush=True); return
    d.to_csv(OUT / f"{name}.csv", index=False); print(name, len(d), flush=True)


if __name__ == "__main__":
    h = pd.read_csv(t.ROOT / "data/equity/tables/001717_stocks_2026.csv", dtype=str); h = h[h.季度 == h.季度.max()].head(10)
    for q in ("2026三季", "2026半年报"): save(f"disclosed_{q}", ak.stock_report_disclosure, market="沪深京", period=q)
    for c in h.股票代码:
        s = ("sh" if c[0] == "6" else "sz") + c
        save(f"{c}_finance", key_figures, code=s)
        for k, v in (("PE", "市盈率(TTM)"), ("PB", "市净率")): save(f"{c}_{k}", ak.stock_zh_valuation_baidu, symbol=c, indicator=v, period="近五年")
        for k in ("", "hfq"): save(f"{c}_price_{k or 'raw'}", ak.stock_zh_a_hist_sina, symbol=s, start_date="20200101", end_date="20261221", adjust=k)
    print("used", t.used())
