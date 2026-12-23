"""Which back-adjusted price is a real total return? Sina's adjusted growth, 2020-01-02 to 2026-12-21, against raw closes plus the announced dividends and share bonuses. No Eastmoney."""
import warnings; warnings.filterwarnings("ignore")
import net, akshare as ak, pandas as pd
A, B = "2020-01-02", "2026-12-21"
for s in ("sh600519", "sz300308", "sz002594", "sz000858", "sh601318"):
    raw, hfq = (ak.stock_zh_a_hist_sina(symbol=s, start_date="20200101", end_date="20261221", adjust=a).assign(date=lambda d: d.date.astype(str)).set_index("date").close for a in ("", "hfq"))
    dv = ak.stock_history_dividend_detail(symbol=s[2:], indicator="分红"); dv["d"] = dv["除权除息日"].astype(str); dv = dv[(dv.d > A) & (dv.d <= B)]
    reinvest = simple = 1.0; cash = 0.0; units = 1.0
    for r in dv.sort_values("d").itertuples():
        prev = raw[raw.index < r.d].iloc[-1]; k = 1 + (r.送股 + r.转增) / 10; reinvest *= k * prev / (prev - r.派息 / 10); cash += units * r.派息 / 10; units *= k      # value held through the ex-day
    g = raw[B] / raw[A]; print(s, "days", len(raw), "ex-days", len(dv), "| Sina adjusted", round(hfq[B] / hfq[A], 4), "| dividends reinvested", round(g * reinvest, 4), "| cash kept", round((raw[B] * units + cash) / raw[A], 4), "| raw price", round(g, 4))
