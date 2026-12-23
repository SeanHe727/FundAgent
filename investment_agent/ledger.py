"""Deterministic simulated-account ledger for OTC funds. No real orders, no network, no LLM.

Backtest and paper trading run the same code: the caller passes the clock (`now`, naive datetimes
are China time) and a feed that only returns data available on the day being processed.

Each fund has its own timeline that is replayed one calendar day at a time. If a value needed for
a day is not available yet, that fund waits at that day and catches up later, in the same order.

Money is Decimal, stored as text. The cash journal is double entry (each event sums to zero):
  external, cash, buy_transit, sell_transit, div_transit, fund (at trade value), fee, rounding
"""
import dataclasses as dc
import datetime as dt
import json
import re
import sqlite3
import zoneinfo
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal as D

CENT, ZERO = D("0.01"), D(0)
SH = zoneinfo.ZoneInfo("Asia/Shanghai")
CUTOFF = dt.time(15, 0)
STALE_DAYS = 15           # no value for longer than this without a notice: flag it and refuse new orders

# Share of the list subscription fee actually paid; "none" is the sensitivity run. Alipay's 10% was read off the app
# for the funds in DISCOUNT_SEEN (shown rate 0.03% = 10% of 0.30%, December 2026) and is assumed for every other fund.
PLATFORM_DISCOUNT = {"alipay": D("0.1"), "none": D(1)}
DISCOUNT_SEEN = {("alipay", "006662")}


class LedgerError(Exception):
    pass


def money(x):
    return D(x).quantize(CENT, ROUND_HALF_UP)


@dc.dataclass(frozen=True)
class FundRules:
    """Per-fund configuration. Everything here is an assumption about the past; `source` says why."""
    fund: str
    buy_tiers: tuple                 # ((min_amount, "rate"|"fixed", value), ...) ascending
    sell_tiers: tuple                # ((min_holding_days, rate), ...) ascending
    kind: str = "nav"                # "nav" or "money"
    confirm_days: int = 1            # trading days from trade date to confirmation
    redeemable_after: int = 1        # trading days from confirmation until shares can be redeemed
    arrive_days: int = 3             # trading days from trade date until redemption money is usable
    discount: D = D(1)               # multiplies percentage subscription fees; 1 = no discount
    dividend: str = "cash"           # "cash" or "reinvest"
    min_buy: D = D(10)
    daily_buy_limit: D | None = None
    buy_open: bool = True
    sell_open: bool = True
    liquidation_days: int = 30       # trading days from the last operating day until a liquidated fund pays out
    source: str = ""

    def __post_init__(self):
        ok = (self.kind in ("nav", "money") and self.dividend in ("cash", "reinvest") and self.confirm_days >= 1
              and self.redeemable_after >= 0 and self.liquidation_days >= 1 and self.arrive_days >= self.confirm_days and 0 <= self.discount <= 1
              and self.buy_tiers and self.buy_tiers[0][0] == 0 and self.sell_tiers and self.sell_tiers[0][0] == 0
              and list(self.buy_tiers) == sorted(self.buy_tiers) and list(self.sell_tiers) == sorted(self.sell_tiers))
        if not ok:
            raise LedgerError(f"bad rules for {self.fund}")

    @property
    def not_buyable(self):
        """Why nobody can buy this fund now, or None. A daily limit of 0 is a closed fund whatever the status says."""
        return "subscription suspended" if not self.buy_open else "daily subscription limit is 0" if self.daily_buy_limit is not None and self.daily_buy_limit <= 0 else None

    def buy_split(self, amount):
        """(net, fee) for a gross subscription amount: net = amount / (1 + rate)."""
        _, how, v = [t for t in self.buy_tiers if t[0] <= amount][-1]
        net = amount - v if how == "fixed" else money(amount / (1 + v * self.discount))
        return net, amount - net

    def sell_rate(self, days):
        return [r for lo, r in self.sell_tiers if lo <= days][-1]


def parse_fee_tables(buy_rows, sell_rows):
    """Turn Eastmoney fee tables (list of dicts) into (buy_tiers, sell_tiers). A month is counted as 30 days and a year as 365 (assumption; contracts may define it)."""
    def low(text, units):
        """Inclusive lower bound; a tier without one starts at zero."""
        m = re.search(r"(?<!小于)大于(等于)?([\d.]+)(个月|" + "|".join(units) + ")", text)
        if not m:
            if not re.search("小于|---", text):
                raise LedgerError(f"unreadable tier: {text}")
            return 0
        if not m[1] and "天" in units: return D(m[2]) * units[m[3]] + 1              # "more than 1 year" starts on day 366
        if not m[1]:
            raise LedgerError(f"exclusive lower bound not supported: {text}")
        return D(m[2]) * units[m[3]]
    buy = []
    for r in buy_rows:
        text = r["适用金额"]; fee = next(v for k, v in r.items() if k != "适用金额").split("|")[0].strip()
        if m := re.fullmatch(r"每笔([\d.]+)元", fee):
            tier = ("fixed", D(m[1]))
        elif fee.endswith("%"):
            tier = ("rate", D(fee[:-1]) / 100)
        else:
            raise LedgerError(f"unreadable fee: {fee}")
        buy.append((low(text, {"万元": 10000, "元": 1}), *tier))
    if any("不收取" in r["适用期限"] for r in sell_rows):       # money fund: free except the stress-redemption levy
        return tuple(sorted(buy)), ((0, ZERO),)
    sell = [(int(low(r["适用期限"], {"天": 1, "个月": 30, "年": 365})), D(r["赎回费率"].split("|")[0].strip(" %")) / 100) for r in sell_rows]
    return tuple(sorted(buy)), tuple(sorted(sell))


class PitFeed:
    """Read-only view of the point-in-time store. Every method takes the day on which it is asked."""

    def __init__(self, store):
        self.db, self.next_trading_day = store.db, store.next_trading_day

    def is_trading_day(self, day):
        return self.db.execute("SELECT 1 FROM calendar WHERE trade_date = ?", (day,)).fetchone() is not None

    def _value(self, dataset, fund, day, on, key):
        r = self.db.execute("SELECT payload FROM records WHERE dataset=? AND fund=? AND report_date=? AND item='' AND available_at<=?",
                            (dataset, fund, day, on)).fetchone()
        v = json.loads(r[0]).get(key) if r else None
        return None if v is None or v != v else D(str(v))

    def nav(self, fund, day, on):
        return self._value("nav", fund, day, on, "单位净值")

    def income(self, fund, day, on):
        return self._value("money_yield", fund, day, on, "每万份收益")

    def later_income_exists(self, fund, day, on):
        return self.db.execute("SELECT 1 FROM records WHERE dataset='money_yield' AND fund=? AND report_date>? AND available_at<=? LIMIT 1",
                               (fund, day, on)).fetchone() is not None

    def last_nav(self, fund, on):
        r = self.db.execute("SELECT report_date, payload FROM records WHERE dataset='nav' AND fund=? AND available_at<=? ORDER BY report_date DESC LIMIT 1",
                            (fund, on)).fetchone()
        return (r[0], D(str(json.loads(r[1])["单位净值"]))) if r else None

    def last_value_day(self, fund, on):
        return self.db.execute("SELECT max(report_date) FROM records WHERE fund=? AND dataset IN ('nav','money_yield') AND available_at<=?", (fund, on)).fetchone()[0]

    def termination(self, fund, on):
        """The fund's end as known on `on`: {last_day, kind, successor, ratio, confirmed}, or None.

        Stored as dataset 'termination', report_date = last operating day. kind: liquidated | converted | renamed.
        """
        r = self.db.execute("SELECT report_date, payload FROM records WHERE dataset='termination' AND fund=? AND available_at<=? ORDER BY available_at DESC LIMIT 1",
                            (fund, on)).fetchone()
        return dict(last_day=r[0], **json.loads(r[1])) if r else None

    def actions(self, fund, after, on):
        """Dividends and splits with ex-date > after: [(ex_date, 'dividend', cash per share, pay_date) | (ex_date, 'split', ratio, None)]."""
        out = []
        for ds, ex, p in self.db.execute("SELECT dataset, report_date, payload FROM records WHERE fund=? AND dataset IN ('dividend','split') AND report_date>? AND available_at<=?",
                                         (fund, after, on)):
            p = json.loads(p)
            if ds == "split":
                out.append((ex, ds, D(str(p["ratio"])), None)); continue
            m = re.fullmatch(r"每(\d+)份派现金([\d.]+)元", p["每10份分红"])
            if not m or p["权益登记日"] != ex:
                raise LedgerError(f"unsupported dividend {fund} {p}")
            if not p["分红发放日"]: raise LedgerError(f"pay date of dividend {fund} {ex} unknown")
            out.append((ex, ds, D(m[2]) / D(m[1]), p["分红发放日"]))
        return sorted(out, key=lambda a: a[:2])


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS funds (fund TEXT PRIMARY KEY, rules TEXT, done_through TEXT, opened TEXT, ended TEXT);
CREATE TABLE IF NOT EXISTS assumptions (fund TEXT, key TEXT, value TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY, client_id TEXT UNIQUE, fund TEXT, side TEXT, requested TEXT, amount TEXT, shares TEXT, sell_all INTEGER DEFAULT 0,
  submitted_at TEXT, trade_date TEXT, confirm_date TEXT, status TEXT CHECK (status IN ('pending','confirmed','rejected','cancelled')), reason TEXT,
  nav TEXT, fee TEXT, confirmed_shares TEXT, confirmed_amount TEXT);
CREATE TABLE IF NOT EXISTS lots (id INTEGER PRIMARY KEY, fund TEXT, trade_date TEXT, confirm_date TEXT, redeemable_from TEXT, shares TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS cash_journal (id INTEGER PRIMARY KEY, day TEXT, event TEXT, ref TEXT, account TEXT, amount TEXT);
CREATE TABLE IF NOT EXISTS share_journal (id INTEGER PRIMARY KEY, day TEXT, event TEXT, ref TEXT, fund TEXT, shares TEXT);
CREATE TABLE IF NOT EXISTS transit (id INTEGER PRIMARY KEY, account TEXT, fund TEXT, due TEXT, amount TEXT, ref TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS actions_done (fund TEXT, ex_date TEXT, kind TEXT, PRIMARY KEY (fund, ex_date, kind));
CREATE TABLE IF NOT EXISTS alerts (day TEXT, fund TEXT, message TEXT);
"""


def _next(day):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()


def _prev(day):
    return (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()


def _days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


class Ledger:
    def __init__(self, feed, path=":memory:"):
        self.feed, self.db = feed, sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---- helpers -------------------------------------------------------------------------------
    def _tx(self, fn, *a, **kw):
        """Run fn atomically: a failure leaves the ledger exactly as it was."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            out = fn(*a, **kw)
        except BaseException:
            self.db.execute("ROLLBACK"); raise
        self.db.execute("COMMIT")
        return out

    def _q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def _post(self, day, event, ref, **accounts):
        accounts = {k: D(v) for k, v in accounts.items() if D(v) != 0}
        if sum(accounts.values(), ZERO) != 0 or any(v != v.quantize(CENT) for v in accounts.values()):
            raise LedgerError(f"unbalanced {event} {accounts}")
        self.db.executemany("INSERT INTO cash_journal (day,event,ref,account,amount) VALUES (?,?,?,?,?)",
                            [(day, event, str(ref), k, str(v)) for k, v in accounts.items()])

    def _move_shares(self, day, event, ref, fund, shares):
        self.db.execute("INSERT INTO share_journal (day,event,ref,fund,shares) VALUES (?,?,?,?,?)", (day, event, str(ref), fund, str(shares)))

    def _trading(self, day, n):
        for _ in range(n):
            day = self.feed.next_trading_day(day)
            if day is None:
                raise LedgerError("trading calendar ends too early")
        return day

    def _clock(self, now):
        if now.tzinfo:
            now = now.astimezone(SH).replace(tzinfo=None)
        last = self._q("SELECT value FROM meta WHERE key='clock'")
        if last and now.isoformat() < last[0][0]:
            raise LedgerError(f"clock moved backwards: {now} < {last[0][0]}")
        return now

    def rules(self, fund):
        r = self._q("SELECT rules FROM funds WHERE fund=?", fund)
        if not r:
            return None
        j = json.loads(r[0][0])
        j["buy_tiers"] = tuple((D(a), h, D(v)) for a, h, v in j["buy_tiers"]); j["sell_tiers"] = tuple((int(a), D(v)) for a, v in j["sell_tiers"])
        for k in ("discount", "min_buy", "daily_buy_limit"):
            j[k] = None if j[k] is None else D(j[k])
        return FundRules(**j)

    # ---- queries -------------------------------------------------------------------------------
    def balance(self, account):
        return sum((D(r[0]) for r in self._q("SELECT amount FROM cash_journal WHERE account=?", account)), ZERO)

    @property
    def cash(self):
        return self.balance("cash")

    def shares(self, fund):
        return sum((D(r[0]) for r in self._q("SELECT shares FROM lots WHERE fund=?", fund)), ZERO)

    def redeemable(self, fund, trade_date):
        """Shares that may be redeemed with this trade date, net of redemptions already pending."""
        held = sum((D(r[0]) for r in self._q("SELECT shares FROM lots WHERE fund=? AND redeemable_from<=?", fund, trade_date)), ZERO)
        return held - sum((D(r[0]) for r in self._q("SELECT shares FROM orders WHERE fund=? AND side='sell' AND status='pending'", fund)), ZERO)

    def order(self, client_id):
        r = self._q("SELECT * FROM orders WHERE client_id=?", client_id)
        return dict(r[0]) if r else None

    def value(self, now):
        """Total value using only NAVs available on the clock's day."""
        self.advance(now); day = self._clock(now).date().isoformat()
        total = self.cash + self.balance("buy_transit") + self.balance("sell_transit") + self.balance("div_transit")
        for f, in self._q("SELECT fund FROM funds"):
            if n := self.shares(f):
                nav = D(1) if self.rules(f).kind == "money" else (self.feed.last_nav(f, day) or (None, None))[1]
                if nav is None:
                    raise LedgerError(f"no NAV available for {f}")
                total += money(n * nav)
        return total

    def check(self):
        """Raise unless cash, transit and share conservation all hold."""
        if sum((D(r[0]) for r in self._q("SELECT amount FROM cash_journal")), ZERO) != 0:
            raise LedgerError("cash journal does not balance")
        pend = sum((D(r[0]) for r in self._q("SELECT amount FROM orders WHERE side IN ('buy','reinvest') AND status='pending'")), ZERO)
        due = {a: sum((D(r[0]) for r in self._q("SELECT amount FROM transit WHERE account=? AND done=0", a)), ZERO) for a in ("sell_transit", "div_transit")}
        if self.cash < 0 or self.balance("buy_transit") != pend or any(self.balance(a) != v for a, v in due.items()):
            raise LedgerError("cash or in-transit money does not reconcile")
        for f, in self._q("SELECT fund FROM funds"):
            j = sum((D(r[0]) for r in self._q("SELECT shares FROM share_journal WHERE fund=?", f)), ZERO)
            if j != self.shares(f) or any(D(r[0]) <= 0 for r in self._q("SELECT shares FROM lots WHERE fund=?", f)):
                raise LedgerError(f"shares of {f} do not reconcile")

    # ---- commands ------------------------------------------------------------------------------
    def deposit(self, amount, now):
        self.advance(now); amount = D(amount)
        if amount <= 0 or amount != money(amount):
            raise LedgerError("deposit must be a positive amount in cents")
        self._tx(self._post, self._clock(now).date().isoformat(), "deposit", "", external=-amount, cash=amount)

    def add_fund(self, rules, now):
        self.advance(now); day = self._clock(now).date().isoformat()
        def go():
            self._insert_fund(rules, day)
        self._tx(go)

    def _insert_fund(self, rules, day):
        j = dc.asdict(rules)
        self.db.execute("INSERT INTO funds (fund,rules,done_through,opened) VALUES (?,?,?,?)", (rules.fund, json.dumps(j, default=str, ensure_ascii=False), day, day))
        self.db.executemany("INSERT INTO assumptions VALUES (?,?,?,?)",
                            [(rules.fund, k, json.dumps(v, default=str, ensure_ascii=False), rules.source) for k, v in j.items() if k not in ("fund", "source")])

    def buy(self, fund, amount, now, client_id):
        return self._submit("buy", fund, D(amount), now, client_id)

    def sell(self, fund, shares, now, client_id):
        """shares may be 'ALL': everything redeemable; a money fund then also pays out income credited meanwhile."""
        return self._submit("sell", fund, shares if shares == "ALL" else D(shares), now, client_id)

    def _submit(self, side, fund, qty, now, client_id):
        if old := self.order(client_id):
            if (old["fund"], old["side"], old["requested"]) != (fund, side, str(qty)):
                raise LedgerError(f"client_id {client_id} already used for a different order")
            return old                                          # a retry never places a second order
        self.advance(now); now = self._clock(now); day = now.date().isoformat()

        def go():
            r = self.rules(fund); sell_all = qty == "ALL"; q = qty
            trade = day if self.feed.is_trading_day(day) and now.time() < CUTOFF else self.feed.next_trading_day(day)
            confirm = None
            if trade and r:
                try: confirm = self._trading(trade, r.confirm_days)
                except LedgerError: pass
            if sell_all:
                q = self.redeemable(fund, trade) if trade else ZERO
            def why():
                if r is None: return "fund not configured"
                if self.feed.termination(fund, day): return "fund terminated"
                seen = self.feed.last_value_day(fund, day)
                if seen and _days(seen, day) > STALE_DAYS: return f"no value since {seen}"
                if confirm is None: return "outside trading calendar"
                if not q.is_finite() or q <= 0 or q != money(q): return "quantity must be positive with at most 2 decimals"
                if side == "sell":
                    if not r.sell_open: return "redemption suspended"
                    return "not enough redeemable shares" if q > self.redeemable(fund, trade) else None
                if r.not_buyable: return r.not_buyable
                if q < r.min_buy: return "below minimum subscription"
                used = sum((D(x[0]) for x in self._q("SELECT amount FROM orders WHERE fund=? AND side='buy' AND status<>'rejected' AND trade_date=?", fund, trade)), ZERO)
                if r.daily_buy_limit is not None and used + q > r.daily_buy_limit: return "over daily subscription limit"
                if r.buy_split(q)[0] <= 0: return "fee exceeds amount"
                return "not enough cash" if q > self.cash else None
            reason = why()
            cur = self.db.execute("INSERT INTO orders (client_id,fund,side,requested,amount,shares,sell_all,submitted_at,trade_date,confirm_date,status,reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (client_id, fund, side, str(qty), str(q) if side == "buy" else None, str(q) if side == "sell" else None, int(sell_all), now.isoformat(), trade, confirm,
                 "rejected" if reason else "pending", reason))
            if not reason and side == "buy":
                self._post(day, "buy_submitted", cur.lastrowid, cash=-q, buy_transit=q)
        self._tx(go)
        return self.order(client_id)

    def advance(self, now):
        """Process everything due up to and including now's calendar day."""
        now = self._clock(now); today = now.date().isoformat()

        def go():
            last = self._q("SELECT value FROM meta WHERE key='day'")
            day = _next(last[0][0]) if last else today
            while day <= today:
                for f, in self._q("SELECT fund FROM funds ORDER BY fund"):
                    self._catch_up(f, day)
                for t in self._q("SELECT * FROM transit WHERE done=0 AND due<=? ORDER BY id", day):
                    self._post(day, "arrival", t["ref"], cash=D(t["amount"]), **{t["account"]: -D(t["amount"])})
                    self.db.execute("UPDATE transit SET done=1 WHERE id=?", (t["id"],))
                day = _next(day)
            self.db.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", [("clock", now.isoformat()), ("day", today)])
        self._tx(go)

    def exposures(self, now):
        """{fund: value} including subscriptions in transit, for risk checks; everything else is cash-like."""
        self.advance(now); day = self._clock(now).date().isoformat(); out = {}
        for f, in self._q("SELECT fund FROM funds"):
            v = sum((D(r[0]) for r in self._q("SELECT amount FROM orders WHERE fund=? AND side IN ('buy','reinvest') AND status='pending'", f)), ZERO)
            if n := self.shares(f):
                v += money(n * (D(1) if self.rules(f).kind == "money" else self.feed.last_nav(f, day)[1]))
            if v: out[f] = v
        return out

    # ---- one fund's timeline -------------------------------------------------------------------
    def _catch_up(self, fund, today):
        r = self.rules(fund); done, ended = self._q("SELECT done_through, ended FROM funds WHERE fund=?", fund)[0]; e = _next(done)
        if ended:
            return
        end = self.feed.termination(fund, today)
        if end is None and (self.shares(fund) or self._q("SELECT 1 FROM orders WHERE fund=? AND status='pending'", fund)):
            seen = self.feed.last_value_day(fund, today)
            if seen and _days(seen, today) == STALE_DAYS + 1:
                self._alert(today, fund, f"no value since {seen} and no termination notice")
        while e <= today and self._step(r, e, today, end):
            self.db.execute("UPDATE funds SET done_through=? WHERE fund=?", (e, fund)); e = _next(e)
        if end and today > end["last_day"]:
            self._terminate(r, end, today)

    def _alert(self, day, fund, message):
        if not self._q("SELECT 1 FROM alerts WHERE fund=? AND message=?", fund, message):
            self.db.execute("INSERT INTO alerts VALUES (?,?,?)", (day, fund, message))

    def _terminate(self, r, end, today):
        """Liquidated: freeze, then pay out at the final NAV. Converted/renamed: move to a confirmed successor."""
        f, last = r.fund, end["last_day"]; due = self._trading(last, r.liquidation_days)
        follow = end["kind"] in ("converted", "renamed") and end.get("confirmed") and end.get("successor") and end.get("ratio")
        if end["kind"] != "liquidated" and not follow:
            self._alert(today, f, f"{end['kind']} without a confirmed successor and ratio; treated as liquidated")
        # Orders traded after the last day can never be filled; earlier ones are given until the payout date
        for o in self._q("SELECT * FROM orders WHERE fund=? AND status='pending' AND (trade_date>? OR ?>=?)", f, last, today, due):
            if o["amount"]:
                self._post(today, "order_cancelled", o["id"], buy_transit=-D(o["amount"]), cash=D(o["amount"]))
            self.db.execute("UPDATE orders SET status='cancelled', reason='fund terminated' WHERE id=?", (o["id"],))
            self._alert(today, f, f"order {o['id']} cancelled: fund terminated")
        if self._q("SELECT 1 FROM orders WHERE fund=? AND status='pending'", f):
            return
        n = self.shares(f)
        if follow:
            if n:
                self._follow(r, end, n, today)
        elif today < due:
            if n: self._alert(today, f, f"terminated after {last}; {n} shares frozen, payout expected {due}")
            return
        elif n:
            nav = D(1) if r.kind == "money" else self.feed.last_nav(f, today)[1]; cash = money(n * nav)
            self.db.execute("DELETE FROM lots WHERE fund=?", (f,)); self._move_shares(today, "liquidation", last, f, -n)
            self._post(today, "liquidation_payout", f, fund=-cash, cash=cash)
            self._alert(today, f, f"liquidation paid {cash} at final NAV {nav}")
        self.db.execute("UPDATE funds SET ended=? WHERE fund=?", (today, f))

    def _follow(self, r, end, n, today):
        new, ratio = end["successor"], D(str(end["ratio"]))
        if ratio <= 0 or new == r.fund:
            raise LedgerError(f"bad successor {end}")
        if self.rules(new) is None:
            rules = dc.replace(r, fund=new, source=f"copied from {r.fund} on conversion; not checked against the successor's own fees")
            self._insert_fund(rules, today); self._alert(today, new, f"rules copied from {r.fund}")
        moved = ZERO
        for l in self._q("SELECT * FROM lots WHERE fund=? ORDER BY id", r.fund):       # holding period carries over
            x = money(D(l["shares"]) * ratio); moved += x
            self.db.execute("DELETE FROM lots WHERE id=?", (l["id"],))
            if x:
                self.db.execute("INSERT INTO lots (fund,trade_date,confirm_date,redeemable_from,shares,source) VALUES (?,?,?,?,?,?)",
                                (new, l["trade_date"], l["confirm_date"], l["redeemable_from"], str(x), l["source"]))
        self._move_shares(today, "converted_out", new, r.fund, -n); self._move_shares(today, "converted_in", r.fund, new, moved)
        self._alert(today, r.fund, f"{end['kind']} into {new}: {n} shares became {moved}")

    def _step(self, r, e, today, end=None):
        """Process effective day e with data available on `today`. False = data missing, retry later.

        Idempotent up to the point where it stops: finished orders and actions are not repeated.
        """
        f = r.fund
        if r.kind == "money" and not (end and _prev(e) > end["last_day"]) and not self._credit_income(r, _prev(e), today):
            return False
        opened = self._q("SELECT opened FROM funds WHERE fund=?", f)[0][0]
        while True:
            o = self._q("SELECT * FROM orders WHERE fund=? AND status='pending' AND confirm_date<=? ORDER BY trade_date, id LIMIT 1", f, e)
            act = next((a for a in self.feed.actions(f, opened, today) if a[0] <= e and
                        not self._q("SELECT 1 FROM actions_done WHERE fund=? AND ex_date=? AND kind=?", f, a[0], a[1])), None)
            # An action goes before orders traded on or after its ex-date and after all earlier ones
            if act and not self._q("SELECT 1 FROM orders WHERE fund=? AND status='pending' AND trade_date<?", f, act[0]):
                self._apply_action(r, act, today)
            elif o:
                if not self._confirm(r, o[0], today):
                    return False
            else:
                return True

    def _credit_income(self, r, day, today):
        n = self.shares(r.fund)
        if not n or self._q("SELECT 1 FROM share_journal WHERE fund=? AND event='income' AND ref=?", r.fund, day):
            return True
        x = self.feed.income(r.fund, day, today)
        if x is None:
            if not self.feed.later_income_exists(r.fund, day, today):
                return False
            self._alert(today, r.fund, f"no income published for {day}; skipped")
            return True
        inc = (n / 10000 * x).quantize(CENT, ROUND_DOWN)
        if inc < 0:
            raise LedgerError(f"negative income for {r.fund} on {day}")
        if inc:
            lot = self._q("SELECT id, shares FROM lots WHERE fund=? AND source='income'", r.fund)
            if lot:
                self.db.execute("UPDATE lots SET shares=? WHERE id=?", (str(D(lot[0]["shares"]) + inc), lot[0]["id"]))
            else:
                self.db.execute("INSERT INTO lots (fund,trade_date,confirm_date,redeemable_from,shares,source) VALUES (?,?,?,?,?,'income')", (r.fund, day, day, day, str(inc)))
            self._move_shares(today, "income", day, r.fund, inc)
            for o in self._q("SELECT id, shares FROM orders WHERE fund=? AND status='pending' AND sell_all=1 ORDER BY id LIMIT 1", r.fund):
                self.db.execute("UPDATE orders SET shares=? WHERE id=?", (str(D(o["shares"]) + inc), o["id"]))
        return True

    def _confirm(self, r, o, today):
        nav = D(1) if r.kind == "money" else self.feed.nav(r.fund, o["trade_date"], today)
        if nav is None:
            return False
        if nav <= 0:
            raise LedgerError(f"bad NAV {nav} for {r.fund} {o['trade_date']}")
        if o["side"] == "sell":
            shares, gross, fee = self._take_lots(r, o, nav, today)
            net = gross - fee
            due = self._trading(o["trade_date"], r.arrive_days)
            self._post(today, "sell_confirmed", o["id"], fund=-gross, fee=fee, sell_transit=net)
            if net:
                self.db.execute("INSERT INTO transit (account,fund,due,amount,ref) VALUES ('sell_transit',?,?,?,?)", (r.fund, due, str(net), str(o["id"])))
            amount = net
        else:
            amount = D(o["amount"]); net, fee = (amount, ZERO) if o["side"] == "reinvest" else r.buy_split(amount)
            shares = money(net / nav)
            self._post(today, f"{o['side']}_confirmed", o["id"], buy_transit=-amount, fund=net, fee=fee)
            if shares:
                self.db.execute("INSERT INTO lots (fund,trade_date,confirm_date,redeemable_from,shares,source) VALUES (?,?,?,?,?,?)",
                    (r.fund, o["trade_date"], o["confirm_date"], self._trading(o["confirm_date"], r.redeemable_after), str(shares), f"order {o['id']}"))
                self._move_shares(today, f"{o['side']}_confirmed", o["id"], r.fund, shares)
        self.db.execute("UPDATE orders SET status='confirmed', nav=?, fee=?, confirmed_shares=?, confirmed_amount=? WHERE id=?",
                        (str(nav), str(fee), str(shares), str(amount), o["id"]))
        return True

    def _take_lots(self, r, o, nav, today):
        """First in, first out. Holding days run from the lot's confirmation to this confirmation."""
        want = left = D(o["shares"]); fee = ZERO
        for lot in self._q("SELECT * FROM lots WHERE fund=? AND redeemable_from<=? ORDER BY confirm_date, id", r.fund, o["trade_date"] if r.kind == "nav" else o["confirm_date"]):
            if not left:
                break
            use = min(left, D(lot["shares"])); left -= use
            fee += use * nav * r.sell_rate(_days(lot["confirm_date"], o["confirm_date"]))
            if use == D(lot["shares"]):
                self.db.execute("DELETE FROM lots WHERE id=?", (lot["id"],))
            else:
                self.db.execute("UPDATE lots SET shares=? WHERE id=?", (str(D(lot["shares"]) - use), lot["id"]))
        if left:
            raise LedgerError(f"order {o['id']}: {left} shares missing")
        self._move_shares(today, "sell_confirmed", o["id"], r.fund, -want)
        return want, money(want * nav), money(fee)

    def _apply_action(self, r, act, today):
        ex, kind, x, pay = act; f = r.fund
        if x <= 0:
            raise LedgerError(f"bad {kind} {act}")
        if self._q("SELECT 1 FROM orders WHERE fund=? AND status='confirmed' AND trade_date>=?", f, ex):
            raise LedgerError(f"{f}: {kind} of {ex} arrived after later orders were confirmed")
        lots = self._q("SELECT * FROM lots WHERE fund=? AND trade_date<?", f, ex)
        held = sum((D(l["shares"]) for l in lots), ZERO); ref = f"{kind} {ex}"
        self.db.execute("INSERT INTO actions_done VALUES (?,?,?)", (f, ex, kind))
        if not held:
            return
        if kind == "split":
            for l in lots:
                self.db.execute("UPDATE lots SET shares=? WHERE id=?", (str(money(D(l["shares"]) * x)), l["id"]))
            new = sum((D(l["shares"]) for l in self._q("SELECT shares FROM lots WHERE fund=? AND trade_date<?", f, ex)), ZERO)
            self._move_shares(today, "split", ref, f, new - held)
            room = new                                           # pending redemptions were placed in old units
            for o in self._q("SELECT id, shares FROM orders WHERE fund=? AND side='sell' AND status='pending' ORDER BY id", f):
                s = min(room, money(D(o["shares"]) * x)); room -= s
                self.db.execute("UPDATE orders SET shares=? WHERE id=?", (str(s), o["id"]))
            return
        cash = money(held * x)
        if not cash:
            return
        if r.dividend == "cash":
            self._post(today, "dividend", ref, fund=-cash, div_transit=cash)
            self.db.execute("INSERT INTO transit (account,fund,due,amount,ref) VALUES ('div_transit',?,?,?,?)", (f, pay, str(cash), ref))
        else:
            cur = self.db.execute("INSERT INTO orders (client_id,fund,side,amount,submitted_at,trade_date,confirm_date,status) VALUES (?,?,'reinvest',?,?,?,?,'pending')",
                                  (f"{f} {ref}", f, str(cash), today, ex, self._trading(ex, r.confirm_days)))
            self._post(today, "dividend_reinvest", cur.lastrowid, fund=-cash, buy_transit=cash)


def rules_from_store(store, fund, platform="alipay", **overrides):
    """Rules from the latest fee snapshot. Historic fees are unknown: using today's for the past is an assumption."""
    snap = {r["item"]: r for r in store.db.execute("SELECT * FROM records WHERE dataset='fee' AND fund=? ORDER BY report_date", (fund,))}
    pick = lambda name: json.loads(next(snap[k] for k in (name, f"{name}（前端）") if k in snap)["payload"])
    buy, sell = parse_fee_tables(pick("申购费率"), pick("赎回费率"))
    s = json.loads(store.db.execute("SELECT payload FROM records WHERE dataset='purchase_status' AND fund=? ORDER BY report_date DESC LIMIT 1", (fund,)).fetchone()[0])
    day = next(iter(snap.values()))["report_date"]
    note = "no discount" if platform == "none" else "verified in the app in December 2026, assumed for earlier dates" if (platform, fund) in DISCOUNT_SEEN else "unverified assumption"
    base = dict(discount=PLATFORM_DISCOUNT[platform], kind="money" if s["基金类型"].startswith("货币") else "nav", min_buy=D(str(s["购买起点"])), daily_buy_limit=D(str(s["日累计限定金额"])),
                buy_open=s["申购状态"] in ("开放申购", "限大额"), sell_open=s["赎回状态"] == "开放赎回",
                source=f"fee table and subscription status fetched {day}, applied to all dates as an assumption; settlement days are configured, not sourced; platform {platform}: pays {PLATFORM_DISCOUNT[platform]} of the list fee ({note})")
    return FundRules(fund=fund, buy_tiers=buy, sell_tiers=sell, **(base | overrides))
