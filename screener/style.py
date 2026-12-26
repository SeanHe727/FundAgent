"""Daily indices: how much of a fund is size, growth or an industry, and what is left once these are taken out.
Run: python -m screener.style 0|1 [own]   half of the models each; own keeps only what is left after styles, not the exposures"""
import sys, time
import numpy as np, pandas as pd
from . import compare as C, daily as Y, features as F, goals as N, grid as G, sources as S, walk as W

OWN = ("x_own", "x_own60", "x_ownvol", "x_sure", "x_explained")
OUT, YEAR, SECTORS = S.HOME / "round2_index", 245, [f"0009{k}" for k in range(86, 96)]


def drivers(days):
    """Daily returns: the active fund index, three style gaps, and ten industries relative to that index."""
    r = lambda c: S.index(c).pct_change(fill_method=None).reindex(days).fillna(0); m, big = r("930950"), r("H00300")
    return pd.DataFrame({"mkt": m, "mid": r("H00905") - big, "small": r("H00852") - big, "growth": r("H00918") - r("H00919")} | {f"s{c[-2:]}": r(c) - m for c in SECTORS})


def look(D, Z, months, wrong=None, ridge=.05):
    """At each month end, from the last 245 trading days: exposures by a lightly damped regression, the return left over, and what the held styles have earned lately."""
    out, V, at = {}, D.values.astype("float64"), D.index.searchsorted(pd.DatetimeIndex(months), side="right"); z_all = Z.reindex(D.index).fillna(0).values
    for t, e in zip(months, at):
        if e < YEAR: continue
        w, z = V[e - YEAR:e], z_all[e - YEAR:e]; fine = (~np.isnan(w)).sum(axis=0) >= 200; w = np.where(fine & ~np.isnan(w), w, 0); zc = z - z.mean(axis=0); q = zc.T @ zc; B = np.linalg.solve(q + ridge * np.trace(q) / len(q) * np.eye(len(q)), zc.T @ (w - w.mean(axis=0)))
        rest = w - z @ B; own, vol = rest.mean(axis=0), rest.std(axis=0); tot = w.var(axis=0); s = B[1:]; f = {f"x_{c}": B[i] for i, c in enumerate(Z.columns)}
        f |= {"x_own": own, "x_own60": rest[-60:].mean(axis=0), "x_ownvol": vol, "x_sure": own / np.where(vol > 0, vol, np.nan), "x_explained": 1 - rest.var(axis=0) / np.where(tot > 0, tot, np.nan), "x_tilt": np.abs(s[3:]).sum(axis=0), "x_style20": z[-20:, 1:].sum(axis=0) @ s, "x_style60": z[-60:, 1:].sum(axis=0) @ s, "x_style245": z[:, 1:].sum(axis=0) @ s}
        for k, v in f.items(): out.setdefault(k, {})[t] = np.where(fine, v, np.nan)
    out = {k: pd.DataFrame(v, index=D.columns).T.reindex(months) for k, v in out.items()}
    if wrong is not None: bad = wrong.reindex(index=months, columns=D.columns).fillna(False).astype(float).rolling(12, min_periods=1).max() > 0; out = {k: v.where(~bad) for k, v in out.items()}
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); R, I, f, closed, x, ok = C.load(); D, m, wrong = Y.load(); months = list(R.index); wide = lambda d: {k: v.reindex(columns=ok.columns) for k, v in d.items()}
    few = sys.argv[2:] == ["own"]; tag = "只加扣风格" if few else "加指数"; z = {k: v for k, v in look(D, drivers(D.index), months, wrong).items() if not few or k in OWN}
    X = F.stack({**x, **wide(Y.look(D, m, months, wrong)), **wide(z)}, I, ok); PC = lambda y: F.percentile(y, ok); r12 = F.forward(R, 12, closed); mm = I["funds"].reindex(R.index); own = r12.sub(x["beta"].clip(0, 2).mul(np.expm1(np.log1p(mm).rolling(12).sum().shift(-12)), axis=0))
    J = [("收益3", lambda: F.forward(R, 3, closed), 3), ("风险", lambda: Y.fall(D, months, 12, closed).reindex(columns=ok.columns), 12), ("收益12", lambda: r12, 12), ("扣市场收益", lambda: own, 12)]
    for name, y, h in J[int(sys.argv[1])::2]: t = time.time(); W.walk(G.Regress, X, PC(y()), months, G.FIRST, C.SEAL, h).to_parquet(OUT / f"{tag} {name}.parquet"); print(name, X.shape[1], "inputs", round(time.time() - t), "s", flush=True)
