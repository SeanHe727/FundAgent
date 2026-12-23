import json
import pathlib
import shutil
import sqlite3

import pytest

from investment_agent.event_log import EventLog
RUNS = pathlib.Path(__file__).parents[1] / "runs"
KNOWN = ({"documents": {}}, {"code": None}, {"version": "v3"})


def book(tmp_path, name="20261222_v3b_015502"):
    b = EventLog(tmp_path / "e.sqlite"); assert b.record_run(RUNS / name, *KNOWN, backfilled=True); return b


def test_a_run_becomes_one_unbroken_chain(tmp_path):
    e = book(tmp_path).trace("20261222_v3b_015502")
    assert [x["kind"] for x in e] == ["data", "calculation", "packet", "answer", "validation", "answer", "validation", "result"]
    assert e[0]["parent"] is None and all(b["parent"] == a["id"] for a, b in zip(e, e[1:]))
    assert not e[4]["payload"]["passed"] and len(e[4]["payload"]["rule_problems"]) == 5 and e[6]["payload"]["passed"]
    assert e[5]["payload"]["is_retry"] and e[5]["payload"]["fingerprint"]
    assert round(sum(x["cost_usd"] for x in e if x["kind"] == "answer"), 4) == round(e[-1]["cost_usd"], 4)


def test_nothing_can_be_changed_or_removed(tmp_path):
    b = book(tmp_path)
    for sql in ("UPDATE events SET cost_usd = 0", "DELETE FROM events", "INSERT OR REPLACE INTO events SELECT * FROM events LIMIT 1"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"): b.db.execute(sql)


def test_recording_twice_adds_nothing(tmp_path):
    b = book(tmp_path); n = len(b.trace("20261222_v3b_015502")); assert not b.record_run(RUNS / "20261222_v3b_015502", *KNOWN); assert len(b.trace("20261222_v3b_015502")) == n


def test_refused_request_is_kept(tmp_path):
    e = book(tmp_path, "2026-12-22_not_started_no_balance").trace("2026-12-22_not_started_no_balance")
    assert [x["kind"] for x in e] == ["data", "calculation", "packet", "answer", "result"] and e[3]["payload"]["http_status"] == 402 and e[4]["payload"]["status"] == "failed"


def test_failure_half_way_leaves_nothing(tmp_path):
    d = tmp_path / "broken"; shutil.copytree(RUNS / "20261222_v3b_015502", d); r = json.loads((d / "result.json").read_text()); del r["error"]; (d / "result.json").write_text(json.dumps(r)); b = EventLog(tmp_path / "e.sqlite")
    with pytest.raises(KeyError): b.record_run(d, *KNOWN)
    assert b.trace("broken") == []
