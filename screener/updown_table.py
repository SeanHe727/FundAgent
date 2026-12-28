"""Rising days and falling days learned apart, against the four-way blend, in the three calmer bands. After updown_run.py and calm_run.py: screener/.venv/bin/python -W ignore -m screener.updown_table"""
import sys
import numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from . import portfolio as Q, sources as S
from .calm_table import facts, mon, net
from .company_table import SPAN
from .rd.report import sheet
from .year_lines import lines

WAY = {"四路融合": "X01_低3换6", "三模型": "T24_低3换6", "历史双捕获率": "低分_历史双捕获率", "只看上涨模型": "低分_只看上涨模型", "只看下跌模型": "低分_只看下跌模型", "两路模型": "低分_两路模型"}
if sys.argv[1:] == ["eight"]: WAY = {"四路融合": "X01_低3换6", "上次6路": "低分_两路模型"} | {k: f"低分_{k}" for k in ("八路（原六因子）", "八路（六因子拆开）", "八路（两边取较低名次）", "上涨四路原", "下跌四路原")}
if __name__ == "__main__":
    G = pd.read_pickle(S.HOME / ("eight_signal.pkl" if sys.argv[1:] else "updown_signal.pkl")); rows, Y = [], {}
    for span, (tag, a, b) in SPAN.items():
        D = [net(f"{tag}_随机{s}_低3换6").loc[a:b] for s in range(20)]; F = pd.DataFrame([facts(r) for r in D]); base = pd.concat([mon(r) for r in D], axis=1).mean(axis=1); four = mon(net(f"{tag}_X01_低3换6").loc[a:b]); rows.append({"时间": span, "方法": "随机（20组平均）"} | F.mean().to_dict()); Y[span, "随机"] = base
        for k, n in WAY.items():
            r = net(f"{tag}_{n}").loc[a:b]; m = mon(r); Y[span, k] = m; lo, hi = Q.interval(m - base); l4, h4 = Q.interval(m - four) if k != "四路融合" else (np.nan, np.nan); f = facts(r); g = G[(G["时间"] == span) & (G["方法"] == {"四路融合": "四路", "上次6路": "两路模型"}.get(k, k))].iloc[0]
            rows.append({"时间": span, "方法": k} | f | {"比随机每年多": f["扣费年化"] - F["扣费年化"].mean(), "下限": lo * 12, "上限": hi * 12, "超过几组随机": int((f["扣费年化"] > F["扣费年化"]).sum()), "比四路每年多": f["扣费年化"] - facts(net(f"{tag}_X01_低3换6").loc[a:b])["扣费年化"], "比四路下限": l4 * 12, "比四路上限": h4 * 12} | g.drop(["时间", "方法"]).to_dict())
    T = pd.DataFrame(rows); year = lambda M: ((1 + M).groupby(M.index.year).prod() - 1).rename_axis("年份").reset_index(); W = year(pd.DataFrame({k: pd.concat([Y[s, k] for s in ("2016-2018.11", "2019-2025.11")]) for k in ("随机", *WAY)})); H = year(lines()); pd.options.display.width = 280; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); print(W.round(3).to_string())
    wb = Workbook(); wb.remove(wb.active); sheet(wb, "低波动两路对比", T, ["第一至第三档，每档20只，共60只，每月最多换6只，全部扣费。两路（6路）：上涨日和下跌日各三个模型。八路：每边再加一路人工六因子，每边先融合，两边再各占一半。", "范围是95%；跨过0就不能排除是运气。"], [c for c in T if c not in ("时间", "方法", "夏普比率", "超过几组随机") and "IC" not in c], ["夏普比率", *[c for c in T if "IC" in c]]); sheet(wb, "低波动每年", W, ["2018年和2025年只到11月。"], [c for c in W if c != "年份"]); sheet(wb, "高波动每年", H, ["第四、第五档，每档20只，每月最多换4只，扣费。公司规模：只在当时主动权益规模前20家公司里随机选，20组平均。"], [c for c in H if c != "年份"])
    sheet(wb, "下跌捕获率定义", pd.DataFrame([("市场基准", "中证主动股基指数 930950 的月收益"), ("公式", "基金在市场下跌月的平均月收益 ÷ 市场在同样这些月的平均月收益"), ("时间", "截至当月底，往前36个月；下跌月指930950当月收益小于0"), ("最少有效月份", "至少5个下跌月有基金收益，不够就按档内中间名次处理"), ("历史不足三年", "用已有的月份计算；进入基金池本来就要求至少24个月"), ("排序", "在同一波动档里从低到高，越低越好"), ("选取", "第四、第五档各取前20只，每月最多换4只")], columns=["项目", "规定"]), [])
    for n, k in (("低波动每年", len(W.columns)), ("高波动每年", len(H.columns))): w = wb[n]; ch = LineChart(); ch.title = "每年收益"; ch.height, ch.width = 10, 20; ch.add_data(Reference(w, min_col=2, max_col=k, min_row=3, max_row=w.max_row), titles_from_data=True); ch.set_categories(Reference(w, min_col=1, min_row=4, max_row=w.max_row)); [setattr(s, "smooth", False) for s in ch.series]; w.add_chart(ch, f"A{w.max_row + 3}")
    wb.save("exports/基金初筛_涨跌八路模型.xlsx" if sys.argv[1:] else "exports/基金初筛_涨跌两路模型.xlsx")
