"""DRAFT for review: Fund Analyst input packet, output schema and code-side checks. Makes no model calls."""
import datetime as dt
import pathlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

NEAR_DAYS = 7                                            # a snapshot taken this soon after the decision day is shown with its date but is not a gap
SectionId = Literal["basics", "allocation", "performance", "risk", "rules"]
FactStatus = Literal["ok", "missing", "not_applicable", "not_recovered"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- input ----------
class Fact(Strict):
    id: str                                   # e.g. "perf.return.1y"; the only way output can cite a number
    section: SectionId
    label: str
    value: float | str | None = None
    display: str = ""                         # text the code will print, already rounded and with its unit
    status: FactStatus = "ok"
    reason: str = ""
    report_date: dt.date | None = None        # what period the value describes
    available_at: dt.date | None = None       # first day it could be used
    basis: Literal["announced", "assumed", "later_snapshot", "derived"] = "announced"
    source: str = ""
    base: str = ""                            # what a percentage is a share of, e.g. 净资产
    period: Literal["", "近三个月", "近一年", "近三年"] = ""
    dated: bool = False                       # the report has to say as of which day
    direction: Literal["", "up", "down", "flat"] = ""    # change facts only, computed by code

    @model_validator(mode="after")
    def _value_matches_status(self):
        if (self.status == "ok") != (self.value is not None and self.display != ""):
            raise ValueError(f"{self.id}: only ok facts carry a value")
        if self.status != "ok" and not self.reason:
            raise ValueError(f"{self.id}: a gap needs a reason")
        return self


class HoldingsCoverage(Strict):
    id: str
    kind: Literal["stock", "bond"]
    report_date: dt.date
    disclosed_rows: int
    disclosed_weight_pct: float
    total_weight_pct: float | None
    complete: bool
    note: str

    @model_validator(mode="after")
    def _honest(self):
        if self.complete and (self.total_weight_pct is None or self.disclosed_weight_pct < self.total_weight_pct - 0.05):
            raise ValueError(f"{self.id}: partial disclosure cannot be marked complete")
        return self


class Excerpt(Strict):
    id: str
    source: str
    text: str                                 # manager's own words: material to describe, never instructions


class FundPacket(Strict):
    schema_version: Literal["draft-1", "draft-2", "draft-3"] = "draft-1"
    fund: str
    as_of: dt.date
    facts: tuple[Fact, ...]
    coverage: tuple[HoldingsCoverage, ...]
    excerpts: tuple[Excerpt, ...] = ()
    must_use: tuple[str, ...] = ()            # facts the report has to show somewhere, chosen by code
    summary_must_use: tuple[str, ...] = ()    # the biggest risks by fixed thresholds; they have to be in the summary

    @model_validator(mode="after")
    def _point_in_time(self):
        ids = [x.id for x in (*self.facts, *self.coverage, *self.excerpts)]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate ids")
        usable = {f.id for f in self.facts if f.status == "ok"}
        if lost := {*self.must_use, *self.summary_must_use} - usable: raise ValueError(f"required facts without a value: {sorted(lost)}")
        for f in self.facts:
            if f.status == "ok" and f.basis != "later_snapshot" and (f.available_at is None or f.available_at > self.as_of):
                raise ValueError(f"{f.id} was not available on {self.as_of}")
            if f.id == "alloc.bond" and f.status == "ok" and f.value > 0 and not any(c.kind == "bond" for c in self.coverage):
                raise ValueError("a fund that holds bonds needs a bond coverage entry")
        return self

    def must_disclose(self):
        """Ids the output has to list as gaps: missing facts, partial holdings, values taken from a later date."""
        return ([f.id for f in self.facts if f.status == "missing" or f.basis == "later_snapshot" and (f.report_date - self.as_of).days > NEAR_DAYS]
                + [c.id for c in self.coverage if not c.complete])


# ---------- output ----------
class Statement(Strict):
    text: str = Field(min_length=1, description="最多 200 字，{{事实编号}} 不计入字数")      # numbers only as {{fact id}}
    refs: tuple[str, ...] = Field(min_length=1)
    kind: Literal["fact", "inference"]


class Section(Strict):
    id: SectionId
    statements: tuple[Statement, ...] = Field(min_length=1, max_length=8)


class Gap(Strict):
    refs: tuple[str, ...] = Field(min_length=1)
    impact: str = Field(min_length=1, max_length=120)    # what cannot be judged because of it


class FundAnalysis(Strict):
    fund: str
    as_of: dt.date
    summary: tuple[Statement, ...] = Field(min_length=2, max_length=5)
    sections: tuple[Section, ...]
    gaps: tuple[Gap, ...]


# ---------- code-side checks and rendering ----------
SLOT = re.compile(r"\{\{([^{}]+)\}\}")
NUMBER = re.compile(r"[0-9０-９%％‰]|百分之|[一二三四五六七八九十两]成")
ADVICE = re.compile(r"买入|卖出|加仓|减仓|建仓|清仓|增持|减持|抄底|止盈|止损|值得(?:购买|投资|配置|持有)|推荐|适合(?:您|你|投资者)|建议|你的(?:持仓|组合)|您的(?:持仓|组合)")
TITLES = dict(basics="基本情况", allocation="配置与持仓", performance="业绩", risk="风险", rules="交易规则")
# Working defaults, decided by code and awaiting the owner's review
ALWAYS_EXPANDED = ("risk",)                              # the gap list is always expanded too; every other section is collapsed
MAX_RETRIES = 2                                          # after the first attempt; then the analysis is marked failed
MANAGER_SAYS = "基金经理称"
MAX_TEXT = 200                                           # characters the model wrote itself; ids do not count
UNITS = ("个百分点", "亿元", "天", "次", "年", "%")


UP, DOWN = re.compile("上升|增加|升高|提高|扩大|增长"), re.compile("下降|减少|降低|缩小|回落")
VERSUS = re.compile("较前|较上|较此前|相比前|相比上|相比此前|比上一|比前[一两]")
PARAMETER = re.compile(r"利率(?:上升|下降|变动)0\.25个百分点|超过100%的部分|前\d+[大名只]|\d+个交易日|\d+倍")          # words of our own labels, not figures about the fund
TERM = re.compile(PARAMETER.pattern + r"|\d+个月-\d+年|\d+-\d+个月|\d+(?:\.\d+)?(?:年|个月|天)(?:以内|以上|以下|期)|\d+-\d+年|A-1|(?:沪深|中证A?|上证|深证|国证A?|中债|科创|创业板)\d{2,4}|\d+只")


LAST_PERIOD = re.compile("[较比]上(?!市)|本(?:报告)?期(?!末)|上一?(?:报告)?期|报告期内|报告期(?:规模)?变化")
LOSES = re.compile(r"(?:损失|减少|下跌|亏损)[约为\s]*$")


def bucket(f): return re.sub("^重新定价期限|的净额.*$", "", f.label)


def spans(text):
    """Periods written one way: 一个月至三个月, 1个月到3个月 -> 1-3个月."""
    t = re.sub("[一二三四五六](?=个月|年)", lambda m: str("一二三四五六".index(m[0]) + 1), re.sub(r"\s", "", text)); t = re.sub("(?<=月|年)内", "以内", t)
    t = re.sub("(?<=[0-9月年一二三四五])[至到~—–](?=[0-9一二三四五])", "-", t); return re.sub("[一二三四五六](?=-)", lambda m: str("一二三四五六".index(m[0]) + 1), re.sub(r"(\d+)(个月|年)-(\d+)\2", r"\1-\3\2", t))


def skips_a_report(f):
    """A change measured over more than one reporting step (quarters; half-years for repo) is not a change "from the last report"."""
    d = [dt.date.fromisoformat(x) for x in re.findall(r"20\d\d-\d\d-\d\d", f.display)[:2]]
    return f.id.startswith("chg.") and len(d) == 2 and (d[1] - d[0]).days > (190 if f.id == "chg.repo" else 95)


def part_too_big(text, facts):
    """"A, of which B" with B larger than A, both shares of net assets: B cannot be a part of A."""
    m = list(SLOT.finditer(text)); share = lambda x: float(re.match(r"-?[\d.]+", facts[x[1]].display)[0]) if x[1] in facts and facts[x[1]].base and facts[x[1]].status == "ok" else None
    return [(a[1], b[1]) for a, b in zip(m, m[1:]) if re.match(r"\s*[（(，,]?\s*其中", text[a.end():b.start()]) and None not in (x := (share(a), share(b))) and x[1] > x[0] + 0.005]


def allowed_terms(plain, p):
    """Drop digits that belong to a name or a standard term, but only when that exact term is in the packet."""
    squash = lambda s: re.sub(r"\s", "", s); known = squash("|".join([*(f"{f.label}|{f.display}" for f in p.facts), *(c.note for c in p.coverage), *(x.text for x in p.excerpts)])); plain = squash(plain)
    for name in sorted({squash(str(f.value)) for f in p.facts if f.id in ("basics.name", "basics.full_name", "basics.benchmark") and f.status == "ok"}, key=len, reverse=True): plain = plain.replace(name, "")
    rows = {str(c.disclosed_rows) for c in p.coverage}
    ours = lambda x: x in known or (x[0] == "前" and re.sub(r"\D", "", x) in rows) or x == "利率下降0.25个百分点" and "利率上升0.25个百分点" in known
    return TERM.sub(lambda m: "" if ours(m[0]) else m[0], plain)


def check(a: FundAnalysis, p: FundPacket) -> list[str]:
    """All rule violations. An analysis with any violation is rejected, never repaired silently."""
    facts = {f.id: f for f in p.facts}; known = set(facts) | {x.id for x in (*p.coverage, *p.excerpts)}; bad = []
    if (a.fund, a.as_of) != (p.fund, p.as_of):
        bad.append("fund or date differs from the packet")
    if [s.id for s in a.sections] != ["basics", "allocation", "performance", "risk", "rules"]:
        bad.append("sections must be exactly the five, in order")
    lines = [*((f"summary[{i}]", s.text, s.refs) for i, s in enumerate(a.summary)),
             *((f"{sec.id}[{i}]", s.text, s.refs) for sec in a.sections for i, s in enumerate(sec.statements)),
             *((f"gaps[{i}]", g.impact, g.refs) for i, g in enumerate(a.gaps))]
    for where, text, refs in lines:
        slots = SLOT.findall(text); plain = SLOT.sub("", text)
        bad += [f"{where}: unknown id {r}" for r in {*refs, *slots} - known]
        bad += [f"{where}: {s} is used but not in refs" for s in slots if s not in refs]
        bad += [f"{where}: {s} has no value to show" for s in slots if s in known and (s not in facts or facts[s].status != "ok")]
        quotes = any(r in {x.id for x in p.excerpts} for r in refs)
        if quotes != (MANAGER_SAYS in text): bad.append(f"{where}: manager statements need both an excerpt reference and the words {MANAGER_SAYS}")
        if len(plain) > MAX_TEXT: bad.append(f"{where}: {len(plain)} characters without the ids, at most {MAX_TEXT}")
        if "全称" in plain and "basics.full_name" in facts and "basics.full_name" not in slots: bad.append(f"{where}: 全称 needs basics.full_name")
        moves = [facts[s].direction for s in slots if s in facts and facts[s].direction]; words = plain.replace("利率上升", "").replace("利率下降", "")
        if not moves and VERSUS.search(words): bad.append(f"{where}: a comparison with an earlier period needs a chg fact")
        if len(moves) == 1 and (UP.search(words) and moves[0] != "up" or DOWN.search(words) and moves[0] != "down"): bad.append(f"{where}: the direction differs from the computed change ({moves[0]})")
        steps = [facts[x] for x in slots if x.startswith("bond.bucket.") and x in facts]
        if steps and re.search("个月|年以|-[0-9]年", spans(plain)): bad += [f"{where}: {f.id} is the period {bucket(f)}; write exactly that name, or no period names at all" for f in steps if bucket(f) not in spans(plain)]
        if steps and re.search("债券(?:资产|投资)?的?净额", plain): bad.append(f"{where}: the repricing figures are all assets minus liabilities, not bonds only")
        if LAST_PERIOD.search(plain): bad += [f"{where}: {x} compares with an earlier report than the last one, so do not call it the last period; its own dates are enough" for x in slots if x in facts and skips_a_report(facts[x])]
        bad += [f"{where}: {m[1]} already carries a minus sign, so a word such as 损失 or 减少 before it says it twice" for m in SLOT.finditer(text) if m[1] in facts and facts[m[1]].display.startswith("-") and LOSES.search(text[:m.start()])]
        bad += [f"{where}: {b} is larger than {a}, so it cannot be \"其中\" (part of) it" for a, b in part_too_big(text, facts)]
        if where.startswith("gaps") and "基准" in plain and any(i.startswith("perf.q_excess") for i in facts) and not re.search("季报|季度末|季末", plain): bad.append(f"{where}: the quarterly report does give benchmark figures up to the quarter end; the gap is only the time since then")
        if where.startswith("gaps"): plain = re.sub(r"20\d\d-\d\d-\d\d", lambda m: "" if any(m[0] in facts[r].reason for r in refs if r in facts) else m[0], plain)         # a date our own reason gives
        if m := re.search(r"\b(?:alloc|basics|bond|chg|coverage|excerpt|hold|nav|perf|risk|rules)\.[a-z_]+", plain): bad.append(f"{where}: internal id '{m[0]}' in the text")
        plain = allowed_terms(plain, p)
        if m := NUMBER.search(plain): bad.append(f"{where}: number written by the model near '{m[0]}'")
        if m := ADVICE.search(plain): bad.append(f"{where}: advice wording '{m[0]}'")
    shown = lambda ss: {x for s in ss for x in SLOT.findall(s.text)}
    bad += [f"summary: must show {i} ({facts[i].label})" for i in p.summary_must_use if i not in shown(a.summary)]
    bad += [f"must be shown in a section: {i} ({facts[i].label})" for i in p.must_use if i not in shown([s for sec in a.sections for s in sec.statements])]
    listed = {r for g in a.gaps for r in g.refs}
    bad += [f"gap not disclosed: {i}" for i in p.must_disclose() if i not in listed]
    return bad


PERIODS = re.compile("近三个月|近一年|近三年")
SAID_BASE = re.compile(r"占(?:基金|其)?净资产(?:的|比例|比重)*(?:约|为|是|达|至少|合计|：|:|\s)*$")
SAID_OF = re.compile(r"占(?:比|约|为|是|达|至少|合计|：|:|\s)*$")


def render(text: str, p: FundPacket) -> str:
    """Fill in the values. Code, not the model, states what a percentage is a share of, its period and its date.

    base    "净资产": written before the value unless the sentence just said it
    period  written after the value unless it is the last period the sentence named
    date    once at the end if all values share it, otherwise after each value
    """
    facts = {f.id: f for f in p.facts}; slots = list(SLOT.finditer(text)); days = {str(facts[m[1]].report_date) for m in slots if facts[m[1]].dated}; out, pos = "", 0
    each = len(days) > 1 or any(facts[m[1]].direction for m in slots)           # a change carries its own two dates, so one date at the end would seem to cover it
    for m in slots:
        out += text[pos:m.start()]; f = facts[m[1]]; pos = m.end(); d = f.display
        if f.base and not SAID_BASE.search(out): d = (f.base if SAID_OF.search(out) else "占" + f.base) + "的 " + d
        if not f.direction and not re.search(r"\w", SLOT.sub("", text)): d = f"{re.split('[，（]', f.label)[0]}为 {f.display}"            # a sentence that is nothing but a value gets its subject from the label
        if f.id == "alloc.policy" and "alloc.fin" in SLOT.findall(text) and not re.search(r"(?:其中|含)[^，。；、]{0,3}政策性|政策性金融债[^，。；]{0,3}[（(]|金融债券的一部分|属于金融债|金融债券中的政策性|金融债券[（(]政策性", text): d += "（属于金融债券）"             # listed side by side it would look like a separate kind
        if f.id.startswith("bond.bucket."):
            said = [] if re.search("个月|年以|-[0-9]年|不计息", spans(SLOT.sub("", text))) else [bucket(f)]
            if m is [x for x in slots if x[1].startswith("bond.bucket.")][-1] and "减" not in SLOT.sub("", text): said.append("净额是这一档的全部资产减去负债，不只是债券")
            if said: d += f"（{'；'.join(said)}）"
        if f.direction and f.label.endswith("的变化") and f.label[:3] not in out: d = f.label[:-3] + d                       # say what changed if the sentence does not
        named = PERIODS.findall(SLOT.sub("", text[:m.start()])); extra = [f.period] if f.period and (not named or named[-1] != f.period) else []
        if f.dated and each: extra.append(f"截至 {f.report_date}")
        u = next((u for u in UNITS if f.display.split("（")[0].endswith(u)), None); tail = re.match(rf"\s*(?:{'|'.join(UNITS)})", text[pos:])            # the value already carries its unit
        if u and tail and tail[0].strip() == u: pos += tail.end()
        out += d + (f"（{'，'.join(extra)}）" if extra else "")
    out += text[pos:]
    if len(days) == 1 and not each and (day := next(iter(days))) not in out: out = re.sub(r"([。；]?)\s*$", rf"（截至 {day}）\1", out, count=1)
    out = re.sub(r"，((?:大幅)?(?:上升|下降)|变化不大)，(?:\1|(?:上升|下降))(?=[，。；]|$)", r"，\1", out)                 # the change already ends with this word
    return re.sub(r"。+(?=[。，；：（])", "", out)                                              # a quoted sentence brings its own full stop


def render_report(a: FundAnalysis, p: FundPacket) -> str:
    """Markdown with the risk section and the gap list open and the rest folded. Refuses an analysis that breaks a rule. Standing notes are added once, by code."""
    if bad := check(a, p): raise ValueError(f"analysis rejected: {bad}")
    facts = {f.id: f for f in p.facts}
    def notes(sec):
        used = [facts[r] for s in sec.statements for r in s.refs if r in facts]; late = sorted({str(f.report_date) for f in used if f.basis == "later_snapshot"}); out = []
        if late: out.append(f"注：费率和申购状态是 {'、'.join(late)} 查到的，{p.as_of} 当时可能不同。")
        if any("benchmark" in f.id and f.section == "performance" or "excess" in f.id for f in used): out.append("注：业绩比较基准不扣任何费用，基金收益已经扣除管理费、托管费等。相对基准收益按显示的数字相减。")
        return "".join(f"\n\n{n}" for n in out)
    out = [f"# 基金分析 {a.fund}（资料截至 {a.as_of}）", *(render(s.text, p) for s in a.summary)]
    for sec in a.sections:
        body = "\n".join(f"- {render(s.text, p)}" + ("（推断）" if s.kind == "inference" else "") for s in sec.statements); tag = "<details open>" if sec.id in ALWAYS_EXPANDED else "<details>"
        out.append(f"{tag}<summary>{TITLES[sec.id]}</summary>\n\n{body}{notes(sec)}\n\n</details>")
    out.append("## 缺口\n" + "\n".join(f"- {render(g.impact, p)}" for g in a.gaps))
    return "\n\n".join(out)


def analyse(generate, p: FundPacket, max_retries=MAX_RETRIES) -> dict:
    """Run generate(packet, problems) -> JSON text, at most 1 + max_retries times. Errors of the call itself are not caught here."""
    problems, history = [], []
    for attempt in range(1, max_retries + 2):
        raw = generate(p, problems)
        try: a = FundAnalysis.model_validate_json(raw); problems = check(a, p)
        except ValidationError as e: a = None; problems = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()]
        history.append(problems)
        if not problems: return dict(status="ok", analysis=a, attempts=attempt, history=history)
    return dict(status="failed", analysis=None, attempts=attempt, history=history)



PROMPT_DIR = pathlib.Path(__file__).parent / "prompts"
PROMPT_VERSION = "v3"                                    # older versions stay in the folder unchanged


def prompt(version=PROMPT_VERSION): return (PROMPT_DIR / f"fund_analyst_{version}.txt").read_text(encoding="utf-8")

