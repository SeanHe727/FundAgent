"""Twenty equal parts of the real outcome: where the 100 chosen funds ended up. And what the second layer learned."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import blend as B, walk as W
from screener.matrix_eval import wide, scores, PLAN, NAMES
from screener.matrix_data import OUT
L = pd.read_parquet(OUT / "labels.parquet"); S = scores(L); band, ret, pct = (wide(L[k]) for k in ("band", "return", "百分位")); per = {"主要": ("2018-12", "2025-08"), "早期": ("2015-12", "2018-11")}; rows = []
for e, s in S.items():
    p = W.top(B.arrange(s.reindex_like(band).where(band.notna()), band, "hard"), 100)
    for n, (a, b) in per.items():
        q = pct.loc[a:b].where(p.loc[a:b]); k = np.ceil(q * 20 - 1e-9).clip(1, 20); tot = q.notna().sum(axis=1); rows.append({"时间": n, "编号": e, "方法": NAMES.get(PLAN[e][2], PLAN[e][2]), "周期": PLAN[e][0], "标签": PLAN[e][1]} | {f"{100 - 5 * i}%-{105 - 5 * i}%" if 0 else f"前{5 * (20 - i)}-{5 * (21 - i)}%": ((k == i).sum(axis=1) / tot).mean() for i in range(20, 0, -1)} | {"平均百分位": q.stack().groupby(level=0).mean().mean()})
T = pd.DataFrame(rows); T.to_csv("data/screener/stage1/spread.csv", index=False); c = [x for x in T if x.startswith("前")]
pd.options.display.width = 300; pd.options.display.max_columns = 60; G = T.groupby(["时间", "方法"], sort=False)[c + ["平均百分位"]].mean() * 100; print(G.round(1).T.to_string())
P = {m: wide(pd.read_parquet(OUT / f"24_百分位_{m}.parquet")["score"]) for m in ("lgb", "forest", "ridge")} | {"六因子": S["E01"]}; o = pct
print("\nrank correlation of the parts, 24 months, percentile label")
for n, (a, b) in per.items(): print(n, {(i, j): round(P[i].loc[a:b].corrwith(P[j].loc[a:b], axis=1, method="spearman").mean(), 2) for i in P for j in P if i < j})
print("\nshare of each part after making the learned weights add to 1; refits with weight 0")
for lab in ("标准化", "百分位"):
    for k in ("三模型nnls", "四路nnls", "四路ridge"):
        w = pd.read_csv(OUT / f"weights_24_{lab}_{k}.csv", index_col=0, parse_dates=True); v = w.div(w.abs().sum(axis=1), axis=0); print(lab, k, len(w), "share", v.mean().round(2).to_dict(), "zero", (w.abs() < 1e-9).mean().round(2).to_dict(), "sum of raw", w.sum(axis=1).describe()[["min", "mean", "max"]].round(3).to_dict()); v.to_csv(f"data/screener/stage1/share_{lab}_{k}.csv")
v = pd.read_csv("data/screener/stage1/share_百分位_四路nnls.csv", index_col=0); print(v.round(2).to_string())
