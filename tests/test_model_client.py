import asyncio
import datetime as dt
import json
import pathlib

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from investment_agent.fund_analyst_draft import FundPacket
from investment_agent.model_client import analyse_fund, cost, is_peak

E = pathlib.Path(__file__).resolve().parents[1] / "docs/examples/v1"
PACKET = FundPacket.model_validate_json((E / "006662_2025-10-29_packet.json").read_text()); GOOD = (E / "006662_2025-10-29_output_handwritten.json").read_text(); KEY = "sk-" + "not-a-real-key"


def run(*answers, status=200):
    sent = []; queue = list(answers)
    def reply(request):
        sent.append(json.loads(request.content)); text = queue.pop(0)
        return httpx.Response(status, json=dict(id="x", object="chat.completion", created=1, model="m-0813", system_fingerprint="fp", choices=[dict(index=0, finish_reason="stop", message=dict(role="assistant", content=text, reasoning_content="r"))], usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)) if status == 200 else dict(error=text))
    return asyncio.run(analyse_fund(PACKET, api_key=SecretStr(KEY), transport=httpx.MockTransport(reply))), sent


def test_good_answer_first_time():
    r, sent = run(GOOD); b = sent[0]
    assert r["status"] == "ok" and r["attempts"] == 1 and r["returned_models"] == ["m-0813"] and r["report"].startswith("# 基金分析 006662")
    assert not b.get("tools") and b["response_format"] == {"type": "json_object"} and b["thinking"] == {"type": "enabled"} and b["reasoning_effort"] == "high" and b["model"] == "deepseek-v4-pro" and b["max_tokens"] == 32000
    assert KEY not in json.dumps(r, default=str)


def test_rule_and_schema_problems_are_sent_back():
    bad = json.loads(GOOD); bad["summary"][0]["text"] = "收益 5%"; r, sent = run(json.dumps(bad), "{}", GOOD)
    assert r["status"] == "ok" and r["attempts"] == 3 and any("number written" in x for x in r["rule_checks"][0]) and "number written" in sent[1]["messages"][-1]["content"] and len(r["retry_feedback"]) == 2 and "number written" in r["retry_feedback"][0]


def test_a_correction_starts_with_the_whole_first_request():
    r, sent = run("{}", "{}", GOOD); first = sent[0]["messages"]
    assert len(sent) == 3 and all(b["messages"][:len(first)] == first and {**b, "messages": 0} == {**sent[0], "messages": 0} for b in sent[1:]) and sent[2]["messages"][:len(sent[1]["messages"])] == sent[1]["messages"]


def test_fails_after_two_retries():
    r, sent = run("{}", "{}", "{}", GOOD); assert r["status"] == "failed" and len(sent) == 3 and r["analysis"] is None and r["report"] is None


def test_server_error_is_not_retried_and_hides_details():
    r, sent = run("nope", status=500); assert r["status"] == "failed" and len(sent) == 1 and KEY not in json.dumps(r)


@pytest.mark.parametrize("t,peak", [("2026-12-22T01:00", True), ("2026-12-22T04:00", False), ("2026-12-22T09:59", True), ("2026-12-22T10:00", False), ("2026-12-26T02:00", False)])
def test_peak(t, peak): assert is_peak(dt.datetime.fromisoformat(t)) is peak


def test_cost_by_hand():
    u = dict(prompt_tokens=1_000_000, prompt_cache_hit_tokens=400_000, prompt_cache_miss_tokens=600_000, completion_tokens=100_000); off = 0.4 * 0.022 + 0.6 * 0.66 + 0.1 * 1.98
    assert cost("deepseek-v4-pro", u, dt.datetime(2026, 12, 22, 5)) == pytest.approx(off) and cost("deepseek-v4-pro", u, dt.datetime(2026, 12, 22, 2)) == pytest.approx(2 * off)
