"""Funds that move like a given fund, and where the fund stands among them and among all active equity funds.

Everything here looks only at days up to `last`, so a past day can be passed to see what was knowable then. Peers are chosen by
how alike the daily moves are, never by how much was earned. Nothing here reads files or the network.

W is one table of total-return series: one row per day ("YYYY-MM-DD"), one column per fund, empty before a fund starts and after it ends.
"""
import pandas as pd

COUNT, ENOUGH = 30, 20      # how many peers to take; with fewer than ENOUGH the result says so
FLOOR = 0.5                 # below this likeness a fund is not called a peer
COPY = 0.95                 # above this a fund of the same company is in practice the same portfolio
SWING = (0.6, 1.6)          # a peer's swings relative to the fund's own; keeps out funds that hold far fewer shares
ACTIVE = 0.4                # a fund that may hold few shares counts as an equity fund when its swings reach this part of the middle equity fund's
JUMP = 0.25                 # a daily move that no share portfolio can make: a huge redemption fee or an error in the source
ODD = 0.1                   # with more unexplained days than this the two values of a fund do not fit together, and it is not used
STALE = 15                  # calendar days without a value after which a fund has ended

r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)


def total_return(unit, accumulated):
    """Growth of 1 with payouts reinvested; None when the two values do not fit together.

    Usually both values move by the same amount, and a step between them is a payout. After a share split some funds state the
    accumulated value per original share, so it moves `times` as much as the unit value every day. `times` is measured between
    the days that do not fit, because a payout or another split may lie there; on those days growth comes from the accumulated value."""
    du, da = unit.diff(), accumulated.diff()
    near_one = lambda x: x.where((x - 1).abs() > 0.02, 1)
    fits = lambda times: (da - times * du).abs() <= 0.00051 * times.clip(lower=1) + 0.02 * (times != 1) * (times * du).abs()
    clear = du.abs() >= max(0.002, du.abs().quantile(.4))      # on small moves rounding hides the ratio
    around = near_one((da / du).where(clear).rolling(61, center=True, min_periods=10).median().ffill().bfill().fillna(1))
    plain = fits(around)
    part = (~plain).cumsum().where(plain); use = clear & plain
    size = lambda x: x.abs().where(use).groupby(part).transform("sum")
    times = near_one((size(da) / size(du)).where(use.groupby(part).transform("sum") >= 10)).where(plain & (use.groupby(part).transform("sum") >= 10))
    before, after = times.ffill().fillna(times.bfill()).fillna(1), times.bfill().fillna(times.ffill()).fillna(1)
    ordinary = fits(before) | fits(after)      # near a split the ratio of the surrounding days may belong to the other side
    times = before.where(fits(before), after).where(ordinary).ffill().fillna(1)
    if (~ordinary[1:]).sum() > max(5, ODD * len(unit)): return None
    step = (unit / unit.shift()).where(ordinary, 1 + da / (times.shift() * unit.shift()))
    return step.fillna(1).cumprod()


def table(series):
    """{code: total-return series} -> W, on days when at least half of the funds alive have a value. A missing day inside a fund's life keeps the last value."""
    W = pd.DataFrame(series).sort_index()
    has = W.notna()
    alive = has.cummax() & has[::-1].cummax()[::-1]
    return W.ffill().where(alive)[has.sum(axis=1) >= alive.sum(axis=1) / 2]


def window(W, start, last):
    """Daily moves over (start, last] of the funds that already existed at start, and the last day of each one that ended on the way.

    The base is the last day before start, or start itself for a fund that began that day."""
    before = W.index[W.index < start]
    if not len(before) and W.index[0] > start: raise ValueError(f"the table starts on {W.index[0]}, after {start}")
    W = W[(W.index >= (before[-1] if len(before) else start)) & (W.index <= last)]
    W = W.loc[:, W.iloc[:2].notna().any()]
    moves = W.pct_change(fill_method=None).iloc[1:]
    W, moves = (x.loc[:, ~(moves.abs() > JUMP).any()] for x in (W, moves))
    end = W.apply(pd.Series.last_valid_index)
    limit = (pd.Timestamp(last) - pd.Timedelta(days=STALE)).strftime("%Y-%m-%d")
    return moves, end[end < limit].to_dict()


def jumped(W, start, last):
    """Codes left out of a window because of an impossible daily move."""
    before = W.index[W.index < start]
    x = W[(W.index >= (before[-1] if len(before) else start)) & (W.index <= last)].pct_change(fill_method=None).abs() > JUMP
    return sorted(x.columns[x.any()])


def equity_like(moves, sure=()):
    """Codes that count as equity funds: those in `sure`, which must hold shares by contract, and any other whose swings are large enough.
    Flexible funds may hold almost no shares, whatever their name says. A quiet fund that must hold shares stays in."""
    swing = moves.std(); known = swing.index.isin(list(sure))
    return list(swing.index[known | (swing >= ACTIVE * (swing[known] if known.any() else swing).median())])


def year_before(day):
    """First day of the year that ends on `day`."""
    return (pd.Timestamp(day) - pd.DateOffset(years=1) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")


def similar(W, code, last, exclude=(), sure=(), house=(), start=None, count=COUNT, floor=FLOOR):
    """The funds most like `code` from start (a year before if not given) up to last: [(code, likeness)], most alike first, and what was left out.
    exclude: funds of the same manager. house: funds of the same company, left out only when they are near copies.

    Likeness is the correlation of daily moves after taking away the average move of all equity funds that day; without this
    step nearly every equity fund looks alike, because all of them follow the market."""
    start = start or year_before(last)
    moves, ended = window(W, start, last)
    if code not in moves or code in ended: return [], {"原因": "这只基金在这段时间没有完整净值"}
    pool = [c for c in equity_like(moves, sure) if c not in ended]
    own = moves.sub(moves[pool].mean(axis=1), axis=0)
    like = own[pool].corrwith(own[code]).drop(code, errors="ignore").sort_values(ascending=False)
    swing = moves[like.index].std() / moves[code].std()
    same, copies = like.index.isin(list(exclude)), (like >= COPY) & like.index.isin(list(house))
    fits = swing.between(*SWING) & (like >= floor)
    got = like[~same & ~copies & fits]
    return ([(c, r2(v)) for c, v in got.head(count).items()],
            {"可选的基金": len(like), "同一经理_已去掉": sorted(like.index[same & (like >= floor)]), "同一公司几乎相同的组合_已去掉": sorted(like.index[~same & copies]),
             "够像的基金": len(got), **({"提醒": f"够像的不到 {ENOUGH} 只，和同类比较只能作参考"} if len(got) < ENOUGH else {})})


def figures(moves):
    """Return, worst fall and yearly swings in % of each fund over the window."""
    grown = (1 + moves).cumprod()
    top = grown.cummax().clip(lower=1)      # the day before the window counts as a high too
    return pd.DataFrame({"收益%": (grown.iloc[-1] - 1) * 100, "最大回撤%": (grown / top - 1).min() * 100, "年化波动%": moves.std() * 252**.5 * 100})


def compare(W, code, group, start, last):
    """Where `code` stands in `group` over [start, last]. None if the fund did not exist for all of it.

    Funds that ended on the way stay in: from their last day on they move like the middle fund of the group. Leaving them out would
    make the group look better than it was."""
    moves, ended = window(W, start, last)
    if code not in moves or code in ended: return None
    moves = moves[[code] + [c for c in dict.fromkeys(group) if c in moves and c != code]]
    middle = moves.drop(columns=code).median(axis=1)
    if moves.shape[1] < 2: return None
    moves = moves.apply(lambda x: x.fillna(middle))
    f = figures(moves); others = f.drop(code); n = len(f)
    best = {"收益%": f["收益%"], "最大回撤%": f["最大回撤%"], "年化波动%": -f["年化波动%"]}      # falls are negative, so the larger number is better
    return {"共几只": n, "其中中途消失": sum(c in ended for c in others.index),
            **{k: {"本基金": r2(f.at[code, k]), "其他基金的中位数": r2(others[k].median()), "名次": int((v > v[code]).sum()) + 1} for k, v in best.items()}}


def standing(W, code, last, windows, exclude=(), sure=(), house=()):
    """Both comparisons for every window: {name: first day}. The peers shown are those of the year up to last.

    For a longer window peers are chosen anew over all of it, because a fund that moves alike today may have done something else
    before. Peers must still exist on the last day; the whole pool keeps the funds that ended on the way."""
    peers, left_out = similar(W, code, last, exclude, sure, house)
    year = year_before(last)
    out = {"最像的基金": peers, "挑选": left_out, "单日涨跌异常_已去掉": {}, "和最像的基金比": {}, "和全部主动股票基金比": {}}
    for name, start in windows.items():
        moves, _ = window(W, start, last)
        out["单日涨跌异常_已去掉"][name] = jumped(W, start, last)
        near, found = (peers, left_out) if start >= year else similar(W, code, last, exclude, sure, house, start=start)
        x = compare(W, code, [c for c, _ in near], start, last) if near else None
        out["和最像的基金比"][name] = x and {"相似度": [near[-1][1], near[0][1]], "够像的基金": found["够像的基金"], "名单": near, **x}
        out["和全部主动股票基金比"][name] = compare(W, code, equity_like(moves, sure), start, last)
    return out
