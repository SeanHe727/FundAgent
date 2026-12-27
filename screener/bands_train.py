"""One LightGBM a volatility band against one for all funds. Everything else as before: 45 inputs, 24 months, refit every 3 months on what was known.
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python screener/bands_train.py TARGET one|five|number LEAF SEED
one: a single model; five: each band has its own, trained on the funds that were in that band at that time; number: a single model that is told the band."""
import logging, sys, time, warnings
import pandas as pd, qlib
import matrix_train as M

if __name__ == "__main__":
    warnings.filterwarnings("ignore"); qlib.init(provider_uri=str(M.HOME / "month"), region="cn", logging_level=logging.WARNING); M.R.log_metrics = lambda **k: None
    t, how, leaf, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); a = time.time(); X = pd.read_parquet(M.OUT / "inputs_24.parquet"); L = pd.read_parquet(M.OUT / "labels.parquet"); y = (L if t == "标准化" else pd.read_parquet(M.OUT / "targets.parquet"))[t]; band = L["band"].reindex(X.index)
    f = M.OUT / f"bands_{t}_{how}_{leaf}_{seed}.parquet"; make = lambda s: M.LGBModel(loss="mse", num_boost_round=300, seed=s, **(M.LGB | dict(min_data_in_leaf=leaf)))
    if f.exists(): sys.exit()
    if how == "five": parts = [M.walk(X[band == k], y[band == k], make, M.FIRST, seed)[0] for k in range(1, 6)]; s = pd.concat(parts).sort_index()
    else: s = M.walk(X.assign(band=band) if how == "number" else X, y, make, M.FIRST, seed)[0]
    if how == "one" and leaf == 500 and seed == 1: print("largest difference from the earlier run", float((s - pd.read_parquet(M.OUT / f"24_{t}_lgb.parquet")["score"]).abs().max()))
    s.rename("score").to_frame().to_parquet(f); print(t, how, leaf, seed, len(s), "scores", int(band[band.notna()].index.isin(s.index).sum()), "rows with a band", round(time.time() - a), "s", flush=True)
