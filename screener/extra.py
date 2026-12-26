"""Size, asset mix and managers: pages to tables, tables to what was known at each month end.
Run: python -m screener.extra build | python -m screener.extra 0|1|2 (a third of the models each)"""
import gzip, re, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from . import compare as C, daily as Y, features as F, grid as G, sources as S, walk as W

OUT = S.HOME / "round4_extra"; ROW, CELL, TAG = re.compile(r"<tr.*?</tr>", re.S), re.compile(r"<t[dh].*?</t[dh]>", re.S), re.compile(r"<[^>]+>")


def rows(kind, c, mark):
    b = gzip.decompress((S.HOME / "raw" / kind / f"{c}.gz").read_bytes()); s = b.decode("utf8", "replace"); i = s.find(mark)
    if i < 0: return None
    return [CELL.findall(r) for r in ROW.findall(s[s.rfind("<tr", 0, i):s.find("</table>", i)])][1:]


def number(x): x = TAG.sub("", x).replace("%", "").replace(",", "").strip(); return float(x) if re.fullmatch(r"-?\d+(\.\d+)?", x) else np.nan


def one(c):
    """Quarter reports (date, stock, bond and cash percent, net assets of the whole fund in 100 million yuan) and the list of manager teams (first day, last day, ids)."""
    m, g = rows("mix", c, "tzxq"), rows("managers", c, "<th>截止期</th>"); word = lambda x: TAG.sub("", x).strip()
    q = [(c, word(r[0]), *map(number, r[1:5])) for r in m or [] if len(r) >= 5 and re.fullmatch(r"\d{4}-\d\d-\d\d", word(r[0]))]
    t = [(c, word(r[0]), None if word(r[1]) == "至今" else word(r[1]), " ".join(re.findall(r"manager/(\w+)\.html", r[2])), word(r[2])) for r in g or [] if len(r) >= 3 and re.fullmatch(r"\d{4}-\d\d-\d\d", word(r[0]))]
    return q, t, m is None, g is None


def build():
    codes = sorted(p.stem for p in (S.HOME / "raw/mix").glob("*.gz"))
    with ProcessPoolExecutor(4) as p: X = list(p.map(one, codes, chunksize=50))
    q = pd.DataFrame([r for x in X for r in x[0]], columns=["code", "date", "stock", "bond", "cash", "size"]); t = pd.DataFrame([r for x in X for r in x[1]], columns=["code", "start", "end", "ids", "names"])
    q["date"] = pd.to_datetime(q.date); t["start"], t["end"] = pd.to_datetime(t.start), pd.to_datetime(t.end); q = q.drop_duplicates(["code", "date"]).sort_values(["code", "date"]); t = t.sort_values(["code", "start"]); q.to_parquet(S.HOME / "mix.parquet"); t.to_parquet(S.HOME / "managers.parquet")
    print("funds", len(codes), "no asset table", [c for c, x in zip(codes, X) if x[2]], "no manager table", [c for c, x in zip(codes, X) if x[3]], "reports", len(q), "teams", len(t))


def month_no(d): d = pd.DatetimeIndex(d); return d.year * 12 + d.month


def size_look(q, R):
    """Quarter reports come out within 15 working days, so a report is used from the end of the month after its date, and not for more than seven months.
    The page gives today's figures for old quarters; a later correction by the fund company would not be visible to us."""
    at, L = month_no(R.index), np.log1p(R); out = {}; q = q[q.code.isin(R.columns) & (q["size"] > 0) & q.date.dt.is_quarter_end]
    for c, z in q.groupby("code"):
        d = month_no(z.date); S_ = np.log(z["size"].values); stock = z.stock.fillna(0).values; pos = pd.Series(range(len(d)), index=d); r = L[c].values; row = {n: i for i, n in enumerate(at)}
        def grown(k): j = pos.reindex(d - 3 * k).values; ok = ~np.isnan(j); v = np.full(len(d), np.nan); v[ok] = S_[ok] - S_[j[ok].astype(int)]; return v
        def earned(k): return np.array([r[row[n] - 3 * k + 1:row[n] + 1].sum() if n in row and row[n] - 3 * k + 1 >= 0 else np.nan for n in d])
        g1, g4 = grown(1), grown(4); st = pd.Series(stock); f = dict(s_size=S_, s_grow=g1, s_flow=g1 - earned(1), s_flow4=g4 - earned(4), s_stock=stock, s_cash=z.cash.values, s_bond=z.bond.fillna(0).values, s_stockmove=st.diff().values, s_stocksd=st.rolling(8, min_periods=4).std().values)
        j = np.searchsorted(d + 1, at, side="right") - 1; fresh = (j >= 0) & (at - d[np.maximum(j, 0)] <= 7)
        for k, v in f.items(): out.setdefault(k, {})[c] = np.where(fresh, v[np.maximum(j, 0)], np.nan)
    return {k: pd.DataFrame(v, index=R.index).reindex(columns=R.columns) for k, v in out.items()}


def spells(t):
    """One row per person and fund: neighbouring teams that share a person are one stay."""
    e = t.assign(id=t.ids.str.split()).explode("id").sort_values(["code", "id", "start"]); last = e.groupby(["code", "id"]).end.shift(); new = ~((e.start - last).dt.days <= 7); e["stay"] = new.cumsum()
    return e.groupby("stay").agg(code=("code", "first"), id=("id", "first"), start=("start", "min"), end=("end", lambda x: pd.NaT if x.isna().any() else x.max())).reset_index(drop=True)


def manager_look(t, R, own, size=None):
    """Who runs the fund at each month end, for how long, and how the same people did in every fund of ours that they ran. own: monthly return left after beta times the market."""
    t = t[t.code.isin(R.columns)]; months = R.index.values.astype("datetime64[D]"); n, col = len(months), {c: i for i, c in enumerate(R.columns)}; P = spells(t); a = np.searchsorted(months, P.start.values.astype("datetime64[D]")); b = np.where(P.end.isna(), n, np.searchsorted(months, P.end.fillna(pd.Timestamp("2100-01-01")).values.astype("datetime64[D]"), side="right"))          # in charge at month ends a..b-1
    ids = {i: k for k, i in enumerate(P.id.unique())}; who, f = P.id.map(ids).values, P.code.map(col).values; E = own.values; total, count, load, aum = (np.zeros((len(ids), n)) for _ in range(4)); Z = np.exp(size.values) if size is not None else np.zeros(R.shape)
    for k in range(len(P)):
        i, c, u, v = who[k], f[k], a[k], b[k]
        if u >= v: continue
        load[i, u:v] += 1; aum[i, u:v] += np.nan_to_num(Z[u:v, c]); x = E[u + 1:v, c]; good = ~np.isnan(x); total[i, u + 1:v] += np.where(good, x, 0); count[i, u + 1:v] += good          # a person's first month is partly someone else's
    seen = count > 0; month = np.where(seen, total / np.maximum(count, 1), 0).cumsum(axis=1); k_ = seen.cumsum(axis=1); skill = month / (k_ + 24); first = np.where(load.any(axis=1), (load > 0).argmax(axis=1), n)          # pulled towards 0 when the record is short
    names = ("m_tenure", "m_people", "m_career", "m_load", "m_aum", "m_skill", "m_record", "m_since", "m_changes", "m_left"); out = {k: np.full(R.shape, np.nan) for k in names}; cum, num = np.nan_to_num(E).cumsum(axis=0), (~np.isnan(E)).cumsum(axis=0)
    by = {c: np.flatnonzero(f == c) for c in np.unique(f)}; start_no = np.searchsorted(months, t.start.values.astype("datetime64[D]")); tc = t.code.map(col).values; born = P.start.values.astype("datetime64[D]")
    for c, rows_ in by.items():
        began = np.sort(start_no[tc == c]); change = np.zeros(n); np.add.at(change, began[1:][began[1:] < n], 1); ch = change.cumsum(); left = np.zeros(n); lv = b[rows_][(b[rows_] < n)]; np.add.at(left, lv, 1); lf = left.cumsum(); latest = np.full(n, began[0] if len(began) else 0)
        for s in began: latest[min(s, n):] = s
        for m in range(began[0] if len(began) else n, n):
            r = rows_[(a[rows_] <= m) & (m < b[rows_])]
            if not len(r): continue
            lead = r[np.argmin(born[r])]; w = who[r]; u = max(a[lead], m - 36); got = num[m, c] - num[u, c]
            out["m_tenure"][m, c] = (months[m] - born[lead]).astype(int) / 30.4; out["m_people"][m, c] = len(r); out["m_career"][m, c] = (m - first[w]).max(); out["m_load"][m, c] = load[w, m].mean(); out["m_aum"][m, c] = aum[w, m].mean(); out["m_skill"][m, c] = skill[w, m].mean(); out["m_record"][m, c] = (cum[m, c] - cum[u, c]) / (got + 12)
            out["m_since"][m, c] = m - latest[m]; out["m_changes"][m, c] = ch[m] - (ch[m - 36] if m >= 36 else 0); out["m_left"][m, c] = lf[m] - (lf[m - 6] if m >= 6 else 0)
    return {k: pd.DataFrame(v, index=R.index, columns=R.columns) for k, v in out.items()}


def inputs():
    R, I, f, closed, x, ok = C.load(); q, t = pd.read_parquet(S.HOME / "mix.parquet"), pd.read_parquet(S.HOME / "managers.parquet"); m = I["funds"].reindex(R.index); own = R.sub(x["beta"].shift(1).clip(0, 2).mul(m, axis=0)).where(ok.shift(1, fill_value=False)); s = size_look(q, R); return R, I, f, closed, x, ok, s, manager_look(t, R, own, s["s_size"])


def goals(R, I, x, ok, closed):
    P = lambda y: F.percentile(y, ok); mm = np.log1p(I["funds"].reindex(R.index)); own = lambda h: F.forward(R, h, closed).sub(x["beta"].clip(0, 2).mul(np.expm1(mm.rolling(h).sum().shift(-h)), axis=0)); fall = lambda p: pd.read_parquet(p).reindex(columns=ok.columns)
    return [("风险", P(fall(Y.OUT / "outcome_fall.parquet")), 12), ("收益12", P(F.forward(R, 12, closed)), 12), ("收益3", P(F.forward(R, 3, closed)), 3), ("扣市场收益", P(own(12)), 12), ("回撤3", P(fall(S.HOME / "round3_blend/outcome_fall3.parquet")), 3)]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "build": build(); sys.exit()
    R, I, f, closed, x, ok, s, g = inputs(); D, m, wrong = Y.load(); months = list(R.index); base = {**x, **{k: v.reindex(columns=ok.columns) for k, v in Y.look(D, m, months, wrong).items()}}
    if sys.argv[1] == "0": pd.to_pickle((s, g), OUT / "features.pkl")
    J = [(tag, more, *y) for tag, more in (("加规模", s), ("加经理", g), ("加规模和经理", {**s, **g})) for y in goals(R, I, x, ok, closed)]; X = {}
    for tag, more, name, y, h in J[int(sys.argv[1])::3]:
        if tag not in X: X[tag] = F.stack({**base, **more}, I, ok)
        t0 = time.time(); W.walk(G.Regress, X[tag], y, months, G.FIRST, C.SEAL, h).to_parquet(OUT / f"{tag} {name}.parquet"); print(tag, name, X[tag].shape[1], "inputs", round(time.time() - t0), "s", flush=True)
