"""Checks on how a fund's NAV behaved, to complement the partial bond disclosure. No model, no network.

largest falls   the three worst trading-day returns in the window
jumps           days whose fall exceeds K times the fund's own volatility over the N trading days before that day
                (the day itself is excluded, so a crash cannot hide by raising its own threshold)
peer median     the same figures for a fixed sample of same-type funds; also what the median peer did on the fund's worst days
Money funds report income, not a market price, so none of this applies to them.
A quiet NAV is not proof of safety: thinly traded bonds may be valued by a model until a default.
"""
import json
import statistics

from .metrics import MAX_STALE_DAYS, Series, _gap, _trading_days, drawdown, months_back

K, N, MIN_PEERS = 3.0, 60, 5


def jumps(daily, k=K, n=N):
    """daily: [(day, return)] in order. Days with fewer than n earlier returns, or no earlier movement, are not judged."""
    out, judged = [], 0
    for i in range(n, len(daily)):
        sd = statistics.stdev(r for _, r in daily[i - n:i])
        if sd <= 0: continue
        judged += 1
        if daily[i][1] < -k * sd: out.append(dict(day=daily[i][0], value=daily[i][1], threshold=-k * sd))
    return out, judged


def _daily(growth, trading):
    """Fold values on non-trading days into the next trading day."""
    out, acc = [], 1.0
    for d, x in growth:
        acc *= x
        if d in trading: out.append((d, acc - 1)); acc = 1.0
    return out


def peer_growth(rows):
    """rows: [(day, nav, accumulated nav)]. A dividend shows up as accumulated NAV rising more than NAV."""
    return [(d, (acc - acc0 + nav0) / nav0) for (_, nav0, acc0), (d, nav, acc) in zip(rows, rows[1:])]


def _figures(daily, base, window):
    mine = [(d, r) for d, r in daily if d > base]; j, judged = jumps(daily)
    return dict(worst_day=min(r for _, r in mine), jump_count=sum(x["day"] > base for x in j), max_drawdown=drawdown(base, [(d, 1 + r) for d, r in mine])[0])


def nav_checks(store, fund, as_of, months=12):
    s = Series(store, fund, as_of)
    if s.money: return dict(status="not_applicable", reason="货币基金按每日收益计价，没有净值下跌可查")
    if not s.values: return dict(status="missing", reason="没有净值")
    days = sorted(s.values); end = days[-1]; target = months_back(end, months); early = [d for d in days if d <= target]
    if _gap(end, as_of) > MAX_STALE_DAYS or not early: return dict(status="missing", reason="净值历史不足或过旧")
    base = early[-1]; start = early[max(0, len(early) - 1 - N - 5)]; trading = set(_trading_days(store, start, end))
    if miss := trading - set(days): return dict(status="missing", reason=f"缺少 {len(miss)} 个交易日的净值")
    daily = _daily(s.growth(start, end), trading); window = [(d, r) for d, r in daily if d > base]; j, judged = jumps(daily); j = [x for x in j if x["day"] > base]
    worst = sorted(window, key=lambda x: x[1])[:3]; out = dict(status="ok", base=base, end=end, months=months, worst_days=[dict(day=d, value=r) for d, r in worst if r < 0], jumps=j, jump_rule=dict(k=K, days=N), **_figures(daily, base, months))

    figures, by_day, skipped = [], {d: [] for d, _ in worst}, 0
    for (code,) in store.db.execute("SELECT item FROM records WHERE dataset='peer_member' AND fund=? AND available_at<=? ORDER BY item", (fund, as_of)).fetchall():
        rows = [(r[0], *(json.loads(r[1])[k] for k in ("nav", "acc"))) for r in store.db.execute(
            "SELECT report_date, payload FROM records WHERE dataset='peer_nav' AND fund=? AND report_date>=? AND report_date<=? AND available_at<=? ORDER BY report_date", (code, start, end, as_of))]
        if len(rows) < 2 or trading - {r[0] for r in rows} or rows[0][0] > start or any(not r[1] or not r[2] for r in rows): skipped += 1; continue
        d = _daily(peer_growth(rows), trading); figures.append(_figures(d, base, months)); look = dict(d)
        for day in by_day: by_day[day].append(look[day])
    if len(figures) < MIN_PEERS: out["peers"] = dict(status="missing", reason=f"只有 {len(figures)} 只同类基金数据完整", used=len(figures), skipped=skipped)
    else:
        out["peers"] = dict(status="ok", used=len(figures), skipped=skipped, median={k: statistics.median(f[k] for f in figures) for k in figures[0]},
                            worse_than_fund={k: sum(f[k] < out[k] for f in figures) for k in ("worst_day", "max_drawdown")})
        for x in out["worst_days"]: x["peer_median"] = statistics.median(by_day[x["day"]])
    return out
