"""What makes a fund company 'big'? Measures of the company behind each fund, known at each month end, and whether they tell apart the funds of a volatility band.
screener/.venv/bin/python -W ignore -m screener.company build | signal | gates
The company is the one on the fund's page today (Sina), so a fund that changed hands is counted with its present company. Scale counts active equity and mixed funds only, one share class a fund."""
import gzip, re, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from . import compare as C, daily as Y, portfolio as Q, sources as S, style as ST
from .matrix_data import OUT
from .matrix_eval import TRADE, wide

FILE = S.HOME / "company.pkl"
# name: (what it is, the direction expected before any result was seen)
WHAT = {"规模": ("主动权益总规模", 1), "基金数": ("主动权益基金只数", 1), "经理数": ("在管基金经理人数", 1), "从业年限": ("经理平均从业月数", 1), "每人管几只": ("平均每位经理管几只", -1), "经理流失": ("过去12个月离开的经理占比", -1), "依赖明星": ("规模最大的经理占公司规模的比例", -1),
        "产业覆盖": ("旗下基金覆盖几个行业（共10个）", 1), "风格分散": ("旗下基金的行业配置差别多大", 1), "近1年业绩": ("公司其他基金近12个月比同档平均多赚", 1), "近3年业绩": ("公司其他基金近36个月比同档平均多赚", 1), "高波动业绩": ("公司其他高波动基金近36个月比同档多赚", 1), "跌时少亏": ("公司其他基金近36个月在下跌月比同档多赚", 1), "涨时多赚": ("公司其他基金近36个月在上涨月比同档多赚", 1), "资金流入": ("近一年扣掉业绩后的规模增长", 1)}
MIX = {"综合实力": ("规模", "经理数", "从业年限", "经理流失", "产业覆盖", "近3年业绩"), "团队资源": ("规模", "经理数", "产业覆盖"), "管理质量": ("从业年限", "每人管几只", "经理流失", "近3年业绩")}          # equal parts, fixed beforehand


def owner(c):
    p = S.HOME / "raw/about" / f"{c}.gz"
    if not p.exists(): return c, None, None          # funds that never became old enough for the pool were not asked for
    b = gzip.decompress(p.read_bytes()); m = re.search(rb'fund/company/(\d+)\.shtml"[^>]*>([^<]*)<', b); t = b.decode("gb18030", "replace"); n = re.search(r"基金管理人.*?<td[^>]*>(.*?)</td>", t, re.S); return c, m and m[1].decode(), n and re.sub(r"<.*?>|\s", "", n[1])


def build():
    R, I, f, closed, x, ok = C.load(); months = list(R.index); L = pd.read_parquet(OUT / "labels.parquet"); band = wide(L["band"]).reindex(index=R.index, columns=R.columns); s, g = pd.read_pickle(S.HOME / "round4_extra/features.pkl")
    with ProcessPoolExecutor(4) as p: own = pd.DataFrame(p.map(owner, R.columns, chunksize=50), columns=["code", "id", "name"]).set_index("code")
    print("funds", len(own), "without a company", own.id.isna().sum(), "companies", own.id.nunique()); print(own.groupby("id").name.agg(["count", "first"]).sort_values("count", ascending=False).head(12).to_string()); cid = own.id
    D, m, wrong = Y.load(); Z = ST.look(D, ST.drivers(D.index), months, wrong); sec = [k for k in Z if re.fullmatch(r"x_s\d\d", k)]; assert len(sec) == 10; Z = {k: Z[k].reindex(columns=R.columns) for k in sec}
    from .extra import spells
    t = pd.read_parquet(S.HOME / "managers.parquet"); t = t[t.code.isin(R.columns)]; P = spells(t); P["co"] = P.code.map(cid); P = P.dropna(subset=["co"]); far = pd.Timestamp("2100-01-01"); P["end"] = P.end.fillna(far); first = P.groupby("id").start.min()
    e = R - pd.concat([R.where(band.shift(1) == k).mean(axis=1) for k in range(1, 6)], axis=1).pipe(lambda M: pd.DataFrame(np.choose(band.shift(1).fillna(1).astype(int).values - 1, [M[[i]].values.repeat(R.shape[1], 1) for i in range(5)]), R.index, R.columns)); e = e.where(band.shift(1).notna()); mk = I["funds"].reindex(R.index)
    back = lambda z, n, least: z.rolling(n, min_periods=least).mean(); past = {"近1年业绩": back(e, 12, 6), "近3年业绩": back(e, 36, 12), "高波动业绩": back(e.where(band.shift(1) >= 4), 36, 6), "跌时少亏": back(e.where(mk < 0, axis=0), 36, 5), "涨时多赚": back(e.where(mk >= 0, axis=0), 36, 5)}
    out = {}
    for i, at in enumerate(months):
        if at < pd.Timestamp("2014-12-01"): continue
        live = R.loc[at].notna() & cid.notna(); c = live.index[live]; co = cid[c]; size = np.exp(s["s_size"].loc[at, c]); T = pd.DataFrame(index=sorted(co.unique())); T["规模"] = np.log(size.groupby(co).sum(min_count=1)); T["基金数"] = co.value_counts()
        w = P[(P.start <= at) & (P.end > at)]; w = w[w.code.isin(c)]; T["经理数"] = w.groupby("co").id.nunique(); T["从业年限"] = w.drop_duplicates(["co", "id"]).assign(k=lambda d: (at - d.id.map(first)).dt.days / 30.4).groupby("co").k.mean(); T["每人管几只"] = w.groupby(["co", "id"]).code.nunique().groupby("co").mean()
        y0 = at - pd.DateOffset(months=12); was = P[(P.start <= y0) & (P.end > y0)].groupby("co").id.agg(set); now = P[(P.start <= at) & (P.end > at)].groupby("co").id.agg(set); T["经理流失"] = pd.Series({k: len(v - now.get(k, set())) / len(v) for k, v in was.items()})
        a = w.assign(z=w.code.map(size)).assign(z=lambda d: d.z / d.groupby("code").id.transform("count")).groupby(["co", "id"]).z.sum(); T["依赖明星"] = a.groupby("co").max() / a.groupby("co").sum()
        q = pd.DataFrame({k: Z[k].loc[at, c] for k in sec}).dropna(); high = q.gt(q.quantile(.9)); T["产业覆盖"] = high.groupby(co).any().sum(axis=1); T["风格分散"] = q.groupby(co).std().mean(axis=1); T["资金流入"] = s["s_flow4"].loc[at, c].groupby(co).median()
        F = pd.DataFrame(index=c); [F.__setitem__(k, co.map(T[k])) for k in T]
        for k, z in past.items(): v = z.loc[at, c]; n, tot = v.notna().groupby(co).transform("sum") - v.notna(), v.fillna(0).groupby(co).transform("sum") - v.fillna(0); F[k] = (tot / (n + 3)).where(n > 0)          # the fund itself is left out; few other funds pull the figure towards 0
        F["co"] = co; out[at] = F
    A = pd.concat(out); A.index.names = ["t", "code"]; pd.to_pickle((A, own), FILE); print(A.shape, "\nmissing\n", A.isna().mean().round(3).to_string()); print(A.xs(A.index[-1][0]).drop_duplicates("co").set_index("co").join(own.drop_duplicates("id").set_index("id").name).sort_values("规模", ascending=False)[["name", "规模", "基金数", "经理数", "产业覆盖", "从业年限", "经理流失"]].head(10).round(2).to_string())


def marks():
    """Every measure as a place among the funds of its month and band, the better the higher, and the fixed mixtures."""
    A, own = pd.read_pickle(FILE); band = wide(pd.read_parquet(OUT / "labels.parquet")["band"]).stack().dropna(); band.index.names = ["t", "code"]; A = A.join(band.rename("band"), how="inner"); g = A.groupby(["t", "band"]); M = pd.DataFrame({k: g[k].rank(pct=True) if d > 0 else 1 - g[k].rank(pct=True) for k, (_, d) in WHAT.items()})
    for k, p in MIX.items(): M[k] = M[list(p)].mean(axis=1).where(M[list(p)].notna().sum(axis=1) >= len(p) - 1)
    return M.assign(band=A["band"], co=A["co"])


def signal():
    M = marks(); y = wide(pd.read_parquet(OUT / "labels.parquet")["return"]).stack().rename("y"); y.index.names = ["t", "code"]; M = M.join(y).dropna(subset=["y"]); M["e"] = M.y - M.groupby(["t", "band"]).y.transform("mean"); names = [*WHAT, *MIX]; rows = []
    M["wild"] = M.band >= 4; month = M.index.get_level_values(0)
    for tag, pn in (("前", "2016-2018"), ("后", "2019-2025.11")):
        a, b = TRADE[tag]; Z = M[(month >= a) & (month < pd.Timestamp(min(b, "2025-08")) + pd.DateOffset(months=1))]
        for k in names:
            d = Z[[k, "y", "e", "band", "wild"]].dropna(); d = d.assign(r=d.groupby(["t", "band"]).y.rank(), q=d.groupby(["t", "band"])[k].rank()); ic = d.groupby(["t", "band"])[["r", "q"]].corr().iloc[0::2]["q"].droplevel(2).unstack(); top = d[d[k].groupby([d.index.get_level_values(0), d.band]).rank(pct=True) > .8].groupby(["t", "band"]).e.mean().unstack()
            o = {"时间": pn, "指标": k}
            for n, c in (("高波动", [4, 5]), ("低波动", [1, 2, 3])): v, u = ic[c].mean(axis=1), top[c].mean(axis=1) * 100; o |= {f"{n} IC": v.mean(), f"{n} IC范围": "%.3f 到 %.3f" % Q.interval(v), f"{n} 前20%季度超额%": u.mean(), f"{n} 超额范围": "%.2f 到 %.2f" % Q.interval(u)}
            rows.append(o)
    T = pd.DataFrame(rows); pd.options.display.width = 250; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); T.to_pickle(S.HOME / "company_signal.pkl")


def gates(n=20):
    """The n leading companies by each measure at each month end, as a yes or no for every fund."""
    M = marks(); A, own = pd.read_pickle(FILE); X = M[["band", "co"]].join(A[["规模", "经理数", "产业覆盖", "依赖明星"]]); g = X.groupby(["t", "co"]); c = g[["规模", "经理数", "产业覆盖"]].first(); star = -g["依赖明星"].first(); c["团队资源"] = c.groupby("t").rank(pct=True).mean(axis=1); k = pd.MultiIndex.from_arrays([X.index.get_level_values(0), X.co]); c["不靠一位明星"] = star; r = c.groupby("t").rank(ascending=False, method="first")
    G = pd.DataFrame({m: r[m].reindex(k).values <= n for m in c}, index=X.index); G["团队资源以外"] = ~G["团队资源"]; G.to_parquet(S.HOME / "company_gates.parquet"); H = G.assign(b=X.band)[X.band >= 4]; H = H[(H.index.get_level_values(0) >= "2015-12-01")]; w = H.groupby(["t", "b"])[list(G)].sum(); print("fewest funds of one band behind a gate\n", w.min().to_string(), "\nshare\n", H[list(G)].mean().round(2).to_string())


if __name__ == "__main__": {"build": build, "signal": signal, "gates": gates}[sys.argv[1]]()
