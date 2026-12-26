"""One table of monthly returns: rows are month ends, columns are funds (one share class each), closed funds included."""
import re
import numpy as np, pandas as pd
from . import sources as S

TYPES = ("股票型", "混合型-偏股", "混合型-灵活")
FAR, SPREAD = 0.5, 6          # a month over 50 points and over 6 interquartile ranges from the median fund is a huge redemption fee or a wrong NAV, not something a holder could have aimed for
CLASS = re.compile(r"(\(后端\)|（后端）|[A-Z]{1,2}|人民币)$")


def base(name):
    """Name without its share class, so that 某某混合A and 某某混合C are one fund."""
    name = name.strip()
    while (m := CLASS.search(name)) and len(name) > 4: name = name[:m.start()]
    return re.sub(r"\((LOF|QDII|FOF)\)|\s", "", name)


def total_return(n, limit=0.15, least=0.003):
    """Daily return with dividends put back. After a split some funds' accumulated NAV moves k times the unit NAV, so k is read from the days around;
    what is left over, if above `least` of the NAV, is a dividend. A jump beyond `limit` is a split or a data error and counts as no change; their number is returned too."""
    n = n[n.unit > 0].dropna(); du, da = n.unit.diff(), n.acc.diff(); k = (da / du).where(du.abs() > .002).rolling(41, center=True, min_periods=5).median().ffill().bfill().fillna(1).clip(lower=1)
    d = ((da - k * du) / k).where(lambda x: x > least * n.unit.shift(), 0).fillna(0); r = ((n.unit + d) / n.unit.shift() - 1).iloc[1:]
    plain = (n.unit / n.unit.shift() - 1).iloc[1:]; r = r.where(r.abs() <= limit, plain); bad = r.abs() > limit; return r.where(~bad, 0), int(bad.sum())


def monthly_from_nav(n, ends):
    """Returns between month ends. The month in which a fund stops keeps what it earned until then; a gap over 15 days before a month end is missing."""
    r, bad = total_return(n); level = (1 + r).cumprod(); out = {}
    if level.empty: return pd.Series(dtype=float), bad, None
    stop = level.index[-1]
    for a, b in zip(ends, ends[1:]):
        x, y = level[:a], level[:b]
        if len(x) and a <= stop and (a - x.index[-1]).days <= 15 and ((b - y.index[-1]).days <= 15 or stop < b): out[b] = y.iloc[-1] / x.iloc[-1] - 1
    return pd.Series(out), bad, stop


def build():
    ends = S.month_ends(); names = S.current_names(); rows, info = [], {}
    for a, b in zip(ends, ends[1:]):
        for k in ("gp", "hh"):
            for x in S.monthly(k, a, b):
                if x[0] in names.index and names.type[x[0]] in TYPES:
                    info[x[0]] = (x[1], x[12])
                    if x[3] and x[6] == f"{a:%Y-%m-%d}" and x[9] == f"{b:%Y-%m-%d}": rows.append((b, x[0], float(x[3]) / 100))
    R = pd.DataFrame(rows, columns=["month", "code", "r"]).drop_duplicates(["month", "code"]).pivot(index="month", columns="code", values="r")
    f = pd.DataFrame([(c, *info[c], names.type[c]) for c in R.columns], columns=["code", "name", "start", "type"]); f["base"] = f.name.map(base); f["n"] = R.notna().sum().reindex(f.code).values
    f = f.sort_values(["base", "n", "code"], ascending=[True, False, True]).drop_duplicates("base"); f["stop"] = pd.NaT; live = set(f.base)
    gone, cols = [], {}; bad = 0
    for c, name in S.closed_list().items():
        if base(name) in live or not (S.RAW / f"nav/{c}.gz").exists(): continue
        n = S.nav(c)
        if len(n) < 60: continue
        r, k, stop = monthly_from_nav(n, ends); bad += k
        if len(r) < 6: continue
        cols[c] = r; gone.append(dict(code=c, name=name, start=str(n.index[0].date()), type="已清盘", base=base(name), n=len(r), stop=stop))
    g = pd.DataFrame(gone).sort_values(["base", "n", "code"], ascending=[True, False, True]).drop_duplicates("base") if gone else pd.DataFrame(columns=f.columns)
    R = pd.concat([R[f.code], pd.DataFrame({c: cols[c] for c in g.code}).reindex(R.index)], axis=1); f = pd.concat([f, g]).set_index("code"); R = R.sort_index()
    away = R.sub(R.median(axis=1), axis=0).abs(); far = (away > FAR) & away.gt(SPREAD * (R.quantile(.75, axis=1) - R.quantile(.25, axis=1)), axis=0); print("months set to missing as outliers:", int(far.sum().sum()), R.where(far).stack().dropna().round(2).to_dict() if far.sum().sum() < 40 else ""); R = R.where(~far); R = R.loc[:, R.notna().any()]
    return R, f.loc[R.columns], bad


def index_returns(ends):
    return pd.DataFrame({n: (s := S.index(c)).reindex(ends, method="ffill").pct_change(fill_method=None) for n, c in (("hs300", "H00300"), ("zz500", "H00905"), ("funds", "930950"))}).iloc[1:]


def save():
    R, f, bad = build(); R.to_parquet(S.HOME / "returns.parquet"); f.astype({"stop": str}).to_parquet(S.HOME / "funds.parquet"); index_returns(S.month_ends()).to_parquet(S.HOME / "index.parquet")
    print("months", len(R), "funds", R.shape[1], "closed", int((f.type == "已清盘").sum()), "NAV jumps set to zero", bad)


if __name__ == "__main__": save()
