"""Packets for the pool funds as of a day, plus an independent check of returns and drawdowns against the site's own daily growth. Usage: build_pool_packets.py [CODE ...] -> data/pool/packets/CODE.json"""
import sys
import pandas as pd
from build_packets import ROOT, Store, build
from build_pool100 import series
from investment_agent.pool import drawdown, total_return, window
DAY = "2026-12-21"; OUT = ROOT / "data/pool/packets"

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); d = pd.read_csv(ROOT / "data/pool/docs.csv", dtype={"code": str}); pick = sys.argv[1:] or list(d.code); s = Store(ROOT / "data/fund_pit.sqlite"); good = 0
    for c in pick:
        try: p = build(s, c, DAY)
        except (Exception, SystemExit) as e: print(c, "NO PACKET", type(e).__name__, str(e)[:200]); continue
        f = {x.id: x for x in p.facts if x.status == "ok"}; lv, _ = series(c); bad = []
        for w, y in (("1y", 1), ("3y", 3)):
            v = window(lv, DAY, y)
            for name, mine in (("perf.return." + w, total_return(v)), ("risk.max_drawdown." + w, drawdown(v))):
                if name not in f: bad.append(f"{name} missing")
                elif abs(f[name].value - mine) > 0.0006: bad.append(f"{name} {f[name].value:.4%} vs site {mine:.4%}")
        (OUT / f"{c}.json").write_text(p.model_dump_json(indent=1)); good += not bad; print(c, len(f), "facts", "| gaps", len(p.facts) - len(f), "| summary", p.summary_must_use, "| differs from site:", bad or "none", flush=True)
    print("packets agreeing with the site", good, "of", len(pick))
