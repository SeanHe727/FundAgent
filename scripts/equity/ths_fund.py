"""Tonghuashun (10jqka.com.cn), trial for report texts of one fund: at most 15 requests, 6 seconds apart, same strict stopping rules and guard as eid.py. No sign-in, no scrambled page parameters."""
import urllib.parse
import eid
from eid import Stopped, book
from sina_fund import text, plain
eid.HOME = eid.t.HOME / "ths"; eid.HOME.mkdir(exist_ok=True); eid.BOOK = eid.HOME / "requests.json"; eid.BASE, eid.BUDGET, eid.GAP = "", 15, 6
eid.BLOCK = [w.encode(c) for w in ("访问被阻断", "拒绝访问", "访问过于频繁", "Nginx forbidden", "请输入验证码", "滑块") for c in ("utf-8", "gbk")]


def get(url, **params):
    if not urllib.parse.urlsplit(url).hostname.endswith(("10jqka.com.cn", ".thsi.cn")): raise ValueError("another site: " + url)
    return eid.ask("GET", url, params=params or None)
