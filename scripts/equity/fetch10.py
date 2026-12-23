"""Fetches the material on the ten chosen funds and the stocks in their top tens. Downloads only; resumable. Rules are in steady.py.

Funds (Sina): last eight quarters, NAV since the start. Reports (Tonghuashun): the periodic reports of those quarters as PDF. Stocks: price with dividend factor and key figures (Sina), PE and PB (Baidu), disclosure dates (cninfo).
An answer without content is noted in empty.json and asked once more after 30 minutes.
"""
import datetime as dt, json, re, sys, time
import steady as S, pandas as pd
from select10 import API, VIEW, ASOF, text, plain, rows, about, share
sys.path.insert(0, str(S.ROOT)); from investment_agent.disclosure import parse_report_title
EMPTY = S.HOME / "empty.json"; empty = json.loads(EMPTY.read_text()) if EMPTY.exists() else {}      # name -> [first empty at, times]
FUNDS = pd.read_csv(S.HOME / "selection.csv", dtype=str).query("chosen == 'True'").to_dict("records")
saved = lambda name: (S.RAW / name).read_bytes() if (S.RAW / name).exists() else b""
END = {"03-31": ["Q1"], "06-30": ["Q2", "H1"], "09-30": ["Q3"], "12-31": ["Q4", "FY"]}
quarters = lambda c: [d for d, _ in share(c, lambda s, n, *a: saved(n))[:8]]
halves = lambda c: [d for d in quarters(c) if d[5:] in ("06-30", "12-31")]
market = lambda c: "bj" if c[:2] == "92" or c[0] in "48" else "sh" if c[0] in "69" else "sz"
is_a = lambda c: bool(re.fullmatch(r"\d{6}", c))


def task(s, name, url, params=None, good=lambda b: True, then=None, method="GET"):
    """One request as a queue entry. `good` tells whether the answer has content; `then` runs once it is there."""
    def go():
        if name in empty and (empty[name][1] > 1 or time.time() - empty[name][0] < 1800): return
        b = S.ask(s, name, url, params, method); fine = False
        try: fine = bool(b) and bool(good(b))
        except Exception as e: print("unreadable", name, type(e).__name__, str(e)[:80], flush=True)
        if not fine:
            if (S.RAW / name).exists(): (S.RAW / name).rename(S.RAW / f"{name}.empty{empty.get(name, [0, 0])[1] + 1}")
            empty[name] = [empty.get(name, [time.time()])[0], empty.get(name, [0, 0])[1] + 1]; EMPTY.write_text(json.dumps(empty, ensure_ascii=False, indent=0)); return
        if name in empty: empty.pop(name); EMPTY.write_text(json.dumps(empty, ensure_ascii=False, indent=0))
        if then: then(b)
    go.name = name; return go


def fund_tasks(c, gone, q):
    p = f"sina/{c}/"; add = q["sina"].append; api = lambda kind, name, good=lambda b: rows(b), then=None, **kw: add(task("sina", p + name, API + kind, dict(symbol=c, **kw), good, then)); has = lambda *w: lambda b: any(x in text(b) for x in w)
    for k in ("JJFL", "JJFH", "SGSH", "CWZB", "CCBH", "CYRJG"): add(task("sina", f"{p}{k}.html", VIEW.format(k), dict(symbol=c), lambda b: c in text(b)))
    for d in quarters(c): api("getStockTenHoldings", f"top10_{d}.json", date=d); api("getIndustry", f"industry_{d}.json", date=d)
    for d in halves(c): api("getStockHoldings", f"full_{d}.json", date=d)
    for d in halves(c)[1:]:
        api("getProfchg", f"bought_{d}.json", date=d, type="01"); api("getProfchg", f"sold_{d}.json", date=d, type="02"); add(task("sina", f"{p}CYRJG_{d}.html", VIEW.format("CYRJG"), dict(symbol=c, date=d), lambda b: c in text(b)))
    def notes(b):
        x = rows(b); last = [r for r in x if "业绩比较基准" in r["title"]][:2] + ([r for r in x if re.search("清算|终止|合并|持有人大会", r["title"])][:3] if gone else [])
        for r in last: add(task("sina", f"{p}notice_{r['id']}.html", f"http://money.finance.sina.com.cn/fund/go.php/vAkFundInfo_JJGKXX/q/{r['id']}.phtml", None, has("公告日期")))
    api("getFinfo", "notices.json", then=notes, datefrom="", dateto="", page=1, type="", num=1500)
    for m in list(dict.fromkeys(re.findall(r"mInfo\.php\?mid=(\d+)", text(saved(p + "JJGK.html")))))[:3]: add(task("sina", f"{p}manager_{m}.html", "http://stock.finance.sina.com.cn/manager/view/mInfo.php", dict(mid=m), has("首次任职", "简历")))
    def pdfs(b):
        r = [x for x in rows(b)]; want = [(int(d[:4]), k) for d in quarters(c) for k in END[d[5:]]]; found = {}
        for x in sorted(r, key=lambda x: x["pubtime"]):
            if (k := parse_report_title(x["title"])) in want: found.setdefault(k, []).append(x)
        (S.HOME / "raw/ths" / c / "chosen.json").write_text(json.dumps({f"{y}{k}": v for (y, k), v in found.items()}, ensure_ascii=False, indent=1)); print("reports", c, len(r), "listed; wanted", len(want), "found", len(found), "missing", [w for w in want if w not in found], flush=True)
        for (y, k), v in found.items(): q["ths"].append(task("ths", f"ths/{c}/{y}{k}.pdf", "https://notice.10jqka.com.cn/api/pdf/" + v[0]["rawURL"].rsplit("/", 1)[1], None, lambda b: b[:4] == b"%PDF" and b"%%EOF" in b[-4096:]))
    q["ths"].append(task("ths", f"ths/{c}/reports.json", f"http://fund.10jqka.com.cn/interface/net/pubnote2/003001_{c}_1_200", None, rows, pdfs))


def stocks():
    """Every A share in a top ten of the eight quarters: those held now first, then by total weight."""
    w = {}
    for f in FUNDS:
        q = quarters(f["code"])
        for i, d in enumerate(q):
            for r in (rows(b) if (b := saved(f"sina/{f['code']}/top10_{d}.json")) else []): x = w.setdefault(r["symbol"], [0, 0.0, r["name"]]); x[0] |= i == 0; x[1] += float(r["jzb"] or 0)
    return sorted(w.items(), key=lambda x: (-x[1][0], -x[1][1]))


def stock_tasks(q, again=False):
    all_ = stocks(); a = [c for c, _ in all_ if is_a(c)]; print("stocks", len(all_), "A shares", len(a), "others", [(c, v[2]) for c, v in all_ if not is_a(c)], flush=True)
    left, take = S.LIMIT - S.sent() - (0 if again else 34), []      # whole stocks only, most important first; 4 for cninfo and 30 kept for asking again
    for c in a:
        need = sum(not (S.RAW / f"stock/{c}/{n}").exists() for n in ("figures.json", "kline.js", "hfq.js", "PE.json", "PB.json"))
        if again and need == 5: continue      # asking again never starts a new stock
        if need > left: break
        left -= need; take.append(c)
    print("stocks within the limit", len(take), "left out", a[len(take):], flush=True); a = take
    for c in a:
        s = market(c) + c; base = f"https://finance.sina.com.cn/realstock/company/{s}/"
        q["sina"] += [task("sina", f"stock/{c}/figures.json", "https://quotes.sina.cn/cn/api/openapi.php/CompanyFinanceService.getFinanceReport2022", dict(paperCode=s, source="gjzb", type="0", page="1", num="1000"), lambda b: json.loads(b)["result"]["data"]["report_list"]),
                      task("sina", f"stock/{c}/kline.js", base + "hisdata_klc2/klc_kl.js", None, lambda b: len(b) > 500), task("sina", f"stock/{c}/hfq.js", base + "hfq.js", None, lambda b: b'"d"' in b or b"d:" in b)]
        for k, v in (("PE", "市盈率(TTM)"), ("PB", "市净率")):
            q["baidu"].append(task("baidu", f"stock/{c}/{k}.json", "https://finance.baidu.com/opendata", dict(openapi="1", dspName="iphone", tn="tangram", client="app", query=v, code=c, word="", resource_id="51171", market="ab", tag=v, chart_select="近五年", industry_select="", skip_industry="1", finClientType="pc"), lambda b: json.loads(b.decode("gb18030", "replace"))["Result"][0]["DisplayData"]["resultData"]["tplData"]["result"]["chartInfo"][0]["body"]))
    for d in ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"): q["cninfo"].append(task("cninfo", f"stock/disclosed_{d}.json", "http://www.cninfo.com.cn/new/information/getPrbookInfo", dict(sectionTime=d, firstTime="", lastTime="", market="szsh", stockCode="", orderClos="", isDesc="", pagesize="10000", pagenum="1"), lambda b: json.loads(b)["prbookinfos"], method="POST"))


def once(what):
    q = {s: [] for s in S.GAP}
    if what != "stocks":
        for f in FUNDS: fund_tasks(f["code"], f["gone"] == "True", q)
    if what != "funds": stock_tasks(q, what == "again")
    S.run(q, lambda n: n % 50 == 0 and print(dt.datetime.now().strftime("%H:%M:%S"), "done", n, "left", {s: len(x) for s, x in q.items()}, "sent", S.sent(), "empty", len(empty), flush=True))


if __name__ == "__main__":
    try:
        for what in sys.argv[1:] or ["funds", "stocks", "again"]:
            if what == "again" and (due := [v[0] for v in empty.values() if v[1] == 1]): print("empty answers to ask again:", len(due), flush=True); time.sleep(max(0, max(due) + 1805 - time.time()))
            once(what); print(dt.datetime.now().strftime("%H:%M:%S"), what.upper(), "DONE sent", {s: S.sent(s) for s in S.GAP}, "empty", {k: v[1] for k, v in empty.items()}, flush=True)
    except S.Halt as e: print("HALT", e, flush=True)
    print("FINISHED", {s: S.ended(s) for s in S.GAP}, flush=True)
