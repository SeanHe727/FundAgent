"""Guards against results that look better than they are. Run with screener/.venv; skipped where lightgbm is missing."""
import numpy as np, pandas as pd, pytest
pytest.importorskip("lightgbm")
from screener import features as F, methods as M, panel as P, portfolio as Q, walk as W

MONTHS = pd.date_range("2012-01-31", periods=72, freq="ME")


@pytest.fixture(scope="module")
def world():
    g = np.random.default_rng(3); m = g.normal(.005, .05, 72); R = pd.DataFrame(m[:, None] * g.uniform(.8, 1.2, 400) + g.normal(0, .03, (72, 400)), index=MONTHS, columns=[f"{i:06d}" for i in range(400)])
    R.iloc[:20, :50] = np.nan; R.iloc[50:, 50:60] = np.nan; return R, pd.DataFrame({"hs300": m, "funds": m}, index=MONTHS)


def table(R, I, h=3):
    f = F.features(R, I); ok = F.eligible(f); return F.stack(f, I, ok), F.percentile(F.forward(R, h, []), ok), ok


def test_features_do_not_change_when_the_future_is_removed(world):
    R, I = world; full = F.features(R, I); cut = F.features(R.iloc[:40], I.iloc[:40])
    for k in full: pd.testing.assert_series_equal(full[k].iloc[39], cut[k].iloc[39], check_names=False, obj=k)


def test_training_months_are_complete():
    months = list(MONTHS); assert W.known(months, months[20], 3)[-1] == months[17] and W.known(months, months[2], 3) == []


def test_scores_do_not_change_when_the_future_is_removed(world):
    R, I = world; n = 50; a = table(R, I); b = table(R.iloc[:n], I.iloc[:n]); make = lambda: M.Boost(top=.3, leaves=7, trees=30); t = MONTHS[n - 1]
    x, y = (W.walk(make, q[0], q[1], list(q[1].index), t, t, 3).loc[t] for q in (a, b)); pd.testing.assert_series_equal(x, y)


@pytest.mark.parametrize("make", [lambda: M.Boost(trees=50), lambda: M.Ranker(trees=50), lambda: M.Linear(), lambda: M.Forest(trees=40)])
def test_shuffled_answers_give_chance_and_a_planted_signal_is_found(world, make):
    R, I = world; X, pct, ok = table(R, I); g = np.random.default_rng(5); mixed = pct.apply(lambda r: pd.Series(g.permutation(r.dropna().to_numpy(copy=True)), index=r.dropna().index).reindex(r.index), axis=1)
    run = lambda p: W.hits(W.top(W.walk(make, X, p, list(MONTHS), MONTHS[45], MONTHS[66], 3), 40), p, .5).mean()
    assert abs(run(mixed) - .5) < .06
    seen = X["r6x1"].unstack().reindex(columns=pct.columns); planted = (seen + pd.DataFrame(g.normal(0, .3, seen.shape), index=seen.index, columns=seen.columns)).where(pct.reindex(seen.index).notna()).rank(axis=1, pct=True)
    assert run(planted) > .75


def test_closed_fund_becomes_cash_and_missing_month_has_no_answer():
    R = pd.DataFrame({"a": [.1, .1, np.nan, np.nan], "b": [.1, np.nan, .1, .1]}, index=MONTHS[:4]); f = F.forward(R, 2, ["a"]); assert f.a.iloc[0] == pytest.approx(.1) and np.isnan(f.b.iloc[0])


def test_fees_follow_what_is_traded():
    R = pd.DataFrame(0.0, index=MONTHS[:4], columns=list("abcd")); pick = pd.DataFrame([[1, 1, 0, 0], [1, 1, 0, 0], [0, 1, 1, 0]], index=MONTHS[:3], columns=list("abcd")).astype(bool)
    net, turn = Q.run(pick, R); assert net.tolist() == pytest.approx([-.0015, 0, -.5 * .0065]) and turn.iloc[2] == pytest.approx(.5)


def test_dividend_is_put_back_and_split_is_not_a_loss():
    d = pd.date_range("2020-01-01", periods=5); n = pd.DataFrame({"unit": [1, 1.1, 1.0, 1.0, .5], "acc": [1, 1.1, 1.1, 1.1, .6]}, index=d); r, bad = P.total_return(n); assert r.tolist() == pytest.approx([.1, 0, 0, 0]) and bad == 1


def test_share_classes_are_one_fund(): assert len({P.base(x) for x in ("某某成长混合A", "某某成长混合C", "某某成长混合(LOF)A", "某某成长混合")}) == 1


def test_accumulated_nav_that_moves_faster_after_a_split_is_not_a_dividend():
    g = np.random.default_rng(2); d = pd.date_range("2020-01-01", periods=80); u = (1 + pd.Series(g.normal(0, .01, 80), index=d)).cumprod().round(4); true = u.pct_change().iloc[1:]; acc = 5 + 3.66 * u
    r, bad = P.total_return(pd.DataFrame({"unit": u, "acc": acc})); assert np.allclose(r, true, atol=1e-6) and bad == 0
    paid = u.copy(); paid.iloc[40:] -= .1; r, _ = P.total_return(pd.DataFrame({"unit": paid, "acc": acc})); assert r.iloc[39] == pytest.approx(true.iloc[39], abs=.002)


def test_quarterly_trading_drifts_in_between_and_a_buffer_keeps_what_is_still_good():
    from screener.rebalance import hold
    R = pd.DataFrame(0.0, index=MONTHS[:5], columns=list("abcd")); R.iloc[1, 0] = 1.0; s = pd.DataFrame([[4, 3, 2, 1], [1, 2, 3, 4], [1, 2, 3, 4], [1, 4, 3, 2]], index=MONTHS[:4], columns=list("abcd"), dtype=float)
    net, turn = hold(s, R, k=2, every=3); assert net.iloc[0] == pytest.approx((1 - .0015) * 1.5 - 1) and turn.iloc[1] == turn.iloc[2] == 0 and turn.iloc[3] == pytest.approx(2 / 3 + 0)
    _, t = hold(s, R, k=2, every=1, leave=3); assert t.iloc[1] == pytest.approx(2 / 3) and t.iloc[2] == 0


def test_monthly_rule_agrees_with_the_first_round():
    from screener.rebalance import hold
    g = np.random.default_rng(1); R = pd.DataFrame(g.normal(0, .05, (20, 30)), index=MONTHS[:20], columns=[str(i) for i in range(30)]); s = pd.DataFrame(g.random((19, 30)), index=R.index[:19], columns=R.columns); a, _ = hold(s, R, k=5); b, _ = Q.run(W.top(s, 5), R); assert np.allclose(a, b)


def test_windows_do_not_look_ahead_and_even_grades_find_a_planted_signal(world):
    from screener import task as T
    R, I = world; full, cut = T.window(R, I, 6), T.window(R.iloc[:40], I.iloc[:40], 6)
    for k in full: pd.testing.assert_series_equal(full[k].iloc[39], cut[k].iloc[39], check_names=False, obj=k)
    X, pct, ok = table(R, I); g = np.random.default_rng(5); seen = X["r6x1"].unstack().reindex(columns=pct.columns); planted = (seen + pd.DataFrame(g.normal(0, .3, seen.shape), index=seen.index, columns=seen.columns)).where(pct.reindex(seen.index).notna()).rank(axis=1, pct=True)
    assert W.hits(W.top(W.walk(T.LABELS["四档 每25%"], X, planted, list(MONTHS), MONTHS[45], MONTHS[54], 3), 40), planted, .5).mean() > .75


def test_pool_keeps_a_fund_until_it_falls_out_of_the_wider_list():
    from screener.pool import pool, new_names
    s = pd.DataFrame([[5, 4, 3, 2, 1], [4, 2.5, 5, 3, 1], [1, 2, 5, 4, 3]], index=MONTHS[:3], columns=list("abcde"), dtype=float); M = pool(s, 2, 3)
    assert [set(M.columns[r]) for r in M.values] == [{"a", "c"} if i == 1 else {"a", "b"} if i == 0 else {"c", "d"} for i in range(3)] and new_names(M) == 1


def test_goals_look_only_where_they_should(world):
    from screener import goals as N
    R, I = world; full, cut = N.recent(R, I), N.recent(R.iloc[:40], I.iloc[:40])
    for k in full: pd.testing.assert_series_equal(full[k].iloc[39], cut[k].iloc[39], check_names=False, obj=k)
    r = pd.DataFrame({"a": [0, .1, -.2, .05, -.1]}, index=MONTHS[:5]); m = pd.Series([0, .1, -.1, .1, -.1], index=r.index); L = np.log1p(r)
    assert abs(N.fall(L, 4).a.iloc[0] - (.8 * 1.05 * .9 - 1)) < 1e-9 and N.fall(L, 4).a.iloc[1:].isna().all()
    assert abs(N.capture(L, m, 4, True).a.iloc[0] - (0 - .05) / 2) < 1e-9 and abs(N.capture(L, m, 4, False).a.iloc[0] - (-.1 + 0) / 2) < 1e-9


def test_daily_features_do_not_look_ahead_and_falls_are_measured_forward():
    from screener import daily as Y
    g = np.random.default_rng(3); days = pd.bdate_range("2018-01-01", periods=560); m = pd.Series(g.normal(0, .01, 560), index=days); D = pd.DataFrame(m.values[:, None] * [1, .5, 1.5] + g.normal(0, .004, (560, 3)), index=days, columns=list("abc")); ends = list(pd.Series(days, index=days.to_period("M")).groupby(level=0).max())[:-1]
    full, cut = Y.look(D, m, ends), Y.look(D[:ends[15]], m[:ends[15]], ends[:16])
    for k in full: pd.testing.assert_series_equal(full[k].loc[ends[15]], cut[k].loc[ends[15]], check_names=False, obj=k)
    assert (full["d_beta"].loc[ends[15]] - [1, .5, 1.5]).abs().max() < .1
    z = D * 0; z.loc[ends[5]:, "a"] = 0; inside = days[days.searchsorted(ends[5]) + 3]; z.loc[inside, "a"] = -.2; f = Y.fall(z, ends, 2)
    assert abs(f.a[ends[5]] + .2) < 1e-9 and abs(f.a[ends[4]] + .2) < 1e-9 and f.a[ends[6]] == 0 and f.a[ends[3]] == 0 and f.iloc[-2:].isna().all().all()
    w = pd.DataFrame(False, index=ends, columns=list("abc")); w.loc[ends[14], "b"] = True; assert Y.look(D, m, ends, w)["d_vol"].loc[ends[15]].isna().tolist() == [False, True, False]


def test_style_exposures_are_found_without_looking_ahead():
    from screener import style as Z
    g = np.random.default_rng(4); days = pd.bdate_range("2018-01-01", periods=560); z = pd.DataFrame(g.normal(0, .01, (560, 5)), index=days, columns=["mkt", "mid", "small", "growth", "s86"]); D = pd.DataFrame({"a": z.mkt + .8 * z.growth + .001, "b": z.mkt - .5 * z.small}, index=days) + g.normal(0, .002, (560, 2)); ends = list(pd.Series(days, index=days.to_period("M")).groupby(level=0).max())[:-1]
    full, cut = Z.look(D, z, ends), Z.look(D[:ends[15]], z[:ends[15]], ends[:16])
    for k in full: pd.testing.assert_series_equal(full[k].loc[ends[15]], cut[k].loc[ends[15]], check_names=False, obj=k)
    f = {k: v.loc[ends[15]] for k, v in full.items()}; assert abs(f["x_growth"].a - .8) < .1 and abs(f["x_small"].b + .5) < .1 and abs(f["x_own"].a - .001) < .0005 and f["x_own"].a > f["x_own"].b


def test_dropout_changes_at_most_that_many_and_only_for_better_funds():
    from screener.rebalance import hold
    g = np.random.default_rng(1); c = [f"{i:02d}" for i in range(30)]; R = pd.DataFrame(0.0, index=MONTHS[:12], columns=c); s = pd.DataFrame(g.random((11, 30)), index=R.index[:11], columns=c)
    _, t = hold(s, R, k=10, drop=3); assert t.iloc[1:].max() <= .3 + 1e-9 and t.iloc[1:].min() > 0
    same = pd.DataFrame([s.iloc[0]] * 11, index=s.index); assert hold(same, R, k=10, drop=3)[1].iloc[1:].abs().max() < 1e-12
    gone = s.copy(); gone.iloc[1:, :12] = np.nan; R2 = R.copy(); R2.iloc[2] = np.arange(30) / 10; a = hold(gone, R2, k=10, drop=3)[0]; first = set(s.columns[W.top(s, 10).iloc[0]]); out = sorted(c for c in first if int(c) < 12); assert len(out) > 3          # funds without a score leave in the order of their codes, last first, so a run can be repeated
    kept = [c for c in first if c not in out[-3:]]; new = list(gone.iloc[1].sort_values(ascending=False).index.drop(list(first), errors='ignore')[:3]); assert a.iloc[1] == pytest.approx(R2.iloc[2][kept + new].mean(), abs=8e-3)
    _, both = hold(s, R, k=10, drop=3, leave=20); assert (both <= t + .31).all() and both.sum() < t.sum()


def test_second_layer_and_lists_use_nothing_from_the_future():
    from screener import blend as B
    g = np.random.default_rng(2); c = [f"{i:03d}" for i in range(200)]; m = list(MONTHS[:40]); mk = lambda: pd.DataFrame(g.random((40, 200)), index=m, columns=c); a, b = mk(), mk(); goal = B.place(.8 * a + .2 * b + .3 * mk()); goal.iloc[37:] = np.nan
    s, w = B.learned({"a": a, "b": b}, goal, m, 3, m[15]); late = goal.copy(); late.iloc[28:] = g.random((12, 200)); s2, _ = B.learned({"a": a, "b": b}, late, m, 3, m[15])          # at month 30 only goals up to month 27 were complete
    pd.testing.assert_series_equal(s.loc[m[30]], s2.loc[m[30]]); assert not np.allclose(s.loc[m[36]], s2.loc[m[36]]); assert w.iloc[-1].a > 2 * w.iloc[-1].b > 0
    band = B.bands(b); hard, soft = (W.top(B.arrange(a, band, h), 100) for h in ("hard", "soft")); n = lambda M: pd.concat([(M & (band == k)).sum(axis=1) for k in range(1, 6)], axis=1)
    assert (n(hard) == 20).all().all() and (n(soft) >= 10).all().all() and (soft.sum(axis=1) == 100).all(); best = W.top(a, 50); assert (soft & best).sum().sum() == best.sum().sum()


def test_size_and_managers_are_known_only_after_they_were_published():
    from screener import extra as X
    R = pd.DataFrame(np.random.default_rng(6).normal(0, .04, (60, 3)), index=MONTHS[:60], columns=list("abc")); last = [d for d in pd.date_range(MONTHS[0], MONTHS[59], freq="QE")]
    q = pd.DataFrame([(c, d, 90. - i, np.nan, 8., float(np.exp(1 + .1 * i))) for c in "abc" for i, d in enumerate(last)], columns=["code", "date", "stock", "bond", "cash", "size"]); f = X.size_look(q, R); k = 8; m = R.index[R.index.to_period("M") == last[k].to_period("M")][0]; i = list(R.index).index(m)
    assert f["s_size"].a.iloc[i] == pytest.approx(1 + .1 * (k - 1)) and f["s_size"].a.iloc[i + 1] == pytest.approx(1 + .1 * k)          # the report of a quarter end is used one month later
    assert f["s_flow"].a.iloc[i + 1] == pytest.approx(.1 - np.log1p(R.a.iloc[i - 2:i + 1]).sum()) and X.size_look(q[q.date <= last[k]], R)["s_size"].a.iloc[i + 9:].isna().all()
    D = lambda n, days=0: MONTHS[n] + pd.Timedelta(days=days); t = pd.DataFrame([("a", D(0, 5), D(20, 5), "p1"), ("a", D(20, 6), D(40, 5), "p1 p2"), ("a", D(40, 6), pd.NaT, "p2"), ("b", D(10, 5), pd.NaT, "p1"), ("c", D(0, 5), pd.NaT, "p3")], columns=["code", "start", "end", "ids"]); own = R - .001; size = f["s_size"]
    full = X.manager_look(t, R, own, size); n = 30; old = t[t.start <= R.index[n]].copy(); old.loc[old.end > R.index[n], "end"] = pd.NaT; cut = X.manager_look(old, R.iloc[:n + 1], own.iloc[:n + 1], size.iloc[:n + 1])
    for key in full: pd.testing.assert_series_equal(full[key].iloc[n], cut[key].iloc[n], check_names=False, obj=key)
    assert full["m_people"].a.iloc[30] == 2 and full["m_people"].a.iloc[45] == 1 and full["m_load"].b.iloc[30] == 2 and full["m_left"].a.iloc[41] == 1 and full["m_left"].a.iloc[50] == 0 and full["m_changes"].a.iloc[45] == 2
    assert full["m_tenure"].a.iloc[30] > 28 and full["m_tenure"].a.iloc[45] < 26; x = np.r_[own.a.iloc[2:12], (own.a.iloc[12:31].values + own.b.iloc[12:31].values) / 2].sum() / (29 + 24); assert full["m_skill"].b.iloc[30] == pytest.approx(x)


def test_inputs_look_back_no_further_than_they_say():
    from screener import daily as Y
    g = np.random.default_rng(8); days = pd.bdate_range("2015-01-01", periods=900); m = pd.Series(g.normal(0, .01, 900), index=days); D = pd.DataFrame(m.values[:, None] + g.normal(0, .004, (900, 4)), index=days, columns=list("abcd")); ends = list(pd.Series(days, index=days.to_period("M")).groupby(level=0).max())
    L = (1 + D).cumprod(); R = L.reindex(ends).pct_change(fill_method=None); R.iloc[0] = L.loc[ends[0]] - 1; I = pd.DataFrame({"hs300": (1 + m).cumprod().reindex(ends).pct_change(fill_method=None).fillna(0)}); I["funds"] = I.hs300; t = ends[36]; ok = R.notna()
    def at(R, I, D, m, n):
        f = F.features(R, I, n); f.pop("age"); f |= Y.look(D, m, list(R.index), None, n); return F.stack(f, I, ok, n).loc[t]
    for n, months, bars in ((6, 6, 123), (12, 12, 245), (24, 24, 490)):
        R2, I2, D2, m2 = R.copy(), I.copy(), D.copy(), m.copy(); far = ends[36 - months]; R2[R2.index <= far] = g.normal(0, .1, R2[R2.index <= far].shape); I2[I2.index <= far] = .07; day = days[days.searchsorted(t, side="right") - bars]; D2[D2.index < day] = .01; m2[m2.index < day] = -.01
        pd.testing.assert_frame_equal(at(R, I, D, m, n), at(R2, I2, D2, m2, n), rtol=1e-4)


def test_left_over_removes_what_known_exposures_explain():
    from screener.targets import left_over
    g = np.random.default_rng(0); m = pd.date_range("2020-01-31", periods=2, freq="ME"); c = [f"{i:06d}" for i in range(300)]; Z = {k: pd.DataFrame(g.normal(size=(2, 300)), m, c) for k in ("a", "b")}; own = pd.DataFrame(g.normal(size=(2, 300)), m, c)
    y = .1 + 3 * Z["a"] - 2 * Z["b"] + .01 * own; y.iloc[0, 5] = np.nan; r = left_over(y, Z)
    assert np.isnan(r.iloc[0, 5]) and r.std(axis=1).max() < .012
    assert abs(r.iloc[1].corr(Z["a"].iloc[1])) < 1e-6 and r.iloc[1].corr(own.iloc[1]) > .98
