"""Compare our formulas with the performance tables printed in official quarterly reports (class A)."""
import math, pathlib, re, statistics, sys
import pypdf
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store
from investment_agent.metrics import BENCHMARKS, Series, benchmark_return, months_back, _trading_days
s = Store(ROOT / "data/fund_pit.sqlite"); LATE = "2026-12-21"; worst = {}
ALT = {"006662": dict(BENCHMARKS["006662"], indices=[("cbond_新综合_财富_1年以下", 1.0)])}
for f in sorted((ROOT / "data/official").glob("eastmoney_*_20??Q?.pdf")):
    _, c, q = f.stem.split("_"); end = q[:4] + "-" + ["03-31", "06-30", "09-30", "12-31"][int(q[5]) - 1]
    t = re.sub(r"\s", "", "".join(p.extract_text() for p in pypdf.PdfReader(f).pages))
    for name, months in (("过去三个月", 3), ("过去六个月", 6), ("过去一年", 12), ("过去三年", 36), ("过去五年", 60)):
        m = re.search(name + r"(-?\d+\.\d+)%(\d+\.\d+)%(-?\d+\.\d+)%(\d+\.\d+)%", t)
        if not m: print(c, q, name, "table row not found"); continue
        base = months_back(end, months); g = Series(s, c, LATE); start = max(d for d in g.values if d <= base); gr = g.growth(start, end)
        ret = (math.prod(x for _, x in gr) - 1) * 100; td = set(_trading_days(s, base, end)); sd = statistics.stdev(x - 1 for d, x in gr if g.money or d in td) * 100
        spec = dict(BENCHMARKS[c], since="2000-01-01", until=None); b = benchmark_return(s, spec, base, end, LATE)[0] * 100
        err = [ret - float(m[1]), sd - float(m[2]), b - float(m[3])]
        for k, e in zip(("return", "std", "benchmark"), err): worst.setdefault((c, k), []).append(abs(e))
        alt = f" alt {benchmark_return(s, ALT[c], base, end, LATE)[0]*100:.3f}" if c in ALT else ""
        print(c, q, name, f"official {m[1]} {m[2]} {m[3]} | ours {ret:.4f} {sd:.4f} {b:.4f}{alt} | diff " + " ".join(f"{e:+.4f}" for e in err))
for k, v in sorted(worst.items()): print(*k, "windows", len(v), "largest difference (percentage points)", round(max(v), 4))
