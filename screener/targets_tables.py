"""Stage 2 tables: one row for each target and model, differences from the percentile target with their 95% range, and how right the predicted returns are."""
import numpy as np, pandas as pd
from . import compare as C, daily as Y, portfolio as Q
from .matrix_data import OUT
from .matrix_eval import EARLY, MAIN, TRADE, quality, wide
from .matrix_tables import everyone, money
from .targets import MODELS, NEW, OLD, PLAN, TARGETS, order, path, ready

PERIODS = {"主要": (MAIN, "后"), "早期": (EARLY, "前")}; KEYS = ["RankIC", "档内RankIC", "扣风格RankIC", "前25%", "后25%", "平均超额收益"]


def by_rank(a, b): g = a.notna() & b.notna(); return a.where(g).rank(axis=1).corrwith(b.where(g).rank(axis=1), axis=1)


def tables():
    L = pd.read_parquet(OUT / "labels.parquet"); G = pd.read_parquet(OUT / "targets.parquet"); band, ret, pct = (wide(L[k]) for k in ("band", "return", "百分位")); own = wide(G["扣风格收益"].astype(float)); arr = order(L); S = ready() | {"E01": wide(L["人工六因子"])} | {f"原值平均 {t}": wide(pd.read_parquet(path(t, "原值平均"))["score"]) for t in NEW}; what = PLAN | {"E01": ("人工六因子", "")} | {f"原值平均 {t}": (t, "三模型原值平均") for t in NEW}
    rows, ser, net = [], {}, {}
    for pn, (per, tag) in PERIODS.items():
        al = everyone(S["E01"].notna(), tag); rows.append({"时间": pn, "目标": "全部基金（不扣费）"} | money(al, al)[0])
        for e, s in S.items():
            q, new = quality(arr(s), s, pct, ret, per); s, b = s.loc[q.index].reindex(columns=ret.columns), band.loc[q.index]; q["档内RankIC"] = pd.DataFrame({k: by_rank(s.where(b == k), ret.loc[q.index].where(b == k)) for k in range(1, 6)}).mean(axis=1); q["扣风格RankIC"] = by_rank(s, own.loc[q.index]); ser[pn, e] = q; o = {}
            f = OUT.parent / f"report_daily_{tag}_{OLD.get(what[e], e)}.parquet"
            if f.exists(): v = pd.read_parquet(f); o, net[pn, e] = money(v["return"] - v["cost"], al)
            rows.append({"时间": pn, "目标": what[e][0], "模型": MODELS.get(what[e][1], what[e][1])} | q[KEYS].mean().to_dict() | {"每月新增只数": new} | o)
    T = pd.DataFrame(rows); E = {v: k for k, v in PLAN.items()}; D = []
    def compare(pn, name, a, b):
        line = {"时间": pn, "比较": name}
        for k in KEYS: d = sum(ser[pn, x][k] - ser[pn, y][k] for x, y in zip(a, b)) / len(a); lo, hi = Q.interval(d); line |= {k: d.mean(), k + " 低": lo, k + " 高": hi}
        if all((pn, x) in net for x in a + b): d = sum(net[pn, x] - net[pn, y] for x, y in zip(a, b)) / len(a); lo, hi = Q.interval(d); line |= {"每年收益": d.mean() * 12, "每年收益 低": lo * 12, "每年收益 高": hi * 12}
        D.append(line)
    for pn in PERIODS:
        for t in TARGETS:
            if t != "百分位": compare(pn, f"{t} − 百分位（三个模型平均）", [E[t, m] for m in list(MODELS)[:3]], [E["百分位", m] for m in list(MODELS)[:3]]); compare(pn, f"{t} − 百分位（三模型等权）", [E[t, "三模型等权"]], [E["百分位", "三模型等权"]])
        compare(pn, "扣风格收益 − 超额收益（三模型等权）", [E["扣风格收益", "三模型等权"]], [E["超额收益", "三模型等权"]])
        for t in TARGETS: compare(pn, f"{t} 三模型等权 − 人工六因子", [E[t, "三模型等权"]], ["E01"])
    D = pd.DataFrame(D); H, K = [], []
    for m in ("lgb", "forest", "ridge", "原值平均"):          # how right the predicted return itself is, against two answers that need no model
        p = pd.read_parquet(path("绝对收益", m))["score"]; z = pd.DataFrame({"p": p, "y": L["return"]}).dropna()
        past = L["return"].groupby(level=0).mean(); known = past.expanding().mean().shift(3); z["mean"] = known.reindex(z.index.get_level_values(0)).values
        for pn, (per, _) in PERIODS.items():
            w = z.loc[per[0]:per[1]]; mm = w.groupby(level=0).mean(); one = lambda x: dict(平均误差=(w.y - x).abs().mean(), 均方根误差=((w.y - x) ** 2).mean() ** .5)
            H += [{"时间": pn, "预测": MODELS.get(m, "三模型原值平均")} | one(w.p) | {"涨跌方向对的比例": ((w.p > 0) == (w.y > 0)).mean(), "市场平均的相关": mm.p.corr(mm.y), "月数": len(mm)}] + ([{"时间": pn, "预测": "一直猜历史平均"} | one(w["mean"]) | {"涨跌方向对的比例": ((w["mean"] > 0) == (w.y > 0)).mean(), "市场平均的相关": mm["mean"].corr(mm.y), "月数": len(mm)}, {"时间": pn, "预测": "一直猜 0"} | one(0)] if m == "lgb" else [])
            if m == "原值平均": g = w.groupby(pd.cut(w.p, [-9, -.05, 0, .05, .1, 9], labels=["低于 -5%", "-5% 到 0", "0 到 5%", "5% 到 10%", "10% 以上"]), observed=False); K.append(pd.DataFrame({"时间": pn, "基金次数": g.size(), "出现的月数": g.apply(lambda d: d.index.get_level_values(0).nunique()), "平均预测": g.p.mean(), "实际平均": g.y.mean(), "实际上涨比例": g.y.apply(lambda y: (y > 0).mean())}).rename_axis("预测的三个月收益").reset_index())
    H, K = pd.DataFrame(H), pd.concat(K); pd.to_pickle(dict(table=T, diff=D, right=H, steps=K, ser=ser, net=net), OUT / "stage2.pkl"); pd.options.display.width = 260; pd.options.display.max_columns = 40; pd.options.display.unicode.east_asian_width = True
    print(T.round(3).to_string(index=False)); print(D[["时间", "比较"] + [c for c in D if c.split()[0] in ("档内RankIC", "扣风格RankIC", "平均超额收益", "每年收益")]].round(3).to_string(index=False)); print(H.round(3).to_string(index=False)); print(K.round(3).to_string(index=False))
