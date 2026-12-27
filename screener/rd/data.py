"""What the agent gets: daily values, market readings, size, holdings and managers, and our 42 inputs, all ended at the end of 2021. data/screener/qlib_env/bin/python -m screener.rd.data
give/all: the full history up to 2021; give/part: a small piece for trying code; give/early: the full history cut at 2019-06-28, for the look-ahead test. hold/full: up to 2025-11, never named to the agent, for the check at the end."""
import pathlib
import numpy as np, pandas as pd
from .. import compare as C, sources as S, style as ST
from ..matrix_data import OUT

RD = S.HOME / "rd"; SEEN = pd.Timestamp("2021-12-31"); CUT = pd.Timestamp("2019-06-28")
RAW = {"s_size": "size", "s_grow": "size_change_1q", "s_flow": "net_flow_1q", "s_flow4": "net_flow_4q", "s_stock": "stock_share", "s_cash": "cash_share", "s_bond": "bond_share", "s_stockmove": "stock_share_change", "s_stocksd": "stock_share_sd", "m_tenure": "manager_months", "m_people": "managers", "m_career": "manager_career_months", "m_load": "manager_funds", "m_aum": "manager_assets", "m_skill": "manager_skill", "m_record": "manager_record", "m_since": "months_since_change", "m_changes": "manager_changes_3y", "m_left": "managers_left_6m"}
NOTE = open(pathlib.Path(__file__).parent / "data.md").read()


def folder(p, D, M, X, end, start=None, funds=None):
    p.mkdir(parents=True, exist_ok=True); D = D.loc[start:end, funds if funds is not None else D.columns]; D = D.loc[:, D.notna().any()]
    d = D.stack().dropna().rename("$ret").to_frame(); d.index.names = ["datetime", "instrument"]; lv = (1 + D.fillna(0)).cumprod().where(D.notna()).stack(); d["$nav"] = lv.reindex(d.index).values
    d = d.astype("float32"); d.index = d.index.set_levels([d.index.levels[0].astype("datetime64[ns]"), d.index.levels[1].astype(str)]); d.sort_index().to_hdf(p / "fund_daily.h5", key="data")
    m = M.loc[start:end].astype("float32"); m.index = m.index.astype("datetime64[ns]"); m.index.name = "datetime"; m.to_hdf(p / "market_daily.h5", key="data")
    x = X[(X.index.get_level_values(0) <= end) & (X.index.get_level_values(0) >= (start or pd.Timestamp(0)))]; x = x[x.index.get_level_values(1).isin(D.columns)].astype("float32"); x.index = pd.MultiIndex.from_arrays([x.index.get_level_values(0).astype("datetime64[ns]"), x.index.get_level_values(1).astype(str)], names=["datetime", "instrument"]); x.sort_index().to_hdf(p / "fund_month.h5", key="data")
    (p / "README.md").write_text(NOTE); print(p.name, "daily rows", len(d), "funds", D.shape[1], "monthly rows", len(x), str(D.index[0])[:10], str(D.index[-1])[:10], flush=True)


if __name__ == "__main__":
    X = pd.read_parquet(OUT / "inputs_24.parquet"); s, g = pd.read_pickle(S.HOME / "round4_extra/features.pkl"); t, c = X.index.get_level_values(0), X.index.get_level_values(1)
    extra = {}
    for k, v in {**s, **g}.items(): v = v.copy(); v.columns = ["OF" + z for z in v.columns]; v.index = v.index.to_period("M"); z = v.stack(); extra["$" + RAW[k]] = z.reindex(pd.MultiIndex.from_arrays([t.to_period("M"), c])).values
    X = X.assign(**extra); D = pd.read_parquet(S.HOME / "daily.parquet")[:C.SEAL]; D.columns = ["OF" + z for z in D.columns]; pool = set(c); D = D[[z for z in D.columns if z in pool]]
    r = lambda k: S.index(k).pct_change(fill_method=None).reindex(D.index).fillna(0); Z = ST.drivers(D.index); M = pd.DataFrame({"$fund_index": r("930950"), "$csi300": r("H00300"), "$csi500": r("H00905"), "$csi1000": r("H00852"), "$csi300_growth": r("H00918"), "$csi300_value": r("H00919")} | {f"$sector_{k[1:]}": Z[k] + Z["mkt"] for k in Z if k[0] == "s" and k[1:].isdigit()})
    seen = sorted(set(c[t <= SEEN]) & set(D.columns)); some = list(np.random.default_rng(0).choice(sorted(set(c[t <= pd.Timestamp("2016-01-31")]) & set(D.columns)), 80, replace=False))
    folder(RD / "give/all", D[seen], M, X, SEEN); folder(RD / "give/part", D, M, X, pd.Timestamp("2018-12-31"), pd.Timestamp("2015-01-01"), some); folder(RD / "give/early", D[seen], M, X, CUT); folder(RD / "hold/full", D, M, X, C.SEAL)
