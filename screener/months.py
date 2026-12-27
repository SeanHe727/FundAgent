"""Stage 3: every training month counts the same, against every fund-month counting the same. python -m screener.months blend | lists | tables"""
import sys
import numpy as np, pandas as pd
from . import portfolio as Q
from .matrix_data import OUT
from .matrix_eval import TRADE, quality, wide
from .matrix_tables import everyone, money
from .targets import MODELS, OLD, PLAN as BEFORE, order, path
from .targets_tables import KEYS, PERIODS, by_rank

GOALS = ("档内排名", "百分位"); PLAN = {f"W{1 + 4 * i + j:02d}": (t, m) for i, t in enumerate(GOALS) for j, m in enumerate(MODELS)}; same = lambda t: t + "每月等权"


def blend():
    even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std")
    for t in GOALS: P = pd.DataFrame({m: pd.read_parquet(path(same(t), m))["score"] for m in ("lgb", "forest", "ridge")}); assert P.notna().all().all(); P.apply(even).mean(axis=1).loc["2015-12":].rename("score").to_frame().to_parquet(path(same(t), "三模型等权"))


def lists():
    arr = order(pd.read_parquet(OUT / "labels.parquet"))
    for e, (t, m) in PLAN.items():
        a = arr(wide(pd.read_parquet(path(same(t), m))["score"])); a.columns = ["OF" + c for c in a]
        for tag, (u, v) in TRADE.items(): z = a.loc[u:v]; assert (z.notna().sum(axis=1) >= 100).all(); z.to_parquet(OUT.parent / f"scores/{tag}_{e}.parquet")


def tables():
    L = pd.read_parquet(OUT / "labels.parquet"); band, ret, pct = (wide(L[k]) for k in ("band", "return", "百分位")); own = wide(pd.read_parquet(OUT / "targets.parquet")["扣风格收益"].astype(float)); arr = order(L); old = {v: k for k, v in BEFORE.items()}; six = wide(L["人工六因子"])
    S = {("人工六因子", "", ""): (six, "E01")} | {(t, MODELS[m], w): (wide(pd.read_parquet(path(same(t) if w == "每月等权" else t, m))["score"]), e if w == "每月等权" else OLD.get((t, m), old[t, m])) for e, (t, m) in PLAN.items() for w in ("每只基金等权", "每月等权")}; rows, ser, net, D = [], {}, {}, []
    for pn, (per, tag) in PERIODS.items():
        al = everyone(six.notna(), tag); rows.append({"时间": pn, "目标": "全部基金（不扣费）"} | money(al, al)[0])
        for k, (s, e) in S.items():
            q, new = quality(arr(s), s, pct, ret, per); s, b = s.loc[q.index].reindex(columns=ret.columns), band.loc[q.index]; q["档内RankIC"] = pd.DataFrame({i: by_rank(s.where(b == i), ret.loc[q.index].where(b == i)) for i in range(1, 6)}).mean(axis=1); q["扣风格RankIC"] = by_rank(s, own.loc[q.index]); ser[pn, k] = q; o = {}
            f = OUT.parent / f"report_daily_{tag}_{e}.parquet"
            if f.exists(): v = pd.read_parquet(f); o, net[pn, k] = money(v["return"] - v["cost"], al)
            rows.append({"时间": pn, "目标": k[0], "模型": k[1], "训练权重": k[2]} | q[KEYS].mean().to_dict() | {"每月新增只数": new} | o)
        for t in GOALS:
            for m in MODELS.values():
                a, b = (pn, (t, m, "每月等权")), (pn, (t, m, "每只基金等权")); line = {"时间": pn, "目标": t, "模型": m}
                for k in KEYS: d = ser[a][k] - ser[b][k]; lo, hi = Q.interval(d); line |= {k: d.mean(), k + " 低": lo, k + " 高": hi}
                if a in net and b in net: d = net[a] - net[b]; lo, hi = Q.interval(d); line |= {"每年收益": d.mean() * 12, "每年收益 低": lo * 12, "每年收益 高": hi * 12}
                line["两种权重的排名相关"] = S[a[1]][0].loc[ser[a].index].corrwith(S[b[1]][0].loc[ser[a].index], axis=1, method="spearman").mean(); D.append(line)
    T, D = pd.DataFrame(rows), pd.DataFrame(D); n = L["return"].notna().groupby(level=0).sum(); n = n[n > 0]; share = pd.DataFrame({"每只基金等权": n.groupby(n.index.year).sum() / n.sum(), "每月等权": n.groupby(n.index.year).size() / len(n)}); pd.to_pickle(dict(table=T, diff=D, share=share, ser=ser, net=net), OUT / "stage3.pkl")
    pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string(index=False)); print(D[["时间", "目标", "模型", "两种权重的排名相关"] + [c for c in D if c.split()[0] in ("RankIC", "档内RankIC", "扣风格RankIC", "后25%", "每年收益")]].round(3).to_string(index=False)); print(share.round(3).T.to_string())


if __name__ == "__main__": {"blend": blend, "lists": lists, "tables": tables}[sys.argv[1]]()
