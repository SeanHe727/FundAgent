"""Where each fund stands among the funds most like it and among all active equity funds. Saved files only, no network.

    python scripts/equity/compare_peers.py 162208 [--day 2026-12-21]

Reads data/equity/peers (universe.csv, nav/) and the newest fund list with managers; writes data/equity/peers/result/<code>.json.
The list of funds holds only funds that had a rating, so most funds younger than three years are missing. Managers are those of the
day the list was taken, so for an earlier --day the funds of the same manager may not be recognised; near copies are left out in any case.
"""
import argparse, json, re, sys
import pandas as pd
from select10 import ASOF, rows
import steady as S
sys.path.insert(0, str(S.ROOT))
from investment_agent.peers import standing, table, total_return

HOME = S.ROOT / "data/equity/peers"
FIRST = "2020-06-01"      # five years back from the first day to be compared, and one more for choosing peers


def growth(path):
    """Total-return series of one saved file, from FIRST on; None when nothing usable is in it."""
    d = pd.DataFrame(rows(path.read_bytes()))
    if d.empty: return None
    d.index = d.fbrq.str[:10]
    d = d[~d.index.duplicated()].sort_index()[["jjjz", "ljjz"]].apply(pd.to_numeric, errors="coerce").dropna()
    d = d[(d.index >= FIRST) & (d.jjjz > 0)]
    return total_return(d.jjjz, d.ljjz) if len(d) > 1 else None


def load():
    """W for every downloaded fund. Kept in a cache until a file is added or changed."""
    files = sorted((HOME / "nav").glob("*.json")); cache = HOME / "table.pkl"
    if cache.exists() and cache.stat().st_mtime > max(f.stat().st_mtime for f in files):
        W = pd.read_pickle(cache)
        if W.attrs.get("files") == len(files): return W
    W = table({f.stem: g for f in files if (g := growth(f)) is not None}); W.attrs["files"] = len(files)
    W.to_pickle(cache); return W


def people(text):
    """Names in a manager field such as 胡剑、李昭函(休产假)."""
    return {n.strip() for n in re.sub(r"[(（].*?[)）]", "", str(text or "")).split("、") if n.strip()}


def windows(code, last):
    back = lambda n: str((pd.Timestamp(last) - pd.DateOffset(years=n) + pd.Timedelta(days=1)).date())
    out = {f"近{n}年": back(n) for n in (1, 3, 5)}
    f = S.HOME / "packets_v2" / code / "3_业绩和风险.json"; terms = json.loads(f.read_text())["现任经理任期内"] if f.exists() else []
    for t in terms if isinstance(terms, list) else []: out[f"{t['经理']}任期内"] = t["上任日期"]
    return out


def look(code, day, W, names, managers, universe):
    own = W[code].dropna(); last = min(day, own.index[-1])
    team = managers.get(code, set()); same = [c for c, m in managers.items() if m & team and c != code]
    start = windows(code, last); x = standing(W, code, last, start, same, universe)
    x["最像的基金"] = [{"代码": c, "名称": names.get(c), "相似度": v} for c, v in x["最像的基金"]]
    x["挑选"] = {k: [f"{c} {names.get(c)}" for c in v] if isinstance(v, list) else v for k, v in x["挑选"].items()}
    return {"代码": code, "名称": names.get(code), "截止日": last, "经理": sorted(team), "各段起点": start, **x}


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("codes", nargs="+"); p.add_argument("--day", default=ASOF); a = p.parse_args()
    U = pd.read_csv(HOME / "universe.csv", dtype=str); L = pd.read_csv(sorted((S.ROOT / "data/equity/lists").glob("*/names.csv"))[-1], dtype=str)
    managers = {c: m for c, x in zip(L.代码, L.经理_新浪.fillna("")) if (m := people(x))}
    W = load(); print("funds", W.shape[1], "of", len(U), "days", W.index[0], W.index[-1]); (HOME / "result").mkdir(exist_ok=True)
    for c in a.codes:
        if c not in W: print(c, "no values on file"); continue
        x = look(c, a.day, W, dict(zip(U.代码, U.名称)), managers, set(U.代码)); (HOME / "result" / f"{c}.json").write_text(json.dumps(x, ensure_ascii=False, indent=1)); print(json.dumps(x, ensure_ascii=False, indent=1))
