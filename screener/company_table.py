"""Does buying wilder funds only from leading companies pay? After company_run.py: screener/.venv/bin/python -W ignore -m screener.company_table
Every gate is compared with funds drawn at random from all companies in the same two bands, draw by draw."""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import portfolio as Q, sources as S
from .calm_table import facts, mon, net
from .compare import load
from .rd.report import sheet

GATE = {"全部": "全部公司", "规模": "规模前20家", "经理数": "经理人数前20家", "产业覆盖": "产业覆盖前20家", "团队资源": "三项合计前20家", "不靠一位明星": "最不依赖明星的20家", "团队资源以外": "三项合计前20家以外"}
SPAN = {"2019-2025.11": ("后", "2019", "2025"), "2019-2021": ("后", "2019", "2021"), "2022-2025.11": ("后", "2022", "2025"), "2016-2018.11": ("前", "2016", "2018")}

if __name__ == "__main__":
    mk = load()[1]["funds"]; mk.index = pd.DatetimeIndex(mk.index).to_period("M"); rows, C = [], {}
    for span, (tag, a, b) in SPAN.items():
        N = {(e, g): net(f"{tag}_{e}_高_{g}").loc[a:b] for g in GATE for e in ["X01", *(f"随机{s}" for s in range(20))]}; m = {k: mon(v) for k, v in N.items()}; F = {k: facts(v) for k, v in N.items()}; up = mk.reindex(m["X01", "全部"].index) >= 0
        avg = {g: pd.concat([m[f"随机{s}", g] for s in range(20)], axis=1).mean(axis=1) for g in GATE}; draw = {g: pd.DataFrame([F[f"随机{s}", g] for s in range(20)]) for g in GATE}
        for how in ("随机选", "四路融合选"):
            for g, name in GATE.items():
                rnd = how == "随机选"; f = draw[g].mean().to_dict() if rnd else F["X01", g]; x = avg[g] if rnd else m["X01", g]; ref = avg["全部"] if rnd else m["X01", "全部"]; lo, hi = Q.interval(x - ref) if g != "全部" else (np.nan, np.nan)
                rows.append({"时间": span, "选基方法": how, "公司范围": name} | f | {"比全部公司每年多": f["扣费年化"] - (draw["全部"].mean()["扣费年化"] if rnd else F["X01", "全部"]["扣费年化"]), "下限": lo * 12, "上限": hi * 12, "20组里赢几组": int((draw[g]["扣费年化"] > draw["全部"]["扣费年化"]).sum()) if rnd else np.nan, "上涨月平均": x[up].mean(), "下跌月平均": x[~up].mean()}); C[span, how, name] = x
    T = pd.DataFrame(rows); Y = pd.DataFrame({f"{h} {n}": pd.concat([(1 + C[s, h, n]).groupby(C[s, h, n].index.year).prod() - 1 for s in ("2016-2018.11", "2019-2025.11")]) for h in ("随机选", "四路融合选") for n in ("全部公司", "三项合计前20家", "三项合计前20家以外", "最不依赖明星的20家")}).rename_axis("年份").reset_index()
    pd.options.display.width = 270; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); print(Y.round(3).to_string()); G = pd.read_pickle(S.HOME / "company_signal.pkl")
    wb = Workbook(); wb.remove(wb.active); sheet(wb, "公司范围对比", T, ["只选第四、第五档，每档20只，共40只，每月最多换4只，全部扣费。随机选是20组的平均。夏普比率按无风险利率2%。", "上涨月和下跌月按主动基金指数930950分。每年差的95%范围跨过0，就不能排除是运气。"], ["扣费年化", "最大回撤", "年化波动率", "比全部公司每年多", "下限", "上限", "上涨月平均", "下跌月平均"], ["夏普比率"])
    sheet(wb, "15个指标", G, ["IC：公司指标的档内名次和未来三个月收益名次的相关。方向在看结果前定好，正数表示符合预期。", "最后三项是综合分。公司业绩类指标不含这只基金自己。"], [], ["高波动 IC", "低波动 IC", "高波动 前20%季度超额%", "低波动 前20%季度超额%"]); sheet(wb, "每年收益", Y, ["2018年和2025年只到11月。"], [c for c in Y if c != "年份"])
    A, own = pd.read_pickle(S.HOME / "company.pkl"); last = A.index[-1][0]; Z = A.xs(max(t for t in A.index.unique(0) if t <= pd.Timestamp("2025-11-30"))).groupby("co").first(); Z["规模"] = np.exp(Z["规模"]); Z.insert(0, "公司", own.drop_duplicates("id").set_index("id").name.reindex(Z.index)); Z = Z.sort_values("规模", ascending=False).head(40).reset_index(drop=True); sheet(wb, "最近公司名单", Z, ["2025年11月底的指标，规模单位是亿元，只算主动权益基金。按规模排前40家。"], ["经理流失", "依赖明星"], []); wb.save("exports/基金初筛_高波动基金公司.xlsx")
