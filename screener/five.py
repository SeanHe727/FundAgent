"""One score from five sides, after Morningstar's old pillars, for the two wilder bands. Every weight and direction was fixed before any result was seen; nothing is trained.
screener/.venv/bin/python -W ignore -m screener.five build | signal         then match_run.py PART OF five, then -m screener.five_table
Price is left out: we have no past fees, and the net values already have them taken off. The other four weights are scaled up to 100. Industries come from net values, not from holdings."""
import re, sys
import numpy as np, pandas as pd
from . import company as K, compare as C, daily as Y, portfolio as Q, sources as S, style as ST
from .match import left
from .matrix_data import OUT
from .matrix_eval import wide
from .targets import path

FILE = S.HOME / "five_scores.parquet"
SIDE = {"公司": (.25, {"公司规模": 1, "经理人数": 1, "最大经理占比": -1}), "经理": (.25, {"从业时间": 1, "本基金任职时间": 1, "名下基金过往业绩": 1}), "策略": (.20, {"行业漂移": -1, "股票仓位变动": -1, "市场敏感度变化": -1}), "历史表现": (.20, {"三年同档超额": 1, "上涨捕获率": 1, "下跌捕获率": -1})}


def build():
    R, I, f, closed, x, ok = C.load(); months = list(R.index); L = pd.read_parquet(OUT / "labels.parquet"); band = wide(L["band"]); s, g = pd.read_pickle(S.HOME / "round4_extra/features.pkl"); A, own = pd.read_pickle(K.FILE); mk = I["funds"].reindex(R.index)
    D, m, wrong = Y.load(); Z = ST.look(D, ST.drivers(D.index), months, wrong); sec = sorted(k for k in Z if re.fullmatch(r"x_s\d\d", k)); drift = sum((Z[k] - Z[k].shift(12)).abs() for k in sec); b0 = band.reindex(index=R.index, columns=R.columns).shift(1)
    e = R.copy() * np.nan
    for k in range(1, 6): w = R.where(b0 == k); e = e.fillna(w.sub(w.mean(axis=1), axis=0))
    mean = lambda z: z.rolling(36, min_periods=5).mean(); up, dn = mk >= 0, mk < 0; cap = lambda w: mean(R.where(w, axis=0)) / mean(R.notna().astype(float).where(R.notna()).mul(mk, axis=0).where(w, axis=0)); beta = x["beta"].reindex(index=R.index, columns=R.columns)
    raw = {"从业时间": g["m_career"], "本基金任职时间": g["m_tenure"], "名下基金过往业绩": g["m_skill"], "行业漂移": drift, "股票仓位变动": s["s_stocksd"], "市场敏感度变化": (beta - beta.shift(12)).abs(), "三年同档超额": e.rolling(36, min_periods=12).mean(), "上涨捕获率": cap(up), "下跌捕获率": cap(dn)}
    T = pd.DataFrame({k: v.reindex(index=band.index, columns=band.columns).stack(future_stack=True) for k, v in raw.items()}); T.index.names = ["t", "code"]; T["band"] = band.stack(future_stack=True); T = T.dropna(subset=["band"]).join(A[["规模", "经理数", "依赖明星"]].set_axis(["公司规模", "经理人数", "最大经理占比"], axis=1)); T = T[T.index.get_level_values(0) >= "2015-12-01"]; print("missing\n", T.isna().mean().round(3).to_string())
    G = ["t", "band"]; P = {}
    for side, (w, parts) in SIDE.items():
        for k, d in parts.items(): r = T.groupby(G)[k].rank(pct=True); P[k] = (r if d > 0 else 1 - r).fillna(.5)
        P[side] = pd.concat([P[k] for k in parts], axis=1).mean(axis=1).groupby([T.index.get_level_values(0), T.band]).rank(pct=True)
    P = pd.DataFrame(P); P["五维"] = sum(w * P[k] for k, (w, _) in SIDE.items()) / sum(w for w, _ in SIDE.values()); q = wide(pd.read_parquet(path("档内排名", "四路等权"))["score"]).stack(); q.index.names = ["t", "code"]; P["band"] = T.band; P["四路"] = q.groupby([q.index.get_level_values(0), P.band.reindex(q.index)]).rank(pct=True).reindex(P.index); P["五维"] = P.groupby(G)["五维"].rank(pct=True); P["五维加四路"] = (P["五维"] + P["四路"]) / 2; P["公司三指标"] = P["公司"]; P.to_parquet(S.HOME / "five_all.parquet")
    P.loc[(P.band >= 4) & P["四路"].notna(), ["四路", "公司三指标", "五维", "五维加四路"]].to_parquet(FILE); print("correlation\n", P[P.band >= 4][[*SIDE, "五维", "四路"]].corr().round(2).to_string())


def signal():
    P = pd.read_parquet(S.HOME / "five_all.parquet"); y = wide(pd.read_parquet(OUT / "labels.parquet")["return"]).stack().rename("y"); y.index.names = ["t", "code"]; T = P.join(y).dropna(subset=["y", "四路"]); t = T.index.get_level_values(0); rows = []; names = [k for _, (_, p) in SIDE.items() for k in p] + [*SIDE, "五维", "四路", "五维加四路"]; T["place"] = T.groupby(["t", "band"]).y.rank(pct=True); T["e"] = T.y - T.groupby(["t", "band"]).y.transform("mean")
    for pn, a, b in (("2016-2018", "2015-12", "2018-10"), ("2019-2025.11", "2018-12", "2025-08"), ("2019-2021", "2018-12", "2021-11"), ("2022-2025.11", "2021-12", "2025-08")):
        d = T[(t >= pd.Timestamp(a)) & (t < pd.Timestamp(b) + pd.DateOffset(months=1))]
        for k in names: p = left(d, k, []); h = p[[4, 5]].mean(axis=1); lo, hi = Q.interval(h); w = d[(d.band >= 4)]; w = w[w.groupby(["t", "band"])[k].rank(ascending=False, method="first") <= 20]; ex = w.groupby("t").e.mean(); l2, h2 = Q.interval(ex); rows.append({"时间": pn, "指标": k, "高波动 IC": h.mean(), "IC下限": lo, "IC上限": hi, "低波动 IC": p[[1, 2, 3]].mean(axis=1).mean(), "名单季度超额": ex.mean(), "超额下限": l2, "超额上限": h2, "进前25%": (w.place > .75).mean(), "进后25%": (w.place <= .25).mean()})
    F = pd.DataFrame(rows); F.to_pickle(S.HOME / "five_signal.pkl"); pd.options.display.unicode.east_asian_width = True; pd.options.display.width = 220; print(F.round(3).to_string())


if __name__ == "__main__": {"build": build, "signal": signal}[sys.argv[1]]()
