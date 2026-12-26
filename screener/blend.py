"""Round 3: three-month return and fall models, how to join them, and how to turn scores into a list. Run: python -m screener.blend 0|1 (half of the models each)"""
import sys, time
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge
from . import compare as C, daily as Y, features as F, grid as G, walk as W

OUT, BANDS = C.S.HOME / "round3_blend", 5


def place(s): return s.rank(axis=1, pct=True)


def fixed(a, b, w):
    """w of the return place and 1 - w of the fall place, both as places among the month's funds. A fund needs both."""
    return w * place(a) + (1 - w) * place(b)


def learned(parts, goal, months, h, first, every=3):
    """Second layer: a ridge line from the first layer's own forward scores to the goal. At month t it has seen only goals complete by t, and first-layer scores that were themselves made forward in time.
    Returns the scores and the weights of every refit."""
    Z = pd.concat({n: place(s).stack() for n, s in parts.items()}, axis=1).dropna().sort_index(); y = goal.stack().reindex(Z.index); lev = Z.index.get_level_values(0); out, w = [], {}
    for i, t in enumerate([m for m in months if m >= first]):
        if i % every == 0: tr = lev.isin(W.known(months, t, h)) & y.notna().values; model = Ridge(10).fit(Z[tr], y[tr]); w[t] = pd.Series(model.coef_, Z.columns)
        if t in lev: q = Z.loc[[t]]; out.append(pd.Series(model.predict(q), q.index))
    return pd.concat(out).unstack().reindex(index=months, columns=goal.columns), pd.DataFrame(w).T


def bands(vol): return np.ceil(place(vol) * BANDS)          # 1 is the calmest fifth of the month


def arrange(score, band, how, size=100):
    """Turn scores into an order whose best `size` funds are the list, so every trading rule works on it unchanged.
    direct: the scores. hard: the same number from every band. soft: half the list is shared equally among the bands, the other half goes to the best scores left."""
    if how == "direct": return score
    s = place(score); inside = pd.concat([score.where(band == b).rank(axis=1, ascending=False, method="first").stack().dropna() for b in range(1, BANDS + 1)]).unstack().reindex_like(score)
    return s - inside if how == "hard" else s + 2 * (inside <= size / 2 / BANDS)


def jobs():
    R, I, f, closed, x, ok = C.load(); D, m, wrong = Y.load(); months = list(R.index); wide = lambda y: y.reindex(columns=ok.columns); X = F.stack({**x, **{k: wide(v) for k, v in Y.look(D, m, months, wrong).items()}}, I, ok); P = lambda y: F.percentile(y, ok); mm = np.log1p(I["funds"].reindex(R.index)); out = []
    for h in (3, 6):
        d = wide(Y.fall(D, months, h, closed)); d.to_parquet(OUT / f"outcome_fall{h}.parquet"); r = F.forward(R, h, closed); out += [(f"回撤{h}", X, P(d), h), (f"收益{h}", X, P(r), h)]
        if h == 3: out.append(("扣市场3", X, P(r.sub(x["beta"].clip(0, 2).mul(np.expm1(mm.rolling(3).sum().shift(-3)), axis=0))), 3))
    return months, out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); months, J = jobs()
    for name, X, y, h in J[int(sys.argv[1])::2]: t = time.time(); W.walk(G.Regress, X, y, months, G.FIRST, C.SEAL, h).to_parquet(OUT / f"{name}.parquet"); print(name, X.shape[1], "inputs", round(time.time() - t), "s", flush=True)
