"""The five-sided score against the four-way blend and random picks in the two wilder bands. After match_run.py PART OF five: screener/.venv/bin/python -W ignore -m screener.five_table"""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import portfolio as Q, sources as S
from .calm_table import facts, mon, net
from .company_table import SPAN
from .five import SIDE
from .rd.report import sheet

WAY = {"四路融合": "X01_高_全部", "公司三指标": "高分_公司三指标", "五维评分": "高分_五维", "五维加四路": "高分_五维加四路", "下跌捕获率（事后加）": "高分_下跌捕获率", "四路加下跌捕获率（事后加）": "高分_四路加下跌捕获率"}
if __name__ == "__main__":
    G = pd.read_pickle(S.HOME / "five_signal.pkl"); rows, Y = [], {}
    for span, (tag, a, b) in SPAN.items():
        D = [net(f"{tag}_随机{s}_高_全部").loc[a:b] for s in range(20)]; F = pd.DataFrame([facts(r) for r in D]); base = pd.concat([mon(r) for r in D], axis=1).mean(axis=1); four = mon(net(f"{tag}_X01_高_全部").loc[a:b]); rows.append({"时间": span, "选法": "随机（20组平均）"} | F.mean().to_dict() | {"进前25%": .25, "进后25%": .25}); Y[span, "随机"] = base
        for k, n in WAY.items():
            r = net(f"{tag}_{n}").loc[a:b]; m = mon(r); Y[span, k] = m; lo, hi = Q.interval(m - base); l4, h4 = Q.interval(m - four) if k != "四路融合" else (np.nan, np.nan); f = facts(r); name = {"四路融合": "四路", "公司三指标": "公司", "五维评分": "五维", "下跌捕获率（事后加）": "下跌捕获率"}.get(k, k); g = G[(G["时间"] == span.replace("2016-2018.11", "2016-2018")) & (G["指标"] == name)]; g = g.iloc[0] if len(g) else {"进前25%": np.nan, "进后25%": np.nan}
            rows.append({"时间": span, "选法": k} | f | {"进前25%": g["进前25%"], "进后25%": g["进后25%"], "比随机每年多": f["扣费年化"] - F["扣费年化"].mean(), "下限": lo * 12, "上限": hi * 12, "超过几组随机": int((f["扣费年化"] > F["扣费年化"]).sum()), "比四路下限": l4 * 12, "比四路上限": h4 * 12})
    T = pd.DataFrame(rows); W = pd.DataFrame({k: pd.concat([(1 + Y[s, k]).groupby(Y[s, k].index.year).prod() - 1 for s in ("2016-2018.11", "2019-2025.11")]) for k in ("随机", *WAY)}).rename_axis("年份").reset_index(); pd.options.display.width = 250; pd.options.display.max_columns = 30; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); print(W.round(3).to_string())
    wb = Workbook(); wb.remove(wb.active); sheet(wb, "回测对比", T, ["只选第四、第五档，每档20只，共40只，每月最多换4只，全部扣费。进前25%和后25%：每月名单未来三个月在同档里的位置。", "范围是95%；跨过0就不能排除是运气。"], [c for c in T if c not in ("时间", "选法", "夏普比率", "超过几组随机")], ["夏普比率"]); sheet(wb, "每个指标", G, ["IC：同档名次和未来三个月收益名次的相关。方向在看结果前定好。"], ["名单季度超额", "超额下限", "超额上限", "进前25%", "进后25%"], ["高波动 IC", "IC下限", "IC上限", "低波动 IC"])
    sheet(wb, "每年收益", W, ["2018年和2025年只到11月。"], [c for c in W if c != "年份"]); sheet(wb, "评分规则", pd.DataFrame([{"维度": k, "原定权重": w, "实际权重": w / .9, "指标": i, "方向": "越高越好" if d > 0 else "越低越好"} for k, (w, p) in SIDE.items() for i, d in p.items()]), ["费用维度（原定10%）没有历史数据，暂缺；净值本身已经扣过管理费。行业漂移用净值推算，不是真实持仓。持仓集中度等下载完再补。"], ["原定权重", "实际权重"]); wb.save("exports/基金初筛_五维评分.xlsx")
