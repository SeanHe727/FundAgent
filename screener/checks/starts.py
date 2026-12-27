"""Is the lead of the six factors an accident of the starting month? The same rule (at most 10 of 100 changed, best first, monthly returns, fees) started from each month, compared over the same later years."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener.checks.held import NAME, R, S, arr
from screener.matrix_data import OUT
BUY, SELL = .0015, .005; months = list(R.index)
def hold(score, start, drop=10, k=100):
    """Qlib's TopkDropout by hand: rank the held funds together with the best `drop` others; sell the held ones among the last `drop`, buy as many of the best others."""
    ts = [t for t in score.index if t >= start]; held = {}; out = {}; keep = {}
    for t in ts:
        s = score.loc[t].dropna().sort_values(ascending=False, kind="stable"); cash = 0
        if not held: new = list(s.index[:k]); held = {c: 1 / k for c in new}; cost = BUY
        else:
            last = [c for c in s.index if c in held] + [c for c in held if c not in s.index]; best = [c for c in s.index if c not in held][:drop]; both = [c for c in s.index if c in held or c in set(best)] + [c for c in held if c not in s.index]; sell = [c for c in last if c in set(both[-drop:])]; buy = best[:len(sell)]; tot = sum(held.values()); money = sum(held.pop(c) for c in sell); cost = money / tot * (BUY + SELL)
            for c in buy: held[c] = money / len(buy)
        keep[t] = set(held); n = months[months.index(t) + 1]; r = R.loc[n].reindex(list(held)).fillna(0); w = pd.Series(held); out[n] = (w * (1 + r)).sum() / w.sum() * (1 - cost) - 1; held = (w * (1 + r)).to_dict()
    return pd.Series(out), keep
if __name__ == "__main__":
    A = {e: arr(S[e]).loc["2018-12":"2025-10"] for e in ("E01", "T24")}; yr = lambda r: (1 + r).prod() ** (12 / len(r)) - 1; first = A["E01"].index[0]
    for e in A:
        r, keep = hold(A[e], first); H = pd.read_parquet(OUT.parent / f"held_daily_后_{e}.parquet").fillna(0); same = np.mean([len(keep[t] & {c[2:] for c, v in H[H.index > t].iloc[0].items() if v > 0}) for t in keep]); print(NAME[e], "by hand", round(yr(r), 4), "funds shared with Qlib's holdings", round(same, 1))
    starts = [t for t in A["E01"].index if t <= pd.Timestamp("2020-12-31")]; Z = {(e, t): hold(A[e], t)[0] for e in A for t in starts}; rows = []
    for t in starts: rows.append({"开始": t.strftime("%Y-%m")} | {f"{NAME[e]} {n}": yr(Z[e, t].loc[z]) for n, z in (("2021-2025", slice("2021-01", None)), ("2022-2025", slice("2022-01", None))) for e in A} | {f"{NAME[e]} 开始后24个月": yr(Z[e, t].iloc[:24]) for e in A})
    T = pd.DataFrame(rows).set_index("开始"); T.to_pickle("data/screener/stage1/starts.pkl"); pd.options.display.width = 220; pd.options.display.unicode.east_asian_width = True; print((T * 100).round(1).to_string())
    for n in ("2021-2025", "2022-2025", "开始后24个月"): d = T[f"人工六因子 {n}"] - T[f"{NAME['T24']} {n}"]; print(n, "six less three models: mean", round(d.mean(), 4), "min", round(d.min(), 4), "max", round(d.max(), 4), "share above 0", round((d > 0).mean(), 2))
