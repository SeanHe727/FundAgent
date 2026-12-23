"""Estimate how many funds pass the draft candidate-pool rules on sample dates of 2026, from the fixed stratified sample."""
import datetime as dt, json, math, re, sys
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]; SH = dt.timezone(dt.timedelta(hours=8))
DATES = ["2026-01-05", "2026-04-01", "2026-07-01", "2026-10-09", "2026-12-21"]
MIN_YEARS, MIN_SIZE, MAX_GAP, PER_COMPANY = 3, 2.0, 15, 2                  # years, hundred million yuan, calendar days, funds per company and type
BROAD = re.compile(r"沪深300|中证500|中证800|中证1000|中证2000|中证A50|中证A100|中证A500|A50|A500|中证100(?!0)|上证50|上证180|上证综|创业板(指|$|ETF|A|联接|指数)|科创50|科创创业50|深证100|深证成指|国证2000|MSCI中国A|创业板增强")
NARROW = re.compile(r"医|药|生物|证券公司|券商|金融|银行|保险|地产|基建|通信|信息|科技|软件|芯片|半导体|电子|有色|资源|能源|材料|工业|制造|消费|食品|酒|农|军工|汽车|环保|电力|红利|股息|价值|成长|质量|低波|动量|治理|责任|ESG|碳|等权|基本面|行业|主题")


def is_broad(name): return bool(BROAD.search(name)) and not NARROW.search(name)


def page(code):
    f = next((ROOT / "data/raw").glob(f"fund_eastmoney_com_pingzhongdata_{code}_js_*.body"), None)
    if not f: return None
    t = f.read_text(encoding="utf-8", errors="replace"); g = lambda n: json.loads(m[1]) if (m := re.search(rf"var {n}\s*=\s*(\[.*?\]|\{{.*?\}})\s*;", t, re.S)) else None
    day = lambda x: dt.datetime.fromtimestamp(x / 1000, SH).date().isoformat()
    nav = [day(r["x"]) for r in g("Data_netWorthTrend") or []] or [day(r[0]) for r in g("Data_millionCopiesIncome") or []]; s = g("Data_fluctuationScale") or {}
    return dict(days=sorted(set(nav)), size={q: x["y"] for q, x in zip(s.get("categories", []), s.get("series", [])) if x["y"] is not None})


def visible_quarter(day):
    """Latest quarter whose report is surely out: one month after quarter end (reports are due within 15 working days)."""
    d = dt.date.fromisoformat(day); ends = [dt.date(y, m, e) for y in (d.year - 1, d.year) for m, e in ((3, 31), (6, 30), (9, 30), (12, 31))]
    return max(q for q in ends if q + dt.timedelta(days=31) < d).isoformat()


def verdict(p, day, name, kind):
    """First rule the fund fails on `day`, or 'pass'. Uses only values dated before the day."""
    days = [x for x in p["days"] if x < day] if p else []; gap = lambda a, b: (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
    if not days or gap(days[-1], day) > MAX_GAP: return "已无净值"
    if gap(days[0], day) < MIN_YEARS * 365.25: return "成立不足3年"
    if (z := p["size"].get(visible_quarter(day))) is None: return "规模未知"
    if z < MIN_SIZE: return "规模不足2亿"
    year = [x for x in days if gap(x, day) <= 366]
    if any(gap(a, b) > MAX_GAP for a, b in zip(year, year[1:])): return "净值有缺口"
    if kind == "股票指数" and not is_broad(name): return "非宽基指数"
    return "pass"


def wilson(k, n, z=1.96):
    c = (k + z * z / 2) / (n + z * z); h = z * math.sqrt(k * (n - k) / n + z * z / 4) / (n + z * z); return max(0, c - h), min(1, c + h)


if __name__ == "__main__":
    s = pd.read_csv(ROOT / "data/pool/sample.csv", dtype={"code": str}); pages = {c: page(c) for c in s.code}; print("pages", sum(p is not None for p in pages.values()), "of", len(s), "| with NAV", sum(bool(p and p["days"]) for p in pages.values()), "| with sizes", sum(bool(p and p["size"]) for p in pages.values()))
    err = [(c, q, p["size"].get(e), round(o / 1e8, 2)) for c in ("006662", "050027", "000171", "100038", "000009") for q, e in (("2025Q3", "2025-09-30"), ("2025Q4", "2025-12-31"), ("2026Q1", "2026-03-31"), ("2026Q2", "2026-06-30"), ("2026Q3", "2026-09-30")) for p in [page(c)] for o in [json.loads((ROOT / f"data/quarterly/{c}_{q}.json").read_text())["class_nav"][0]] if abs((p["size"].get(e) or 0) - o / 1e8) > 0.0051]
    print("size vs official quarterly report, first share class: 25 compared, differences", err); rows = []
    for d in DATES:
        s["v"] = [verdict(pages[c], d, n, t) for c, n, t in zip(s.code, s.last_seen_name, s.type)]
        for k, g in s.groupby("stratum"):
            n, N, ok = len(g), int(g.stratum_size.iloc[0]), int((g.v == "pass").sum()); lo, hi = wilson(ok, n); rows.append(dict(day=d, size_quarter=visible_quarter(d), stratum=k, N=N, n=n, passed=ok, estimate=round(N * ok / n), low=round(N * lo), high=round(N * hi), reasons=g.v[g.v != "pass"].value_counts().to_dict()))
    r = pd.DataFrame(rows); r.to_csv(ROOT / "data/pool/estimate.csv", index=False); print(r.to_string()); print(r.groupby("day").estimate.sum())
    pop = pd.read_csv(ROOT / "data/pool/population.csv", dtype={"code": str}).fillna({"company": ""}); e = pop[~pop.locked & ~pop.listed_exchange & ~pop.gone]; e = e[(e.type != "股票指数") | e.last_seen_name.map(is_broad)]
    cap = e[e.company != ""].groupby(["type", "company"]).size().clip(upper=PER_COMPANY).groupby("type").sum(); print("names only (type, no lock-up, one class, broad index):", e.type.value_counts().to_dict(), "| upper limit with at most", PER_COMPANY, "per company:", cap.to_dict(), "| no company", (e.company == "").sum())
    b = pd.read_csv(ROOT / "data/tables/all_purchase.csv", dtype={"基金代码": str}).set_index("基金代码"); x = s[(s.v == "pass")]; st = b.reindex(x.code); print("current purchase status of funds passing on", DATES[-1], st["申购状态"].fillna("无记录").value_counts().to_dict(), "| daily limit <= 1000:", int((st["日累计限定金额"] <= 1000).sum()), "of", len(x))
    print("five funds:", {c: verdict(page(c), DATES[-1], n, t) for c, n, t in (("006662", "", "短债"), ("050027", "", "纯债"), ("000171", "", "混合债"), ("100038", "富国沪深300指数增强A", "股票指数"), ("000009", "", "货币"))})
