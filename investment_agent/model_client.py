"""Thin, replaceable layer between the Fund Analyst and a model. No tools and no web access; every raw response body is kept, never the headers."""
import datetime as dt
import json
import os
import time

os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1"); os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")      # no calls to anyone but the model

import httpx2 as httpx
from openai import AsyncOpenAI
from pydantic_ai import Agent, ModelRetry, PromptedOutput, UnexpectedModelBehavior, capture_run_messages
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.deepseek import DeepSeekProvider

from .config import deepseek_api_key
from .fund_analyst_draft import MAX_RETRIES, PROMPT_VERSION, FundAnalysis, FundPacket, check, prompt, render_report

BASE_URL = "https://api.deepseek.com"
SETTINGS = OpenAIChatModelSettings(max_tokens=32000, timeout=600, openai_reasoning_effort="high", framing_announcement="never", extra_body={"thinking": {"type": "enabled"}})     # temperature has no effect while thinking; "never": the framework's own note would go in front of a correction request and make the provider's prompt cache miss
# US dollars per million tokens (cache hit, cache miss, output) off-peak; peak is double. api-docs.deepseek.com/quick_start/pricing, read 2026-12-24
PRICES = {"deepseek-v4-pro": (0.022, 0.66, 1.98), "deepseek-flash": (0.003, 0.15, 0.6)}


def is_peak(t):
    """01:00-04:00 and 06:00-10:00 UTC, Monday to Friday. Chinese public holidays are not handled, so their cost is overstated."""
    return t.weekday() < 5 and (1 <= t.hour < 4 or 6 <= t.hour < 10)


def cost(model, usage, when):
    hit, miss, out = PRICES[model]; h = usage.get("prompt_cache_hit_tokens", 0); m = usage.get("prompt_cache_miss_tokens", usage["prompt_tokens"] - h)
    return (h * hit + m * miss + usage["completion_tokens"] * out) / 1e6 * (2 if is_peak(when) else 1)


async def analyse_fund(packet: FundPacket, model="deepseek-v4-pro", api_key=None, transport=None) -> dict:
    """One analysis: the first answer plus at most MAX_RETRIES corrections. Returns everything needed to judge it later."""
    calls, checks = [], []

    async def keep(response):
        await response.aread(); t = dt.datetime.now(dt.timezone.utc); body = json.loads(response.text) if response.status_code == 200 else {"error": response.text[:2000]}
        calls.append(dict(at=t.isoformat(), status=response.status_code, body=body, cost_usd=cost(model, body["usage"], t) if "usage" in body else None))

    async with httpx.AsyncClient(transport=transport, event_hooks={"response": [keep]}, timeout=600) as http:
        client = AsyncOpenAI(api_key=(api_key or deepseek_api_key()).get_secret_value(), base_url=BASE_URL, http_client=http, max_retries=0)      # no hidden retries
        agent = Agent(OpenAIChatModel(model, provider=DeepSeekProvider(openai_client=client)), output_type=PromptedOutput(FundAnalysis), instructions=prompt(), model_settings=SETTINGS, retries=MAX_RETRIES)

        @agent.output_validator
        def rules(a: FundAnalysis) -> FundAnalysis:
            bad = check(a, packet); checks.append(bad)
            if bad: raise ModelRetry("请改正以下问题，并重新输出完整的 JSON：\n" + "\n".join(bad))
            return a

        started = time.monotonic(); analysis = error = None
        with capture_run_messages() as messages:
            try: analysis = (await agent.run(packet.model_dump_json())).output
            except UnexpectedModelBehavior as e: error = f"{type(e).__name__}: {e}"
            except Exception as e: error = f"{type(e).__name__}"                # may quote a request, so only its type is kept
        seconds = time.monotonic() - started
    bodies = [c["body"] for c in calls if c["status"] == 200]
    feedback = [p.model_response() if hasattr(p, "model_response") else str(p) for m in messages for p in m.parts if p.part_kind in ("retry-prompt", "retry-feedback")]
    return dict(status="ok" if analysis else "failed", error=error, fund=packet.fund, as_of=str(packet.as_of), requested_model=model, prompt_version=PROMPT_VERSION, returned_models=sorted({b.get("model", "") for b in bodies}), fingerprints=sorted({str(b.get("system_fingerprint")) for b in bodies}),
                attempts=len(calls), rule_checks=checks, retry_feedback=feedback, seconds=round(seconds, 1), tokens=[b["usage"] for b in bodies], cost_usd=round(sum(c["cost_usd"] or 0 for c in calls), 5), calls=calls,
                analysis=analysis and analysis.model_dump(mode="json"), report=analysis and render_report(analysis, packet))
