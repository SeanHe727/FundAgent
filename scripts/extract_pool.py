"""Read the reports of the funds in data/pool/docs.csv and check every field against a second PDF library and arithmetic. Only new files are read. -> data/quarterly, data/bond_risk, data/pool/extract_check.csv"""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
import check_extraction as q, check_long_reports as l
ROOT = q.ROOT


def job(p):
    try: return read(p)
    except Exception as e: code, tag = re.match(r"eastmoney_(\d+)_(\w+)\.pdf", p.name).groups(); return dict(code=code, report=tag, fields=0, not_found="", problems=f"CRASH {type(e).__name__}: {e}", read=False)


def read(p):
    code, tag = re.match(r"eastmoney_(\d+)_(\w+)\.pdf", p.name).groups()
    if "Q" in tag: _, r, text, bad = q.job(p); miss = [k for k, ok in text.items() if not ok] if r else text; n = len(text) if r else 0; folder = "quarterly"
    else: _, r, miss, n, bad = l.job(p); folder = "bond_risk"
    if r:
        want = r["period"][1] if folder == "quarterly" else r["period_end"]; exp = f"{tag[:4]}-" + {"Q1": "03-31", "Q2": "06-30", "Q3": "09-30", "Q4": "12-31", "H1": "06-30", "A": "12-31"}[tag[4:]]
        if want != exp: bad = [*bad, f"period {want}, expected {exp}"]
        if folder == "quarterly" and r["code"] != code: bad = [*bad, f"report main code {r['code']}"]
        if not miss and not [b for b in bad if not b.startswith("report main code")]: (ROOT / "data" / folder / f"{code}_{tag}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    return dict(code=code, report=tag, fields=n, not_found=json.dumps(miss, ensure_ascii=False) if miss else "", problems="; ".join(bad), read=bool(r))


if __name__ == "__main__":
    codes = set(sys.argv[1:]) or set(pd.read_csv(ROOT / "data/pool/docs.csv", dtype=str).code); out = ROOT / "data/pool/extract_check.csv"
    have = lambda p, tag: (ROOT / "data" / ("quarterly" if "Q" in tag else "bond_risk") / f"{p.name.split('_')[1]}_{tag}.json").exists()
    files = [p for p in sorted((ROOT / "data/official").glob("eastmoney_*.pdf")) if (m := re.match(r"eastmoney_(\d+)_(\w+)\.pdf", p.name)) and m[1] in codes and not have(p, m[2])]
    with ProcessPoolExecutor(6) as ex: rows = list(ex.map(job, files))
    old = pd.read_csv(out, dtype={"code": str}).to_dict("records") if out.exists() else []; new = {(r["code"], r["report"]) for r in rows}
    pd.DataFrame([r for r in old if (r["code"], r["report"]) not in new] + rows).to_csv(out, index=False)
    print("reports", len(rows), "fields", sum(r["fields"] for r in rows), "clean", sum(r["read"] and not r["not_found"] and not r["problems"] for r in rows))
    for r in rows:
        if r["not_found"] or r["problems"] or not r["read"]: print(r["code"], r["report"], "| not found:", r["not_found"][:300], "|", r["problems"][:300])
