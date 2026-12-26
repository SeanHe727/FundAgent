"""Walk forward in time: train on months whose outcome was complete by then, score the months that follow."""
import numpy as np, pandas as pd


def known(months, t, h):
    """Months whose h-month outcome is complete at month t."""
    i = list(months).index(t); return months[:max(0, i - h + 1)]


def walk(make, X, pct, months, first, last, h, every=3):
    """Scores for first..last. The model is refitted every `every` months; nothing after month t is used to score month t."""
    test = [m for m in months if first <= m <= last]; X = X.sort_index(); y = pct.stack().reindex(X.index); lev = X.index.get_level_values(0); out = []
    for i in range(0, len(test), every):
        train = lev.isin(known(months, test[i], h)) & y.notna().values; model = make().fit(X[train], y[train].values, lev[train])
        for m in test[i:i + every]:
            x = X.loc[[m]]; out.append(pd.Series(model.score(x), index=x.index))
    return pd.concat(out).unstack()


def top(score, k):
    """True for the k best funds of each month; ties are broken by code so that a run can be repeated."""
    return score.rank(axis=1, ascending=False, method="first") <= k


def hits(pick, pct, q):
    p = pct.reindex(index=pick.index, columns=pick.columns).where(pick); n = p.notna().sum(axis=1).astype(float); return (p > 1 - q).sum(axis=1) / n.where(n > 0)
