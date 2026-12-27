"""The experiment matrix, part 1: one pool of funds, three sets of inputs that differ only in how far back they look, two labels. Run: python -m screener.matrix_data
Every input is made from net values of the last 6, 12 or 24 months only. The pool is the same for all: a full 24 months of returns and moving like a share fund."""
import numpy as np, pandas as pd
from . import blend as B, compare as C, daily as Y, features as F, methods as M, sources as S

OUT, LOOK, H = S.HOME / "qlib/matrix", (6, 12, 24), 3


def inputs(R, I, D, m, wrong, ok, n):
    f = F.features(R, I, n); f.pop("age"); d = Y.look(D, m, list(R.index), wrong, n)          # the age of a fund looks further back than n months
    return F.stack({**f, **{k: v.reindex(columns=ok.columns) for k, v in d.items()}}, I, ok, n).sort_index()


def zscore(y): return y.sub(y.mean(axis=1), axis=0).div(y.std(axis=1), axis=0)          # the same as Qlib's CSZScoreNorm


def qlib(s): s = s.copy(); s.index = pd.MultiIndex.from_arrays([s.index.get_level_values(0), "OF" + s.index.get_level_values(1)], names=["datetime", "instrument"]); return s


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); R, I, f, closed, x, ok12 = C.load(); ok = ok12 & F.back(R, max(LOOK)).notna(); D, m, wrong = Y.load(); r = F.forward(R, H, closed).where(ok)
    L = pd.DataFrame({"return": r.stack(), "标准化": zscore(r).stack(), "百分位": F.percentile(r, ok).stack(), "人工六因子": C.M.RULES["V4 多因子评分"](F.stack(x, I, ok))}).dropna(subset=["人工六因子"]); L["band"] = B.bands(Y.look(D, m, list(R.index), wrong)["d_vol"].reindex(columns=ok.columns).where(ok)).stack().reindex(L.index); qlib(L.sort_index()).to_parquet(OUT / "labels.parquet")
    for n in LOOK: X = inputs(R, I, D, m, wrong, ok, n); assert X.index.equals(L.sort_index().index); qlib(X).to_parquet(OUT / f"inputs_{n}.parquet"); print(n, X.shape, list(X.columns), flush=True)
    print(L.describe().round(3).to_string(), "\nfunds a month", ok.sum(axis=1)[lambda z: z > 0].iloc[::12].to_dict(), "\nno band", L.band.isna().groupby(level=0).mean()["2015":].max())
