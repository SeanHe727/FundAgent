"""Runs only where Qlib is installed: data/screener/qlib_env/bin/python -c "import tests.test_screener_months as t; t.test_every_month_counts_the_same()" (that environment has no pytest)."""
import sys, pathlib
import numpy as np, pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "screener"))


def test_every_month_counts_the_same():
    from matrix_train import SameMonths
    m = pd.to_datetime(["2020-01-31"] * 2 + ["2020-02-28"] * 8); i = pd.MultiIndex.from_arrays([m, [f"OF{k}" for k in range(10)]], names=["datetime", "instrument"]); d = pd.DataFrame(np.ones((10, 2)), i, pd.MultiIndex.from_tuples([("feature", "a"), ("label", "y")]))
    w = SameMonths().reweight(d); assert w.index.equals(i) and abs(w.mean() - 1) < 1e-12 and np.allclose(w.groupby(level=0).sum(), 5)


try: import qlib
except ImportError:
    import pytest; pytest.skip("Qlib is not installed here", allow_module_level=True)
