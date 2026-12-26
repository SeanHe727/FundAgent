"""Many settings of the same models on the same data, each scored forward in time from December 2015. Run: python -m screener.grid A|B|C"""
import sys, time
import numpy as np, pandas as pd
from lightgbm import LGBMRanker, LGBMRegressor
from . import compare as C, features as F, methods as M, walk as W

FIRST, OUT, N = pd.Timestamp("2015-12-01"), C.S.HOME / "round1b_grid", 4
BASE = dict(learning_rate=.03, min_child_samples=500, subsample=.7, subsample_freq=1, colsample_bytree=.7, reg_lambda=10, n_jobs=N, random_state=1, verbose=-1)


class Rank10(M.Ranker):
    """Ranker whose answer is the fund's tenth (0 worst, 9 best) with equal steps, so that falling into the worst tenth is punished as well."""
    def __init__(self, leaves=7, trees=300): self.model = LGBMRanker(num_leaves=leaves, n_estimators=trees, lambdarank_truncation_level=200, label_gain=list(range(10)), **BASE)
    def fit(self, X, pct, months): _, n = np.unique(months, return_counts=True); self.model.fit(X, np.minimum((pct * 10).astype(int), 9), group=n); return self


class Regress:
    """Predicts the future percentile itself, squared error."""
    def __init__(self, leaves=7, trees=300): self.model = LGBMRegressor(num_leaves=leaves, n_estimators=trees, **BASE)
    def fit(self, X, pct, months): self.model.fit(X, pct); return self
    def score(self, X): return self.model.predict(X)


class Recent:
    """Any model, trained on the latest `n` months only."""
    def __init__(self, inner, n): self.inner, self.n = inner, n
    def fit(self, X, pct, months): keep = months >= np.unique(months)[-self.n:][0]; self.inner.fit(X[keep], pct[keep], months[keep]); return self
    def score(self, X): return self.inner.score(X)


def few(m):
    m.model.set_params(n_jobs=N); return m


GRID = {"A": {"V7 叶7树300": lambda: few(M.Ranker(7, 300)), "V7 叶7树100": lambda: few(M.Ranker(7, 100)), "V7 只用近5年": lambda: Recent(few(M.Ranker(7, 300)), 60)},
        "B": {"V7 叶31树100": lambda: few(M.Ranker(31, 100)), "V7 叶31树300": lambda: few(M.Ranker(31, 300)), "V7 十档均匀": Rank10},
        "C": {**{f"V6 前{q:.0%}叶{l}": (lambda q=q, l=l: few(M.Boost(q, l))) for q in (.1, .2, .3, .5) for l in (7, 31)}, "V9 回归叶7": Regress, "V9 回归叶31": lambda: Regress(31), "V8 线性": M.Linear, "V5 前50%": lambda: few(M.Forest(.5, trees=100)), "V5 前10%": lambda: few(M.Forest(.1, trees=100))}}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); R, I, f, closed, x, ok = C.load(); X = F.stack(x, I, ok); pct = F.percentile(F.forward(R, 3, closed), ok)
    for name, make in GRID[sys.argv[1]].items():
        p = OUT / f"{name}.parquet"
        if p.exists(): continue
        t = time.time(); W.walk(make, X, pct, list(R.index), FIRST, C.SEAL, 3).to_parquet(p); print(name, round(time.time() - t), "s", flush=True)
