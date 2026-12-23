"""Guard for the one-fund trial. Import instead of net: no Eastmoney at all, a fixed gap and request budget per part, and a site that refuses, drops the connection or times out is left alone for good.
Counts live in data/equity/trial/requests.json, so they hold across scripts and restarts. Answers are archived by net and never asked twice.
"""
import datetime as dt, json, time
import net
from net import ROOT, requests
HOME = ROOT / "data/equity/trial"; HOME.mkdir(exist_ok=True); BOOK = HOME / "requests.json"
UA = {"User-Agent": "Mozilla/5.0"}; EID = "http://eid.csrc.gov.cn"
PARTS = {"A": dict(gap=6, budget=31), "B": dict(gap=4, budget=81)}; last = {}
send = net._send
def part(url): return "A" if "csrc.gov.cn" in url else "B"
def book(): return json.loads(BOOK.read_text()) if BOOK.exists() else []
def note(**kw): b = book(); b.append(dict(at=dt.datetime.now().isoformat(timespec="seconds"), **kw)); BOOK.write_text(json.dumps(b, ensure_ascii=False, indent=0))


def guard(self, method, url, **kw):
    site, p = net.site(url), part(url); b = book()
    if site == "eastmoney.com": raise net.Refused("Eastmoney is off limits")
    mine = [x for x in b if x["site"] == site]; since = max([i for i, x in enumerate(mine) if x.get("resume")], default=-1)      # a stop holds until a noted reason to resume
    if any(x.get("stop") for x in mine[since + 1:]): raise net.Refused(f"{site} stopped earlier")
    if sum(x["n"] for x in b if x["part"] == p) >= PARTS[p]["budget"]: raise net.Refused(f"budget of part {p} used up")
    time.sleep(max(0, PARTS[p]["gap"] - (time.monotonic() - last.get(site, -1e9))))
    try: r = send(self, method, url, **kw)
    except requests.RequestException as e: note(part=p, site=site, url=url, n=1, stop=f"{type(e).__name__}: {str(e)[-160:]}"); raise net.Refused(f"{site}: {type(e).__name__} {str(e)[-160:]}") from e
    finally: last[site] = time.monotonic()
    head = r.content[:3000].lower(); bad = r.status_code >= 400 and r.status_code != 404 or b"captcha" in head or "验证码".encode() in r.content[:3000]
    note(part=p, site=site, url=url, n=1 + len(r.history), status=r.status_code, size=len(r.content), **(dict(stop=f"status {r.status_code} or a check page") if bad else {}))
    if bad: raise net.Refused(f"{site}: status {r.status_code} or a check page")
    return r


net._send = guard
used = lambda: {p: sum(x["n"] for x in book() if x["part"] == p) for p in PARTS}
