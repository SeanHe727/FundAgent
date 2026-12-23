"""Route every AKShare HTTP call through one throttle, a retry limit and a raw-response archive.

Import before calling any ak.* function. Each unique request is stored once in data/raw as
<name>.body plus <name>.json (url, params, status, fetched_at) and is reused on later runs.
"""
import datetime as dt, hashlib, json, pathlib, re, time
import requests
import akshare as ak
from akshare.utils import http

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MIN_GAP, MAX_RETRIES = 2.2, 2
VOLATILE = {"rt", "_"}          # random / clock cache-busters
_last = 0.0
_send = http.request

def _wait():
    global _last
    time.sleep(max(0, MIN_GAP - (time.monotonic() - _last)))
    _last = time.monotonic()

def request(method, url, **kw):
    params = {k: v for k, v in (kw.get("params") or {}).items() if k not in VOLATILE}
    key = json.dumps([method, url, params, kw.get("data")], sort_keys=True, default=str)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", url.split("://")[1])[:70] + "_" + hashlib.sha1(key.encode()).hexdigest()[:10]
    body, meta = RAW / f"{stem}.body", RAW / f"{stem}.json"
    if meta.exists():
        m = json.loads(meta.read_text())
        r = requests.Response()
        r.status_code, r._content, r.url, r.encoding = m["status"], body.read_bytes(), m["final_url"], m["encoding"]
        r.headers.update(m["headers"])
        return r
    kw.setdefault("timeout", 30)
    for attempt in range(MAX_RETRIES + 1):
        _wait()
        try:
            r = _send(method, url, **kw)
        except requests.RequestException:
            if attempt == MAX_RETRIES:
                raise
            continue
        if r.status_code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
            continue
        break
    if r.status_code == 200:    # failures are not cached
        body.write_bytes(r.content)
        meta.write_text(json.dumps(dict(method=method, url=url, params=params, status=r.status_code,
            final_url=r.url, encoding=r.encoding, headers={"Content-Type": r.headers.get("Content-Type", "")},
            attempts=attempt + 1, bytes=len(r.content),
            fetched_at=dt.datetime.now(dt.timezone.utc).isoformat()), ensure_ascii=False, indent=1))
    return r

http.request = request
