"""Top-five bond weight per fund and quarter, as % of net assets and % of the bond portfolio."""
import re, sys
import pandas as pd, pypdf
from throttled import http, ROOT
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store, parse_report_title
OFF, s = ROOT / "data/official", Store(ROOT / "data/fund_pit.sqlite"); out = []
for c in ("006662", "050027", "000171", "000009"):
    rep = pd.read_csv(ROOT / f"data/tables/{c}_reports.csv", dtype=str)
    for y, q in [(2025, i) for i in (1, 2, 3, 4)] + [(2026, i) for i in (1, 2, 3)]:
        f = OFF / f"eastmoney_{c}_{y}Q{q}.pdf"
        if not f.exists():
            hit = rep[[parse_report_title(t) == (y, f"Q{q}") for t in rep["公告标题"]]]
            r = http.get(f"https://pdf.dfcfw.com/pdf/H2_{hit['报告ID'].iloc[-1]}_1.pdf"); r.raise_for_status(); f.write_bytes(r.content)
        t = re.sub(r"\s", "", "".join(p.extract_text() for p in pypdf.PdfReader(f).pages)); assert re.search(rf"{y}年第{q}季度报告", t), f
        # Total row of the "by bond type" table; whatever the row number is
        i = t.find("按债券品种分类的债券投资组合"); m = re.search(r"合计([\d,]+\.\d\d)(\d+\.\d\d)", t[i:i + 900]) if i >= 0 else None
        end = f"{y}-{['03-31','06-30','09-30','12-31'][q-1]}"
        w = sorted((float(x[0]) for x in s.db.execute("SELECT json_extract(payload,'$.weight') FROM records WHERE dataset='bond_holding' AND fund=? AND report_date=?", (c, end))), reverse=True)[:5]
        tot = float(m[2]) if m else None
        out.append(dict(fund=c, quarter=f"{y}Q{q}", top5_pct_nav=round(sum(w), 2), bond_pct_nav=tot, top5_pct_bonds=round(sum(w) / tot * 100, 1) if tot else None))
d = pd.DataFrame(out); d.to_csv(ROOT / "reports/top5_bonds.csv", index=False)
for v in ("top5_pct_nav", "bond_pct_nav", "top5_pct_bonds"): print(v); print(d.pivot(index="fund", columns="quarter", values=v).to_string())
