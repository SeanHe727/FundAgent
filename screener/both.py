"""Only funds that are in the top quarter of the rising-day list and of the falling-day list at once, in the three calmer bands. After updown.py eight: screener/.venv/bin/python -W ignore -m screener.both
The number of funds differs by month, so this is a monthly account of its own (portfolio.run, equal parts, buy 0.15%, sell 0.5%) instead of Qlib's fixed 60. Falls are from month end to month end.
每月重选: hold exactly the funds that qualify. 留到掉出前半: buy at the cut, sell once either place falls under the middle. In a month with nobody the old funds stay. Beside each: 20 random sets with as many funds in each band and as many changed, and the four-way blend's best funds, as many in each band."""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import compare as C, portfolio as Q, sources as S
from .calm_table import mon, net
from .company_table import SPAN
from .matrix_data import OUT
from .matrix_eval import TRADE, wide
from .rd.report import sheet

CUTS = {"前25%": .75, "前30%": .70, "前40%": .60}; UP, DN = "上涨四路原", "下跌四路原"


def picks(U, V, cut, keep):
    P, old = {}, set()
    for t in U.index:
        now = set(U.columns[((U.loc[t] > cut) & (V.loc[t] > cut)).values])
        if keep: now |= {c for c in old if U.at[t, c] > .5 and V.at[t, c] > .5}          # a fund that left the calmer bands has no place and goes
        c = cut
        while not now and not old: c -= .05; now = set(U.columns[((U.loc[t] > c) & (V.loc[t] > c)).values])          # only when the first month of all has nobody
        old = now or old; P[t] = old
    return P


def table(P, cols): return pd.DataFrame({t: pd.Series(True, index=sorted(v)) for t, v in P.items()}).T.reindex(columns=cols).notna()


def twins(P, band, seed):
    g, out, have, before = np.random.default_rng(seed), {}, {}, set()
    for t, now in P.items():
        b = band.loc[t].dropna(); b = b[b <= 3]; lists = {k: list(b.index[b == k]) for k in (1, 2, 3)}; want = {k: sum(b.get(c, 0) == k for c in now) for k in (1, 2, 3)}; stay = {k: sum(b.get(c, 0) == k for c in now & before) for k in (1, 2, 3)}; new = {}
        for k in (1, 2, 3):
            mine = [c for c in sum(have.values(), []) if b.get(c, 0) == k]; mine = list(g.permutation(mine)[:stay[k]]) if mine else []; rest = [c for c in lists[k] if c not in mine]; new[k] = mine + list(g.choice(rest, want[k] - len(mine), replace=False))
        have, before = new, now; out[t] = set(sum(new.values(), [])) or out[max(out)]
    return out


def best(P, band, score): return {t: {c for k in (1, 2, 3) for c in score.loc[t].where(band.loc[t] == k).nlargest(sum(band.at[t, x] == k for x in now)).index} or now for t, now in P.items()}


if __name__ == "__main__":
    R = C.load()[0].loc[:"2025-11"]; B = pd.read_parquet(S.HOME / "eight_scores.parquet"); w = {k: B[k].where(B.band <= 3).unstack() for k in (UP, DN, "四路")}; band = B.band.unstack(); L = pd.read_parquet(OUT / "labels.parquet"); rows, years, count = [], {}, {}; cols = band.columns
    acc = {}
    for tag, (x, y) in TRADE.items():
        U, V, F = (w[k].loc[x:y] for k in (UP, DN, "四路"))
        for n, cut in CUTS.items():
            for how, keep in (("每月重选", False), ("留到掉出前半", True)):
                P = picks(U, V, cut, keep); count[tag, n, how] = pd.Series({t: len(v) for t, v in P.items()}); acc[tag, n, how, "两边都好"] = Q.run(table(P, cols), R); acc[tag, n, how, "四路同样只数"] = Q.run(table(best(P, band, F), cols), R); acc[tag, n, how, "随机"] = [Q.run(table(twins(P, band, s), cols), R) for s in range(20)]
    for span, (tag, a, b) in SPAN.items():
        cut = lambda r: r.set_axis(pd.PeriodIndex(r.index, freq="M")).loc[a:b]; look = lambda r: {"扣费年化": Q.yearly(r), "最大回撤（月末）": Q.drawdown(r), "年化波动率": r.std() * 12 ** .5}
        for n, s in (("四路融合60只", "X01_低3换6"), ("8路平均60只", "低分_八路（原六因子）"), ("两边取较低名次60只", "低分_八路（两边取较低名次）")): r = cut(mon(net(f"{tag}_{s}"))); rows.append({"时间": span, "选法": n} | look(r)); years[span, n] = r
        r = pd.concat([cut(mon(net(f"{tag}_随机{s}_低3换6"))) for s in range(20)], axis=1); rows.append({"时间": span, "选法": "随机60只（20组平均）"} | pd.DataFrame([look(r.iloc[:, i]) for i in range(20)]).mean().to_dict()); years[span, "随机60只"] = r.mean(axis=1)
        for n in CUTS:
            for how in ("每月重选", "留到掉出前半"):
                k = count[tag, n, how]; k = k.set_axis(pd.PeriodIndex(k.index, freq="M") + 1).loc[a:b]; me, turn = acc[tag, n, how, "两边都好"]; m = cut(me); D = [cut(r) for r, _ in acc[tag, n, how, "随机"]]; base = pd.concat(D, axis=1).mean(axis=1); f = cut(acc[tag, n, how, "四路同样只数"][0]); d1, d2 = Q.interval(m - base), Q.interval(m - f); ry = [Q.yearly(z) for z in D]; years[span, f"两边都进{n}，{how}"] = m
                rows.append({"时间": span, "选法": f"两边都进{n}，{how}", "平均几只": k.mean(), "最少几只": k.min(), "每月换掉": cut(turn).mean()} | look(m) | {"同样只数随机年化": np.mean(ry), "比随机每年多": Q.yearly(m) - np.mean(ry), "下限": d1[0] * 12, "上限": d1[1] * 12, "超过几组随机": int((Q.yearly(m) > np.array(ry)).sum()), "同样只数四路年化": Q.yearly(f), "比四路每年多": Q.yearly(m) - Q.yearly(f), "比四路下限": d2[0] * 12, "比四路上限": d2[1] * 12})
    T = pd.DataFrame(rows); names = list(dict.fromkeys(k for _, k in years)); Y = pd.DataFrame({k: pd.concat([(1 + years[s, k]).groupby(years[s, k].index.year).prod() - 1 for s in ("2016-2018.11", "2019-2025.11")]) for k in names}).rename_axis("年份").reset_index(); pd.options.display.width = 280; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); print(Y.round(3).to_string())
    long = lambda s: wide(s).stack().rename_axis(["t", "code"]); G = pd.read_parquet(OUT / "targets.parquet"); X = B.join(pd.DataFrame({"y": long(L["return"]), "up": long(G["上涨日"]), "dn": long(G["下跌日"])})).dropna(); X["place"] = X.groupby(["t", "band"]).y.rank(pct=True); X["e"] = X.y - X.groupby(["t", "band"]).y.transform("mean"); X = X[X.band <= 3]; t = X.index.get_level_values(0); Z = []
    for pn, a, b in (("2016-2018", "2015-12", "2018-11"), ("2019-2025.11", "2018-12", "2025-09")):
        k = X[(t >= a) & (t < b)]; real = (k.up > .75) & (k.dn > .75); q = {"全部基金": k.e > -9, "事后真正两边前25%": real} | {f"预测两边都进{n}": (k[UP] > c) & (k[DN] > c) for n, c in CUTS.items()}
        for n, s in q.items(): v = k[s]; Z.append({"时间": pn, "哪些基金": n, "平均每月几只": s.groupby("t").sum().mean(), "季度超额": v.groupby("t").e.mean().mean(), "后来真的两边前25%": ((v.up > .75) & (v.dn > .75)).mean(), "后来两边都在前一半": ((v.up > .5) & (v.dn > .5)).mean(), "进前25%": (v.place > .75).mean(), "进后25%": (v.place <= .25).mean()})
    Z = pd.DataFrame(Z); print(Z.round(4).to_string()); wb = Workbook(); wb.remove(wb.active); sheet(wb, "回测对比", T, ["第一至第三档。两边都进前25%的基金等权持有，每月调整，买入0.15%，卖出0.5%。没有基金符合的月份继续持有上个月的。", "同样只数：每个月、每个档的只数都和左边一样。回撤按月末算，比按日算的浅。范围是95%。"], [c for c in T if c not in ("时间", "选法", "平均几只", "最少几只", "超过几组随机")], []); sheet(wb, "选得准不准", Z, ["按之后三个月的实际表现统计，不扣费。"], [c for c in Z if c not in ("时间", "哪些基金", "平均每月几只")]); sheet(wb, "每年收益", Y, ["2018年和2025年只到11月。"], [c for c in Y if c != "年份"]); wb.save("exports/基金初筛_两边都好的基金.xlsx")
