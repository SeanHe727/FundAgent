"""The two wilder bands only (4 and 5): 20 funds from each, 4 of 40 changed a month at most. The fund company is a gate: only funds of the 20 leading companies by one measure may be bought.
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python -W ignore screener/company_run.py PART OF     after `python -m screener.company gates`
Inside a gate the funds are drawn at random (20 draws, the same as before) or picked by the four-way blend."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd, qlib
from screener import qlib_backtest as K
from screener.matrix_data import OUT
from screener.matrix_eval import TRADE, wide
from screener.targets import order, path

if __name__ == "__main__":
    part, of = int(sys.argv[1]), int(sys.argv[2]); L = pd.read_parquet(OUT / "labels.parquet"); band = wide(L["band"]); arr = order(L); i = L.index; f = i.get_level_values(1); u = f.unique(); G = pd.read_parquet(K.HOME.parent / "company_gates.parquet")
    rnd = lambda s: wide(pd.Series(pd.Series(np.random.default_rng(100 + s).random(len(u)), index=u).reindex(f).values, index=i))
    jobs = [(e, g) for e in ["X01"] + [f"随机{s}" for s in range(20)] for g in ["全部", *G]]
    qlib.init(provider_uri=str(K.HOME / "daily"), region="cn", limit_threshold=None, logging_level=40, kernels=1)
    for e, g in (jobs[::-1] if sys.argv[3:] == ["back"] else jobs)[part::of]:          # "back" starts from the end, to help the others
        a = wide(pd.read_parquet(path("档内排名", "四路等权"))["score"]) if e == "X01" else rnd(int(e[2:])); keep = band >= 4
        if g != "全部": keep &= G[g].unstack().reindex(index=band.index, columns=band.columns).fillna(False).astype(bool)
        a = a.reindex(index=band.index, columns=band.columns).where(keep); r_ = pd.concat([a.where(band == k).rank(axis=1, ascending=False, method="first") for k in (4, 5)]).groupby(level=0).min(); a = (-r_ + a.rank(axis=1, pct=True) * .5)          # both bands take turns, best first
        for tag, (x, y) in TRADE.items():
            name = f"{tag}_{e}_高_{g}"
            if (K.HOME / f"report_daily_{name}.parquet").exists(): continue
            z = a.loc[x:y].copy(); top = z.rank(axis=1, ascending=False, method="first") <= 40; assert all((band.loc[z.index].where(top) == k).sum(axis=1).eq(20).all() for k in (4, 5)), name; z.columns = ["OF" + c for c in z]; z.to_parquet(K.HOME / f"scores/{name}.parquet"); r = K.run("daily", name, 40, 4); print("RESULT", name, round((1 + r["return"] - r["cost"]).prod(), 4), flush=True)
