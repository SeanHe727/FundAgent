"""Tables of the experiment matrix. Every comparison is month by month between settings that differ in one thing only."""
import numpy as np, pandas as pd
from . import compare as C, daily as Y, portfolio as Q
from .matrix_data import LOOK, OUT
from .matrix_eval import EARLY, KINDS, LABELS, MAIN, NAMES, PLAN, TRADE, quality

PERIODS = {"主要 2018.12-2025.8": (MAIN, "后"), "早期 2015.12-2018.11": (EARLY, "前")}; M3 = ["前25%", "中间50%", "后25%", "平均超额收益", "RankIC"]
PAIR = {}          # each setting's control, as in Sean's matrix
for e, (n, lab, kind) in PLAN.items():
    if n: b = int(e[1:]) - KINDS.index(kind); PAIR[e] = {"lgb": "E01", "三模型nnls": f"E{b + 4:02d}", "三模型ridge": f"E{b + 4:02d}", "四路等权": f"E{b + 4:02d}", "四路nnls": f"E{b + 5:02d}", "四路ridge": f"E{b + 6:02d}"}.get(kind, f"E{b:02d}")


def everyone(ok, tag):
    """All funds of the pool in equal parts, set back to equal each month, no fees, daily. Nobody earns the first day, because the lists are bought at its closing value."""
    D = Y.load()[0].reindex(columns=ok.columns); u, v = TRADE[tag]; ms = list(ok.index); out = []
    for t in ok.loc[u:v].index:
        i = ms.index(t); end = ms[i + 1] if i + 1 < len(ms) else C.SEAL; w = D.loc[(D.index > t) & (D.index <= end), ok.columns[ok.loc[t]]]; c = (1 + w.fillna(0)).cumprod().mean(axis=1); out.append(c / c.shift(1).fillna(1) - 1)
    r = pd.concat(out); r.iloc[0] = 0; return r


def money(r, al):
    mon = lambda z: (1 + z).groupby(z.index.to_period("M")).prod() - 1; r = r.reindex(al.index).fillna(0); m, a = mon(r), mon(al); lv = (1 + r).cumprod(); down = a < 0
    return {"扣费后年化": Q.yearly(m), "最大回撤": (lv / lv.cummax().clip(lower=1) - 1).min(), "下跌月承受": m[down].mean() / a[down].mean(), "上涨月跟上": m[~down].mean() / a[~down].mean()}, m


def tables(S, arr, pct, ret):
    rows, ser, net, effect = [], {}, {}, []
    for pn, (per, tag) in PERIODS.items():
        al = everyone(S["E01"].notna(), tag); o, m = money(al, al); rows.append({"时间": pn, "实验编号": "全部基金（不扣费）"} | o); net[pn, "all"] = m; ix = C.S.index("930950").pct_change(fill_method=None).reindex(al.index).fillna(0); ix.iloc[0] = 0; rows.append({"时间": pn, "实验编号": "偏股基金指数"} | money(ix, al)[0])
        for e, s in S.items():
            q, new = quality(arr(s), s, pct, ret, per); ser[pn, e] = q; o = {}; f = OUT.parent / f"report_daily_{tag}_{e}.parquet"
            if f.exists(): v = pd.read_parquet(f); o, net[pn, e] = money(v["return"] - v["cost"], al)
            rows.append({"时间": pn, "实验编号": e} | q.mean().to_dict() | {"每月新增只数": new} | o)
        def compare(what, a, b):
            """a and b: lists of settings, matched one to one; their monthly differences are averaged first, so one line is one question. Pairs with a setting that is not ready are left out."""
            z = [(x, y) for x, y in zip(a, b) if x in S and y in S]; a, b = [x for x, _ in z], [y for _, y in z]
            if not z: return
            d = sum(ser[pn, x] - ser[pn, y] for x, y in zip(a, b)) / len(a); line = {"时间": pn, "问题": what, "对照组数": len(a)}
            for k in M3: lo, hi = Q.interval(d[k], 6); line |= {k: d[k].mean(), k + " 低": lo, k + " 高": hi}
            if all((pn, x) in net for x in [*a, *b]): z = sum(net[pn, x] - net[pn, y] for x, y in zip(a, b)) / len(a); lo, hi = Q.interval(z, 6); line |= {"动态调仓每年": z.mean() * 12, "动态调仓每年 低": lo * 12, "动态调仓每年 高": hi * 12, "回撤": np.mean([R_[x] - R_[y] for x, y in zip(a, b)])}
            effect.append(line)
        R_ = {r["实验编号"]: r.get("最大回撤", np.nan) for r in rows if r["时间"] == pn}; E = {v: k for k, v in PLAN.items()}; sets = [(n, l) for n in LOOK for l in LABELS]; pick = lambda kind: [E[n, l, kind] for n, l in sets]
        compare("标签：标准化 − 百分位", [E[n, "标准化", k] for n in LOOK for k in KINDS], [E[n, "百分位", k] for n in LOOK for k in KINDS])
        for n in (6, 24): compare(f"参考周期：{n}个月 − 12个月", [E[n, l, k] for l in LABELS for k in KINDS], [E[12, l, k] for l in LABELS for k in KINDS])
        for k in KINDS: compare(f"方法：{NAMES[k]} − 人工六因子", pick(k), ["E01"] * 6)
        for a, b in (("forest", "lgb"), ("ridge", "lgb"), ("double", "lgb"), ("三模型等权", "lgb"), ("double", "三模型等权"), ("三模型nnls", "三模型等权"), ("三模型ridge", "三模型等权"), ("四路nnls", "四路等权"), ("四路ridge", "四路等权")): compare(f"方法：{NAMES[a]} − {NAMES[b]}", pick(a), pick(b))
        compare("加入人工六因子：四路 − 三模型", *([x for h in ("等权", "nnls", "ridge") for x in pick(k + h)] for k in ("四路", "三模型")))
        for e in S:
            if e != "E01": compare(f"{e} − {PAIR[e]}", [e], [PAIR[e]])
    pd.DataFrame(rows).to_csv(OUT / "table.csv", index=False); pd.DataFrame(effect).to_csv(OUT / "effects.csv", index=False); pd.to_pickle((ser, net), OUT / "months.pkl")
    pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True
    T = pd.DataFrame(rows); T.insert(2, "方法", [NAMES.get(PLAN[e][2], PLAN[e][2]) if e in PLAN else "" for e in T["实验编号"]]); T.insert(3, "设定", [f"{PLAN[e][0]} {PLAN[e][1]}" if e in PLAN and PLAN[e][0] else "" for e in T["实验编号"]]); num = T.select_dtypes("number").columns.drop("每月新增只数"); T[num] = (T[num] * 100).round(1)
    for pn, z in T.groupby("时间", sort=False): print("\n##", pn); print(z.drop(columns="时间").round(1).to_string(index=False))
    Z = pd.DataFrame(effect); Z = Z[~Z["问题"].str.match(r"^E\d")]; num = Z.select_dtypes("number").columns.drop("对照组数"); Z[num] = (Z[num] * 100).round(1)
    for pn, z in Z.groupby("时间", sort=False): print("\n##", pn); print(z.drop(columns="时间").to_string(index=False))
