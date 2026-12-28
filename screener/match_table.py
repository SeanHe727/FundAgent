"""Company points added to the four-way score in the two wilder bands. After match_run.py and company_run.py: screener/.venv/bin/python -W ignore -m screener.match_table"""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import portfolio as Q, sources as S
from .calm_table import facts, mon, net
from .company_table import SPAN
from .match import NEW
from .rd.report import sheet

WAY = {"四路融合": "X01_高_全部", "同行业深度": "高分_同行业深度", "公司三项": "高分_公司三项", "四路加不依赖明星": "高分_四路加依赖明星", "四路加经理人数": "高分_四路加经理数", "四路加同行业深度": "高分_四路加同行业深度", "四路加公司三项": "高分_四路加公司三项"}
if __name__ == "__main__":
    rows = []
    for span, (tag, a, b) in SPAN.items():
        D = [net(f"{tag}_随机{s}_高_全部").loc[a:b] for s in range(20)]; F = pd.DataFrame([facts(r) for r in D]); base = pd.concat([mon(r) for r in D], axis=1).mean(axis=1); four = mon(net(f"{tag}_X01_高_全部").loc[a:b]); rows.append({"时间": span, "选法": "随机（20组平均）"} | F.mean().to_dict())
        for k, n in WAY.items(): r = net(f"{tag}_{n}").loc[a:b]; m = mon(r); lo, hi = Q.interval(m - base); l4, h4 = Q.interval(m - four) if k != "四路融合" else (np.nan, np.nan); f = facts(r); rows.append({"时间": span, "选法": k} | f | {"比随机每年多": f["扣费年化"] - F["扣费年化"].mean(), "下限": lo * 12, "上限": hi * 12, "超过几组随机": int((f["扣费年化"] > F["扣费年化"]).sum()), "比四路每年多": f["扣费年化"] - facts(net(f"{tag}_X01_高_全部").loc[a:b])["扣费年化"], "比四路下限": l4 * 12, "比四路上限": h4 * 12})
    T = pd.DataFrame(rows); pd.options.display.width = 250; pd.options.display.max_columns = 30; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string())
    G = pd.read_pickle(S.HOME / "match_signal.pkl").replace({"依赖明星": "不依赖明星"}); G["扣掉"] = G["扣掉"].str.replace("依赖明星", "不依赖明星"); wb = Workbook(); wb.remove(wb.active)
    sheet(wb, "加分回测", T, ["只选第四、第五档，每档20只，共40只，每月最多换4只，全部扣费。公司三项是不依赖明星、经理人数、同行业深度的平均名次。", "加分：四路名次和公司名次各占一半。每年差的95%范围跨过0，就不能排除是运气。"], [c for c in T if c not in ("时间", "选法", "夏普比率", "超过几组随机")], ["夏普比率"])
    sheet(wb, "行业匹配指标", G, ["IC：档内名次和未来三个月收益名次的相关。扣掉：先去掉这些指标能解释的部分。范围是95%。"], [], ["高波动 IC", "下限", "上限", "低波动 IC"]); sheet(wb, "指标说明", pd.DataFrame([{"指标": k, "含义": v} for k, v in NEW.items()]), ["行业是用净值和10个行业指数推算的，不是真实持仓。行业相近：行业推算结果的相关高于0.5，越像权重越大。"]); wb.save("exports/基金初筛_高波动行业匹配.xlsx")
