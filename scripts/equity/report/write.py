"""Write one report per fund with DeepSeek, chapter by chapter, from frozen data only.

    write.py RUN --data VERSION --budget USD [--model NAME] [--effort high|max] [--settle] CODE [...]

Each of the five chapters is written from the opening part of the fund sheet, its own part and the chapters already finished, then checked
by a fresh call that reads the same input and returns only corrections, which the program puts in. The summary, the conclusion and the
rating are written last, from the finished chapters and the red flags, and checked in the same way. Eleven red flags come from the
program; the model judges only R6. A step asks a second time only after a network error, a cut-off or an unreadable answer, or when a
sentence to be corrected is not found. When a check fails, the unchecked text is kept and the report says so.
Keeps everything in data/equity/runs/RUN/CODE/ and never overwrites a report; a run that stopped halfway goes on from the last finished
step. No step starts when it could take the run past the budget. The funds kept for the last check are refused without --settle."""
import argparse, asyncio, datetime as dt, hashlib, json, re, subprocess, sys, time
from pathlib import Path
from typing import Literal
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from investment_agent.model_client import BASE_URL, PRICES, SETTINGS, cost, deepseek_api_key, httpx, AsyncOpenAI, Agent, PromptedOutput, UnexpectedModelBehavior, ModelRetry, OpenAIChatModel, DeepSeekProvider
from pydantic import BaseModel, Field
from check import not_in_sheet

MODEL, RUNS, SKILL = "deepseek-flash", ROOT / "data/equity/runs", ROOT / "skills/fund_analyst"; OUT = RUNS
CALLS = 2      # calls allowed in each step
EFFORT = {"high": 32_000, "max": 64_000}      # how hard the model thinks, and the longest answer allowed; thinking counts as output
SETTING = {**SETTINGS, "max_tokens": EFFORT["high"], "timeout": 900}
BUDGET, TOGETHER = float("inf"), 1      # dollars for the run, and how many funds are written at the same time
CHAPTERS = ("一、它持有什么", "二、业绩怎么样", "三、承担了什么风险", "四、谁在管理", "五、成本有多高")
LENGTH = (1000, 900, 600, 500, 150, 350)      # characters suggested for each chapter and for the conclusion
LIMIT = (1300, 1200, 800, 650, 200, 450)      # beyond this a chapter is only marked as long; nothing is cut
worst_call = lambda: 2 * (40_000 * PRICES[MODEL][1] + SETTING["max_tokens"] * PRICES[MODEL][2]) / 1e6      # dollars for one call at the peak price: a longer input than any so far and the longest answer allowed
IDS = tuple(f"R{i}" for i in range(1, 13)); RATINGS = Literal["值得考虑", "观察", "不建议", "证据不足"]
FLAG = "已公告清盘或终止合同 年报非标准审计意见 经理被立案或严重处罚 人数或净值预警 现任经理不到一年 买的和合同方向不符 改过业绩比较基准 规模一年翻倍 大跌时换经理且接手人经验不足 单个持有人占20%以上 前十大里有ST 限购或暂停申购".split()
NOT_LOOKED = {"结果": "没查到", "依据": "资料里没有经理受处罚的记录，也没有核对过监管网站", "出处": "无"}      # R3


class RedFlag(BaseModel):
    status: Literal["有", "没有", "没查到"]
    evidence: str = Field(description="依据")
    source: str = Field(description="出处")


class Chapter(BaseModel):
    text: str = Field(description="这一章的正文，不写标题")


class Ending(BaseModel):
    summary: str = Field(description="摘要")
    conclusion: str = Field(description="结论的正文，不写标题")
    rating: RATINGS = Field(description="档位")
    main_reasons: list[str] = Field(description="档位的主要原因")
    contract: RedFlag = Field(description="红旗第 6 条：连续两期持仓和合同方向明显不符")


class Correction(BaseModel):
    original: str = Field(description="原句，从原文里逐字抄下")
    revised: str = Field(description="改后，替换原句的完整内容；要删掉就留空")
    evidence: str = Field(description="依据：资料里的原数字或原文，和它在哪一块")
    kind: Literal["数字", "时间段或对象", "概括", "原因", "事实", "漏掉", "前后不一致", "其他"] = Field(description="错误类型")


class ChapterCheck(BaseModel):
    corrections: list[Correction] = Field(description="修改清单；没有错误就是空的")


class EndingCheck(ChapterCheck):
    rating: RATINGS = Field(description="核对后的档位")
    rating_reason: str = Field(description="档位维持或改变的理由，一句话")
    contract: RedFlag | None = Field(description="红旗第 6 条需要改时，写改后的完整内容；不用改就是 null")


def skill_text(*names):
    """The named files of the skill, word for word, each under its own path."""
    return "\n\n".join(f"【文件：{n}】\n{(SKILL / n).read_text().strip()}" for n in names) + "\n"


REFERENCES = [f.relative_to(SKILL).as_posix() for f in sorted((SKILL / "references").glob("*.md"))]
ANSWER = "\n只输出一个 JSON 对象，不写别的内容。它要符合这个格式：\n"
rules = lambda kind, *files: skill_text(*files) + ANSWER + json.dumps(kind.model_json_schema(), ensure_ascii=False)


size = lambda text: len(re.sub(r"〔[^〕]*〕|\s", "", text))      # characters of a text without its sources


def too_long(texts):
    """A line for every chapter, or the conclusion, that is over its limit."""
    return [f"{t[2:] if i < 5 else t} {size(x):,} 字，上限 {LIMIT[i]:,} 字" for i, (t, x) in enumerate(zip((*CHAPTERS, "结论"), texts)) if size(x) > LIMIT[i]]


def finished(chapters):
    """The chapters written so far, for the steps after them."""
    return "\n\n".join(f"【{CHAPTERS[i]}】\n{t}" for i, t in enumerate(chapters))


def material(p, i, chapters):
    """What step i reads: the opening, its own part of the sheet, and the finished chapters. i = 5 is the ending."""
    done = f"\n\n以下是已经写好并核对过的几章。\n\n{finished(chapters)}" if chapters else ""
    return f"以下是资料。\n\n{p['parts']['开头']}\n\n{p['parts']['一二三四五六'[i]]}{done}"


def task(i):
    if i == 5: return f"资料到这里结束。五章都已经写好，现在写报告的摘要、结论、档位和主要原因，并判断红旗第 6 条。只用上面的几章、红旗和开头里的内容，不加新的事实。结论建议 {LENGTH[5]} 字左右，上限 {LIMIT[5]} 字。其余红旗的结果由程序填写，不用重复。"
    before = "前面几章只供对照，说法要和它们一致，内容不用重复。" if i else ""
    return f"资料到这里结束。现在只写第{'一二三四五'[i]}章“{CHAPTERS[i][2:]}”，建议 {LENGTH[i]} 字左右，上限 {LIMIT[i]} 字，不写标题。{before}其他各章、红旗、摘要和结论另外写，这里不写。"


def check_task(i, body, noticed):
    what = "摘要、结论、档位、主要原因和红旗第 6 条" if i == 5 else f"第{'一二三四五'[i]}章“{CHAPTERS[i][2:]}”"
    scope = "" if i == 5 else "其他各章、红旗、摘要、结论和档位不在这一次里，核对说明中和它们有关的几条这次不用管。"
    if i < 5: scope += f"这一章建议 {LENGTH[i]} 字左右，上限 {LIMIT[i]} 字，现在是 {size(body)} 字（不算出处）。" + ("已经超过上限，看看有没有重复或次要的内容可以精简，影响判断的内容留着。" if size(body) > LIMIT[i] else "") + "补充漏掉的内容时，写得简短。"
    found = "\n\n程序先查到的几处：\n" + "\n".join(f"- {x}" for x in noticed) if noticed else ""
    return f"资料到这里结束。现在只核对下面写好的{what}。{scope}\n\n{body}{found}"


def reminders(text, p, i):
    """What a program can see without understanding the text: codes of red flags, the wrong word for he or she, peers without how alike they are, numbers that are not in the sheet."""
    out = []; opening = p["parts"]["开头"]
    if i < 5 and "〔" not in text: out.append("整章都没有注明出处，重要的事实和数字后面要补上")
    if re.search(r"(?<![A-Za-z0-9])R(?:[1-9]|1[0-2])(?![A-Za-z0-9])", text): out.append("正文里有红旗编号")
    title = set(re.findall("先生|女士", "".join(re.findall(r"现任经理：[^\n]*", opening))))
    if len(title) == 1 and re.search(r"(?<!其)他(?!们)" if title == {"女士"} else "她", text): out.append(f"现任经理是{title.pop()}，这里用了另一个称呼，看看指的是谁")
    alike = re.findall(r"相似程度 ([\d.]+) 到 ([\d.]+)", p["parts"]["二"]) if i == 1 else []
    if alike and not any(re.search(rf"(?<![\d.]){re.escape(v)}(?!\d)", text) for ends in alike for v in ends): out.append("没有写最像的基金和它有多像，资料里是：" + "；".join(f"{a} 到 {b}" for a, b in alike))
    seen = p["parts"].values() if i == 5 else (opening, p["parts"]["一二三四五"[i]], *(p["parts"][x] for x in "一二三四五"[:i]))
    return out + [f"资料里没有找到 {n}，或者正负号不对：{s}" for n, s in not_in_sheet(text, "\n".join(seen))]


def correct(texts, corrections):
    """(the texts with the corrections put in, those that could not be). A sentence is replaced only when it stands exactly once."""
    new, left = dict(texts), []
    for c in corrections:
        s = c.original.strip(); at = [k for k, t in new.items() if s and s in t]
        if len(at) != 1 or new[at[0]].count(s) != 1: left.append(c)
        else: new[at[0]] = new[at[0]].replace(s, c.revised.strip())
    return new, left


def ending_texts(e): return {"摘要": e.summary, "结论": e.conclusion, "主要原因": "\n".join(e.main_reasons)}


def ending_body(e):
    f = e.contract; return "\n\n".join([*(f"【{k}】\n{v}" for k, v in ending_texts(e).items()), f"【档位】\n{e.rating}", f"【红旗第 6 条】\n{f.status}；依据：{f.evidence}；出处：{f.source}"])


def corrected_ending(e, check):
    t, left = correct(ending_texts(e), check.corrections)
    return Ending(summary=t["摘要"], conclusion=t["结论"], main_reasons=[x for x in t["主要原因"].split("\n") if x.strip()], rating=check.rating, contract=check.contract or e.contract), left


def tidy_flags(p):
    """The program's red flags, with the evidence and the source as the sheet words them; as they are where the sheet has no such line."""
    out = {}
    for k, v in p["flags"].items():
        m = re.search(rf"(?m)^- {k[1:]}\. [^\n]*?：{re.escape(v['结果'])}。(.*)〔([^〕]*)〕$", p["parts"]["六"]); out[k] = {**v, "依据": m[1], "出处": m[2]} if m else v
    return out


def assemble(p, chapters, e):
    """The whole report. The program's red flags are taken as they are."""
    by_code = {"R3": NOT_LOOKED, **tidy_flags(p), "R6": {"结果": e.contract.status, "依据": e.contract.evidence, "出处": e.contract.source}}
    return dict(summary=e.summary, **{f"chapter{i}": t for i, t in enumerate(chapters, 1)}, red_flags=[dict(id=k, status=by_code[k]["结果"], evidence=by_code[k]["依据"], source=by_code[k]["出处"]) for k in IDS], conclusion=e.conclusion, rating=e.rating, main_reasons=e.main_reasons)


def render(r, p, note=None):
    no_title = lambda s, t: re.sub(rf"\A\s*#*\s*\**{re.escape(t)}\**[^\S\n]*\n", "", s).strip()
    x = [f"# {p['name']}（{p['code']}）分析报告", f"分析日期：{p['day']}　　档位：**{r['rating']}**", *([f"> {note}"] if note else []), "## 摘要", no_title(r["summary"], "摘要")]
    for i, t in enumerate(CHAPTERS, 1): x += [f"## {t}", no_title(r[f"chapter{i}"], t)]
    x += ["## 结论", re.sub(r"\A\s*#+\s*结论[^\n]*\n", "", no_title(r["conclusion"], "结论")).strip()]
    cell = lambda s: s.replace("|", "／").replace("\n", " ")
    x += ["## 红旗检查", "| 编号 | 红旗 | 结果 | 依据 | 出处 |\n| --- | --- | --- | --- | --- |\n" + "\n".join(f"| {f['id']} | {FLAG[int(f['id'][1:]) - 1]} | {f['status']} | {cell(f['evidence'])} | {cell(f['source'])} |" for f in r["red_flags"]), "## 档位的主要原因", "\n".join(f"- {c}" for c in r["main_reasons"])]
    return "\n\n".join(x) + "\n"


plain = lambda s: re.sub(r"\s*〔[^〕]*〕", "", s)


async def write(p, transport=None, key=None):
    code = p["code"]; out = OUT / code; assert not (out / "result.json").exists(), f"{code} already has a report"; assert p.get("parts"), f"{code}: this version of the data has no fund sheet"
    out.mkdir(parents=True, exist_ok=True); old = lambda name, empty: json.loads((out / name).read_text()) if (out / name).exists() else empty
    save = lambda name, x: (out / name).write_text(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, indent=1))
    before = dict(model=MODEL, input=hashlib.sha256(p["text"].encode()).hexdigest(), skill=hashlib.sha256(skill_text("SKILL.md", *REFERENCES, "check.md").encode()).hexdigest(), effort=SETTING["openai_reasoning_effort"])
    assert old("started.json", before) == before, f"{code}: a run started with another model, effort, input or skill cannot go on"
    save("started.json", before); save("input.txt", p["text"]); save("parts.json", p["parts"]); save("skill.txt", skill_text("SKILL.md", *REFERENCES, "check.md")); save("flags_by_code.json", p["flags"])
    calls, steps, errors, now, tries = old("calls.json", []), old("steps.json", {}), [], "", 0

    async def count(request):
        nonlocal tries
        if tries >= CALLS: raise RuntimeError("call limit")
        tries += 1
    async def keep(response):
        await response.aread(); t = dt.datetime.now(dt.timezone.utc); ok = response.status_code == 200; body = json.loads(response.text) if ok else {"error": response.text[:2000]}
        calls.append(dict(step=now, at=t.isoformat(), status=response.status_code, body=body, finish=body["choices"][0]["finish_reason"] if ok else None, cost_usd=cost(MODEL, body["usage"], t) if ok else 0)); save("calls.json", calls)

    began = time.monotonic()
    async with httpx.AsyncClient(transport=transport, event_hooks={"request": [count], "response": [keep]}, timeout=SETTING["timeout"]) as http:
        client = AsyncOpenAI(api_key=key or deepseek_api_key().get_secret_value(), base_url=BASE_URL, http_client=http, max_retries=0)

        async def ask(name, kind, files, text, lost=None):
            """One step: the answer, or None after CALLS tries. lost(answer) gives the sentences to be corrected that are not in the text."""
            nonlocal now, tries
            if name in steps: return kind.model_validate(steps[name])
            now, tries, last = name, 0, None; system = rules(kind, *files); (out / "prompts").mkdir(exist_ok=True); save(f"prompts/{name}.txt", f"{system}\n\n========\n\n{text}")
            agent = Agent(OpenAIChatModel(MODEL, provider=DeepSeekProvider(openai_client=client)), output_type=PromptedOutput(kind, template=False), instructions=system, model_settings=SETTING, retries=1 if lost else 0)

            @agent.output_validator
            def fits(x):
                nonlocal last
                last = x; missing = lost(x) if lost else []
                if missing and tries < CALLS: raise ModelRetry("下面这些原句没有找到，或者不止出现一次。请逐字抄下完整的一句，再重新输出完整的 JSON，其余各条保持不变：\n" + "\n".join(f"- {c.original}" for c in missing))
                return x
            answer = None
            while answer is None and tries < CALLS:
                if spent(OUT) + TOGETHER * CALLS * worst_call() > BUDGET: errors.append(f"{name}: the budget could be passed, not asked"); break
                try: answer = (await agent.run(text)).output
                except Exception as e:
                    errors.append(f"{name}: {type(e).__name__}" + (f": {e}"[:300] if isinstance(e, UnexpectedModelBehavior) else ""))
                    if calls and calls[-1]["status"] in (400, 401, 402, 403, 422): break      # asking again would not help
            answer = answer or last
            if answer: steps[name] = answer.model_dump(); save("steps.json", steps)
            return answer

        firsts, chapters, unchecked, left, noticed, ending, first_ending = [], [], [], [], {}, None, None
        for i, title in enumerate(CHAPTERS):
            files = ("SKILL.md", REFERENCES[i]); text = material(p, i, chapters); draft = await ask(f"{i + 1}_write", Chapter, files, f"{text}\n\n{task(i)}")
            if not draft or not draft.text.strip(): break
            firsts.append(draft.text); noticed[title] = reminders(draft.text, p, i); one = {title: draft.text}
            check = await ask(f"{i + 1}_check", ChapterCheck, (*files, "check.md"), f"{text}\n\n{check_task(i, draft.text, noticed[title])}", lambda c: correct(one, c.corrections)[1])
            fixed, lost = correct(one, check.corrections) if check else (one, []); chapters.append(fixed[title]); left += [dict(part=title, **c.model_dump()) for c in lost]
            if not check: unchecked.append(title)
        if len(chapters) == len(CHAPTERS):
            files = ("SKILL.md", REFERENCES[5]); text = material(p, 5, chapters); first_ending = ending = await ask("6_write", Ending, files, f"{text}\n\n{task(5)}")
        if ending:
            noticed["结论"] = reminders("\n".join(ending_texts(first_ending).values()), p, 5)
            check = await ask("6_check", EndingCheck, (*files, "check.md"), f"{text}\n\n{check_task(5, ending_body(ending), noticed['结论'])}", lambda c: corrected_ending(first_ending, c)[1])
            if check: ending, lost = corrected_ending(ending, check); left += [dict(part="摘要、结论", **c.model_dump()) for c in lost]
            else: unchecked.append("摘要和结论")
    long = too_long([*chapters, ending.conclusion]) if ending else []
    report, first = (assemble(p, chapters, ending), assemble(p, firsts, first_ending)) if ending else (None, None)
    spent_on = lambda c: {k: c["body"].get("usage", {}).get(k) for k in ("prompt_tokens", "prompt_cache_hit_tokens", "completion_tokens")}
    meta = dict(status="ok" if report else "failed", checked=not unchecked, unchecked=unchecked, run=out.parent.name, data=p.get("data"), group=p.get("group"), program=p.get("program"), code=code, name=p["name"], as_of=p["day"], model=MODEL, skill=SKILL.name, skill_sha256=before["skill"], model_settings=SETTING, input_chars={k: len(v) for k, v in p["parts"].items()}, input_changes=p["changes"], errors=errors, calls=[dict(step=c["step"], finish=c["finish"], cost_usd=c["cost_usd"], **spent_on(c)) for c in calls], cost_usd=round(sum(c["cost_usd"] for c in calls), 5), seconds=round(time.monotonic() - began, 1), returned_model=sorted({c["body"].get("model", "") for c in calls}), first_rating=first_ending and first_ending.rating, corrections={k: len(v["corrections"]) for k, v in steps.items() if k.endswith("check")}, not_applied=left, over_length=long, reminders=noticed, report=report, first_report=first)
    save("result.json" if report else "stopped.json", meta)      # without a report the finished steps are kept, and the same command goes on from there
    if report:
        note = "；".join(([f"{'、'.join(unchecked)}没有经过第二遍核对"] if unchecked else []) + ([f"第二遍核对提出的修改里，有 {len(left)} 处没能放进报告，见 result.json"] if left else []) + (["超过建议的上限：" + "，".join(long)] if long else [])) or None
        full = render(report, p, note); save("report_first.md", render(first, p)); save("report_annotated.md", full); save("report_basic.md", plain(full))
    print({k: v for k, v in meta.items() if k not in ("report", "first_report", "calls", "not_applied")}, "rating", report and report["rating"], flush=True); return meta


def spent(folder): return sum(c["cost_usd"] for f in folder.glob("*/calls.json") for c in json.loads(f.read_text()))


async def main(ready, budget, **kw):
    global BUDGET, TOGETHER
    BUDGET, TOGETHER = budget, len(ready); least = spent(OUT) + TOGETHER * CALLS * worst_call()
    if least > budget: raise SystemExit(f"the first step alone could bring the run to {least:.2f} dollars, more than the budget of {budget:.2f}; nothing was sent")
    return await asyncio.gather(*(write(p, **kw) for p in ready))


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("run"); a.add_argument("codes", nargs="+"); a.add_argument("--data", required=True); a.add_argument("--budget", type=float, required=True); a.add_argument("--model", choices=list(PRICES), default=MODEL); a.add_argument("--effort", choices=list(EFFORT), default="high"); a.add_argument("--settle", action="store_true"); a = a.parse_args()
    from freeze import load
    program = subprocess.run(["git", "-C", str(ROOT), "describe", "--always", "--dirty"], capture_output=True, text=True).stdout.strip()
    OUT, MODEL = RUNS / a.run, a.model; SETTING.update(openai_reasoning_effort=a.effort, max_tokens=EFFORT[a.effort]); ready = [load(a.data, c) | {"program": program} for c in a.codes]
    if (kept := [p["code"] for p in ready if p["group"] == "kept"]) and not a.settle: raise SystemExit(f"{kept} are kept for the last check; nothing was sent")
    asyncio.run(main(ready, a.budget))
