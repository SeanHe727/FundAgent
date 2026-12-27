"""Sean's trading rule on the 61 settings: a held fund leaves only when it is no longer among the best 200, and every free place goes to the best funds not held. No limit on how many change.
Run: python -m screener.matrix_keep   writes the lists for Qlib's backtest and compares buffers with the month-end calculator"""
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
from . import blend as B, compare as C, portfolio as Q
from .matrix_eval import OUT, PLAN, TRADE, scores, wide
from .pool import pool
from .rebalance import hold

RULES = {"每月最多换10只": dict(drop=10), "跌出前100就换": dict(leave=100), "跌出前150才换": dict(leave=150), "跌出前200才换": dict(leave=200), "跌出前300才换": dict(leave=300)}


def one(a):
    e, s, band, R = a; arr = B.arrange(s.reindex_like(band).where(band.notna()), band, "hard"); out = []
    for tag, (u, v) in TRADE.items():
        z = arr.loc[u:v]; M = pool(z, 100, 200); assert (M.sum(axis=1) == 100).all(); w = B.place(z) + M; w.columns = ["OF" + c for c in w]; w.to_parquet(OUT.parent / f"scores/{tag}_{e}_留200.parquet"); g = M & ~M.shift(1, fill_value=False); b = band.loc[z.index].where(M)
        for r, k in RULES.items(): net, turn = hold(z, R, k=100, **k); out.append({"时间": tag, "实验编号": e, "规则": r, "年化": Q.yearly(net), "每年换手": turn.iloc[1:].mean() * 12} | ({"每月换几只": g.sum(axis=1).iloc[1:].mean(), "最多一个月": g.sum(axis=1).iloc[1:].max(), "最多的一档": max((b == i).sum(axis=1).mean() for i in range(1, 6)), "最少的一档": min((b == i).sum(axis=1).mean() for i in range(1, 6))} if r == "跌出前200才换" else {}))
    return out


if __name__ == "__main__":
    L = pd.read_parquet(OUT / "labels.parquet"); S = scores(L); band = wide(L["band"]); R = C.load()[0]
    with ProcessPoolExecutor(5) as p: T = pd.DataFrame([r for x in p.map(one, [(e, s, band, R) for e, s in S.items()]) for r in x])
    T.insert(2, "方法", [PLAN[e][2] for e in T["实验编号"]]); T.to_csv(OUT / "keep_months.csv", index=False); pd.options.display.width = 220; pd.options.display.unicode.east_asian_width = True
    for c in ("年化", "每年换手"): print(c); print((T.pivot_table(index="方法", columns=["时间", "规则"], values=c, sort=False) * 100).round(1).to_string())
    print(T.dropna().groupby(["时间", "方法"], sort=False)[["每月换几只", "最多一个月", "最多的一档", "最少的一档"]].mean().round(1).to_string())
