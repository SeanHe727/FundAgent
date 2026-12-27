"""Ten portfolios of funds picked at random (one fixed random score a fund), under the same rules and fees, and every method against them. Run after accept.py.
PYTHONPATH=. data/screener/rd/env/bin/python -W ignore -m screener.rd.random_picks"""
import numpy as np, pandas as pd
from .. import portfolio as Q
from ..matrix_data import OUT
from . import accept as A, make as K

DAILY = K.ROOT / "data/screener/qlib"; PER = {"研究期 2019-2021": ("", *K.LISTS), "验收期 2022-2025.11": ("_new", *A.NEW)}


def months(name, y):
    f = list(DAILY.rglob(f"report_daily_rd_{name}_{y}.parquet")); assert len(f) == 1, (name, y, f); r = pd.read_parquet(f[0]); n = r["return"] - r["cost"]; n.index = pd.DatetimeIndex(n.index); return (1 + n).groupby(n.index.to_period("M")).prod() - 1


def names():
    last = A.chosen()[-1]; B = K.base("full"); X = A.inputs(last["factors"], "full"); out = {f"RD-Agent，种子{s}": K.train(X, last["job"] | ({"seed": s} if s else {}), last["model"])[2] for s in range(A.SEEDS)}
    out |= {"LightGBM，原45个输入，只训练一次": K.train(B, {})[2], "LightGBM，加上它的特征，只训练一次": K.train(X, {})[2], "它的模型，原45个输入": K.train(B, last["job"], last["model"])[2]}; return out | {k: "our_" + K.md5(k)[:8] for k in A.ours()}


if __name__ == "__main__":
    i = pd.read_parquet(OUT / "labels.parquet").index; f = i.get_level_values(1); u = f.unique(); draws, rows, years = [], [], []; N = names()
    for s in range(10):
        p = pd.Series(pd.Series(np.random.default_rng(100 + s).random(len(u)), index=u).reindex(f).values, index=i).rename("score").to_frame()
        for per, (suf, a, b) in PER.items(): draws.append({"时期": per, "seed": s} | K.score(p, f"random{s}{suf}", a, b).to_dict())
    for per, (suf, a, b) in PER.items():
        R = {k: months(n + suf, a[:4]) for k, n in N.items()}; rnd = pd.concat([months(f"random{s}{suf}", a[:4]) for s in range(10)], axis=1).mean(axis=1); R["RD-Agent，五个种子平均"] = pd.concat([R[f"RD-Agent，种子{s}"] for s in range(A.SEEDS)], axis=1).mean(axis=1)
        year = lambda m: (1 + m).groupby(m.index.year).prod() - 1
        for k, m in R.items():
            lo, hi = Q.interval(m - rnd); rows.append({"时期": per, "方法": k, "扣费年化": Q.yearly(m), "随机选年化": Q.yearly(rnd), "比随机多": Q.yearly(m) - Q.yearly(rnd), "下限": lo * 12, "上限": hi * 12}); years.append({"方法": k} | {"时期": per} | (year(m) - year(rnd)).to_dict())
        for k in ("LightGBM，原45个输入，只训练一次", "我们的四路等权（每季重训）"): lo, hi = Q.interval(R["RD-Agent，五个种子平均"] - R[k]); print(per, "RD-Agent minus", k, round(lo * 12, 4), round(hi * 12, 4))
    out = {"draws": pd.DataFrame(draws), "rows": pd.DataFrame(rows), "years": pd.DataFrame(years)}; pd.to_pickle(out, K.RD / "random.pkl"); pd.options.display.width = 250; print(out["rows"].round(4).to_string()); print(out["years"].round(3).to_string())
