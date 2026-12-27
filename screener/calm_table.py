"""The calmer 60 funds against all 100, each beside random picks from the same bands. After calm_run.py, checks/random_main.py and checks/held.py:
screener/.venv/bin/python -W ignore -m screener.calm_table"""
import json
import numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from . import portfolio as Q
from .bands_look import L, PN, band, inside, y3
from .matrix_data import OUT
from .matrix_eval import TRADE
from .rd.report import sheet
from .targets import path

FREE = .02; WAY = {"全部五档100只，换10": ("", 5), "前三档60只，换6": ("_低3换6", 3), "前三档60只，换10": ("_低3换10", 3), "前四档80只，换8": ("_低4换8", 4)}; MODEL = {"X01": "四路等权", "T24": "三模型等权", "E01": "人工六因子"}
net = lambda n: (lambda r: r["return"] - r["cost"])(pd.read_parquet(OUT.parent / f"report_daily_{n}.parquet")); mon = lambda z: (1 + z).groupby(z.index.to_period("M")).prod() - 1


def facts(r):
    v = (1 + r).cumprod(); vol = r.std() * 244 ** .5; y = Q.yearly(mon(r)); return {"扣费年化": y, "最大回撤": (v / v.cummax().clip(lower=1) - 1).min(), "年化波动率": vol, "夏普比率": (y - FREE) / vol}


if __name__ == "__main__":
    S = {"X01": pd.read_parquet(path("档内排名", "四路等权"))["score"], "T24": pd.read_parquet(path("档内排名", "三模型等权"))["score"], "E01": L["人工六因子"]}; rows, diff, years, curves = [], [], [], {}
    spans = {"2019-2025.11": ("后", "2019", "2025"), "2019-2021": ("后", "2019", "2021"), "2022-2025.11": ("后", "2022", "2025"), "2016-2018.11": ("前", "2016", "2018")}; sig = {}
    for tag, per in TRADE.items():
        for e, s in S.items():
            ic, top = inside(s, per); w = s.unstack(); w.columns = [c[2:] for c in w]; q = {}
            for t in ic.index: z = pd.DataFrame({"b": band.loc[t], "s": w.loc[t], "y": y3.loc[t]}).dropna(); p = z.groupby("b")["y"].rank(pct=True); up = z.groupby("b")["s"].rank(ascending=False, method="first") <= 20; q[t] = pd.concat([(p[up] > .75).groupby(z["b"][up]).mean(), (p[up] <= .25).groupby(z["b"][up]).mean()], keys=["前", "后"])
            sig[tag, e] = ic, top, pd.DataFrame(q).T
    for span, (tag, a, b) in spans.items():
        for w, (suf, n) in WAY.items():
            D = [net(f"{tag}_随机{s}{suf}").loc[a:b] for s in range(20)]; F = pd.DataFrame([facts(r) for r in D]); M = pd.concat([mon(r) for r in D], axis=1); base = M.mean(axis=1); each = F["扣费年化"]; rows.append({"时间": span, "范围": w, "方法": "随机（20组平均）"} | F.mean().to_dict()); curves[span, w, "随机"] = base
            for e, name in MODEL.items():
                r = net(f"{tag}_{e}{suf}").loc[a:b]; m = mon(r); curves[span, w, name] = m; assert m.index.equals(base.index); lo, hi = Q.interval(m - base); ic, top, q = (x.loc[str(int(a) - 1) + "-12":str(int(b)) + ("-08" if b == "2025" else "-11")] for x in sig[tag, e]); k = list(range(1, n + 1))
                rows.append({"时间": span, "范围": w, "方法": name} | facts(r) | {"比同范围随机多": Q.yearly(m) - each.mean(), "下限": lo * 12, "上限": hi * 12, "超过几组随机": int((Q.yearly(m) > each).sum()), "回撤浅于几组随机": int((facts(r)["最大回撤"] > F["最大回撤"]).sum()), "档内Rank IC": ic[k].mean().mean(), "名单季度超额": top[k].mean().mean(), "进档内前25%": q["前"][k].mean().mean(), "进档内后25%": q["后"][k].mean().mean()})
        for name in [*MODEL.values(), "随机"]:
            for w in list(WAY)[1:]: d = curves[span, w, name] - curves[span, list(WAY)[0], name]; lo, hi = Q.interval(d); diff.append({"时间": span, "方法": name, "比较": f"{w} 减 全部100只", "每年差": d.mean() * 12, "下限": lo * 12, "上限": hi * 12})
            if name != "随机":
                for w in list(WAY)[1:]: d = (curves[span, w, name] - curves[span, w, "随机"]) - (curves[span, list(WAY)[0], name] - curves[span, list(WAY)[0], "随机"]); lo, hi = Q.interval(d); diff.append({"时间": span, "方法": name, "比较": f"选基优势之差：{w} 减 全部100只", "每年差": d.mean() * 12, "下限": lo * 12, "上限": hi * 12})
    T, F = pd.DataFrame(rows), pd.DataFrame(diff); Y = pd.DataFrame({f"{w} {m}": pd.concat([(1 + curves[s, w, m]).groupby(curves[s, w, m].index.year).prod() - 1 for s in ("2016-2018.11", "2019-2025.11")]) for w in list(WAY)[:3] for m in ("四路等权", "随机")}).rename_axis("年份").reset_index()
    pd.options.display.width = 270; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); print(F[F["方法"].isin(["四路等权", "随机"])].round(3).to_string()); print(Y.round(3).to_string())
    main = "2019-2025.11"; C = pd.DataFrame({k: (1 + curves[main, w, m]).cumprod() for k, w, m in (("四路 100只", list(WAY)[0], "四路等权"), ("四路 前三档60只", list(WAY)[1], "四路等权"), ("随机 100只", list(WAY)[0], "随机"), ("随机 前三档60只", list(WAY)[1], "随机"))}); C.index = C.index.astype(str); C = C.rename_axis("月份").reset_index(); json.dump({c: [round(v, 4) if not isinstance(v, str) else v for v in C[c]] for c in C}, open("data/screener/calm_curves.json", "w"), ensure_ascii=False)
    pct = ["扣费年化", "最大回撤", "年化波动率", "比同范围随机多", "下限", "上限", "名单季度超额", "进档内前25%", "进档内后25%"]; wb = Workbook(); wb.remove(wb.active)
    sheet(wb, "对比", T, ["每档选20只。换6/8/10：每月最多换几只。波动分档仍按全部基金计算。全部扣费。夏普比率按无风险利率2%。", "回撤和波动都是整个组合的。随机：同样的波动档、同样的换仓规则。2019年起一直持有，2022年以后是同一个组合的后半段。"], pct, ["夏普比率", "档内Rank IC"]); sheet(wb, "差距和误差", F, ["每年差的95%范围；跨过0就不能排除是运气。"], ["每年差", "下限", "上限"]); sheet(wb, "每年收益", Y, ["2018年和2025年只到11月。"], [c for c in Y if c != "年份"]); sheet(wb, "累计净值", C, ["2019年初为1。"])
    w = wb["累计净值"]; ch = LineChart(); ch.title = "累计净值"; ch.height, ch.width = 11, 24; ch.add_data(Reference(w, min_col=2, max_col=5, min_row=3, max_row=w.max_row), titles_from_data=True); ch.set_categories(Reference(w, min_col=1, min_row=4, max_row=w.max_row)); [setattr(s, "smooth", False) for s in ch.series]; w.add_chart(ch, "G3"); wb.save("exports/基金初筛_低波动三档对比.xlsx")
