"""Sean's guess: more funds make the target drift. The same LightGBM, trained on at most 550 funds a month, scored on all."""
import sys, logging, warnings; sys.path.insert(0, "screener")
import numpy as np, pandas as pd, qlib
import matrix_train as M
warnings.filterwarnings("ignore"); qlib.init(provider_uri=str(M.HOME / "month"), region="cn", logging_level=logging.ERROR); M.R.log_metrics = lambda **k: None; L = pd.read_parquet(M.OUT / "labels.parquet"); X = pd.read_parquet(M.OUT / "inputs_24.parquet"); k = int(sys.argv[1]); y = L["return"]; out = {}
rng = np.random.default_rng(k); u = pd.Series(rng.random(len(y)), y.index); keep = u.groupby(level=0).rank() <= 550; yk = y.where(keep); lab = yk.groupby(level=0).rank(pct=True)          # percentile among the drawn funds only, so both training size and target are those of a small pool
s, _ = M.walk(X, lab, M.MAKE["lgb"], M.LATER, 1); s.to_frame().to_parquet(f"data/screener/stage1/fewer_{k}.parquet"); full = pd.read_parquet(M.OUT / "24_百分位_lgb.parquet")["score"]
g = lambda s: pd.DataFrame({"s": s, "y": y}).dropna().groupby(level=0).apply(lambda d: d.s.corr(d.y, method="spearman"))
for n, z in (("550", s), ("all", full)): a = g(z); print(k, n, {"early": round(a["2015-12":"2018-11"].mean(), 3), "main": round(a["2018-12":"2025-08"].mean(), 3)})
