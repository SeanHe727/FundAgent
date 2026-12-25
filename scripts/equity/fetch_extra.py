"""Two things the ten-fund run did not fetch -> data/equity/extra/raw: what each company among the ten largest holdings does (cninfo), and
the fund page with fee and scope of investment (Tonghuashun).

    fetch_extra.py CODE [...]

Same guarded queue as the ten-fund run (steady.py) with its own list of requests: one at a time, 4 and 6 seconds apart, a refusal or a check
page ends that site. An answer already on file is not asked for again. Hong Kong companies are not on this list of cninfo."""
import json, re, sys
import py_mini_racer, requests
from akshare.datasets import get_ths_js
import steady as S

TEN, HOME = S.HOME, S.ROOT / "data/equity/extra"
S.HOME, S.RAW, S.BOOK, S.LIMIT = HOME, HOME / "raw", HOME / "requests.jsonl", 200; S.RAW.mkdir(parents=True, exist_ok=True)
S.book[:] = [json.loads(l) for l in S.BOOK.read_text().splitlines()] if S.BOOK.exists() else []


def companies(code):
    """A shares among the ten largest holdings of the last quarter in the newest packets."""
    f = max(TEN.glob(f"packets_v[0-9]/{code}/5_*.json")); return [x["代码"] for x in json.loads(f.read_text())["公司"] if re.fullmatch(r"\d{6}", x["代码"])]


def key():
    js = py_mini_racer.MiniRacer(); js.eval(open(get_ths_js("cninfo.js"), encoding="utf-8").read()); return js.call("getResCode1")


def company(c):
    send = lambda *a, headers, **kw: requests.request(*a, headers={**headers, "Accept-Enckey": key(), "Origin": "https://webapi.cninfo.com.cn", "Referer": "https://webapi.cninfo.com.cn/"}, **kw)
    S.ask("cninfo", f"company/{c}.json", "https://webapi.cninfo.com.cn/api/sysapi/p_sysapi1133", {"scode": c}, "POST", send)


if __name__ == "__main__":
    funds = sys.argv[1:]; firms = sorted({c for f in funds for c in companies(f)})
    S.run({"cninfo": [lambda c=c: company(c) for c in firms], "ths": [lambda c=c: S.ask("ths", f"fund/{c}.html", f"https://fund.10jqka.com.cn/{c}/interduce.html") for c in funds]})
    have = lambda d, l, e: sum((S.RAW / d / f"{c}{e}").exists() for c in l); print("companies", have("company", firms, ".json"), "of", len(firms), "| funds", have("fund", funds, ".html"), "of", len(funds))
