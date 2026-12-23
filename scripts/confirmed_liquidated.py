"""Confirm NAV/holdings/reports remain available for a fund whose termination was announced."""
import sys
from throttled import ak, ROOT
import pandas as pd
names = set(pd.read_csv(ROOT / "data/tables/all_names.csv", dtype=str)["基金代码"])
for c in sys.argv[1:]:
    n = ak.fund_open_fund_info_em(symbol=c, indicator="单位净值走势")
    r = ak.fund_announcement_report_em(symbol=c)
    print(c, "in name list:", c in names, "| NAV rows", len(n), n["净值日期"].min(), n["净值日期"].max(), "| reports", len(r), r["公告日期"].max(), r["公告标题"].iloc[-1])
