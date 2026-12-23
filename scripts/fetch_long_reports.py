"""Download the official interim and annual reports that were available during 2026 (throttled, cached)."""
import re, sys
from throttled import ak, http, ROOT
WANT = {"2025H1": ("2025年中期报告", "二0二五年中期报告"), "2025A": ("2025年年度报告", "二0二五年年度报告"), "2026H1": ("2026年中期报告", "二0二六年中期报告")}
for code in ("006662", "050027", "000171", "100038", "000009"):
    a = ak.fund_announcement_report_em(symbol=code)
    for q, names in WANT.items():
        f = ROOT / f"data/official/eastmoney_{code}_{q}.pdf"
        if f.exists(): continue
        hit = a[a["公告标题"].map(lambda x: x.endswith(names))]
        if len(hit) != 1: print(code, q, "matches", len(hit), list(hit["公告标题"])); continue
        r = http.get(f"https://pdf.dfcfw.com/pdf/H2_{hit['报告ID'].iloc[0]}_1.pdf"); r.raise_for_status()
        if not r.content.startswith(b"%PDF"): print(code, q, "not a PDF"); continue
        f.write_bytes(r.content); print(code, q, hit["公告日期"].iloc[0], len(r.content), flush=True)
