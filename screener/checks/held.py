"""The list the scores recommend each month against the 100 funds really held under the rule of at most 10 changes: how much they share, how old the holdings are, what both earned, where the money goes."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q, walk as W
from screener.matrix_data import OUT
from screener.matrix_eval import TRADE, scores, wide
from screener.targets import order, path
L = pd.read_parquet(OUT / "labels.parquet"); band, y3 = wide(L["band"]), wide(L["return"]); R = pd.read_parquet("data/screener/returns.parquet")[:"2025-11-30"]; ok = wide(L["人工六因子"]).notna(); arr = order(L); E = scores(L); S = {"E01": E["E01"], "T24": wide(pd.read_parquet(path("档内排名", "三模型等权"))["score"]), "E59": E["E59"], "X01": wide(pd.read_parquet(path("档内排名", "四路等权"))["score"])}
NAME = {"E01": "人工六因子", "T24": "三模型等权（档内排名）", "E59": "四路等权（百分位）", "X01": "四路等权（档内排名）"}; months = list(R.index); year = lambda r: (1 + r).prod() ** (12 / len(r)) - 1; rows, M = [], {}
if __name__ == "__main__":
    for tag, pn in (("后", "主要"), ("前", "早期")):
        for e, s in S.items():
            top = W.top(arr(s), 100).loc[TRADE[tag][0]:TRADE[tag][1]]; H = pd.read_parquet(OUT.parent / f"held_daily_{tag}_{e}.parquet").fillna(0); H.columns = [c[2:] for c in H]; rep = pd.read_parquet(OUT.parent / f"report_daily_{tag}_{e}.parquet"); mon = lambda z: (1 + z).groupby(z.index.to_period("M")).prod() - 1; since, m = {}, {}
            for t in top.index:
                w = H[H.index > t].iloc[0]; w = w[w > 0]; have, want = set(w.index), set(top.columns[top.loc[t]]); since = {c: since.get(c, 0) + 1 for c in have}; n = months[months.index(t) + 1]; r1 = R.loc[n]; base1 = r1[ok.columns[ok.loc[t]]].mean(); o = {"月收益 名单": r1[list(want)].mean(), "月收益 持仓等权": r1.reindex(list(have)).fillna(0).mean(), "月收益 全部": base1}
                if t <= pd.Timestamp("2025-08-31"): y = y3.loc[t]; b = y.mean(); f = lambda z: y.reindex(list(z)).mean() - b if z else np.nan; o |= {"三月超额 名单": f(want), "三月超额 持仓": f(have), "三月超额 在名单里的持仓": f(have & want), "三月超额 不在名单里的持仓": f(have - want), "三月超额 想买没买到": f(want - have)}
                pc = lambda z: band.loc[t].reindex(list(z)).mean(); m[n] = o | {"重合": len(have & want), "平均持有月数": np.mean(list(since.values())), "持仓只数": len(have), "持仓平均波动档": pc(have), "名单平均波动档": pc(want), "持仓最高波动档占比": (band.loc[t].reindex(list(have)) == 5).mean(), "不再合格的持仓": sum(not ok.loc[t].get(c, False) for c in have)}
            m = pd.DataFrame(m).T; M[pn, NAME[e]] = m; g, net = mon(rep["return"]), mon(rep["return"] - rep["cost"]); new = (top & ~top.shift(1, fill_value=False)).sum(axis=1).iloc[1:].mean(); full = m["月收益 名单"] - new / 100 * (.0015 + .005)
            rows.append({"时间": pn, "方法": NAME[e]} | {"每年 名单每月全换 不扣费": year(m["月收益 名单"]), "每年 名单每月全换 扣费": year(full), "每年 实际持仓 不扣费": year(g), "每年 实际持仓 扣费": year(net), "每年 全部基金": year(m["月收益 全部"])} | m.drop(columns=[c for c in m if c.startswith("月收益")]).mean().to_dict() | {"名单每月新增": new, "每年换手": rep["cost"].sum() / (.0015 + .005) / (len(m) / 12)})
    T = pd.DataFrame(rows).set_index(["时间", "方法"]).T; pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; pd.to_pickle((T, M), "data/screener/stage1/held.pkl"); print(T.astype(float).round(4).to_string())
    a, b = M["主要", NAME["T24"]], M["主要", NAME["E01"]]
    for c in ("月收益 名单", "月收益 持仓等权", "三月超额 名单", "三月超额 持仓"): d = (a[c] - b[c]).astype(float).dropna(); print("three models less six factors", c, round(d.mean(), 4), np.round(Q.interval(d), 4), "by year", d.groupby(d.index.year).mean().round(4).to_dict())
