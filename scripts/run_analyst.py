"""Run the Fund Analyst on saved packets and keep everything. Usage: run_analyst.py NAME=PACKET.json [...]  -> runs/NAME/. Never overwrites a run."""
import asyncio, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.fund_analyst_draft import FundPacket
from investment_agent.model_client import analyse_fund
from log_runs import log


async def one(name, path):
    out = ROOT / "runs" / name; out.mkdir(parents=True); text = Path(path).read_text(); (out / "packet.json").write_text(text)
    r = await analyse_fund(FundPacket.model_validate_json(text)); report = r.pop("report"); (out / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    if report: (out / "report.md").write_text(report)
    log([out], backfilled=False)
    print(name, {k: r[k] for k in ("status", "error", "attempts", "seconds", "cost_usd", "returned_models", "fingerprints")}, "tokens", r["tokens"], "problems", r["rule_checks"], r["retry_feedback"], flush=True)


async def main(): await asyncio.gather(*(one(*a.split("=", 1)) for a in sys.argv[1:]))
asyncio.run(main())
