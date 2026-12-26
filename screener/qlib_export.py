"""Write our data in Qlib's file format. Run in our own environment: python -m screener.qlib_export
month: every month end is one Qlib "day", and open is the previous month's close, so a trade at open earns the coming month exactly as in rebalance.hold.
daily: real daily values. A list made on the last day of a month is traded at the next day's value."""
import numpy as np, pandas as pd
from . import blend as B, compare as C, daily as Y, features as F, sources as S

OUT = S.HOME / "qlib"


def write(root, close):
    """Qlib's binary layout: a calendar, an instrument list, and per field a float32 file that starts with the row number of its first value."""
    (root / "calendars").mkdir(parents=True, exist_ok=True); (root / "instruments").mkdir(exist_ok=True); days = close.index.strftime("%Y-%m-%d"); (root / "calendars/day.txt").write_text("\n".join(days) + "\n"); lines = []
    ahead = pd.date_range(close.index[-1], periods=7, freq="ME" if len(close) < 400 else "B")[1:].strftime("%Y-%m-%d"); (root / "calendars/day_future.txt").write_text("\n".join([*days, *ahead]) + "\n")          # Qlib's task generator stops with an error at the last known day without this
    for c in close:
        v = close[c].values; a = int(np.argmax(~np.isnan(v))); v = v[a:]; opened = np.concatenate([v[:1], v[:-1]]); d = root / "features" / f"of{c}"; d.mkdir(parents=True, exist_ok=True); lines.append(f"OF{c}\t{days[a]}\t{days[-1]}")
        for k, x in dict(close=v, open=opened, change=v / opened - 1, factor=np.ones(len(v))).items(): np.concatenate([[a], x]).astype("<f4").tofile(d / f"{k}.day.bin")
    (root / "instruments/all.txt").write_text("\n".join(lines) + "\n")


def growth(R):
    """Value of one unit; 1 stands before the first return, a missing return inside the life or after closing is no change."""
    started = R.notna().cumsum() > 0; L = (1 + R.fillna(0)).cumprod(); return L.where(started | started.shift(-1, fill_value=False))


if __name__ == "__main__":
    R, I, f, closed, x, ok = C.load(); use = list(ok.columns[ok.any()]); D, m, wrong = Y.load(); months = list(R.index); wide = lambda y: y.reindex(columns=ok.columns)
    write(OUT / "month", growth(R[use])); write(OUT / "daily", growth(D[[c for c in use if c in D and D[c].notna().any()]]))
    X = F.stack({**x, **{k: wide(v) for k, v in Y.look(D, m, months, wrong).items()}}, I, ok).sort_index(); P = lambda y: F.percentile(y, ok).stack().reindex(X.index)
    X["收益3"], X["回撤3"] = P(F.forward(R, 3, closed)), P(pd.read_parquet(B.OUT / "outcome_fall3.parquet")); X.index = pd.MultiIndex.from_arrays([X.index.get_level_values(0), "OF" + X.index.get_level_values(1)], names=["datetime", "instrument"]); X.to_parquet(OUT / "table.parquet"); print(X.shape, len(use))
