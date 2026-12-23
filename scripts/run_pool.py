"""Analyse the pool funds off-peak, resumable. Usage: run_pool.py PREFIX BUDGET_USD [--also PREFIX ...] CODE [...]  -> runs/PREFIX_CODE/
Runs under an --also prefix count towards the budget and the failures, for a step that was interrupted and goes on under a new name.

Stops starting funds when: the budget could be passed, any request was refused or broke, more than MAX_FAILED analyses failed validation, or runs/STOP exists.
Never starts a fund in, or shortly before, a peak hour; it waits instead. Funds that already have a result are skipped and their cost counts.
"""
import asyncio, datetime as dt, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.fund_analyst_draft import FundPacket
from investment_agent.model_client import analyse_fund, is_peak
from log_runs import log

INVALID = ("OutputRetriesExceeded", "UnexpectedModelBehavior")        # every call answered, but the answer never passed the checks
PARALLEL, GAP, MAX_FAILED = 6, 3, 5
WORST = 0.15                      # dollars one analysis could still cost: three long answers off-peak
MARGIN = dt.timedelta(minutes=12)  # an analysis started now must be able to finish before the peak


def stop_reason(results, running, budget, stop_file=False):
    """Why no further fund may start, or None. results: finished analyses of this step."""
    if stop_file: return "stopped by hand"
    if any(c["status"] != 200 for r in results for c in r["calls"]) or any(r["status"] == "failed" and not str(r["error"]).startswith(INVALID) for r in results): return "a request was refused or broke"
    if (n := sum(r["status"] == "failed" for r in results)) > MAX_FAILED: return f"{n} analyses failed validation"
    if sum(r["cost_usd"] for r in results) + (running + 1) * WORST > budget: return "the budget could be passed"


async def main(prefix, budget, codes, also=()):
    load = lambda x: [json.loads(p.read_text()) for p in (ROOT / "runs").glob(f"{x}_*/result.json")]; before = [r for x in also for r in load(x)]; done = load(prefix); print("already spent", round(sum(r["cost_usd"] for r in before + done), 4), "failed", sum(r["status"] == "failed" for r in before + done), flush=True); have = {r["fund"] for r in done}; todo = [c for c in codes if c not in have]; running = set(); reason = None

    async def one(code):
        text = (ROOT / "data/pool/packets" / f"{code}.json").read_text(); out = ROOT / "runs" / f"{prefix}_{code}"; r = await analyse_fund(FundPacket.model_validate_json(text)); report = r.pop("report")
        out.mkdir(parents=True); (out / "packet.json").write_text(text); (out / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
        if report: (out / "report.md").write_text(report)
        log([out], backfilled=False); done.append(r); print(dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S"), code, r["status"], r["error"] or "", "attempts", r["attempts"], "sec", r["seconds"], "usd", r["cost_usd"], "total", round(sum(x["cost_usd"] for x in before + done), 4), flush=True)

    for code in todo:
        while len(running) >= PARALLEL: running = (await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED))[1]
        while is_peak(now := dt.datetime.now(dt.timezone.utc)) or is_peak(now + MARGIN): await asyncio.sleep(60)
        if reason := stop_reason(before + done, len(running), budget, (ROOT / "runs/STOP").exists()): break
        running.add(asyncio.create_task(one(code))); await asyncio.sleep(GAP)
    if running: await asyncio.wait(running)
    print("finished" if not reason else f"STOPPED: {reason}", len(done), "of", len(codes), flush=True)


if __name__ == "__main__":
    a = sys.argv[3:]; also = []
    while a and a[0] == "--also": also.append(a[1]); a = a[2:]
    asyncio.run(main(sys.argv[1], float(sys.argv[2]), a, also))
