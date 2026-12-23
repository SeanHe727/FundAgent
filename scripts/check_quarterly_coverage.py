"""Are the holdings rows AKShare labels with a quarter actually printed in that quarterly report?"""
import re, pypdf
import pandas as pd
from throttled import ROOT
for f in sorted((ROOT / "data/official").glob("eastmoney_0*_20??Q?.pdf")) + sorted((ROOT / "data/official").glob("eastmoney_1*_20??Q?.pdf")):
    _, c, q = f.stem.split("_"); text = re.sub(r"\s", "", "".join(p.extract_text() for p in pypdf.PdfReader(f).pages))
    for kind, col, top in (("stock", "股票", 10), ("bond", "债券", 5)):
        try: d = pd.read_csv(ROOT / f"data/tables/{c}_{kind}_{q[:4]}.csv", dtype={f"{col}代码": str})
        except pd.errors.EmptyDataError: continue
        d = d[d["季度"].str.contains(f"{q[5]}季")].sort_values(["占净值比例", "持仓市值"], ascending=False)
        if d.empty: continue
        hit = d[f"{col}代码"].map(lambda x: x in text); rest = hit[top:]
        print(f"{c} {q} {kind}: top-{top} in report {hit[:top].sum()}/{len(hit[:top])}; remaining in report {rest.sum()}/{len(rest)}", "| absent:", d[~hit][f"{col}名称"].head(4).tolist() if len(d[~hit]) else "")
