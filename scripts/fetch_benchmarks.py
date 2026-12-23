"""Fetch benchmark component indices into data/tables/index_*.csv (one request each)."""
import pandas as pd
from throttled import ak, http, ROOT
T = ROOT / "data/tables"
JOBS = {"cbond_综合_财富_1年以下": lambda: ak.bond_index_general_cbond("综合指数", "财富", "1年以下"),
        "cbond_新综合_财富_1年以下": lambda: ak.bond_index_general_cbond("新综合指数", "财富", "1年以下"),
        "cbond_新综合_财富_总值": lambda: ak.bond_index_general_cbond("新综合指数", "财富", "总值"),
        "cbond_信用债总_财富_总值": lambda: ak.bond_index_general_cbond("信用债总指数", "财富", "总值"),
        "csi_000300": lambda: ak.index_hist_csindex("000300", "20091201", "20261221")[["日期", "收盘"]],
        "csi_000832": lambda: ak.index_hist_csindex("000832", "20130101", "20261221")[["日期", "收盘"]]}
for n, f in JOBS.items():
    try:
        d = f(); d.columns = ["date", "value"]; d = d.dropna().sort_values("date"); d.to_csv(T / f"index_{n}.csv", index=False)
        print(n, len(d), d.date.iloc[0], d.date.iloc[-1], "dups", d.date.duplicated().sum(), flush=True)
    except Exception as e: print(n, "FAILED", type(e).__name__, str(e)[:200], flush=True)
t = pd.read_csv(T / "050027_reports.csv", dtype=str); i = t[t["公告标题"].str.contains("2025年第3季度报告")]["报告ID"].iloc[0]
(ROOT / "data/official/eastmoney_050027_2025Q3.pdf").write_bytes(http.get(f"https://pdf.dfcfw.com/pdf/H2_{i}_1.pdf").content)
