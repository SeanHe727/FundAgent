"""The two wilder bands with the company as extra points instead of a gate: the best 20 of each band, 4 of 40 changed a month at most.
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python -W ignore screener/match_run.py PART OF     after `python -m screener.match blends`"""
import sys; sys.path.insert(0, ".")
import pandas as pd, qlib
from screener import qlib_backtest as K
from screener.matrix_data import OUT
from screener.matrix_eval import TRADE, wide

if __name__ == "__main__":
    part, of = int(sys.argv[1]), int(sys.argv[2]); band = wide(pd.read_parquet(OUT / "labels.parquet")["band"]); B = pd.read_parquet(K.HOME.parent / f"{(sys.argv[3:] or ['match'])[0]}_scores.parquet"); qlib.init(provider_uri=str(K.HOME / "daily"), region="cn", limit_threshold=None, logging_level=40, kernels=1)
    for tag, g in [(t, g) for t in TRADE for g in B if g != "四路"][part::of]:
        a = B[g].unstack().reindex(index=band.index, columns=band.columns); r_ = pd.concat([a.where(band == k).rank(axis=1, ascending=False, method="first") for k in (4, 5)]).groupby(level=0).min(); a = -r_ + a.rank(axis=1, pct=True) * .5; x, y = TRADE[tag]; name = f"{tag}_高分_{g}"
        z = a.loc[x:y].copy(); top = z.rank(axis=1, ascending=False, method="first") <= 40; assert all((band.loc[z.index].where(top) == k).sum(axis=1).eq(20).all() for k in (4, 5)), name; z.columns = ["OF" + c for c in z]; z.to_parquet(K.HOME / f"scores/{name}.parquet"); r = K.run("daily", name, 40, 4); print("RESULT", name, round((1 + r["return"] - r["cost"]).prod(), 4), flush=True)
