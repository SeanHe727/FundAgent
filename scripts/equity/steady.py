"""One guarded queue per site for the approved ten-fund run. Import before anything that uses the network.

One request at a time over all sites; each site has its own gap. At most LIMIT requests in all, counted before they are sent; redirects are not followed.
Timeout: that site pauses 10 minutes and the same request is tried once more; two in a row, or five in a day, end that site. Refusal, dropped connection, check page, 4xx except 404 or any 5xx end that site at once.
An ended site stays ended across restarts. Every answer is kept under a readable name and never asked twice.
"""
import datetime as dt, json, pathlib, shutil, time
import requests
ROOT = pathlib.Path(__file__).resolve().parents[2]; HOME = ROOT / "data/equity/ten"; RAW = HOME / "raw"; RAW.mkdir(parents=True, exist_ok=True); BOOK = HOME / "requests.jsonl"
GAP, LIMIT, PAUSE, DAY = {"sina": 4, "baidu": 4, "cninfo": 4, "ths": 6}, 1800, 600, 5
HOSTS = {"sina": ("sina.com.cn", "sina.cn"), "baidu": ("baidu.com",), "cninfo": ("cninfo.com.cn",), "ths": ("10jqka.com.cn",)}
WORDS = {"ths": ("请输入验证码", "滑块", "Nginx forbidden"), "baidu": ("百度安全验证",)}; COMMON = ("访问被阻断", "拒绝访问", "访问过于频繁", "访问频率")
EARLIER = {"ths": (1, "2026-12-22")}      # a timeout in the one-fund trial, counted for that day


class Ended(Exception): "This site is not asked again."
class Later(Exception): "This site is pausing after a timeout; ask again at ready()."
class Halt(BaseException): "The whole run stops: limit reached, disk nearly full, or no network here."


book = [json.loads(l) for l in BOOK.read_text().splitlines()] if BOOK.exists() else []
def note(**kw):
    x = dict(at=dt.datetime.now().isoformat(timespec="seconds"), t=time.time(), **kw); book.append(x)
    with BOOK.open("a") as f: f.write(json.dumps(x, ensure_ascii=False) + "\n")
sent = lambda s=None: sum(x["kind"] == "sent" and s in (None, x["site"]) for x in book)
ended = lambda s: next((x["why"] for x in book if x["kind"] == "ended" and x["site"] == s), None)
mine = lambda s: [x for x in book if x["site"] == s and x["kind"] in ("ok", "timeout")]
def ready(s):
    x = [x for x in book if x["site"] == s and x["kind"] != "ended"]
    return 0 if not x else x[-1]["t"] + (PAUSE if x[-1]["kind"] == "timeout" else GAP[s])


def end(s, why): note(kind="ended", site=s, why=why); print(dt.datetime.now().strftime("%H:%M:%S"), "ENDED", s, why, flush=True); raise Ended(f"{s}: {why}")


def ask(s, name, url, params=None, method="GET", send=requests.request):
    """Bytes of the answer, b'' for 404 or a redirect. `name` is its path under raw/."""
    f = RAW / name
    if f.exists(): return f.read_bytes()
    if ended(s): raise Ended(f"{s}: {ended(s)}")
    host = requests.utils.urlparse(url).hostname
    if not any(host == h or host.endswith("." + h) for h in HOSTS[s]): raise ValueError(f"{host} is not {s}")
    if sent() >= LIMIT: raise Halt(f"all {LIMIT} requests used")
    if shutil.disk_usage(ROOT).free < 2e9: raise Halt("less than 2 GB of disk left")
    last = mine(s)[-1:]; again = bool(last) and last[0]["kind"] == "timeout"
    if again and time.time() < ready(s): raise Later(s)
    time.sleep(max(0, ready(s) - time.time())); note(kind="sent", site=s, name=name); t0 = time.time()
    try: r = send(method, url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=(15, 60), allow_redirects=False)
    except requests.RequestException as e:
        why = f"{type(e).__name__} {str(e)[-150:]}"
        if "NameResolution" in str(e) or "Network is unreachable" in str(e): raise Halt("no network on this computer: " + why)
        if not isinstance(e, requests.Timeout) and "timed out" not in str(e): end(s, "dropped: " + why)
        note(kind="timeout", site=s, name=name, why=why); today = dt.date.today().isoformat(); n = sum(x["kind"] == "timeout" and x["site"] == s and x["at"][:10] == today for x in book) + (EARLIER.get(s, (0, ""))[0] if EARLIER.get(s, (0, ""))[1] == today else 0)
        print(dt.datetime.now().strftime("%H:%M:%S"), "timeout", s, n, "today", name, flush=True)
        if again: end(s, "two timeouts in a row")
        if n >= DAY: end(s, f"{n} timeouts in one day")
        raise Later(s)
    b = r.content; note(kind="ok", site=s, name=name, status=r.status_code, size=len(b), seconds=round(time.time() - t0, 2))
    if r.status_code >= 400 and r.status_code != 404: end(s, f"status {r.status_code} on {name}")
    if not b.startswith(b"%PDF") and any(w.encode(c) in b for w in COMMON + WORDS.get(s, ()) for c in ("utf-8", "gb18030")): (HOME / f"check_{s}.html").write_bytes(b); end(s, f"check page on {name}")
    if r.status_code != 200: note(kind="other", site=s, name=name, status=r.status_code, why=str(r.headers.get("Location"))[:200]); return b""
    f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b); return b


def wait(s, *a, **kw):
    """ask(), waiting out a pause instead of raising Later."""
    while True:
        try: return ask(s, *a, **kw)
        except Later: time.sleep(max(1, ready(s) - time.time()))


def run(queues, chunk=lambda *a: None):
    """queues: site -> list of callables, each making requests to that site only through ask(). Takes whichever site is ready first; a callable that raises Later is kept, one site ending leaves the others going."""
    n = 0
    while any(queues.values()):
        s = min((s for s in queues if queues[s]), key=ready); time.sleep(max(0, ready(s) - time.time()))
        try: queues[s][0](); queues[s].pop(0)
        except Later: continue
        except Ended as e: print("left undone", s, len(queues[s]), flush=True); queues[s].clear()
        n += 1; chunk(n)
