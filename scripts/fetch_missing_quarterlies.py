"""Download quarterly PDFs of 2025-2026 that are not saved yet (throttled, cached)."""
import sys
from throttled import ak, http, ROOT
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import parse_report_title
for code in ("006662", "050027", "000171", "100038", "000009"):
    for r in ak.fund_announcement_report_em(symbol=code).to_dict("records"):
        k = parse_report_title(r["公告标题"])
        if not k or k[0] < 2025 or not k[1].startswith("Q"): continue
        f = ROOT / f"data/official/eastmoney_{code}_{k[0]}{k[1]}.pdf"
        if f.exists(): continue
        p = http.get(f"https://pdf.dfcfw.com/pdf/H2_{r['报告ID']}_1.pdf"); p.raise_for_status(); assert p.content.startswith(b"%PDF")
        f.write_bytes(p.content); print(code, k, r["公告日期"], len(p.content), flush=True)
