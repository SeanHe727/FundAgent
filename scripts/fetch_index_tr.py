"""Total-return versions of the broad indices (dividends included). -> data/calibration/tr_NAME.csv. Each candidate code is checked against its own printed name."""
import pandas as pd
from throttled import ak, ROOT
CODES = {"沪深300": "H00300", "中证500": "H00905", "中证1000": "H00852", "中证800": "H00906", "中证A100": "H00903", "上证50": "H00016", "上证180": "H00180", "科创创业50": "931643CNY010", "科创50": "000688CNY01"}
for name, code in CODES.items():
    try:
        d = ak.index_hist_csindex(code, "20220101", "20261221"); label = f"{d.iloc[-1].get('指数中文全称')} / {d.iloc[-1].get('指数中文简称')}"; d = d[["日期", "收盘"]].dropna(); d.columns = ["day", "value"]; d["day"] = d.day.astype(str); d = d.sort_values("day").drop_duplicates("day")
        d.to_csv(ROOT / f"data/calibration/tr_{name}.csv", index=False); print(name, code, label, len(d), d.day.iloc[0], d.day.iloc[-1], flush=True)
    except Exception as e: print(name, code, "FAILED", type(e).__name__, str(e)[:80], flush=True)
