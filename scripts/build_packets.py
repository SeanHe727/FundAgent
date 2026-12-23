"""Build Fund Analyst packets from the point-in-time store. No model calls.

Everything is read through Store.as_of / Store.latest, so a report published after the decision day cannot enter.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from investment_agent.disclosure import Store, parse_report_title, quarter_end
from investment_agent.fund_analyst_draft import NEAR_DAYS, Excerpt, Fact, FundPacket, HoldingsCoverage
from investment_agent.issuers import issued_by
from investment_agent.ledger import DISCOUNT_SEEN, rules_from_store
from investment_agent.long_report import derived, public_debt, rating_scope
from investment_agent.metrics import compute
from investment_agent.nav_checks import nav_checks
from investment_agent.quarterly import BOND_IDS

CASES = [("006662", "2025-10-29"), *((f, "2026-12-21") for f in ("006662", "100038", "000171")), *((f, "2025-11-03") for f in ("050027", "000171", "100038", "000009")), ("006662", "2026-04-30")]
LAB = {"return": "收益率", "volatility": "年化波动率", "max_drawdown": "最大回撤", "recovery_days": "回撤恢复天数", "benchmark_return": "业绩比较基准收益率", "excess_return": "相对基准收益"}; WIN = {"3m": "近三个月", "1y": "近一年", "3y": "近三年"}
pct = lambda x, n=2: f"{x * 100:.{n}f}%"
yi = lambda x: f"{x / 1e8:.2f} 亿元"


def need_newest(s, fund, as_of):
    """Refuse to work from an older report when a newer one was already published but never extracted."""
    for dataset, kinds in (("quarterly_extract", ("Q1", "Q2", "Q3", "Q4")), ("bond_risk", ("H1", "FY"))):
        keys = [k for r in s.as_of(as_of, fund, "report") if (k := parse_report_title(r["payload"]["title"])) and k[1] in kinds]
        want = max((quarter_end(y, int(k[1]) if k[0] == "Q" else 2 if k == "H1" else 4) for y, k in keys), default=None); have = s.latest(as_of, fund, dataset)
        if want and (not have or have["report_date"] < want): raise LookupError(f"{fund} {as_of}: report for {want} is published but not extracted ({dataset} has {have and have['report_date']})")


NA = "净资产"
STEP = {"size": 0.10, "leverage": 0.03, "repo": 0.03, "stock": 0.05}      # a change counts from here on (relative for size, share of net assets otherwise); five times that is large


def change_text(kind, now, day, old):
    """(display, direction, size in steps) of the larger of the changes since the two earlier reports. old: [(day, value)]."""
    diff = lambda v: now / v - 1 if kind == "size" else now - v; d0, v0 = max(old, key=lambda x: (abs(diff(x[1])), x[0])); d = diff(v0); n = abs(d) / STEP[kind]
    show = yi if kind == "size" else pct; word = "变化不大" if n < 1 else ("大幅" if n >= 5 else "") + ("上升" if d > 0 else "下降")
    amount = f"{abs(d) * 100:.1f}%" if kind == "size" else f"{abs(round(now * 100, 2) - round(v0 * 100, 2)):.2f} 个百分点"
    return f"从 {d0} 的 {show(v0)}到 {day} 的 {show(now)}，{'增加' if d >= 0 else '减少'} {amount}，{word}", "flat" if n < 1 else "up" if d > 0 else "down", n


def changes(s, as_of, fund, q, past, ok, lev):
    """Changes against the two earlier reports of the same kind -> [(fact id, size in steps)]."""
    out = []; share = lambda x: (next((a["amount"] for a in x["assets"] if a["label"] == "其中：股票"), None) or 0.0) / x["nav_total"]
    def put(kind, label, rec, old, f, section):
        if not old: return
        text, way, n = change_text(kind, f(rec["payload"]), rec["report_date"], [(x["report_date"], f(x["payload"])) for x in old]); ok(f"chg.{kind}", section, label, text, text, "", "derived", rec=rec, dated=False, direction=way); out.append((f"chg.{kind}", n))
    put("size", "全部份额净资产的变化", q, past, lambda x: x["nav_total"], "basics"); put("leverage", "总资产与净资产之比的变化", q, past, lev, "allocation")
    if any(share(x["payload"]) > 0 for x in (q, *past)): put("stock", "股票占净资产的变化", q, past, share, "allocation")
    b = s.latest(as_of, fund, "bond_risk"); old = earlier(s, as_of, fund, b) if b else []; repo = lambda x: derived(x)["repo_ratio"]
    if b and any(repo(x["payload"]) for x in (b, *old)): put("repo", "正回购借款占净资产的变化", b, old, repo, "risk")
    return out


def reported(r, facts, ok):
    """Fund and benchmark returns printed in the quarterly report, for funds whose benchmark series is not rebuilt here."""
    for w, key in (("3m", "过去三个月"), ("1y", "过去一年"), ("3y", "过去三年")):
        x = r["returns"].get(key)
        if not x or x["fund"] is None or x["benchmark"] is None: continue
        n = 4 if not r["class_unit_nav"] else 2; more = dict(period=WIN[w], where="§3.2.1")
        for id, label, v in (("return", "收益率", x["fund"]), ("benchmark", "业绩比较基准收益率", x["benchmark"])): ok(f"perf.q_{id}.{w}", "performance", f"{WIN[w]}{label}（季报公布，截至季度末）", v, f"{v:.{n}f}%", **more)
        ok(f"perf.q_excess.{w}", "performance", f"{WIN[w]}相对基准收益（季报公布，截至季度末）", x["fund"] - x["benchmark"], f"{x['fund'] - x['benchmark'] + 0:.{n}f} 个百分点", basis="derived", **more)


def earlier(s, as_of, fund, rec):
    """The two reports of the same kind just before `rec`, among those already published."""
    return sorted((r for r in s.as_of(as_of, fund, rec["dataset"]) if r["report_date"] < rec["report_date"]), key=lambda r: r["report_date"])[-2:]


def own_class(r, fund):
    """Position of the share class this code buys. Reports usually print it first, but not always: 易方达安和中短债 lists class C (110050) before class A (110051)."""
    codes = r.get("class_codes") or []
    return codes.index(fund) if fund in codes else 0


def build(s, fund, as_of):
    need_newest(s, fund, as_of)
    q = s.latest(as_of, fund, "quarterly_extract")
    if not q: raise SystemExit(f"{fund} {as_of}: no extracted quarterly report available")
    r, facts, cov = q["payload"], [], []; Q, src = q["report_date"], f"{r_name(q)}"
    def ok(id, section, label, value, display, where="", basis="announced", rec=q, source=None, base="", dated=None, **more):
        facts.append(Fact(base=base, dated=section != "basics" if dated is None else dated, **more, id=id, section=section, label=label, value=value, display=display, report_date=rec["report_date"], available_at=rec["available_at"], basis=basis, source=source or f"{r_name(rec)} {where}".strip()))
    def gap(id, section, label, reason, status="missing"): facts.append(Fact(id=id, section=section, label=label, status=status, reason=reason))

    for id, key, label in (("name", "name", "基金简称（不是全称）"), ("manager_company", "company", "基金管理人"), ("start", "start", "合同生效日"), ("benchmark", "benchmark", "业绩比较基准"), ("risk_text", "risk_text", "基金自述风险特征")):
        if r[key] is None: gap(f"basics.{id}", "basics", label, "季报没有写"); continue
        ok(f"basics.{id}", "basics", label, r[key], r[key], "§2")
    if (m := re.match(r"(.+?基金(?:（LOF）|\(LOF\))?)(?:20|二[零〇○0])..年", next((x["payload"]["title"] for x in s.as_of(as_of, fund, "report") if parse_report_title(x["payload"]["title"]) == (int(Q[:4]), f"Q{int(Q[5:7]) // 3}")), ""))): ok("basics.full_name", "basics", "基金全称", m[1], m[1], "标题")
    now = [m for m in r["managers"] if not m["left"] or m["left"] > Q]; left = [m for m in r["managers"] if m not in now]
    ok("basics.managers", "basics", "报告期末在任基金经理", "、".join(m["name"] for m in now), "、".join(f"{m['name']}（{m['start']} 起）" for m in now), "§4.1")
    if left: ok("basics.managers_left", "basics", "已离任基金经理", "、".join(m["name"] for m in left), "、".join(f"{m['name']}（{m['left']} 离任）" for m in left), "§4.1")
    nav, i = r["nav_total"], own_class(r, fund)
    ok("basics.size_a", "basics", f"{r['classes'][i]} 期末净资产", r["class_nav"][i], yi(r["class_nav"][i]), "§3.1", dated=True); past = earlier(s, as_of, fund, q); ok("basics.size_all", "basics", "全部份额期末净资产", nav, yi(nav), "§3.1，各类份额相加", "derived", dated=True)

    b = r["bonds_total"]; ok("alloc.bond", "allocation", "债券占基金净资产", b["pct"] or 0.0, f"{b['pct'] or 0:.2f}%", "§5", base=NA)
    for x in r["bonds"]:
        if x["amount"]: ok(f"alloc.{BOND_IDS[x['label']]}", "allocation", "政策性金融债占基金净资产（是金融债券的一部分，不属于国家债券）" if x["label"] == "其中：政策性金融债" else "其他债券占基金净资产（是债券的一部分，不是另一类资产）" if x["label"] == "其他" else f"{x['label']}占基金净资产", x["pct"], f"{x['pct']:.2f}%", "§5", base=NA)
    stock = next((x["amount"] for x in r["assets"] if x["label"] == "其中：股票"), None)
    fund_held = next((x["amount"] for x in r["assets"] if x["label"] == "基金投资"), None)
    if fund_held: ok("alloc.fund", "allocation", "持有的其他基金占基金净资产" + ("，这是 ETF 联接基金，主要通过目标 ETF 投资股票" if "联接" in r["name"] else ""), fund_held / nav * 100, pct(fund_held / nav), "§5.1、§3.1", "derived", base=NA)
    if stock: ok("alloc.stock", "allocation", "股票占基金净资产", stock / nav * 100, pct(stock / nav), "§5.1、§3.1", "derived", base=NA)
    lev = lambda x: x["assets_total"]["amount"] / x["nav_total"]; ok("alloc.leverage", "allocation", "总资产与净资产之比，超过 100% 的部分是借来的钱和其他负债", lev(r), pct(lev(r)), "§5.1、§3.1", "derived")
    if r["avg_remaining_days"]: ok("alloc.remaining_days", "allocation", "平均剩余期限", r["avg_remaining_days"], f"{r['avg_remaining_days']:.0f} 天", "§5")
    for kind, key, zh in (("bond", "top_bonds", "债券"), ("stock", "stocks", "股票")):
        rows = r[key]; total = (b["pct"] or 0.0) if kind == "bond" else round((stock or 0) / nav * 100, 2)
        if not rows: continue
        for n, x in enumerate(rows, 1): ok(f"hold.{kind}.{n}", "allocation", f"已披露{zh}第 {n} 项（显示内容已包含名称和占净资产比例，不要再写名称）", x["pct"], f"{x['name']}（占净资产 {x['pct']:.2f}%）", "§5")
        w = round(sum(x["pct"] for x in rows), 2); full = w >= total - 0.05
        if kind == "bond": ok("alloc.top5", "allocation", f"季报列出的 {len(rows)} 只债券合计占净资产", w, f"{w:.2f}%", "§5", "derived", base=NA)
        else: ok("alloc.top_stocks", "allocation", f"季报列出的 {len(rows)} 只股票合计占净资产", w, f"{w:.2f}%", "§5", "derived", base=NA)
        cov.append(HoldingsCoverage(id=f"coverage.{kind}", kind=kind, report_date=Q, disclosed_rows=len(rows), disclosed_weight_pct=w, total_weight_pct=total, complete=full, note="已全部列出" if full else f"季报只列出 {len(rows)} 只，另有占净资产 {total - w:.2f}% 的{zh}没有逐只披露"))

    got = compute(s, fund, as_of); two = {(x.name, x.window): round(x.value * 100, 2) for x in got if x.value is not None and x.unit != "days"}
    for x in got:
        sec = "risk" if x.name in ("volatility", "max_drawdown", "recovery_days") else "performance"
        disp = "" if x.value is None else f"{x.value:.0f} 天" if x.unit == "days" else f"{two[('return', x.window)] - two[('benchmark_return', x.window)] + 0:.2f} 个百分点" if x.name == "excess_return" else pct(x.value)
        facts.append(Fact(id=f"{'risk' if sec == 'risk' else 'perf'}.{x.name}.{x.window}", section=sec, label=WIN[x.window] + LAB[x.name] + ("（按显示的两位小数相减）" if x.name == "excess_return" else ""), value=x.value, display=disp, status=x.status, reason=x.reason, period=WIN[x.window], dated=True,
                          report_date=x.end_date, available_at=as_of if x.value is not None else None, basis="assumed", source=f"metrics:{x.id} {x.formula} {x.base_date}~{x.end_date}"))
    bond_risk(s, fund, as_of, ok, gap, b["pct"] or 0.0, r); nav_facts(s, fund, as_of, facts, gap)
    if any(f.id.startswith("perf.benchmark") and f.status != "ok" for f in facts):
        reported({**r, "returns": r["class_returns"][i] if i else r["returns"]}, facts, ok); had = {f.id for f in facts}                         # the gap is only "up to the decision day": the quarter-end figures are there
        for n, f in enumerate(facts):
            if f.status == "missing" and f.id.startswith(("perf.benchmark_return.", "perf.excess_return.")) and f"perf.q_excess.{f.id[-2:]}" in had: facts[n] = f.model_copy(update=dict(reason=f"只缺季度末到分析日这一段；截至 {Q} 的数字季报已经公布"))
    moves = changes(s, as_of, fund, q, past, ok, lev)
    fees(s, fund, as_of, facts, gap); gap("perf.peer_rank", "performance", "同类排名", "没有可靠的历史同类数据")
    have = {f.id: f for f in facts if f.status == "ok"}; v = lambda id: have[id].value if id in have else 0.0; stock_pct = v("alloc.stock") + (v("alloc.fund") if "联接" in r["name"] else 0.0)
    must = [x for x in ("alloc.leverage", "bond.repo", "bond.unrated_credit", "bond.credit", "bond.issuers", "risk.issuers_held", "bond.rate_up", "bond.rate_note", "alloc.fund", "alloc.stock", "risk.max_drawdown.1y", "nav.peer.max_drawdown", *(m for m, size in moves if size >= 1), "rules.running_fee", "rules.buy_fee", "rules.sell_fee") if x in have]
    first = max(moves, key=lambda x: x[1])[0] if moves else None
    top = [x for x, big in (("perf.return.1y", True), (first, True), ("bond.repo", v("bond.repo") >= 0.10 and first != "chg.repo"), ("alloc.leverage", v("bond.repo") < 0.10 and v("alloc.leverage") >= 1.10 and first != "chg.leverage"), ("bond.unrated_credit", v("bond.unrated_credit") >= 0.10), ("alloc.fund", v("alloc.fund") >= 5), ("alloc.stock", v("alloc.stock") >= 5), ("risk.max_drawdown.1y", stock_pct >= 5)) if big and x in have]
    return FundPacket(schema_version="draft-3", must_use=must, summary_must_use=top, fund=fund, as_of=as_of, facts=facts, coverage=cov, excerpts=[Excerpt(id="excerpt.operation", source=f"{r_name(q)} §4", text=r["excerpt"])])


def r_name(rec): return f"{rec['report_date']} {'季报' if rec['dataset'] == 'quarterly_extract' else '年报' if rec['report_date'].endswith('12-31') else '半年报'}（{rec['published_at']} 公布）"


def fees(s, fund, as_of, facts, gap):
    """Fee tables and subscription status exist only as fetched on one day; they carry that day and the basis later_snapshot."""
    rk = rules_from_store(s, fund); rows = [json.loads(p) for p, in s.db.execute("SELECT payload FROM records WHERE dataset='fee' AND fund=?", (fund,))]; snap = s.db.execute("SELECT min(published_at) FROM records WHERE dataset='fee' AND fund=?", (fund,)).fetchone()[0]
    put = lambda id, label, value, display: facts.append(Fact(id=f"rules.{id}", section="rules", basis="later_snapshot", report_date=snap, source=f"天天基金费率表，{snap} 抓取", label=label, value=value, display=display))
    first = next(x[0] for x in rows if "适用金额" in x[0]); amount = first["适用金额"]; fee = float(rk.buy_tiers[0][2]); seen = ("alipay", fund) in DISCOUNT_SEEN
    if fee: put("buy_fee", "申购费率：第一档金额的标准费率，以及支付宝折后费率和它的核实情况", fee, f"申购金额{amount}时标准费率 {pct(fee)}，支付宝折后 {pct(fee * 0.1, 3 if round(fee * 1e5) % 10 else 2)}（{'已在支付宝页面看到' if seen else '按一折假设，未核实'}）")
    else: put("buy_fee", "申购费率", 0.0, "不收申购费")
    tiers = rk.sell_tiers; put("sell_fee", "赎回费率", float(tiers[0][1]), "，".join([*(f"持有不足 {tiers[k + 1][0]} 天为 {pct(float(v))}" for k, (_, v) in enumerate(tiers[:-1])), f"{'之后为 ' if len(tiers) > 1 else ''}{pct(float(tiers[-1][1]))}"]))
    run = next(x[0] for x in rows if x[0].get("0") == "管理费率"); a, b, c = (run[k].replace("（每年）", "") for k in "135"); num = lambda x: 0.0 if x.startswith("--") else float(x.rstrip("%"))
    put("running_fee", "每年从基金资产里扣除的管理费、托管费和销售服务费，已经反映在净值里", num(a) + num(b) + num(c), f"管理费 {a}、托管费 {b}、销售服务费 {c}，合计每年 {num(a) + num(b) + num(c):.2f}%")
    if (dt.date.fromisoformat(snap) - dt.date.fromisoformat(as_of)).days <= NEAR_DAYS:
        w = json.loads(s.db.execute("SELECT payload FROM records WHERE dataset='purchase_status' AND fund=? ORDER BY report_date DESC LIMIT 1", (fund,)).fetchone()[0]); cap = float(w["日累计限定金额"])
        put("status", "申购和赎回状态、每日申购限额", w["申购状态"], f"{w['申购状态']}、{w['赎回状态']}，" + ("没有每日限额" if cap >= 1e10 else f"每日最多申购 {cap:,.0f} 元"))
    else: gap("rules.status", "rules", "当时的申购状态和限额", "只有抓取当天的状态，没有历史")
    gap("rules.arrival", "rules", "赎回到账天数", "尚未核实")


def bond_risk(s, fund, as_of, ok_, gap, bond_pct, quarter):
    rec = s.latest(as_of, fund, "bond_risk")
    if not rec: gap("bond.block", "risk", "半年报和年报里的债券风险数据", "当时没有可用的半年报或年报"); return
    r = rec["payload"]; d = derived(r); nav = r["net_assets"][0]; day = rec["report_date"]
    ok = lambda id, label, v, disp, basis="announced", base="": ok_(f"bond.{id}", "risk", f"{label}（{day}）", v, disp, basis=basis, rec=rec, base=base, dated=id != "issuers")
    names = {"short": "一年以内", "long": "一年以上"}; kinds = {"bond": "债券", "abs": "资产支持证券", "ncd": "同业存单"}; grade = {"A-1": "a1", "A-1以下": "below_a1", "AAA": "aaa", "AAA以下": "below_aaa", "未评级": "unrated"}
    abs_rated = sum(v["合计"][0] or 0.0 for k, v in r["ratings"].items() if k.endswith("abs") and isinstance(v, dict))
    for key, t in r["ratings"].items():
        term, kind = key.split("_")
        if kind == "abs" and abs(abs_rated - ((r["abs"] or [0])[0] or 0.0)) > 0.02: continue      # the tables cover only a part
        for g, v in (t.items() if isinstance(t, dict) else ()):
            if g in grade and v[0]: ok(f"rating.{term}.{kind}.{grade[g]}", f"{names[term]}{kinds[kind]}中{g}占净资产", v[0] / nav, f"{pct(v[0] / nav)}（{yi(v[0])}）", "derived", NA)
    scope = rating_scope(r); other = sum(x["amount"] or 0.0 for x in r["bond_mix"] if x["label"] in ("其他", "地方政府债"))
    if not any(isinstance(v, dict) for v in r["ratings"].values()) and (r["bond_mix_total"]["amount"] or 0.0) > 0:
        for x, label in (("unrated", "未评级债券占净资产"), ("unrated_credit", "未评级债券中信用债的占比")): gap(f"bond.{x}", "risk", label, "报告没有公布债券评级表")
    elif scope is None and d["unrated_ratio"]: gap("bond.unrated", "risk", "未评级债券占净资产", "评级表覆盖的债券范围无法确认，不能使用"); gap("bond.unrated_credit", "risk", "未评级债券中信用债的占比", "评级表覆盖的债券范围无法确认，不能使用")
    else:
        ok("unrated", "未评级债券占净资产" + ("（含国债和政策性金融债）" if scope == "all" else "（报告的评级表不含国债、央票" + ("、政策性金融债和地方政府债）" if scope == "credit_no_local" else "和政策性金融债）")), d["unrated_ratio"], pct(d["unrated_ratio"]), "derived", NA)
        if d["unrated_ratio"]: low = max(0.0, d["unrated_ratio"] - ((0.0 if scope == "credit_no_local" else other) + (public_debt(r) if scope == "all" else 0.0)) / nav); ok("unrated_credit", "没有外部评级的信用债至少占净资产（未评级合计减去" + ("国债、央票、政策性金融债和其他类）" if scope == "all" else "0，因为评级表已经不含政府类债券）" if scope == "credit_no_local" else "其他类债券）"), low, pct(low), "derived", NA)
    if r["credit_bonds_pct"]: ok("credit", "国债、央票和政策性金融债等以外的债券占净资产", r["credit_bonds_pct"], f"{r['credit_bonds_pct']:.2f}%", base=NA)
    for label, v in zip(r["buckets"][0]["labels"], r["buckets"][0]["gap"]) if r["buckets"] else ():
        if v and label != "合计": ok("bucket." + {"1年以内": "1y", "1-5年": "1_5y", "5年以上": "over5y", "不计息": "none"}.get(label, label.replace("个月", "m").replace("以内", "").replace("年", "y")), f"重新定价期限{label}的净额占净资产（这一档的全部资产减去负债，不只是债券）", v / nav, pct(v / nav), "derived", NA)
    if r["rate_up"]:
        ok("rate_up", "利率上升 0.25 个百分点对净资产的影响", r["rate_up"][0], f"{r['rate_up'][0] / 1e4:,.0f} 万元（占净资产 {pct(d['rate_up_pct'])}，假设利率上升 0.25 个百分点）"); ok("duration", "久期，由利率上升和下降 0.25 个百分点的影响推算", d["implied_duration"], f"{d['implied_duration']:.2f} 年", "derived")
    elif r["rate_note"] and "利率风险" in r["rate_note"]: gap("bond.rate_up", "risk", "利率变动影响", f"报告称：{r['rate_note']}", "not_applicable")
    elif bond_pct < 1: gap("bond.rate_up", "risk", "利率变动影响", "报告称几乎不持有普通债券，影响不大", "not_applicable")
    elif r["rate_note"]: ok("rate_note", "报告对利率变动影响的说明，没有给出利率变动 0.25 个百分点的数字", r["rate_note"], f"“{r['rate_note'].removeprefix('注：').rstrip('。')}”")          # words, or the effect of another step size: shown as printed, never scaled
    else: gap("bond.rate_up", "risk", "利率变动影响", "报告没有给出")
    ok("repo", "正回购借款占净资产", d["repo_ratio"], pct(d["repo_ratio"]), "derived", base=NA); ok("abs", "资产支持证券占净资产", d["abs_ratio"], pct(d["abs_ratio"]), "derived", NA)
    if not r["issuers"] and r.get("issuers_state") == "unread": gap("bond.issuers", "risk", "受过处罚的前十大证券发行主体", "程序没有读出报告的这一段")
    if r["issuers"]:
        ok("issuers", "报告点名受过处罚的前十大证券发行主体", "、".join(r["issuers"]), "、".join(r["issuers"]) + f"（{day} 报告）"); held = [(x["name"], x["pct"]) for k in ("top_bonds", "stocks") for x in quarter[k] if any(issued_by(c, x["name"]) for c in r["issuers"])]
        ok_("risk.issuers_held", "risk", "受过处罚的发行主体中，出现在最新季报已披露持仓里的（按名称比对，可能有遗漏）", "、".join(n for n, _ in held) or "没有", ("、".join(f"{n}（占净资产 {w:.2f}%）" for n, w in held) or "没有发现") + f"（按名称比对 {quarter['period'][1]} 季报，可能有遗漏）", basis="derived", dated=False)


def nav_facts(s, fund, as_of, facts, gap):
    c = nav_checks(s, fund, as_of)
    if c["status"] != "ok": gap("nav.checks", "risk", "净值异常下跌检查", c["reason"], c["status"]); return
    put = lambda id, label, v, disp, **more: facts.append(Fact(**more, id=f"nav.{id}", section="risk", label=label, value=v, display=disp, report_date=c["end"], available_at=as_of, basis="assumed", source=f"nav_checks {c['base']}~{c['end']}"))
    for n, x in enumerate(c["worst_days"], 1): put(f"worst.{n}", f"近一年单日跌幅第 {n} 大", x["value"], f"{pct(x['value'])}（{x['day']}" + (f"，同类中位数 {pct(x['peer_median'])}）" if "peer_median" in x else "）"))
    rule = c["jump_rule"]; put("jumps", f"近一年单日跌幅超过此前 {rule['days']} 个交易日波动 {rule['k']:.0f} 倍的次数", c["jump_count"], f"{c['jump_count']} 次")
    p = c["peers"]
    if p["status"] != "ok": gap("nav.peers", "risk", "与同类基金的净值对比", p["reason"]); return
    m = p["median"]; put("peer.max_drawdown", f"{p['used']} 只同类基金近一年最大回撤中位数", m["max_drawdown"], pct(m["max_drawdown"]), period="近一年", dated=True); put("peer.worst_day", f"{p['used']} 只同类基金近一年最大单日跌幅中位数", m["worst_day"], pct(m["worst_day"]), period="近一年", dated=True); put("peer.jumps", "同类基金异常下跌次数中位数", m["jump_count"], f"{m['jump_count']:g} 次")


if __name__ == "__main__":
    s = Store(ROOT / "data/fund_pit.sqlite"); E = ROOT / "docs/examples"
    for fund, as_of in CASES:
        p = build(s, fund, as_of); (E / f"{fund}_{as_of}_packet.json").write_text(p.model_dump_json(indent=1)); print(f"\n=== {fund} {as_of} facts {len(p.facts)} | gaps {p.must_disclose()}")
        for f in p.facts:
            if f.section == "risk" or "-v" in sys.argv: print(f"  {f.id:30} {f.label}: {f.display or f.status + ' ' + f.reason}")
