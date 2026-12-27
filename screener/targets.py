"""Stage 2: six prediction targets, everything else the same (24 months of inputs, the three models, equal weights).
python -m screener.targets labels | blend | lists | tables; training itself: screener/targets_train.py in Qlib's environment."""
import sys
import numpy as np, pandas as pd
from . import blend as B, compare as C, daily as Y, features as F, portfolio as Q, style as ST, walk as W
from .matrix_data import OUT, qlib
from .matrix_eval import EARLY, MAIN, TRADE, quality, wide

NEW = ("绝对收益", "超额收益", "扣风格收益", "档内排名"); TARGETS = ("绝对收益", "超额收益", "标准化", "百分位", "扣风格收益", "档内排名"); MODELS = {"lgb": "LightGBM", "forest": "随机森林", "ridge": "岭回归", "三模型等权": "三模型等权"}
PLAN = {f"T{1 + 4 * i + j:02d}": (t, m) for i, t in enumerate(TARGETS) for j, m in enumerate(MODELS)}; OLD = {("标准化", "lgb"): "E42", ("标准化", "forest"): "E43", ("标准化", "ridge"): "E44", ("标准化", "三模型等权"): "E46", ("百分位", "lgb"): "E52", ("百分位", "forest"): "E53", ("百分位", "ridge"): "E54", ("百分位", "三模型等权"): "E56"}


def left_over(y, Z):
    """Each month's outcome less what the exposures known at that month explain of it, by one regression over all funds of the month."""
    out = {}
    for t in y.index[y.notna().any(axis=1)]:
        A = pd.DataFrame({k: v.loc[t].reindex(y.columns) for k, v in Z.items()}).where(y.loc[t].notna()).dropna()
        if len(A) < 100: continue
        v, G = y.loc[t, A.index], np.column_stack([np.ones(len(A)), A.values]); out[t] = v - G @ np.linalg.lstsq(G, v.values, rcond=None)[0]
    return pd.DataFrame(out).T.reindex(index=y.index, columns=y.columns)


def labels():
    L = pd.read_parquet(OUT / "labels.parquet"); y, band = wide(L["return"]), wide(L["band"]); D, *_ = Y.load(); drivers = ST.drivers(D.index); Z = ST.look(D, drivers, list(y.index)); Z = {k: v for k, v in Z.items() if k in {f"x_{c}" for c in drivers}}; assert len(Z) == 14
    T = {"绝对收益": y, "超额收益": y.sub(y.mean(axis=1), axis=0), "扣风格收益": left_over(y, Z), "档内排名": sum(y.where(band == b).rank(axis=1, pct=True).fillna(0) for b in range(1, 6)).where(y.notna() & band.notna())}
    T = pd.DataFrame({k: qlib(v.stack()) for k, v in T.items()}).reindex(L.index); T.to_parquet(OUT / "targets.parquet"); print(T.describe().round(3).to_string(), "\nmissing where the return is known", T[L["return"].notna()].isna().mean().round(4).to_dict())
    r = pd.concat([T, L[["return", "标准化", "百分位"]]], axis=1).dropna(); print("rank correlation with the return inside a month\n", r.groupby(level=0).apply(lambda d: d.corr("spearman")["return"]).mean().round(3).to_string())


def path(t, m): return OUT / f"24_{t}_{m}.parquet"


def blend():
    even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std")
    for t in NEW:
        P = pd.DataFrame({m: pd.read_parquet(path(t, m))["score"] for m in ("lgb", "forest", "ridge")}); assert P.notna().all().all()
        P.apply(even).mean(axis=1).loc["2015-12":].rename("score").to_frame().to_parquet(path(t, "三模型等权")); P.mean(axis=1).loc["2015-12":].rename("score").to_frame().to_parquet(path(t, "原值平均"))
    P = pd.DataFrame({m: even(pd.read_parquet(path("百分位", m))["score"]) for m in ("lgb", "forest", "ridge")}).mean(axis=1).loc["2015-12":]; print("same blend as Qlib's for an old target, largest difference", float((P - pd.read_parquet(path("百分位", "三模型等权"))["score"]).abs().max()))


def ready(): return {e: wide(pd.read_parquet(path(t, m))["score"]) for e, (t, m) in PLAN.items()}


def order(L): band = wide(L["band"]); return lambda s: B.arrange(s.reindex_like(band).where(band.notna()), band, "hard")


def lists():
    arr = order(pd.read_parquet(OUT / "labels.parquet"))
    for e, s in ready().items():
        a = arr(s); a.columns = ["OF" + c for c in a]
        for tag, (u, v) in TRADE.items():
            z = a.loc[u:v]; assert (z.notna().sum(axis=1) >= 100).all()
            if PLAN[e] in OLD: assert z.equals(pd.read_parquet(OUT.parent / f"scores/{tag}_{OLD[PLAN[e]]}.parquet")), e          # already traded in the matrix
            else: z.to_parquet(OUT.parent / f"scores/{tag}_{e}.parquet")


if __name__ == "__main__":
    if sys.argv[1] == "tables": from .targets_tables import tables; tables()
    else: {"labels": labels, "blend": blend, "lists": lists}[sys.argv[1]]()
