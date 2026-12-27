"""What a set of predictions is worth, by our own rules: five risk bands of 20 funds, 100 held, at most 10 changed a month, fees, Qlib's daily account.
PYTHONPATH=. data/screener/qlib_env/bin/python -m screener.rd.score PRED.parquet NAME FROM TO OUT.json   (FROM and TO are the first and the last month with a list)"""
import json, sys
import numpy as np, pandas as pd
from .. import portfolio as Q, sources as S
from ..matrix_data import OUT
from ..matrix_eval import quality, wide
from ..targets import order


def measure(net, bench):
    """As Qlib reports it and the paper quotes it: means times 238, falls of the summed daily difference."""
    d = net - bench; c = d.cumsum(); return {"annualized_return": d.mean() * 238, "information_ratio": d.mean() / d.std() * 238 ** .5, "max_drawdown": (c - c.cummax()).min()}


def score(pred, name, a, b, last=None):
    import qlib
    from .. import qlib_backtest as K
    L = pd.read_parquet(OUT / "labels.parquet"); s = wide(pred).loc[a:b]; arr = order(L)(s.reindex(columns=wide(L["band"]).columns)).loc[a:b]; z = arr.copy(); z.columns = ["OF" + c for c in z]; assert (z.notna().sum(axis=1) >= 100).all(); z.to_parquet(K.HOME / f"scores/{name}.parquet")
    qlib.init(provider_uri=str(K.HOME / "daily"), region="cn", limit_threshold=None, logging_level=40); r = K.run("daily", name); r.index = pd.DatetimeIndex(r.index); gross, net = r["return"], r["return"] - r["cost"]; ix = S.index("930950").pct_change(fill_method=None).reindex(r.index).fillna(0); ix.iloc[0] = 0
    end = r.index[-1]; per = [t for t in s.index if t + pd.DateOffset(months=3) <= end + pd.Timedelta(days=5)]; ret = wide(L["return"]).loc[per]; q = s.loc[per].reindex(columns=ret.columns); ic, ric = q.corrwith(ret, axis=1), q.corrwith(ret, axis=1, method="spearman"); T = pd.read_parquet(OUT / "targets.parquet"); band = wide(L["band"]).loc[per]; tb = wide(T["档内排名"]).loc[per]; mb = np.mean([q.where(band == k).corrwith(ret.where(band == k), axis=1, method="spearman").mean() for k in range(1, 6)])
    lv = (1 + net).cumprod(); mo = lambda x: (1 + x).groupby(x.index.to_period("M")).prod() - 1; out = {"IC": ic.mean(), "ICIR": ic.mean() / ic.std(), "Rank IC": ric.mean(), "Rank ICIR": ric.mean() / ric.std(), "band Rank IC": float(mb)}
    for k, x in (("without", gross), ("with", net)): out |= {f"1day.excess_return_{k}_cost.{n}": v for n, v in measure(x, ix).items()}
    out |= {"yearly after fees": Q.yearly(mo(net)), "deepest fall": (lv / lv.cummax().clip(lower=1) - 1).min(), "months": len(s), "first day": str(r.index[0])[:10], "last day": str(end)[:10]}; return {k: float(v) if isinstance(v, (float, np.floating)) else v for k, v in out.items()}


if __name__ == "__main__":
    p, name, a, b, f = sys.argv[1:]; o = score(pd.read_parquet(p)["score"], name, a, b); json.dump(o, open(f, "w"), indent=1); print(json.dumps(o))
