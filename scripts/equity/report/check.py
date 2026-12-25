"""Check finished reports against what the analyst was given: the input saved with the report, never the data as it is now. Records only, changes nothing. Usage: check.py [--run RUN] CODE [...] -> check.json beside the report. Without --run: the first three reports, in data/equity/reports."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from signs import UNIT, matches, numbers, sign_fits, tidy
ROOT = Path(__file__).resolve().parents[3]; OUT = ROOT / "data/equity/reports"; CAP = {"不建议": 0, "观察": 1, "值得考虑": 2}; NUM = r"(?<![\d.A-Za-z])-?\d[\d,]*(?:\.\d+)?"
REPORTS = {"Q1": "一季报", "Q2": "二季报", "Q3": "三季报", "Q4": "四季报", "H1": "中报", "FY": "年报"}
SKIP = [r"〔[^〕]*〕", r"20\d\d ?[年/-] ?\d{1,2} ?[月/-] ?\d{1,2} ?日?", r"20\d\d ?年? ?(?:Q[1-4]|H[12]|FY)", r"20\d\d ?(?:年|至|到|—|-|~)", r"\d{1,2} ?月(?: ?\d{1,2} ?日)?", r"(?:中证|沪深|国证|上证|科创|创业板|深证|中证A) ?\d+", r"(?<![\u4e00-\u9fffA-Za-z])A ?\d+(?![\d.]| ?[%％])", r"(?<!\d)\d{6}(?!\d)", r"R\d+", r"近 ?\d+ ?[年个]", r"第 ?\d+", r"前 ?\d+ ?(?:大|名|只|家)", r"(?m)^\s*\d+[.、]", r"\d+ ?个?季度", r"[Tt]\+\d"]


def periods(s):
    """Dates and report periods in a citation, as (label, forms to look for in the block)."""
    out = [(m[0], ["-".join((m[1], f"{int(m[2]):02d}", f"{int(m[3]):02d}")), f"{m[1]}{int(m[2]):02d}{int(m[3]):02d}"]) for m in re.finditer(r"(20\d\d) ?[年/-] ?(\d{1,2}) ?[月/-] ?(\d{1,2})", s)]
    for a, e, names in (("Q1", "03-31", "一季|1 ?季|第一季度|Q1"), ("Q2", "06-30", "二季|第二季度|Q2"), ("H1", "06-30", "中报|半年|中期|H1"), ("Q3", "09-30", "三季|第三季度|前三季|Q3"), ("Q4", "12-31", "四季|第四季度|Q4"), ("FY", "12-31", "年报|年度报告|全年|FY")):
        out += [(m[0], [f"{m[1]}{a}", f"{m[1]}年{REPORTS[a]}", f"{m[1]}-{e}", f"{m[1]}{e.replace('-', '')}"]) for m in re.finditer(rf"(20\d\d) ?年? ?(?:{names})", s)]
    return out


def given(folder):
    """(analysis date, block names, blocks, red flags found by code), as saved when the report was written."""
    t = (folder / "input.txt").read_text(); got = re.findall(r"(?m)^【(\d+) (.+?)】\n(.+)$", t)
    return re.match(r"分析日期：(\S+)", t)[1], {int(n): name for n, name, _ in got}, {int(n): json.loads(x) for n, _, x in got}, json.loads((folder / "flags_by_code.json").read_text())


def check(code):
    day, NAMES, blocks, code_flags = given(OUT / code); meta = json.loads((OUT / code / "result.json").read_text()); r = meta["report"]; pools = {n: numbers(b) for n, b in blocks.items()}; pools["flags"] = numbers(code_flags); text = {n: json.dumps(b, ensure_ascii=False, separators=(",", ":")) for n, b in blocks.items()}; bad_n, bad_c, later, total, cites = [], [], [], 0, 0
    for part in ("summary", "chapter1", "chapter2", "chapter3", "chapter4", "chapter5", "conclusion", "main_reasons", "clues"):
        if part not in r: continue      # reports written with the first skill have no conclusion, later ones no clues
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
                    if f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" > day: later.append(dict(部分=part, 日期=m[0], 原句=s.strip()))
                clean = tidy(s)
                for k in SKIP: clean = re.sub(k, lambda m: "□" * len(m[0]), clean)
                for m in re.finditer(NUM, clean):
                    raw = m[0].lstrip("-").replace(",", ""); v = float(raw); u = re.match(r" ?(万亿|千亿|百亿|亿|千万|百万|万)", clean[m.end():]); unit = UNIT[u[1]] if u else 1; digits = len(raw.split(".")[1]) if "." in raw else 0; total += 1
                    fits = lambda k: matches(v, digits, unit, pools[k]) + (matches(v, digits, 1, pools[k]) if unit > 1 else [])
                    if same := [n for k in ids for n in fits(k)]:
                        if not sign_fits(clean, m.start(), m.end(), same): bad_n.append(dict(种类="正负号不对", 部分=part, 数字=m[0] + (u[1] if u else ""), 引用=ref, 别的块里有=[], 原句=s.strip()))
                        continue
                    other = [k for k in pools if fits(k)]; bad_n.append(dict(种类="资料里找不到" if not other else "没写引用，资料里有" if not ref else "引用的块里没有，别的块有", 部分=part, 数字=m[0] + (u[1] if u else ""), 引用=ref, 别的块里有=other, 原句=s.strip()))
    f = {x["id"]: x["status"] for x in r["red_flags"]}; order = [x["id"] for x in r["red_flags"]]; differ = {k: (v["结果"], f.get(k)) for k, v in code_flags.items() if f.get(k) != v["结果"]}
    on = lambda k: f.get(k) == "有" or code_flags.get(k, {}).get("结果") == "有"      # denying a flag that code found does not lift the limit
    cap = 0 if any(map(on, ("R1", "R2", "R3"))) else 1 if any(map(on, ("R4", "R5", "R6"))) else 2
    whole = "".join(r[f"chapter{i}"] for i in range(1, 6)) + r.get("conclusion", ""); size = len(re.sub(r"〔[^〕]*〕|\s", "", whole))
    out = dict(档位=r["rating"], 档位超过红旗上限=r["rating"] in CAP and CAP[r["rating"]] > cap, 红旗齐全=order == [f"R{i}" for i in range(1, 13)], 和程序查的红旗不同=differ, 空的部分=[k for k in ("summary", *(f"chapter{i}" for i in range(1, 6)), "conclusion", "main_reasons") if k in r and not r[k]], 正文字数=size, 摘要句数=len(re.findall("[。！？]", re.sub(r"〔[^〕]*〕", "", r["summary"]))), 查过的数字=total, 查过的引用=cites, 数字问题=bad_n, 引用问题=bad_c, 晚于分析日期=later)
    (OUT / code / "check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1)); return out


if __name__ == "__main__":
    codes = sys.argv[1:]
    if codes[0] == "--run": OUT, codes = ROOT / "data/equity/runs" / codes[1], codes[2:]
    for c in codes:
        o = check(c); print("####", c, {k: v for k, v in o.items() if not k.endswith("问题") and k != "晚于分析日期"}, "数字问题", len(o["数字问题"]), "引用问题", len(o["引用问题"]), "晚于", o["晚于分析日期"])
        for x in sorted(o["数字问题"], key=lambda x: x["种类"]): print("N", x["种类"], x["部分"], x["数字"], x["引用"], x["别的块里有"], "|", x["原句"][:260])
        for x in o["引用问题"]: print("C", x["引用"], x["问题"], "|", x["原句"][:160])
