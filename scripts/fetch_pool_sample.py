"""Draw a fixed stratified sample for the candidate-pool estimate and download one page per fund (throttled, cached, <= 300 funds).

Population: every code on the 2023-03 to 2025-12 rating lists, including funds that have vanished since, one share class each.
-> data/pool/population.csv, data/pool/sample.csv, data/pool/pages.json
"""
import json, random, re, sys
import pandas as pd
from throttled import ak, ROOT, RAW
OUT = ROOT / "data/pool"; OUT.mkdir(exist_ok=True); SEED, PER, GONE = 20261222, 45, 40
TYPES = {"货币型-普通货币": "货币", "债券型-中短债": "短债", "债券型-长债": "纯债", "债券型-信用债": "纯债", "债券型-利率债": "纯债", "债券型-混合一级": "混合债", "债券型-混合二级": "混合债", "指数型-股票": "股票指数"}
LOCKED = re.compile(r"定期开放|定开|封闭|持有|滚动|最短|周期|季季|月月|双月|个月|\d+天|理财债")
u = pd.read_csv(ROOT / "data/universe/fund_universe.csv", dtype=str); u["gone"] = u.missing_now == "True"
by_name = lambda n: "货币" if re.search("货币|现金", n) else "短债" if "短债" in n else "混合或纯债" if "债" in n else "股票指数" if re.search("指数|ETF联接|沪深300|中证500", n) and not re.search("债|QDII", n) else None
u["type"] = [by_name(n) if g else TYPES.get(t) for n, g, t in zip(u.last_seen_name, u.gone, u.current_type)]; u["listed_exchange"] = u.last_seen_name.str.contains("ETF") & ~u.last_seen_name.str.contains("联接")
u["cls"] = u.last_seen_name.str.extract(r"([A-Z])(?:类)?$")[0].fillna(""); u["base"] = [re.sub(r"[A-Z](类)?$", "", n) for n in u.last_seen_name]
u["order"] = u.cls.map(lambda c: 0 if c in ("", "A") else 1); p = u[u.type.notna()].sort_values(["base", "order", "code"]); n_codes = p.groupby("type").size()
p = p.drop_duplicates("base"); p["locked"] = p.last_seen_name.str.contains(LOCKED)
co = ak.fund_aum_em(); col = next(c for c in co.columns if "公司" in c); short = sorted({re.sub(r"(基金管理|资产管理|证券资产管理|证券)?(股份)?有限(责任)?公司$|\(中国\)|（中国）", "", x) for x in co[col]}, key=len, reverse=True)
p["company"] = [next((s for s in short if len(s) >= 2 and n.startswith(s)), "") for n in p.last_seen_name]
two = p.loc[p.company == "", "last_seen_name"].str[:2].value_counts(); common = set(two[two >= 5].index) - {"上证", "中证", "沪深", "深证", "MS"}
p["company"] = [c or (n[:2] if n[:2] in common else "") for n, c in zip(p.last_seen_name, p.company)]       # securities firms' asset managers
p["stratum"] = ["已消失" if g else t for g, t in zip(p.gone, p.type)]; p.to_csv(OUT / "population.csv", index=False)
print("codes by type", n_codes.to_dict()); print(p.groupby(["stratum", "locked", "listed_exchange"]).size().to_string()); print("no company match", (p.company == "").sum(), p[p.company == ""].last_seen_name.head(15).tolist())
q = p[~p.locked & ~p.listed_exchange]; s = pd.concat([g.loc[random.Random(SEED).sample(sorted(g.index), min(len(g), GONE if k == "已消失" else PER))].assign(stratum_size=len(g)) for k, g in q.groupby("stratum")])
s.to_csv(OUT / "sample.csv", index=False); print("sample", s.stratum.value_counts().to_dict(), flush=True); assert len(s) <= 300
if "--fetch" in sys.argv:
    for i, c in enumerate(s.code):
        try: ak.fund_open_fund_info_em(symbol=c, indicator="单位净值走势")
        except Exception as e: err = type(e).__name__                       # money funds have no such table; the page is still cached
        if i % 25 == 0: print(i, flush=True)
    print("done", flush=True)
