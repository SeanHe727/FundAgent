"""Check finished reports against what the analyst was given. Records only, changes nothing. Usage: check.py CODE [...] -> data/equity/reports/CODE/check.json"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare import NAMES, ROOT, dumps, prepare
OUT = ROOT / "data/equity/reports"; UNIT = {"万亿": 1e12, "千亿": 1e11, "百亿": 1e10, "亿": 1e8, "千万": 1e7, "百万": 1e6, "万": 1e4}; CAP = {"不建议": 0, "观察": 1, "值得考虑": 2}; NUM = r"(?<![\d.A-Za-z])-?\d[\d,]*(?:\.\d+)?"
SKIP = [r"〔[^〕]*〕", r"20\d\d ?[年/-] ?\d{1,2} ?[月/-] ?\d{1,2} ?日?", r"20\d\d ?年? ?(?:Q[1-4]|H[12]|FY)", r"20\d\d ?(?:年|至|到|—|-|~)", r"\d{1,2} ?月(?: ?\d{1,2} ?日)?", r"(?:中证|沪深|国证|上证|科创|创业板|深证|中证A|A) ?\d+", r"(?<!\d)\d{6}(?!\d)", r"R\d+", r"近 ?\d+ ?[年个]", r"第 ?\d+", r"前 ?\d+ ?(?:大|名|只|家)", r"(?m)^\s*\d+[.、]", r"\d+ ?个?季度", r"[Tt]\+\d"]


def numbers(x):
    """Every number in a block, in text too."""
    if isinstance(x, bool) or x is None: return []
    if isinstance(x, (int, float)): return [abs(float(x))]
    if isinstance(x, dict): return [n for k, v in x.items() if k != "代码" for n in numbers(v)]
    if isinstance(x, list): return [n for v in x for n in numbers(v)]
    out = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", str(x)):
        v = float(m[0].replace(",", "") or 0); u = re.match(r" ?(万亿|千亿|百亿|亿|千万|百万|万)", str(x)[m.end():]); out += [v] + ([v * UNIT[u[1]]] if u else [])
    return out


def found(v, digits, unit, pool):
    """Equal after rounding to the digits printed."""
    return any(abs(n / unit - v) <= .5 * 10 ** -digits + 1e-9 * max(1, v) for n in pool)


def periods(s):
    """Dates and report periods in a citation, as (label, forms to look for in the block)."""
    out = [(m[0], ["-".join((m[1], f"{int(m[2]):02d}", f"{int(m[3]):02d}")), f"{m[1]}{int(m[2]):02d}{int(m[3]):02d}"]) for m in re.finditer(r"(20\d\d) ?[年/-] ?(\d{1,2}) ?[月/-] ?(\d{1,2})", s)]
    for a, e, names in (("Q1", "03-31", "一季|1 ?季|第一季度|Q1"), ("Q2", "06-30", "二季|第二季度|Q2"), ("H1", "06-30", "中报|半年|中期|H1"), ("Q3", "09-30", "三季|第三季度|前三季|Q3"), ("Q4", "12-31", "四季|第四季度|Q4"), ("FY", "12-31", "年报|年度报告|全年|FY")):
        out += [(m[0], [f"{m[1]}{a}", f"{m[1]}-{e}", f"{m[1]}{e.replace('-', '')}"]) for m in re.finditer(rf"(20\d\d) ?年? ?(?:{names})", s)]
    return out


def check(code):
    p = prepare(code); meta = json.loads((OUT / code / "result.json").read_text()); r = meta["report"]; blocks = p["blocks"]; pools = {n: numbers(b) for n, b in blocks.items()}; pools["flags"] = numbers(p["flags"]); text = {n: dumps(b) for n, b in blocks.items()}; bad_n, bad_c, later, total, cites = [], [], [], 0, 0
    for part in ("summary", "chapter1", "chapter2", "chapter3", "chapter4", "chapter5", "main_reasons", "clues"):
        body = r[part] if isinstance(r[part], str) else "\n".join(r[part])
        for para in re.split(r"\n+", body):
            sents = [s for s in re.findall(r"[^。！？]*(?:[。！？](?:〔[^〕]*〕)*|$)", para) if s.strip()]; own = [re.findall(r"〔([^〕]*)〕", s) for s in sents]
            for i, s in enumerate(sents):
                ref = own[i] or next((o for o in own[i + 1:] if o), []); ids = set()
                for c in own[i]:
                    cites += 1
                    if "常识" in c: continue
                    named = {n for n, t in NAMES.items() if re.search(rf"(?<!\d){n} ?{t}|{t}", c)} ; bare = {int(x) for x in re.findall(r"(?:^|[；;、,，和] ?)(\d)(?= ?[\u4e00-\u9fff、，,；;]|$)", c)} & set(NAMES); hit = named | bare
                    if not hit and "红旗" not in c: bad_c.append(dict(部分=part, 引用=c, 问题="没有这个资料块", 原句=s.strip()))
                    for label, forms in periods(c):
                        if hit and not any(f in text[n] for n in hit for f in forms): bad_c.append(dict(部分=part, 引用=c, 问题=f"这个资料块里没有 {label}", 原句=s.strip()))
                for c in ref: ids |= {n for n, t in NAMES.items() if t in c} | ({int(x) for x in re.findall(r"(?:^|[；;、,，和] ?)(\d)(?= ?[\u4e00-\u9fff、，,；;]|$)", c)} & set(NAMES)) | ({"flags"} if "红旗" in c else set())
                for m in re.finditer(r"(20\d\d) ?[年-] ?(\d{1,2}) ?[月-] ?(\d{1,2})", s):
                    if f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" > p["day"]: later.append(dict(部分=part, 日期=m[0], 原句=s.strip()))
                clean = s
                for k in SKIP: clean = re.sub(k, lambda m: "□" * len(m[0]), clean)
                for m in re.finditer(NUM, clean):
                    raw = m[0].lstrip("-").replace(",", ""); v = float(raw); u = re.match(r" ?(万亿|千亿|百亿|亿|千万|百万|万)", clean[m.end():]); unit = UNIT[u[1]] if u else 1; digits = len(raw.split(".")[1]) if "." in raw else 0; total += 1
                    fits = lambda k: found(v, digits, unit, pools[k]) or (unit > 1 and found(v, digits, 1, pools[k]))
                    if any(fits(k) for k in ids): continue
                    other = [k for k in pools if fits(k)]; bad_n.append(dict(种类="资料里找不到" if not other else "没写引用，资料里有" if not ref else "引用的块里没有，别的块有", 部分=part, 数字=m[0] + (u[1] if u else ""), 引用=ref, 别的块里有=other, 原句=s.strip()))
    f = {x["id"]: x["status"] for x in r["red_flags"]}; order = [x["id"] for x in r["red_flags"]]; differ = {k: (v["结果"], f.get(k)) for k, v in p["flags"].items() if f.get(k) != v["结果"]}
    cap = 0 if any(f.get(k) == "有" for k in ("R1", "R2", "R3")) else 1 if any(f.get(k) == "有" for k in ("R4", "R5", "R6")) else 2
    whole = "".join(r[f"chapter{i}"] for i in range(1, 6)); size = len(re.sub(r"〔[^〕]*〕|\s", "", whole))
    out = dict(档位=r["rating"], 档位超过红旗上限=r["rating"] in CAP and CAP[r["rating"]] > cap, 红旗齐全=order == [f"R{i}" for i in range(1, 13)], 和程序查的红旗不同=differ, 空的部分=[k for k in ("summary", *(f"chapter{i}" for i in range(1, 6)), "main_reasons") if not r[k]], 正文字数=size, 摘要句数=len(re.findall("[。！？]", re.sub(r"〔[^〕]*〕", "", r["summary"]))), 查过的数字=total, 查过的引用=cites, 数字问题=bad_n, 引用问题=bad_c, 晚于分析日期=later)
    (OUT / code / "check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1)); return out


if __name__ == "__main__":
    for c in sys.argv[1:]:
        o = check(c); print("####", c, {k: v for k, v in o.items() if not k.endswith("问题") and k != "晚于分析日期"}, "数字问题", len(o["数字问题"]), "引用问题", len(o["引用问题"]), "晚于", o["晚于分析日期"])
        for x in sorted(o["数字问题"], key=lambda x: x["种类"]): print("N", x["种类"], x["部分"], x["数字"], x["引用"], x["别的块里有"], "|", x["原句"][:260])
        for x in o["引用问题"]: print("C", x["引用"], x["问题"], "|", x["原句"][:160])
