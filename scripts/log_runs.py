"""Put finished runs that are not in the event log yet into data/events.sqlite. Usage: log_runs.py [--live] [RUN ...]; without names, every run in runs/.

The data version is checked, not assumed: the packet is built again from the store as it is now. If it comes out the same, the store's hashes are the version the
run used; if not, only what the packet itself says about its sources is recorded.
"""
import datetime as dt, functools, json, sys
from pathlib import Path
from build_packets import ROOT, Store, build
from investment_agent.event_log import EventLog, dump, sha
from investment_agent.fund_analyst_draft import FundPacket
DB, LOG = ROOT / "data/fund_pit.sqlite", ROOT / "data/events.sqlite"
RUN_CODE = ["investment_agent/fund_analyst_draft.py", "investment_agent/model_client.py"]          # checks, rendering and the call itself
CODE = ["investment_agent/" + f for f in ("metrics.py", "risk.py", "nav_checks.py", "holdings.py", "disclosure.py", "quarterly.py", "long_report.py", "ledger.py")] + ["scripts/build_packets.py", "scripts/load_db.py"]
PARTS = {"03-31": ("Q1",), "06-30": ("Q2", "H1"), "09-30": ("Q3",), "12-31": ("Q4", "A")}


@functools.cache
def file_sha(p): return sha(Path(p).read_bytes())


@functools.cache
def rebuilt(fund, as_of):
    try: return json.loads(build(Store(DB), fund, as_of).model_dump_json())
    except (Exception, SystemExit) as e: return f"{type(e).__name__}"


def versions(folder):
    """(data, calculation) of a run."""
    p = json.loads((folder / "packet.json").read_text()); fund, day = p["fund"], p["as_of"]; same = rebuilt(fund, day) == json.loads(FundPacket.model_validate(p).model_dump_json())
    dates = sorted({f["report_date"] for f in p["facts"] if f.get("report_date")}); docs = {}
    for d in dates:
        for part in PARTS.get(d[5:], ()):
            for f in (ROOT / "data/official").glob(f"*_{fund}_{d[:4]}{part}.pdf"): docs[str(f.relative_to(ROOT))] = file_sha(f)
    data = {"sources": sorted({f["source"] for f in p["facts"] if f.get("source")}), "report_dates": dates, "documents": docs, "packet_rebuilds_identically": same}
    if same:
        db = Store(DB).db; rows = db.execute("SELECT dataset, report_date, item, payload, available_at FROM records WHERE fund = ? AND (available_at IS NULL OR available_at <= ?) ORDER BY 1, 2, 3", (fund, day)).fetchall(); sets = {}
        for r in rows: sets.setdefault(r[0], []).append(r)
        data |= {"store_sha256": file_sha(DB), "datasets": {k: {"rows": len(v), "newest": v[-1][1], "sha256": sha(dump(v))} for k, v in sets.items()}}
    else: data["note"] = "the store has changed since this run, so its version then is unknown; the packet itself is kept whole"
    r = json.loads((folder / "result.json").read_text()); began = dt.datetime.fromisoformat(r["calls"][0]["at"]).timestamp() - r["seconds"] if r["calls"] else 0; old = all((ROOT / c).stat().st_mtime < began for c in RUN_CODE)
    calc = {"packet_code": {c: file_sha(ROOT / c) for c in CODE} if same else None, "run_code": {c: file_sha(ROOT / c) for c in RUN_CODE} if old else None}
    if not (same and old): calc["note"] = "null: the code has changed since and its version then was not saved"
    return data, calc


def prompt_of(r):
    v = r.get("prompt_version")
    return {"version": v, "sha256": file_sha(ROOT / f"investment_agent/prompts/fund_analyst_{v}.txt")} if v else {"version": None, "note": "this run did not save its prompt version"}


def log(folders, backfilled=True, path=LOG):
    book = EventLog(path); new = 0
    for f in folders:
        if f.name in book.runs() or not (f / "result.json").exists(): continue
        new += book.record_run(f, *versions(f), prompt_of(json.loads((f / "result.json").read_text())), backfilled=backfilled)
    return new


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x != "--live"]; print("runs added", log([ROOT / "runs" / x for x in a] if a else sorted(p.parent for p in (ROOT / "runs").glob("*/result.json")), "--live" not in sys.argv))
