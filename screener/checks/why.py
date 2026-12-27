"""Where the edge over random picks goes: the list renewed every month, the 10 changes a month, the fees. Run held.py, random_main.py, shape.py and decay.py first."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from screener import portfolio as Q
from screener.checks.held import NAME
from screener.matrix_data import OUT
if __name__ == "__main__":
    pd.options.display.width = 220; pd.options.display.unicode.east_asian_width = True; _, M = pd.read_pickle("data/screener/stage1/held.pkl"); mon = lambda z: (1 + z).groupby(z.index.to_period("M")).prod() - 1; rep = lambda n: pd.read_parquet(OUT.parent / f"report_daily_{n}.parquet"); Y = Q.yearly; out, S = [], {}
    fall = lambda n: (lambda v: (v / v.cummax().clip(lower=1) - 1).min())((1 + n).cumprod())
    for tag, pn in (("后", "主要"), ("前", "早期")):
        D = [rep(f"{tag}_随机{s}") for s in range(20)]; G = pd.concat([mon(d["return"]) for d in D], axis=1); N = pd.concat([mon(d["return"] - d["cost"]) for d in D], axis=1); g0, n0 = G.mean(axis=1), N.mean(axis=1); each = N.apply(Y); falls = [fall(d["return"] - d["cost"]) for d in D]
        print("\n##", pn, "random net a year", round(each.mean(), 4), "from", round(each.min(), 4), "to", round(each.max(), 4), "middle 90%", np.round(np.percentile(each, [5, 95]), 4), "fee", round(Y(g0) - Y(n0), 4), "deepest fall", round(np.mean(falls), 3), round(min(falls), 3), round(max(falls), 3)); S[pn] = {"random": each, "falls": falls}
        for e in ("X01", "T24", "E01"):
            m = M[pn, NAME[e]]; d = rep(f"{tag}_{e}"); g, n = mon(d["return"]), mon(d["return"] - d["cost"]); a = m["月收益 全部"].astype(float); l = m["月收益 名单"].astype(float); assert len(a) == len(g) == len(g0), (len(a), len(g), len(g0)); x = n - n0; lo, hi = Q.interval(x)
            years = (1 + n).groupby(n.index.year).prod() - (1 + n0).groupby(n0.index.year).prod()
            out.append({"时间": pn, "方法": NAME[e], "全部基金，不扣费": Y(a), "名单每月全换，不扣费": Y(l), "实际持仓，不扣费": Y(g), "实际持仓，扣费": Y(n), "随机，不扣费": Y(g0), "随机，扣费": Y(n0), "比随机多": Y(n) - Y(n0), "下限": lo * 12, "上限": hi * 12, "20组随机里超过几组": int((Y(n) > each).sum()), "最大回撤": fall(d["return"] - d["cost"])} | {str(k): v for k, v in years.items()})
    T = pd.DataFrame(out); print(T.set_index(["时间", "方法"]).T.round(4).to_string()); pd.to_pickle((T, S), "data/screener/random/why.pkl")
    x = pd.read_pickle("data/screener/random/shape.pkl")["主要"][NAME["X01"]].groupby("t")["买的20只"].mean(); lo, hi = Q.interval(x); print("edge a quarter", x.mean(), "half width a year", (hi - lo) / 2 * 4, "years needed to see the same edge for sure", round(len(x) / 12 * ((hi - lo) / 2 / x.mean()) ** 2, 0))
