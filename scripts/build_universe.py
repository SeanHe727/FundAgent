"""Historical fund list from rating agencies (2023 on) joined to the current AKShare name list.

Writes data/universe/{rating_seen,fund_universe,missing_sample}.csv. Coverage is limited to rated funds.
"""
import json, random, re
import pandas as pd
from bs4 import BeautifulSoup
from throttled import ak, http, ROOT

OUT = ROOT / "data" / "universe"; OUT.mkdir(exist_ok=True)
seen, failed = [], []
for agency, page, fn in (("招商证券", 2, ak.fund_rating_zs), ("上海证券", 3, ak.fund_rating_sh), ("济安金信", 4, ak.fund_rating_ja)):
    soup = BeautifulSoup(http.get(f"https://fund.eastmoney.com/data/fundrating_{page}.html").text, "lxml")
    for d in [o["value"] for o in soup.find("select", attrs={"id": "rqoptions"})]:
        if d < "2023-01-01": continue
        try:
            t = fn(date=d.replace("-", ""))
            s = pd.DataFrame(dict(agency=agency, rating_date=d, code=t["代码"].astype(str).str.zfill(6), name=t["简称"]))
            bad = ~s["code"].str.fullmatch(r"\d{6}")
            seen.append(s[~bad]); print(agency, d, len(s), "bad codes", int(bad.sum()), "dups", int(s["code"].duplicated().sum()), flush=True)
        except Exception as e:
            failed.append((agency, d, f"{type(e).__name__}: {e}")); print("FAILED", failed[-1], flush=True)
seen = pd.concat(seen).drop_duplicates(["agency", "rating_date", "code"]).sort_values(["rating_date", "agency", "code"])
seen.to_csv(OUT / "rating_seen.csv", index=False)
now = pd.read_csv(ROOT / "data/tables/all_names.csv", dtype=str)[["基金代码", "基金简称", "基金类型"]]
now.columns = ["code", "current_name", "current_type"]
u = seen.groupby("code").agg(last_seen_name=("name", "last"), first_seen=("rating_date", "min"), last_seen=("rating_date", "max"),
                             n_dates=("rating_date", "nunique"), agencies=("agency", lambda a: "/".join(sorted(set(a))))).reset_index()
u = u.merge(now, on="code", how="left"); u["missing_now"] = u["current_name"].isna()
u.to_csv(OUT / "fund_universe.csv", index=False)
print("codes ever rated:", len(u), "| missing now:", int(u.missing_now.sum()), "| current list:", len(now), "| never rated since 2023:", len(set(now.code) - set(u.code)))
for d in ("2023-03-31", "2023-12-31", "2024-12-31", "2025-12-31"):
    c = set(seen[seen.rating_date == d].code); print(d, "rated", len(c), "missing now", len(c - set(now.code)))

# Order matters; conversion must name the new product, so a change of sales agent does not match
RULES = [("merged", r"合并"), ("converted", r"转型|变更注册|变更为.*(基金相关|公募基金|货币市场基金)"), ("liquidated", r"清算|合同终止|终止上市|财产分配")]
random.seed(2026); rows = []
for code in sorted(random.sample(sorted(u[u.missing_now].code), 20)):
    r = dict(code=code, name=u.set_index("code").last_seen_name[code])
    try:
        n = ak.fund_open_fund_info_em(symbol=code, indicator="单位净值走势"); r["last_nav"] = n["净值日期"].max() if len(n) else None
    except Exception as e: r["last_nav"] = f"{type(e).__name__}: {str(e)[:60]}"
    try:
        j = http.get("http://api.fund.eastmoney.com/f10/JJGG", params=dict(fundcode=code, pageIndex="1", pageSize="100", type="0"),
                     headers={"Referer": f"http://fundf10.eastmoney.com/jjgg_{code}.html", "User-Agent": "Mozilla/5.0"}).json()
        a = [(x["PUBLISHDATEDesc"] if "PUBLISHDATEDesc" in x else x["PUBLISHDATE"][:10], x["TITLE"]) for x in j["Data"]]
        r["n_ann"] = j["TotalCount"]; r["class"] = "unknown"
        for k, pat in RULES:
            hit = [x for x in a if re.search(pat, x[1])]
            if hit: r["class"], r["evidence_date"], r["evidence"] = k, *hit[0]; break
        r["latest_title"] = a[0][1] if a else ""
    except Exception as e: r["class"], r["evidence"] = "unknown", f"{type(e).__name__}: {str(e)[:80]}"
    rows.append(r); print(json.dumps(r, ensure_ascii=False, default=str), flush=True)
pd.DataFrame(rows).to_csv(OUT / "missing_sample.csv", index=False)

# Quarterly reports used to test which holdings rows are really in the quarterly report
rep = {("000171", "2026Q1"): "2026年第1季度报告", ("000171", "2025Q2"): "2025年第2季度报告", ("000171", "2025Q3"): "2025年第3季度报告",
       ("100038", "2025Q2"): "二0二五年第2季度报告", ("100038", "2025Q3"): "二0二五年第3季度报告", ("000009", "2025Q2"): "2025年第2季度报告"}
for (c, q), title in rep.items():
    t = pd.read_csv(ROOT / f"data/tables/{c}_reports.csv", dtype=str); i = t[t["公告标题"].str.endswith(title)]["报告ID"].iloc[0]
    p = http.get(f"https://pdf.dfcfw.com/pdf/H2_{i}_1.pdf"); (ROOT / f"data/official/eastmoney_{c}_{q}.pdf").write_bytes(p.content); print(c, q, i, p.status_code, len(p.content), flush=True)
