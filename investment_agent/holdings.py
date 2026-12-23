"""Holdings fetchers that tell 'no holdings' apart from a broken response (akshare 1.20.88)."""
import akshare as ak
import pandas as pd
from akshare.fund.fund_portfolio_em import _get_fund_archives_data

BOND_COLUMNS = ["序号", "债券代码", "债券名称", "占净值比例", "持仓市值", "季度"]


def bond_holdings(symbol, year):
    """fund_portfolio_bond_hold_em, but an empty year gives an empty table instead of KeyError.

    The empty result is accepted only if the page really has no table; any other failure is raised.
    """
    try:
        return ak.fund_portfolio_bond_hold_em(symbol=symbol, date=str(year))
    except KeyError as err:
        if err.args != ("占净值比例",):
            raise
        content = _get_fund_archives_data(symbol, "zqcc", "ccmx1", {"year": str(year)})["content"]
        if "<table" in content or "<h4" in content:
            raise
        return pd.DataFrame(columns=BOND_COLUMNS)
