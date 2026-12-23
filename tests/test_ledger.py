"""Hand-computed ledger cases. Synthetic calendar: weekdays of 2025, closed 1-8 October."""
import datetime as dt
import pathlib
import random
import sys
from decimal import Decimal as D

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store
from investment_agent.ledger import FundRules, Ledger, LedgerError, PitFeed, parse_fee_tables, rules_from_store

DB = ROOT / "data" / "fund_pit.sqlite"
BUY, SELL = ((D(0), "rate", D("0.01")), (D(1000000), "fixed", D(1000))), ((0, D("0.015")), (7, D("0.005")), (30, D(0)))


def at(day, hm="10:00"):
    return dt.datetime.fromisoformat(f"{day}T{hm}")


def world(navs=None, incomes=None, dividends=(), splits=(), until="2025-12-31"):
    s = Store()
    s.set_calendar([d.date() for d in pd.bdate_range("2025-01-01", "2025-12-31") if not "2025-10-01" <= str(d.date()) <= "2025-10-08"])
    for d in pd.date_range("2025-01-01", until):
        d = str(d.date())
        if s.db.execute("SELECT 1 FROM calendar WHERE trade_date=?", (d,)).fetchone():
            s.add("nav", "F", d, "", {"单位净值": (navs or {}).get(d, 1.0)}, d, "assumed")
        s.add("money_yield", "M", d, "", {"每万份收益": (incomes or {}).get(d, 1.0)}, d, "assumed")
    for ex, per10, pay in dividends:
        s.add("dividend", "F", ex, "", {"权益登记日": ex, "每10份分红": f"每10份派现金{per10}元", "分红发放日": pay}, ex, "assumed")
    for ex, ratio in splits:
        s.add("split", "F", ex, "", {"ratio": ratio}, ex, "assumed")
    return s


def ledger(store, start="2025-03-03", cash=100000, **rules):
    l = Ledger(PitFeed(store))
    l.deposit(cash, at(start, "09:00"))
    l.add_fund(FundRules("F", BUY, SELL, **rules), at(start, "09:00"))
    l.add_fund(FundRules("M", ((D(0), "rate", D(0)),), ((0, D(0)),), kind="money", arrive_days=1), at(start, "09:00"))
    return l


# 2025-03-03 is a Monday
@pytest.mark.parametrize("when,trade,confirm", [
    (at("2025-03-03", "14:59"), "2025-03-03", "2025-03-04"), (at("2025-03-03", "15:00"), "2025-03-04", "2025-03-05"),
    (at("2025-03-07", "15:01"), "2025-03-10", "2025-03-11"), (at("2025-03-08"), "2025-03-10", "2025-03-11"),
    (at("2025-09-30", "16:00"), "2025-10-09", "2025-10-10"),
    (dt.datetime(2025, 3, 3, 6, 59, tzinfo=dt.timezone.utc), "2025-03-03", "2025-03-04")])   # 14:59 in Shanghai
def test_cutoff(when, trade, confirm):
    o = ledger(world()).buy("F", 1000, when, "a")
    assert (o["trade_date"], o["confirm_date"], o["status"]) == (trade, confirm, "pending")


def test_buy_uses_unknown_nav_then_confirms():
    # net 10000/1.01 = 9900.99, fee 99.01; 9900.99/1.25 = 7920.792 -> 7920.79 shares
    l = ledger(world({"2025-03-03": 1.25, "2025-02-28": 9.0}))
    o = l.buy("F", 10000, at("2025-03-03"), "a")
    assert o["nav"] is None and l.cash == 90000 and l.balance("buy_transit") == 10000 and l.shares("F") == 0
    l.advance(at("2025-03-03", "23:59")); assert l.order("a")["status"] == "pending"
    l.advance(at("2025-03-04", "00:01")); o = l.order("a")
    assert (o["status"], o["nav"], o["fee"], o["confirmed_shares"]) == ("confirmed", "1.25", "99.01", "7920.79")
    assert l.balance("buy_transit") == 0 and l.balance("fund") == D("9900.99"); l.check()


@pytest.mark.parametrize("amount,discount,net,fee", [
    ("10000", "1", "9900.99", "99.01"), ("10000", "0.1", "9990.01", "9.99"),       # 10000/1.001 = 9990.0099
    ("999999.99", "1", "990099.00", "9900.99"), ("1000000", "0.1", "999000", "1000")])  # fixed fee is not discounted
def test_subscription_fee(amount, discount, net, fee):
    assert FundRules("F", BUY, SELL, discount=D(discount)).buy_split(D(amount)) == (D(net), D(fee))


def test_fifo_redemption_fee_and_arrival():
    # Lot A 1000 (confirmed 03-04), lot B 1000 (confirmed 04-02). Sell 1500, trade 04-07, confirm 04-08.
    # A: 35 days, free. B: 6 days, 1.5% on 500*1.2=600 -> 9.00. Gross 1800, net 1791, due T+3 = 04-10.
    l = ledger(world({"2025-04-07": 1.2}), cash=2020)
    l.buy("F", 1010, at("2025-03-03"), "a"); l.buy("F", 1010, at("2025-04-01"), "b")
    l.sell("F", 1500, at("2025-04-07"), "s"); l.advance(at("2025-04-08")); o = l.order("s")
    assert (D(o["fee"]), D(o["confirmed_amount"]), l.shares("F")) == (9, 1791, 500)
    assert l.cash == 0 and l.balance("sell_transit") == 1791
    l.advance(at("2025-04-09")); assert l.cash == 0
    l.advance(at("2025-04-10")); assert l.cash == 1791 and l.balance("sell_transit") == 0; l.check()


@pytest.mark.parametrize("sell_day,fee", [("2025-03-07", "15.00"), ("2025-03-10", "5.00"), ("2025-04-01", "5.00"), ("2025-04-02", "0.00")])
def test_holding_day_boundaries(sell_day, fee):
    # Confirmed Tue 03-04. Sell Fri 03-07 confirms Mon 03-10 = 6 days; Mon 03-10 -> 7; Tue 04-01 -> 04-02 = 29; 04-02 -> 30
    l = ledger(world()); l.buy("F", 1010, at("2025-03-03"), "a")
    l.sell("F", 1000, at(sell_day), "s"); l.advance(at("2025-04-10"))
    assert l.order("s")["fee"] == fee


@pytest.mark.parametrize("mode", ["cash", "reinvest"])
def test_dividend_entitlement(mode):
    # 1000 shares held; ex-date 03-12, 0.50 per 10. Buying on the ex-date gets nothing; selling on it keeps the dividend.
    l = ledger(world({"2025-03-12": 0.95}, dividends=[("2025-03-12", "0.5000", "2025-03-13")]), dividend=mode)
    l.buy("F", 1010, at("2025-03-03"), "a"); l.buy("F", 1010, at("2025-03-12"), "b"); l.sell("F", 400, at("2025-03-12"), "s")
    l.advance(at("2025-03-13")); l.check()
    late = D("1052.63")                                                        # 1000/0.95
    if mode == "cash":
        assert l.cash == 100000 - 2020 + 50 and l.shares("F") == 600 + late
    else:
        assert l.cash == 100000 - 2020 and l.shares("F") == 600 + late + D("52.63")   # 50/0.95, no fee


def test_order_traded_before_ex_date_is_entitled_even_if_confirmed_on_it():
    l = ledger(world(dividends=[("2025-03-12", "0.5000", "2025-03-13")]))
    l.buy("F", 1010, at("2025-03-11"), "a"); l.advance(at("2025-03-13"))
    assert l.cash == 100000 - 1010 + 50


def test_split_rescales_lots_and_pending_redemption():
    # 1000 shares, 2-for-1 on 03-12 at NAV 0.5. A redemption of 400 old shares placed that morning becomes 800 new.
    l = ledger(world({"2025-03-12": 0.5}, splits=[("2025-03-12", 2)]))
    l.buy("F", 1010, at("2025-03-03"), "a"); l.sell("F", 400, at("2025-03-12"), "s"); l.advance(at("2025-03-13")); l.check()
    assert l.shares("F") == 1200 and D(l.order("s")["confirmed_amount"]) == 398       # 800*0.5 = 400, 9 days: 0.5% fee


def test_money_fund_income():
    # Buy Thu 03-06, confirmed Fri 03-07. 20000 shares at 1.0 per 10000: Fri 2.00, Sat 2.00 (20002 -> 2.0002), Sun 2.00.
    # Nothing is credited before Monday. Redeeming ALL on Friday 03-14 earns through Sunday 03-16.
    l = ledger(world(), cash=20000); l.buy("M", 20000, at("2025-03-06"), "a")
    l.advance(at("2025-03-09")); assert l.shares("M") == 20000
    l.advance(at("2025-03-10")); assert l.shares("M") == 20006
    l.sell("M", "ALL", at("2025-03-14"), "s"); l.advance(at("2025-03-17")); l.check()
    assert l.shares("M") == 0 and l.cash == 20020                              # 10 days, 03-07..03-16, 2.00 each


def test_income_fraction_is_dropped():
    l = ledger(world(incomes={"2025-03-04": 0.3559}), cash=10000); l.buy("M", 10000, at("2025-03-03"), "a")
    l.advance(at("2025-03-05")); assert l.shares("M") == D("10000.35")


def test_rejections():
    l = ledger(world(), daily_buy_limit=D(5000), cash=6000); t = at("2025-03-03"); why = lambda o: (o["status"], o["reason"])
    assert why(l.buy("F", 6001, t, "1")) == ("rejected", "over daily subscription limit")
    assert why(l.buy("M", 6001, t, "2")) == ("rejected", "not enough cash")
    assert why(l.buy("F", 9, t, "3")) == ("rejected", "below minimum subscription")
    assert why(l.buy("X", 100, t, "4")) == ("rejected", "fund not configured")
    assert why(l.buy("F", "10.001", t, "5"))[0] == why(l.buy("F", -5, t, "6"))[0] == why(l.buy("F", "NaN", t, "7"))[0] == "rejected"
    assert why(l.sell("F", 1, t, "8")) == ("rejected", "not enough redeemable shares")
    l.buy("F", 3000, t, "9"); assert l.buy("F", 2001, t, "10")["reason"] == "over daily subscription limit"
    assert l.cash == 3000; l.check()
    # Confirmed 03-04 but redeemable only from 03-05; two redemptions cannot use the same shares
    l2 = ledger(world()); l2.buy("F", 1010, t, "a")
    assert l2.sell("F", 1000, at("2025-03-04"), "b")["status"] == "rejected"
    assert l2.sell("F", 600, at("2025-03-05"), "c")["status"] == "pending" and l2.sell("F", 401, at("2025-03-05"), "d")["status"] == "rejected"
    for kw, side in ((dict(buy_open=False), "buy"), (dict(sell_open=False), "sell")):
        assert "suspended" in getattr(ledger(world(), **kw), side)("F", 100, t, "z")["reason"]


def test_retry_places_one_order_and_conflict_raises():
    l = ledger(world()); a = l.buy("F", 1000, at("2025-03-03"), "a")
    assert l.buy("F", 1000, at("2025-03-03"), "a") == a and l.cash == 99000
    with pytest.raises(LedgerError): l.buy("F", 2000, at("2025-03-03"), "a")


def test_clock_cannot_go_back():
    l = ledger(world()); l.advance(at("2025-03-05"))
    with pytest.raises(LedgerError): l.buy("F", 100, at("2025-03-04"), "a")


def test_missing_nav_waits_and_catches_up():
    s = world(until="2025-03-02"); l = ledger(s); l.buy("F", 1010, at("2025-03-03"), "a")
    l.advance(at("2025-03-06")); assert l.order("a")["status"] == "pending"; l.check()
    s.add("nav", "F", "2025-03-03", "", {"单位净值": 2.0}, "2025-03-03", "assumed")
    l.advance(at("2025-03-07")); assert (l.order("a")["status"], l.shares("F")) == ("confirmed", 500)


def test_failure_rolls_back():
    # Order a confirms first, then b hits a bad NAV in the same advance(): a must be undone too
    l = ledger(world({"2025-03-04": 0.0})); t = at("2025-03-03"); l.buy("F", 1010, t, "a"); l.buy("F", 1010, at("2025-03-03", "15:30"), "b")
    before = list(l.db.iterdump())
    with pytest.raises(LedgerError): l.advance(at("2025-03-05"))
    assert list(l.db.iterdump()) == before


def drive(l, seed, days):
    rng = random.Random(seed)
    for i, d in enumerate(days):
        t = at(d, rng.choice(["09:30", "15:30"]))
        for f in "FM":
            for side in ("buy", "sell"):
                if rng.random() < 0.3:
                    q = D(rng.randrange(1000, 3000000)) / 100
                    getattr(l, side)(f, "ALL" if side == "sell" and rng.random() < 0.2 else q, t, f"{i}{f}{side}")
        l.check()


@pytest.mark.parametrize("seed", range(8))
def test_random_activity_conserves_cash_and_shares(seed):
    rng = random.Random(100 + seed)
    navs = {str(d.date()): round(1 + rng.random() / 5, 4) for d in pd.date_range("2025-01-01", "2025-12-31")}
    s = world(navs, dividends=[("2025-04-10", "0.3700", "2025-04-14"), ("2025-06-10", "0.1100", "2025-06-11")], splits=[("2025-05-13", 1.7)])
    l = ledger(s, dividend=["cash", "reinvest"][seed % 2]); days = [str(d.date()) for d in pd.date_range("2025-03-03", "2025-07-31")]
    drive(l, seed, days)
    assert l._q("SELECT count(*) FROM orders WHERE status='confirmed'")[0][0] > 40
    l.advance(at("2025-08-10"))                                               # let everything settle
    total = l.cash + l.balance("fund") + l.balance("fee")
    assert total == 100000 and l.balance("external") == -100000
    for x in ("buy_transit", "sell_transit", "div_transit"): assert l.balance(x) == 0


def test_no_lookahead_future_data_changes_nothing():
    days = [str(d.date()) for d in pd.date_range("2025-03-03", "2025-04-30")]; out = []
    for future in (1.0, 7.0):
        s = world({str(d.date()): future for d in pd.date_range("2025-04-30", "2025-12-31")},
                  dividends=[("2025-04-10", "0.3700", "2025-04-14")] + ([("2025-04-30", "5.0000", "2025-05-06")] if future > 1 else []))
        l = ledger(s); drive(l, 3, days); out.append((list(l.db.iterdump()), l.value(at("2025-04-30", "23:00"))))
    assert out[0] == out[1]


def test_reopened_file_continues_identically(tmp_path):
    days = [str(d.date()) for d in pd.date_range("2025-03-03", "2025-04-30")]; s = world(); one = ledger(s); drive(one, 5, days)
    two = Ledger(PitFeed(s), tmp_path / "l.sqlite"); two.deposit(100000, at("2025-03-03", "09:00"))
    for f in "FM": two.add_fund(one.rules(f), at("2025-03-03", "09:00"))
    drive(two, 5, days); two.db.close()
    again = Ledger(PitFeed(s), tmp_path / "l.sqlite")
    for l in (one, again): l.advance(at("2025-05-20")); l.check()
    assert list(one.db.iterdump()) == list(again.db.iterdump())


def ended(last="2025-03-14", seen="2025-03-17", kind="liquidated", fund="F", **kw):
    """Notice published on `seen` (usable the next trading day); no NAV or income exists after `last`."""
    s = world({"2025-03-14": 1.1, "2025-03-13": 1.05}); s.db.execute("DELETE FROM records WHERE fund=? AND report_date>?", (fund, last))
    s.add("termination", fund, last, "", dict(kind=kind) | kw, seen, "announced"); return s


def alerts(l): return " / ".join(r["message"] for r in l._q("SELECT message FROM alerts"))


def test_liquidation_freezes_then_pays_final_nav():
    # 1000 shares. Last day Fri 03-14 at NAV 1.1. Payout 5 trading days later = Fri 03-21: 1100, no redemption fee
    l = ledger(ended(), cash=5000, liquidation_days=5); l.buy("F", 1010, at("2025-03-03"), "a")
    l.buy("F", 500, at("2025-03-17"), "b"); l.sell("F", 100, at("2025-03-17"), "c"); assert l.cash == 3490    # notice not yet known
    l.advance(at("2025-03-18")); l.check()
    assert {l.order(x)["status"] for x in "bc"} == {"cancelled"} and l.cash == 3990 and l.shares("F") == 1000
    assert l.sell("F", 100, at("2025-03-18"), "d")["reason"] == l.buy("F", 100, at("2025-03-18"), "e")["reason"] == "fund terminated"
    l.advance(at("2025-03-20")); assert l.shares("F") == 1000 and l.value(at("2025-03-20")) == 5090
    l.advance(at("2025-03-21")); l.check(); assert l.shares("F") == 0 and l.cash == 5090 and "liquidation paid" in alerts(l)


def test_order_traded_on_last_day_still_confirms():
    # Sell 400 on the last day at 1.1 = 440, 10+ days held: fee 0.5% = 2.20. The other 600 are paid out as 660
    l = ledger(ended(), cash=1010, liquidation_days=5); l.buy("F", 1010, at("2025-03-03"), "a"); l.sell("F", 400, at("2025-03-14"), "s")
    l.advance(at("2025-03-31")); l.check(); assert l.order("s")["status"] == "confirmed" and l.cash == D("437.80") + 660


def test_last_day_order_with_slow_confirmation_is_not_cancelled():
    # T+2 confirmation: the notice is known on 03-17, before the 03-18 confirmation of an order traded on the last day
    l = ledger(ended(seen="2025-03-14"), cash=1010, confirm_days=2, liquidation_days=5); l.buy("F", 1010, at("2025-03-03"), "a")
    l.sell("F", 400, at("2025-03-14"), "s"); l.advance(at("2025-03-17")); assert l.order("s")["status"] == "pending"
    l.advance(at("2025-03-18")); assert l.order("s")["status"] == "confirmed"; l.check()


def test_money_redemption_on_last_day_confirms_without_later_income():
    # Last day Friday 03-14, no weekend income: ALL = 10000 + 11 days at 1.00
    l = ledger(ended(fund="M", seen="2025-03-14"), cash=10000); l.buy("M", 10000, at("2025-03-03"), "a")
    l.sell("M", "ALL", at("2025-03-14"), "s"); l.advance(at("2025-03-18")); l.check()
    assert l.order("s")["status"] == "confirmed" and l.cash == 10011


def test_liquidated_money_fund_does_not_wait_for_income():
    # 10000 shares confirmed 03-04; income 1.00 a day 03-04..03-14 = 11.00
    l = ledger(ended(fund="M", seen="2025-03-14"), cash=10000); l.db.execute("UPDATE funds SET rules=replace(rules, '\"liquidation_days\": 30', '\"liquidation_days\": 5') WHERE fund='M'")
    l.buy("M", 10000, at("2025-03-03"), "a"); l.advance(at("2025-03-21")); l.check(); assert l.cash == 10011 and l.shares("M") == 0


@pytest.mark.parametrize("kind", ["converted", "renamed"])
def test_confirmed_successor_is_followed(kind):
    # 1000 F become 500 G (ratio 0.5). The holding period continues: G sold 04-02 is confirmed 30 days after 03-04, no fee
    s = ended(kind=kind, successor="G", ratio=0.5, confirmed=True)
    for d in pd.bdate_range("2025-03-17", "2025-04-30"): s.add("nav", "G", str(d.date()), "", {"单位净值": 2.2}, str(d.date()), "assumed")
    l = ledger(s, cash=1010); l.buy("F", 1010, at("2025-03-03"), "a"); l.advance(at("2025-03-18")); l.check()
    assert l.shares("F") == 0 and l.shares("G") == 500 and "rules copied" in alerts(l) and l.value(at("2025-03-18")) == 1100
    l.sell("G", 500, at("2025-04-02"), "s"); l.advance(at("2025-04-10")); l.check(); assert l.cash == 1100 and l.order("s")["fee"] == "0.00"


@pytest.mark.parametrize("kw", [dict(successor="G", ratio=1, confirmed=False), dict(successor=None, confirmed=True), dict(successor="G", confirmed=True)])
def test_unconfirmed_successor_is_liquidated_and_flagged(kw):
    l = ledger(ended(kind="converted", **kw), cash=1010, liquidation_days=5); l.buy("F", 1010, at("2025-03-03"), "a")
    l.advance(at("2025-03-21")); l.check(); assert l.cash == 1100 and "treated as liquidated" in alerts(l)


def test_silent_disappearance_is_flagged_not_liquidated():
    s = ended(); s.db.execute("DELETE FROM records WHERE dataset='termination'"); l = ledger(s); l.buy("F", 1010, at("2025-03-03"), "a")
    l.advance(at("2025-04-30")); l.check(); assert l.shares("F") == 1000 and "no termination notice" in alerts(l)
    assert l.buy("F", 100, at("2025-04-30"), "b")["reason"] == "no value since 2025-03-14"


def test_fee_table_parsing():
    buy, sell = parse_fee_tables([{"适用金额": "小于100万元", "x": "1.00% | 0.10%"}, {"适用金额": "大于等于100万元，小于500万元", "x": "0.40% | 0.04%"}, {"适用金额": "大于等于500万元", "x": "每笔1000元"}],
                                 [{"适用期限": "小于等于6天", "赎回费率": "1.50%"}, {"适用期限": "大于等于7天，小于等于29天", "赎回费率": "0.75%"}, {"适用期限": "大于等于30天", "赎回费率": "0.00%"}])
    assert buy == ((0, "rate", D("0.01")), (1000000, "rate", D("0.004")), (5000000, "fixed", D(1000))) and sell == ((0, D("0.015")), (7, D("0.0075")), (30, 0))
    with pytest.raises(LedgerError): parse_fee_tables([{"适用金额": "全部", "x": "1%"}], [])


@pytest.fixture(scope="module")
def real():
    if not DB.exists(): pytest.skip("run scripts/load_db.py first")
    return Store(DB)


def start(real, fund, day, platform="none", **kw):
    l = Ledger(PitFeed(real)); l.deposit(10000, at(day, "09:00")); l.add_fund(rules_from_store(real, fund, platform, **kw), at(day, "09:00")); return l


def test_replay_006662(real):
    # 07-01 NAV 1.0143: 10000/1.003 = 9970.09, fee 29.91; /1.0143 = 9829.53 shares
    # 07-14 dividend 0.0035 per share = 34.40, paid 07-15. Sell 10-13 NAV 1.0149 = 9975.99, held 104 days, no fee, usable 10-16
    l = start(real, "006662", "2025-07-01"); l.buy("006662", 10000, at("2025-07-01"), "b")
    l.advance(at("2025-07-02")); assert (l.order("b")["fee"], l.shares("006662")) == ("29.91", D("9829.53"))
    l.advance(at("2025-07-15")); assert l.cash == D("34.40")
    l.sell("006662", "ALL", at("2025-10-13"), "s"); l.advance(at("2025-10-15")); assert l.cash == D("34.40")
    l.advance(at("2025-10-16")); l.check()
    assert l.order("s")["confirmed_amount"] == "9975.99" and l.order("s")["fee"] == "0.00" and l.cash == D("10010.39") and l.shares("006662") == 0


def test_replay_000009(real):
    # Confirmed 07-02. Daily credits 07-02..07-13: .35 .33 .32 .33 .33 .32 .35 .30 .31 .33 .31 .31 = 3.89
    l = start(real, "000009", "2025-07-01", arrive_days=1); l.buy("000009", 10000, at("2025-07-01"), "b")
    l.sell("000009", "ALL", at("2025-07-11"), "s"); l.advance(at("2025-07-14")); l.check()
    got = [r[0] for r in l._q("SELECT shares FROM share_journal WHERE event='income' ORDER BY ref")]
    assert got == "0.35 0.33 0.32 0.33 0.33 0.32 0.35 0.30 0.31 0.33 0.31 0.31".split()
    assert l.cash == D("10003.89") and l.shares("000009") == 0


def test_alipay_discount_replay(real):
    # 0.3% * 10% = 0.03%: 10000/1.0003 = 9997.00, fee 3.00; /1.0143 = 9856.06 shares. No discount: 29.91 (above)
    l = start(real, "006662", "2025-07-01", "alipay"); l.buy("006662", 10000, at("2025-07-01"), "b"); l.advance(at("2025-07-02"))
    assert (l.order("b")["fee"], l.shares("006662")) == ("3.00", D("9856.06"))
    assert "verified in the app" in l._q("SELECT source FROM assumptions WHERE key='discount'")[0][0]
    assert "unverified assumption" in rules_from_store(real, "050027").source


def test_assumptions_are_recorded(real):
    l = start(real, "006662", "2025-07-01"); a = {r["key"]: r for r in l._q("SELECT * FROM assumptions")}
    assert a["discount"]["value"] == '"1"' and "assumption" in a["sell_tiers"]["source"] and "arrive_days" in a


def test_list50_and_ledger_agree_on_what_cannot_be_bought():
    import pathlib, pandas as pd; from investment_agent.disclosure import Store; from investment_agent.ledger import rules_from_store
    root = pathlib.Path(__file__).parents[1]; d = pd.read_csv(root / "data/pool/list50_2026-12-21.csv", dtype={"code": str}); s = Store(root / "data/fund_pit.sqlite")
    why = {c: rules_from_store(s, c).not_buyable for c in d.code}; closed = {c for c, w in why.items() if w}
    assert closed == set(d[~d.buyable].code) == {"000032", "000686", "001010", "000343", "000575"} and why["000343"] == "daily subscription limit is 0" and len(d) == 50
