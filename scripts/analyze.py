"""Quality checks on data/tables. Writes reports/quality.csv and reports/announcement_match.csv."""
import re, sys
import pandas as pd
from throttled import ak, ROOT
T = ROOT / "data" / "tables"; OUT = ROOT / "reports"
FUNDS = ["006662", "050027", "000171", "100038", "000009"]
START, TODAY = pd.Timestamp("2023-12-21"), pd.Timestamp("2026-12-21")
def rd(n):
    try: return pd.read_csv(T / f"{n}.csv", dtype={"股票代码": str, "债券代码": str, "基金代码": str})
    except (FileNotFoundError, pd.errors.EmptyDataError): return pd.DataFrame()
cal = pd.to_datetime(ak.calendar_trade_date_hist_sina()["trade_date"])
CN = {"一": 1, "二": 2, "三": 3, "四": 4}
q, match = [], []
for c in FUNDS:
    for ind in ("单位净值走势", "累计净值走势", "每万份收益", "7日年化收益率"):
        d = rd(f"{c}_{ind}")
        if d.empty: continue
        d["净值日期"] = pd.to_datetime(d["净值日期"]); full = len(d)
        d = d[(d["净值日期"] >= START) & (d["净值日期"] <= TODAY)]
        exp = cal[(cal >= START) & (cal <= d["净值日期"].max())]
        miss = sorted(set(exp) - set(d["净值日期"]))
        q.append(dict(fund=c, dataset=ind, rows=len(d), rows_all=full, start=d["净值日期"].min().date(), end=d["净值日期"].max().date(),
            nulls=int(d.isna().sum().sum()), dups=int(d["净值日期"].duplicated().sum()), note=f"缺交易日 {len(miss)}: {[str(x.date()) for x in miss[:5]]}; 非交易日行 {len(set(d['净值日期'])-set(cal))}"))
    rep = rd(f"{c}_reports"); pub = {}
    for t, day in zip(rep["公告标题"], rep["公告日期"]):
        t = re.sub(r"[二〇○零0一三四五六七八九]{4}(?=\s*年)", lambda m: "".join(str("〇一二三四五六七八九".find(ch)) if ch in "一二三四五六七八九" else "0" for ch in m[0]), t)  # 二0二五年 -> 2025年
        m = re.search(r"(20\d\d)\s*年", t)
        if not m or "摘要" in t: continue
        y = int(m[1]); k = re.search(r"第?([1-4一二三四])季度?报", t)
        kind = f"Q{CN.get(k[1]) or k[1]}" if k else "中期" if re.search("中期|半年", t) else "年报" if "年度报告" in t else None
        if kind: pub.setdefault((y, kind), []).append(day)
    q.append(dict(fund=c, dataset="定期报告公告", rows=len(rep), rows_all=len(rep), start=rep["公告日期"].min(), end=rep["公告日期"].max(), nulls=int(rep.isna().sum().sum()), dups=int(rep["报告ID"].duplicated().sum()), note=""))
    for kind, code, top in (("stock", "股票代码", 10), ("bond", "债券代码", 5)):
        for y in (2025, 2026):
            d = rd(f"{c}_{kind}_{y}")
            if d.empty: q.append(dict(fund=c, dataset=f"{kind}_{y}", rows=0, note="空")); continue
            d["k"] = d["季度"].str.extract(r"(\d)季度")[0].astype(int)
            q.append(dict(fund=c, dataset=f"{kind}_{y}", rows=len(d), rows_all=len(d), start=f"{y}Q{d.k.min()}", end=f"{y}Q{d.k.max()}", nulls=int(d.isna().sum().sum()),
                          dups=int(d.duplicated(["k", code]).sum()), note="各季行数 " + str(d.groupby("k").size().to_dict())))
            for k, g in d.groupby("k"):
                extra = {2: "中期", 4: "年报"}.get(k); days = pub.get((y, f"Q{k}"), [])
                match.append(dict(fund=c, kind=kind, quarter=f"{y}Q{k}", rows=len(g), weight=round(g["占净值比例"].sum(), 2),
                    quarterly_report=";".join(days), full_report=";".join(pub.get((y, extra), [])) if extra else "", over_top_n=len(g) > top))
q, match = pd.DataFrame(q), pd.DataFrame(match)
q.to_csv(OUT / "quality.csv", index=False); match.to_csv(OUT / "announcement_match.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 110)
print(q.to_string()); print(match.to_string())
print("无公告日期的季度:", int((match.quarterly_report == "").sum()), "/", len(match), "| 同季多个日期:", int(match.quarterly_report.str.contains(";").sum()))
# 006662 A: 2025Q3 return from the NAV series, dividends included
n = rd("006662_单位净值走势"); n["净值日期"] = pd.to_datetime(n["净值日期"]); n = n.set_index("净值日期")
w = n["2025-07-01":"2025-09-30"]; print("006662 2025Q3 日增长率复利 %", round(((1 + w["日增长率"] / 100).prod() - 1) * 100, 3))
print("NAV 6/30, 9/30:", n["单位净值"].asof("2025-06-30"), n["单位净值"].asof("2025-09-30")); print(rd("006662_分红送配详情").head(12).to_string())
