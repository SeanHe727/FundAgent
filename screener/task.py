"""What the model is asked: one change at a time from the first-round ranker. Run: python -m screener.task labels|windows|horizons|quick"""
import sys, time
import numpy as np, pandas as pd
from lightgbm import LGBMRanker
from . import compare as C, features as F, grid as G, walk as W

OUT = C.S.HOME / "round1c_task"


class Graded:
    """The ranker with the future place cut at `cuts`; gains are what a pair of grades is worth."""
    def __init__(self, cuts, gains, seed=1): self.cuts, self.model = np.array(cuts), LGBMRanker(num_leaves=7, n_estimators=300, lambdarank_truncation_level=200, label_gain=gains, **{**G.BASE, "random_state": seed})
    def fit(self, X, pct, months): _, n = np.unique(months, return_counts=True); self.model.fit(X, (np.asarray(pct)[:, None] > self.cuts).sum(axis=1), group=n); return self
    def score(self, X): return self.model.predict(X)


FIRST = lambda seed=1: Graded([.7, .8, .9], [0, 1, 3, 7], seed)
LABELS = {"原始 10-10-10-70": FIRST, "四档 每25%": lambda: Graded([.25, .5, .75], [0, 1, 2, 3]), "四档 每25% 偏重头部": lambda: Graded([.25, .5, .75], [0, 1, 3, 7]), "五档 每20%": lambda: Graded([.2, .4, .6, .8], [0, 1, 2, 3, 4])}


def window(R, I, n):
    """The same recipe looking back n months only, so that windows differ in length and in nothing else."""
    f = {f"r{k}": F.back(R, k) for k in (1, 2, 3, 6, 12, 24) if k <= n}; m = I["funds"].reindex(R.index)
    for k in (3, 6, 12, 24):
        if k <= n: f[f"r{k}x1"] = F.back(R, k - 1, 1)
    level = np.exp(np.log1p(R).fillna(0).cumsum()); f["vol"] = R.rolling(n).std(); f["down_vol"] = np.sqrt((R.clip(upper=0) ** 2).rolling(n).mean()); f["from_high"] = level / level.rolling(n + 1).max() - 1; f["worst"] = R.rolling(n).min()
    f["beats"] = R.gt(R.median(axis=1), axis=0).astype(float).where(R.notna()).rolling(n).mean(); f["resid"] = R.sub(m, axis=0).rolling(n).mean(); f["speed"] = f["r1"] - R.shift(1).rolling(n - 1).mean(); return f


def run(name, make, X, pct, months, h):
    p = OUT / f"{name}.parquet"
    if p.exists(): return
    t = time.time(); W.walk(make, X, pct, months, G.FIRST, C.SEAL, h).to_parquet(p); print(name, round(time.time() - t), "s", flush=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); R, I, f, closed, x, ok = C.load(); months = list(R.index); X = F.stack(x, I, ok); P = {h: F.percentile(F.forward(R, h, closed), ok) for h in (1, 3, 6)}
    for what in sys.argv[1:]:
        if what == "labels":
            for n, m in LABELS.items(): run("标签 " + n, m, X, P[3], months, 3)
            run("标签 原始 换种子", lambda: FIRST(2), X, P[3], months, 3)
        if what == "horizons":
            for h in (1, 6): run(f"预测 未来{h}个月", FIRST, X, P[h], months, h)
        if what in ("windows", "quick"):
            for n in (3, 6, 12, 24):
                Z = F.stack(window(R, I, n), I, ok); Z = Z.drop(columns=["mkt12"]) if n < 12 else Z
                run(f"{'输入' if what == 'windows' else '回归 输入'} 过去{n}个月", FIRST if what == "windows" else G.Regress, Z, P[3], months, 3)
        if what == "quick":
            for h in (1, 3, 6): run(f"回归 预测 未来{h}个月", G.Regress, X, P[h], months, h)
