"""Sina's fund pages, trial on one fund: at most 40 requests, 4 seconds apart, same strict stopping rules as eid.py (whose guard this reuses with its own counter and archive). Only sina.com.cn and sina.cn hosts are asked."""
import re, urllib.parse
import eid
from eid import Stopped, book
eid.HOME = eid.t.HOME / "sina"; eid.HOME.mkdir(exist_ok=True); eid.BOOK = eid.HOME / "requests.json"; eid.BASE, eid.BUDGET, eid.GAP = "", 40, 4
eid.BLOCK = [w.encode(c) for w in ("访问被阻断", "拒绝访问", "访问过于频繁") for c in ("utf-8", "gbk")]      # a login box on an ordinary page may name a check code, so that word is not used here


def get(url, **params):
    host = urllib.parse.urlsplit(url).hostname
    if not host.endswith(("sina.com.cn", "sina.cn")): raise ValueError(f"not a Sina host: {host}")
    return eid.ask("GET", url, params=params or None)


def text(b):
    for c in ("utf-8", "gb18030"):
        try: return b.decode(c)
        except UnicodeDecodeError: pass
    return b.decode("gb18030", "replace")
plain = lambda h: re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", h, flags=re.S))
VIEW = "http://stock.finance.sina.com.cn/fundInfo/view/FundInfo_{}.php"
