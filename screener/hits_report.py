"""Heat maps and one Excel file from hits.py. screener/.venv/bin/python -W ignore -m screener.hits_report"""
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Font
from . import sources as S
from .hits import ALL, BANDS, SIDE, SPAN, WAY
from .rd.report import sheet

plt.rcParams.update({"font.family": "Hiragino Sans GB", "axes.unicode_minus": False, "text.color": "#222222", "axes.labelcolor": "#555555", "xtick.color": "#555555", "ytick.color": "#555555"}); MAP = LinearSegmentedColormap.from_list("d", ["#c83b3b", "#efefef", "#2468b8"]); NORM = TwoSlopeNorm(10, 0, 40); NAME = {"Beta60天": "60 天 Beta", "Beta120天": "120 天 Beta"}


def cells(H, side, way, sp, bands):
    n = H[side, way]; t = n.index.get_level_values(0); a, b = (SPAN | {ALL: ("2015-12", "2025-08")})[sp]; m = (t >= a) & (t < pd.Timestamp(b) + pd.DateOffset(months=1)) & n.index.get_level_values(1).isin(bands); return n[m].groupby([n[m].index.get_level_values(1), n[m].index.get_level_values(2)]).mean().groupby(level=1).mean()


def draw(H, rows, cols, make, title, to, tops, lefts):
    f, ax = plt.subplots(len(rows), len(cols), figsize=(3.7 * len(cols) + .6, 4.1 * len(rows) + 1.2), squeeze=False)
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            z = make(r, c).values[::-1, ::-1] * 100; x = ax[i][j]; x.imshow(z, cmap=MAP, norm=NORM, aspect="equal"); x.set_xticks(range(10), [f"{10 * k + 10}" for k in range(10)], fontsize=7); x.set_yticks(range(10), [f"{10 * k + 10}" for k in range(10)], fontsize=7); x.tick_params(length=0); [s.set_visible(False) for s in x.spines.values()]; x.set_xticks(np.arange(-.5, 10), minor=True); x.set_yticks(np.arange(-.5, 10), minor=True); x.grid(which="minor", color="white", lw=1.5); x.tick_params(which="minor", length=0)
            for a in range(10):
                for b in range(10): x.text(b, a, f"{z[a, b]:.0f}", ha="center", va="center", fontsize=6.5, color="white" if z[a, b] > 27 or z[a, b] < 1.5 else "#222222")
            x.set_title(f"{lefts[i]}，{tops[j]}", fontsize=10); x.set_xlabel("实际排名（前 %）", fontsize=8) if i == len(rows) - 1 else None; x.set_ylabel("预测排名（前 %）", fontsize=8) if j == 0 else None
    f.suptitle(title, fontsize=13, x=.02, ha="left", y=.995); f.text(.02, .97 if len(rows) > 2 else .945, "每行合计 100%。随便猜每格都是 10%，蓝色表示高于 10%，红色表示低于 10%。左上角是预测和实际都最好。", fontsize=9, color="#555555", va="top"); f.subplots_adjust(left=.05 if len(cols) > 3 else .07, right=.985, bottom=.07 if len(rows) < 3 else .04, top=.86 if len(rows) < 3 else .93, wspace=.14, hspace=.22); f.savefig(to, dpi=170, facecolor="white"); plt.close(f)


if __name__ == "__main__":
    A, B, D, corr, H, _ = pd.read_pickle(S.HOME / "hits.pkl"); every = [1, 2, 3]
    draw(H, SIDE, WAY, lambda r, c: cells(H, r, c, ALL, every), "预测排名和实际排名：第一至第三档平均，2016–2025.11", "exports/命中率热力图_四种方法.png", [NAME.get(w, w) for w in WAY], [f"{s}预测" for s in SIDE])
    R = [(s, w) for s in SIDE for w in ("三模型", "四模型")]; draw(H, R, list(SPAN), lambda r, c: cells(H, *r, c, every), "三模型和四模型：分三个时期", "exports/命中率热力图_三个时期.png", list(SPAN), [f"{s}{w}" for s, w in R])
    wb = Workbook(); wb.remove(wb.active); note = "上涨预测只和上涨日的实际表现比，下跌预测只和下跌日的实际表现比（跌得越少越好），都不看综合收益。名次在同一个月、同一个波动档里算。整体是三档平均。"
    P = A.pivot_table(index=["预测", "方法", "档", "时期"], columns="预测前", values="命中率", sort=False); P.columns = [f"前{round(c * 100)}%" for c in P]; sheet(wb, "命中率", P.reset_index(), [note, "例：前25%一列，是预测排进前25%的基金里，实际也排进前25%的比例。随便猜，命中率就等于列名里的比例。"], list(P.columns)); q = [c for c in B if "%" in c]; sheet(wb, "预测前25%落在哪", B, [note, "随便猜，每一段都是25%。"], q); c = ["进攻正确", "防御正确", "两边都正确", "只有进攻正确", "只有防御正确", "两边都错误"]; sheet(wb, "攻守同时前25%", D, ["预测的上涨名次和下跌名次都进前25%的基金。进攻正确：上涨日的实际表现进前25%；防御正确：下跌日的实际表现进前25%。前两列包含两边都正确的。", "这里按入选次数合并计算，因为有的月份没有基金入选。对照是全部基金。"], c); K = corr.pivot_table(index=["预测", "方法", "档"], columns="时期", values="排名相关性", sort=False).reset_index(); sheet(wb, "排名相关性", K, ["预测名次和实际名次的相关性，1是完全一致，0是没有关系。"], [], [*SPAN, ALL]); sheet(wb, "命中率误差范围", A, ["95%范围，按6个月一段重抽样。"], ["预测前", "命中率", "下限", "上限", "随机命中率"], ["是随机的几倍"])
    for s in SIDE:
        for w in WAY:
            x = wb.create_sheet(f"热力图_{s}_{w}"); x.append(["行：预测名次，列：实际名次，每行合计100%。随便猜每格都是10%。"]); 
            for bn, bs in reversed(BANDS.items()):
                for sp in (ALL, *SPAN):
                    z = cells(H, s, w, sp, bs).values[::-1, ::-1]; x.append([]); x.append([f"{bn}，{sp}"]); x.cell(x.max_row, 1).font = Font(bold=True); x.append(["预测＼实际", *[f"{10 * k}–{10 * k + 10}%" for k in range(10)]]); a = x.max_row + 1
                    for k, r in enumerate(z): x.append([f"{10 * k}–{10 * k + 10}%", *map(float, r)])
                    for row in x.iter_rows(min_row=a, max_row=x.max_row, min_col=2, max_col=11):
                        for v in row: v.number_format = "0.0%"
                    x.conditional_formatting.add(f"B{a}:K{x.max_row}", ColorScaleRule(start_type="num", start_value=0, start_color="E28A8A", mid_type="num", mid_value=.1, mid_color="F5F5F5", end_type="num", end_value=.4, end_color="4C86C6"))
            x.column_dimensions["A"].width = 16
    wb.save("exports/基金初筛_涨跌预测命中率.xlsx")
