"""Stage 4: more readings of the market, the same for all funds of a month and known at its end. python -m screener.market"""
import numpy as np, pandas as pd
from . import compare as C, daily as Y, features as F, style as ST
from .matrix_data import OUT


def readings(R, I, D, ok):
    """One row per month end. R monthly fund returns, I monthly index returns, D daily fund returns (only its days are used), ok which funds are in the pool."""
    I = I.reindex(R.index); g = np.log1p(I["funds"]); d = ST.drivers(D.index); at = lambda s: s.reindex(R.index, method="ffill"); level = g.cumsum(); r3, r6 = F.back(R, 3), F.back(R, 6)
    worked = pd.Series({t: R.loc[t].where(ok.loc[p]).corr(r6.loc[p].where(ok.loc[p]), method="spearman") if ok.loc[p].sum() > 100 else np.nan for p, t in zip(R.index[:-1], R.index[1:])}).reindex(R.index)
    return pd.DataFrame({"m_funds1": g, "m_funds3": g.rolling(3).sum(), "m_high": np.expm1(level - level.rolling(24, min_periods=12).max()), "m_vol60": at(d["mkt"].rolling(60).std() * 245 ** .5), "m_small3": at(d["small"].rolling(60).sum()), "m_growth3": at(d["growth"].rolling(60).sum()),
                         "m_rising": (r3 > 0).where(ok).astype(float).mean(axis=1), "m_worked3": worked.rolling(3, min_periods=1).mean()})          # m_worked3: whether last month's winners of six months went on winning, over the past 3 months


if __name__ == "__main__":
    R, I, f, closed, x, ok12 = C.load(); ok = ok12 & F.back(R, 24).notna(); D, m, wrong = Y.load(); Z = readings(R, I, D, ok); cut = pd.Timestamp("2018-06-30")
    early = readings(R[:cut], I[:cut], D[:cut], ok[:cut]); t = early.index[-40:]; print("largest change when everything after 2018-06 is cut off", float((early.loc[t] - Z.loc[t]).abs().max().max()))
    months = pd.read_parquet(OUT / "labels.parquet").index.get_level_values(0).unique(); Z = Z.loc[months]; print("missing", Z.isna().sum().to_dict()); Z.fillna(0).astype("float32").to_parquet(OUT / "market.parquet"); print(Z.describe().T.round(3).to_string())
