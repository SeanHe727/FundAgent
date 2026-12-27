"""Where the Rank IC comes from: style part and own part of the outcome, kinds of funds, months, chance."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import compare as C, daily as Y, features as F, style as ST, matrix_data as MD
from screener.matrix_eval import wide, scores
L = pd.read_parquet(MD.OUT / "labels.parquet"); S = scores(L); R, I, f, closed, x, _ = C.load(); D, m, wrong = Y.load(); y = wide(L["return"]).loc["2015-12":"2025-08"]
use = {"六因子": S["E01"], "四路等权": S["E59"], "LightGBM": S["E52"], "过去6月收益": F.back(R, 6), "过去12月收益": F.back(R, 12), "低波动": -wide(L["return"]).pipe(lambda z: Y.look(D, m, list(z.index[z.index >= "2015-12"]), wrong)["d_vol"])}
Z = ST.look(D, ST.drivers(D.index), list(y.index)); X = ["x_mkt", "x_mid", "x_small", "x_growth"] + [k for k in Z if k.startswith("x_s8") or k.startswith("x_s9")]; print(X)
sty, own, sh = {}, {}, {}
for t in y.index:
    A = pd.DataFrame({k: Z[k].loc[t].reindex(y.columns) for k in X}).where(y.loc[t].notna()).dropna(); v = y.loc[t, A.index]; G = np.column_stack([np.ones(len(A)), A.values]); b = np.linalg.lstsq(G, v.values, rcond=None)[0]; p = pd.Series(G @ b, A.index); sty[t], own[t], sh[t] = p, v - p, p.var() / v.var()
sty, own = (pd.DataFrame(z).T.reindex(columns=y.columns) for z in (sty, own)); sh = pd.Series(sh)
def ic(s, o, m=None):
    s = s.reindex(index=o.index, columns=o.columns); g = s.notna() & o.notna() & (True if m is None else m); return s.where(g).rank(axis=1).corrwith(o.where(g).rank(axis=1), axis=1)
per = {"早期": slice("2015-12", "2018-11"), "主要": slice("2018-12", "2025-08")}; rng = np.random.default_rng(0)
def ci(a, k=6):
    a = a.dropna().values; n = len(a); q = [a[(rng.integers(0, n, -(-n // k))[:, None] + np.arange(k)).ravel()[:n] % n].mean() for _ in range(4000)]; return f"{a.mean():+.3f} [{np.quantile(q, .025):+.3f},{np.quantile(q, .975):+.3f}]"
print("style share of outcome spread", {p: round(sh.loc[z].mean(), 2) for p, z in per.items()}); M = {}
for k, s in use.items():
    for w, o in (("全部", y), ("风格部分", sty), ("基金自己", own)): M[k, w] = ic(s, o); print(k, w, {p: ci(M[k, w].loc[z]) for p, z in per.items()})
r6 = np.log1p(R).rolling(6).sum(); prev = {}
print("does the style that led the last 3 months lead the next 3: "); a = {t: sty.loc[t].corr(F.back(R, 3).loc[t].reindex(y.columns), method="spearman") for t in y.index}; print({p: ci(pd.Series(a).loc[z]) for p, z in per.items()})
print("\nkinds of funds"); age = R.notna().cumsum().reindex(y.index)[y.columns]; ty = f.type.reindex(y.columns); nm = f.name.reindex(y.columns) if "name" in f else None; vol = -use["低波动"].reindex(index=y.index, columns=y.columns); vr = vol.where(y.notna()).rank(axis=1, pct=True)
col = lambda b: pd.DataFrame(np.broadcast_to(b.values, y.shape), y.index, y.columns); q = pd.Series(f["name"].reindex(y.columns)).str.contains("量化|增强|多因子")
G = {"历史不足5年": age < 60, "历史5年以上": age >= 60, "普通股票型": col(ty == "股票型"), "偏股混合": col(ty == "混合型-偏股"), "灵活配置": col(ty == "混合型-灵活"), "名字带量化": col(q.fillna(False)), "波动低一半": vr <= .5, "波动高一半": vr > .5}
for g, k in G.items(): print(g, {p: (round((k & y.notna()).loc[z].sum().sum() / y.notna().loc[z].sum().sum(), 2), round(ic(use["六因子"], y, k & y.notna()).loc[z].mean(), 3), round(ic(use["四路等权"], y, k & y.notna()).loc[z].mean(), 3)) for p, z in per.items()})
print("\nthree separate sets of quarters"); [print(i, {p: (round(M["六因子", "全部"].loc[z].iloc[i::3].mean(), 3), round(M["四路等权", "全部"].loc[z].iloc[i::3].mean(), 3)) for p, z in per.items()}) for i in range(3)]
T = pd.DataFrame(M); T["风格占比"] = sh; T.to_pickle("data/screener/stage1/ic.pkl"); print(T.groupby(T.index.year).mean().round(2).T.to_string())
