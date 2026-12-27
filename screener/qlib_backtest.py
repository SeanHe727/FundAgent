"""Qlib's own TopkDropout strategy, exchange and account on our scores. Runs in Qlib's own environment:
data/screener/qlib_env/bin/python screener/qlib_backtest.py month|daily NAME ...   (NAME: a file in data/screener/qlib/scores)
A name ending in "_留200" holds a list that was worked out beforehand (screener.matrix_keep): its members always score above everybody else, so with a drop limit of 100 Qlib sells exactly those who left and buys exactly those who joined."""
import pathlib, sys, time
import pandas as pd, qlib
from qlib.backtest import backtest
from qlib.contrib.strategy import TopkDropoutStrategy

HOME = pathlib.Path("data/screener/qlib").resolve(); BUY, SELL = .0015, .005


def run(mode, name, topk=100, drop=10):
    """month: trade at $open, the value at which the list was made. daily: trade at the first value published after the list was made; Qlib does nothing on days without a new list."""
    s = pd.read_parquet(HOME / f"scores/{name}.parquet"); days = [pd.Timestamp(d) for d in (HOME / mode / "calendars/day.txt").read_text().split()]; last = [d for d in days if d <= min(pd.Timestamp("2025-11-30"), (s.index[-1].to_period("M") + 1).end_time)][-1]          # the month after the last list
    s = s[s.index < last]; start = [d for d in days if d > s.index[0]][0]; signal = s.stack().dropna().rename("score"); signal.index.names = ["datetime", "instrument"]
    strategy = TopkDropoutStrategy(signal=signal.to_frame().swaplevel().sort_index(), topk=topk, n_drop=drop, risk_degree=1 / (1 + BUY)); executor = {"class": "SimulatorExecutor", "module_path": "qlib.backtest.executor", "kwargs": dict(time_per_step="day", generate_portfolio_metrics=True)}
    codes = sorted(signal.index.get_level_values(1).unique()); m, _ = backtest(start_time=start, end_time=last, strategy=strategy, executor=executor, account=1e8, benchmark=pd.Series(0.0, index=days), exchange_kwargs=dict(freq="day", codes=codes, deal_price="open" if mode == "month" else "close", limit_threshold=None, open_cost=BUY, close_cost=SELL, min_cost=0, trade_unit=None))
    report, held = m["1day"]; report.to_parquet(HOME / f"report_{mode}_{name}.parquet"); after = {next(d for d in days if d > t) for t in s.index}; w = {d: p.get_stock_weight_dict() for d, p in held.items() if mode == "month" or d in after}          # in daily mode what is held at the close of the first day after each list
    pd.DataFrame(w).T.to_parquet(HOME / f"held_{mode}_{name}.parquet") if w else None; return report


if __name__ == "__main__":
    qlib.init(provider_uri=str(HOME / sys.argv[1]), region="cn", limit_threshold=None)          # otherwise Qlib refuses to trade whatever moved 9.5% or more in a step, the daily limit of shares
    for n in sys.argv[2:]: t = time.time(); r = run(sys.argv[1], n, drop=100 if "_留" in n else 10); net = r["return"] - r["cost"]; print("RESULT", sys.argv[1], n, len(r), "steps, money at the end", round((1 + net).prod(), 4), round(time.time() - t), "s", flush=True)
