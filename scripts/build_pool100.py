"""List of 100 (20 largest per type) and the rule-based control selection (10 per type) for two decision days. -> data/pool/pool100_DAY.csv, reports/pool100.txt"""
import functools, json, re, sys
import pandas as pd
from count_pool import DATES, ROOT, is_broad, page, verdict, visible_quarter
from fetch_pool_all import wanted
sys.path.insert(0, str(ROOT))
from investment_agent.pool import control, drawdown, growth, largest, levels, relative, total_return, window
import datetime as dt
DAYS = ["2026-04-01", "2026-12-21"]; TYPES = ["货币", "短债", "纯债", "混合债", "股票指数"]; SH = dt.timezone(dt.timedelta(hours=8))
INDEX = ["科创创业50", "沪深300", "中证1000", "中证500", "中证800", "中证A500", "中证A100", "上证50", "上证180", "上证综", "科创50", "深证100", "国证2000", "创业板", "MSCI中国A50", "MSCI中国A", "富时中国A50", "国证A50"]
index_of = lambda name: next((k for k in INDEX if k in name), None)


def body(code): return next((ROOT / "data/raw").glob(f"fund_eastmoney_com_pingzhongdata_{code}_js_*.body")).read_text(encoding="utf-8", errors="replace")
def var(t, n): return json.loads(m[1]) if (m := re.search(rf"var {n}\s*=\s*(\[.*?\]|\{{.*?\}})\s*;", t, re.S)) else None
day_of = lambda x: dt.datetime.fromtimestamp(x / 1000, SH).date().isoformat()


def series(code):
    """Total-return level by day, and the days whose growth disagrees with the site's own."""
    t = body(code); rows = var(t, "Data_netWorthTrend")
    if rows: g, odd = growth([(day_of(r["x"]), r["y"], r["unitMoney"], None if r["equityReturn"] is None else r["equityReturn"] / 100) for r in rows]); return levels(g), odd
    return levels([(day_of(d), 1 + v / 10000) for d, v in var(t, "Data_millionCopiesIncome")]), []


@functools.cache
def sizes(code):
    a = var(body(code), "Data_assetAllocation") or {}; s = next((x["data"] for x in a.get("series", []) if x["name"] == "净资产"), None)
    return tuple(zip(a["categories"], s)) if s else ()


def kind(r):
    if r.type != "混合或纯债": return r.type
    return "纯债" if re.search("纯债|利率|国开|政策性|信用债", r.last_seen_name) else "混合债"             # vanished funds: their former type is guessed from the name


def one_class(rows):
    """One share class per fund. The site prints the same whole-fund sizes for every class, so an identical size history identifies the fund (company names change); the class whose name ends in A is kept."""
    best = {}
    for x in sorted(rows, key=lambda x: (not re.search(r"A(/B)?$", x["name"]), x["code"])): best.setdefault(x.get("history") or x["code"], x)
    return list(best.values())


def candidates(w, day):
    q, out, why = visible_quarter(day), [], {}
    for r in w.itertuples():
        v = verdict(page(r.code), day, r.last_seen_name, r.type); why[(kind(r), v)] = why.get((kind(r), v), 0) + 1
        if v == "pass": h = sizes(r.code); z = dict(h).get(q); own = page(r.code)["size"][q]; out.append(dict(code=r.code, name=r.last_seen_name, type=kind(r), company=r.company, class_size=own, size=own if z is None else z, size_basis="单个份额" if z is None else "整只基金", gone=r.gone, history=h if z is not None else None))
    return one_class(out), why


def measure(r, day, indices):
    s, odd = series(r["code"]); r.pop("history", None); r["index"] = index_of(r["name"]) if r["type"] == "股票指数" else ""
    if r["index"]: s = relative(s, indices[r["index"]])
    a, b = window(s, day, 1), window(s, day, 3)
    if not a or not b: raise ValueError(f"{r['code']}: history too short on {day}")
    since = b[0][0]; r.update(r1=total_return(a), r3=total_return(b), dd3=drawdown(b), last=b[-1][0], odd_days=sum(d >= since for d, *_ in odd)); return r


def lists(w, day):
    c, why = candidates(w, day); return {k: largest([x for x in c if x["type"] == k]) for k in TYPES}, {k: largest([x for x in c if x["type"] == k], 20, 999) for k in TYPES}, c, why


if __name__ == "__main__":
    w = wanted(); left = [c for c in w.code if page(c) is None]; print("funds", len(w), "| pages missing", len(left), left[:5])
    if left and "--partial" not in sys.argv: sys.exit("download not finished")
    indices = {k: list(pd.read_csv(ROOT / f"data/calibration/tr_{k}.csv", dtype={"day": str}).itertuples(index=False, name=None)) for k in INDEX if (ROOT / f"data/calibration/tr_{k}.csv").exists()}
    for day in DAYS:
        top, free, c, why = lists(w, day); print(f"\n##### {day}  size quarter {visible_quarter(day)}  passing {len(c)}"); rows = []
        for k in TYPES:
            print(f"\n[{k}] rules: { {v: n for (t, v), n in sorted(why.items(), key=lambda x: -x[1]) if t == k} } | without the company limit {20 - len({x['code'] for x in free[k]} & {x['code'] for x in top[k]})} of 20 would differ")
            if k == "股票指数" and (need := {index_of(x["name"]) for x in top[k]} - set(indices)): print("  index data missing:", need, [x["name"] for x in top[k]]); continue
            g = [measure(x, day, indices) for x in top[k]]; best = {x["code"] for x in control(g)}
            for x in sorted(g, key=lambda x: x["score"]): x["control"] = x["code"] in best; print(f"  {'*' if x['control'] else ' '} {x['code']} {x['name']:<24} {x['size']:8.1f}亿 {x['size_basis']} 1y {x['r1']:7.2%} 3y {x['r3']:7.2%} dd3 {x['dd3']:7.2%} score {x['score']:5.2f} {x['index']} last {x['last']} {'GONE' if x['gone'] else ''} {'odd days ' + str(x['odd_days']) if x['odd_days'] else ''}")
            rows += g
        pd.DataFrame(rows).to_csv(ROOT / f"data/pool/pool100_{day}.csv", index=False)
