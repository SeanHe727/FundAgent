"""Separate models for return and for risk, and inputs that weigh recent months more. Run: python -m screener.goals 0|1|2 (a third of the models each)"""
import sys, time
import numpy as np, pandas as pd
from . import compare as C, features as F, grid as G, task as T, walk as W

OUT = C.S.HOME / "round1d_goals"


def ahead(R, closed):
    """Log returns with cash after a fund has closed; a live fund's missing month stays missing."""
    L, last = np.log1p(R), R.apply(pd.Series.last_valid_index)
    for c in closed: L.loc[L.index > last[c], c] = L.loc[L.index > last[c], c].fillna(0)
    return L


def fall(L, h):
    """Deepest fall from a high during the next h months, month ends only; 0 is no fall, -0.3 is thirty percent."""
    worst, peak, level = L * 0, L * 0, L * 0
    for k in range(1, h + 1): level = level + L.shift(-k); peak = np.maximum(peak, level); worst = np.minimum(worst, level - peak)
    return np.expm1(worst)


def capture(L, m, h, up):
    """Average monthly return minus the fund index over the next h months, in the index's rising (or falling) months only."""
    side = ((m > 0) if up else (m < 0)).astype(float); gap = np.expm1(L).sub(m, axis=0).mul(side, axis=0); return gap.rolling(h).sum().shift(-h).div(side.rolling(h).sum().shift(-h).replace(0, np.nan), axis=0)


def recent(R, I):
    """Weighted averages with half-lives of 1, 3 and 6 months over the past 24 months, needing 12: near months count most, far ones are background."""
    m, f = I["funds"].reindex(R.index), {}; e = R.sub(m, axis=0)
    for hl in (1, 3, 6):
        w = .5 ** (np.arange(24) / hl); n = sum(R.shift(k).notna() * w[k] for k in range(24)); mean = lambda x: sum(x.shift(k).fillna(0) * w[k] for k in range(24)) / n
        good = R.notna() & (R.notna().rolling(24, min_periods=1).sum() >= 12); f[f"near{hl}"] = mean(e).where(good); f[f"nearvol{hl}"] = np.sqrt(mean(e ** 2)).where(good); f[f"nearbad{hl}"] = np.sqrt(mean(R.clip(upper=0) ** 2)).where(good)
    return f


def jobs(R, I, x, ok, closed):
    X, L = F.stack(x, I, ok), ahead(R, closed); m = I["funds"].reindex(R.index); near = F.stack({**x, **recent(R, I)}, I, ok); far = F.stack({**x, **{f"long_{k}": v for k, v in T.window(R, I, 24).items()}}, I, ok); P = lambda y: F.percentile(y, ok)
    r3, r12, d12 = F.forward(R, 3, closed), F.forward(R, 12, closed), fall(L, 12); own = r12.sub(x["beta"].clip(0, 2).mul(np.expm1(np.log1p(m).rolling(12).sum().shift(-12)), axis=0))
    return [("收益 未来12个月", X, P(r12), 12), ("风险 未来12个月回撤", X, P(d12), 12), ("扣除市场后的收益 未来12个月", X, P(own), 12), ("跌市表现 未来12个月", X, P(capture(L, m, 12, False)), 12), ("涨市表现 未来12个月", X, P(capture(L, m, 12, True)), 12),
            ("收益3 加近期加权", near, P(r3), 3), ("收益3 加24个月", far, P(r3), 3), ("收益12 加近期加权", near, P(r12), 12), ("收益12 加24个月", far, P(r12), 12)]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); R, I, f, closed, x, ok = C.load()
    for name, X, y, h in jobs(R, I, x, ok, closed)[int(sys.argv[1])::3]:
        t = time.time(); W.walk(G.Regress, X, y, list(R.index), G.FIRST, C.SEAL, h).to_parquet(OUT / f"{name}.parquet"); print(name, round(time.time() - t), "s", flush=True)
