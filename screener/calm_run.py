"""Only the calmer bands: 20 funds from each of the first three (60) or four (80) bands. The bands are still cut over all funds and the scores are the old ones; nothing is trained.
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python -W ignore screener/calm_run.py PART OF     (one of OF parts of the work)
A held fund that moves to a wilder band has no score any more, so it is the first to be sold."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd, qlib
from screener import qlib_backtest as K
from screener.matrix_data import OUT
from screener.matrix_eval import TRADE, wide
from screener.targets import order, path

if __name__ == "__main__":
    part, of = int(sys.argv[1]), int(sys.argv[2]); L = pd.read_parquet(OUT / "labels.parquet"); band = wide(L["band"]); arr = order(L); i = L.index; f = i.get_level_values(1); u = f.unique()
    real = {"X01": lambda: wide(pd.read_parquet(path("档内排名", "四路等权"))["score"]), "T24": lambda: wide(pd.read_parquet(path("档内排名", "三模型等权"))["score"]), "E01": lambda: wide(L["人工六因子"])}
    rnd = lambda s: wide(pd.Series(pd.Series(np.random.default_rng(100 + s).random(len(u)), index=u).reindex(f).values, index=i))          # the same draws as in checks/random_main.py
    jobs = [(e, n, d) for e in real for n, d in ((3, 6), (3, 10), (4, 8))] + [(f"随机{s}", n, d) for s in range(20) for n, d in ((3, 6), (3, 10), (4, 8))]
    qlib.init(provider_uri=str(K.HOME / "daily"), region="cn", limit_threshold=None, logging_level=40)
    for e, n, d in jobs[part::of]:
        a = arr(real[e]() if e in real else rnd(int(e[2:]))); a = a.where(band.reindex_like(a) <= n)
        for tag, (x, y) in TRADE.items():
            name = f"{tag}_{e}_低{n}换{d}"
            if (K.HOME / f"report_daily_{name}.parquet").exists(): continue
            z = a.loc[x:y].copy(); top = z.rank(axis=1, ascending=False, method="first") <= 20 * n; assert all((band.loc[z.index].where(top.reindex(columns=band.columns)) == k).sum(axis=1).eq(20).all() for k in range(1, n + 1)); z.columns = ["OF" + c for c in z]; z.to_parquet(K.HOME / f"scores/{name}.parquet"); r = K.run("daily", name, 20 * n, d); print("RESULT", name, round((1 + r["return"] - r["cost"]).prod(), 4), flush=True)
