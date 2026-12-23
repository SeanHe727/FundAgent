"""Survivorship test: funds in historical rating/dividend universes vs the current AKShare name list."""
import random, json
import pandas as pd
from throttled import ak, ROOT
T = ROOT / "data" / "tables"
names = pd.read_csv(T / "all_names.csv", dtype=str); buy = pd.read_csv(T / "all_purchase.csv", dtype=str)
now, buyable = set(names["基金代码"]), set(buy["基金代码"])
hist = {}
for lab, fn, a in [("上证评级2018-06-29", ak.fund_rating_sh, dict(date="20180629")),
                   ("上证评级2020-06-30", ak.fund_rating_sh, dict(date="20200630")),
                   ("分红2016第1页", ak.fund_fh_em, dict(year="2016", page=1)),
                   ("分红2019第1页", ak.fund_fh_em, dict(year="2019", page=1))]:
    try:
        d = fn(**a); s = dict(zip(d["代码" if "代码" in d else "基金代码"].astype(str).str.zfill(6), d["简称" if "简称" in d else "基金简称"]))
        hist[lab] = s
        print(lab, "funds", len(s), "| missing from name list", len(set(s) - now), "| in name list but not purchase list", len((set(s) & now) - buyable))
    except Exception as e: print(lab, "FAILED", type(e).__name__, e)
allh = {k: v for s in hist.values() for k, v in s.items()}
miss = sorted(set(allh) - now); gone = sorted((set(allh) & now) - buyable)
random.seed(1); pick = [("not_in_names", c) for c in random.sample(miss, min(5, len(miss)))] + [("not_in_purchase", c) for c in random.sample(gone, min(5, len(gone)))]
rows = []
for g, c in pick:
    r = dict(group=g, code=c, name=allh[c])
    try:
        n = ak.fund_open_fund_info_em(symbol=c, indicator="单位净值走势")
        r.update(nav_rows=len(n), first=n["净值日期"].min() if len(n) else None, last=n["净值日期"].max() if len(n) else None)
    except Exception as e: r["nav_error"] = f"{type(e).__name__}: {e}"[:200]
    try:
        a = ak.fund_announcement_report_em(symbol=c); r.update(reports=len(a), last_report=a["公告日期"].max(), last_title=a["公告标题"].iloc[-1])
    except Exception as e: r["rep_error"] = f"{type(e).__name__}: {e}"[:200]
    rows.append(r); print(r, flush=True)
pd.DataFrame(rows).to_csv(ROOT / "data" / "liquidated_check.csv", index=False)
