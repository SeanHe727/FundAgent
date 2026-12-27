"""Three checks: closed-fund coverage, inputs rebuilt from data cut at that month, returns and Rank IC rebuilt from the second data source."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import compare as C, daily as Y, features as F, sources as S, matrix_data as MD
from screener.panel import base
W = lambda s: s.unstack().pipe(lambda t: t.set_axis([c[2:] for c in t.columns], axis=1))
R, I, f, closed, x, ok12 = C.load(); D, m, wrong = Y.load(); L = pd.read_parquet(MD.OUT / "labels.parquet"); ok = W(L["人工六因子"]).notna(); y = W(L["return"]); six = W(L["人工六因子"])
print("== 1. share of the pool that was on a rating list within the year around, by name without share class")
snap = {}
for n in (2, 3, 4):
    for g in sorted((S.RAW / "rating").glob(f"{n}_20*.gz")): snap.setdefault(g.name[2:6], set()).update(base(a) for _, a in S.rating(n, g.name[2:12])); snap.setdefault(g.name[2:6] + "c", set()).update(c for c, _ in S.rating(n, g.name[2:12]))
for yr in range(2015, 2023):
    p = ok.loc[f"{yr}-12"].iloc[0]; p = list(p.index[p]); s = snap[str(yr)]; sc = snap[f"{yr}c"]; g = [c for c in p if c in closed or f.type[c] == "已清盘"]; print(yr, len(p), "on list", round(np.mean([c in sc or f.base[c] in s for c in p]), 3), "later closed in pool", len(g))
print("== 2. inputs rebuilt from data that ends at the month itself")
q = {n: pd.read_parquet(MD.OUT / f"inputs_{n}.parquet") for n in (6, 12, 24)}
for t in map(pd.Timestamp, ("2015-12-31", "2017-06-30", "2018-11-30", "2020-06-30", "2023-09-28", "2025-08-29")):
    Rt, It = R[:t], I[:t]; xt = F.features(Rt, It); okt = F.eligible(xt) & F.back(Rt, 24).notna(); Dt = D[:t]
    s = C.M.RULES["V4 多因子评分"](F.stack(xt, It, okt)).loc[t]; o = six.loc[t].dropna(); row = [t.date(), len(o), set(s.index) == set(o.index), float((s.reindex(o.index) - o).abs().max())]
    for n in (6, 12, 24):
        X = MD.inputs(Rt.iloc[-40:], It.iloc[-40:], Dt, m[:t], wrong[:t].iloc[-40:], okt.iloc[-40:], n); a = X.loc[[t]].droplevel(0); b = q[n].loc[t]; b.index = b.index.str[2:]; row.append(float((a.reindex(b.index) - b[a.columns]).abs().max().max()))
    print(row, flush=True)
print("== 3. outcome and Rank IC from the other data source (daily, Sina) against the monthly table (Eastmoney)")
lev = np.log1p(D).cumsum(); at = D.index.searchsorted(R.index, side="right") - 1; ends = pd.Series(at, R.index); P = lambda a, b: np.expm1(np.log1p(D.iloc[a + 1:b + 1]).sum(min_count=1))
out = []
for i, t in enumerate(R.index):
    if t < pd.Timestamp("2015-12") or t > pd.Timestamp("2025-08-31"): continue
    c = ok.columns[ok.loc[t]]; a, b = at[i], at[i + 3]; r = P(a, b).reindex(c); late = P(a + 5, b).reindex(c); nxt = P(a + 5, min(b + 5, len(D) - 1)).reindex(c); o = y.loc[t, c]; s = six.loc[t, c]; past = P(at[i] - 122, at[i]).reindex(c); g = lambda u, v: u.corr(v, method="spearman")
    out.append((t, (r - o).abs().gt(.005).mean(), g(s, o), g(s, r), g(s, late), g(s, nxt), g(F.back(R, 6).loc[t, c], o), g(past, r)))
T = pd.DataFrame(out, columns=["t", "outcome differs >0.5pt", "IC six", "IC six, Sina outcome", "IC six, first 5 days skipped", "IC six, outcome 5 days later", "IC r6 Eastmoney", "IC r6 all Sina"]).set_index("t")
print(T.groupby(np.where(T.index < "2018-12", "early", "main")).mean().round(3).T.to_string())
