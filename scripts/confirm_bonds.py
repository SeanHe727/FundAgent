"""Check every bond row beyond the top five against the official quarterly report text.

Confirmed = the row's code and name are printed next to each other in that quarter's report.
Writes data/bond_confirmation.csv, which load_db.py uses to release rows at the quarterly date.
"""
import re, sys
import pandas as pd, pypdf
from throttled import http, ROOT
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import parse_report_title, report_dates
T, OFF = ROOT / "data/tables", ROOT / "data/official"
SQ = lambda s: re.sub(r"\s", "", s)
CB_HEAD = re.compile(r"处于转股期的可转换债券(?:（[^）]*）)?明细")
rows = []
for c in ("000171", "000009"):
    rep = pd.read_csv(T / f"{c}_reports.csv", dtype=str)
    for y in (2025, 2026):
        d = pd.read_csv(T / f"{c}_bond_{y}.csv", dtype={"债券代码": str}); d["q"] = d["季度"].str.extract(r"(\d)季度")[0].astype(int)
        for q, g in d.groupby("q"):
            f = OFF / f"eastmoney_{c}_{y}Q{q}.pdf"
            if not f.exists():
                hit = rep[[parse_report_title(t) == (y, f"Q{q}") for t in rep["公告标题"]]]
                r = http.get(f"https://pdf.dfcfw.com/pdf/H2_{hit['报告ID'].iloc[-1]}_1.pdf"); r.raise_for_status(); f.write_bytes(r.content)
            t = SQ("".join(p.extract_text() for p in pypdf.PdfReader(f).pages))
            assert re.search(rf"{y}年第{q}季度报告", t), f        # right document
            m = CB_HEAD.search(t); cb = ""
            if m:
                rest = t[m.end():]; e = re.search(r"5\.\d+\.\d+报告期末前十名股票|§6", rest); cb = rest[:e.start()] if e else rest
            g = g.sort_values(["占净值比例", "持仓市值", "债券代码"], ascending=[False, False, True]).reset_index(drop=True)
            for i, r in g.iloc[5:].iterrows():
                key = r["债券代码"] + SQ(r["债券名称"])
                rows.append(dict(fund=c, report_date=f"{y}-{['03-31','06-30','09-30','12-31'][q-1]}", code=r["债券代码"], name=r["债券名称"], weight=r["占净值比例"],
                                 confirmed=key in t, code_only=(r["债券代码"] in t) and key not in t, in_conversion_table=key in cb))
            x = pd.DataFrame([z for z in rows if z["fund"] == c and z["report_date"].startswith(str(y))][-len(g[5:]):])
            print(c, y, q, "beyond top5", len(x), "confirmed", x.confirmed.sum(), "code only", x.code_only.sum(), "in conversion table", x.in_conversion_table.sum(), "| CB section found", bool(m), flush=True)
d = pd.DataFrame(rows); d.to_csv(ROOT / "data/bond_confirmation.csv", index=False)
print(len(d), "rows; confirmed", d.confirmed.sum(), "; in conversion table", d.in_conversion_table.sum()); print(d[~d.confirmed].to_string())
