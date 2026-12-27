"""Stage 2 training, the same as the matrix but for the target: data/screener/qlib_env/bin/python screener/targets_train.py 目标 lgb|forest|ridge"""
import logging, sys, time, warnings
import pandas as pd, qlib
import matrix_train as M

if __name__ == "__main__":
    warnings.filterwarnings("ignore"); qlib.init(provider_uri=str(M.HOME / "month"), region="cn", logging_level=logging.WARNING); M.R.log_metrics = lambda **k: None
    t, m = sys.argv[1:3]; a = time.time(); X = pd.read_parquet(M.OUT / "inputs_24.parquet"); y = pd.read_parquet(M.OUT / ("targets.parquet" if t not in ("标准化", "百分位") else "labels.parquet"))[t]
    s, _ = M.walk(X, y, M.MAKE[m], M.FIRST); f = M.OUT / f"24_{t}_{m}.parquet"
    if t in ("标准化", "百分位"): print(t, m, "largest difference from the matrix", float((s - pd.read_parquet(f)["score"]).abs().max()), flush=True)          # a check only, nothing is written
    else: s.to_frame().to_parquet(f); print(t, m, len(s), "scores", round(time.time() - a), "s", flush=True)
