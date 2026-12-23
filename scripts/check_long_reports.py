"""Extract the bond risk block from every saved interim/annual report and check it: second PDF library, arithmetic, neighbouring reports."""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pypdf
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from check_extraction import cut, no_headers, title
from investment_agent.long_report import check_arithmetic, derived, extract_risk


def job(p):
    try: r = extract_risk(p)
    except Exception as e: return p.name, None, f"{type(e).__name__}: {e}", 0, []
    pages = [x.extract_text() for x in pypdf.PdfReader(p).pages]; t = no_headers(re.sub(r"\s", "", "".join(pages)), title(pages[0])); f = lambda x: f"{x:,.2f}"; want = {}
    for k in ("net_assets", "total_assets", "liabilities", "repo", "abs", "bonds"):
        for i, x in enumerate(r[k] or ()):
            if x is not None: want[f"{k}[{i}]"] = f(x)
    for k, v in r["ratings"].items():
        if isinstance(v, dict):
            for n, xs in v.items():
                if any(xs): want[f"{k} {n}"] = n + "".join("[-－]" if x is None else re.escape(f(x)) for x in xs)
    for i, b in enumerate(r["buckets"][:2]):
        for k in ("assets", "liabilities", "gap", "repo"):
            for j, x in enumerate(b[k]):
                if x is not None: want[f"bucket {i} {k} {j}"] = f(x)
    yuan = lambda x: "[-－]" if x is None else ("(?:减少约|-)" if x < 0 else "(?:增加约)?") + re.escape(f(abs(x)))
    wan = lambda x: "[-－]" if x is None else ("减少" if x < 0 else "增加") + "约" + f"{abs(x) / 1e4:,.0f}"
    for k, w in (("rate_up", "(?:上升|增加|上调)"), ("rate_down", "(?:下降|减少|下调)")):
        if r[k]: want[k] = "利率(?:平行)?" + w + r"(?:25个?基点|25基准点|25BP|25bp|0\.25%|0\.25个百分点)" + "".join(map(yuan if r["rate_unit"] == "元" else wan, r[k]))
    for x in r["bond_mix"]:
        if x["amount"] is not None: want["mix " + x["label"]] = re.escape(x["label"]).replace("（", "[（(]").replace("）", "[）)]") + re.escape( f(x["amount"]) + f"{x['pct']:.2f}")
    for n in r["issuers"]: want["issuer " + n] = "|".join([re.escape(n)] + [re.escape(n[:i]) + r"\d{1,3}" + re.escape(n[i:]) for i in range(2, len(n))])                # a page number may stand inside
    if r["credit_bonds_pct"]: want["credit_bonds_pct"] = f"比例为{r['credit_bonds_pct']:.2f}%"
    miss = [k for k, w in want.items() if not re.search(w, t)]
    miss = [k for k in miss if not (k.startswith("bucket") and cut(t, want[k]) or k.startswith("mix ") and (x := next(x for x in r["bond_mix"] if "mix " + x["label"] == k)) and any(x["label"][:i] in t and x["label"][i:] in t for i in range(4, len(x["label"]) + 1)) and cut(t, f(x["amount"])))]      # cut by a page end; both rows are also checked by arithmetic
    return p.name, r, miss, len(want), check_arithmetic(r)


if __name__ == "__main__":
    out = ROOT / "data/bond_risk"; out.mkdir(exist_ok=True); files = sorted(p for p in (ROOT / "data/official").glob("eastmoney_*") if re.search(r"_(\d{4}H1|\d{4}A)\.pdf$", p.name)); got = {}; n = 0
    with ProcessPoolExecutor(4) as ex: res = list(ex.map(job, files))
    for name, r, miss, k, bad in res:
        if r is None: print(name, "FAILED", miss); continue
        code, q = re.match(r"eastmoney_(\d+)_(\w+)\.pdf", name).groups(); got[code, q] = r; n += k; (out / f"{code}_{q}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1)); d = derived(r)
        print(f"{code} {q} {r['period_end']} fields {k} not in text {miss} | arithmetic {bad}\n    NAV {r['net_assets'][0]:,.2f} repo {r['repo'][0]} ({d['repo_ratio']:.2%}) | +25bp {r['rate_up'] and r['rate_up'][0]} duration {d['implied_duration'] and round(d['implied_duration'], 2)} | unrated {d['unrated_ratio']:.2%} ABS {d['abs_ratio']:.2%} | ratings { {a: (b if not isinstance(b, dict) else '%.0f' % (b['合计'][0] or 0)) for a, b in r['ratings'].items()} } | issuers {len(r['issuers'])} {r['issuers']} {r['rate_note'] or ''}")
    print("TOTAL fields", n)
    for (c, q), r in got.items():                      # the previous year-end printed in 2026H1 must equal what the 2025 annual report printed
        a = got.get((c, "2025A"))
        if q != "2026H1" or not a: continue
        diff = [k for k in ("net_assets", "total_assets", "repo", "rate_up", "rate_down") if (r[k] and r[k][1]) != (a[k] and a[k][0])] + [k for k, v in r["ratings"].items() if isinstance(v, dict) and isinstance(a["ratings"].get(k), dict) and {n: x[1] for n, x in v.items()} != {n: x[0] for n, x in a["ratings"][k].items()}]
        print(c, "2026H1 comparatives vs 2025A:", diff or "all equal")
