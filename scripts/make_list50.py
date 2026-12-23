"""The 50 funds (10 per type) as of a day -> data/pool/list50_DAY.csv, data/pool/docs.csv; and five test funds, one per type, drawn at random from those never used before."""
import random, sys
import pandas as pd
from throttled import ROOT
DAY, SEED = "2026-12-21", 20261222; USED = {"006662", "050027", "000171", "100038", "000009"}


def draw(d, seed=SEED): return [random.Random(f"{seed}{k}").choice(sorted(set(g.code) - USED)) for k, g in d.groupby("type", sort=True)]


if __name__ == "__main__":
    d = pd.read_csv(ROOT / f"data/pool/pool100_{DAY}.csv", dtype={"code": str}); d = d[d.control]; n = d.type.value_counts()
    if len(d) != 50 or set(n) != {10}: sys.exit(f"not 10 per type: {n.to_dict()}")
    b = pd.read_csv(ROOT / "data/tables/all_purchase.csv", dtype={"基金代码": str}).set_index("基金代码").reindex(d.code); d = d.assign(site_type=b["基金类型"].values, buy_status=b["申购状态"].values, daily_limit=b["日累计限定金额"].values, test=False); d["buyable"] = d.buy_status.isin(["开放申购", "限大额"]) & (d.daily_limit > 0)          # others stay in the list and are analysed, but cannot be bought
    d.loc[d.code.isin(draw(d)), "test"] = True; d = d.sort_values(["type", "score"]); d.to_csv(ROOT / f"data/pool/list50_{DAY}.csv", index=False); d.sort_values("test", ascending=False)[["code", "name", "type", "test"]].to_csv(ROOT / "data/pool/docs.csv", index=False)
    print(d[["type", "code", "name", "size", "size_basis", "r1", "r3", "dd3", "score", "index", "site_type", "buy_status", "daily_limit", "odd_days", "test"]].to_string(index=False))
