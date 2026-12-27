"""Daily NAV: one table of daily returns, what it says at each month end, and the real deepest fall afterwards.
Run: python -m screener.daily build | python -m screener.daily 0|1|2|3 (a quarter of the models each)"""
import sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from . import compare as C, features as F, goals as N, grid as G, panel as P, sources as S, walk as W

OUT, YEAR, QUARTER = S.HOME / "round2_daily", 245, 60


def one(c):
    n = S.nav(c)
    if len(n) < 60: return c, None
    r = P.total_return(n)[0]; level = (1 + r).cumprod(); return c, level[~level.index.duplicated()].rename(c)


def build():
    """Daily returns on the exchange calendar. A fund that did not publish on a day has 0 that day and the whole move on the next; before its start, after its end and in gaps over 10 days it has nothing."""
    R, *_, ok = C.load(); R = pd.read_parquet(S.HOME / "returns.parquet"); days = S.index("H00300").index
    with ProcessPoolExecutor(3) as p: L = [x for _, x in p.map(one, list(ok.columns[ok.any()]), chunksize=40) if x is not None]
    L = pd.concat(L, axis=1).sort_index(); L = L.ffill(limit=10).reindex(days); D = L.pct_change(fill_method=None)
    m = L.groupby(L.index.to_period("M")).last().pct_change(fill_method=None); m.index = m.index.map(R.index.to_series().set_axis(R.index.to_period("M"))); wrong = (m[m.index.notna()].reindex(index=R.index, columns=D.columns) - R[D.columns]).abs() > .005
    D.astype("float32").to_parquet(S.HOME / "daily.parquet"); wrong.to_parquet(S.HOME / "daily_wrong.parquet"); print("days", len(D), "funds", D.shape[1], "months that disagree with the monthly table", int(wrong.sum().sum()))


def load(end=C.SEAL):
    D = pd.read_parquet(S.HOME / "daily.parquet")[:end]; return D, S.index("930950").pct_change(fill_method=None).reindex(D.index).fillna(0), pd.read_parquet(S.HOME / "daily_wrong.parquet")[:end]


def look(D, m, months, wrong=None, n=12):
    """Features at each month end from the last n months (245 trading days a year) up to that day, plus the same measures over the last 60 days. Needs 200 of 245 days; a wrong month inside the n months gives nothing."""
    YEAR = round(245 * n / 12); out = {}; V, mk = D.values.astype("float64"), m.values; at = D.index.searchsorted(pd.DatetimeIndex(months), side="right")
    for t, e in zip(months, at):
        if e < YEAR: continue
        w, b = V[e - YEAR:e], mk[e - YEAR:e]; fine = (~np.isnan(w)).sum(axis=0) >= YEAR * 200 / 245; w = np.where(fine & ~np.isnan(w), w, 0); q, bq = w[-QUARTER:], b[-QUARTER:]; f = {}
        lev = np.vstack([np.zeros(w.shape[1]), np.log1p(w).cumsum(axis=0)]); peak = np.maximum.accumulate(lev); lq = lev[-QUARTER - 1:]; f["d_r5"], f["d_r20"] = lev[-1] - lev[-6], lev[-1] - lev[-21]
        f["d_vol"], f["d_vol60"] = w.std(axis=0), q.std(axis=0); f["d_calmer"] = f["d_vol60"] / np.where(f["d_vol"] > 0, f["d_vol"], np.nan); f["d_down"], f["d_down60"] = np.sqrt((np.minimum(w, 0) ** 2).mean(axis=0)), np.sqrt((np.minimum(q, 0) ** 2).mean(axis=0))
        f["d_fall"], f["d_fall60"], f["d_from_high"] = (lev - peak).min(axis=0), (lq - np.maximum.accumulate(lq)).min(axis=0), lev[-1] - peak[-1]; f["d_since_high"] = YEAR - (len(lev) - 1 - np.argmax(lev[::-1], axis=0)); f["d_worst5"] = (lev[5:] - lev[:-5]).min(axis=0)
        for tag, x, y in (("", w, b), ("60", q, bq)):
            y0 = y - y.mean(); beta = y0 @ x / (y0 @ y0); rest = x - x.mean(axis=0) - np.outer(y0, beta); f["d_beta" + tag], f["d_own" + tag], f["d_ownvol" + tag] = beta, x.mean(axis=0) - beta * y.mean(), rest.std(axis=0)
        f["d_up"], f["d_dn"] = (w[b > 0] - b[b > 0][:, None]).mean(axis=0), (w[b < 0] - b[b < 0][:, None]).mean(axis=0); f["d_steady"] = f["d_own"] / np.where(f["d_ownvol"] > 0, f["d_ownvol"], np.nan); f["d_skew"] = ((w - w.mean(axis=0)) ** 3).mean(axis=0) / np.where(f["d_vol"] > 0, f["d_vol"], np.nan) ** 3
        for k, v in f.items(): out.setdefault(k, {})[t] = np.where(fine, v, np.nan)
    out = {k: pd.DataFrame(v, index=D.columns).T.reindex(months) for k, v in out.items()}
    if wrong is not None: bad = wrong.reindex(index=months, columns=D.columns).fillna(False).astype(float).rolling(n, min_periods=1).max() > 0; out = {k: v.where(~bad) for k, v in out.items()}
    return out


def fall(D, months, h, closed=()):
    """Deepest fall from a high during the h months after each month end, on daily values. No answer while the h months are not over or if a live fund stops early."""
    V, idx = np.log1p(D.values.astype("float64")), D.index; out = {}; has = ~np.isnan(V); last = np.where(has.any(axis=0), len(V) - 1 - has[::-1].argmax(axis=0), -1); gone = np.isin(D.columns, list(closed))
    for i, t in enumerate(months[:-h] if h < len(months) else []):
        a, b = idx.searchsorted(t, side="right"), idx.searchsorted(months[i + h], side="right"); w = np.vstack([np.zeros(V.shape[1]), np.nan_to_num(V[a:b]).cumsum(axis=0)]); good = (last >= a - 1) & (gone | (last >= b - 11)); out[t] = np.where(good, np.expm1((w - np.maximum.accumulate(w)).min(axis=0)), np.nan)
    return pd.DataFrame(out, index=D.columns).T.reindex(months)


def jobs():
    R, I, f, closed, x, ok = C.load(); D, m, wrong = load(); months = list(R.index); wide = lambda y: y.reindex(columns=ok.columns); d = {k: wide(v) for k, v in look(D, m, months, wrong).items()}; X = F.stack(x, I, ok); XD = F.stack({**x, **d}, I, ok); PC = lambda y: F.percentile(y, ok)
    r3, r12, dd = F.forward(R, 3, closed), F.forward(R, 12, closed), wide(fall(D, months, 12, closed)); mm = I["funds"].reindex(R.index); own = r12.sub(x["beta"].clip(0, 2).mul(np.expm1(np.log1p(mm).rolling(12).sum().shift(-12)), axis=0)); dd.to_parquet(OUT / "outcome_fall.parquet")
    return months, [("旧 风险", X, PC(dd), 12), ("加每日 风险", XD, PC(dd), 12), ("加每日 收益12", XD, PC(r12), 12), ("加每日 收益3", XD, PC(r3), 3), ("加每日 扣市场收益", XD, PC(own), 12), ("只有每日 风险", XD[[c for c in XD if c.startswith("d_")]], PC(dd), 12), ("只有每日 收益12", XD[[c for c in XD if c.startswith("d_")]], PC(r12), 12)]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "build": build()
    else:
        months, J = jobs()
        for name, X, y, h in J[int(sys.argv[1])::4]: t = time.time(); W.walk(G.Regress, X, y, months, G.FIRST, C.SEAL, h).to_parquet(OUT / f"{name}.parquet"); print(name, X.shape[1], "inputs", round(time.time() - t), "s", flush=True)
