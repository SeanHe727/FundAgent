"""How a price or total-return series looked to someone holding it: swings, the worst fall and whether it was made good, and how
often a purchase on a past day was in loss after one or three years. s is indexed by "YYYY-MM-DD" strings in order.
"""
import pandas as pd

r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)
MONTHS_NEEDED = 12      # fewer months say nothing about rising and falling markets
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


def longest_wait(s, start):
    """The longest time from start on that a holder waited for a high to come back: {从, 到, 天数, 回到了}. None if the series never fell."""
    x = s[s.index >= start]; high, at, best = x.iloc[0], x.index[0], None
    for d, v in x.items():
        if v < high and d != x.index[-1]: continue
        if v < high or days(at, d) and (x[(x.index > at) & (x.index < d)] < high).any():
            if not best or days(at, d) > best["天数"]: best = {"从": at, "到": d, "天数": days(at, d), "回到了": bool(v >= high)}
        if v >= high: high, at = v, d
    return best


def both_ways(fund, index, start):
    """Whole calendar months from start on, split by whether the index rose or fell: how many, the average return of each, and in how many the fund did better. None below MONTHS_NEEDED months."""
    x = pd.DataFrame({"fund": fund, "index": index}).dropna(); x = x[x.index <= min(fund.index[-1], index.index[-1])]; last = pd.Timestamp(x.index[-1])
    ends = x.groupby(x.index.str[:7]).tail(1); ends = ends[ends.index >= start]
    if (last + pd.offsets.BDay(1)).month == last.month: ends = ends[ends.index < x.index[-1]]      # the month is not over yet
    r = (ends / ends.shift() - 1).dropna() * 100
    if len(r) < MONTHS_NEEDED: return None
    part = lambda y: {"月数": len(y), "基金平均%": r2(y.fund.mean()), "指数平均%": r2(y["index"].mean()), "基金更好的月数": int((y.fund > y["index"]).sum())}
    return {"从": ends.index[0], "到": ends.index[-1], "指数上涨的月份": part(r[r["index"] > 0]), "指数没有上涨的月份": part(r[r["index"] <= 0])}
