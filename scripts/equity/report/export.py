"""Put one fund's data in one readable file, without our report, rating or writing rules. Offline; sources are not changed."""
import json, re, shutil, sys, zipfile
from collections import Counter
from pathlib import Path
import prepare as P

NOTES = """- 基金：{name}（{code}）
- 分析日期：{day}。请站在这一天判断，只能用这一天及以前公布的内容。
- 取数时间：费率、现任经理名单、任期回报、新浪现在的基准是 {taken} 从网页取得的，比分析日期晚一两天。公司财务是来源现在的数值，公布后可能修订过。

**9 块资料和时间范围**

| 块 | 内容 | 时间范围 |
|---|---|---|
| 1 | 基金档案：合同目标、基准、费率、分红 | 基准变更和分红按公布日期列出；费率是快照 |
| 2 | 基金经理：简历、任职记录、持有本基金的情况 | 任职记录到 {day}；简介取自 {first} 和 {last} 报告 |
| 3 | 业绩和风险：基金和指数的收益、波动、回撤 | 按年 2020 年起；另有近 1、3、5 年，都到 {day} |
| 4 | 持仓：每季前十大、完整持仓、买卖名单、换手率 | 前十大 {t0} 至 {t1}；完整持仓 {full}；买卖和换手 2024 年至 2026 年上半年 |
| 5 | 持有的公司：{t1} 前十大的财务、估值、股价 | 财务 {c0} 至 {c1}；估值和股价到 2026-12-20 或 21 |
| 6 | 经理原话：基金定期报告原文 | {first} 至 {last} |
| 7 | 规模和持有人 | 规模 {s0} 至 {s1}；持有人结构 {h0} 至 {h1} |
| 8 | 同类和大盘背景：指数收益、A股前三大行业的涨跌和估值 | 到 {day} |
| 9 | 程序估算：加权估值、收益回归 | 回归用近 3 年，到 {day} |

报告简称：Q1 至 Q4 是第一至第四季度报告，H1 是中期报告，FY 是年度报告。

**单位和含义**

- 名称带"_元"的是元，带"_份"的是份，带"%"的是百分数。第 5 块的金额是元，增长率、净资产收益率、毛利率、资产负债率是百分数，"经营活动净现金/归属母公司的净利润"是倍数。财务数字是当年累计数，报告期 20260930 就是前三季度。
- 基金收益用净值计算，已经扣过管理费和托管费，没有扣申购费和赎回费；按分红再投资计算。指数是价格指数，不含分红。
- 换手率是单边的，没有折成全年：（买入+卖出）÷2 ÷ 季末净资产平均数。中报是半年的数，年报是全年的数。
- 公司的 PE、PB 分位：在自己近 5 年正值里的位置，越高越贵。{new}刚上市，"近 5 年分位"实际只有很短的历史。
- 第 8 块的行业分位用了 {months} 个月末，约 {years:.0f} 年。
- "抽样类型"和"新浪二级分类"是网站标签，只供参考；基金类型以基金全称和合同为准。
- 第 6 块是经理自己的说法，没有核实。第 9 块是估算，不是披露的数字。
- null 或"缺"表示没有取到，不是 0。

**缺少的内容**

- 合同业绩基准的收益（{last} 报告 PDF 的 3.2 节有）
- 同类基金的中位数和排名
- 现任经理任期内的回撤和同期指数收益
- 任意一天买入并持有一年的赚钱比例
- 历任经理的完整任期表；申购费率；年报审计意见（在年报 PDF 里）
- 2020 年的指数收益；部分公司的商誉、现金比率和股价涨跌

"基金定期报告PDF"文件夹里有 {n} 份报告原件，可以用来核对。"""
KIND = {"Q1": "一季报", "Q2": "二季报", "Q3": "三季报", "Q4": "四季报", "H1": "中报", "FY": "年报"}


def pretty(x, pad=""):
    flat = json.dumps(x, ensure_ascii=False)
    if not isinstance(x, (dict, list)) or len(flat) <= 170: return flat
    inner = pad + "  "
    body = [f"{json.dumps(k, ensure_ascii=False)}: {pretty(v, inner)}" for k, v in x.items()] if isinstance(x, dict) else [pretty(v, inner) for v in x]
    a, b = "{}" if isinstance(x, dict) else "[]"
    return a + "\n" + ",\n".join(inner + s for s in body) + "\n" + pad + b


for code, short in zip(sys.argv[1::2], sys.argv[2::2]):
    p = P.prepare(code, everything=True); b = p["blocks"]; out = P.ROOT / f"exports/{code}"; assert not out.exists(), f"{out} exists"
    pdfs = sorted((P.TEN / f"raw/ths/{code}").glob("*.pdf")); folder = out / "基金定期报告PDF"; folder.mkdir(parents=True)
    tops = sorted(x["季度末"] for x in b[4]["每季前十大"]); docs = [x["报告"] for x in b[6]["内容"]]; money = sorted({y["报告期"] for f in b[5]["公司"] for y in f["财务"]}); size = sorted(b[7]["全基金净资产_元"]); held = sorted(x["报告期"] for x in b[7]["持有人结构"]); months = b[8]["A股前三大行业"][0]["估值"]["月末个数"]
    new = "、".join(f["名称"] for f in b[5]["公司"] if f["股价_后复权"]["近1年%"] in (None, "缺"))
    notes = NOTES.format(name=p["name"], code=code, day=p["day"], taken=P.TAKEN, first=docs[-1], last=docs[0], t0=tops[0], t1=tops[-1], full=b[4]["最近一次完整持仓"]["季度末"], c0=money[0], c1=money[-1], s0=size[0], s1=size[-1], h0=held[0], h1=held[-1], new=new, months=months, years=months / 12, n=len(pdfs))
    text = f"# {p['name']}（{code}）资料\n\n## 使用说明\n\n{notes}\n" + "".join(f"\n## {n} {P.NAMES[n]}\n\n```json\n{pretty(x)}\n```\n" for n, x in b.items())
    f = out / f"{short}-{code}-资料.md"; f.write_text(text)
    # compare with what the report was written from
    source = [json.loads(x) for x in re.findall(r"^【\d [^】]+】\n(.*)$", (P.ROOT / f"data/equity/reports/{code}/input.txt").read_text(), re.M)]
    back = [json.loads(x) for x in re.findall(r"```json\n(.*?)\n```", f.read_text(), re.S)]
    num = lambda xs: Counter(re.findall(r"-?\d+(?:\.\d+)?", "\n".join(P.dumps(x) for x in xs)))
    assert len(source) == len(back) == 9 and source == back and num(source) == num(back), "export differs from input.txt"
    for x in pdfs:
        y = folder / f"{x.stem[:4]}年{KIND[x.stem[4:]]}.pdf"; shutil.copy2(x, y); assert x.read_bytes() == y.read_bytes()
    z = Path(shutil.make_archive(str(out), "zip", out.parent, code)); assert zipfile.ZipFile(z).testzip() is None
    print(f, len(text), "chars", f.stat().st_size, "bytes; numbers", sum(num(back).values()), "distinct", len(num(back)), "all same;", len(pdfs), "pdf;", z, z.stat().st_size, zipfile.ZipFile(z).namelist())
