import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from investment_agent.risk import SHOCK_SETS, RiskSettings, level, portfolio_drawdown, replay, risk_view, stress

T = {"L": "low", "M": "medium", "H": "high"}
START = RiskSettings(shocks=SHOCK_SETS["starting_values"])          # round numbers, easy to follow by hand


@pytest.mark.parametrize("dd,want", [(0, "ok"), (-0.0299, "ok"), (-0.03, "warn"), (-0.0499, "warn"), (-0.05, "limit"), (-0.2, "limit")])
def test_levels(dd, want): assert level(dd, RiskSettings()) == want


def test_deposit_does_not_hide_a_loss():
    # 100 -> 110 (peak) -> 104.5 (-5%), then 100 is deposited: value 204.5, still -5%
    r = portfolio_drawdown([("a", 100, 100), ("b", 110, 0), ("c", 104.5, 0), ("d", 204.5, 100)])
    assert r["current"] == pytest.approx(-0.05) and r["flag"] == "limit" and r["peak_day"] == "b"
    r = portfolio_drawdown([("a", 100, 100), ("b", 96, 0), ("c", 101, 0)]); assert (r["flag"], r["worst_flag"]) == ("ok", "warn")


def test_stress_by_hand():
    # 700*-2% + 200*-15% + 100*-40% = -14 -30 -40 = -84 of 1000
    r = stress({"L": 700, "M": 200, "H": 100}, 1000, T, settings=START)
    assert r["loss"] == pytest.approx(-0.084) and r["flag"] == "limit" and r["by_tier"] == pytest.approx({"low": -0.014, "medium": -0.03, "high": -0.04})


def test_orders_cash_and_existing_drawdown():
    # 500 low, 500 cash, buy 100 medium: -10 -15 = -2.5%. On top of -3%: 0.97*0.975-1 = -5.425%
    assert stress({"L": 500}, 1000, T, {"M": 100}, settings=START)["flag"] == "ok"
    r = stress({"L": 500}, 1000, T, {"M": 100}, -0.03, START); assert r["drawdown_after"] == pytest.approx(-0.05425) and r["flag"] == "limit"


def test_unknown_tier_takes_harshest_shock_and_is_flagged():
    r = stress({"X": 100}, 1000, T, settings=START); assert r["loss"] == pytest.approx(-0.04) and r["unknown_tier"] == ["X"]


def test_bad_input():
    for a in (({"L": 100}, 1000, T, {"L": -101}), ({"L": 900}, 1000, T, {"M": 200})):
        with pytest.raises(ValueError): stress(*a)
    with pytest.raises(ValueError): RiskSettings(warn=0.06)


def test_default_shocks_are_the_calibrated_ones():
    # 80% * -3.57% + 20% * -7.09% = -4.274%; 80/15/5: -2.856 -1.0635 -3.4085 = -7.328%
    assert stress({"L": 800, "M": 200}, 1000, T)["loss"] == pytest.approx(-0.04274) and stress({"L": 800, "M": 150, "H": 50}, 1000, T)["loss"] == pytest.approx(-0.07328)


HIST = [("2020-01-02", dict(low=100, medium=100, high=100)), ("2020-01-31", dict(low=100, medium=100, high=200)), ("2020-02-03", dict(low=100, medium=100, high=100))]


def test_replay_by_hand():
    # half low, half high: 1.0 -> 0.5+1.0 = 1.5, rebalanced to 0.75/0.75 in February, high halves -> 1.125: -25%
    r = replay({"low": 0.5, "high": 0.5}, HIST); assert r["loss"] == pytest.approx(-0.25) and (r["peak"], r["trough"]) == ("2020-01-31", "2020-02-03")
    # half high, half cash gives the same path; cash must not be dropped
    assert replay({"high": 0.5}, HIST)["loss"] == pytest.approx(-0.25)
    with pytest.raises(ValueError): replay({"low": 0.7, "high": 0.5}, HIST)


def test_flag_ignores_the_milder_replay():
    calm = [(d, dict(low=100, medium=100, high=100)) for d, _ in HIST]; v = risk_view({"L": 700, "M": 200, "H": 100}, 1000, T, calm)
    assert v["flag"] == "limit" and v["reference"]["loss"] == 0 and v["blocks_orders"] is False
    r = risk_view({"L": 500}, 1000, T, HIST, {"X": 500}); assert r["stress"]["unknown_tier"] == ["X"] and r["reference"]["loss"] == pytest.approx(-0.25)      # unknown counts as high
