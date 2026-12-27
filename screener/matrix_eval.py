"""The experiment matrix, part 3: the same measurements for all 61 settings. Run: python -m screener.matrix_eval lists | tables
lists: writes every setting's monthly order for Qlib's backtest (E01 ... E61, twice: 后 from 2018-12, 前 for 2015-12 to 2018-10).
tables: list quality three months later, RankIC, differences from the paired setting, and the money of Qlib's daily backtest."""
import sys
import numpy as np, pandas as pd
from . import blend as B, compare as C, daily as Y, features as F, portfolio as Q, walk as W
from .matrix_data import LOOK, OUT
from .pool import new_names

LABELS = ("标准化", "百分位"); KINDS = ["lgb", "forest", "ridge", "double", "三模型等权", "三模型nnls", "三模型ridge", "四路等权", "四路nnls", "四路ridge"]          # the order of the rows in Sean's matrix
NAMES = dict(zip(KINDS, ["LightGBM", "随机森林", "岭回归", "DoubleEnsemble", "三模型＋等权", "三模型＋非负最小二乘", "三模型＋岭回归", "四路＋等权", "四路＋非负最小二乘", "四路＋岭回归"]))
PLAN = {"E01": (None, None, "人工六因子")} | {f"E{2 + 20 * i + 10 * j + k:02d}": (n, lab, kind) for i, n in enumerate(LOOK) for j, lab in enumerate(LABELS) for k, kind in enumerate(KINDS)}
MAIN, EARLY = ("2018-12", "2025-08"), ("2015-12", "2018-11"); TRADE = {"后": ("2018-12", "2025-10"), "前": ("2015-12", "2018-10")}


def wide(s): s = s.unstack(); s.columns = [c[2:] for c in s.columns]; return s


def scores(L):
    out = {"E01": wide(L["人工六因子"])}
    for e, (n, lab, kind) in PLAN.items():
        if n and (OUT / f"{n}_{lab}_{kind}.parquet").exists(): out[e] = wide(pd.read_parquet(OUT / f"{n}_{lab}_{kind}.parquet")["score"])
    return out


def quality(order, score, pct, ret, per):
    """The 100 funds of each month against every fund of the pool. Funds without an outcome are left out of both sides."""
    p = W.top(order, 100).loc[per[0]:per[1]]; q = pct.loc[p.index].where(p); n = q.notna().sum(axis=1); assert (p.sum(axis=1) == 100).all(); r = ret.loc[p.index]; part = lambda t: t.sum(axis=1) / n
    m = pd.DataFrame({"前25%": part(q > .75), "中间50%": part((q > .25) & (q <= .75)), "后25%": part(q <= .25), "平均超额收益": r.where(p).mean(axis=1) - r.mean(axis=1), "RankIC": score.loc[p.index].corrwith(pct.loc[p.index], axis=1, method="spearman")}); return m, new_names(p)


if __name__ == "__main__":
    L = pd.read_parquet(OUT / "labels.parquet"); S = scores(L); band, ret, pct = (wide(L[k]) for k in ("band", "return", "百分位")); arr = lambda s: B.arrange(s.reindex_like(band).where(band.notna()), band, "hard"); print(len(S), "settings ready")
    if sys.argv[1] == "lists":
        for e, s in S.items():
            a = arr(s); a.columns = ["OF" + c for c in a]
            for tag, (u, v) in TRADE.items(): z = a.loc[u:v]; assert (z.notna().sum(axis=1) >= 100).all(); z.to_parquet(OUT.parent / f"scores/{tag}_{e}.parquet")
    else:
        from .matrix_tables import tables
        tables(S, arr, pct, ret)
