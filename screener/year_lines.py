"""Year by year in the two wilder bands, all on one footing (20 a band, 4 changes a month, after fees). screener/.venv/bin/python -W ignore -m screener.year_lines"""
import pandas as pd
from .calm_table import mon, net

WAY = {"随机选": [f"随机{s}_高_全部" for s in range(20)], "四路融合": ["X01_高_全部"], "公司规模前20家": [f"随机{s}_高_规模" for s in range(20)], "下跌捕获率": ["高分_下跌捕获率"]}


def lines():
    m = {k: pd.concat([pd.concat([mon(net(f"{t}_{n}")).loc[a:b] for n in N], axis=1).mean(axis=1) for t, a, b in (("前", "2016", "2018-11"), ("后", "2019", "2025-11"))]) for k, N in WAY.items()}; return pd.DataFrame(m)


if __name__ == "__main__":
    M = lines(); Y = (1 + M).groupby(M.index.year).prod() - 1; pd.options.display.unicode.east_asian_width = True; print((Y * 100).round(1).to_string()); L = M.loc["2019":]
    for n, out in (("2019 on", []), ("without 2022", [2022]), ("without 2020", [2020]), ("without both", [2020, 2022])): z = L[~L.index.year.isin(out)]; print(n, ((1 + z).prod() ** (12 / len(z)) - 1).mul(100).round(1).to_dict())
    d = Y.sub(Y["随机选"], axis=0).mul(100).round(1); print(d.to_string()); print("years above random", (d > 0).sum().to_dict(), "sd of the gap", d.std().round(1).to_dict())
