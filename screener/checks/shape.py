"""Does a higher score pay inside a volatility band? The next-three-month return above the band's average, by place in the band: the 20 funds bought, then slices. And what the Rank IC promises against what the top earns."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q
from screener.checks.held import L, band, S, NAME, y3
from screener.matrix_eval import TRADE

CUT = [0, .05, .1, .2, .3, .5, .7, .8, .9, .95, 1.0001]; TAG = ["前5%", "5-10%", "10-20%", "20-30%", "30-50%", "50-70%", "70-80%", "80-90%", "90-95%", "后5%"]


def months(s, per):
    rows = []
    for t in band.loc[per[0]:min(per[1], "2025-08")].index:
        for k in range(1, 6):
            z = pd.DataFrame({"s": s.loc[t].where(band.loc[t] == k), "y": y3.loc[t]}).dropna(); e = z["y"] - z["y"].mean(); p = z["s"].rank(ascending=False, method="first"); g = pd.cut((p - 1) / len(z), CUT, right=False, labels=TAG); o = e.groupby(g, observed=False).mean().to_dict()
            rows.append({"t": t, "band": k, "n": len(z), "买的20只": e[p <= 20].mean(), "第21-60只": e[(p > 20) & (p <= 60)].mean(), "IC": z["s"].corr(z["y"], method="spearman"), "散开": z["y"].std(), "线性可得": z["s"].rank().corr(z["y"].rank()) * z["y"].std() * ((z["s"].rank() - .5) / len(z)).where(p <= 20).dropna().pipe(lambda q: ((q - .5) / 12 ** -.5).mean())} | o)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; out = {}
    for tag, pn in (("后", "主要"), ("前", "早期")):
        M = {NAME[e]: months(s, TRADE[tag]) for e, s in S.items()}; out[pn] = M; c = ["n", "IC", "散开", "线性可得", "买的20只", "第21-60只", *TAG]; print("\n##", pn, "每季，%（IC 除外）"); T = pd.DataFrame({k: m[c].mean() for k, m in M.items()}); T.loc[[x for x in T.index if x not in ("n", "IC")]] *= 100; print(T.round(3).to_string())
        for k, m in M.items():
            a = m.groupby("t")["买的20只"].mean(); b = m.groupby("t")["后5%"].mean(); print(k, "top 20, 95% range", np.round(np.array(Q.interval(a)) * 100, 2), "bottom 5%", np.round(np.array(Q.interval(b)) * 100, 2)); print("   by year", (a.groupby(a.index.year).mean() * 100).round(2).to_dict()); print("   by band", (m.groupby("band")["买的20只"].mean() * 100).round(2).to_dict(), "IC", m.groupby("band")["IC"].mean().round(3).to_dict())
    pd.to_pickle(out, "data/screener/random/shape.pkl")
