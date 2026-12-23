"""Total-return versions of the Shenzhen indices from cnindex.com.cn, checked against the price index: same days, daily moves almost equal, slightly higher return (dividends). -> data/calibration/tr_NAME.csv"""
import pandas as pd
from throttled import ak, ROOT
for name, tr, price in (("创业板", "399606", "399006"), ("深证100", "399004", "399330")):
    a, b = (ak.index_hist_cni(c, "20220101", "20261221")[["日期", "收盘价"]].dropna().assign(日期=lambda d: d["日期"].astype(str)).set_index("日期")["收盘价"] for c in (tr, price))
    years = len(a) / 242; ra, rb = a.pct_change(), b.reindex(a.index).pct_change(); extra = (a.iloc[-1] / a.iloc[0]) ** (1 / years) - (b.iloc[-1] / b.iloc[0]) ** (1 / years)
    ok = list(a.index) == list(b.index) and (ra - rb).abs().max() < 0.005 and 0.001 < extra < 0.04
    print(name, tr, len(a), a.index[0], a.index[-1], "largest daily difference", round((ra - rb).abs().max(), 5), "extra per year", round(extra, 4), "OK" if ok else "REJECTED")
    if ok: a.rename_axis("day").rename("value").reset_index().to_csv(ROOT / f"data/calibration/tr_{name}.csv", index=False)
