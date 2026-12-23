"""Portfolio drawdown status and pre-trade stress check. The flag always comes from the conservative method (every tier at its
historical worst at the same time); a replay of actual history is shown beside it for reference and never changes the flag.
 Calculation and flags only; nothing here places or blocks an order."""
import dataclasses as dc


# Loss per tier (low = pure bond, medium = mixed bond, high = equity index). Computed by scripts/calibrate.py from data up to
# 2026-12-18 and rounded; see reports/stress_calibration.txt. The tier mapping is an assumption.
SHOCK_SETS = {
    "starting_values": (("low", -0.02), ("medium", -0.15), ("high", -0.40)),            # guesses used before calibration
    "worst_3_months": (("low", -0.0278), ("medium", -0.0479), ("high", -0.4353)),       # category indices
    "worst_drawdown": (("low", -0.0357), ("medium", -0.0709), ("high", -0.6817)),       # category indices
    "single_fund": (("low", -0.0526), ("medium", -0.1246), ("high", -0.6817)),          # 050027 and 000171 instead of their category indices
}


@dc.dataclass(frozen=True)
class RiskSettings:
    warn: float = 0.03                       # Sean's initial choice
    limit: float = 0.05
    shocks: tuple = SHOCK_SETS["worst_drawdown"]

    def __post_init__(self):
        if not (0 < self.warn < self.limit < 1 and all(-1 <= x <= 0 for _, x in self.shocks)):
            raise ValueError("need 0 < warn < limit < 1 and shocks between -1 and 0")


def level(drawdown, s):
    """drawdown is <= 0. Reaching a threshold counts as crossing it."""
    d = round(-drawdown, 10)
    return "limit" if d >= s.limit else "warn" if d >= s.warn else "ok"


def portfolio_drawdown(history, settings=RiskSettings()):
    """history: [(day, value at end of day, net deposits that day)] in order.

    Deposits and withdrawals are removed: each day's return is (value - deposit) / previous value - 1.
    """
    unit = peak = 1.0; prev = None; peak_day = history[0][0]; worst = 0.0
    for day, value, flow in history:
        if prev is not None:
            if prev <= 0: raise ValueError(f"no portfolio value before {day}")
            unit *= (float(value) - float(flow)) / prev
        if unit >= peak: peak, peak_day = unit, day
        worst = min(worst, unit / peak - 1); prev = float(value)
    now = unit / peak - 1
    return dict(current=now, peak_day=peak_day, worst=worst, flag=level(now, settings), worst_flag=level(worst, settings))


def stress(exposures, total, tiers, orders=None, current_drawdown=0.0, settings=RiskSettings()):
    """Loss if every tier takes its shock at once, after the proposed orders.

    exposures: {fund: value}; total: whole portfolio including cash; orders: {fund: +buy / -sell amount}.
    A fund without a known tier takes the harshest shock and is flagged. Fees are ignored.
    """
    after = {f: float(v) for f, v in exposures.items()}; total = float(total); shocks = dict(settings.shocks); by_tier, unknown = {}, []
    for f, x in (orders or {}).items(): after[f] = after.get(f, 0.0) + float(x)
    if total <= 0 or any(v < -1e-9 for v in after.values()) or sum(after.values()) > total * (1 + 1e-9):
        raise ValueError("orders exceed holdings or cash")
    for f, v in after.items():
        t = tiers.get(f)
        if t not in shocks: unknown.append(f); t = min(shocks, key=shocks.get)
        by_tier[t] = by_tier.get(t, 0.0) + v * shocks[t] / total
    loss = sum(by_tier.values()); dd = (1 + min(current_drawdown, 0.0)) * (1 + loss) - 1
    return dict(loss=loss, by_tier=by_tier, drawdown_after=dd, flag=level(dd, settings), unknown_tier=sorted(unknown))


def replay(weights, history):
    """Worst drawdown the given tier weights would have had in actual history, rebalanced monthly, without fees.

    weights: {tier: share}; anything below 1 in total is cash earning nothing. history: [(day, {tier: index value})] in order.
    """
    if any(w < 0 for w in weights.values()) or sum(weights.values()) > 1 + 1e-9: raise ValueError("weights must be between 0 and 1 in total")
    hold = dict(weights); cash = 1 - sum(weights.values()); prev = None; peak, peak_day, worst = 1.0, history[0][0], (0.0, None, None)
    for day, values in history:
        if prev:
            if day[:7] != prev[0][:7]: total = sum(hold.values()) + cash; hold = {t: total * w for t, w in weights.items()}; cash = total * (1 - sum(weights.values()))
            hold = {t: h * values[t] / prev[1][t] for t, h in hold.items()}
        total = sum(hold.values()) + cash; prev = (day, values)
        if total >= peak: peak, peak_day = total, day
        elif total / peak - 1 < worst[0]: worst = (total / peak - 1, peak_day, day)
    return dict(loss=worst[0], peak=worst[1], trough=worst[2], since=history[0][0], until=history[-1][0])


def risk_view(exposures, total, tiers, history, orders=None, current_drawdown=0.0, settings=RiskSettings()):
    """What the owner sees before a trade: the conservative flag plus the historical replay as reference. Blocks nothing."""
    s = stress(exposures, total, tiers, orders, current_drawdown, settings); worst = min(dict(settings.shocks), key=dict(settings.shocks).get); w = {}
    after = {f: float(v) for f, v in exposures.items()}
    for f, x in (orders or {}).items(): after[f] = after.get(f, 0.0) + float(x)
    for f, v in after.items(): t = tiers.get(f) if tiers.get(f) in dict(settings.shocks) else worst; w[t] = w.get(t, 0.0) + max(v, 0.0) / float(total)
    return dict(flag=s["flag"], method="all tiers at their historical worst at once", stress=s, reference=replay(w, history), blocks_orders=False)
