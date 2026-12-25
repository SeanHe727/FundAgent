"""Write one report per fund with DeepSeek, from frozen data only.

    write.py RUN --data VERSION --budget USD [--model NAME] [--settle] CODE [...]

Two passes per fund: the report is written, then checked against the same input by a fresh call that returns only corrections, which the
program puts in. Each pass makes a second call only after a network error, a cut-off or an unreadable answer, or when a sentence to be
corrected is not found in the report. When the check fails the first version is kept and says so. Keeps
everything in data/equity/runs/RUN/CODE/ and never overwrites a report. Nothing is sent when the worst case would pass the budget.
The funds kept for the last check are refused without --settle."""
import argparse, asyncio, datetime as dt, hashlib, json, re, subprocess, sys, time
from pathlib import Path
from typing import Literal
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
from investment_agent.model_client import BASE_URL, PRICES, SETTINGS, cost, deepseek_api_key, httpx, AsyncOpenAI, Agent, PromptedOutput, UnexpectedModelBehavior, ModelRetry, OpenAIChatModel, DeepSeekProvider
from pydantic import BaseModel, Field

MODEL, OUT, CALLS = "deepseek-v4-pro", ROOT / "data/equity/runs", 2      # calls allowed in each pass
SETTING = {**SETTINGS, "max_tokens": 64_000, "timeout": 1800}      # thinking counts as output: with 32,000 some checks ended before a word of the answer was written
worst_call = lambda: 2 * (140_000 * PRICES[MODEL][1] + SETTING["max_tokens"] * PRICES[MODEL][2]) / 1e6      # dollars for one call at the peak price: a longer input than any so far and the longest answer allowed
RUNS = OUT; SKILL = ROOT / "skills/fund_analyst"
CHAPTERS = ("一、它持有什么", "二、业绩怎么样", "三、承担了什么风险", "四、谁在管理", "五、成本有多高")
IDS = tuple(f"R{i}" for i in range(1, 13)); CITED = "Markdown 正文，带〔资料块，日期〕引用"
FLAG = "已公告清盘或终止合同 年报非标准审计意见 经理被立案或严重处罚 人数或净值预警 现任经理不到一年 买的和合同方向不符 改过业绩比较基准 规模一年翻倍 大跌时换经理且接手人经验不足 单个持有人占20%以上 前十大里有ST 限购或暂停申购".split()


class RedFlag(BaseModel):
    id: Literal[IDS]
    status: Literal["有", "没有", "没查到"]
    evidence: str
    source: str


class Report(BaseModel):
    summary: str = Field(description="摘要")
    chapter1: str = Field(description=CHAPTERS[0] + "。" + CITED)
    chapter2: str = Field(description=CHAPTERS[1] + "。" + CITED)
    chapter3: str = Field(description=CHAPTERS[2] + "。" + CITED)
    chapter4: str = Field(description=CHAPTERS[3] + "。" + CITED)
    chapter5: str = Field(description=CHAPTERS[4] + "。" + CITED)
    red_flags: list[RedFlag] = Field(description="R1 到 R12，每条一项")
    conclusion: str = Field(description="结论。" + CITED)
    rating: Literal["值得考虑", "观察", "不建议", "证据不足"] = Field(description="档位")
    main_reasons: list[str] = Field(description="主要原因")


TEXTS = {"摘要": "summary", **{t: f"chapter{i}" for i, t in enumerate(CHAPTERS, 1)}, "结论": "conclusion", "档位的主要原因": "main_reasons"}


class Correction(BaseModel):
    part: Literal[tuple(TEXTS)] = Field(description="在报告的哪一部分")
    original: str = Field(description="原句，从报告里逐字抄下")
    revised: str = Field(description="改后，替换原句的完整内容；要删掉就留空")
    evidence: str = Field(description="依据：资料里的原数字或原文，和它在哪一块")
    kind: Literal["数字", "时间段或对象", "概括", "原因", "事实", "漏掉", "前后不一致", "其他"] = Field(description="错误类型")


class Check(BaseModel):
    corrections: list[Correction] = Field(description="修改清单；没有错误就是空的")
    red_flags: list[RedFlag] = Field(description="需要改的红旗，写改后的完整内容；没有就是空的")
    rating: Literal["值得考虑", "观察", "不建议", "证据不足"] = Field(description="核对后的档位")
    rating_reason: str = Field(description="档位维持或改变的理由，一句话")


def as_text(r):
    """The first version as the checker reads it, every part under its name and word for word."""
    body = lambda k: "\n".join(f"- {x}" for x in v) if isinstance(v := getattr(r, k), list) else v
    return "\n\n".join([*(f"【{t}】\n{body(k)}" for t, k in TEXTS.items()), "【红旗检查】\n" + "\n".join(f"{f.id} {f.status}；依据：{f.evidence}；出处：{f.source}" for f in r.red_flags), f"【档位】\n{r.rating}"])


def reminders(r, text):
    """What a program can see in a report without understanding it, given the input it was written from: codes of red flags in the prose, the wrong word for he or she, and peers without how alike they are."""
    parts = {t: "\n".join(v) if isinstance(v := getattr(r, k), list) else v for t, k in TEXTS.items()}; out = []; where = lambda rx: [t for t, s in parts.items() if re.search(rx, s)]
    if x := where(r"(?<![A-Za-z0-9])R(?:[1-9]|1[0-2])(?![A-Za-z0-9])"): out.append(f"正文里有红旗编号：{'、'.join(x)}")
    title = set(re.findall(r'"称呼":"(先生|女士)"', text))
    if len(title) == 1 and (x := where(r"(?<!其)他(?!们)" if title == {"女士"} else "她")): out.append(f"现任经理是{title.pop()}，这些部分用了另一个称呼，看看指的是谁：{'、'.join(x)}")
    near = text.partition('"和最像的基金比":')[2].partition('"和全部主动股票基金比":')[0]; alike = re.findall(r'"([^"]+)":\{(?:"时间段":"[^"]*",)?"相似度":"([\d.]+) 到 ([\d.]+)"', near); prose = "".join(parts.values())
    if alike and not any(re.search(rf"(?<![\d.]){re.escape(v)}(?!\d)", prose) for _, *ends in alike for v in ends): out.append("没有写最像的基金和它有多像，资料里是：" + "；".join(f"{n} {a} 到 {b}" for n, a, b in alike))
    return out


def correct(r, check):
    """(the report with the corrections put in, those that could not be). A sentence is replaced only when it stands exactly once in its part."""
    new, left = r.model_copy(deep=True), []
    for c in check.corrections:
        k = TEXTS[c.part]; old = getattr(new, k); s = c.original.strip()
        if not s or (old.count(s) if isinstance(old, str) else sum(x.count(s) for x in old)) != 1: left.append(c)
        elif isinstance(old, str): setattr(new, k, old.replace(s, c.revised.strip()))
        else: setattr(new, k, [y for x in old if (y := x.replace(s, c.revised.strip()).strip())])
    flags = {f.id: f for f in check.red_flags}; new.red_flags = [flags.get(f.id, f) for f in new.red_flags]; new.rating = check.rating; return new, left


def skill_text(folder=SKILL):
    """The whole skill in one text: the main file, then its references in order, each under its own path."""
    return "\n\n".join(f"【文件：{f.relative_to(folder).as_posix()}】\n{f.read_text().strip()}" for f in [folder / "SKILL.md", *sorted((folder / "references").glob("*.md"))]) + "\n"


def render(r, p, note=None):
    no_title = lambda s, t: re.sub(rf"\A\s*#*\s*\**{re.escape(t)}\**\s*\n", "", s).strip()
    x = [f"# {p['name']}（{p['code']}）分析报告", f"分析日期：{p['day']}　　档位：**{r.rating}**", *([f"> {note}"] if note else []), "## 摘要", no_title(r.summary, "摘要")]
    for i, t in enumerate(CHAPTERS, 1): x += [f"## {t}", no_title(getattr(r, f"chapter{i}"), t)]
    x += ["## 结论", re.sub(r"\A\s*#+\s*结论[^\n]*\n", "", no_title(r.conclusion, "结论")).strip()]
    cell = lambda s: s.replace("|", "／").replace("\n", " ")
    x += ["## 红旗检查", "| 编号 | 红旗 | 结果 | 依据 | 出处 |\n| --- | --- | --- | --- | --- |\n" + "\n".join(f"| {f.id} | {FLAG[int(f.id[1:]) - 1]} | {f.status} | {cell(f.evidence)} | {cell(f.source)} |" for f in r.red_flags), "## 档位的主要原因", "\n".join(f"- {c}" for c in r.main_reasons)]
    return "\n\n".join(x) + "\n"


plain = lambda s: re.sub(r"\s*〔[^〕]*〕", "", s)


async def write(p, transport=None, key=None):
    code = p["code"]; out = OUT / code; assert not (out / "result.json").exists(), f"{code} already has a report"
    skill = skill_text(); rules = skill + "\n【文件：check.md】\n" + (SKILL / "check.md").read_text(); calls, errors, sent, last = [], [], {"write": 0, "check": 0}, {}; now = "write"
    save = lambda name, x: (out / name).write_text(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, indent=1))
    out.mkdir(parents=True, exist_ok=True); save("input.txt", p["text"]); save("skill.txt", skill); save("skill_check.txt", rules); save("flags_by_code.json", p["flags"])

    async def count(request):
        if sent[now] >= CALLS: raise RuntimeError("call limit")
        sent[now] += 1
    async def keep(response):
        await response.aread(); t = dt.datetime.now(dt.timezone.utc); ok = response.status_code == 200; body = json.loads(response.text) if ok else {"error": response.text[:2000]}
        calls.append(dict(step=now, at=t.isoformat(), status=response.status_code, body=body, finish=body["choices"][0]["finish_reason"] if ok else None, cost_usd=cost(MODEL, body["usage"], t) if ok else 0)); save("calls.json", calls)

    started = time.monotonic()
    async with httpx.AsyncClient(transport=transport, event_hooks={"request": [count], "response": [keep]}, timeout=1800) as http:
        client = AsyncOpenAI(api_key=key or deepseek_api_key().get_secret_value(), base_url=BASE_URL, http_client=http, max_retries=0)
        agent = lambda kind, text, retries: Agent(OpenAIChatModel(MODEL, provider=DeepSeekProvider(openai_client=client)), output_type=PromptedOutput(kind), instructions=text, model_settings=SETTING, retries=retries)

        async def ask(agent, text):
            while sent[now] < CALLS:
                try: return (await agent.run(text)).output
                except Exception as e:
                    errors.append(f"{now}: {type(e).__name__}" + (f": {e}"[:300] if isinstance(e, UnexpectedModelBehavior) else ""))
                    if calls and calls[-1]["status"] in (400, 401, 402, 403, 422): break      # asking again would not help

        first = await ask(agent(Report, skill, 0), p["text"]); report, check, left = first, None, []
        if first:
            now = "check"; save("report_first.md", render(first, p)); checker = agent(Check, rules, 1); noticed = reminders(first, p["text"])

            @checker.output_validator
            def found(c: Check) -> Check:
                last["check"] = c; lost = correct(first, c)[1]
                if lost and sent["check"] < CALLS: raise ModelRetry("下面这些原句在报告的那一部分里没有找到，或者不止出现一次。请从报告里逐字抄下完整的一句，再重新输出完整的 JSON，其余各条保持不变：\n" + "\n".join(f"- {x.part}：{x.original}" for x in lost))
                return c
            check = await ask(checker, f"{p['text']}\n\n以下是需要核对的报告。\n\n{as_text(first)}\n" + ("\n程序先查到的几处：\n" + "\n".join(f"- {x}" for x in noticed) + "\n" if noticed else "")) or last.get("check")
            if check: report, left = correct(first, check)
    dump = lambda x: x and x.model_dump()
    meta = dict(status="ok" if report else "failed", checked=check is not None, run=out.parent.name, data=p.get("data"), group=p.get("group"), program=p.get("program"), code=code, name=p["name"], as_of=p["day"], model=MODEL, skill=SKILL.name, skill_sha256=hashlib.sha256(skill.encode()).hexdigest(), check_sha256=hashlib.sha256(rules.encode()).hexdigest(), model_settings=SETTING, input_chars=len(p["text"]), input_changes=p["changes"], calls=sent, errors=errors, finish=[c["finish"] for c in calls], tokens=[c["body"].get("usage") for c in calls], cost_usd=round(sum(c["cost_usd"] for c in calls), 5), seconds=round(time.monotonic() - started, 1), returned_model=sorted({c["body"].get("model", "") for c in calls}), first_rating=first and first.rating, corrections=len(check.corrections) if check else None, not_applied=[dump(x) for x in left], reminders=[reminders(x, p["text"]) if x else None for x in (first, report)], report=dump(report), first_report=dump(first), check=dump(check))
    save("result.json", meta)
    if report:
        note = "这份报告没有经过第二遍核对。" if not check else f"第二遍核对提出的修改里，有 {len(left)} 处没能放进报告，见 result.json。" if left else None
        full = render(report, p, note); save("report_annotated.md", full); save("report_basic.md", plain(full))
    print({k: v for k, v in meta.items() if k not in ("report", "first_report", "check")}, "rating", report and report.rating, flush=True); return meta


def spent(folder): return sum(json.loads(f.read_text())["cost_usd"] for f in folder.glob("*/result.json"))


async def main(ready, budget, **kw):
    worst = spent(OUT) + len(ready) * 2 * CALLS * worst_call()
    if worst > budget: raise SystemExit(f"could cost up to {worst:.2f} dollars, more than the budget of {budget:.2f}; nothing was sent")
    return await asyncio.gather(*(write(p, **kw) for p in ready))


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("run"); a.add_argument("codes", nargs="+"); a.add_argument("--data", required=True); a.add_argument("--budget", type=float, required=True); a.add_argument("--model", choices=list(PRICES), default=MODEL); a.add_argument("--settle", action="store_true"); a = a.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent)); from freeze import load
    program = subprocess.run(["git", "-C", str(ROOT), "describe", "--always", "--dirty"], capture_output=True, text=True).stdout.strip()
    OUT, MODEL = RUNS / a.run, a.model; ready = [load(a.data, c) | {"program": program} for c in a.codes]
    if (kept := [p["code"] for p in ready if p["group"] == "kept"]) and not a.settle: raise SystemExit(f"{kept} are kept for the last check; nothing was sent")
    asyncio.run(main(ready, a.budget))
