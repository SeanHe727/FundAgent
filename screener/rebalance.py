"""How often to trade. Every rule starts from the same scores, so only the trading differs."""
import numpy as np, pandas as pd


def hold(score, R, k=100, every=1, offset=0, leave=None, drop=None, buy=.0015, sell=.005):
    """Net monthly return and the share replaced each month. Scores made at the end of month t are traded at once and earn the return of month t+1.
    Trades happen in the first month and then when (month number - offset) is a multiple of `every`; in between the weights drift.
    leave=None: back to equal parts of the k best. leave=300: a fund is sold only when it is no longer among the 300 best, and what is sold is spread over the best funds not yet held.
    drop=20 (the rule of Qlib's TopkDropout): held funds and the 20 best others are ranked together, and a held fund is sold only if it is among the last 20 of them. With both, a fund must fail both tests."""
    months = list(R.index); w = pd.Series(dtype=float); net, turn = {}, {}
    for n, t in enumerate(score.index):
        i = months.index(t)
        if i + 1 >= len(months): break
        bought = sold = 0.0
        if n == 0 or (n - offset) % every == 0:
            rank = score.loc[t].rank(ascending=False, method="first").dropna(); best = rank.sort_values().index
            if (leave is None and drop is None) or not len(w): new = pd.Series(1 / k, index=best[:k])
            else:
                held = set(w.index); poor = held if drop is None else set(sorted(list(held) + [c for c in best if c not in held][:drop + k - len(held)], key=lambda c: (rank.get(c, np.inf), c))[-drop:])
                keep = w[[c for c in w.index if c not in poor or (leave is not None and rank.get(c, np.inf) <= leave)]]; add = [c for c in best if c not in keep.index][:k - len(keep)]; new = pd.concat([keep, pd.Series((1 - keep.sum()) / max(1, len(add)), index=add)]); new = new / new.sum()
            d = new.sub(w, fill_value=0); bought, sold = d.clip(lower=0).sum(), -d.clip(upper=0).sum() if len(w) else 0.0; w = new
        g = R.loc[months[i + 1]].reindex(w.index).fillna(0); total = (w * g).sum(); net[months[i + 1]] = (1 - buy * bought - sell * sold) * (1 + total) - 1; turn[months[i + 1]] = sold; w = w * (1 + g); w = w / w.sum()
    return pd.Series(net), pd.Series(turn)


def spread(score, R, every, **kw):
    """The same rule started in each possible month: the choice of January or February must not decide the result."""
    return [hold(score, R, every=every, offset=o, **kw) for o in range(every)]
