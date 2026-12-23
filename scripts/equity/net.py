"""One throttle, retry limit and raw archive for every HTTP call made through requests, whichever library makes it. Import before akshare.

At least MIN_GAP seconds between two requests to one site, at most MAX_RETRIES after a network error. A refusal or throttling raises Refused, which nothing here retries.
"""
import datetime as dt, hashlib, json, pathlib, re, shutil, time
from urllib.parse import urlsplit
import requests

ROOT = pathlib.Path(__file__).resolve().parents[2]; RAW = ROOT / "data/equity/raw"; RAW.mkdir(parents=True, exist_ok=True)
MIN_GAP, MAX_RETRIES, VOLATILE = 2.5, 2, {"rt", "_"}; last = {}; log = []; recent = []
EASTMONEY = ("eastmoney.com", "dfcfw.com")      # one company, one queue: 4 seconds apart; a refusal, dropped connection or check page stops everything at once
TIMEOUTS = RAW.parent / "timeouts.json"; PAUSE, MAX_TIMEOUTS = 600, 5      # Eastmoney read timeouts: wait 10 minutes and ask once more; stop after two in a row, or five in one day (counted across restarts)


class Refused(BaseException):
    """Not an Exception on purpose: 'except Exception' around one table must not hide it."""


def site(url):
    if urlsplit(url).hostname.endswith(EASTMONEY): return "eastmoney.com"
    return ".".join(urlsplit(url).hostname.split(".")[-2:]) if not urlsplit(url).hostname.endswith("com.cn") else ".".join(urlsplit(url).hostname.split(".")[-3:])


def timeouts_today():
    seen = json.loads(TIMEOUTS.read_text()) if TIMEOUTS.exists() else []
    return seen, sum(x["at"][:10] == dt.date.today().isoformat() for x in seen)


def timed_out(url, again):
    """Note one Eastmoney read timeout, then either pause or stop everything."""
    seen, _ = timeouts_today(); seen.append(dict(at=dt.datetime.now().isoformat(timespec="seconds"), url=url)); TIMEOUTS.write_text(json.dumps(seen, indent=0)); n = timeouts_today()[1]
    if again: raise Refused(f"two read timeouts in a row {url[:140]}")
    if n >= MAX_TIMEOUTS: raise Refused(f"{n} read timeouts today {url[:140]}")
    print(dt.datetime.now().strftime("%H:%M:%S"), f"read timeout, {n} today; waiting {PAUSE // 60} minutes, then one more try:", url[:140], flush=True); time.sleep(PAUSE)


_send = requests.sessions.Session.request
def request(self, method, url, **kw):
    params = kw.get("params"); clean = {k: v for k, v in params.items() if k not in VOLATILE} if isinstance(params, dict) else params
    key = json.dumps([method.upper(), re.sub(r"([?&])(rt|_)=[^&]*", r"\1", url), clean, kw.get("data"), kw.get("json")], sort_keys=True, default=str)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", url.split("://")[1])[:60] + "_" + hashlib.sha1(key.encode()).hexdigest()[:12]; body, meta = RAW / f"{stem}.body", RAW / f"{stem}.json"
    recent.append(stem)
    if "push2" in url: raise Refused("Eastmoney's quote servers are off limits")
    if meta.exists():
        m = json.loads(meta.read_text()); r = requests.Response(); r.status_code, r._content, r.url, r.encoding = m["status"], body.read_bytes(), m["final_url"], m["encoding"]
        r.headers.update(m["headers"]); return r
    if kw.get("timeout") is None: kw["timeout"] = 30
    if shutil.disk_usage(ROOT).free < 2e9: raise Refused("less than 2 GB of disk left")
    h = site(url); em = h == "eastmoney.com"
    if em and timeouts_today()[1] >= MAX_TIMEOUTS: raise Refused(f"already {MAX_TIMEOUTS} read timeouts today")
    for attempt in range(MAX_RETRIES + 1):
        time.sleep(max(0, (4.0 if em else MIN_GAP) - (time.monotonic() - last.get(h, -1e9)))); last[h] = time.monotonic()
        try: r = _send(self, method, url, **kw); break
        except requests.RequestException as e:
            if em and (isinstance(e, requests.ReadTimeout) or "Read timed out" in str(e)): timed_out(url, attempt > 0); continue
            if em: raise Refused(f"{type(e).__name__} {url[:140]} | cause: {str(e)[-160:]}") from e
            if attempt == MAX_RETRIES: raise
        finally: last[h] = time.monotonic()
    log.append((h, r.status_code))
    if r.status_code in (401, 403, 418, 429, 503, 514): raise Refused(f"{r.status_code} {h} {url[:120]}")
    if em and (r.status_code >= 500 or len(r.history) and "captcha" in r.url.lower() or b"captcha" in r.content[:3000].lower() or "访问过于频繁".encode() in r.content[:5000]): raise Refused(f"{r.status_code} or a check page {url[:140]}")
    if r.status_code == 200:
        body.write_bytes(r.content)
        meta.write_text(json.dumps(dict(url=url, params=str(clean), status=200, final_url=r.url, encoding=r.encoding, headers={"Content-Type": r.headers.get("Content-Type", "")}, fetched_at=dt.datetime.now(dt.timezone.utc).isoformat()), ensure_ascii=False))
    return r


requests.sessions.Session.request = request


def forget():
    """Move the answers used since recent was cleared out of the archive, so that the next call asks the site again. Nothing is deleted."""
    old = RAW.parent / "raw_empty"; old.mkdir(exist_ok=True)
    for stem in recent:
        for ext in ("body", "json"):
            if (f := RAW / f"{stem}.{ext}").exists(): f.rename(old / f"{stem}.{int(time.time())}.{ext}")
