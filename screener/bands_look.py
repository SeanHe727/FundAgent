"""One model a band against one for all: how well each ranks inside the bands, and the two ways to make the list of 100 (20 from every band, or the 100 highest forecasts of all).
screener/.venv/bin/python -m screener.bands_look lists|signal"""
import sys
import numpy as np, pandas as pd
from . import portfolio as Q
from .matrix_data import OUT
from .matrix_eval import TRADE, wide
from .targets import order

HOW = {"one_500": "统一模型", "five_500": "五个模型", "one_100": "统一模型，叶子100", "five_100": "五个模型，叶子100", "number_500": "统一模型，告诉它档位"}; TARGET = {"档内排名": "D", "标准化": "S", "绝对收益": "R"}; PN = {"后": "主要", "前": "早期"}
L = pd.read_parquet(OUT / "labels.parquet"); band, y3 = wide(L["band"]), wide(L["return"]); even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std")


def one(t, h, s): return pd.read_parquet(OUT / f"bands_{t}_{h}_{s}.parquet")["score"]


def mean(t, h):
    """The average of three random seeds. Forecasts of a return keep their size, so that bands can be compared."""
    return pd.concat([one(t, h, s) for s in (1, 2, 3)], axis=1).mean(axis=1)


def picks():
    """name: (order of the funds, whose best 100 are the list)"""
    arr = order(L); out = {}
    for t, c in TARGET.items():
        for i, h in enumerate(HOW):
            s = wide(mean(t, h)).reindex_like(band).where(band.notna()); out[f"B{c}{i}档"] = arr(s)
            if t != "档内排名": out[f"B{c}{i}总"] = s
    return out


def label(n): return {v: k for k, v in TARGET.items()}[n[1]], list(HOW.values())[int(n[2])], {"档": "每档20只", "总": "汇总选100只"}[n[3]]


def lists():
    for n, a in picks().items():
        a = a.copy(); a.columns = ["OF" + c for c in a]
        for tag, (u, v) in TRADE.items(): z = a.loc[u:v]; assert (z.notna().sum(axis=1) >= 100).all(); z.to_parquet(OUT.parent / f"scores/{tag}_{n}.parquet")


def inside(s, per):
    """Every month: Rank IC and what the 20 best earn above their band, for each band."""
    s = wide(s).reindex_like(band); a, b = [], []; T = [t for t in band.loc[per[0]:min(per[1], "2025-08")].index]
    for t in T:
        z = pd.DataFrame({"b": band.loc[t], "s": s.loc[t], "y": y3.loc[t]}).dropna(); g = z.groupby("b"); e = z["y"] - g["y"].transform("mean"); a.append(g.apply(lambda d: d["s"].corr(d["y"], method="spearman"))); top = g["s"].rank(ascending=False, method="first") <= 20; b.append(e[top].groupby(z["b"][top]).mean())
    return pd.DataFrame(a, index=T), pd.DataFrame(b, index=T)


def signal():
    pd.options.display.width = 250; pd.options.display.unicode.east_asian_width = True; rows, keep = [], {}
    for tag, per in TRADE.items():
        for t in TARGET:
            for h, name in HOW.items():
                ic, top = inside(mean(t, h), per); keep[tag, t, h] = ic, top; each = [inside(one(t, h, s), per)[0].mean().mean() for s in (1, 2, 3)]; rows.append({"时间": PN[tag], "目标": t, "模型": name, "档内IC": ic.mean().mean(), "种子最低": min(each), "种子最高": max(each), **{f"IC{int(k)}档": v for k, v in ic.mean().items()}, "每档20只季度超额%": top.mean().mean() * 100, **{f"超额{int(k)}档%": v * 100 for k, v in top.mean().items()}})
    T = pd.DataFrame(rows); print(T.round(3).to_string()); pd.to_pickle((T, keep), "data/screener/bands_signal.pkl")
    for tag in TRADE:
        for t in TARGET:
            for a, b in (("five_500", "one_500"), ("five_100", "one_500"), ("five_100", "one_100"), ("number_500", "one_500")):
                x = [(keep[tag, t, a][i] - keep[tag, t, b][i]) for i in (0, 1)]; f = lambda v, m=1: f"{v.mean() * m:+.3f} {np.round(np.array(Q.interval(v)) * m, 3)}"; print(PN[tag], t, HOW[a], "减", HOW[b], "IC", f(x[0].mean(axis=1)), "超额%", f(x[1].mean(axis=1), 100), "四五档IC", f(x[0][[4, 5]].mean(axis=1)), "四五档超额%", f(x[1][[4, 5]].mean(axis=1), 100))


if __name__ == "__main__": {"lists": lists, "signal": signal}[sys.argv[1]]()
