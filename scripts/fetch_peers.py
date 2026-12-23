"""NAV histories of a fixed random sample of same-type funds (throttled, cached) -> data/peers/{group}.csv, data/peers/members.csv.

Peers are drawn from funds already on the 2023-03-31 rating lists, so nobody is chosen for later success. The type is
the current one: a fund that has since vanished has no type and cannot be drawn, so some survivorship bias remains.
"""
import random, re
import pandas as pd
from throttled import ak, ROOT
N, SEED = 20, 20261222; OUT = ROOT / "data/peers"; OUT.mkdir(exist_ok=True)
u = pd.read_csv(ROOT / "data/universe/fund_universe.csv", dtype=str); u = u[(u.first_seen == "2023-03-31") & u.current_type.notna()]
base = lambda n: re.sub(r"[A-Z]$|[（(].*?[)）]", "", n); u["base"] = u.current_name.map(base); u = u.sort_values("code").drop_duplicates("base")
GROUPS = {"006662": u[u.current_type == "债券型-中短债"], "050027": u[u.current_type == "债券型-长债"], "000171": u[u.current_type == "债券型-混合二级"],
          "100038": u[(u.current_type == "指数型-股票") & u.current_name.str.contains("300") & u.current_name.str.contains("增强")]}
members = []
for fund, g in GROUPS.items():
    own = base(u.loc[u.code == fund, "current_name"].iloc[0]) if (u.code == fund).any() else ""; g = g[(g.code != fund) & (g.base != own)]
    pick = g if len(g) <= N else g.loc[random.Random(SEED).sample(sorted(g.index), N)]; rows = []
    for c, name in zip(pick.code, pick.current_name):
        try:
            a = ak.fund_open_fund_info_em(symbol=c, indicator="单位净值走势")[["净值日期", "单位净值"]]; b = ak.fund_open_fund_info_em(symbol=c, indicator="累计净值走势")
        except Exception as e: members.append((fund, c, name, len(g), f"failed {type(e).__name__}")); print(fund, c, "failed", e, flush=True); continue
        d = a.merge(b, on="净值日期"); d.insert(0, "code", c); rows.append(d); members.append((fund, c, name, len(g), "ok"))
    pd.concat(rows).rename(columns={"净值日期": "date", "单位净值": "nav", "累计净值": "acc"}).to_csv(OUT / f"{fund}.csv", index=False); print(fund, "eligible", len(g), "fetched", len(rows), flush=True)
pd.DataFrame(members, columns=["for_fund", "code", "name", "eligible", "status"]).to_csv(OUT / "members.csv", index=False)
