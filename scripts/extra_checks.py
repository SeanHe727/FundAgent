"""Follow-ups: dead-fund side datasets, report-list cap, official-vs-Eastmoney PDF text, size of the missing set."""
import re, pypdf
import pandas as pd
from throttled import ak, ROOT
t = [re.sub(r"\s", "", "".join(p.extract_text() for p in pypdf.PdfReader(ROOT / f"data/official/{s}_006662_2025Q3.pdf").pages)) for s in ("efunds", "eastmoney")]
print("official text == Eastmoney copy text:", t[0] == t[1])
for f, a in [(ak.fund_portfolio_bond_hold_em, dict(symbol="003434", date="2025")), (ak.fund_fee_em, dict(symbol="003434", indicator="运作费用")),
             (ak.fund_overview_em, dict(symbol="003434")), (ak.fund_individual_basic_info_xq, dict(symbol="003434"))]:
    try: d = f(**a); print(f.__name__, len(d), d.iloc[0].astype(str).str[:40].tolist()[:8] if len(d) else "")
    except Exception as e: print(f.__name__, type(e).__name__, str(e)[:160])
now = set(pd.read_csv(ROOT / "data/tables/all_names.csv", dtype=str)["基金代码"])
h = ak.fund_rating_sh(date="20200630"); m = h[~h["代码"].isin(now)]
print("2020-06 rated:", len(h), "missing now:", len(m), f"{len(m)/len(h):.1%}"); m.to_csv(ROOT / "data/missing_since_2020.csv", index=False)
print("name contains 债:", h["简称"].str.contains("债").sum(), "missing:", m["简称"].str.contains("债").sum())

from akshare.fund.fund_portfolio_em import _get_fund_archives_data as raw
for n in ("100", "1000"):
    c = raw("100038", "jjcc", "ccmx", {"topline": n, "year": "2025", "month": ""})["content"]
    print("100038 stock 2025, topline", n, "-> rows per quarter", [x.count("<tr>") - 1 for x in c.split("<h4")[1:]])
