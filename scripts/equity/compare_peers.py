"""Where each fund stands among the funds most like it and among all active equity funds. Saved files only, no network.

    python scripts/equity/compare_peers.py 162208 [--day 2026-12-21]

Reads data/equity/peers (universe.csv, nav/) and the newest fund list with managers; writes data/equity/peers/result/<code>.json.
The list of funds holds only funds that had a rating, so most funds younger than three years are missing. Managers are those of the
day the list was taken, so for an earlier --day the funds of the same manager may not be recognised; near copies are left out in any case.
"""
import argparse, hashlib, json, re, sys
import pandas as pd
from select10 import ASOF, rows
import steady as S
sys.path.insert(0, str(S.ROOT))
from investment_agent.peers import standing, table, total_return

HOME = S.ROOT / "data/equity/peers"
LACK = "缺"
FIRST = "2010-01-01"      # early enough for the first day in office of nearly every manager; an earlier one stops the program


def version():
    """Changes whenever the comparison is worked out in another way, so that an old result is not taken for a new one."""
    return hashlib.sha1(b"".join((S.ROOT / f).read_bytes() for f in ("investment_agent/peers.py", "scripts/equity/compare_peers.py"))).hexdigest()[:12]


def growth(path, day):
    """Total-return series of one saved file, from FIRST to day; None when nothing usable is in it. Later values are dropped first,
    because even the reading of old share splits would otherwise depend on them."""
    d = pd.DataFrame(rows(path.read_bytes()))
    if d.empty: return None
    d.index = d.fbrq.str[:10]
    d = d[~d.index.duplicated()].sort_index()[["jjjz", "ljjz"]].apply(pd.to_numeric, errors="coerce").dropna()
    d = d[(d.index >= FIRST) & (d.index <= day) & (d.jjjz > 0)]
    return total_return(d.jjjz, d.ljjz) if len(d) > 1 else None


def load(day):
    """W for every downloaded fund, up to day. Kept in a cache until a file or the way of reading it changes."""
    files = sorted((HOME / "nav").glob("*.json")); cache = HOME / "table.pkl"
    made = [len(files), version(), day]
    if cache.exists() and cache.stat().st_mtime > max(f.stat().st_mtime for f in files):
        W = pd.read_pickle(cache)
        if W.attrs.get("made") == made: return W
    W = table({f.stem: g for f in files if (g := growth(f, day)) is not None}); W.attrs["made"] = made; W.attrs["unusable"] = sorted({f.stem for f in files} - set(W.columns))
    W.to_pickle(cache); return W


def people(text):
    """Names in a manager field such as 胡剑、李昭函(休产假)."""
    return {n.strip() for n in re.sub(r"[(（].*?[)）]", "", str(text or "")).split("、") if n.strip()}


def bare(name):
    """A fund's name without its share class: 某某混合A/B -> 某某混合."""
    return re.sub(r"[A-Z](/[A-Z])*$", "", str(name).strip())


def one_class(U, codes):
    """One share class for each fund: the one asked for, else A (or A/B, or no letter), else the first."""
    rest = U.名称.str.strip().map(lambda n: n[len(bare(n)):][:1]); order = pd.Series([0 if c in codes else 1 if r in ("", "A") else 2 for c, r in zip(U.代码, rest)], U.index).sort_values(kind="stable").index
    twice = U.名称.map(bare)[order].duplicated()
    return U[U.代码.isin(codes) | ~twice.reindex(U.index)]


def for_packet(code, last):
    """What the analyst gets from a saved result, or None if there is none for this day and this version of the program. The most alike funds are compared over the last
    year and the present manager's time, the whole pool over every window."""
    f = HOME / "result" / f"{code}.json"; x = json.loads(f.read_text()) if f.exists() else {}
    if x.get("截止日") != last or x.get("程序版本") != version(): return None
    place = lambda t: t and {**({"相似度": "{} 到 {}".format(*t["相似度"])} if "相似度" in t else {}), "共几只": t["共几只"], "中途消失": t["其中中途消失"], **{k: {**v, "名次": f"{v['名次']}/{t['共几只']}"} for k, v in t.items() if isinstance(v, dict)}}
    near = x["最像的基金"]
    return {"怎么挑的": "最像的基金：去掉大盘共同涨跌以后，每天涨跌最接近的主动股票基金，不看赚了多少；近1年按最近一年挑，任期内按整个任期挑，所以两份名单不同；" + ("去掉了同一经理的其他基金" if isinstance(x["经理"], list) else "没有经理姓名，同一经理的其他基金可能还在里面"),
            "怎么看": "名次 1 表示收益最高、回撤最小、波动最小；同类名单会随算法小变，名次看大致位置；全部主动股票基金里包括中途消失的，最像的基金只有现在还在的；名单只有有评级的基金，成立不到三年的多数不在",
            "近1年够像的基金数": x["挑选"].get("够像的基金"), "近1年最像的十只": [f"{p['代码']} {p['名称']}" for p in near[:10]], **({"提醒": x["挑选"]["提醒"]} if "提醒" in x["挑选"] else {}),
            "和最像的基金比": {k: place(v) or "没有够像的基金，不能比" for k, v in x["和最像的基金比"].items() if k == "近1年" or "任期内" in k}, "和全部主动股票基金比": {k: place(v) for k, v in x["和全部主动股票基金比"].items() if v}}


def windows(code, last):
    back = lambda n: str((pd.Timestamp(last) - pd.DateOffset(years=n) + pd.Timedelta(days=1)).date())
    out = {f"近{n}年": back(n) for n in (1, 3, 5)}
    f = S.HOME / "packets_v2" / code / "3_业绩和风险.json"; terms = json.loads(f.read_text())["现任经理任期内"] if f.exists() else []      # the last packets made before peers were known; block 3 has not changed since
    for t in terms if isinstance(terms, list) else []: out["现任经理（姓名缺）任期内" if t["经理"] in (None, LACK) else f"{t['经理']}任期内"] = t["上任日期"]
    return out


def look(code, day, W, names, managers, sure):
    own = W[code].dropna(); last = min(day, own.index[-1])
    team = managers.get(code, set()); same = [c for c, m in managers.items() if m & team and c != code]; house = [c for c, n in names.items() if n[:2] == names.get(code, "")[:2] and c != code]
    start = windows(code, last); x = standing(W, code, last, start, same, sure, house)
    x["最像的基金"] = [{"代码": c, "名称": names.get(c), "相似度": v} for c, v in x["最像的基金"]]
    for t in x["和最像的基金比"].values():
        if t: t["名单"] = [f"{c} {names.get(c)} {v}" for c, v in t["名单"]]
    x["挑选"] = {k: [f"{c} {names.get(c)}" for c in v] if isinstance(v, list) else v for k, v in x["挑选"].items()}
    return {"程序版本": version(), "代码": code, "名称": names.get(code), "截止日": last, "经理": sorted(team) or "缺，没有按经理去掉基金", "各段起点": start, "说明": "“最像的基金”是最近一年的名单；更长的时段按整段时间的涨跌另外挑选", **x}


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("codes", nargs="+"); p.add_argument("--day", default=ASOF); a = p.parse_args()
    U = pd.read_csv(HOME / "universe.csv", dtype=str); L = pd.read_csv(sorted((S.ROOT / "data/equity/lists").glob("*/names.csv"))[-1], dtype=str)
    managers = {c: m for c, x in zip(L.代码, L.经理_新浪.fillna("")) if (m := people(x))}
    U = one_class(U, a.codes)
    sure = set(U.代码[U.类型.fillna("").str.contains("偏股|股票型")])
    W = load(a.day); print("not usable:", *W.attrs["unusable"]); W = W[[c for c in W if c in set(U.代码)]]; print("funds", W.shape[1], "of", len(U), "days", W.index[0], W.index[-1]); (HOME / "result").mkdir(exist_ok=True)
    for c in a.codes:
        if c not in W: print(c, "no values on file"); continue
        x = look(c, a.day, W, dict(zip(U.代码, U.名称)), managers, sure); (HOME / "result" / f"{c}.json").write_text(json.dumps(x, ensure_ascii=False, indent=1)); print(json.dumps(x, ensure_ascii=False, indent=1))
