"""Two questions instead of one: who does better on the days the market rises, and who on the days it falls, over the next three months? For the three calmer bands.
screener/.venv/bin/python -W ignore -m screener.updown labels | scores | signal          training: targets_train.py 上涨日 lgb ... in Qlib's environment
The market is the active fund index 930950. A label is a fund's mean daily return on those days, as a place inside its band; models, inputs and refits are the old ones."""
import sys
import numpy as np, pandas as pd
from . import daily as Y, portfolio as Q, sources as S
from .matrix_data import OUT, qlib
from .matrix_eval import wide
from .match import left
from .targets import path

FILE, NAMES = S.HOME / "updown_scores.parquet", ["四路", "三模型", "历史双捕获率", "只看上涨模型", "只看下跌模型", "两路模型"]; EIGHT = ["两路模型", "八路（原六因子）", "八路（六因子拆开）", "八路（两边取较低名次）"]


def labels():
    L = pd.read_parquet(OUT / "labels.parquet"); y, band = wide(L["return"]), wide(L["band"]); D, m, wrong = Y.load(); D = D.reindex(columns=y.columns); k = S.index("930950").pct_change(fill_method=None).reindex(D.index); U, V = {}, {}; months = pd.DatetimeIndex(y.index); n = []
    for i, t in enumerate(months):
        if y.loc[t].notna().sum() == 0: continue
        e = months[i + 3] if i + 3 < len(months) else None
        if e is None: continue
        w, q = D.loc[(D.index > t) & (D.index <= e)], k[(k.index > t) & (k.index <= e)]; up, dn = w[(q > 0).values], w[(q < 0).values]; n.append((len(up), len(dn))); f = lambda z: z.mean().where(z.notna().mean() >= .8); U[t], V[t] = f(up), f(dn)
    place = lambda z: (lambda z: sum(z.where(band.reindex(z.index) == b).rank(axis=1, pct=True).fillna(0) for b in range(1, 6)).where(z.notna() & y.reindex(z.index).notna() & band.reindex(z.index).notna()))(pd.DataFrame(z).T); T = pd.read_parquet(OUT / "targets.parquet")
    for name, z in (("上涨日", U), ("下跌日", V)): T[name] = qlib(place(z).stack()).reindex(T.index)
    n = pd.DataFrame(n, columns=["up", "down"]); print("days a window", n.describe().loc[["min", "mean", "max"]].round(1).to_dict(), "\nmissing where the return is known", T.loc[L["return"].notna(), ["上涨日", "下跌日"]].isna().mean().round(4).to_dict()); d = T[["上涨日", "下跌日", "档内排名"]].dropna(); print("rank correlation inside a month\n", d.groupby(level=0).apply(lambda x: x.corr()).groupby(level=1).mean().round(2).to_string()); T.to_parquet(OUT / "targets.parquet")


def scores():
    even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std"); band = wide(pd.read_parquet(OUT / "labels.parquet")["band"]).stack(); band.index.names = ["t", "code"]; long = lambda s: wide(s).stack().rename_axis(["t", "code"]); B = pd.DataFrame({"band": band})
    for n, t in (("只看上涨模型", "上涨日"), ("只看下跌模型", "下跌日")): B[n] = long(pd.DataFrame({m: even(pd.read_parquet(path(t, m))["score"]) for m in ("lgb", "forest", "ridge")}).mean(axis=1))
    B["四路"], B["三模型"] = long(pd.read_parquet(path("档内排名", "四路等权"))["score"]), long(pd.read_parquet(path("档内排名", "三模型等权"))["score"]); P = pd.read_parquet(S.HOME / "five_all.parquet"); B["历史双捕获率"] = (P["上涨捕获率"] + P["下跌捕获率"]) / 2; B = B.dropna()
    for n in B.columns[1:]: B[n] = B.groupby(["t", "band"])[n].rank(pct=True)
    B["两路模型"] = (B["只看上涨模型"] + B["只看下跌模型"]) / 2; B[["band", *NAMES]].to_parquet(FILE); print(B[B.band <= 3][NAMES].corr("spearman").round(2).to_string())


def eight():
    """Four ways for each side, blended inside the side first and then across the two. The hand-made score is three return factors and three risk factors: 原六因子 puts all six in both sides, 拆开 gives the return half to rising days and the risk half to falling days."""
    even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std"); L = pd.read_parquet(OUT / "labels.parquet"); I = pd.read_parquet(OUT / "inputs_12.parquet"); I = I[["r3", "r6", "r12", "vol12", "drawdown", "in_falls"]].astype("float64"); I.index = L.index if I.index.equals(L.index) else I.index; gain, risk = I.r3 + I.r6 + I.r12, I.drawdown + I.in_falls - I.vol12; print("same six factors as before", float((gain + risk - L["人工六因子"]).abs().max()))
    hand = {"原": (L["人工六因子"], L["人工六因子"]), "拆": (gain, risk)}; long = lambda s: wide(s).stack().rename_axis(["t", "code"]); B = pd.read_parquet(FILE)[["band", "四路"]]
    for h, two in hand.items():
        for side, t, x in (("上涨", "上涨日", two[0]), ("下跌", "下跌日", two[1])): M = pd.DataFrame({m: even(pd.read_parquet(path(t, m))["score"]) for m in ("lgb", "forest", "ridge")}); M["hand"] = even(x.reindex(M.index)); B[f"{side}四路{h}"] = long(M.mean(axis=1)).reindex(B.index)
    for n in B.columns[2:]: B[n] = B.groupby(["t", "band"])[n].rank(pct=True)
    B["八路（原六因子）"], B["八路（六因子拆开）"] = (B["上涨四路原"] + B["下跌四路原"]) / 2, (B["上涨四路拆"] + B["下跌四路拆"]) / 2; B["八路（两边取较低名次）"] = B[["上涨四路原", "下跌四路原"]].min(axis=1); B = B.join(pd.read_parquet(FILE)["两路模型"]); B.to_parquet(S.HOME / "eight_scores.parquet"); print("missing", int(B.isna().sum().sum())); print(B[B.band <= 3].groupby(["t", "band"]).corr("spearman").groupby(level=2).mean().round(2).to_string())


def signal(file=FILE, names=NAMES, to="updown_signal.pkl"):
    B = pd.read_parquet(file); L = pd.read_parquet(OUT / "labels.parquet"); T = pd.read_parquet(OUT / "targets.parquet"); long = lambda s: wide(s).stack().rename_axis(["t", "code"]); X = B.join(pd.DataFrame({"y": long(L["return"]), "up": long(T["上涨日"]), "dn": long(T["下跌日"])})).dropna(); X["place"] = X.groupby(["t", "band"]).y.rank(pct=True); X["e"] = X.y - X.groupby(["t", "band"]).y.transform("mean"); t = X.index.get_level_values(0); rows = []
    for pn, a, b in (("2016-2018.11", "2015-12", "2018-10"), ("2019-2025.11", "2018-12", "2025-08"), ("2019-2021", "2018-12", "2021-11"), ("2022-2025.11", "2021-12", "2025-08")):
        d = X[(t >= pd.Timestamp(a)) & (t < pd.Timestamp(b) + pd.DateOffset(months=1)) & (X.band <= 3)]
        for n in names: p = left(d, n, []).mean(axis=1); lo, hi = Q.interval(p); w = d[d.groupby(["t", "band"])[n].rank(ascending=False, method="first") <= 20]; f = lambda c: left(d.assign(y=d[c]), n, []).mean(axis=1).mean(); rows.append({"时间": pn, "方法": n, "Rank IC": p.mean(), "IC下限": lo, "IC上限": hi, "对上涨日表现的IC": f("up"), "对下跌日表现的IC": f("dn"), "名单季度超额": w.groupby("t").e.mean().mean(), "进前25%": (w.place > .75).mean(), "进后25%": (w.place <= .25).mean()})
    F = pd.DataFrame(rows); F.to_pickle(S.HOME / to); pd.options.display.unicode.east_asian_width = True; pd.options.display.width = 200; print(F.round(3).to_string())


if __name__ == "__main__": {"labels": labels, "scores": scores, "signal": signal, "eight": eight, "eight_signal": lambda: signal(S.HOME / "eight_scores.parquet", ["四路", "上涨四路原", "下跌四路原", "上涨四路拆", "下跌四路拆", *EIGHT], "eight_signal.pkl")}[sys.argv[1]]()
