"""Fetch all datasets for the sample funds; write data/tables/*.csv and data/fetch_log.csv."""
import sys
import pandas as pd
from throttled import ak, ROOT
sys.path.insert(0, str(ROOT))
from investment_agent.holdings import bond_holdings

FUNDS = {"006662": "超短债", "050027": "纯债(长债)", "000171": "混合二级债", "100038": "宽基指数", "000009": "货币"}
FEES = ["交易状态", "申购与赎回金额", "交易确认日", "运作费用", "申购费率", "申购费率（前端）", "赎回费率", "赎回费率（前端）"]  # page wording differs by fund; one of the two 申购 names is expected to fail
T = ROOT / "data" / "tables"
log = []

def run(code, name, fn, *a, **k):
    try:
        df = fn(*a, **k)
        df = pd.DataFrame() if df is None else df
        df.to_csv(T / f"{code}_{name}.csv", index=False)
        log.append(dict(fund=code, dataset=name, ok=True, rows=len(df), error=""))
    except Exception as e:
        log.append(dict(fund=code, dataset=name, ok=False, rows=0, error=f"{type(e).__name__}: {e}"))
    print(log[-1], flush=True)

run("all", "names", ak.fund_name_em)
run("all", "purchase", ak.fund_purchase_em)
for c in FUNDS:
    run(c, "overview", ak.fund_overview_em, symbol=c)
    inds = ["每万份收益", "7日年化收益率"] if c == "000009" else ["单位净值走势", "累计净值走势"]
    for i in inds + ["分红送配详情", "拆分详情"]:
        run(c, i, ak.fund_open_fund_info_em, symbol=c, indicator=i)
    for y in ("2025", "2026"):
        run(c, f"stock_{y}", ak.fund_portfolio_hold_em, symbol=c, date=y)
        run(c, f"bond_{y}", bond_holdings, c, y)
    for f in FEES:
        run(c, f"fee_{f}", ak.fund_fee_em, symbol=c, indicator=f)
    run(c, "reports", ak.fund_announcement_report_em, symbol=c)
    run(c, "xq_basic", ak.fund_individual_basic_info_xq, symbol=c)
    run(c, "xq_fees", ak.fund_individual_detail_info_xq, symbol=c)
    for d in ("20250930", "20260930"):
        run(c, f"xq_assets_{d}", ak.fund_individual_detail_hold_xq, symbol=c, date=d)
pd.DataFrame(log).to_csv(ROOT / "data" / "fetch_log.csv", index=False)
