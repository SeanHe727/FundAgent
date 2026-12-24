"""Funds that move like a given fund, and where the fund stands among them and among all active equity funds.

Everything here looks only at days up to `last`, so a past day can be passed to see what was knowable then. Peers are chosen by
how alike the daily moves are, never by how much was earned. Nothing here reads files or the network.

W is one table of total-return series: one row per day ("YYYY-MM-DD"), one column per fund, empty before a fund starts and after it ends.
"""
import pandas as pd

COUNT, ENOUGH = 30, 20      # how many peers to take; with fewer than ENOUGH the result says so
FLOOR = 0.5                 # below this likeness a fund is not called a peer
COPY = 0.95                 # above this it is in practice the same portfolio, usually run by the same people
SWING = (0.6, 1.6)          # a peer's swings relative to the fund's own; keeps out funds that hold far fewer shares
ACTIVE = 0.5                # a fund counts as an equity fund when its swings reach this part of the middle fund's
JUMP = 0.25                 # a daily move that no share portfolio can make: a huge redemption fee or an error in the source
STALE = 15                  # calendar days without a value after which a fund has ended

r2 = lambda x: None if x is None or pd.isna(x) else round(float(x), 2)


def total_return(unit, accumulated):
    """Growth of 1 with payouts reinvested. A step in accumulated minus unit value is a payout on that day."""
    paid = (accumulated.diff() - unit.diff()).round(4)
    paid = paid.where(paid.abs() > 0.00051, 0).fillna(0)
    return ((unit + paid) / unit.shift()).fillna(1).cumprod()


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
    W = W[(W.index >= (before[-1] if len(before) else start)) & (W.index <= last)]
    W = W.loc[:, W.iloc[:2].notna().any()]
    moves = W.pct_change(fill_method=None).iloc[1:]
    W, moves = (x.loc[:, ~(moves.abs() > JUMP).any()] for x in (W, moves))
    end = W.apply(pd.Series.last_valid_index)
    limit = (pd.Timestamp(last) - pd.Timedelta(days=STALE)).strftime("%Y-%m-%d")
    return moves, end[end < limit].to_dict()


def equity_like(moves):
    """Codes whose swings are large enough for an equity fund. Flexible funds may hold almost no shares, whatever their name says."""
    swing = moves.std()
    return list(swing.index[swing >= ACTIVE * swing.median()])


def similar(W, code, last, exclude=(), count=COUNT, floor=FLOOR):
    """The funds most like `code` over the year up to last: [(code, likeness)], most alike first, and what was left out.

    Likeness is the correlation of daily moves after taking away the average move of all equity funds that day; without this
    step nearly every equity fund looks alike, because all of them follow the market."""
    start = (pd.Timestamp(last) - pd.DateOffset(years=1) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    moves, ended = window(W, start, last)
    if code not in moves or code in ended: return [], {"原因": "这只基金在最近一年没有完整净值"}
    pool = [c for c in equity_like(moves) if c not in ended]
    own = moves.sub(moves[pool].mean(axis=1), axis=0)
    like = own[pool].corrwith(own[code]).drop(code, errors="ignore").sort_values(ascending=False)
    swing = moves[like.index].std() / moves[code].std()
    same, copies = like.index.isin(list(exclude)), like >= COPY
    fits = swing.between(*SWING) & (like >= floor)
    got = like[~same & ~copies & fits]
    return ([(c, r2(v)) for c, v in got.head(count).items()],
            {"可选的基金": len(like), "同一经理_已去掉": sorted(like.index[same & (like >= floor)]), "几乎相同的组合_已去掉": sorted(like.index[~same & copies]),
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


def standing(W, code, last, windows, exclude=(), universe=None):
    """Both comparisons for every window: {name: first day}. Peers are chosen once, on the year up to last."""
    peers, left_out = similar(W, code, last, exclude)
    out = {"最像的基金": peers, "挑选": left_out, "和最像的基金比": {}, "和全部主动股票基金比": {}}
    for name, start in windows.items():
        moves, _ = window(W, start, last)
        pool = [c for c in equity_like(moves) if universe is None or c in universe]
        out["和最像的基金比"][name] = compare(W, code, [c for c, _ in peers], start, last) if peers else None
        out["和全部主动股票基金比"][name] = compare(W, code, pool, start, last)
    return out
