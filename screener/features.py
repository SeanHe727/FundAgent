"""What is known at each month end, and what happened afterwards. Every feature uses returns up to and including that month only."""
import numpy as np, pandas as pd

HISTORY, MIN_BETA = 12, 0.5


def back(R, n, skip=0): return np.expm1(np.log1p(R).rolling(n).sum()).shift(skip)          # NaN if any month is missing


def features(R, I, n=HISTORY):
    """dict of month x fund tables. I has the monthly returns of hs300 and funds (the active fund index).
    n is how many months may be looked at; the short measures of up to 6 months are the same for every n of 6 or more."""
    I = I.reindex(R.index); f = {f"r{n}": back(R, n) for n in (1, 2, 3, 6, n)}
    f["r3x1"], f["r6x1"], f[f"r{n}x1"] = back(R, 2, 1), back(R, 5, 1), back(R, n - 1, 1)          # past 3, 6, n months without the latest one
    f["speed"] = f["r1"] - R.shift(1).rolling(5).mean()
    up, down = (R > 0).astype(float).where(R.notna()), (R < 0).astype(float).where(R.notna())
    run = lambda x: sum(x.rolling(k).min() for k in range(1, 7)); f["up_run"], f["down_run"] = run(up), run(down)          # months in a row, at most six
    level = np.exp(np.log1p(R).fillna(0).cumsum()); f["from_high"] = level / level.rolling(n).max() - 1
    f["drawdown"] = pd.concat([(level.shift(k) / level.shift(k).rolling(n - k, min_periods=1).max() - 1) for k in range(n)]).groupby(level=0).min()
    f["vol6"], f[f"vol{n}"] = R.rolling(6).std(), R.rolling(n).std(); f["down_vol"] = np.sqrt((R.clip(upper=0) ** 2).rolling(n).mean())
    m = I["funds"]; mm = m.rolling(n).mean(); cov = R.mul(m, axis=0).rolling(n).mean() - R.rolling(n).mean().mul(mm, axis=0); f["beta"] = cov.div((m ** 2).rolling(n).mean() - mm ** 2, axis=0)
    f["resid"] = R.rolling(n).mean() - f["beta"].mul(mm, axis=0); bad = (m < 0).astype(float); f["in_falls"] = R.sub(m, axis=0).mul(bad, axis=0).rolling(n).sum().div(bad.rolling(n).sum().replace(0, np.nan), axis=0).where(R.rolling(n).count() == n)
    f["beats"] = R.gt(R.median(axis=1), axis=0).astype(float).where(R.notna()).rolling(n).mean(); f["age"] = R.notna().cumsum().clip(upper=60)
    return f


def eligible(f):
    """A full year of monthly returns and moving like a share fund (this also drops the flexible funds that hold mostly bonds)."""
    return f["r12"].notna() & (f["beta"] >= MIN_BETA)


def stack(f, I, ok, n=HISTORY):
    """Long table, one row per eligible fund and month: percentile of each feature inside its month, plus three market readings."""
    x = pd.DataFrame({k: v.where(ok).rank(axis=1, pct=True).stack(future_stack=True) for k, v in f.items()}); x = x[ok.stack(future_stack=True).reindex(x.index)].astype("float32").fillna(.5)
    m = np.log1p(I.reindex(ok.index)["hs300"]); mk = pd.DataFrame({"mkt3": m.rolling(3).sum(), f"mkt{n}": m.rolling(n).sum(), "spread": f["r3"].where(ok).std(axis=1)}); t = x.index.get_level_values(0)
    for k in mk: x[k] = mk[k].reindex(t).values.astype("float32")
    x.index.names = ["month", "code"]; return x


def forward(R, h, stopped):
    """Return over the next h months. After a fund has closed the money counts as cash; a live fund with a missing month has no answer."""
    L = np.log1p(R); last = R.apply(pd.Series.last_valid_index)
    for c in stopped: L.loc[L.index > last[c], c] = L.loc[L.index > last[c], c].fillna(0)
    return np.expm1(L.rolling(h).sum().shift(-h))


def percentile(F, ok): return F.where(ok).rank(axis=1, pct=True)          # 1 is the best eligible fund of that month
