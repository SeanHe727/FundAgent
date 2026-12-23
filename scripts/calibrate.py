"""Stress calibration from history. Reads saved data only; writes reports/stress_history.csv, stress_mixes.csv and prints the rest.

Tier mapping is an assumption: low = pure bond (the worst of money/short/pure), medium = mixed bond, high = equity index.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store
from investment_agent.metrics import Series
from investment_agent.risk import SHOCK_SETS, RiskSettings, stress

C, T, OUT, END = ROOT / "data/calibration", ROOT / "data/tables", ROOT / "reports", "2026-12-18"
STALE = pd.Timedelta(days=15)              # longest normal holiday gap is 13 days; anything longer is a hole in the source


def idx(path):
    s = pd.read_csv(path, parse_dates=["date"]).set_index("date")["value"].sort_index()
    if s.index[1] - s.index[0] > STALE and s.iloc[0] == s.iloc[1]: s = s.iloc[1:]      # lone 2002-12-31 placeholder
    return s[:END]


def fund(code):
    g = Series(Store(ROOT / "data/fund_pit.sqlite"), code, "2026-12-22"); d = sorted(g.values)
    s = pd.Series(dict(g.growth(d[0], d[-1]))); s.index = pd.to_datetime(s.index); s = s.cumprod(); s.loc[pd.Timestamp(d[0])] = 1.0
    return s.sort_index()[:END]


def value_at(s, days):
    """Last value on or before each day; NaN when the source has a hole there."""
    days = pd.DatetimeIndex(days); pos = s.index.searchsorted(days, side="right") - 1
    v = pd.Series(s.to_numpy()[pos.clip(0)], index=days)
    v[(pos < 0) | ((days - s.index[pos.clip(0)]) > STALE)] = float("nan")
    return v


def mdd(s):
    d = s / s.cummax() - 1; low = d.idxmin(); top = s[:low].idxmax(); back = s[low:][s[low:] >= s[top]]
    return d.min(), top, low, back.index[0] if len(back) and d.min() < 0 else None


def worst(s, months):
    start = s.index - pd.DateOffset(months=months)
    r = pd.Series(s.to_numpy() / value_at(s, start).to_numpy() - 1, index=s.index)
    return r.min(), r.idxmin() - pd.DateOffset(months=months), r.idxmin()


def replay(weights, series, since=None):
    """Monthly rebalanced mix with no fees."""
    d = pd.concat(series, axis=1, sort=True).ffill().dropna()[since:]; r = d.pct_change().fillna(0).to_numpy(); hold, out, month = list(weights), [], None
    for day, x in zip(d.index, r):
        if month and (day.year, day.month) != month: total = sum(hold); hold = [total * w for w in weights]
        month = (day.year, day.month); hold = [h * (1 + z) for h, z in zip(hold, x)]; out.append(sum(hold))
    return pd.Series(out, index=d.index)


day = lambda x: "未恢复" if x is None else x.strftime("%Y-%m-%d")
if __name__ == "__main__":
    S = {"货币 | 中证货币基金 H11025": idx(C / "csi_H11025.csv"),
         "短债 | 中债综合财富(1年以下)": idx(T / "index_cbond_综合_财富_1年以下.csv"), "短债 | 中证短债 H11015": idx(C / "csi_H11015.csv"), "短债 | 006662 单只": fund("006662"),
         "纯债 | 中债新综合财富(总值)": idx(T / "index_cbond_新综合_财富_总值.csv"), "纯债 | 中证纯债债基 930609": idx(C / "csi_930609.csv"), "纯债 | 050027 单只": fund("050027"),
         "混合债 | 中证非纯债债基 930897": idx(C / "csi_930897.csv"), "混合债 | 中证债券基金 H11023": idx(C / "csi_H11023.csv"), "混合债 | 000171 单只": fund("000171"),
         "股票指数 | 中证被动股基 930891": idx(C / "csi_930891.csv"), "股票指数 | 沪深300价格 000300": idx(C / "csi_000300.csv"), "股票指数 | 100038 单只": fund("100038")}
    rows = []
    for n, s in S.items():
        v, a, b, r = mdd(s); holes = [f"{day(p)}~{day(q)}" for p, q in zip(s.index, s.index[1:]) if q - p > STALE]
        x = dict(series=n, start=day(s.index[0]), end=day(s.index[-1]), max_drawdown=round(v * 100, 2), peak=day(a), trough=day(b), recovered=day(r))
        for m in (1, 3, 12): w, p, q = worst(s, m); x |= {f"worst_{m}m": round(w * 100, 2), f"window_{m}m": f"{day(p)}~{day(q)}"}
        rows.append(x | dict(holes=" ".join(holes)))
    t = pd.DataFrame(rows).set_index("series"); t.to_csv(OUT / "stress_history.csv"); print(t.T.to_string())

    LOW, MED, HIGH = (S[k] for k in ("纯债 | 中债新综合财富(总值)", "混合债 | 中证非纯债债基 930897", "股票指数 | 中证被动股基 930891"))
    five = dict(货币=S["货币 | 中证货币基金 H11025"], 短债=S["短债 | 中债综合财富(1年以下)"], 纯债=LOW, 混合债=MED, 股票=HIGH)
    ends = pd.date_range("2007-12-31", "2026-11-30", freq="ME")
    m = pd.DataFrame({k: value_at(s, ends) for k, s in five.items()}).pct_change(fill_method=None).iloc[1:]
    print(f"\nmonths {day(m.index[0])}~{day(m.index[-1])}, n per category", m.notna().sum().to_dict()); print("monthly correlation\n", m.corr().round(2).to_string())
    for k in ("股票", "混合债", "纯债"):
        bad = m[m[k] <= m[k].quantile(0.1)]
        print(f"\nworst 10% months of {k} (n={len(bad)}): mean %", (bad.mean() * 100).round(2).to_dict(), "| share negative", {c: round(float((bad[c].dropna() < 0).mean()), 2) for c in bad})
    b3 = (m["纯债"] < 0) & (m["混合债"] < 0) & (m["股票"] < 0); print("\nmonths with pure bond, mixed bond and equity all negative:", int(b3.sum()), "of", len(m), "| worst by equity:", {day(i)[:7]: (x * 100).round(2).to_dict() for i, x in m[b3].nsmallest(3, "股票")[["纯债", "混合债", "股票"]].iterrows()})
    print("\neach category's worst fall since 2007-12-28, and the others over the same dates (%):")
    for k in ("纯债", "混合债", "股票"):
        v, a, b, _ = mdd(five[k]["2007-12-28":]); print(k, day(a), day(b), {c: round(float(value_at(s, [b]).iloc[0] / value_at(s, [a]).iloc[0] - 1) * 100, 2) for c, s in five.items()})

    tiers = pd.concat(dict(low=LOW, medium=MED, high=HIGH), axis=1, sort=True).ffill().dropna()["2007-12-28":]; tiers.index = tiers.index.strftime("%Y-%m-%d"); tiers.to_csv(C / "tiers.csv", index_label="day")
    pick = lambda col, names: {k: float(t.loc[n, col]) / 100 for k, n in zip(("low", "medium", "high"), names)}
    INDEX = ("纯债 | 中债新综合财富(总值)", "混合债 | 中证非纯债债基 930897", "股票指数 | 中证被动股基 930891"); ONE = ("纯债 | 050027 单只", "混合债 | 000171 单只", INDEX[2])
    sets = dict(start_values=dict(SHOCK_SETS["starting_values"]), worst_3m=pick("worst_3m", INDEX), worst_drawdown=pick("max_drawdown", INDEX), single_fund_drawdown=pick("max_drawdown", ONE))
    print("\nshock sets", sets); rows = []
    for a, b in (("worst_3m", "worst_3_months"), ("worst_drawdown", "worst_drawdown"), ("single_fund_drawdown", "single_fund")):
        assert all(abs(sets[a][k] - v) < 1e-9 for k, v in SHOCK_SETS[b]), f"risk.py {b} is out of date"
    long = (LOW, S["混合债 | 中证债券基金 H11023"], S["股票指数 | 沪深300价格 000300"])
    for mix in ((70, 20, 10), (60, 30, 10), (80, 15, 5), (80, 20, 0)):
        w = [q / 100 for q in mix]; x = dict(mix="/".join(map(str, mix)))
        for n, sh in sets.items(): x[n] = round(stress(dict(L=mix[0], M=mix[1], H=mix[2]), 100, dict(L="low", M="medium", H="high"), settings=RiskSettings(shocks=tuple(sh.items())))["loss"] * 100, 2)
        for n, ser in (("replay_2007_12", (LOW, MED, HIGH)), ("replay_2002_12", long)):
            v, a, b, r = mdd(replay(w, ser)); x |= {n: round(v * 100, 2), n + "_dates": f"{day(a)}~{day(b)}", n + "_recovered": day(r)}
        rows.append(x)
    r = pd.DataFrame(rows).set_index("mix"); r.to_csv(OUT / "stress_mixes.csv"); print(r.T.to_string())
    num = [c for c in r if not c.endswith(("dates", "recovered"))]; print("\nwithin 5% (loss strictly smaller than 5%)\n", (r[num] > -5).T.to_string())
