import numpy as np, pandas as pd, pytest

from investment_agent.peers import compare, equity_like, similar, standing, table, total_return

DAYS = pd.bdate_range("2024-01-01", "2026-12-21").strftime("%Y-%m-%d"); LAST = DAYS[-1]
rng = np.random.default_rng(3); N = len(DAYS); noise = lambda s: rng.normal(0, s, N)
MARKET, TECH, FOOD = noise(.01), noise(.01), noise(.01)
grow = lambda r: pd.Series((1 + r).cumprod(), DAYS)


@pytest.fixture(scope="module")
def W():
    f = {f"T{i}": grow(MARKET + TECH + noise(.004) + (.002 if i == 0 else 0)) for i in range(25)} | {f"F{i}": grow(MARKET + FOOD + noise(.004)) for i in range(25)}
    f["COPY"] = f["T1"] * (1 + pd.Series(noise(.0002), DAYS)); f["BOND"] = grow((MARKET + TECH) * .1); f["YOUNG"] = grow(MARKET + TECH)["2026-08-01":]; f["GONE"] = grow(MARKET + TECH - .001)[:"2025-06-30"]
    return table(f)


def test_payout_and_split_are_not_losses():
    d = ["1", "2", "3", "4"]; s = total_return(pd.Series([2.0, 1.5, 1.65, 0.825], d), pd.Series([2.0, 2.0, 2.15, 2.15], d))
    assert s.tolist() == pytest.approx([1, 1, 1.1, 1.1])


def test_peers_share_what_the_fund_does_beyond_the_market(W):
    got, left = similar(W, "T1", LAST); names = [c for c, _ in got]
    assert len(names) == 24 and all(c[0] == "T" for c in names) and "T0" in names
    assert left["几乎相同的组合_已去掉"] == ["COPY"] and not {"BOND", "YOUNG", "GONE"} & set(names)


def test_same_manager_is_left_out(W):
    got, left = similar(W, "T1", LAST, exclude=["T2", "T3"]); assert not {"T2", "T3"} & {c for c, _ in got} and left["同一经理_已去掉"] == ["T2", "T3"]


def test_too_few_peers_is_said(W): assert "提醒" in similar(W[["T1", "T2", "T3"] + [f"F{i}" for i in range(25)]], "T1", LAST)[1]


def test_nothing_after_the_day_is_used(W):
    day = "2025-12-19"; changed = W.copy(); changed.loc[changed.index > day] *= 7
    w = {"近1年": "2024-12-20"}; assert standing(W, "T1", day, w) == standing(changed, "T1", day, w) == standing(W[W.index <= day], "T1", day, w)


def test_a_fund_that_ended_later_is_still_there_on_an_earlier_day(W): assert "GONE" in [c for c, _ in similar(W, "T1", "2025-05-30")[0]]


def test_ended_funds_stay_in_the_comparison(W):
    x = compare(W, "T1", [f"T{i}" for i in range(25)] + ["GONE", "YOUNG"], "2025-01-02", LAST)
    assert x["共几只"] == 26 and x["其中中途消失"] == 1      # GONE is in, YOUNG had not started


def test_ranks():
    d = DAYS[-6:]; W = table({"A": pd.Series([1, 1.1, 1.05, 1.1, 1.15, 1.2], d), "B": pd.Series([1, .9, .95, 1, 1, 1.0], d), "C": pd.Series([1, 1.02, 1.05, 1.1, 1.2, 1.3], d)})
    x = compare(W, "A", ["A", "B", "C"], d[1], d[-1])
    assert x["收益%"] == {"本基金": 20, "其他基金的中位数": 15, "名次": 2} and x["最大回撤%"]["名次"] == 2 and x["最大回撤%"]["本基金"] == pytest.approx(-4.55)
    assert compare(W, "B", ["A", "C"], d[1], d[-1])["最大回撤%"]["本基金"] == -10      # a fall on the first day counts


def test_an_impossible_jump_takes_the_fund_out(W):
    X = W.copy(); X.loc[X.index > "2026-06-01", "T5"] *= 1.6; assert "T5" not in [c for c, _ in similar(X, "T1", LAST)[0]]


def test_bond_like_funds_are_not_equity(W): assert "BOND" not in equity_like(W.pct_change(fill_method=None).iloc[-200:])
