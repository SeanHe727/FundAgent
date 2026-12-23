"""For every saved run: which disclosed holdings of penalised issuers does the run's own packet leave out, by today's matching rule?"""
import json, re
from build_packets import ROOT
from investment_agent.issuers import issued_by

if __name__ == "__main__":
    n = 0
    for d in sorted(p.parent for p in (ROOT / "runs").glob("*/packet.json")):
        f = {x["id"]: x for x in json.loads((d / "packet.json").read_text())["facts"]}; iss = f.get("bond.issuers"); held = f.get("risk.issuers_held")
        if not iss or iss["status"] != "ok" or not held: continue
        code = json.loads((d / "packet.json").read_text())["fund"]; q = json.loads((ROOT / f"data/quarterly/{code}_{held['report_date'][:4]}Q{int(held['report_date'][5:7]) // 3}.json").read_text()); n += 1
        names = [x["name"] for k in ("top_bonds", "stocks") for x in q[k]]; miss = [s for s in names if any(issued_by(c, s) for c in iss["value"].split("、")) and s not in held["value"].split("、")]
        if miss: print(d.name, "left out", miss)
    print("runs checked", n)
