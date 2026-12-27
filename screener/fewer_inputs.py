"""Stage 4: all inputs, fewer, or fewer with more about the market; everything else the same. python -m screener.fewer_inputs lists | tables"""
import sys
import numpy as np, pandas as pd
from . import portfolio as Q
from .matrix_data import OUT
from .matrix_eval import TRADE, quality, wide
from .matrix_tables import everyone, money
from .targets import order
from .targets_tables import KEYS, PERIODS, by_rank

SETS = {"全部特征": "", "精简8": "精简8", "精简8加市场": "精简8加市场", "精简16": "精简16"}; WAYS = ("四路等权", "三模型等权"); NAMES = {(k, w): f"N{i + 1:02d}" for i, (k, w) in enumerate((k, w) for k in SETS for w in WAYS)} | {("全部特征", "四路等权"): "X01", ("全部特征", "三模型等权"): "T24"}
even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std")


def scores(L):
    S = {("人工六因子", ""): wide(L["人工六因子"])}
    for k, tag in SETS.items():
        P = pd.DataFrame({m: pd.read_parquet(OUT / f"24_档内排名{tag}_{m}.parquet")["score"] for m in ("lgb", "forest", "ridge")}); assert P.notna().all().all(); P = P.apply(even); P4 = P.assign(six=even(L["人工六因子"].reindex(P.index)))
        S |= {(k, "三模型等权"): wide(P.mean(axis=1).loc["2015-12":]), (k, "四路等权"): wide(P4.mean(axis=1).loc["2015-12":])} | {(k, m): wide(P[m].loc["2015-12":]) for m in P}
    return S


def lists():
    L = pd.read_parquet(OUT / "labels.parquet"); arr, S = order(L), scores(L)
    for k, e in NAMES.items():
        a = arr(S[k]); a.columns = ["OF" + c for c in a]
        for tag, (u, v) in TRADE.items():
            z = a.loc[u:v]; assert (z.notna().sum(axis=1) >= 100).all(); f = OUT.parent / f"scores/{tag}_{e}.parquet"
            if e in ("X01", "T24"): old = pd.read_parquet(f); print(tag, e, "same lists as before", bool((z.rank(axis=1).reindex(columns=old.columns).fillna(-1) == old.rank(axis=1).fillna(-1)).all().all()))
            else: z.to_parquet(f)


def tables():
    L = pd.read_parquet(OUT / "labels.parquet"); band, ret, pct = (wide(L[k]) for k in ("band", "return", "百分位")); own = wide(pd.read_parquet(OUT / "targets.parquet")["扣风格收益"].astype(float)); arr, S = order(L), scores(L); down = pd.read_parquet(OUT / "market.parquet")["m_funds3"] < 0; rows, ser, net, D = [], {}, {}, []
    for pn, (per, tag) in PERIODS.items():
        al = everyone(S["人工六因子", ""].notna(), tag); rows.append({"时间": pn, "输入": "全部基金（不扣费）"} | money(al, al)[0])
        for k, s in S.items():
            q, new = quality(arr(s), s, pct, ret, per); s, b = s.loc[q.index].reindex(columns=ret.columns), band.loc[q.index]; q["档内RankIC"] = pd.DataFrame({i: by_rank(s.where(b == i), ret.loc[q.index].where(b == i)) for i in range(1, 6)}).mean(axis=1); q["扣风格RankIC"] = by_rank(s, own.loc[q.index]); ser[pn, k] = q; o = {}
            e = "E01" if k[0] == "人工六因子" else NAMES.get(k); d = down.reindex(q.index)
            if e: v = pd.read_parquet(OUT.parent / f"report_daily_{tag}_{e}.parquet"); o, net[pn, k] = money(v["return"] - v["cost"], al)
            rows.append({"时间": pn, "输入": k[0], "模型": k[1]} | q[KEYS].mean().to_dict() | {"之前跌 档内": q["档内RankIC"][d].mean(), "之前涨 档内": q["档内RankIC"][~d].mean(), "每月新增只数": new} | o)
        for w in WAYS:
            for a, b in (("精简8", "全部特征"), ("精简8加市场", "精简8"), ("精简8加市场", "全部特征"), ("精简16", "全部特征")):
                line = {"时间": pn, "模型": w, "比较": f"{a} − {b}"}
                for c in KEYS: d = ser[pn, (a, w)][c] - ser[pn, (b, w)][c]; lo, hi = Q.interval(d); line |= {c: d.mean(), c + " 低": lo, c + " 高": hi}
                d = net[pn, (a, w)] - net[pn, (b, w)]; lo, hi = Q.interval(d); D.append(line | {"每年收益": d.mean() * 12, "每年收益 低": lo * 12, "每年收益 高": hi * 12})
    T, D = pd.DataFrame(rows), pd.DataFrame(D); Y = pd.DataFrame({(p, *k): q["档内RankIC"].groupby(q.index.year).mean() for (p, k), q in ser.items() if k[1] in WAYS}); K = pd.concat({k: pd.read_csv(OUT / f"kept_{k}.csv", index_col=0)["kept"] for k in ("精简8", "精简16")}); often = pd.DataFrame({k: pd.Series(" ".join(K[k]).split()).value_counts() / len(K[k]) for k in ("精简8", "精简16")}).fillna(0).sort_values(["精简8", "精简16"], ascending=False)
    pd.to_pickle(dict(table=T, diff=D, years=Y, often=often, net=net, ser=ser), OUT / "stage4.pkl"); pd.options.display.width = 270; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True
    print(T.round(3).to_string(index=False)); print(D[["时间", "模型", "比较"] + [c for c in D if c.split()[0] in ("档内RankIC", "扣风格RankIC", "后25%", "每年收益")]].round(3).to_string(index=False)); print(often.round(2).to_string())


if __name__ == "__main__": {"lists": lists, "tables": tables}[sys.argv[1]]()
