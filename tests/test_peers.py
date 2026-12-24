import pathlib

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


def test_accumulated_value_per_original_share():
    """Split 1:2.5 long ago, so the accumulated value moves 2.5 times as much; one payout of 0.2; then a second split 1:2."""
    n = 400; true = pd.Series((1 + np.random.default_rng(5).normal(0, .012, n)).cumprod()); u, a, times, value, total = [], [], 2.5, 1.6, 5.0; prev = 1.0
    for i, g in enumerate(true):
        old = value; value *= g / prev; total += times * (value - old); prev = g
        if i == 150: value -= .2
        if i == 280: value /= 2; times *= 2
        u.append(round(value, 4)); a.append(round(total, 4))
    s = total_return(pd.Series(u), pd.Series(a)); assert (s / (true / true[0]) - 1).abs().max() < .004


def test_values_that_do_not_fit_are_not_used():
    r = np.random.default_rng(6); u = pd.Series(1 + r.normal(0, .01, 300).cumsum() * .1 + .5); assert total_return(u.round(4), (u * 3 + r.normal(0, .05, 300)).round(4)) is None


def test_peers_share_what_the_fund_does_beyond_the_market(W):
    got, left = similar(W, "T1", LAST, house=["COPY", "T2"]); names = [c for c, _ in got]
    assert len(names) == 24 and all(c[0] == "T" for c in names) and "T0" in names
    assert left["同一公司几乎相同的组合_已去掉"] == ["COPY"] and not {"BOND", "YOUNG", "GONE"} & set(names)


def test_a_near_copy_from_another_company_is_a_true_peer(W): assert similar(W, "T1", LAST)[0][0][0] == "COPY"


def test_same_manager_is_left_out(W):
    got, left = similar(W, "T1", LAST, exclude=["T2", "T3"]); assert not {"T2", "T3"} & {c for c, _ in got} and left["同一经理_已去掉"] == ["T2", "T3"]


def test_long_windows_have_their_own_peers(W):
    """F0 to F9 do what T1 does only since June 2025."""
    turn = "2025-06-02"; X = W.drop(columns="COPY"); r = np.random.default_rng(8)
    for i in range(10): X[f"F{i}"] = grow(MARKET + np.where(np.array(DAYS) < turn, FOOD, TECH) + r.normal(0, .001, N))
    x = standing(X, "T1", LAST, {"近1年": "2025-12-22", "任期": "2024-02-01"}); assert all(c[0] == "F" for c, _ in x["最像的基金"][:10])
    assert x["和最像的基金比"]["近1年"]["相似度"][1] > x["和最像的基金比"]["任期"]["相似度"][1]


def test_a_window_older_than_the_table_is_refused(W):
    with pytest.raises(ValueError): compare(W, "T1", ["T2"], "2020-01-01", LAST)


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


def test_a_quiet_fund_that_must_hold_shares_stays(W): assert "BOND" in equity_like(W.pct_change(fill_method=None).iloc[-200:], ["BOND", "T1", "T2"])


def test_one_share_class_for_each_fund(monkeypatch):
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parents[1] / "scripts/equity")); import compare_peers as P
    U = pd.DataFrame({"代码": list("1234567"), "名称": ["甲混合C", "甲混合A/B", "乙股票D", "乙股票", "丙混合A", "丙混合C", "丁混合C"]})
    assert "".join(P.one_class(U, []).代码) == "2457" and "".join(P.one_class(U, ["6"]).代码) == "2467"


def test_values_after_the_day_are_not_read(monkeypatch, tmp_path):
    import json
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parents[1] / "scripts/equity")); import compare_peers as P
    monkeypatch.setattr(P, "HOME", tmp_path); (tmp_path / "nav").mkdir(); f = tmp_path / "nav/1.json"
    save = lambda n, false: f.write_text(json.dumps({"result": {"data": {"data": [{"fbrq": d + " 00:00:00", "jjjz": str(v), "ljjz": str(v * (3 if d in false else 1))} for d, v in zip(DAYS[:n], W1)]}}}))
    W1 = [round(float(x), 4) for x in grow(MARKET)]; day = DAYS[300]; save(301, ()); first = P.load(day)
    save(len(DAYS), DAYS[301:]); (tmp_path / "table.pkl").unlink(); assert P.load(day).equals(first) and P.growth(f, day).index[-1] == day
