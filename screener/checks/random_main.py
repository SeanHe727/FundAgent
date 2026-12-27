"""Random picks under our own rules over the whole main and early periods: one fixed random score a fund, five bands of 20, at most 10 changes a month, fees, Qlib's daily account.
PYTHONPATH=. data/screener/qlib_env/bin/python -W ignore screener/checks/random_main.py FIRST LAST   (numbers of the draws)"""
import sys; sys.path.insert(0, ".")
import json, pathlib
import numpy as np, pandas as pd
from screener.matrix_data import OUT
from screener.matrix_eval import TRADE
from screener.rd.score import score
if __name__ == "__main__":
    i = pd.read_parquet(OUT / "labels.parquet").index; f = i.get_level_values(1); u = f.unique(); D = pathlib.Path("data/screener/random")
    for s in range(int(sys.argv[1]), int(sys.argv[2]) + 1):
        p = pd.Series(pd.Series(np.random.default_rng(100 + s).random(len(u)), index=u).reindex(f).values, index=i)
        for tag in ("后", "前"):
            g = D / f"{tag}_{s}.json"
            if not g.exists(): g.write_text(json.dumps(score(p, f"{tag}_随机{s}", *TRADE[tag]))); print(tag, s, flush=True)
