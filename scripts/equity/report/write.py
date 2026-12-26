"""Write one report per fund with DeepSeek, OpenAI or MiniMax, chapter by chapter, from frozen data only.

    write.py RUN --data VERSION --budget USD [--model NAME] [--review-effort high|xhigh|max] [--notes | --no-notes | --draft] [--chapters-from RUN | --draft-from RUN] [--settle] CODE [...]

First the model reads the whole sheet once for each of the five chapters and writes notes on it: one after a passage where there is something
to say, and a few lines for the chapter. The program puts them, marked as notes, into a copy of that part; the sheet itself stays word for
word. Each chapter is then written from the opening part of the sheet, its own part with the notes and the chapters already finished; the
summary, the conclusion and the rating are written last, from the chapters and the red flags. Then one fresh call, thinking as hard as the model
can, reads the whole sheet, without the notes, and the whole report and returns only corrections, which the program puts in; corrections that take a warning
away or change the rating are listed in result.json. The red flags come from the program. A step
asks a second time only after a network error, a cut-off or an unreadable answer, or when a sentence to be corrected is not found. When the
review fails, the text is kept as written and the report says so.
With --notes only the notes are written; the same command without it goes on from there. With --no-notes the
chapters are written from the sheet alone and then reviewed. With --draft the chapters and the ending are written
from the sheet alone, without notes and without the review.
With --chapters-from the five chapters are taken as first written in an earlier run on the same data, and only the ending and the review are asked for.
With --draft-from the ending is taken too, so that only the review is asked for, for example from another model.
With --review-effort the review thinks as hard as given instead of the usual for the model; the longest answer allowed stays the same.
Keeps everything in data/equity/runs/RUN/CODE/ and never overwrites a report; a run that stopped halfway goes on from the last finished
step. No step starts when it could take the run past the budget. The funds kept for the last check are refused without --settle."""
import argparse, asyncio, datetime as dt, hashlib, json, re, subprocess, sys, time
from pathlib import Path
from typing import Literal
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from investment_agent.model_client import OPENAI, OPENAI_SETTINGS, PRICES, SETTINGS, cached, connect, cost, peak_price, httpx, Agent, PromptedOutput, UnexpectedModelBehavior, ModelRetry, OpenAIChatModel
from pydantic import BaseModel, Field
from check import not_in_sheet

MODEL, RUNS, SKILL = "deepseek-flash", ROOT / "data/equity/runs", ROOT / "skills/fund_analyst"; OUT = RUNS
CALLS = 2      # calls allowed in each step
EFFORT = {"write": ("high", 32_000), "review": ("max", 96_000)}      # how hard the model thinks, and the longest answer allowed; thinking counts as output
OPENAI_EFFORT = {"write": ("high", 32_000), "review": ("xhigh", 48_000)}      # this interface may refuse "max"; OpenAI's models need far fewer words to think, and each costs more
BUDGET, TOGETHER = float("inf"), 1      # dollars for the run, and how many funds are written at the same time
CHAPTERS = ("一、它持有什么", "二、业绩怎么样", "三、承担了什么风险", "四、谁在管理", "五、成本有多高")
LENGTH = (1000, 900, 600, 500, 150, 350)      # characters suggested for each chapter and for the conclusion
LIMIT = (1300, 1200, 800, 650, 200, 450)      # beyond this a chapter is only marked as long; nothing is cut


REVIEW_EFFORT = None      # set by --review-effort


def effort(kind):
    level, longest = (OPENAI_EFFORT if MODEL in OPENAI else EFFORT)[kind]; return (REVIEW_EFFORT or level if kind == "review" else level), longest


def setting(kind): return {**(OPENAI_SETTINGS if MODEL in OPENAI else SETTINGS), "timeout": 1800, "openai_reasoning_effort": effort(kind)[0], "max_tokens": effort(kind)[1]}


def worst_call(kind="review"):
    """Dollars for the dearest call of this kind: a longer input than any so far and the longest answer allowed, at the peak price if the next hour touches it."""
    t = dt.datetime.now(dt.timezone.utc)
    return (60_000 * PRICES[MODEL][1] + effort(kind)[1] * PRICES[MODEL][2]) / 1e6 * max(peak_price(MODEL, t), peak_price(MODEL, t + dt.timedelta(hours=1)))


RATINGS = Literal["值得考虑", "观察", "不建议", "证据不足"]


class Ending(BaseModel):
    summary: str = Field(description="摘要")
    conclusion: str = Field(description="结论的正文，不写标题")
    rating: RATINGS = Field(description="档位")
    main_reasons: list[str] = Field(description="档位的主要原因")


class Correction(BaseModel):
    part: Literal["摘要", *CHAPTERS, "结论", "主要原因"] = Field(description="原句在哪一部分")
    original: str = Field(description="原句，从原文里逐字抄下")
    revised: str = Field(description="改后，替换原句的完整内容；要删掉就留空")
    evidence: str = Field(description="依据：资料里的原数字或原文，和它在哪一块")
    kind: Literal["数字", "时间段或对象", "概括", "原因", "事实", "漏掉", "前后不一致", "其他"] = Field(description="错误类型")
    warning: str = Field(description="这一条如果删掉或减弱了风险提醒、疑问或不足，写明理由；没有就留空")


class Note(BaseModel):
    number: int = Field(description="批注写在哪一小段后面，填那一段前面的编号")
    text: str = Field(description="批注")


class Notes(BaseModel):
    notes: list[Note] = Field(description="各小段的批注，没有值得说的小段不写")
    summary: list[str] = Field(description="这一章的小结，三到五条")


class Review(BaseModel):
    corrections: list[Correction] = Field(description="修改清单；没有错误就是空的")
    rating: RATINGS = Field(description="检查后的档位")
    rating_reason: str = Field(description="档位维持或改变的理由，一句话")


def skill_text(*names):
    """The named files of the skill, word for word, each under its own path."""
    return "\n\n".join(f"【文件：{n}】\n{(SKILL / n).read_text().strip()}" for n in names) + "\n"


REFERENCES = [f.relative_to(SKILL).as_posix() for f in sorted((SKILL / "references").glob("*.md"))]
ANSWER = "\n只输出一个 JSON 对象，不写别的内容。它要符合这个格式：\n"
rules = lambda kind, *files: skill_text(*files) + ("\n只输出正文。\n" if kind is str else ANSWER + json.dumps(kind.model_json_schema(), ensure_ascii=False))      # a chapter is plain text: a long text inside JSON broke in 7 of 47 answers


size = lambda text: len(re.sub(r"〔[^〕]*〕|\s", "", text))      # characters of a text without its sources


def too_long(texts):
    """A line for every chapter, or the conclusion, that is over its limit."""
    return [f"{t[2:] if i < 5 else t} {size(x):,} 字，上限 {LIMIT[i]:,} 字" for i, (t, x) in enumerate(zip((*CHAPTERS, "结论"), texts)) if size(x) > LIMIT[i]]


def finished(chapters):
    """The chapters written so far, for the steps after them."""
    return "\n\n".join(f"【{CHAPTERS[i]}】\n{t}" for i, t in enumerate(chapters))


def passages(part):
    """The part cut into passages that give it back unchanged when joined with line breaks: a heading, a list item, a paragraph with the table under it, a further table."""
    out, last = [], ""
    for line in part.split("\n"):
        row = line.startswith("|"); new = line.startswith(("#", "- ")) or last.startswith("#") and line.strip() or line.strip() and not last.strip() and not (row and out and not any(x.startswith("|") for x in out[-1]))
        if new or not out: out.append([])
        out[-1].append(line); last = line
    return ["\n".join(x) for x in out]


said_something = lambda x: bool(x.strip()) and not x.startswith("#")      # headings get no number


def numbered(part):
    n = 0; out = []
    for x in passages(part):
        if said_something(x): n += 1; x = f"【{n}】" + ("\n" if x.startswith("|") else "") + x
        out.append(x)
    return "\n".join(out)


def noted(part, notes):
    """The part with every note right after its passage and the lines for the chapter at the end. Without them it is the part, word for word."""
    clean = lambda t: re.sub(r"\s+", " ", t).strip().replace("【", "「").replace("】", "」"); by, n, out = {}, 0, []
    for x in notes.notes:
        if clean(x.text): by.setdefault(x.number, []).append(clean(x.text))
    for x in passages(part):
        if said_something(x):
            n += 1; body = x.rstrip("\n"); x = body + "".join(f"\n【批注】{t}【批注完】" for t in by.get(n, [])) + x[len(body):]
        out.append(x)
    end = "".join(f"\n- {clean(t)}" for t in notes.summary if clean(t))
    return "\n".join(out) + (f"\n【本章小结】{end}\n【小结完】" if end else "")


def note_material(p, i): return "以下是全部资料。\n\n" + "\n\n".join(numbered(p["parts"][k]) if k == "一二三四五"[i] else p["parts"][k] for k in ("开头", *"一二三四五六"))


def note_task(i): return f"资料到这里结束。现在只批注第{'一二三四五'[i]}章“{CHAPTERS[i][2:]}”的资料，也就是标了编号的各小段，再写这一章的小结。编号只用来说明批注放在哪里，批注和小结的文字里不提编号。这一次不写报告。"


def material(p, i, chapters, notes=None):
    """What step i reads: the opening, its own part of the sheet with the notes, and the finished chapters. The fourth chapter also gets the red flags, which are about
    whether the fund can go on. i = 5 is the ending."""
    part = p["parts"]["一二三四五六"[i]]; more = f"\n\n{p['parts']['六']}" if i == 3 else ""; done = f"\n\n以下是已经写好的几章。\n\n{finished(chapters)}" if chapters else ""
    return f"以下是资料。\n\n{p['parts']['开头']}\n\n{noted(part, notes) if notes else part}{more}{done}"


def task(i, notes=False, wrong=()):
    if i == 5: return f"资料到这里结束。五章都已经写好，现在写报告的摘要、结论、档位和主要原因。只用上面的几章、红旗和开头里的内容，不加新的事实。结论建议 {LENGTH[5]} 字左右，上限 {LIMIT[5]} 字。红旗的结果由程序填写，不用重复。"
    before = "前面几章只供对照，说法要和它们一致，内容不用重复。" if i else ""
    if notes: before += "资料里用【批注】和【本章小结】框出来的，是动笔前打的草稿，不是资料。写的时候两边一起看：批注帮你想清楚意思，事实、数字和出处都回到资料里取；批注和资料不一致时，按资料写。正文里不提批注。"
    if wrong: before += f"批注里有几个数字，程序在资料里没有找到，要用之前先回到资料里核对：{'、'.join(wrong)}。"
    return f"资料到这里结束。现在只写第{'一二三四五'[i]}章“{CHAPTERS[i][2:]}”，建议 {LENGTH[i]} 字左右，上限 {LIMIT[i]} 字，不写标题。{before}其他各章、红旗、摘要和结论另外写，这里不写。"


def review_task(texts, e, noticed):
    body = "\n\n".join([*(f"【{k}】\n{v}" for k, v in texts.items()), f"【档位】\n{e.rating}"])
    found = "\n\n程序先查到的几处：\n" + "\n".join(f"- {k}：{x}" for k, v in noticed.items() for x in v) if any(noticed.values()) else ""
    return f"资料到这里结束。现在核对下面写好的整份报告。红旗表由程序填写，不用核对。补充漏掉的内容时，写得简短。\n\n{body}{found}"


def reminders(text, p, i):
    """What a program can see without understanding the text: the wrong word for he or she, peers without how alike they are, numbers that are not in the sheet."""
    out = []; opening = p["parts"]["开头"]
    if i < 5 and "〔" not in text: out.append("整章都没有注明出处，重要的事实和数字后面要补上")
    title = set(re.findall("先生|女士", "".join(re.findall(r"现任经理：[^\n]*", opening))))
    if len(title) == 1 and re.search(r"(?<!其)他(?!们)" if title == {"女士"} else "她", text): out.append(f"现任经理是{title.pop()}，这里用了另一个称呼，看看指的是谁")
    alike = re.findall(r"相似程度 ([\d.]+) 到 ([\d.]+)", p["parts"]["二"]) if i == 1 else []
    if alike and not any(re.search(rf"(?<![\d.]){re.escape(v)}(?!\d)", text) for ends in alike for v in ends): out.append("没有写最像的基金和它有多像，资料里是：" + "；".join(f"{a} 到 {b}" for a, b in alike))
    seen = p["parts"].values() if i == 5 else (opening, p["parts"]["一二三四五"[i]], *(p["parts"][x] for x in "一二三四五"[:i]), *([p["parts"]["六"]] if i == 3 else []))
    return out + [f"资料里没有找到 {n}，或者正负号不对：{s}" for n, s in not_in_sheet(text, "\n".join(seen))]


def correct(texts, corrections):
    """(the texts with the corrections put in, those that could not be). A sentence is replaced only when it stands exactly once in the part named, or else in the whole report."""
    new, left = dict(texts), []
    for c in corrections:
        s = c.original.strip(); at = [k for k in new if s and s in new[k]]; at = [c.part] if c.part in at else at
        if len(at) != 1 or new[at[0]].count(s) != 1: left.append(c)
        else: new[at[0]] = new[at[0]].replace(s, c.revised.strip())
    return new, left


def all_texts(chapters, e): return {"摘要": e.summary, **dict(zip(CHAPTERS, chapters)), "结论": e.conclusion, "主要原因": "\n".join(e.main_reasons)}


def corrected(chapters, e, review):
    """(the chapters, the ending, the corrections that could not be put in)"""
    t, left = correct(all_texts(chapters, e), review.corrections)
    return [t[k] for k in CHAPTERS], Ending(summary=t["摘要"], conclusion=t["结论"], main_reasons=[x for x in t["主要原因"].split("\n") if x.strip()], rating=review.rating), left


DOUBT = ("风险", "不确定", "疑问", "无法判断", "资料不足", "没有资料", "可能")      # words that a warning or a doubt usually has


def to_look_at(e, review, left=()):
    """What a person should see for themselves: warnings, doubts and whole sentences taken away, another rating."""
    softer = lambda c: c.warning.strip() or any(c.revised.count(w) < c.original.count(w) for w in DOUBT)
    out = [dict(what="删掉或减弱了提醒" if softer(c) else "删掉了一句", **c.model_dump()) for c in review.corrections if c not in left and (softer(c) or not c.revised.strip())]
    if review.rating != e.rating: out.append(dict(what=f"档位从{e.rating}改成{review.rating}", why=review.rating_reason))
    return out


def tidy_flags(p):
    """The program's red flags, with the evidence and the source as the sheet words them; as they are where the sheet has no such line."""
    out = {}
    for k, v in p["flags"].items():
        m = re.search(rf"(?m)^- {re.escape(k)}：{re.escape(v['结果'])}。(.*)〔([^〕]*)〕$", p["parts"]["六"]); out[k] = {**v, "依据": m[1], "出处": m[2]} if m else v
    return out


def assemble(p, chapters, e):
    """The whole report. The program's red flags are taken as they are."""
    return dict(summary=e.summary, **{f"chapter{i}": t for i, t in enumerate(chapters, 1)}, red_flags=[dict(id=k, status=v["结果"], evidence=v["依据"], source=v["出处"]) for k, v in tidy_flags(p).items()], conclusion=e.conclusion, rating=e.rating, main_reasons=e.main_reasons)


def render(r, p, note=None):
    no_title = lambda s, t: re.sub(rf"\A\s*#*\s*\**{re.escape(t)}\**[^\S\n]*\n", "", s).strip()
    x = [f"# {p['name']}（{p['code']}）分析报告", f"分析日期：{p['day']}　　档位：**{r['rating']}**", *([f"> {note}"] if note else []), "## 摘要", no_title(r["summary"], "摘要")]
    for i, t in enumerate(CHAPTERS, 1): x += [f"## {t}", no_title(r[f"chapter{i}"], t)]
    x += ["## 结论", re.sub(r"\A\s*#+\s*结论[^\n]*\n", "", no_title(r["conclusion"], "结论")).strip()]
    cell = lambda s: s.replace("|", "／").replace("\n", " ")
    x += ["## 红旗检查", "| 红旗 | 结果 | 依据 | 出处 |\n| --- | --- | --- | --- |\n" + "\n".join(f"| {f['id']} | {f['status']} | {cell(f['evidence'])} | {cell(f['source'])} |" for f in r["red_flags"]), "## 档位的主要原因", "\n".join(f"- {c}" for c in r["main_reasons"])]
    return "\n\n".join(x) + "\n"


plain = lambda s: re.sub(r"\s*〔[^〕]*〕", "", s)


async def write(p, transport=None, key=None, only_notes=False, no_notes=False, draft=False, chapters_from=None, draft_from=None):
    source = chapters_from or draft_from; dearest = "write" if draft else "review"; code = p["code"]; out = OUT / code; assert not (out / "result.json").exists(), f"{code} already has a report"; assert p.get("parts"), f"{code}: this version of the data has no fund sheet"
    out.mkdir(parents=True, exist_ok=True); old = lambda name, empty: json.loads((out / name).read_text()) if (out / name).exists() else empty
    save = lambda name, x: (out / name).write_text(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, indent=1))
    before = dict(model=MODEL, input=hashlib.sha256(p["text"].encode()).hexdigest(), skill=hashlib.sha256(skill_text("SKILL.md", *REFERENCES, "annotate.md", "check.md").encode()).hexdigest(), effort={k: effort(k)[0] for k in EFFORT}) | ({"draft_from" if draft_from else "chapters_from": source} if source else {})
    if source:
        src = OUT.parent / source / code; was = json.loads((src / "started.json").read_text()); before["chapters_model"] = was["model"]
        assert was["input"] == before["input"], f"{code}: the chapters in {source} were written from other data"
    assert old("started.json", before) == before, f"{code}: a run started with another model, effort, input or skill cannot go on"
    if source and not (out / "steps.json").exists():
        made = json.loads((src / "steps.json").read_text()); names = [f"{i + 1}_write" for i in range(len(CHAPTERS) + bool(draft_from))]
        assert all(made.get(n) for n in names), f"{code}: not all chapters are finished in {source}"
        save("steps.json", {n: made[n] for n in names})
    save("started.json", before); save("input.txt", p["text"]); save("parts.json", p["parts"]); save("skill.txt", skill_text("SKILL.md", *REFERENCES, "annotate.md", "check.md")); save("flags_by_code.json", p["flags"])
    calls, steps, errors, now, tries = old("calls.json", []), old("steps.json", {}), [], "", 0

    async def count(request):
        nonlocal tries
        if tries >= CALLS: raise RuntimeError("call limit")
        tries += 1
    async def keep(response):
        await response.aread(); t = dt.datetime.now(dt.timezone.utc); body = json.loads(response.text) if response.status_code == 200 else {}; ok = bool(body.get("choices")); body = body if ok else {"error": response.text[:2000]}      # MiniMax can refuse with status 200
        calls.append(dict(step=now, at=t.isoformat(), status=response.status_code, body=body, finish=body["choices"][0]["finish_reason"] if ok else None, cost_usd=cost(MODEL, body["usage"], t) if ok else 0)); save("calls.json", calls)

    began = time.monotonic()
    async with httpx.AsyncClient(transport=transport, event_hooks={"request": [count], "response": [keep]}, timeout=1800) as http:
        provider = connect(MODEL, http, key)

        async def ask(name, kind, files, text, lost=None):
            """One step: the answer, or None after CALLS tries. lost(answer) gives the sentences to be corrected that are not in the text."""
            nonlocal now, tries
            if name in steps: return steps[name] if kind is str else kind.model_validate(steps[name])
            now, tries, last = name, 0, None; system = rules(kind, *files); (out / "prompts").mkdir(exist_ok=True); save(f"prompts/{name}.txt", f"{system}\n\n========\n\n{text}")
            agent = Agent(OpenAIChatModel(MODEL, provider=provider), output_type=str if kind is str else PromptedOutput(kind, template=False), instructions=system, model_settings=setting("review" if name == "review" else "write"), retries=1 if lost else 0)

            @agent.output_validator
            def fits(x):
                nonlocal last
                last = x; missing = lost(x) if lost else []
                if missing and tries < CALLS: raise ModelRetry("下面这些原句没有找到，或者不止出现一次。请逐字抄下完整的一句，再重新输出完整的 JSON，其余各条保持不变：\n" + "\n".join(f"- {c.original}" for c in missing))
                return x
            answer = None
            while answer is None and tries < CALLS:
                if spent(OUT) + TOGETHER * CALLS * worst_call(dearest) > BUDGET: errors.append(f"{name}: the budget could be passed, not asked"); break
                try:
                    answer = (await agent.run(text)).output
                    if kind is str and calls[-1]["finish"] == "length": answer = None; errors.append(f"{name}: cut off")
                except Exception as e:
                    errors.append(f"{name}: {type(e).__name__}" + (f": {e}"[:300] if isinstance(e, UnexpectedModelBehavior) else ""))
                    if calls and calls[-1]["status"] in (400, 401, 402, 403, 422): break      # asking again would not help
            answer = answer or last
            if answer: steps[name] = answer if kind is str else answer.model_dump(); save("steps.json", steps)
            return answer

        chapters, noticed, ending, review, left = [], {}, None, None, []
        notes = [None] * len(CHAPTERS) if draft or no_notes or source else [await ask(f"{i + 1}_note", Notes, ("SKILL.md", REFERENCES[i], "annotate.md"), f"{note_material(p, i)}\n\n{note_task(i)}") for i in range(len(CHAPTERS))]
        whole = "\n".join(p["parts"].values()); wrong = [list(dict.fromkeys(n for n, _ in not_in_sheet("\n".join([*(x.text for x in y.notes), *y.summary]), whole))) if y else [] for y in notes]
        save("noted.md", "\n\n".join(noted(p["parts"][k], y) if y else p["parts"][k] for k, y in zip("一二三四五", notes)))
        for i in range(0 if only_notes else len(CHAPTERS)):
            text = await ask(f"{i + 1}_write", str, ("SKILL.md", REFERENCES[i]), f"{material(p, i, chapters, notes[i])}\n\n{task(i, bool(notes[i]), wrong[i])}")
            if not text or not text.strip(): break
            chapters.append(text.strip())
        if len(chapters) == len(CHAPTERS): ending = await ask("6_write", Ending, ("SKILL.md", REFERENCES[5]), f"{material(p, 5, chapters)}\n\n{task(5)}")
        firsts, first_ending = chapters, ending
        if ending and draft: noticed = {t: reminders(x, p, i) for i, (t, x) in enumerate(zip(CHAPTERS, chapters))}
        elif ending:
            noticed = {t: reminders(x, p, i) for i, (t, x) in enumerate(zip(CHAPTERS, chapters))} | {"摘要、结论和主要原因": reminders("\n".join((ending.summary, ending.conclusion, *ending.main_reasons)), p, 5)}
            sheet = "\n\n".join(p["parts"][k] for k in ("开头", *"一二三四五六"))
            review = await ask("review", Review, ("SKILL.md", *REFERENCES, "check.md"), f"以下是资料。\n\n{sheet}\n\n{review_task(all_texts(chapters, ending), ending, noticed)}", lambda x: corrected(firsts, first_ending, x)[2])
            if review: chapters, ending, left = corrected(chapters, ending, review)
    long = too_long([*chapters, ending.conclusion]) if ending else []
    report, first = (assemble(p, chapters, ending), assemble(p, firsts, first_ending)) if ending else (None, None)
    spent_on = lambda c: (lambda u: dict(prompt_tokens=u.get("prompt_tokens"), prompt_cache_hit_tokens=cached(u), completion_tokens=u.get("completion_tokens")))(c["body"].get("usage", {}))
    meta = dict(status="ok" if report else "notes" if only_notes else "failed", checked=bool(review), draft=draft, chapters_from=chapters_from, draft_from=draft_from, chapters_model=before.get("chapters_model", MODEL), run=out.parent.name, data=p.get("data"), group=p.get("group"), program=p.get("program"), code=code, name=p["name"], as_of=p["day"], model=MODEL, skill=SKILL.name, skill_sha256=before["skill"], model_settings={k: setting(k) for k in EFFORT}, input_chars={k: len(v) for k, v in p["parts"].items()}, input_changes=p["changes"], errors=errors, calls=[dict(step=c["step"], finish=c["finish"], cost_usd=c["cost_usd"], **spent_on(c)) for c in calls], cost_usd=round(sum(c["cost_usd"] for c in calls), 5), seconds=round(time.monotonic() - began, 1), returned_model=sorted({c["body"].get("model", "") for c in calls}), first_rating=first_ending and first_ending.rating, corrections=len(review.corrections) if review else None, to_look_at=to_look_at(first_ending, review, left) if review else [], not_applied=[c.model_dump() for c in left], over_length=long, reminders=noticed, without_notes=[] if draft or no_notes or source else [t for t, y in zip(CHAPTERS, notes) if not y], numbers_only_in_notes={t: w for t, w in zip(CHAPTERS, wrong) if w}, report=report, first_report=first)
    save("result.json" if report else "stopped.json", meta)      # without a report the finished steps are kept, and the same command goes on from there
    if report:
        note = "；".join(([] if review else ["这份报告没有经过第二遍检查"]) + ([f"第二遍检查提出的修改里，有 {len(left)} 处没能放进报告，见 result.json"] if left else []) + (["超过建议的上限：" + "，".join(long)] if long else [])) or None
        full = render(report, p, note); save("report_first.md", render(first, p)); save("report_annotated.md", full); save("report_basic.md", plain(full))
    print({k: v for k, v in meta.items() if k not in ("report", "first_report", "calls", "not_applied", "to_look_at")}, "rating", report and report["rating"], flush=True); return meta


def spent(folder): return sum(c["cost_usd"] for f in folder.glob("*/calls.json") for c in json.loads(f.read_text()))


async def main(ready, budget, **kw):
    global BUDGET, TOGETHER
    BUDGET, TOGETHER = budget, len(ready); least = spent(OUT) + TOGETHER * CALLS * worst_call("write" if kw.get("draft") else "review")
    if least > budget: raise SystemExit(f"the dearest step alone could bring the run to {least:.2f} dollars, more than the budget of {budget:.2f}; nothing was sent")
    return await asyncio.gather(*(write(p, **kw) for p in ready))


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("run"); a.add_argument("codes", nargs="+"); a.add_argument("--data", required=True); a.add_argument("--budget", type=float, required=True); a.add_argument("--model", choices=list(PRICES), default=MODEL); a.add_argument("--review-effort", choices=["high", "xhigh", "max"]); how = a.add_mutually_exclusive_group(); how.add_argument("--notes", action="store_true"); how.add_argument("--no-notes", action="store_true"); how.add_argument("--draft", action="store_true"); old = a.add_mutually_exclusive_group(); old.add_argument("--chapters-from"); old.add_argument("--draft-from"); a.add_argument("--settle", action="store_true"); a = a.parse_args()
    from freeze import load
    program = subprocess.run(["git", "-C", str(ROOT), "describe", "--always", "--dirty"], capture_output=True, text=True).stdout.strip()
    OUT, MODEL, REVIEW_EFFORT = RUNS / a.run, a.model, a.review_effort; ready = [load(a.data, c) | {"program": program} for c in a.codes]
    if (kept := [p["code"] for p in ready if p["group"] == "kept"]) and not a.settle: raise SystemExit(f"{kept} are kept for the last check; nothing was sent")
    done = asyncio.run(main(ready, a.budget, only_notes=a.notes, no_notes=a.no_notes, draft=a.draft, chapters_from=a.chapters_from, draft_from=a.draft_from))
    if failed := [m["code"] for m in done if m["status"] == "failed"]: raise SystemExit(f"no report for {failed}")
