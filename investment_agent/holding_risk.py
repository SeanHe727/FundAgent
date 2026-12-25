"""How a price or total-return series looked to someone holding it: swings, the worst fall and whether it was made good, and how
often a purchase on a past day was in loss after one or three years. s is indexed by "YYYY-MM-DD" strings in order.
"""
import pandas as pd

r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)
days = lambda a, b: (pd.Timestamp(b) - pd.Timestamp(a)).days


def risk(s, start):
    """Swings and the worst fall from start on. Recovered = back to the earlier high; if it never got back, how far below it is now."""
    x = s[s.index >= start]; dd = x / x.cummax() - 1; low = dd.idxmin(); peak = dd[:low][dd[:low] >= 0].index[-1]      # the last day at the high, when it was reached more than once
    out = {"年化波动%": r2(x.pct_change().dropna().std() * 252**.5 * 100), "最大回撤%": r2(dd.min() * 100), "回撤最低日": low, "回撤前高点": peak}
    if dd.min() >= 0: return out
    back = x[low:][x[low:] >= x[peak]]
    if len(back): return {**out, "恢复日": back.index[0], "从前高点到恢复的天数": days(peak, back.index[0]), "从最低点到恢复的天数": days(low, back.index[0])}
    return {**out, "恢复日": f"到 {x.index[-1]} 还没有恢复", "最后一天比前高点低%": r2((x.iloc[-1] / x[peak] - 1) * 100)}


def common_days(series):
    """The same series, kept only on days that all of them have, so that purchases on the same days are compared."""
    x = pd.DataFrame(series).dropna(); return {k: x[k] for k in x}


def after_holding(s, start, years):
    """Buy at every value from start on and keep it for the given years, as far as the series reaches. None if no purchase is that old."""
    got = {}
    for day in s.index[s.index >= start]:
        end = (pd.Timestamp(day) + pd.DateOffset(years=years)).strftime("%Y-%m-%d")
        if end > s.index[-1]: break
        got[day] = (s[s.index <= end].iloc[-1] / s[day] - 1) * 100
    if not got: return None
    x = pd.Series(got); lost = x[x < 0]
    return {"买入日": f"{x.index[0]} 到 {x.index[-1]}", "买入日个数": len(x), "亏钱的买入日占比%": r2(len(lost) / len(x) * 100), "亏钱时的平均收益%": r2(lost.mean()) if len(lost) else "没有亏钱的买入日", "最差一次收益%": r2(x.min())}
