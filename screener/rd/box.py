"""Runs one script inside the sandbox, then rewrites its result.h5 as a plain table of numbers, so that nothing the script stored is ever unpacked outside the sandbox."""
import os, runpy, sys

if __name__ == "__main__":
    a = sys.argv[1:]; sys.argv = a; sys.path[0] = os.getcwd()
    if a[0] == "-c": exec(a[1], {"__name__": "__main__"}); sys.exit()
    runpy.run_path(a[0], run_name="__main__")
    if os.path.basename(a[0]) == "factor.py" and os.path.exists("result.h5"):
        import numpy as np, pandas as pd
        d = pd.read_hdf("result.h5"); os.remove("result.h5"); d = d.to_frame() if isinstance(d, pd.Series) else d; assert set(d.index.names) == {"datetime", "instrument"}, f"result.h5 must be indexed by datetime and instrument, not {list(d.index.names)}"
        i = pd.MultiIndex.from_arrays([pd.to_datetime(d.index.get_level_values("datetime")).astype("datetime64[ns]"), d.index.get_level_values("instrument").astype(str)], names=["datetime", "instrument"]); d = pd.DataFrame(d.to_numpy(dtype="float64"), index=i, columns=[str(c) for c in d.columns]); d.to_hdf("result.h5", key="data")
