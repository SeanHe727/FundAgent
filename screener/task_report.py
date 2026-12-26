"""Quality of the 100 names under each design, in two periods. Run: python screener/task_report.py"""
import sys, glob, pathlib; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import compare as C, evaluate as E, features as F, grid as G, portfolio as Q, task as T, walk as W
from screener.pool import pool, new_names
from screener.rebalance import spread
R, months, col, OK, pc, fw, vol = E.R, E.months, E.col, E.OK, E.pc, E.fw[3], E.vol; bands = np.ceil(vol * 10)
P1, P2 = (pd.Timestamp("2015-12-01"), pd.Timestamp("2019-11-30")), (C.TEST, pd.Timestamp("2025-08-31")); load = lambda p: pd.read_parquet(p).reindex(index=months, columns=col)


def by_vol(p):
    """Picks' return over three months minus that of the other funds in the same tenth of volatility."""
    o = {}
    for m in p.index: y = fw.loc[m]; b = bands.loc[m]; q = p.loc[m] & y.notna(); r = y.notna() & ~p.loc[m]; o[m] = (y[q] - b[q].map(y[r].groupby(b[r]).mean())).mean()
    return pd.Series(o)


def quality(name, M, per, ref=None):
    p = M.loc[per[0]:per[1]]; q = pc.loc[p.index].where(p); n = q.notna().sum(axis=1).astype(float); sh = lambda t: (t.sum(axis=1) / n).mean(); place = q.mean(axis=1); a, v = E.alike(p), by_vol(p); lo, up = Q.interval(a)
    d = dict(设计=name, 平均排名=place.mean(), 前10=sh(q > .9), 前25=sh(q > .75), 前50=sh(q > .5), 后25=sh(q <= .25), 后10=sh(q <= .1), 比全部基金3月=(fw.loc[p.index].where(p).mean(axis=1) - fw.loc[p.index].where(OK.loc[p.index]).mean(axis=1)).mean(), 比同波动3月=v.mean(), 比相似基金3月=a.mean(), 低=lo, 高=up, 波动位置=vol.where(p).mean(axis=1).mean(), 每月新增=new_names(p))
    if ref is not None: x = place - ref.loc[per[0]:per[1]]; d["排名比原始"], (d["差低"], d["差高"]) = x.mean(), Q.interval(x)
    return d


if __name__ == "__main__":
    pd.options.display.width = 300; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; S = {pathlib.Path(p).stem: load(p) for p in sorted(glob.glob(str(T.OUT / "*.parquet")))}
    base = S["标签 原始 10-10-10-70"]; S["标签 十档 每10%"] = load(G.OUT / "V7 十档均匀.parquet"); S["标签 回归 不分档"] = load(G.OUT / "V9 回归叶7.parquet"); S["预测 未来3个月"] = base; S["V4 多因子评分"] = E.S["V4 多因子评分"]; ref = pc.where(W.top(base, 100)).mean(axis=1)
    for nm, per in (("2016-2019", P1), ("2020-2025", P2)):
        A = pd.DataFrame([quality(n, W.top(s, 100), per, ref) | dict(每季扣费年化=np.mean([Q.yearly(z) for z, _ in spread(s.loc[per[0]:per[1]], R, 3)])) for n, s in sorted(S.items())]); A.to_csv(T.OUT / f"designs_{nm}.csv", index=False)
        B = pd.DataFrame([quality(f"{lab} {k}只 {'每月重选' if l is None else f'掉出{l}才换'}", pool(s.loc[per[0]:per[1]], k, l), per) | dict(交易时扣费年化=Q.yearly(Q.run(pool(s.loc[per[0]:per[1]], k, l), R)[0])) for lab, s in (("V7", base), ("四档", S["标签 四档 每25%"])) for k, l in ((100, None), (100, 150), (100, 200), (100, 300), (100, 500), (50, None), (50, 100), (150, 300), (200, 400), (300, 600))]); B.to_csv(T.OUT / f"pools_{nm}.csv", index=False)
        print("\n##", nm); print(A.round(3).to_string(index=False)); print(B.round(3).to_string(index=False), flush=True)
