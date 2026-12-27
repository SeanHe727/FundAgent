"""How long a pick stays good: the monthly return of the 20 best of every band above their band, 1 to 12 months after the list; every list used once, funds that closed left out from then on."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q
from screener.checks.held import R, S, NAME, band, months
from screener.matrix_eval import TRADE
if __name__ == "__main__":
    out = {}
    for tag, pn in (("后", "主要"), ("前", "早期")):
        end = pd.Timestamp("2025-11-30") if tag == "后" else pd.Timestamp("2018-12-31")
        for e in ("E01", "T24", "X01"):
            rows = {}
            for t in band.loc[TRADE[tag][0]:TRADE[tag][1]].index:
                i = months.index(t); b = band.loc[t].dropna(); s = S[e].loc[t].reindex(b.index); top = s.groupby(b).rank(ascending=False, method="first") <= 20; o = {}
                for h in range(1, 13):
                    if i + h < len(months) and months[i + h] <= end: r = R.loc[months[i + h]].reindex(b.index); x = r - r.groupby(b).transform("mean"); o[h] = x[top].groupby(b[top]).mean().mean()
                rows[t] = o
            out[pn, NAME[e]] = pd.DataFrame(rows).T
    T = pd.DataFrame({k: v.mean() * 100 for k, v in out.items()}); T.loc["1-3合计"] = T.loc[1:3].sum(); T.loc["4-6合计"] = T.loc[4:6].sum(); T.loc["7-12合计"] = T.loc[7:12].sum(); pd.options.display.width = 200; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); pd.to_pickle(out, "data/screener/random/decay.pkl")
