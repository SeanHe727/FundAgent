"""Write one report per fund with DeepSeek. Usage: write.py CODE [...]. One call per fund; a second only after a network error, a cut-off or an unreadable answer. Never rewrites because of content. Keeps everything in data/equity/reports/CODE/ and never overwrites a report."""
import asyncio, datetime as dt, hashlib, json, re, sys, time
from pathlib import Path
from typing import Literal
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
from investment_agent.model_client import BASE_URL, SETTINGS, cost, deepseek_api_key, httpx, AsyncOpenAI, Agent, PromptedOutput, UnexpectedModelBehavior, OpenAIChatModel, DeepSeekProvider
from pydantic import BaseModel, Field

MODEL, OUT, CALLS, BUDGET, WORST = "deepseek-v4-pro", ROOT / "data/equity/reports", 2, 1.0, 0.2; SKILL = ROOT / "skills/fund_analyst"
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


def skill_text(folder=SKILL):
    """The whole skill in one text: the main file, then its references in order, each under its own path."""
    return "\n\n".join(f"【文件：{f.relative_to(folder).as_posix()}】\n{f.read_text().strip()}" for f in [folder / "SKILL.md", *sorted((folder / "references").glob("*.md"))]) + "\n"


def render(r, p):
    no_title = lambda s, t: re.sub(rf"\A\s*#*\s*\**{re.escape(t)}\**\s*\n", "", s).strip()
    x = [f"# {p['name']}（{p['code']}）分析报告", f"分析日期：{p['day']}　　档位：**{r.rating}**", "## 摘要", no_title(r.summary, "摘要")]
    for i, t in enumerate(CHAPTERS, 1): x += [f"## {t}", no_title(getattr(r, f"chapter{i}"), t)]
    x += ["## 结论", no_title(r.conclusion, "结论")]
    cell = lambda s: s.replace("|", "／").replace("\n", " ")
    x += ["## 红旗检查", "| 编号 | 红旗 | 结果 | 依据 | 出处 |\n| --- | --- | --- | --- | --- |\n" + "\n".join(f"| {f.id} | {FLAG[int(f.id[1:]) - 1]} | {f.status} | {cell(f.evidence)} | {cell(f.source)} |" for f in r.red_flags), "## 档位的主要原因", "\n".join(f"- {c}" for c in r.main_reasons)]
    return "\n\n".join(x) + "\n"


plain = lambda s: re.sub(r"\s*〔[^〕]*〕", "", s)


async def write(p, transport=None, key=None):
    code = p["code"]; out = OUT / code; assert not (out / "result.json").exists(), f"{code} already has a report"
    out.mkdir(parents=True, exist_ok=True); (out / "input.txt").write_text(p["text"]); skill = skill_text(); (out / "skill.txt").write_text(skill); (out / "flags_by_code.json").write_text(json.dumps(p["flags"], ensure_ascii=False, indent=1)); calls = []; sent = [0]

    async def count(request):
        if sent[0] >= CALLS: raise RuntimeError("call limit")
        sent[0] += 1
    async def keep(response):
        await response.aread(); t = dt.datetime.now(dt.timezone.utc); ok = response.status_code == 200; body = json.loads(response.text) if ok else {"error": response.text[:2000]}
        calls.append(dict(at=t.isoformat(), status=response.status_code, body=body, finish=body["choices"][0]["finish_reason"] if ok else None, cost_usd=cost(MODEL, body["usage"], t) if ok else 0)); (out / "calls.json").write_text(json.dumps(calls, ensure_ascii=False, indent=1))

    started = time.monotonic(); report, errors = None, []
    async with httpx.AsyncClient(transport=transport, event_hooks={"request": [count], "response": [keep]}, timeout=900) as http:
        client = AsyncOpenAI(api_key=key or deepseek_api_key().get_secret_value(), base_url=BASE_URL, http_client=http, max_retries=0)
        agent = Agent(OpenAIChatModel(MODEL, provider=DeepSeekProvider(openai_client=client)), output_type=PromptedOutput(Report), instructions=skill, model_settings={**SETTINGS, "timeout": 900}, retries=0)
        while report is None and sent[0] < CALLS:
            try: report = (await agent.run(p["text"])).output
            except Exception as e:
                errors.append(type(e).__name__ + (f": {e}"[:300] if isinstance(e, UnexpectedModelBehavior) else ""))
                if calls and calls[-1]["status"] in (400, 401, 402, 403, 422): break      # asking again would not help
    meta = dict(status="ok" if report else "failed", code=code, name=p["name"], as_of=p["day"], model=MODEL, skill=SKILL.name, skill_sha256=hashlib.sha256(skill.encode()).hexdigest(), model_settings=SETTINGS, input_chars=len(p["text"]), input_changes=p["changes"], calls=sent[0], errors=errors, finish=[c["finish"] for c in calls], tokens=[c["body"].get("usage") for c in calls], cost_usd=round(sum(c["cost_usd"] for c in calls), 5), seconds=round(time.monotonic() - started, 1), returned_model=sorted({c["body"].get("model", "") for c in calls}), report=report and report.model_dump())
    (out / "result.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    if report: full = render(report, p); (out / "report_annotated.md").write_text(full); (out / "report_basic.md").write_text(plain(full))
    print({k: v for k, v in meta.items() if k != "report"}, "rating", report and report.rating, flush=True); return meta


async def main(ready):
    spent = sum(json.loads(f.read_text())["cost_usd"] for f in OUT.glob("*/result.json")); assert spent + len(sys.argv[1:]) * CALLS * WORST <= BUDGET + 0.21, f"spent {spent}"
    await asyncio.gather(*(write(p) for p in ready))
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent)); from prepare import prepare
    asyncio.run(main([prepare(c) for c in sys.argv[1:]]))      # prepared first: the price decoder has its own event loop
