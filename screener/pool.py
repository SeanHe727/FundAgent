"""The candidate list as a list, not as a portfolio: who is on it, how many are new, and how they do afterwards."""
import numpy as np, pandas as pd


def pool(score, size=100, leave=None):
    """Members each month. A fund joins by filling a free place in rank order and stays while it is among the `leave` best (default: size, that is a fresh list every month)."""
    leave = leave or size; held, out = [], {}
    for t in score.index:
        rank = score.loc[t].rank(ascending=False, method="first").dropna(); held = [c for c in held if rank.get(c, np.inf) <= leave]; have = set(held)
        held += [c for c in rank.sort_values().index if c not in have][:size - len(held)]; out[t] = held
    M = pd.DataFrame(False, index=score.index, columns=score.columns)
    for t, c in out.items(): M.loc[t, c] = True
    return M


def new_names(M): return (M & ~M.shift(1, fill_value=False)).sum(axis=1).iloc[1:].mean()
