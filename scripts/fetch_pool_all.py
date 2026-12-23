"""Download one page per qualifying fund (slow, resumable). Stops at the first refusal, throttling, network error or unexpected page; never retries."""
import sys
from collections import Counter
import pandas as pd
import requests
import throttled
from count_pool import is_broad, page
from throttled import ROOT, http
throttled.MAX_RETRIES = 0
UA = {"User-Agent": "Mozilla/5.0"}


def wanted():
    p = pd.read_csv(ROOT / "data/pool/population.csv", dtype={"code": str}); p = p[~p.locked & ~p.listed_exchange]
    return p[(p.type != "股票指数") | p.last_seen_name.map(is_broad)].reset_index(drop=True)


if __name__ == "__main__":
    w = wanted(); todo = [c for c in w.code if page(c) is None]; print("wanted", len(w), Counter(w.type), "| still to fetch", len(todo), flush=True); missing = 0
    if "--fetch" in sys.argv:
        for i, c in enumerate(todo):
            try: r = http.get(f"https://fund.eastmoney.com/pingzhongdata/{c}.js", headers=UA)
            except requests.RequestException as e: sys.exit(f"STOPPED at {i} {c}: {type(e).__name__}")
            if r.status_code == 404 and (missing := missing + 1) <= 5: print("no page", c, flush=True); continue
            if r.status_code != 200 or "fS_code" not in r.text or c not in r.text[:3000]:
                for f in throttled.RAW.glob(f"fund_eastmoney_com_pingzhongdata_{c}_js_*"): f.rename(f.with_name("refused_" + f.name))      # never count an odd page as data
                sys.exit(f"STOPPED at {i} {c}: status {r.status_code}, {len(r.text)} characters")
            if i % 100 == 0: print(i, "of", len(todo), flush=True)
        print("ALL DONE", flush=True)
