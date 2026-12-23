"""New point-in-time store for active equity funds: data/equity_pit.sqlite, same layout and rules as data/fund_pit.sqlite, which this never opens for writing."""
import sys
from net import ROOT
sys.path.insert(0, str(ROOT))
PATH = ROOT / "data/equity_pit.sqlite"
