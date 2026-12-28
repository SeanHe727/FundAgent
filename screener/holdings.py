"""Reported stock holdings (quarter, stock, weight) of 1,000 funds drawn at random from those that were ever in the two wilder bands, years up to 2025. Slow on purpose: one request every 4 seconds.
caffeinate -i screener/.venv/bin/python -u -m screener.holdings            carries on where it stopped; ends by itself when the site refuses"""
import gzip, random, time
import pandas as pd, requests
from . import compare as C, more as M, sources as S
from .matrix_data import OUT

if __name__ == "__main__":
    b = pd.read_parquet(OUT / "labels.parquet")["band"].unstack().loc["2015-12":"2025-10"]; wild = sorted(c[2:] for c in b.columns[(b >= 4).any()]); random.Random(7).shuffle(wild); R = C.load()[0].loc[:"2025-11"]
    jobs = [(c, y) for c in wild[:1000] for y in sorted(set(R.index[R[c].notna()].year))]; file = lambda c, y: S.RAW / f"holdings/{c}_{y}.gz"; file(0, 0).parent.mkdir(parents=True, exist_ok=True); print("wild funds", len(wild), "requests", len(jobs), "to do", sum(not file(*j).exists() for j in jobs), flush=True)
    for n, (c, y) in enumerate(jobs, 1):
        if file(c, y).exists(): continue
        for wait in (30, 60, 300, 900, 1800, 3600, None):          # the site now and then leaves a request unanswered
            time.sleep(4)
            try: r = requests.get(M.F10 + "FundArchivesDatas.aspx", params=dict(type="jjcc", code=c, topline=100, year=y, month="", rt="0.1"), headers=S.AGENT, timeout=20); break
            except requests.RequestException as e:
                print(n, c, y, type(e).__name__, flush=True)
                if wait is None: raise SystemExit("stopped: no answer")
                time.sleep(wait)
        if r.status_code != 200 or b"apidata" not in r.content or any(w in r.content[:5000] for w in S.BLOCK): raise SystemExit(f"stopped: refused, status {r.status_code} on {c} {y}")
        file(c, y).write_bytes(gzip.compress(r.content))
        if n % 200 == 0: print(n, "of", len(jobs), flush=True)
    print("done", flush=True)
