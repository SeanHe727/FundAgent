"""Round 2 downloads: daily NAV, whole-fund size and asset mix, managers, subscriptions, holders, benchmarks, daily indices.

Same manners as sources.py. Funds are asked in a fixed random order, so a part of the night is already a fair sample.
Run: python -m screener.more            carries on where it stopped
"""
import random, sys, time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from . import sources as S

F10 = "http://fundf10.eastmoney.com/"
ARCHIVE = lambda kind, **k: (F10 + "FundArchivesDatas.aspx", dict(type=kind, **k))
WHAT = {  # name: site, address, a mark that every good answer carries
    "mix": ("em", lambda c: (f"{F10}zcpz_{c}.html", None), "报告期"),                   # share of stocks, bonds, cash; net assets of all share classes, each quarter
    "managers": ("em", lambda c: (f"{F10}jjjl_{c}.html", None), "基金经理变动一览"),              # every manager with first and last day; empty for some long-closed funds
    "flows": ("em", lambda c: ARCHIVE("gmbd", mode=0, code=c), "期间申购"),             # subscriptions, redemptions, shares of this class
    "holders": ("em", lambda c: ARCHIVE("cyrjg", code=c), "机构持有比例"),              # institutions, persons, staff, twice a year
    "about": ("sina", lambda c: ("http://stock.finance.sina.com.cn/fundInfo/view/FundInfo_JJGK.php", dict(symbol=c)), "基金比较基准")}
INDICES = {"H00300": "沪深300全收益", "H00905": "中证500全收益", "H00852": "中证1000全收益", "932000": "中证2000", "930950": "偏股基金", "H00918": "300成长全收益", "H00919": "300价值全收益", "H11001": "中证全债",
           **{f"0009{k}": f"中证全指行业 0009{k}" for k in range(86, 96)}}


def has(mark): return lambda b: mark.encode() in b or mark.encode("gb18030", "replace") in b


def funds():
    from . import compare as C, features as F
    R, I, f, closed, x, ok = C.load(); c = sorted(ok.columns[ok.any()]); random.Random(7).shuffle(c); return c


def site(jobs):
    """Runs jobs in order. A refusal ends the site; a dead network is waited for; five odd answers in a row end it too."""
    t0, odd, calm = time.time(), 0, 0
    for i, (label, job) in enumerate(jobs):
        while True:
            try: job(); odd = 0; break
            except S.Refused as e:
                m = str(e)
                if "unexpected answer" in m:
                    odd += 1; print("odd", label, m[-150:], flush=True)
                    if odd >= 5: print("STOPPED: five odd answers in a row", flush=True); return
                    break
                if "two failures" in m and calm < 12: calm += 1; print("no network, waiting ten minutes", flush=True); time.sleep(600); continue
                print("STOPPED:", m, flush=True); return
        if i % 200 == 0: print(f"{label}: {i} of {len(jobs)}, {(time.time() - t0) / 60:.0f} min", flush=True)
    print("DONE", jobs[-1][0].split()[0], len(jobs), flush=True)


def page(kind, c):
    where, address, mark = WHAT[kind]; url, params = address(c); return S.get(where, f"{kind}/{c}", url, params, has(mark))


def main():
    c = funds(); print("funds", len(c), flush=True); do = lambda k, x: (f"{k} {x}", lambda: page(k, x))
    em = [do(k, x) for x in c for k in ("mix", "managers")] + [do("flows", x) for x in c] + [do("holders", x) for x in c]
    sina = [(f"nav {x}", lambda x=x: S.nav(x)) for x in c] + [do("about", x) for x in c]
    csi = [(f"index {k}", lambda k=k: S.index(k)) for k in INDICES]
    with ThreadPoolExecutor(3) as p: list(p.map(site, (em, sina, csi)))


if __name__ == "__main__": main()
