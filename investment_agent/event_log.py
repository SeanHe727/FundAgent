"""Append-only log of every Fund Analyst run: data versions -> calculation -> packet -> answer -> validation -> ... -> result.

One SQLite table; the database itself refuses UPDATE and DELETE. Each event names the event it follows (parent), so any sentence in a report can be traced
back to the files it came from. An event's id is a hash of its content, so recording the same run twice adds nothing. A correction is a new event.
"""
import datetime as dt
import hashlib
import json
import pathlib
import sqlite3

from pydantic import ValidationError

from .fund_analyst_draft import FundAnalysis

KINDS = ("data", "calculation", "packet", "answer", "validation", "result")
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, parent TEXT REFERENCES events(id), run TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN {KINDS}),
  fund TEXT NOT NULL, as_of TEXT NOT NULL, attempt INTEGER, happened_at TEXT, recorded_at TEXT NOT NULL, backfilled INTEGER NOT NULL CHECK (backfilled IN (0, 1)),
  cost_usd REAL, payload TEXT NOT NULL CHECK (json_valid(payload)));
CREATE INDEX IF NOT EXISTS events_run ON events (run, seq);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_replace BEFORE INSERT ON events WHEN EXISTS (SELECT 1 FROM events WHERE id = NEW.id OR seq = NEW.seq) BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END;
"""


def sha(data): return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()
def dump(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)


class EventLog:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30); self.db.executescript(SCHEMA); self.db.execute("PRAGMA foreign_keys = ON")

    def append(self, kind, run, fund, as_of, payload, parent=None, attempt=None, happened_at=None, cost_usd=None, backfilled=False):
        """Add one event and return its id. An identical event is not added again."""
        body = dump(payload); id = sha(dump([kind, run, fund, str(as_of), parent, attempt, happened_at, cost_usd, body]))
        if self.db.execute("SELECT 1 FROM events WHERE id = ?", (id,)).fetchone(): return id
        self.db.execute("INSERT INTO events (id, parent, run, kind, fund, as_of, attempt, happened_at, recorded_at, backfilled, cost_usd, payload) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (id, parent, run, kind, fund, str(as_of), attempt, happened_at, dt.datetime.now(dt.timezone.utc).isoformat(), int(backfilled), cost_usd, body))
        return id

    def runs(self): return {r for r, in self.db.execute("SELECT DISTINCT run FROM events WHERE kind = 'result'")}

    def trace(self, run):
        """The run's events, oldest first, with their payloads."""
        cur = self.db.execute("SELECT * FROM events WHERE run = ? ORDER BY seq", (run,)); names = [c[0] for c in cur.description]
        return [{**(e := dict(zip(names, row))), "payload": json.loads(e["payload"])} for row in cur]

    def record_run(self, folder, data, calculation, prompt, backfilled=False):
        """Log one finished run from its folder in a single transaction. data, calculation and prompt say what was known about them; unknown things are stated, not guessed."""
        folder = pathlib.Path(folder); r = json.loads((folder / "result.json").read_text()); raw = (folder / "packet.json").read_text(); p = json.loads(raw); run = folder.name
        if run in self.runs(): return False
        calls = r["calls"]; started = calls[0]["at"] if calls else None; answers, checks = [], list(r["rule_checks"])
        for c in calls:
            text = ((c["body"].get("choices") or [{}])[0].get("message") or {}).get("content") if c["status"] == 200 else None
            answers.append((c, text, schema_problems(text)))
        fits = [i for i, (_, _, bad) in enumerate(answers) if bad == []]; aligned = len(fits) == len(checks)      # rules are only checked on answers that have the right form
        self.db.execute("BEGIN IMMEDIATE")
        try:
            add = lambda kind, payload, parent, **k: self.append(kind, run, r["fund"], r["as_of"], payload, parent, backfilled=backfilled, **k)
            last = add("data", data, None); last = add("calculation", {**calculation, "facts": len(p["facts"]), "derived_facts": sorted(f["id"] for f in p["facts"] if f.get("basis") == "derived")}, last)
            last = add("packet", {"sha256": sha(raw), "schema_version": p.get("schema_version"), "file": f"runs/{run}/packet.json", "must_use": p.get("must_use", []), "summary_must_use": p.get("summary_must_use", [])}, last)
            for i, (c, text, bad) in enumerate(answers):
                b = c["body"]; at = dict(attempt=i + 1, happened_at=c["at"])
                last = add("answer", {"http_status": c["status"], "requested_model": r["requested_model"], "returned_model": b.get("model"), "fingerprint": b.get("system_fingerprint"), "prompt": prompt, "usage": b.get("usage"), "is_retry": i > 0,
                                      "answer_sha256": sha(text) if text else None, "file": f"runs/{run}/result.json#calls[{i}]"}, last, cost_usd=c["cost_usd"], **at)
                if c["status"] != 200: continue
                rules = checks[fits.index(i)] if aligned and i in fits else None
                last = add("validation", {"passed": rules == [], "form_problems": bad, "rule_problems": rules, **({} if aligned or bad else {"note": "the saved rule checks could not be matched to an attempt"})}, last, **at)
            report = folder / "report.md"
            add("result", {"status": r["status"], "error": r["error"], "attempts": r["attempts"], "retries": max(0, r["attempts"] - 1), "seconds": r["seconds"], "analysis_sha256": sha(dump(r["analysis"])) if r["analysis"] else None,
                           "report_sha256": sha(report.read_bytes()) if report.exists() else None, "file": f"runs/{run}/report.md" if report.exists() else None}, last, happened_at=calls[-1]["at"] if calls else None, cost_usd=r["cost_usd"])
            self.db.execute("COMMIT")
        except BaseException: self.db.execute("ROLLBACK"); raise
        return True


def schema_problems(text):
    """None: there was no answer. []: the answer has the required form."""
    if not text: return None
    try: FundAnalysis.model_validate_json(text[text.find("{"):text.rfind("}") + 1]); return []
    except ValidationError as e: return [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()]
