"""From factor code and model code to predictions: runs the agent's code in the sandbox, builds the inputs, trains once, scores. Used by the agent's runners and by the check at the end."""
import hashlib, json, os, pathlib, shutil, subprocess
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]; RD = ROOT / "data/screener/rd"; BOX = ROOT / "screener/rd/bin/python"; QPY = ROOT / "data/screener/qlib_env/bin/python"; OUT = ROOT / "data/screener/qlib/matrix"
SPLIT = dict(train_start="2011-12-01", train_end="2016-12-31", valid_start="2017-03-01", valid_end="2018-09-30", test_start="2018-12-01", test_end="2021-12-31"); LISTS = ("2018-12", "2021-11"); MARKET = ["mkt3", "mkt24", "spread"]
FOLDERS = {"all": RD / "give/all", "early": RD / "give/early", "full": RD / "hold/full"}


class Bad(Exception): pass


def md5(*a): return hashlib.md5("\0".join(map(str, a)).encode()).hexdigest()


def box(ws, script, seconds):
    p = subprocess.run([str(BOX), script], cwd=ws, capture_output=True, text=True, env={**{k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}, "BOX_SECONDS": str(seconds)}); return p.returncode, (p.stdout + p.stderr)[-3000:]


def factor(code, where="all"):
    """Month-end values of one factor. The same code on the same data is run once."""
    keep = RD / "work/values" / f"{md5(code, where)}.parquet"
    if keep.exists(): return pd.read_parquet(keep)
    ws = RD / "work/factors" / md5(code, where); shutil.rmtree(ws, ignore_errors=True); ws.mkdir(parents=True); (ws / "factor.py").write_text(code); src = FOLDERS[where]
    if where == "full":          # the sandbox may only read what the agent was given, so the later data is copied in for this one run
        for f in src.iterdir(): subprocess.run(["cp", "-c", f, ws / f.name], check=True)
    else:
        for f in src.iterdir(): (ws / f.name).symlink_to(f)
    rc, log = box(ws, "factor.py", 900); out = ws / "result.h5"
    if rc or not out.exists(): shutil.rmtree(ws); raise Bad(f"exit {rc}: {log[-1200:]}")
    d = pd.read_hdf(out); shutil.rmtree(ws); days = pd.read_hdf(src / "fund_month.h5").index; d = d[~d.index.duplicated(keep="last")].reindex(days).replace([np.inf, -np.inf], np.nan).astype("float32"); keep.parent.mkdir(parents=True, exist_ok=True); d.to_parquet(keep); return d


def honest(code):
    """A factor may not know the future: with everything after June 2019 taken away, its earlier values must stay the same."""
    a, b = factor(code, "all"), factor(code, "early"); a = a.reindex(b.index); x, y = a.to_numpy("float64"), b.to_numpy("float64"); same = (np.isnan(x) & np.isnan(y)) | (np.abs(x - y) <= 1e-3 * np.maximum(np.nanstd(y), 1e-12) + 1e-4 * np.abs(y)); return float(same.mean()) > .999


def ready(d):
    """Factors that differ between funds become places among the month's funds; factors that are the same for all funds are put on one scale by the training months. Missing is the middle."""
    out = {}; t = d.index.get_level_values(0); train = t <= pd.Timestamp(SPLIT["train_end"])
    for c in d:
        x = d[c].astype("float64")
        if x.notna().mean() < .3 or x.nunique() < 3: continue
        if x.groupby(t).nunique().median() > 1: v = (x.groupby(t).rank(pct=True) - .5) * 12 ** .5
        else: r = x[train]; med = r.median(); v = ((x - med) / ((r - med).abs().median() * 1.4826 + 1e-9)).clip(-3, 3)
        out[c] = v.fillna(0).astype("float32")
    return pd.DataFrame(out, index=d.index)


def base(where="all"): d = pd.read_hdf(FOLDERS[where] / "fund_month.h5"); return ready(d[[c for c in d if not c.startswith("$")]])


def train(X, job, model=None):
    """One model, trained once, in the sandbox. Outcomes of later months are not in its folder."""
    y = pd.read_parquet(OUT / "labels.parquet")["标准化"]; t = y.index.get_level_values(0); fit = (t <= SPLIT["train_end"]) | ((t >= SPLIT["valid_start"]) & (t <= SPLIT["valid_end"])); y = y[fit].dropna(); job = {"type": "LightGBM", "training": {}, "train_end": SPLIT["train_end"], "valid_start": SPLIT["valid_start"], "seconds": 600} | job
    name = md5(json.dumps(job, sort_keys=True), model, pd.util.hash_pandas_object(X.round(5)).sum(), list(X)); ws = RD / "work/models" / name
    if not (ws / "pred.parquet").exists():
        shutil.rmtree(ws, ignore_errors=True); ws.mkdir(parents=True); X.to_parquet(ws / "x.parquet"); y.rename("y").to_frame().to_parquet(ws / "y.parquet"); (ws / "job.json").write_text(json.dumps(job)); (ws / "model.py").write_text(model or "")
        rc, log = box(ws, str(ROOT / "screener/rd/fit.py"), job["seconds"] + 300); (ws / "log.txt").write_text(log); (ws / "x.parquet").unlink(missing_ok=True)
        if rc: raise Bad(f"exit {rc}: {log[-1500:]}")
    return pd.read_parquet(ws / "pred.parquet"), (ws / "log.txt").read_text(), name


def score(pred, name, a=LISTS[0], b=LISTS[1]):
    ws = RD / "work/scores"; ws.mkdir(parents=True, exist_ok=True); f, g = ws / f"{name}.parquet", ws / f"{name}_{a}_{b}.json"
    if not g.exists():
        pred.to_parquet(f); p = subprocess.run([str(QPY), "-W", "ignore", "-m", "screener.rd.score", str(f), f"rd_{name}_{a[:4]}", a, b, str(g)], cwd=ROOT, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONHASHSEED": "0"})
        if p.returncode: raise Bad((p.stdout + p.stderr)[-1500:])
    return pd.Series(json.loads(g.read_text()))


if __name__ == "__main__":          # our own LightGBM on the 45 inputs, trained once
    X = base(); print("inputs", X.shape); p, log, n = train(X, {}); print(log); print(score(p, n).to_string())
