# How to read files
```python
import pandas as pd
df = pd.read_hdf("fund_daily.h5", key="data")
```
The key is always "data".

| File | Content |
| --- | --- |
| fund_daily.h5 | index (datetime, instrument), one row per trading day and fund. `$ret`: the fund's total return of that day (dividends included). `$nav`: the total-return level since the first day in the file. About 3 million rows. |
| market_daily.h5 | index datetime only. Daily returns, not levels: `$fund_index` (CSI active equity fund index, the benchmark), `$csi300`, `$csi500`, `$csi1000`, `$csi300_growth`, `$csi300_value` (total return), `$sector_NN` (CSI 300 level-1 sector indices). |
| fund_month.h5 | index (datetime, instrument), one row per month end (last trading day) and fund that is in the pool that month. |

Columns of fund_month.h5:
- Without `$`: the base inputs the model ALREADY uses, as places (0 to 1) among the funds of the same month: r1, r2, r3, r6, r24 (returns over so many months), r3x1, r6x1, r24x1 (leaving out the last month), speed, up_run, down_run, from_high, drawdown, vol6, vol24, down_vol, beta, resid (part of the return not explained by the market), in_falls, beats (share of months ahead of the market), and from the last 24 months of daily returns d_r5, d_r20, d_vol, d_vol60, d_calmer, d_down, d_down60, d_fall, d_fall60, d_from_high, d_since_high, d_worst5, d_beta, d_own (daily return beyond beta), d_ownvol, d_beta60, d_own60, d_ownvol60, d_up, d_dn, d_steady (d_own / d_ownvol), d_skew. mkt3, mkt24, spread: market return over 3 and 24 months and the dispersion between funds, the same for all funds of a month.
- With `$`: raw values the model does NOT use yet, known at that month end. From quarterly reports: `$size` (log of net assets), `$size_change_1q`, `$net_flow_1q`, `$net_flow_4q` (log change of size not explained by performance), `$stock_share`, `$cash_share`, `$bond_share` (percent of net assets), `$stock_share_change`, `$stock_share_sd`. From manager records: `$manager_months`, `$managers`, `$manager_career_months`, `$manager_funds`, `$manager_assets`, `$manager_skill`, `$manager_record`, `$months_since_change`, `$manager_changes_3y`, `$managers_left_6m`.

Mutual funds have one value a day and no price range, no volume and no turnover. A fund's row is missing before it started.
Only the factor value on the last trading day of each month is used, so writing month-end rows only is enough and preferred.
Work on wide tables (`df["$ret"].unstack()`) with vectorised rolling functions; a groupby-apply over 2,000 funds is too slow. The time limit is 10 minutes and memory is limited to about 4 GB.
