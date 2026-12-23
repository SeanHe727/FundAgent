"""The official fund disclosure site, for the approved trial on one fund: at most 20 requests in all, 6 seconds apart, one at a time.
A request is counted before it is sent; redirects are not followed. A connect timeout may be tried again after 60 seconds, three in a row stop the trial. Any other refusal, dropped connection, block or check page ends the use of this site for good.
Answers are archived in data/equity/trial/eid and never asked twice.
"""
import datetime as dt, hashlib, json, re, time
import trial as t
from net import requests
HOME = t.HOME / "eid"; HOME.mkdir(exist_ok=True); BOOK = HOME / "requests.json"; BASE, BUDGET, GAP = "http://eid.csrc.gov.cn", 20, 6; UA = {"User-Agent": "Mozilla/5.0"}
BLOCK = [w.encode() for w in ("访问被阻断", "安全威胁", "验证码", "captcha", 'data-spm="a3c0e"', "访问过于频繁")]
class Stopped(BaseException): pass
book = lambda: json.loads(BOOK.read_text()) if BOOK.exists() else []
def put(b): BOOK.write_text(json.dumps(b, ensure_ascii=False, indent=0))


def ask(method, path, params=None, data=None):
    key = hashlib.sha1(json.dumps([method, path, params, data], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]; f = HOME / (re.sub(r"\W+", "_", path.strip("/"))[-50:] + "_" + key)
    if f.exists(): return f.read_bytes()
    while True:
        b = book()
        if any(x.get("end") for x in b): raise Stopped("this site was given up: " + next(x["end"] for x in b if x.get("end")))
        if len(b) >= BUDGET: raise Stopped("all 20 requests used")
        if len(b) > 2 and all(x.get("late") for x in b[-3:]): raise Stopped("three connect timeouts in a row")
        if b: time.sleep(max(0, (60 if b[-1].get("late") else GAP) - (time.time() - b[-1]["t"])))
        x = dict(at=dt.datetime.now().isoformat(timespec="seconds"), t=time.time(), ask=f"{method} {path}", params=str(params or data)[:300]); b.append(x); put(b)
        try: r = t.send(requests.Session(), method, BASE + path, params=params, data=data, headers=UA, timeout=(10, 60), allow_redirects=False)
        except requests.ConnectTimeout: x.update(late=True, t=time.time()); put(b); print("connect timeout", flush=True); continue
        except requests.RequestException as e: x.update(end=f"{type(e).__name__} {str(e)[-120:]}"); put(b); raise Stopped(x["end"])
        x.update(status=r.status_code, size=len(r.content), type=r.headers.get("Content-Type"), t=time.time())
        if r.status_code >= 400 and r.status_code != 404 or not r.content.startswith(b"%PDF") and any(w in r.content for w in BLOCK): x["end"] = f"refused or check page, status {r.status_code}"; (HOME / "last_refusal.html").write_bytes(r.content)
        put(b)
        if x.get("end"): raise Stopped(x["end"])
        if r.status_code != 200: print("status", r.status_code, r.headers.get("Location"), flush=True); return b""
        f.write_bytes(r.content); return r.content


def reports(kind="", year="", start=0, n=100, code="001717", path="/fund/disclose/advanced_search_report.do"):
    q = dict(sEcho=1, iColumns=6, sColumns=",,,,,", iDisplayStart=start, iDisplayLength=n, fundType="", reportType=kind, reportYear=year, fundCompanyShortName="", fundCode=code, fundShortName="", startUploadDate="", endUploadDate="")
    return json.loads(ask("GET", path, params={"aoData": json.dumps([dict(name=k, value=v) for k, v in q.items()], separators=(",", ":"))}))
