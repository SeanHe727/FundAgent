import logging
import math
import pathlib
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from investment_agent import config
from investment_agent.disclosure import Store
from investment_agent.nav_checks import jumps, nav_checks, peer_growth


def days(n): return [d.date().isoformat() for d in pd.bdate_range("2024-01-02", periods=n)]


def store(returns, peers=()):
    ds = days(len(returns) + 1); s = Store(); s.set_calendar([*ds, *(d.date().isoformat() for d in pd.bdate_range(ds[-1], periods=5))])
    def put(dataset, fund, rs, key):
        v = 1.0
        for d, r in zip(ds, [0.0, *rs]): v *= 1 + r; s.add(dataset, fund, d, "", key(v), d, "assumed")
    put("nav", "F", returns, lambda v: {"单位净值": v})
    for i, rs in enumerate(peers): s.add("peer_member", "F", ds[0], f"P{i}", {}, ds[0], "assumed"); put("peer_nav", f"P{i}", rs, lambda v: {"nav": v, "acc": v})
    return s, ds


CALM = [0.001, -0.001] * 170


def test_jump_threshold_excludes_the_day_itself():
    r = CALM[:]; r[300] = -0.0031; sd = pd.Series(r[240:300]).std(); assert 3 * sd < 0.0031 < 3 * pd.Series(r[241:301]).std()
    out, judged = jumps(list(zip(range(340), r))); assert [x["day"] for x in out] == [300] and judged == 280


def test_large_rise_is_not_a_jump(): r = CALM[:]; r[300] = 0.05; assert jumps(list(enumerate(r)))[0] == []


def test_fund_specific_fall_against_peers():
    r = CALM[:]; r[300] = -0.02; s, ds = store(r, [CALM] * 6); x = nav_checks(s, "F", pd.bdate_range(ds[-1], periods=2)[1].date().isoformat())
    assert x["worst_days"][0]["day"] == ds[301] and x["worst_days"][0]["value"] == pytest.approx(-0.02) and x["worst_days"][0]["peer_median"] == pytest.approx(0.001)
    assert x["jump_count"] == 1 and x["peers"]["median"]["jump_count"] == 0 and x["peers"]["worse_than_fund"]["max_drawdown"] == 0 and x["peers"]["used"] == 6


def test_too_few_or_incomplete_peers_give_no_median():
    s, ds = store(CALM, [CALM] * 5); day = pd.bdate_range(ds[-1], periods=2)[1].date().isoformat(); assert nav_checks(s, "F", day)["peers"]["status"] == "ok"
    s.db.execute("DELETE FROM records WHERE dataset='peer_nav' AND fund='P0' AND report_date=?", (ds[250],))
    p = nav_checks(s, "F", day)["peers"]; assert p["status"] == "missing" and (p["used"], p["skipped"]) == (4, 1)


def test_future_fall_is_invisible():
    r = CALM[:]; r[-1] = -0.05; s, ds = store(r); assert nav_checks(s, "F", ds[-1])["worst_day"] == pytest.approx(-0.001)


def test_peer_dividend_is_not_a_fall(): assert peer_growth([("a", 1.10, 1.50), ("b", 1.00, 1.50)]) == [("b", pytest.approx(1.0))]


# ---- key reading: made-up values only ----
FAKE = "made-up-test-value"


def test_env_wins_over_file(tmp_path, monkeypatch):
    f = tmp_path / ".env"; f.write_text(f"# note\nOTHER=1\nexport DEEPSEEK_API_KEY = \"{FAKE}\"  \n"); monkeypatch.delenv(config.NAME, raising=False)
    assert config.deepseek_api_key(f).get_secret_value() == FAKE
    monkeypatch.setenv(config.NAME, "from-environment"); assert config.deepseek_api_key(f).get_secret_value() == "from-environment"


def test_key_never_shows(tmp_path, monkeypatch, caplog, capsys):
    f = tmp_path / ".env"; f.write_text(f"DEEPSEEK_API_KEY={FAKE}\n"); monkeypatch.delenv(config.NAME, raising=False); k = config.deepseek_api_key(f)
    with caplog.at_level(logging.DEBUG): logging.info("%s %r", k, k); print(k, repr(k), f"{k}")
    assert FAKE not in caplog.text + capsys.readouterr().out
    f.write_text(f"DEEPSEEK_API_KEY={FAKE} x\n")
    with pytest.raises(config.MissingKey) as e: config.deepseek_api_key(f)
    assert FAKE not in str(e.value)


def test_missing_key(tmp_path, monkeypatch):
    monkeypatch.delenv(config.NAME, raising=False)
    with pytest.raises(config.MissingKey): config.deepseek_api_key(tmp_path / ".env")


def test_the_two_keys_are_kept_apart(tmp_path, monkeypatch):
    f = tmp_path / ".env"; f.write_text(f"DEEPSEEK_API_KEY=other\nOPENAI_API_KEY={FAKE}\n"); [monkeypatch.delenv(n, raising=False) for n in (config.NAME, config.OPENAI)]
    assert config.openai_api_key(f).get_secret_value() == FAKE and config.deepseek_api_key(f).get_secret_value() == "other"
    f.write_text("DEEPSEEK_API_KEY=other\n")
    with pytest.raises(config.MissingKey, match="OPENAI_API_KEY"): config.openai_api_key(f)


def test_env_file_is_ignored_by_git(): assert ".env" in (ROOT / ".gitignore").read_text().splitlines()


# ---- calibration arithmetic ----
def test_calibration_windows_and_holes():
    import calibrate as c
    s = pd.Series([100, 120, 90, 121.0], index=pd.to_datetime(["2020-01-31", "2020-02-28", "2020-03-31", "2020-04-30"])); v, a, b, r = c.mdd(s)
    assert v == pytest.approx(-0.25) and (a.month, b.month, r.month) == (2, 3, 4)
    d = pd.Series(range(100, 160), index=pd.bdate_range("2021-01-01", periods=60), dtype=float); assert math.isnan(c.value_at(d, ["2021-06-01"]).iloc[0]) and c.value_at(d, ["2021-01-02"]).iloc[0] == 100


def test_replay_rebalances_monthly():
    import calibrate as c
    i = pd.to_datetime(["2020-01-01", "2020-01-31", "2020-02-28"]); a = pd.Series([1, 1, 1.0], index=i); b = pd.Series([1, 2, 1.0], index=i)
    assert c.replay([0.5, 0.5], [a, b]).tolist() == [1.0, 1.5, 1.125]          # 0.75 + 0.75 after rebalancing, then b halves
