"""Round 1a: every method under the same monthly rebalancing. The last twelve months are cut off on loading and stay unseen.
Run: python -m screener.compare tune | score H | report"""
import json, sys, time
import numpy as np, pandas as pd
from . import features as F, methods as M, portfolio as Q, sources as S, walk as W

SEAL, VAL, TEST, K = pd.Timestamp("2025-11-30"), (pd.Timestamp("2017-12-01"), pd.Timestamp("2019-09-30")), pd.Timestamp("2019-12-01"), 100
OUT = S.HOME / "round1a"; HORIZONS = (3, 1, 6)


def load():
    R, I, f = (pd.read_parquet(S.HOME / f"{n}.parquet") for n in ("returns", "index", "funds")); R, I = R[:SEAL], I[:SEAL]
    closed = [c for c in f.index[f.type == "已清盘"] if R[c].notna().any() and R[c].last_valid_index() < SEAL]; x = F.features(R, I); ok = F.eligible(x); return R, I, f, closed, x, ok


def tune():
    """Choose each model's setting on 2018-2019 only, by the average future place of its 100 picks three months later."""
    R, I, f, closed, x, ok = load(); X = F.stack(x, I, ok); pct = F.percentile(F.forward(R, 3, closed), ok); months = list(R.index); best, log = {}, []
    for name, (cls, grid) in M.MODELS.items():
        for g in grid:
            t = time.time(); s = W.walk(lambda: cls(**g), X, pct, months, *VAL, 3); p = pct.reindex_like(s).where(W.top(s, K)); v = p.mean(axis=1).mean(); log.append(dict(model=name, setting=str(g), place=round(v, 4), seconds=round(time.time() - t, 1))); print(log[-1], flush=True)
            if v > best.get(name, (0,))[0]: best[name] = (v, g)
    pd.DataFrame(log).to_csv(OUT / "tuning.csv", index=False); (OUT / "settings.json").write_text(json.dumps({k: v[1] for k, v in best.items()}, ensure_ascii=False))


def score(h):
    R, I, f, closed, x, ok = load(); X = F.stack(x, I, ok); pct = F.percentile(F.forward(R, h, closed), ok); best = json.loads((OUT / "settings.json").read_text())
    for name, (cls, _) in M.MODELS.items():
        t = time.time(); W.walk(lambda: cls(**best[name]), X, pct, list(R.index), TEST, SEAL, h).to_parquet(OUT / f"scores_{name[:2]}_{h}.parquet"); print(name, h, round(time.time() - t), "s", flush=True)


def picks(ok, X, h, k=K):
    test = [m for m in ok.index if m >= TEST]; out = {n: rule(X).unstack().reindex(index=test, columns=ok.columns) for n, rule in M.RULES.items()}
    out |= {n: pd.read_parquet(OUT / f"scores_{n[:2]}_{h}.parquet").reindex(index=test, columns=ok.columns) for n in M.MODELS}; return {n: W.top(s, k) for n, s in out.items()}


def report():
    R, I, f, closed, x, ok = load(); X = F.stack(x, I, ok); test = [m for m in R.index if m >= TEST]; fwd = {h: F.forward(R, h, closed) for h in (1, 3, 6)}; pct = {h: F.percentile(fwd[h], ok) for h in fwd}
    P = picks(ok, X, 3); P20 = picks(ok, X, 3, 20); g = np.random.default_rng(1); rows, place = [], {}
    base, _ = Q.run(ok.loc[test], R, 0, 0); ix = I.reindex(base.index)
    def line(name, r, turn=None, pk=None):
        d = dict(method=name, 年化=Q.yearly(r), 比全部基金=Q.yearly(r) - Q.yearly(base), 比偏股基金指数=Q.yearly(r) - Q.yearly(ix.funds), 比沪深300=Q.yearly(r) - Q.yearly(ix.hs300), 比中证500=Q.yearly(r) - Q.yearly(ix.zz500), 最大回撤=Q.drawdown(r), 盈利月份=(r > 0).mean(), 每月换手=turn.mean() if turn is not None else np.nan)
        if pk is not None:
            for q in (.1, .2, .3, .5): d[f"前{q:.0%}"] = W.hits(pk, pct[3].loc[test], q).mean()
        rows.append(d)
    line("V0 全部基金等权", base); line("偏股基金指数", ix.funds); line("沪深300含分红", ix.hs300); line("中证500含分红", ix.zz500); net = {}; extra = []
    for n, p in P.items():
        r, t = Q.run(p, R); net[n] = r; line(n, r, t, p); r20, _ = Q.run(P20[n], R); gross, _ = Q.run(p, R, 0, 0); hi, _ = Q.run(p, R, .0015, .0085); h = W.hits(p, pct[3].loc[test], .5); place[n] = h; lo, up = Q.interval(h); a, b = Q.interval(r - base)
        extra.append(dict(method=n, 前50命中=h.mean(), 命中下限=lo, 命中上限=up, 月超额=(r - base).mean(), 超额下限=a, 超额上限=b, 前20只年化=Q.yearly(r20), 不扣费年化=Q.yearly(gross), 费用1pct年化=Q.yearly(hi)))
    rnd = [Q.run(W.top(pd.DataFrame(g.random(ok.loc[test].shape), index=test, columns=ok.columns).where(ok.loc[test]), K), R)[0] for _ in range(20)]; print("random 100, net a year:", round(np.mean([Q.yearly(r) for r in rnd]), 4))
    pd.DataFrame(rows).to_csv(OUT / "main.csv", index=False); pd.DataFrame(extra).to_csv(OUT / "range.csv", index=False)
    H = pd.DataFrame(place); H.groupby(H.index.year).mean().to_csv(OUT / "hits_by_year.csv"); N = pd.DataFrame(net); N.sub(base, axis=0).groupby(N.index.year).sum().to_csv(OUT / "excess_by_year.csv")
    m3 = np.expm1(np.log1p(I.hs300).rolling(3).sum().shift(-3)).reindex(test); reg = pd.cut(m3, [-1, -.1, .1, 9], labels=["熊市", "震荡", "牛市"]); H.groupby(reg, observed=True).mean().assign(月数=reg.value_counts()).to_csv(OUT / "hits_by_market.csv")
    hz = [dict(method=n, 周期=h, **{f"前{q:.0%}": W.hits(p, pct[h].loc[test], q).mean() for q in (.1, .2, .3, .5)}) for h in (1, 3, 6) for n, p in picks(ok, X, h).items()]; pd.DataFrame(hz).to_csv(OUT / "horizons.csv", index=False)
    rev = []
    for k in ("r1", "r3", "r6"):
        dec = np.ceil(x[k].where(ok).rank(axis=1, pct=True).loc[test] * 10)
        for h in (1, 3): e = fwd[h].where(ok).sub(fwd[h].where(ok).mean(axis=1), axis=0).loc[test]; rev += [dict(排序=k, 之后月数=h, 组=d, 相对平均=e.where(dec == d).mean(axis=1).mean(), 前50=(pct[h].loc[test].where(dec == d) > .5).sum(axis=1).div(pct[h].loc[test].where(dec == d).notna().sum(axis=1)).mean()) for d in range(1, 11)]
    pd.DataFrame(rev).to_csv(OUT / "reversal.csv", index=False)
    base4 = place["V4 多因子评分"]; print("eligible funds a month", ok.loc[test].sum(axis=1).agg(["min", "median", "max"]).to_dict(), "closed among them", len(set(closed) & set(ok.columns[ok.loc[test].any()])))
    print({n: tuple(round(v, 3) for v in ((H[n] - base4).mean(), *Q.interval(H[n] - base4))) for n in M.MODELS})
    pd.options.display.width = 250; pd.options.display.max_columns = 30; pd.options.display.unicode.east_asian_width = True
    for n in ("main", "range", "hits_by_year", "excess_by_year", "hits_by_market", "reversal"): print("\n##", n); print(pd.read_csv(OUT / f"{n}.csv").round(3).to_string(index=False))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); {"tune": tune, "report": report}.get(sys.argv[1], lambda: [score(int(h)) for h in sys.argv[2:]])()
