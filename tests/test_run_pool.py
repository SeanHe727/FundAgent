import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "scripts"))
from run_pool import stop_reason
def r(status="ok", cost=0.05, call=200, error=None): return dict(status=status, cost_usd=cost, calls=[dict(status=call)], error=error)
BAD = r("failed", error="OutputRetriesExceeded: Exceeded maximum output retries (2)")


def test_limits():
    assert stop_reason([r()] * 10, 5, 6) is None
    assert stop_reason([r(cost=5.3)], 5, 6) == "the budget could be passed"
    assert stop_reason([r("failed", 0, 402, "ModelHTTPError")], 0, 6) == "a request was refused or broke"
    assert stop_reason([r("failed", 0, 200, "APITimeoutError")], 0, 6) == "a request was refused or broke"
    assert stop_reason([BAD] * 5, 0, 6) is None and "6 analyses" in stop_reason([BAD] * 6, 0, 6)
    assert stop_reason([], 0, 6, True) == "stopped by hand"
