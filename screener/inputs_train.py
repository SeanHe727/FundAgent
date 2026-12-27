"""Stage 4 training: fewer inputs, chosen anew at every refit from the months that refit may learn from. The target, the models and the dates stay the same.
data/screener/qlib_env/bin/python screener/inputs_train.py 精简8|精简16|精简8加市场 lgb|forest|ridge [check]"""
import contextlib, io, logging, sys, time, warnings
import numpy as np, pandas as pd, qlib
import matrix_train as M
from qlib.data.dataset import DatasetH
from qlib.data.dataset.handler import DataHandlerLP
from qlib.data.dataset.loader import StaticDataLoader

OLD = ["mkt3", "mkt24", "spread"]; SIZE = {"精简8": 8, "精简16": 16, "精简8加市场": 8}


def monthly_ic(X, y, band):
    """Rank IC of every input inside the volatility bands, one row a month."""
    names = [c for c in X if c not in OLD]; d = X[names].assign(y=y, b=band.reindex(X.index)).dropna(); k = [d.index.get_level_values(0), d.b]; r = d[names + ["y"]].groupby(k).rank(); r = r - r.groupby(k).transform("mean"); s = lambda z: z.groupby(k).sum()
    a = s(r[names].mul(r["y"], axis=0)).div(np.sqrt(s(r[names] ** 2).mul(s(r["y"] ** 2), axis=0))); return a.groupby(level=0).mean()


def choose(IC, last, n): old = IC.loc[:last]; top = set((old.mean() / old.std()).abs().nlargest(n).index); return [c for c in IC if c in top]          # steadiest: the mean against its swings; in the usual order, because LightGBM and the forest draw inputs by position


def walk(X, y, band, make, n, market=None, seed=1):
    """As matrix_train.walk with its dates, but every refit sees only its own inputs."""
    IC = monthly_ic(X, y, band); months = list(X.index.get_level_values(0).unique()); out, kept = [], {}; start = next(i for i, t in enumerate(months) if t >= pd.Timestamp(M.FIRST) - pd.Timedelta(days=30))
    end = next(i for i in range(len(months), 0, -1) if months[i - 1] <= pd.Timestamp("2025-10-31"))
    for i in range(start, end, 3):
        last, test = months[i - M.H], months[i:min(i + 3, end)]; keep = choose(IC, last, n); Z = X.loc[:test[-1], keep + OLD]; t = Z.index.get_level_values(0)
        if market is not None: extra = {c: market[c].reindex(t).values for c in market}; Z = Z.assign(**extra, **{c + "_with_market": (Z[c] - .5) * extra["m_funds3"] for c in keep})
        H = DataHandlerLP(data_loader=StaticDataLoader(pd.concat({"feature": Z, "label": y.reindex(Z.index).to_frame("y")}, axis=1)), learn_processors=[{"class": "DropnaLabel"}]); data = DatasetH(handler=H, segments=dict(train=(months[0], last), test=(test[0], test[-1]))); np.random.seed(seed); model = make(seed)
        with contextlib.redirect_stdout(io.StringIO()): model.fit(data, **({"verbose_eval": 0} if type(model).__name__ == "LGBModel" else {}))
        out.append(model.predict(data)); kept[test[0]] = keep
    return pd.concat(out).rename("score"), pd.Series({k: " ".join(v) for k, v in kept.items()})


if __name__ == "__main__":
    warnings.filterwarnings("ignore"); qlib.init(provider_uri=str(M.HOME / "month"), region="cn", logging_level=logging.WARNING); M.R.log_metrics = lambda **k: None; what, m = sys.argv[1:3]; a = time.time(); P = lambda f: pd.read_parquet(M.OUT / f)
    X, y, band = P("inputs_24.parquet"), P("targets.parquet")["档内排名"], P("labels.parquet")["band"]; mk = P("market.parquet") if what.endswith("加市场") else None
    if sys.argv[3:] == ["check"]:          # nothing is written
        f = M.walk; s = {}; new, _ = walk(X, y, band, M.MAKE[m], 42); old = P(f"24_档内排名_{m}.parquet")["score"]; print(m, "all 42 inputs through the new code against the old scores: rows equal", new.index.sort_values().equals(old.index.sort_values()), "mean rank correlation", round(float(pd.DataFrame({"a": new, "b": old}).groupby(level=0).corr("spearman").iloc[0::2]["b"].mean()), 5))
        good, k1 = walk(X, y, band, M.MAKE[m], SIZE[what], mk); cut = pd.Timestamp("2018-12-31"); late = y.index.get_level_values(0) >= cut - pd.Timedelta(days=5); bad = y.copy(); bad[late] = np.random.default_rng(1).permutation(bad[late].values); X2 = X.copy(); X2[X2.index.get_level_values(0) > cut] = .5; mix, k2 = walk(X2, bad, band, M.MAKE[m], SIZE[what], mk)
        print(m, what, "scores up to", cut.date(), "when all later inputs and all outcomes from that month on are replaced: largest change", float((good.loc[:cut] - mix.loc[:cut]).abs().max()), "same choice", bool((k1[:cut] == k2[:cut]).all()), "later scores change by", round(float((good.loc["2019-06":] - mix.loc["2019-06":]).abs().mean()), 4), round(time.time() - a), "s")
    else: s, kept = walk(X, y, band, M.MAKE[m], SIZE[what], mk); assert s.notna().all(); s.to_frame().to_parquet(M.OUT / f"24_档内排名{what}_{m}.parquet"); kept.to_frame("kept").to_csv(M.OUT / f"kept_{what}.csv") if m == "ridge" else None; print(what, m, len(s), "scores", round(time.time() - a), "s", flush=True)
