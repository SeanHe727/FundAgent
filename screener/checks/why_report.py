"""Last figures (hits, highest band, drawdown) and one Excel file. Run why.py first."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from openpyxl import Workbook
from screener import portfolio as Q
from screener.checks.held import NAME, band, S, y3
from screener.checks.shape import TAG
from screener.matrix_eval import TRADE
from screener.matrix_data import OUT
from screener.rd.report import sheet
if __name__ == "__main__":
    T, R = pd.read_pickle("data/screener/random/why.pkl"); P = pd.read_pickle("data/screener/random/shape.pkl"); D = pd.read_pickle("data/screener/random/decay.pkl"); hit = []
    for tag, pn in (("后", "主要"), ("前", "早期")):
        for e in ("X01", "T24", "E01"):
            r = []
            for t in band.loc[TRADE[tag][0]:min(TRADE[tag][1], "2025-08")].index:
                z = pd.DataFrame({"b": band.loc[t], "s": S[e].loc[t], "y": y3.loc[t]}).dropna(); top = z["s"].groupby(z["b"]).rank(ascending=False, method="first") <= 20; p = z["y"].rank(pct=True); q = z["y"].groupby(z["b"]).rank(pct=True); r.append({"全体前25%": (p[top] > .75).mean(), "全体后25%": (p[top] <= .25).mean(), "档内前25%": (q[top] > .75).mean(), "档内后25%": (q[top] <= .25).mean()})
            r = pd.DataFrame(r); hit.append({"时间": pn, "方法": NAME[e]} | r.mean().to_dict() | {"档内前25% 下限": Q.interval(r["档内前25%"])[0], "档内前25% 上限": Q.interval(r["档内前25%"])[1], "档内后25% 下限": Q.interval(r["档内后25%"])[0], "档内后25% 上限": Q.interval(r["档内后25%"])[1]})
    H = pd.DataFrame(hit); print(H.round(3).to_string()); m = P["主要"][NAME["X01"]]; w = m.pivot(index="t", columns="band", values="买的20只"); d = w[5] - w[[1, 2, 3, 4]].mean(axis=1); print("band 5 less the others, a quarter", round(d.mean() * 100, 2), np.round(np.array(Q.interval(d)) * 100, 2)); print("bands 1-4 only", round(w[[1, 2, 3, 4]].mean(axis=1).mean() * 100, 2), np.round(np.array(Q.interval(w[[1, 2, 3, 4]].mean(axis=1))) * 100, 2))
    lev = lambda n: (lambda r: (1 + r["return"] - r["cost"]).cumprod())(pd.read_parquet(OUT.parent / f"report_daily_{n}.parquet")); f = lambda v: v / v.cummax() - 1; x = lev("后_X01"); z = [lev(f"后_随机{s}") for s in range(20)]; b = f(x).idxmin(); a = x[:b].idxmax(); print("our deepest fall", a.date(), b.date(), round(f(x).min(), 3), "random in the same days", round(np.mean([v[b] / v[a] - 1 for v in z]), 3)); vol = lambda v: v.pct_change().std() * 244 ** .5; print("volatility", round(vol(x), 4), round(np.mean([vol(v) for v in z]), 4)); H5 = lambda n: pd.read_parquet(OUT.parent / f"held_daily_{n}.parquet")
    shape = pd.concat([v.groupby("band")[["IC", "买的20只", *TAG]].mean().assign(时间=p, 方法=k).reset_index() for p, o in P.items() for k, v in o.items() if k != NAME["E59"]] + [v[["IC", "买的20只", *TAG]].mean().to_frame().T.assign(band="五档平均", 时间=p, 方法=k) for p, o in P.items() for k, v in o.items() if k != NAME["E59"]])[["时间", "方法", "band", "IC", "买的20只", *TAG]].rename(columns={"band": "波动档"}).sort_values(["时间", "方法"], ascending=[True, True], kind="stable")
    dec = pd.concat([v.mean().rename(k) for k, v in D.items()], axis=1).T.reset_index(); dec.columns = ["时间", "方法", *[f"第{i}个月" for i in range(1, 13)]]
    wb = Workbook(); wb.remove(wb.active); ys = [c for c in T.columns if c.isdigit()]; pc = [c for c in T.columns if c not in ("时间", "方法", "20组随机里超过几组")]
    sheet(wb, "和随机选对比", T, ["随机：每只基金一个固定随机分，和我们用同一套规则、同样扣费，20组平均。主要：2019-01 到 2025-11；早期：2016-01 到 2018-11。", "下限、上限：每年差距的95%范围。年份列：每年比随机多多少。"], pc); sheet(wb, "分数高低各赚多少", shape, ["未来3个月收益减去同一波动档的平均，每季。每档按分数从高到低切开。"], ["买的20只", *TAG], ["IC"]); sheet(wb, "优势维持多久", dec, ["选中后第几个月，比同档平均多赚多少（月收益）。"], [c for c in dec if c.startswith("第")]); sheet(wb, "选中好基金的比例", H, ["随机选时，档内前25%和后25%都应是25%左右。结果是未来3个月收益。"], [c for c in H if "%" in c])
    wb.save("exports/基金初筛_和随机选对比.xlsx")
