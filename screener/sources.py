"""Downloads for the fund screener, round 1a: monthly returns of whole fund types, old rating lists, closed funds' NAV, indices.

One request at a time per site, at least GAP seconds apart. Every answer is kept gzipped and never asked twice, so an
interrupted run carries on where it stopped. A refusal, a check page or two failures in a row stop that site at once.
Run: python -m screener.sources bulk | closed
"""
import datetime as dt, gzip, json, pathlib, re, sys, time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd, requests

ROOT = pathlib.Path(__file__).resolve().parents[1]; HOME = ROOT / "data/screener"; RAW = HOME / "raw"
GAP = {"em": 4.0, "sina": 4.0, "csi": 4.0}; last = {}
START, END = "2009-12-01", "2026-12-21"
AGENT = {"User-Agent": "Mozilla/5.0", "Referer": "http://fund.eastmoney.com/data/fundranking.html"}
BLOCK = [w.encode(c) for w in ("访问过于频繁", "拒绝访问", "访问被阻断", "请输入验证码") for c in ("utf-8", "gb18030")]


class Refused(Exception): "The site said no; nothing more is asked of it in this run."


def get(site, name, url, params=None, ok=lambda b: True):
    """Bytes of the answer, from disk when it was fetched before. An answer that fails `ok` is not stored."""
    f = RAW / f"{name}.gz"
    if f.exists(): return gzip.decompress(f.read_bytes())
    for attempt in (1, 2):
        time.sleep(max(0, GAP[site] - (time.monotonic() - last.get(site, -99))))
        try: r = requests.get(url, params=params, headers=AGENT, timeout=60)
        except requests.RequestException as e:
            last[site] = time.monotonic()
            if attempt == 2: raise Refused(f"{site}: two failures in a row, {type(e).__name__} on {name}") from e
            time.sleep(120); continue
        last[site] = time.monotonic()
        if r.status_code == 404: return b""
        if r.status_code != 200 or any(w in r.content[:5000] for w in BLOCK): raise Refused(f"{site}: status {r.status_code} on {name}")
        if not ok(r.content): raise Refused(f"{site}: unexpected answer on {name}: {r.content[:120]!r}")
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(gzip.compress(r.content)); return r.content


def index(code):
    b = get("csi", f"index/{code}", "https://www.csindex.com.cn/csindex-home/perf/index-perf", dict(indexCode=code, startDate=START.replace("-", ""), endDate=END.replace("-", "")), lambda b: b'"tradeDate"' in b)
    d = pd.DataFrame(json.loads(b)["data"]); s = pd.Series(d["close"].astype(float).values, index=pd.to_datetime(d["tradeDate"])); return s.sort_index()[lambda s: ~s.index.duplicated()]


def month_ends():
    """Last trading day of every complete month."""
    d = index("H00300").index; m = pd.Series(d, index=d.to_period("M")).groupby(level=0).max(); return [x for p, x in m.items() if p < pd.Period(END, "M")]


def monthly(kind, a, b):
    """Every current fund of a type (gp shares, hh mixed) with its return from day a to day b."""
    a, b = f"{a:%Y-%m-%d}", f"{b:%Y-%m-%d}"
    t = get("em", f"monthly/{kind}_{b}", "https://fund.eastmoney.com/data/rankhandler.aspx", dict(op="dy", dt="kf", ft=kind, rs="", gs=0, sc="qjzf", st="desc", sd=a, ed=b, qdii="", pi=1, pn=20000, dx=0, v="0.1"), lambda b: b"datas:[" in b).decode("utf-8")
    return [x.split(",") for x in json.loads("[" + re.search(r"datas:\[(.*?)\]", t, re.S)[1] + "]")]


def rating_dates(n):
    t = get("em", f"rating/{n}_dates", f"https://fund.eastmoney.com/data/fundrating_{n}.html", ok=lambda b: b"rqoptions" in b).decode("utf-8", "replace")
    return sorted(set(re.findall(r'value="(20\d\d-\d\d-\d\d)"', t[t.find("rqoptions"):][:20000])))


def rating(n, day):
    """(code, name) of every fund an agency rated on a past day; closed funds are still on it."""
    t = get("em", f"rating/{n}_{day}", f"https://fund.eastmoney.com/data/fundrating_{n}_{day}.html", ok=lambda b: b"fundinfo" in b).decode("utf-8", "replace")
    return re.findall(r'(?:"|_)(\d{6})\|([^|]+)\|', t)


def nav(code):
    """Daily unit and accumulated NAV of one fund from Sina, closed funds included."""
    b = get("sina", f"nav/{code}", "http://stock.finance.sina.com.cn/fundInfo/api/openapi.php/CaihuiFundInfoService.getNav", dict(symbol=code, datefrom="2000-01-01", dateto=END, page=1, num=7000), lambda b: b'"result"' in b)
    d = (json.loads(b).get("result", {}).get("data") or {}) if b else {}; d = (d.get("data") if isinstance(d, dict) else None) or []
    d = pd.DataFrame(d, columns=["fbrq", "jjjz", "ljjz"]); d["day"] = pd.to_datetime(d.fbrq); d["unit"] = pd.to_numeric(d.jjjz, errors="coerce"); d["acc"] = pd.to_numeric(d.ljjz, errors="coerce")
    return d.set_index("day")[["unit", "acc"]].sort_index()[lambda x: ~x.index.duplicated()]


def current_names():
    return pd.read_csv(ROOT / "data/tables/all_names.csv", dtype=str).set_index("基金代码")[["基金简称", "基金类型"]].set_axis(["name", "type"], axis=1)


def closed_list():
    """Codes named 混合 or 股票 on an old rating list that are gone from today's list of all funds."""
    seen = {}
    for n in (2, 3, 4):
        for f in sorted((RAW / "rating").glob(f"{n}_20*.gz")):
            for c, name in rating(n, f.name[2:12]): seen[c] = name
    u = pd.read_csv(ROOT / "data/universe/rating_seen.csv", dtype=str); seen.update(dict(zip(u.code, u.name if isinstance(u.name, pd.Series) else u["name"])))
    now = set(current_names().index); return {c: n for c, n in sorted(seen.items()) if c not in now and re.search("混合|股票", n) and not re.search("指数|ETF|联接", n)}


def bulk():
    for c in ("H00905", "930950", "000300"): print(c, len(index(c)), flush=True)
    m = month_ends(); m = [x for x in m if x >= pd.Timestamp("2009-12-01")]; print("months", len(m) - 1, m[0].date(), m[-1].date(), flush=True)
    days = {n: [d for d in rating_dates(n) if d < "2023-01-01"] for n in (2, 3, 4)}
    for n, ds in days.items():
        half = sorted({d[:4] + ("a" if d[5:7] <= "06" else "b"): d for d in ds}.values()); print("rating dates", n, len(ds), "kept", len(half), flush=True)
        for d in half: rating(n, d)
    print("closed funds to fetch", len(closed_list()), flush=True); (HOME / "ratings.done").write_text("ok")
    t0 = time.time()
    for i, (a, b) in enumerate(reversed(list(zip(m, m[1:])))):          # newest first
        for k in ("gp", "hh"): r = monthly(k, a, b)
        if i % 10 == 0: print(i, b.date(), "mixed funds", len(r), f"{(time.time() - t0) / 60:.0f} min", flush=True)
    print("bulk done", flush=True)


def closed():
    while not (HOME / "ratings.done").exists(): time.sleep(5)
    c = closed_list(); t0 = time.time()
    for i, x in enumerate(c):
        n = nav(x)
        if i % 50 == 0: print("closed", i, "of", len(c), x, len(n), f"{(time.time() - t0) / 60:.0f} min", flush=True)
    print("closed done", len(c), flush=True)


if __name__ == "__main__": {"bulk": bulk, "closed": closed}[sys.argv[1]]()
