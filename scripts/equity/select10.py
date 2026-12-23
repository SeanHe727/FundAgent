"""Chooses the ten funds of the approved run from Sina, in the fixed order of fetch_all.ordered() (seed 20261222), never by return or size.

股票型 3, 偏股混合 3 plus one 偏股混合 that has vanished, 灵活配置 3; one fund per company; 001717 left out. Conditions as for the 100-fund list: first NAV on or before 2022-12-31; at least eight quarters of asset allocation;
灵活配置 and vanished funds with an average stock share of at least 60% over their last eight quarters. Every fund looked at is kept in selection.csv with the reason.
"""
import json, re, sys
import steady as S, pandas as pd
API = "http://stock.finance.sina.com.cn/fundInfo/api/openapi.php/CaihuiFundInfoService."; VIEW = "http://stock.finance.sina.com.cn/fundInfo/view/FundInfo_{}.php"; ASOF = "2026-12-21"
WANT = [("股票型", False, 3), ("偏股混合", False, 3), ("偏股混合", True, 1), ("灵活配置", False, 3)]


def text(b):
    for c in ("utf-8", "gb18030"):
        try: return b.decode(c)
        except UnicodeDecodeError: pass
    return b.decode("gb18030", "replace")
plain = lambda h: re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", h, flags=re.S))
def rows(b):
    """The list inside a Sina API answer; [] if there is none."""
    if not b: return []
    d = json.loads(text(b)); d = d.get("result", d).get("data"); d = d if isinstance(d, (dict, list)) else []
    if isinstance(d, dict): d = next((v for k in ("data", "rs") if isinstance(v := d.get(k), list)), None) or next((v for v in d.values() if isinstance(v, list)), [])
    return d
def about(b):
    x = plain(text(b)); i = x.find("基金全称"); x = x[i:x.find("新浪财经提醒")] if i >= 0 else ""; heads = "基金全称 基金简称 基金代码 成立日期 上市日期 存续期限(年) 上市地点 基金总份额(亿份) 上市流通份额(亿份) 基金规模(亿元) 选股风格 基金管理人 基金托管人 基金经理 运作方式 基金类型 二级分类 代销机构 最低参与金额(元) 投资目标 基金比较基准 投资范围 风险收益特征 收益分配原则".split(); at, out = 0, {}
    spots = []
    for h in heads:
        j = x.find(h + " ", at)
        if j >= 0: spots.append((h, j)); at = j + len(h)
    for (h, j), k in zip(spots, [s[1] for s in spots[1:]] + [len(x)]): out[h] = x[j + len(h):k].strip()
    return out


def look(c, asker):
    a = about(asker("sina", f"sina/{c}/JJGK.html", VIEW.format("JJGK"), dict(symbol=c)))
    n = rows(asker("sina", f"sina/{c}/nav.json", API + "getNav", dict(symbol=c, datefrom="2000-01-01", dateto=ASOF, page=1, num=6000)))
    return a, n


def share(c, asker):
    x = plain(text(asker("sina", f"sina/{c}/ZCPZ.html", VIEW.format("ZCPZ"), dict(symbol=c)))); r = re.findall(r"(20\d\d/\d+/\d+) (?:[\d,]+|-) (?:[\d,]+|-) (?:[\d,]+|-) (?:[\d,]+|-) (\d+%|-)", x[x.find("股票占净值比"):])
    return [(pd.Timestamp(d).strftime("%Y-%m-%d"), 0 if p == "-" else int(p[:-1])) for d, p in r]


def main():
    import fetch_all as F
    order = dict(F.ordered()); out, used = [], set(); queue = {w: iter([r for r in order[w[0]] if r["gone"] == w[1] and r["code"] != "001717"]) for w in WANT}; got = dict.fromkeys(WANT, 0)
    while queue:
        for w in list(queue):
            if got[w] == w[2]: del queue[w]; continue
            r = next(queue[w], None)
            if r is None: print("nothing left for", w); del queue[w]; continue
            c = r["code"]; a, n = look(c, S.wait); why = ""; firm = a.get("基金管理人", ""); al = []
            if not a or not n: why = "no page or no NAV at Sina"
            elif (first := min(x["fbrq"][:10] for x in n)) > "2022-12-31": why = f"started {first}"
            elif firm in used: why = "company already used"
            else:
                al = share(c, S.wait)[:8]; mean = sum(p for _, p in al) / max(1, len(al))
                if len(al) < 8: why = f"only {len(al)} quarters of allocation"
                elif (w[0] == "灵活配置" or w[1]) and mean < 60: why = f"stock share {mean:.0f}%"
            if not why: used.add(firm); got[w] += 1
            out.append(dict(code=c, name=r["last_seen_name"], type=w[0], gone=w[1], chosen=not why, reason=why, company=firm, sina_type=a.get("二级分类"), first=min((x["fbrq"][:10] for x in n), default=""), last=max((x["fbrq"][:10] for x in n), default=""), quarters=f"{al[-1][0]}~{al[0][0]}" if al else "", share=round(sum(p for _, p in al) / len(al)) if al else "", hk="港股" in a.get("投资范围", "") + a.get("基金比较基准", "")))
            pd.DataFrame(out).to_csv(S.HOME / "selection.csv", index=False); print({k: v for k, v in out[-1].items()}, flush=True)


if __name__ == "__main__": main(); print("requests", S.sent())
