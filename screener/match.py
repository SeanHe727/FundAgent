"""Is the fund company good at what this fund holds? Told from net values only: a fund's industries are its exposures to ten industry indices, not its reported holdings.
screener/.venv/bin/python -W ignore -m screener.match build | signal | blends
For each fund: the other funds of the same company with another manager, each counted by how alike its industries are. Directions were fixed before looking: more and better is better."""
import re, sys
import numpy as np, pandas as pd
from . import company as K, compare as C, daily as Y, portfolio as Q, sources as S, style as ST
from .matrix_data import OUT
from .matrix_eval import TRADE, wide

FILE = S.HOME / "match.parquet"; NEW = {"同行业深度": "同公司、行业相近、不同经理的基金有几只", "同行业业绩": "这些基金近三年扣掉市场和行业后的收益", "全公司业绩": "同公司所有其他经理的基金近三年扣掉市场和行业后的收益，不看行业", "外公司同行业": "其他公司行业相近的基金同期扣掉市场和行业后的收益（对照）", "行业专长": "同行业业绩减去外公司同行业", "行业拥挤": "其他公司行业相近的基金有几只（对照）"}


def build():
    from .extra import spells
    R, *_ = C.load(); months = list(R.index); D, m, wrong = Y.load(); Z = ST.look(D, ST.drivers(D.index), months, wrong); sec = sorted(k for k in Z if re.fullmatch(r"x_s\d\d", k)); band = wide(pd.read_parquet(OUT / "labels.parquet")["band"]); A, own = pd.read_pickle(K.FILE); cid = own.id
    E = np.stack([Z[k].reindex(index=R.index, columns=R.columns).values for k in sec], 2); alpha = Z["x_own"].reindex(index=R.index, columns=R.columns) * 245; past = pd.concat([alpha, alpha.shift(12), alpha.shift(24)]).groupby(level=0).mean().reindex(R.index)          # three years, each from its own 245 days
    P = spells(pd.read_parquet(S.HOME / "managers.parquet")); P["end"] = P.end.fillna(pd.Timestamp("2100-01-01")); P = P[P.code.isin(R.columns)]; col = {c: i for i, c in enumerate(R.columns)}; pid = {p: i for i, p in enumerate(P.id.unique())}; out = []
    for i, at in enumerate(months):
        if at < pd.Timestamp("2015-12-01") or at not in band.index: continue
        ok = np.flatnonzero(~np.isnan(E[i]).any(axis=1) & past.iloc[i].notna().values & cid.reindex(R.columns).notna().values); c = R.columns[ok]; x = E[i, ok]; x = (x - x.mean(0)) / x.std(0); x = x / np.linalg.norm(x, axis=1, keepdims=True); co = pd.factorize(cid[c])[0]; a = past.iloc[i].values[ok]; a = a - a.mean()
        w = P[(P.start <= at) & (P.end > at)]; H = np.zeros((len(R.columns), len(pid)), dtype="float32"); H[w.code.map(col), w.id.map(pid)] = 1; H = H[ok]; sim = np.clip((x @ x.T - .5) / .5, 0, None); shared = H @ H.T > 0; same = co[:, None] == co[None]; mine, other = sim * (same & ~shared), sim * (~same & ~shared); whole = (same & ~shared).astype(float)
        f = lambda W, k: W @ a / (W.sum(1) + k); d = pd.DataFrame({"同行业深度": mine.sum(1), "同行业业绩": np.where(mine.sum(1) > 0, f(mine, 1), np.nan), "全公司业绩": np.where(whole.sum(1) > 0, f(whole, 3), np.nan), "外公司同行业": f(other, 3), "行业拥挤": other.sum(1)}, index=pd.MultiIndex.from_product([[at], c], names=["t", "code"])); d["行业专长"] = np.where(mine.sum(1) > 0, (mine @ a - mine.sum(1) * d["外公司同行业"].values) / (mine.sum(1) + 1), np.nan); out.append(d)
    M = pd.concat(out); M.to_parquet(FILE); print(M.shape); print(M.describe().round(3).to_string())


def table(only=None):
    """Places inside a month and band, together with the earlier company measures and the four-way score."""
    M = K.marks(); X = pd.read_parquet(FILE).join(M[["band"]], how="right"); g = X.groupby(["t", "band"]); T = M.join(pd.DataFrame({k: g[k].rank(pct=True) for k in NEW}))
    s = wide(pd.read_parquet(__import__("screener.targets", fromlist=["path"]).path("档内排名", "四路等权"))["score"]).stack().rename("s"); s.index.names = ["t", "code"]; T = T.join(s); T["四路"] = T.groupby(["t", "band"]).s.rank(pct=True); return T.drop(columns="s")


def left(d, k, ctl):
    """Rank IC inside month and band after the controls are taken out of the measure."""
    r = d[[k, "y", *ctl]].dropna(); g = [r.index.get_level_values(0), d.loc[r.index, "band"]]; r = r.groupby(g).rank(pct=True); r = r - r.groupby(g).transform("mean"); a = r[k]
    for c in ctl: a = a - (a * r[c]).groupby(g).transform("sum") / (r[c] ** 2).groupby(g).transform("sum") * r[c]
    return pd.DataFrame({"a": a, "y": r.y}).groupby(g).corr().iloc[0::2]["y"].droplevel(2).unstack()


def signal():
    T = table(); y = wide(pd.read_parquet(OUT / "labels.parquet")["return"]).stack().rename("y"); y.index.names = ["t", "code"]; T = T.join(y).dropna(subset=["y"]); t = T.index.get_level_values(0); rows = []
    J = [(k, []) for k in (*NEW, "依赖明星", "经理数", "四路")] + [("依赖明星", ["经理数"]), ("经理数", ["依赖明星"]), ("同行业业绩", ["全公司业绩"]), ("同行业业绩", ["外公司同行业"]), ("同行业深度", ["经理数"]), ("同行业深度", ["行业拥挤"]), ("同行业深度", ["行业拥挤", "经理数"]), ("依赖明星", ["四路"]), ("经理数", ["四路"]), ("同行业业绩", ["四路"]), ("行业专长", ["四路"]), ("同行业深度", ["四路"])]
    for pn, a, b in (("2016-2018", "2015-12", "2018-10"), ("2019-2025.11", "2018-12", "2025-08"), ("2019-2021", "2018-12", "2021-11"), ("2022-2025.11", "2021-12", "2025-08")):
        d = T[(t >= pd.Timestamp(a)) & (t < pd.Timestamp(b) + pd.DateOffset(months=1))]
        for k, ctl in J: p = left(d, k, ctl); h, l = p[[4, 5]].mean(axis=1), p[[1, 2, 3]].mean(axis=1); q = Q.interval(h); rows.append({"时间": pn, "指标": k, "扣掉": "、".join(ctl), "高波动 IC": h.mean(), "下限": q[0], "上限": q[1], "低波动 IC": l.mean()})
    F = pd.DataFrame(rows); F.to_pickle(S.HOME / "match_signal.pkl"); pd.options.display.unicode.east_asian_width = True; pd.options.display.width = 200; print(F.round(3).to_string())


def blends():
    """Scores for match_run.py: the four-way place and the company places in equal parts, and the company places alone."""
    T = table(); c = ["依赖明星", "经理数", "同行业深度"]; B = pd.DataFrame({"四路": T["四路"], "公司三项": T[c].mean(axis=1)}); [B.__setitem__(f"四路加{k}", (T["四路"] + T[k]) / 2) for k in c]; B["四路加公司三项"] = (B["四路"] + B["公司三项"]) / 2; B["同行业深度"] = T["同行业深度"]; B[T.band >= 4].dropna(subset=["四路"]).to_parquet(S.HOME / "match_scores.parquet"); print(B[T.band >= 4].isna().mean())


if __name__ == "__main__": {"build": build, "signal": signal, "blends": blends}[sys.argv[1]]()
