"""Upper limit: what missing closed funds could have done to the Rank IC. And the size of the drop that comes from the style part, with the difference tested."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener.matrix_eval import wide
from screener.matrix_data import OUT
from screener import compare as C
L = pd.read_parquet(OUT / "labels.parquet"); y, s = wide(L["return"]), wide(L["人工六因子"]); f = C.load()[2]; rng = np.random.default_rng(0)
gone = y.columns.isin(f.index[f.type == "已清盘"]); per = {"early": slice("2015-12", "2018-11"), "main": slice("2018-12", "2025-08")}; ic = lambda a, b: a.where(b.notna()).rank(axis=1).corrwith(b.where(a.notna()).rank(axis=1), axis=1)
print("all", {p: round(ic(s, y).loc[z].mean(), 3) for p, z in per.items()}); print("known closed funds left out", {p: round(ic(s.loc[:, ~gone], y.loc[:, ~gone]).loc[z].mean(), 3) for p, z in per.items()})
for share in (.01, .03, .05):
    r = []
    for t in y.loc[per["early"]].index:
        a, b = s.loc[t].dropna(), y.loc[t].dropna(); a = a.reindex(b.index); n = int(np.ceil(share * len(b))); r.append((pd.concat([a, pd.Series(rng.choice(a.values, n))], ignore_index=True).corr(pd.concat([b, pd.Series(np.full(n, b.min() - .01))], ignore_index=True), method="spearman"), pd.concat([a, pd.Series(np.full(n, a.max() + 1))], ignore_index=True).corr(pd.concat([b, pd.Series(np.full(n, b.min() - .01))], ignore_index=True), method="spearman")))
    print("missing", share, "average score and worst outcome / best score and worst outcome", np.mean(r, axis=0).round(3))
T = pd.read_pickle("data/screener/stage1/ic.pkl")
for k in ("六因子", "四路等权", "LightGBM"):
    a = T[k]; print(k, "months above 0, own part", {p: round((a["基金自己"].loc[z] > 0).mean(), 2) for p, z in per.items()}, "style part", {p: round((a["风格部分"].loc[z] > 0).mean(), 2) for p, z in per.items()}, "months", {p: len(a.loc[z]) for p, z in per.items()})
