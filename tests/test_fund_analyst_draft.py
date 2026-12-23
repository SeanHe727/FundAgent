import json
import pathlib
import sys

import pytest
from pydantic import ValidationError

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from investment_agent.fund_analyst_draft import FundAnalysis, FundPacket, analyse, check, render, render_report

E = ROOT / "docs/examples/v1"
RAW = json.loads((E / "006662_2025-10-29_output_handwritten.json").read_text())
PACKET = FundPacket.model_validate_json((E / "006662_2025-10-29_packet.json").read_text())


def test_example_passes(): assert check(FundAnalysis.model_validate(RAW), PACKET) == []


@pytest.mark.parametrize("text,refs,expect", [
    ("收益为 1.70%。", ["perf.return.1y"], "number written"), ("约三成是债券。", ["alloc.bond"], "number written"),
    ("现在值得配置。", ["alloc.bond"], "advice"), ("建议持有。", ["alloc.bond"], "advice"), ("收益 {{perf.return.9y}}。", ["perf.return.9y"], "unknown id"),
    ("债券占 {{alloc.bond}}。", ["alloc.cp"], "not in refs"), ("排名 {{perf.peer_rank}}。", ["perf.peer_rank"], "no value")])
def test_bad_statement_is_rejected(text, refs, expect):
    raw = json.loads(json.dumps(RAW)); raw["summary"][0] = dict(text=text, refs=refs, kind="fact")
    assert any(expect in b for b in check(FundAnalysis.model_validate(raw), PACKET))


def test_hidden_gap_is_rejected():
    raw = json.loads(json.dumps(RAW)); raw["gaps"] = raw["gaps"][1:]
    assert "gap not disclosed: coverage.bond" in check(FundAnalysis.model_validate(raw), PACKET)


def test_future_fact_cannot_enter_a_packet():
    raw = PACKET.model_dump(mode="json"); raw["as_of"] = "2025-10-28"
    with pytest.raises(ValidationError, match="was not available"): FundPacket.model_validate(raw)


def _with(text, refs):
    raw = json.loads(json.dumps(RAW)); raw["summary"][0] = dict(text=text, refs=refs, kind="fact"); return raw


@pytest.mark.parametrize("text,refs,bad", [("经理偏好短债。", ["excerpt.operation"], True), ("基金经理称偏好短债。", ["alloc.bond"], True), ("基金经理称偏好短债。", ["excerpt.operation"], False)])
def test_manager_statements_are_attributed(text, refs, bad):
    assert any("manager statements" in b for b in check(FundAnalysis.model_validate(_with(text, refs)), PACKET)) == bad


def test_only_risk_and_gaps_are_open():
    md = render_report(FundAnalysis.model_validate(RAW), PACKET)
    assert md.count("<details open>") == 1 and "<details open><summary>风险</summary>" in md and md.count("<details>") == 4 and "\n## 缺口\n" in md and md.index("## 缺口") > md.rindex("</details>")
    assert md.count("2026-12-22 查到的，2025-10-29 当时可能不同") == 1 and md.count("业绩比较基准不扣任何费用") == 1 and "{{" not in md
    with pytest.raises(ValueError, match="rejected"): render_report(FundAnalysis.model_validate(_with("收益 5%。", ["alloc.bond"])), PACKET)


def test_retries_stop_at_two():
    seen = []
    def always_bad(p, problems): seen.append(problems); return json.dumps(_with("收益 5%。", ["alloc.bond"]))
    r = analyse(always_bad, PACKET); assert (r["status"], r["analysis"], r["attempts"]) == ("failed", None, 3) and seen[0] == [] and seen[1]
    answers = iter(["not json", json.dumps(RAW)]); r = analyse(lambda p, problems: next(answers), PACKET); assert (r["status"], r["attempts"]) == ("ok", 2)


def test_partial_bonds_are_always_a_gap():
    assert "coverage.bond" in PACKET.must_disclose()
    raw = PACKET.model_dump(mode="json"); raw["coverage"][0]["complete"] = True
    with pytest.raises(ValidationError, match="partial disclosure"): FundPacket.model_validate(raw)
    raw = PACKET.model_dump(mode="json"); raw["coverage"] = []
    with pytest.raises(ValidationError, match="needs a bond coverage"): FundPacket.model_validate(raw)


def test_packet_carries_the_newest_published_risk_block():
    later = FundPacket.model_validate_json((E / "006662_2026-04-30_packet.json").read_text()); day = lambda p: str(next(f for f in p.facts if f.id == "bond.duration").report_date)
    assert (day(PACKET), day(later)) == ("2025-06-30", "2025-12-31")


def test_unit_is_not_printed_twice_and_ids_do_not_count_as_length():
    from investment_agent.fund_analyst_draft import render
    p = FundPacket.model_validate_json((E / "006662_2025-10-29_packet.json").read_text())
    assert render("共 {{nav.jumps}} 次，恢复 {{risk.recovery_days.1y}}天，久期 {{bond.duration}} 年；年内", p) == "共 0 次，恢复 12 天，久期 0.48 年；年内" and render("{{alloc.bond}}年末", p) == "96.14%年末" and render("自述：{{basics.risk_text}}。", p).endswith("货币市场基金。") and "。。" not in render("自述：{{basics.risk_text}}。", p)
    a = json.loads((E / "006662_2025-10-29_output_handwritten.json").read_text()); s = a["sections"][3]["statements"][0]
    s["text"] = "甲" * 190 + "{{risk.volatility.1y}}"; s["refs"] = ["risk.volatility.1y"]; assert not check(FundAnalysis.model_validate(a), p)
    s["text"] = "甲" * 201; assert any("201 characters" in b for b in check(FundAnalysis.model_validate(a), p))


def test_required_facts_and_near_snapshots():
    fee = dict(id="rules.x", section="rules", label="x", value=1.0, display="1%", basis="later_snapshot", report_date="2025-10-30"); raw = json.loads(PACKET.model_dump_json()); raw["facts"] += [fee, fee | dict(id="rules.y", report_date="2025-11-10")]
    p = FundPacket.model_validate(raw | dict(must_use=["bond.repo"], summary_must_use=["bond.repo"])); assert "rules.y" in p.must_disclose() and "rules.x" not in p.must_disclose()
    a = json.loads(json.dumps(RAW)); a["gaps"].append(dict(refs=["rules.y"], impact="无法判断")); bad = lambda: [b for b in check(FundAnalysis.model_validate(a), p) if "must" in b]
    for sec in a["sections"]: sec["statements"] = [s for s in sec["statements"] if "bond.repo" not in s["text"]]
    assert len(bad()) == 2; s = dict(text="借款占 {{bond.repo}}", refs=["bond.repo"], kind="fact"); a["summary"][1] = s; assert len(bad()) == 1 and "section" in bad()[0]
    a["sections"][3]["statements"].append(s); assert not bad()
    with pytest.raises(ValidationError): FundPacket.model_validate(raw | dict(must_use=["rules.arrival"]))


def mini(**kw):
    f = lambda id, d, **k: dict(id=id, section="risk", label=id, value=1.0, display=d, report_date=k.pop("day", "2026-06-30"), available_at="2026-09-01", **k)
    return FundPacket.model_validate(dict(schema_version="draft-3", fund="1", as_of="2026-12-21", coverage=[], facts=[f("u", "10.40%", base="净资产", dated=True), f("v", "19.07%", base="净资产", dated=True), f("q", "84.15%", base="净资产", dated=True, day="2026-09-30"),
        f("r3", "-0.01%", period="近三个月"), f("r1", "-0.02%", period="近一年"), f("up", "从 1 到 2，上升", direction="up"), f("flat", "变化不大", direction="flat"), f("basics.name", "某沪深300指数") | dict(value="某沪深300指数"), f("basics.full_name", "某基金")] , **kw))


@pytest.mark.parametrize("text,want", [
    ("未评级债券中至少有{{u}}属于信用债。", "未评级债券中至少有占净资产的 10.40%属于信用债（截至 2026-06-30）。"),       # the sentence that was wrong in round two
    ("信用债至少占净资产{{u}}，未评级合计占 {{v}}", "信用债至少占净资产10.40%，未评级合计占 净资产的 19.07%（截至 2026-06-30）"),
    ("短融占净资产 {{q}}，借款占{{u}}。", "短融占净资产 84.15%（截至 2026-09-30），借款占净资产的 10.40%（截至 2026-06-30）。"),
    ("近三个月和近一年回撤为 {{r3}} 和 {{r1}}", "近三个月和近一年回撤为 -0.01%（近三个月） 和 -0.02%"), ("近一年回撤 {{r1}}", "近一年回撤 -0.02%"), ("回撤 {{r1}}", "回撤 -0.02%（近一年）")])
def test_code_states_share_period_and_date(text, want):
    from investment_agent.fund_analyst_draft import render
    assert render(text, mini()) == want


@pytest.mark.parametrize("text,refs,want", [("规模下降，{{up}}", ["up"], "direction"), ("规模上升，{{up}}", ["up"], None), ("规模上升，{{flat}}", ["flat"], "direction"), ("利率上升时 {{flat}}", ["flat"], None), ("占比 {{u}}，较前期上升", ["u"], "chg fact"),
    ("全称是{{basics.name}}", ["basics.name"], "全称"), ("跟踪沪深300指数", ["basics.name"], None), ("跟踪中证500指数", ["basics.name"], "number written"), ("持有270天以内", ["u"], "number written")])
def test_direction_names_and_terms(text, refs, want):
    s = dict(text=text, refs=refs, kind="inference"); a = FundAnalysis.model_validate(dict(fund="1", as_of="2026-12-21", summary=[s, s], sections=[], gaps=[])); bad = [b for b in check(a, mini()) if b.startswith("summary[0]")]
    assert (not bad) if want is None else any(want in b for b in bad)


def test_fixes_after_round_three():
    """Problems found by reading the five reports of 2026-12-22, each turned into a general rule."""
    from investment_agent.fund_analyst_draft import part_too_big, render
    f = lambda id, d, **k: dict(id=id, section="performance", label=k.pop("label", id), value=1.0, display=d, report_date="2026-09-30", available_at="2026-10-28", **k); chg = "从 a 的 110.29%到 b 的 104.28%，减少 6.01 个百分点，下降"
    p = FundPacket.model_validate(dict(schema_version="draft-3", fund="1", as_of="2026-12-21", facts=[f("gov", "2.07%", base="净资产"), f("fin", "26.06%", base="净资产"), f("policy", "9.54%", base="净资产", dated=True), f("chg.leverage", chg, label="总资产与净资产之比的变化", direction="down"),
        f("perf.q_excess.1y", "0.29 个百分点"), f("rate", "-5 万元", label="利率上升 0.25 个百分点对净资产的影响"), f("lev", "104.28%", label="超过 100% 的部分是借来的钱")], coverage=[dict(id="coverage.bond", kind="bond", report_date="2026-09-30", disclosed_rows=5, disclosed_weight_pct=8.0, total_weight_pct=100.0, complete=False, note="季报只列出 5 只")])); facts = {x.id: x for x in p.facts}
    assert part_too_big("国家债券占 {{gov}}，其中政策性金融债占 {{policy}}", facts) == [("gov", "policy")] and not part_too_big("金融债券占 {{fin}}，其中政策性金融债占 {{policy}}", facts) and not part_too_big("国家债券占 {{gov}}，政策性金融债占 {{policy}}", facts)
    assert render("最大的变化：{{chg.leverage}}。", p) == f"最大的变化：总资产与净资产之比{chg}。" and render("总资产与净资产之比{{chg.leverage}}，下降。", p) == f"总资产与净资产之比{chg}。"
    assert render("占比 {{policy}}，总资产与净资产之比{{chg.leverage}}。", p) == f"占比 净资产的 9.54%（截至 2026-09-30），总资产与净资产之比{chg}。"
    def problems(text, refs, gap="缺少季报之后的基准收益"):
        s = dict(text=text, refs=refs, kind="fact"); return [b for b in check(FundAnalysis.model_validate(dict(fund="1", as_of="2026-12-21", summary=[s, s], sections=[], gaps=[dict(impact=gap, refs=["coverage.bond"])])), p) if b.startswith(("summary[0]", "gaps"))]
    assert not problems("利率上升0.25个百分点的影响为{{rate}}，超过100%的部分是借来的钱，只列出前5大", ["rate"]) and problems("利率上升0.5个百分点的影响为{{rate}}", ["rate"]) and problems("前10大", ["rate"]) and problems("下跌 0.25个百分点", ["rate"])
    assert "quarter end" in problems("{{rate}}", ["rate"], "无法判断是否跑赢基准")[0]


def test_change_text_by_hand():
    sys.path.insert(0, str(ROOT / "scripts")); from build_packets import change_text
    assert change_text("size", 352.13e8, "c", [("a", 164.87e8), ("b", 195.34e8)])[:2] == ("从 a 的 164.87 亿元到 c 的 352.13 亿元，增加 113.6%，大幅上升", "up")
    assert change_text("repo", .1233, "c", [("a", .3461), ("b", .1799)])[:2] == ("从 a 的 34.61%到 c 的 12.33%，减少 22.28 个百分点，大幅下降", "down") and change_text("leverage", 1.0028, "c", [("a", 1.0051)])[1] == "flat"


def test_packet_against_the_printed_reports():
    sys.path.insert(0, str(ROOT / "scripts")); from build_packets import build; from investment_agent.disclosure import Store
    f = {x.id: x for x in build(Store(ROOT / "data/fund_pit.sqlite"), "006662", "2026-12-21").facts}
    assert f["bond.unrated_credit"].value == pytest.approx(7169386125.25 / 6374651922.29 - 0.0598, abs=1e-4)                 # unrated / net assets minus policy bank bonds, 2026 interim and Q2 reports
    assert f["basics.full_name"].display == "易方达安悦超短债债券型证券投资基金" and f["risk.issuers_held"].display.endswith("（按名称比对 2026-09-30 季报，可能有遗漏）")
    assert f["perf.excess_return.3m"].display == "-0.05 个百分点" and f["chg.repo"].display == "从 2025-12-31 的 0.00%到 2026-06-30 的 34.24%，增加 34.24 个百分点，大幅上升" and f["chg.size"].display.startswith("从 2026-03-31 的 77.34 亿元到 2026-09-30 的 59.92 亿元，减少 22.5%")
    assert "合计每年 0.25%" in f["rules.running_fee"].display


def test_bare_value_gets_its_subject():
    p = FundPacket.model_validate_json((__import__("pathlib").Path(__file__).parents[1] / "data/pool/packets/000051.json").read_text())
    assert render("{{alloc.leverage}}。", p) == "总资产与净资产之比为 100.20%（截至 2026-09-30）。"


def test_gap_dates_ids_and_side_by_side_values():
    p = FundPacket.model_validate_json((ROOT / "data/pool/packets/380005.json").read_text()); a = json.loads((ROOT / "runs/20261222_p50_380005/result.json").read_text())["calls"][-1]["body"]["choices"][0]["message"]["content"]
    good = FundAnalysis.model_validate_json(a[a.find("{"):a.rfind("}") + 1]); assert check(good, p) == []                    # its only fault was the date our own reason gives
    first = good.gaps[0]; swap = lambda x: good.model_copy(update=dict(gaps=(first.model_copy(update=dict(impact=x)), *good.gaps[1:])))
    assert any("number written" in b for b in check(swap("季报截至 2026-08-31，之后无法判断。"), p)) and any("internal id" in b for b in check(swap("季报数字见 perf.q_ 开头事实，之后无法判断。"), p))
    assert "（属于金融债券）" in render("金融债券占净资产 {{alloc.fin}}，政策性金融债占净资产 {{alloc.policy}}。", p) and "（属于金融债券）" not in render("金融债券占净资产 {{alloc.fin}}，其中政策性金融债占净资产 {{alloc.policy}}。", p)


def test_last_period_double_minus_and_other_bonds():
    sys.path.insert(0, str(ROOT / "scripts")); from build_packets import build; from investment_agent.disclosure import Store
    from investment_agent.fund_analyst_draft import skips_a_report
    p = build(Store(ROOT / "data/fund_pit.sqlite"), "003280", "2026-12-21"); f = {x.id: x for x in p.facts}
    assert skips_a_report(f["chg.size"]) and skips_a_report(f["chg.repo"]) and not skips_a_report(f["chg.leverage"])             # 03-31 to 09-30, 2025-06-30 to 2026-06-30, 06-30 to 09-30
    def problems(text, ref):
        s = dict(text=text, refs=[ref], kind="fact"); return [b for b in check(FundAnalysis.model_validate(dict(fund="003280", as_of="2026-12-21", summary=[s, s], sections=[], gaps=[])), p) if b.startswith("summary[0]")]
    assert "last period" in problems("正回购较上期变化{{chg.repo}}", "chg.repo")[0] and not problems("总资产与净资产之比较上期变化{{chg.leverage}}", "chg.leverage") and not problems("规模变化：{{chg.size}}", "chg.size")
    assert "last period" in problems("{{chg.size}}，是本期最大变化", "chg.size")[0] and not problems("本期末规模{{chg.size}}", "chg.size")
    assert "minus sign" in problems("净资产可能损失{{bond.rate_up}}", "bond.rate_up")[0] and not problems("对净资产的影响为{{bond.rate_up}}", "bond.rate_up")
    assert f["alloc.bond_other" if "alloc.bond_other" in f else "alloc.other"].label.startswith("其他债券")


def test_what_the_report_says_about_rates_is_not_a_gap():
    sys.path.insert(0, str(ROOT / "scripts")); from build_packets import build; from investment_agent.disclosure import Store
    s = Store(ROOT / "data/fund_pit.sqlite")
    for code, words in (("000686", "本基金资产净值将不会发生重大变动"), ("007542", "-161,402,933.89 元"), ("000139", "-14,765,326.59 元")):          # printed in the 2026 interim reports
        p = build(s, code, "2026-12-21"); f = {x.id: x for x in p.facts}
        assert words in f["bond.rate_note"].display and "bond.rate_up" not in f and "bond.rate_note" in p.must_use
        assert words in render("利率变动：{{bond.rate_note}}。", p)


def test_repricing_periods_and_what_the_net_figure_is():
    sys.path.insert(0, str(ROOT / "scripts")); from build_packets import build; from investment_agent.disclosure import Store
    from investment_agent.fund_analyst_draft import spans
    p = build(Store(ROOT / "data/fund_pit.sqlite"), "000539", "2026-12-21"); ids = [f.id for f in p.facts if f.id.startswith("bond.bucket.")][:4]
    assert spans("一个月至三个月、3个月到1年、一到五年、1年内") == "1-3个月、3个月-1年、1-5年、1年以内"
    def problems(text, refs):
        s = dict(text=text, refs=refs, kind="fact"); return [b for b in check(FundAnalysis.model_validate(dict(fund="000539", as_of="2026-12-21", summary=[s, s], sections=[], gaps=[])), p) if b.startswith("summary[0]")]
    fill = lambda *names: "、".join(f"{n}{{{{{i}}}}}" for n, i in zip(names, ids))
    assert "1-3个月" in problems(fill("一个月以内", "三个月以内", "三个月到一年", "一到五年"), ids)[0]                       # the sentence of 2026-12-22
    assert not problems(fill("1个月以内", "1-3个月", "3个月-1年", "1-5年"), ids) and not problems(fill("", "", "", ""), ids)
    assert "not bonds only" in problems("1个月以内的债券净额" + "{{" + ids[0] + "}}", ids[:1])[0]
    out = render(fill("", "", "", ""), p); assert "22.55%（1-3个月）" in out and out.count("不只是债券") == 1 and "（1-5年；净额是" in out
