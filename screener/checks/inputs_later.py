"""Do the patterns of inputs.py survive when only earlier months are used? Simple equal-weight scores, no model trained. Rank IC inside the bands."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q
from screener.matrix_data import OUT
Z = pd.read_pickle("data/screener/stage1/inputs.pkl"); IC, M = Z["ic"], Z["market"]; feats = [c for c in IC if c not in ("six", "three")]; IC = IC.dropna(subset=["r24"]).fillna({c: 0 for c in feats}); down = M.past.reindex(IC.index) < 0; H = 3
print("rise or fall of the past 3 months, by period"); per = {"早期": slice("2015-12", "2018-11"), "主要": slice("2018-12", "2025-08")}; rng = np.random.default_rng(1)
def gap(a, d):
    n = len(a); i = (rng.integers(0, n, (3000, n // 6 + 1))[:, :, None] + np.arange(6)).reshape(3000, -1)[:, :n] % n; v, w = a.values[i], d.values.astype(float)[i]; q = (v * w).sum(1) / w.sum(1) - (v * (1 - w)).sum(1) / (1 - w).sum(1); return f"{a[d].mean():+.3f} {a[~d].mean():+.3f} diff {a[d].mean() - a[~d].mean():+.3f} [{np.nanquantile(q, .025):+.3f},{np.nanquantile(q, .975):+.3f}]"
for c in ("r3", "r6", "r24", "beats", "d_own", "six", "three"): print(c, {p: gap(IC.loc[z, c], down.loc[z]) for p, z in per.items()}, "2011-2015:", gap(IC.loc[:"2015-11", c], down.loc[:"2015-11"]) if c != "three" else "")
L = pd.read_parquet(OUT / "labels.parquet"); X = pd.read_parquet(OUT / "inputs_24.parquet")[feats].join(L[["return", "band"]]).dropna(); months = [t for t in IC.index if t >= pd.Timestamp("2015-12")]; X[feats] = X[feats].groupby([X.index.get_level_values(0), X.band]).rank(pct=True) - .5; rows = {}
for t in months:
    old = IC.loc[:t].iloc[:-H]; old = old[feats]; dn = down.loc[old.index]; d = X.loc[t]; g = d.band; y = d["return"].groupby(g).rank(pct=True) - .5          # the last three months have no outcome yet
    ts = old.mean() / old.std(); keep = ts.abs().nlargest(8).index; same = old[dn == down[t]]; tc = same.mean() / same.std(); keepc = tc.abs().nlargest(8).index
    S = {"全部特征，按过去的方向": d[feats] @ np.sign(ts), "过去最稳的8个": d[keep] @ np.sign(ts[keep]), "同类行情里最稳的8个": d[keepc] @ np.sign(tc[keepc]), "全部特征，按过去Rank IC加权": d[feats] @ old.mean(), "全部特征，按同类行情Rank IC加权": d[feats] @ same.mean()}
    rows[t] = {k: pd.DataFrame({"s": s, "y": y}).groupby(g).corr("spearman").iloc[0::2]["y"].mean() for k, s in S.items()} | {"keep": " ".join(keep)}
T = pd.DataFrame(rows).T; K = T.pop("keep"); T = T.astype(float).join(IC.loc[months, ["six", "three"]].rename(columns={"six": "人工六因子", "three": "三模型等权"})); T.to_pickle("data/screener/stage1/inputs_later.pkl"); K.to_pickle("data/screener/stage1/kept.pkl")
print("\nIC inside bands, chosen each month from earlier months only"); print(pd.DataFrame({p + s: [f"{T.loc[z, c][m.loc[T.loc[z].index]].mean():+.3f}" for c in T] for p, z in per.items() for s, m in (("", down | True), (" 之前跌", down), (" 之前涨", ~down))}, T.columns).to_string())
print("main period, less six factors / less three models", {c: tuple(np.round((T.loc[per["主要"], c] - T.loc[per["主要"], b]).mean(), 3).item() for b in ("人工六因子", "三模型等权")) + tuple(np.round(Q.interval(T.loc[per["主要"], c] - T.loc[per["主要"], "三模型等权"]), 3)) for c in T.columns[:5]})
print("how often kept", pd.Series(" ".join(K).split()).value_counts().div(len(K)).round(2).head(16).to_dict())
