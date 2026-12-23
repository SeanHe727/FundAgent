"""Long index histories for stress calibration -> data/calibration/*.csv."""
from throttled import ak, ROOT
C = ROOT / "data/calibration"; C.mkdir(exist_ok=True)
for code in ("H11025", "H11015", "930609", "930897", "H11023", "930891", "000300", "930892"):
    try:
        d = ak.index_hist_csindex(code, "20021231", "20261221")[["日期", "收盘"]].dropna(); d.columns = ["date", "value"]; d = d.sort_values("date").drop_duplicates("date")
        d.to_csv(C / f"csi_{code}.csv", index=False); gaps = d.date.map(lambda x: x.toordinal()).diff()
        print(code, len(d), d.date.iloc[0], d.date.iloc[-1], "min", d.value.min(), "largest gap", int(gaps.max()), "days ending", d.date[gaps.idxmax()], flush=True)
    except Exception as e: print(code, "FAILED", type(e).__name__, str(e)[:150], flush=True)
