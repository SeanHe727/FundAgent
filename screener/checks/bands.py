"""Rank IC inside each of the five volatility bands, by what the market did in the same three months (known only afterwards), early against main period."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener.matrix_eval import wide, scores
from screener.matrix_data import OUT
L = pd.read_parquet(OUT / "labels.parquet"); S = scores(L); y, band = wide(L["return"]).loc["2015-12":"2025-08"], wide(L["band"]).loc["2015-12":"2025-08"]; mk = y.mean(axis=1); rng = np.random.default_rng(0)
per = {"早期": y.index < "2018-12", "主要": y.index >= "2018-12"}; names = dict(zip(sorted(np.unique(band.values[~np.isnan(band.values)])), ["低", "中低", "中", "中高", "高"])); own = pd.read_pickle("data/screener/stage1/ic.pkl")
def ic(s, m): s = s.reindex(index=y.index, columns=y.columns); g = s.notna() & y.notna() & m; return s.where(g).rank(axis=1).corrwith(y.where(g).rank(axis=1), axis=1)
def ci(a, k=6):
    a = a.values; n = len(a); q = [np.nanmean(a[(rng.integers(0, n, -(-n // k))[:, None] + np.arange(k)).ravel()[:n] % n]) for _ in range(3000)]; return f"{np.nanmean(a):+.3f} [{np.quantile(q, .025):+.3f},{np.quantile(q, .975):+.3f}]"
six = pd.cut(mk, [-1, -.1, -.05, 0, .05, .1, 9], labels=["跌超10%", "跌5-10%", "跌0-5%", "涨0-5%", "涨5-10%", "涨超10%"]); two = pd.Series(np.where(mk > .05, "涨超5%", "其他"), y.index); out = {}
print("bands", names, "average volatility order check: spread of outcome by band", {n: round(y.where(band == b).std(axis=1).mean(), 3) for b, n in names.items()})
for k, e in (("六因子", "E01"), ("四路等权", "E59"), ("LightGBM", "E52")):
    T = pd.DataFrame({"全部": ic(S[e], band.notna())} | {n: ic(S[e], band == b) for b, n in names.items()}); T["档内平均"] = T[list(names.values())].mean(axis=1); T["扣风格"] = own[k, "基金自己"]; out[k] = T; print("\n##", k)
    for p, m in per.items():
        print(p, {c: ci(T.loc[m, c]) for c in ("全部", "档内平均")}, "months inside bands above 0", round((T.loc[m, "档内平均"] > 0).mean(), 2)); g = T[m].groupby(six[m], observed=False).mean(); g.insert(0, "月数", six[m].value_counts().reindex(g.index)); print(g.round(3).to_string()); g = T[m].groupby(two[m]).mean(); g.insert(0, "月数", two[m].value_counts()); print(g.round(3).to_string())
    print(T.groupby(T.index.year)[["全部", "档内平均", "扣风格"]].mean().round(3).T.to_string())
    e_, m_ = (T[z]["全部"].groupby(two[z]).mean() for z in per.values()); we, wm = (two[z].value_counts(normalize=True) for z in per.values()); print("drop", round(T[per["早期"]]["全部"].mean() - T[per["主要"]]["全部"].mean(), 3), "of it from more rising months (at main-period IC)", round(((we - wm) * m_).sum(), 3), "(at early IC)", round(((we - wm) * e_).sum(), 3))
pd.concat(out, axis=1).assign(市场=mk).to_pickle("data/screener/stage1/bands.pkl")
