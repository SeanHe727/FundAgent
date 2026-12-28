"""How often are the rising-day and the falling-day predictions right? Each is judged only by its own outcome (places inside month and band), never by the total return. Nothing is trained.
screener/.venv/bin/python -W ignore -m screener.hits
三模型 LightGBM, forest, ridge; 四模型 with the six factors; Beta: the slope on 930950 over the last 60 or 120 trading days, high beta for rising days and low beta for falling days. Every figure is the average of the months, and 整体 the average of the three bands."""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import daily as Y, portfolio as Q, sources as S
from .matrix_data import OUT
from .matrix_eval import wide
from .rd.report import sheet

SPAN = {"2016–2018": ("2015-12", "2018-10"), "2019–2021": ("2018-12", "2021-11"), "2022–2025.11": ("2021-12", "2025-08")}; ALL = "全部时期"; WAY = ("三模型", "四模型", "Beta60天", "Beta120天"); SIDE = ("上涨", "下跌"); TOPS = (.05, .10, .20, .25, .30, .50); BANDS = {"第一档": [1], "第二档": [2], "第三档": [3], "整体": [1, 2, 3]}


def betas(months, cols, n):
    D, *_ = Y.load(); D = D.reindex(columns=cols); k = S.index("930950").pct_change(fill_method=None).reindex(D.index); out = {}
    for t in months:
        e = D.index.searchsorted(t, side="right"); w, m = D.iloc[e - n:e], k.iloc[e - n:e]; ok = w.notna() & m.notna().values[:, None]; w = w.where(ok); mm = pd.DataFrame(np.repeat(m.values[:, None], w.shape[1], 1), w.index, w.columns).where(ok); mm = mm - mm.mean(); out[t] = ((w - w.mean()) * mm).sum() / (mm ** 2).sum().where(ok.sum() >= .8 * n)
    return pd.DataFrame(out).T


def data():
    U, E = pd.read_parquet(S.HOME / "updown_scores.parquet"), pd.read_parquet(S.HOME / "eight_scores.parquet"); T = pd.read_parquet(OUT / "targets.parquet"); long = lambda s: wide(s).stack().rename_axis(["t", "code"]); X = pd.DataFrame({"band": U.band, "三模型上涨": U["只看上涨模型"], "三模型下跌": U["只看下跌模型"], "四模型上涨": E["上涨四路原"], "四模型下跌": E["下跌四路原"], "真上涨": long(T["上涨日"]), "真下跌": long(T["下跌日"])}); X = X[X.band <= 3]
    X = X.dropna(); months = sorted(X.index.unique(0)); cols = sorted(X.index.unique(1))
    for n in (60, 120): b = betas(months, cols, n).stack().rename_axis(["t", "code"]).reindex(X.index); X[f"Beta{n}天上涨"], X[f"Beta{n}天下跌"] = b, -b
    print("funds without a beta", X.isna().sum().max(), "of", len(X)); X = X.dropna(); g = X.groupby(["t", "band"])
    for c in X.columns[1:]: r = g[c].rank(method="first"); X[c] = (r - .5) / g[c].transform("size")          # places inside month and band, over exactly the same funds for all ways
    t = X.index.get_level_values(0); X["span"] = None
    for s, (a, b) in SPAN.items(): X.loc[(t >= a) & (t < pd.Timestamp(b) + pd.DateOffset(months=1)), "span"] = s
    assert t.max() <= pd.Timestamp("2025-08-31"); return X.dropna(subset=["span"])


def over(X, hit, chosen):
    """Share of `hit` among `chosen`, by month and band."""
    return hit[chosen].groupby([X.index.get_level_values(0)[chosen], X.band[chosen]]).mean().unstack()


def periods(M, bands):
    m = M[bands].mean(axis=1); t = m.index
    for s, (a, b) in (SPAN | {ALL: ("2015-12", "2025-08")}).items(): yield s, m[(t >= a) & (t < pd.Timestamp(b) + pd.DateOffset(months=1)) & ~((t >= "2018-11") & (t < "2018-12"))]


def grid(X, side, way): 
    p, r = (np.minimum((X[c] * 10).astype(int), 9) for c in (way + side, "真" + side)); t = X.index.get_level_values(0); n = pd.crosstab([t, X.band, p], r, normalize="index"); return n


if __name__ == "__main__":
    X = data(); A, B, D, H, corr = [], [], [], {}, []; print(X.groupby("span").apply(lambda d: pd.Series({"months": d.index.unique(0).size, "funds a band": len(d) / d.index.unique(0).size / 3})).round(0))
    for side in SIDE:
        real = X["真" + side]
        for way in WAY:
            s = X[way + side]
            for q in TOPS:
                M = over(X, (real > 1 - q).astype(float), s > 1 - q)
                for bn, bs in BANDS.items():
                    for sp, v in periods(M, bs): lo, hi = Q.interval(v); A.append({"预测": side, "方法": way, "档": bn, "时期": sp, "预测前": q, "命中率": v.mean(), "下限": lo, "上限": hi, "随机命中率": q, "是随机的几倍": v.mean() / q})
            F = [over(X, ((real > a) & (real <= b)).astype(float), s > .75) for a, b in ((.75, 1), (.5, .75), (.25, .5), (0, .25))]
            for bn, bs in BANDS.items():
                Z = [dict(periods(f, bs)) for f in F]
                for sp in (*SPAN, ALL): B.append({"预测": side, "方法": way, "档": bn, "时期": sp} | dict(zip(("实际前25%", "25%–50%", "50%–75%", "实际后25%"), (z[sp].mean() for z in Z))))
            H[side, way] = grid(X, side, way); c = X.groupby([X.index.get_level_values(0), X.band]).apply(lambda d: d[way + side].corr(d["真" + side])).unstack()
            for bn, bs in BANDS.items():
                for sp, v in periods(c, bs): corr.append({"预测": side, "方法": way, "档": bn, "时期": sp, "排名相关性": v.mean()})
    up, dn = X["真上涨"] > .75, X["真下跌"] > .75; t = X.index.get_level_values(0)
    for way in (*WAY, "全部基金（对照）"):
        ch = (X[way + "上涨"] > .75) & (X[way + "下跌"] > .75) if way in WAY else pd.Series(True, index=X.index)
        for bn, bs in BANDS.items():
            for sp in (*SPAN, ALL):
                m = X.band.isin(bs) & ((X.span == sp) | (sp == ALL)); k = ch & m; n = int(k.sum()); f = lambda z: z[k].mean() if n else np.nan
                D.append({"方法": way, "档": bn, "时期": sp, "入选基金总次数": n, "平均每月几只": n / t[m].nunique(), "没有基金的月份": t[m].nunique() - t[k].nunique(), "进攻正确": f(up), "防御正确": f(dn), "两边都正确": f(up & dn), "只有进攻正确": f(up & ~dn), "只有防御正确": f(~up & dn), "两边都错误": f(~up & ~dn)})
    A, B, D, corr = map(pd.DataFrame, (A, B, D, corr)); pd.options.display.width = 250; pd.options.display.max_rows = 500; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; w = A[A["档"] == "整体"]
    print(w.pivot_table(index=["预测", "时期", "方法"], columns="预测前", values="命中率", sort=False).mul(100).round(1).to_string()); print(A[(A["预测前"] == .25) & (A["时期"] == ALL)].pivot_table(index=["预测", "方法"], columns="档", values="命中率", sort=False).mul(100).round(1).to_string()); print(w[(w["预测前"] == .25)][["预测", "方法", "时期", "命中率", "下限", "上限"]].round(3).to_string())
    print(B[B["档"] == "整体"].round(3).to_string()); print(D[D["档"] == "整体"].round(3).to_string()); print(D[(D["时期"] == ALL)].round(3).to_string()); print(corr[corr["档"] == "整体"].pivot_table(index=["预测", "方法"], columns="时期", values="排名相关性", sort=False).round(2).to_string())
    pd.to_pickle((A, B, D, corr, H, X[["span", "band"]]), S.HOME / "hits.pkl")
