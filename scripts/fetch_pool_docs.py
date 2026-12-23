"""Reports, fees, dividends and splits for the funds in data/pool/docs.csv (slow, resumable). 4 seconds between requests; one retry after a timeout, then it stops. Stops at the first refusal. Usage: fetch_pool_docs.py [CODE ...]"""
import sys
import pandas as pd
import requests
import throttled
from throttled import ak, http, ROOT
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import parse_report_title
throttled.MAX_RETRIES, throttled.MIN_GAP = 1, 4.0; T = ROOT / "data/tables"; OUT = ROOT / "data/official"
WANT = {(2025, "H1"): "2025H1", (2025, "FY"): "2025A", (2026, "Q1"): "2026Q1", (2026, "Q2"): "2026Q2", (2026, "H1"): "2026H1", (2026, "Q3"): "2026Q3"}      # latest report plus two earlier ones of each kind
FEES = ["交易状态", "申购与赎回金额", "交易确认日", "运作费用", "申购费率", "申购费率（前端）", "赎回费率", "赎回费率（前端）"]


def save(code, name, d): d.to_csv(T / f"{code}_{name}.csv", index=False)


def fund(c, money):
    for i in ["每万份收益", "7日年化收益率"] if money else ["单位净值走势", "累计净值走势"]: save(c, i, ak.fund_open_fund_info_em(symbol=c, indicator=i))       # page already saved by the size download
    for i in ("分红送配详情", "拆分详情"):
        try: d = ak.fund_open_fund_info_em(symbol=c, indicator=i)
        except (KeyError, ValueError, IndexError) as e: print(c, i, "none on the page", type(e).__name__, flush=True); d = None
        save(c, i, pd.DataFrame() if d is None else d)
    got = []
    for f in FEES:
        try: save(c, f"fee_{f}", ak.fund_fee_em(symbol=c, indicator=f)); got.append(f)
        except requests.RequestException: raise
        except Exception: pass                                             # wording differs by fund; completeness is checked below
    if lack := [n for n in ("运作费用", "申购费率", "赎回费率") if not any(g.startswith(n) for g in got)]: print(c, "fee tables missing", lack, flush=True)
    r = ak.fund_announcement_report_em(symbol=c); save(c, "reports", r); last = {}
    for x in r.to_dict("records"):
        if (k := parse_report_title(x["公告标题"])) in WANT and (k not in last or x["公告日期"] >= last[k]["公告日期"]): last[k] = x                              # a correction replaces the first version
    for k, tag in WANT.items():
        f = OUT / f"eastmoney_{c}_{tag}.pdf"
        if f.exists(): continue
        if k not in last: print(c, tag, "not published on the site", flush=True); continue
        p = http.get(f"https://pdf.dfcfw.com/pdf/H2_{last[k]['报告ID']}_1.pdf")
        if p.status_code != 200 or not p.content.startswith(b"%PDF"): sys.exit(f"STOPPED {c} {tag}: status {p.status_code}, {len(p.content)} bytes")
        f.write_bytes(p.content)


if __name__ == "__main__":
    d = pd.read_csv(ROOT / "data/pool/docs.csv", dtype={"code": str}); pick = set(sys.argv[1:])
    for n, r in enumerate(d[d.code.isin(pick)].itertuples() if pick else d.itertuples()):
        try: fund(r.code, r.type == "货币")
        except requests.RequestException as e: sys.exit(f"STOPPED {r.code}: {type(e).__name__} {e.request.url if e.request else ''}")
        print(n + 1, "of", len(pick) or len(d), r.code, r.name, flush=True)
    print("ALL DONE", flush=True)
