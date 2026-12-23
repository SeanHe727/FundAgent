"""Point-in-time store: every record carries report_date, published_at and available_at.

available_at is the first trading day strictly after published_at. A record with an unknown
publication date is stored with available_at NULL and is never returned by as_of().

basis says where published_at came from:
  announced  date of the fund's own report announcement
  snapshot   the day we fetched a current-only value (fees, subscription status), China time
  assumed    not published by the source; NAV and dividends are taken as public on their own date
  unknown    no date can be justified; never available
"""
import bisect
import datetime as dt
import json
import re
import sqlite3

STOCK_CAP = 100                       # Eastmoney returns at most 100 stock rows per quarter
TOP_N = {"stock": 10, "bond": 5}      # what a quarterly report is relied on to disclose

SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar (trade_date TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS records (
  dataset TEXT NOT NULL, fund TEXT NOT NULL, report_date TEXT NOT NULL, item TEXT NOT NULL,
  payload TEXT NOT NULL, published_at TEXT, available_at TEXT,
  basis TEXT NOT NULL CHECK (basis IN ('announced','snapshot','assumed','unknown')),
  PRIMARY KEY (dataset, fund, report_date, item),
  CHECK (available_at IS NULL OR available_at > published_at),
  CHECK (basis <> 'unknown' OR (published_at IS NULL AND available_at IS NULL)));
CREATE INDEX IF NOT EXISTS records_available ON records (available_at, fund, dataset);
CREATE TABLE IF NOT EXISTS holdings_quality (
  fund TEXT, kind TEXT, report_date TEXT, rows INTEGER, weight REAL, truncated INTEGER,
  PRIMARY KEY (fund, kind, report_date));
"""
_CN = {c: i for i, c in enumerate("〇一二三四五六七八九")} | {"零": 0, "○": 0, "0": 0}


def iso(d):
    if isinstance(d, dt.datetime):
        d = d.date()
    return d.isoformat() if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)[:10]).isoformat()


def quarter_end(year, quarter):
    return f"{year}-{('03-31', '06-30', '09-30', '12-31')[quarter - 1]}"


def parse_report_title(title):
    """'...2025年第3季度报告' -> (2025, 'Q3'); interim -> 'H1', annual -> 'FY'; None if not a full report."""
    if re.search("摘要|提示|英文", title):
        return None
    title = re.sub(r"[〇零○0一二三四五六七八九]{4}(?=\s*年)", lambda m: "".join(str(_CN[c]) for c in m[0]), title)
    m = re.search(r"(20\d\d)\s*年", title)
    if not m:
        return None
    rest = title[m.end():]
    if q := re.search(r"第?\s*([1-4一二三四])\s*季度?报", rest):
        return int(m[1]), f"Q{_CN.get(q[1], q[1])}"
    if re.search("中期报告|半年度报告", rest):
        return int(m[1]), "H1"
    return (int(m[1]), "FY") if re.search("年度报告", title[m.start():]) else None


def report_dates(announcements):
    """{(year, kind): date} from (title, date) pairs. With a correction on file the later date is used."""
    out = {}
    for title, day in announcements:
        if key := parse_report_title(title):
            out[key] = max(out.get(key, ""), iso(day))
    return out


def holding_published_at(kind, year, quarter, rank, dates, confirmed=False):
    """Publication date of one holdings row, or None when it cannot be justified.

    rank is 1-based by weight within the quarter. Only the top rows rely on the quarterly report.
    Remaining Q2/Q4 stock rows come from the interim/annual report. A lower-ranked bond counts only
    if it was individually confirmed as printed in that quarterly report. Everything else is unknown.
    """
    if rank <= TOP_N[kind] or (kind == "bond" and confirmed):
        return dates.get((year, f"Q{quarter}"))
    if kind == "stock" and quarter in (2, 4):
        return dates.get((year, "H1" if quarter == 2 else "FY"))
    return None


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._days = None                 # cached calendar

    def set_calendar(self, days):
        self._days = None
        self.db.executemany("INSERT OR IGNORE INTO calendar VALUES (?)", [(iso(d),) for d in days])

    def next_trading_day(self, day):
        """First trading day strictly after day; None when the calendar does not reach that far."""
        if self._days is None:
            self._days = [r[0] for r in self.db.execute("SELECT trade_date FROM calendar ORDER BY 1")]
        days, day = self._days, iso(day)
        return days[bisect.bisect_right(days, day)] if days and days[0] <= day < days[-1] else None

    def add(self, dataset, fund, report_date, item, payload, published_at, basis):
        if not published_at:
            published_at, basis = None, "unknown"
        else:
            published_at = iso(published_at)
        available = self.next_trading_day(published_at) if published_at else None
        self.db.execute("INSERT OR REPLACE INTO records VALUES (?,?,?,?,?,?,?,?)",
                        (dataset, fund, iso(report_date), str(item), json.dumps(payload, ensure_ascii=False, default=str),
                         published_at, available, basis))

    def add_holdings(self, fund, kind, year, quarter, rows, dates, confirmed=()):
        """rows: dicts with code, name, weight, value; confirmed: bond codes found in the report. Returns True if the quarter looks truncated."""
        rows = sorted(rows, key=lambda r: (-r["weight"], -(r.get("value") or 0), r["code"]))
        end, truncated = quarter_end(year, quarter), kind == "stock" and len(rows) >= STOCK_CAP
        for rank, r in enumerate(rows, 1):
            self.add(f"{kind}_holding", fund, end, r["code"], r | {"rank": rank},
                     holding_published_at(kind, year, quarter, rank, dates, r["code"] in confirmed), "announced")
        self.db.execute("INSERT OR REPLACE INTO holdings_quality VALUES (?,?,?,?,?,?)",
                        (fund, kind, end, len(rows), round(sum(r["weight"] for r in rows), 2), int(truncated)))
        return truncated

    def latest(self, day, fund, dataset):
        """The most recent period of a dataset already usable on `day`, or None. Later reports stay invisible."""
        rows = self.as_of(day, fund, dataset)
        return max(rows, key=lambda r: r["report_date"]) if rows else None

    def as_of(self, day, fund=None, dataset=None, strict=False):
        """Records usable for a decision made on `day`. strict=True also drops assumed dates."""
        sql, args = "SELECT * FROM records WHERE available_at IS NOT NULL AND available_at <= ?", [iso(day)]
        if fund:
            sql += " AND fund = ?"; args.append(fund)
        if dataset:
            sql += " AND dataset = ?"; args.append(dataset)
        if strict:
            sql += " AND basis <> 'assumed'"
        rows = self.db.execute(sql + " ORDER BY dataset, fund, report_date, item", args)
        return [dict(r) | {"payload": json.loads(r["payload"])} for r in rows]
