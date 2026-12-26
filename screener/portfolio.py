"""S1: every month hold the picked funds in equal parts. Fees are taken from what is really bought and sold."""
import numpy as np, pandas as pd


def run(pick, R, buy=.0015, sell=.005):
    """Net monthly return and the share replaced. Picks made at the end of month t earn the return of month t+1. A closed fund's money is cash until the next month end."""
    months = list(R.index); old = pd.Series(dtype=float); net, turn = {}, {}
    for t in pick.index:
        i = months.index(t)
        if i + 1 >= len(months): break
        codes = pick.columns[pick.loc[t].values]; new = pd.Series(1 / len(codes), index=codes); d = new.sub(old, fill_value=0)
        bought, sold = d.clip(lower=0).sum(), -d.clip(upper=0).sum(); fee = buy * bought + (sell * sold if len(old) else 0)
        r = R.loc[months[i + 1]].reindex(codes).fillna(0); g = (new * r).sum(); net[months[i + 1]] = (1 - fee) * (1 + g) - 1; turn[months[i + 1]] = bought if len(old) else np.nan
        old = new * (1 + r); old = old / old.sum()
    return pd.Series(net), pd.Series(turn)


def yearly(r): return (1 + r).prod() ** (12 / len(r)) - 1
def drawdown(r): v = pd.concat([pd.Series([1.0]), (1 + r).cumprod()]); return (v / v.cummax() - 1).min()


def interval(x, block=6, draws=3000, seed=1):
    """95% range of a mean over months, resampling blocks of months because neighbouring months overlap."""
    x = np.asarray(x.dropna()); n = len(x); g = np.random.default_rng(seed); s = g.integers(0, n, (draws, int(np.ceil(n / block)))); i = (s[:, :, None] + np.arange(block)) % n
    return tuple(np.percentile(x[i.reshape(draws, -1)[:, :n]].mean(axis=1), [2.5, 97.5]))
