"""Every input on its own: Rank IC inside the volatility bands, by year and by market. The market of the next three months is known only afterwards (diagnosis); that of the past is known in time."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q
from screener.matrix_data import OUT
from screener.matrix_eval import wide
L = pd.read_parquet(OUT / "labels.parquet"); X = pd.read_parquet(OUT / "inputs_24.parquet"); same = [c for c in X if X[c].groupby(level=0).nunique().max() == 1]; print("the same for all funds of a month:", same)
F = X.drop(columns=same).join(L[["return", "band"]]).dropna(); F["six"] = L["人工六因子"]; F = F.join(pd.read_parquet(OUT / "24_档内排名_三模型等权.parquet")["score"].rename("three")); names = [c for c in F if c not in ("return", "band")]
def month(d): g = d.groupby("band"); r = g[names + ["return"]].rank(); r = r - r.groupby(d.band).transform("mean"); parts = {b: r.loc[i, names].mul(r.loc[i, "return"], axis=0).sum() / np.sqrt((r.loc[i, names] ** 2).sum() * (r.loc[i, "return"] ** 2).sum()) for b, i in g.groups.items()}; return pd.DataFrame(parts).mean(axis=1)
IC = pd.DataFrame({t: month(d) for t, d in F.groupby(level=0)}).T; W = pd.DataFrame({t: d[names].rank().corrwith(d["return"].rank()) for t, d in F.groupby(level=0)}).T
nxt = L["return"].groupby(level=0).mean(); past = X.assign(r=L["return"])["mkt3"].groupby(level=0).first(); R = pd.read_parquet("data/screener/returns.parquet"); ok = wide(L["人工六因子"]).notna(); lr = np.log1p(R).rolling(3).sum(); back = lr.reindex(ok.index)[ok.columns].where(ok).mean(axis=1)
M = pd.DataFrame({"past": back, "next": nxt, "mkt24": X["mkt24"].groupby(level=0).first(), "spread": X["spread"].groupby(level=0).first()}).loc[IC.index]; state = pd.Series(np.select([(M.past < 0) & (M.next < 0), (M.past >= 0) & (M.next >= 0), (M.past >= 0) & (M.next < 0)], ["持续下跌", "持续上涨", "上涨后回落"], "下跌后反弹"), IC.index)
pd.to_pickle(dict(ic=IC, whole=W, market=M, state=state), "data/screener/stage1/inputs.pkl")
P = {"全部": slice(None), "早期": slice("2015-12", "2018-11"), "主要": slice("2018-12", "2025-08"), "2011-2015": slice(None, "2015-11")}; pd.options.display.width = 280; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True
T = pd.DataFrame({k: IC.loc[p].mean() for k, p in P.items()}); s = np.sign(T["全部"]); Yr = IC.groupby(IC.index.year).mean(); T["同号年份"] = (np.sign(Yr) == s).mean(); T["同号月份"] = (np.sign(IC) == s).mean(); lo = {c: Q.interval(IC.loc[P["主要"], c]) for c in IC}; T["主要低"], T["主要高"] = [pd.Series({c: v[i] for c, v in lo.items()}) for i in (0, 1)]
for k in ("持续下跌", "持续上涨", "上涨后回落", "下跌后反弹"): T[k] = IC.loc[P["主要"]][state.loc[P["主要"]] == k].mean()
print(state.loc[P["主要"]].value_counts().to_dict(), state.loc[P["早期"]].value_counts().to_dict()); print(T.sort_values("主要").round(3).to_string()); print("\nwhole pool, main, by state"); print(W.loc[P["主要"]].groupby(state).mean()[["six", "three"]].round(3).to_string(), "\nearly\n", W.loc[P["早期"]].groupby(state).mean()[["six", "three"]].round(3).to_string())
print("\nknown in time: IC when the past 3 months fell less when they rose, all months from 2015-12"); z = IC.loc["2015-12":]; dn = M.past.loc[z.index] < 0; d = pd.DataFrame({"fell": z[dn].mean(), "rose": z[~dn].mean()}); d["diff"] = d.fell - d.rose
rng = np.random.default_rng(1); n = len(z); i = (rng.integers(0, n, (2000, n // 6 + 1))[:, :, None] + np.arange(6)).reshape(2000, -1)[:, :n] % n; v, w = z.values, dn.values.astype(float); bs = np.array([(v[j] * w[j][:, None]).sum(0) / w[j].sum() - (v[j] * (1 - w[j])[:, None]).sum(0) / (1 - w[j]).sum() for j in i]); d["low"], d["high"] = np.quantile(bs, [.025, .975], axis=0); print(int(dn.sum()), "months fell"); print(d.sort_values("diff").round(3).to_string())
for c in ("six", "three"): print(c, "rank correlation of its IC (whole pool) with", {k: round(W[c].loc["2015-12":].corr(M[k].loc["2015-12":], method="spearman"), 2) for k in M})
