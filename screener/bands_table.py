"""The traded results of screener.bands_look and one Excel file. screener/.venv/bin/python -m screener.bands_table"""
import numpy as np, pandas as pd
from openpyxl import Workbook
from . import portfolio as Q
from .bands_look import HOW, L, PN, TARGET, band, label, y3
from .matrix_data import OUT
from .matrix_eval import TRADE
from .rd.report import sheet
from .sources import index

if __name__ == "__main__":
    ix = index("930950").pct_change(fill_method=None); rep = lambda n: pd.read_parquet(OUT.parent / f"report_daily_{n}.parquet"); mon = lambda z: (1 + z).groupby(z.index.to_period("M")).prod() - 1; names = [f"B{c}{i}{w}" for c in "DSR" for i in range(5) for w in ("档", "总") if not (c == "D" and w == "总")]; rows, N = [], {}
    for tag, per in TRADE.items():
        D = [rep(f"{tag}_随机{s}") for s in range(20)]; net = lambda r: r["return"] - r["cost"]; rnd = pd.concat([mon(net(r)) for r in D], axis=1); base = rnd.mean(axis=1); each = rnd.apply(Q.yearly); x = ix.reindex(D[0].index).fillna(0); x.iloc[0] = 0
        fall = lambda v: ((1 + v).cumprod() / (1 + v).cumprod().cummax().clip(lower=1) - 1).min(); rows.append({"时间": PN[tag], "目标": "", "模型": "随机选（20组平均）", "选法": "每档20只", "扣费年化": each.mean(), "比930950多": np.mean([(net(r) - x).mean() * 238 for r in D]), "最大回撤": np.mean([fall(net(r)) for r in D])})
        for n in ["X01", "T24", "E01", *names]:
            r = net(rep(f"{tag}_{n}")); m = mon(r); N[tag, n] = m; assert m.index.equals(base.index); lo, hi = Q.interval(m - base); t, h, w = label(n) if n[0] == "B" else ("档内排名", {"X01": "四路融合（现有）", "T24": "三模型（现有）", "E01": "人工六因子"}[n], "每档20只"); s = pd.read_parquet(OUT.parent / f"scores/{tag}_{n}.parquet"); s.columns = [c[2:] for c in s]; top = s.rank(axis=1, ascending=False, method="first") <= 100; T = [d for d in s.index if d <= pd.Timestamp("2025-08-31")]; b = band.loc[T].where(top.loc[T].reindex(columns=band.columns, fill_value=False)); p = y3.loc[T].rank(axis=1, pct=True).where(b.notna()); k = p.notna().sum(axis=1); H = pd.read_parquet(OUT.parent / f"held_daily_{tag}_{n}.parquet"); H.columns = [c[2:] for c in H]
            rows.append({"时间": PN[tag], "目标": t, "模型": h, "选法": w, "扣费年化": Q.yearly(m), "比930950多": (r - x).mean() * 238, "最大回撤": fall(r), "比随机多": Q.yearly(m) - Q.yearly(base), "下限": lo * 12, "上限": hi * 12, "名单进前25%": ((p > .75).sum(axis=1) / k).mean(), "名单进后25%": ((p <= .25).sum(axis=1) / k).mean(), "波动率": r.std() * 244 ** .5, "名单里最高波动档只数": (b == 5).sum(axis=1).mean(), "最低波动档只数": (b == 1).sum(axis=1).mean()})
    T = pd.DataFrame(rows); pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True; print(T.round(3).to_string()); S, _ = pd.read_pickle("data/screener/bands_signal.pkl")
    diff = []
    for tag in TRADE:
        for c in "DSR":
            for w in ("档", "总"):
                if (tag, f"B{c}0{w}") in N:
                    for a in (1, 3): d = N[tag, f"B{c}{a}{w}"] - N[tag, f"B{c}0{w}"]; lo, hi = Q.interval(d); diff.append({"时间": PN[tag], "比较": f"{'，'.join(label(f'B{c}{a}{w}'))} 减 统一模型", "每年差": d.mean() * 12, "下限": lo * 12, "上限": hi * 12})
            if c != "D":
                for i in (0, 1): d = N[tag, f"B{c}{i}总"] - N[tag, f"B{c}{i}档"]; lo, hi = Q.interval(d); diff.append({"时间": PN[tag], "比较": f"{'，'.join(label(f'B{c}{i}总'))} 减 每档20只", "每年差": d.mean() * 12, "下限": lo * 12, "上限": hi * 12})
    F = pd.DataFrame(diff); print(F.round(3).to_string())
    note = ["主要：2019-01 到 2025-11；早期：2016-01 到 2018-11。24个月输入，预测未来3个月，每季度重训，3个随机种子取平均，每月最多换10只，扣费。", "叶子100：每个叶子最少100条数据（原来500），因为分档后每个模型只有约五分之一的数据。"]
    wb = Workbook(); wb.remove(wb.active); sheet(wb, "回测", T, note, ["扣费年化", "比930950多", "最大回撤", "比随机多", "下限", "上限", "名单进前25%", "名单进后25%", "波动率"]); sheet(wb, "预测能力", S.round(4), [note[0], "超额：每档分数最高的20只，未来3个月比同档平均多赚多少（%）。"]); sheet(wb, "差距和误差", F, ["每年差的95%范围，范围跨过0就不能排除是运气。"], ["每年差", "下限", "上限"]); wb.save("exports/基金初筛_波动分档建模.xlsx")
