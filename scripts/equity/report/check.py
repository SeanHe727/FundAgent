"""Check finished reports against the fund sheet saved with them, never the data as it is now. Records only, changes nothing.
Usage: check.py --run RUN CODE [...] -> check.json beside the report. Finds numbers and citations that are not in the sheet; a right number with the wrong meaning is not found."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from signs import UNIT, matches, numbers, sign_fits, tidy
ROOT = Path(__file__).resolve().parents[3]; OUT = ROOT / "data/equity/runs"; CAP = {"不建议": 0, "观察": 1, "值得考虑": 2}; NUM = r"(?<![\d.A-Za-z])-?\d[\d,]*(?:\.\d+)?"
REPORTS = {"Q1": "一季报", "Q2": "二季报", "Q3": "三季报", "Q4": "四季报", "H1": "中报", "FY": "年报"}
SOURCES = "基金档案 基金经理 业绩和风险 持仓 持有的公司 规模和持有人 同类和大盘背景 程序估算 程序计算 基金公告标题 基金报告 基金年度报告 红旗".split()
SKIP = [r"〔[^〕]*〕", r"20\d\d ?[年/-] ?\d{1,2} ?[月/-] ?\d{1,2} ?日?", r"20\d\d ?年? ?(?:Q[1-4]|H[12]|FY)", r"20\d\d ?(?:年|至|到|—|-|~)", r"\d{1,2} ?月(?: ?\d{1,2} ?日)?", r"(?:中证|沪深|国证|上证|科创|创业板|深证|中证A) ?\d+", r"(?<![\u4e00-\u9fffA-Za-z])A ?\d+(?![\d.]| ?[%％])", r"(?<!\d)\d{6}(?!\d)", r"R\d+", r"近 ?\d+ ?[年个]", r"第 ?\d+", r"前 ?\d+ ?(?:大|名|只|家)", r"(?m)^\s*\d+[.、]", r"\d+ ?个?季度", r"[Tt]\+\d"]
PARTS = ("summary", "chapter1", "chapter2", "chapter3", "chapter4", "chapter5", "conclusion", "main_reasons")


def periods(s):
    """Dates and report periods in a citation, as (label, forms to look for in the sheet)."""
    out = [(m[0], ["-".join((m[1], f"{int(m[2]):02d}", f"{int(m[3]):02d}"))]) for m in re.finditer(r"(20\d\d) ?[年/-] ?(\d{1,2}) ?[月/-] ?(\d{1,2})", s)]
    for a, e, names in (("Q1", "03-31", "一季|1 ?季|第一季度|Q1"), ("Q2", "06-30", "二季|第二季度|Q2"), ("H1", "06-30", "中报|半年|中期|上半年|H1"), ("Q3", "09-30", "三季|第三季度|前三季|Q3"), ("Q4", "12-31", "四季|第四季度|Q4"), ("FY", "12-31", "年报|年度报告|全年|FY")):
        out += [(m[0], [f"{m[1]}年{REPORTS[a]}", f"{m[1]} 年{REPORTS[a]}", f"{m[1]}-{e}", *([f"{m[1]} 年上半年"] if a == "H1" else [f"{m[1]} 年全年"] if a == "FY" else [])]) for m in re.finditer(rf"(20\d\d) ?年? ?(?:{names})", s)]
    return out


def sentences(text):
    return [s for para in re.split(r"\n+", text) for s in re.findall(r"[^。！？]*(?:[。！？](?:〔[^〕]*〕)*|$)", para) if s.strip()]


def not_in_sheet(text, sheet):
    """(number, sentence) for every number of the text that the sheet does not have, or has only with the other sign."""
    pool, out = numbers(sheet), []
    for s in sentences(text):
        clean = tidy(s)
        for k in SKIP: clean = re.sub(k, lambda m: "□" * len(m[0]), clean)
        for m in re.finditer(NUM, clean):
            raw = m[0].lstrip("-").replace(",", ""); v = float(raw); u = re.match(r" ?(万亿|千亿|百亿|亿|千万|百万|万)", clean[m.end():]); unit = UNIT[u[1]] if u else 1; digits = len(raw.split(".")[1]) if "." in raw else 0
            same = matches(v, digits, unit, pool) + (matches(v, digits, 1, pool) if unit > 1 else [])
            if not same or not sign_fits(clean, m.start(), m.end(), same): out.append((m[0] + (u[1] if u else ""), s.strip()))
    return out


def check(code):
    folder = OUT / code; read = lambda n: json.loads((folder / n).read_text()); parts, flags, r = read("parts.json"), read("flags_by_code.json"), read("result.json")["report"]; sheet = "\n".join(parts.values()); day = re.search(r"分析日期 (\d{4}-\d\d-\d\d)", parts["开头"])[1]
    text = {k: "\n".join(r[k]) if isinstance(r[k], list) else r[k] for k in PARTS}; bad_n = [dict(部分=k, 数字=n, 原句=s) for k, t in text.items() for n, s in not_in_sheet(t, sheet)]; bad_c, later, cites = [], [], 0
    for k, t in text.items():
        for s in sentences(t):
            for c in re.findall(r"〔([^〕]*)〕", s):
                cites += 1
                if not any(x in c for x in SOURCES): bad_c.append(dict(部分=k, 引用=c, 问题="没有这个资料块", 原句=s.strip()))
                bad_c += [dict(部分=k, 引用=c, 问题=f"资料里没有 {label}", 原句=s.strip()) for label, forms in periods(c) if not any(f in sheet for f in forms)]
            later += [dict(部分=k, 日期=m[0], 原句=s.strip()) for m in re.finditer(r"(20\d\d) ?[年-] ?(\d{1,2}) ?[月-] ?(\d{1,2})", s) if f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" > day]
    f = {x["id"]: x["status"] for x in r["red_flags"]}; on = lambda k: f.get(k) == "有" or flags.get(k, {}).get("结果") == "有"
    cap = 0 if any(map(on, ("R1", "R2", "R3"))) else 1 if any(map(on, ("R4", "R5", "R6"))) else 2; size = {k: len(re.sub(r"〔[^〕]*〕|\s", "", t)) for k, t in text.items()}
    out = dict(档位=r["rating"], 档位超过红旗上限=r["rating"] in CAP and CAP[r["rating"]] > cap, 红旗齐全=[x["id"] for x in r["red_flags"]] == [f"R{i}" for i in range(1, 13)], 和程序查的红旗不同={k: (v["结果"], f.get(k)) for k, v in flags.items() if f.get(k) != v["结果"]}, 空的部分=[k for k, t in text.items() if not t.strip()], 没有出处的章=[k for k, t in text.items() if k.startswith("chapter") and "〔" not in t], 说资料没有的句子=[dict(部分=k, 原句=s.strip()) for k, t in text.items() for s in sentences(t) if re.search("资料(?:里|中)?(?:也)?(?:没有|未|缺)", s)], 正文字数=sum(v for k, v in size.items() if k not in ("summary", "main_reasons")), 各部分字数=size, 摘要句数=len(re.findall("[。！？]", re.sub(r"〔[^〕]*〕", "", r["summary"]))), 查过的引用=cites, 数字问题=bad_n, 引用问题=bad_c, 晚于分析日期=later)
    (folder / "check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1)); return out


if __name__ == "__main__":
    if sys.argv[1:2] != ["--run"]: raise SystemExit(__doc__)
    OUT = OUT / sys.argv[2]
    for c in sys.argv[3:]:
        o = check(c); print("####", c, {k: v for k, v in o.items() if not k.endswith("问题") and k not in ("晚于分析日期", "说资料没有的句子")}, "数字问题", len(o["数字问题"]), "引用问题", len(o["引用问题"]), "晚于", o["晚于分析日期"])
        for x in o["说资料没有的句子"]: print("M", x["部分"], "|", x["原句"][:200])
        for x in o["数字问题"]: print("N", x["部分"], x["数字"], "|", x["原句"][:260])
        for x in o["引用问题"]: print("C", x["引用"], x["问题"], "|", x["原句"][:160])
