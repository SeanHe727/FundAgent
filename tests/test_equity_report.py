"""The report flow from a saved input to a checked report, with a made-up fund and a pretended model answer. No data, no network."""
import asyncio, importlib.util, json, pathlib, sys

import httpx2 as httpx
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts/equity/report"; sys.path.insert(0, str(HERE))


def load(name):
    spec = importlib.util.spec_from_file_location(f"equity_{name}", HERE / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


W, C = load("write"), load("check")
FLAGS = {"R4": {"结果": "没有", "依据": "", "出处": ""}}
BLOCKS = {1: ("基金档案", {"名称": "测试基金"}), 3: ("业绩和风险", {"近1年%": -20.15, "截止": "2026-12-21"})}
P = dict(code="000000", name="测试基金", day="2026-12-21", flags=FLAGS, changes=[], text="分析日期：2026-12-21\n基金：测试基金（000000）\n\n以下是 2 块资料。\n" + "\n".join(f"\n【{n} {t}】\n{json.dumps(b, ensure_ascii=False)}" for n, (t, b) in BLOCKS.items()))


def answer(**change):
    same = "没有资料。"
    return dict(summary=same, chapter1=same, chapter2="近一年跌了 20.15%〔3 业绩和风险，2026-12-21〕。", chapter3=same, chapter4=same, chapter5=same, red_flags=[dict(id=f"R{i}", status="没有", evidence="无", source="无") for i in range(1, 13)], conclusion=same, rating="值得考虑", main_reasons=["做法一致"]) | change


def fix(original, revised, part="二、业绩怎么样"): return dict(part=part, original=original, revised=revised, evidence="资料原数字", kind="数字")


def go(tmp_path, monkeypatch, flags=FLAGS, checks=({},), **change):
    """checks: what the second pass answers, call by call; None for an answer that cannot be read."""
    monkeypatch.setattr(W, "OUT", tmp_path); monkeypatch.setattr(C, "OUT", tmp_path); sent = []

    def reply(request):
        sent.append(json.loads(request.content)); n = len(sent) - 2; body = answer(**change) if n < 0 else checks[n] if checks[n] is None else dict(corrections=[], red_flags=[], rating=change.get("rating", "值得考虑"), rating_reason="证据没有变") | checks[n]
        return httpx.Response(200, json=dict(id="x", object="chat.completion", created=1, model="m", choices=[dict(index=0, finish_reason="stop", message=dict(role="assistant", content="坏的回答" if body is None else json.dumps(body, ensure_ascii=False)))], usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)))
    meta = asyncio.run(W.write(P | {"flags": flags}, transport=httpx.MockTransport(reply), key="not-a-real-key")); return meta, sent, C.check("000000"), tmp_path / "000000"


def test_new_skill_reaches_the_model_and_is_saved(tmp_path, monkeypatch):
    meta, sent, found, out = go(tmp_path, monkeypatch); asked = json.dumps(sent[0]["messages"], ensure_ascii=False); skill = (out / "skill.txt").read_text()
    assert meta["status"] == "ok" and len(sent) == 2 and skill.count("【文件：") == 7 and skill.index("SKILL.md") < skill.index("01-holdings.md") < skill.index("06-red-flags.md")
    assert all(x in asked for x in ("五个问题要连起来看", "从持有人的角度看亏损", "单个持有人占 20% 以上"))
    page = (out / "report_annotated.md").read_text(); order = [page.index(f"## {t}") for t in ("摘要", *W.CHAPTERS, "结论", "红旗检查", "档位的主要原因")]; assert order == sorted(order)
    assert not found["数字问题"] and not found["引用问题"] and not found["空的部分"] and found["红旗齐全"] and not found["档位超过红旗上限"]


def test_wrong_sign_and_missing_block_are_found(tmp_path, monkeypatch):
    _, _, found, _ = go(tmp_path, monkeypatch, chapter2="近一年涨了 20.15%〔3 业绩和风险，2026-12-21〕。", chapter4="经理看好科技〔6 经理原话，2026Q3〕。")
    assert [x["种类"] for x in found["数字问题"]] == ["正负号不对"] and "没有这个资料块" in [x["问题"] for x in found["引用问题"]]


def test_denying_a_flag_found_by_code_does_not_lift_the_limit(tmp_path, monkeypatch):
    _, _, found, _ = go(tmp_path, monkeypatch, flags={"R4": {"结果": "有", "依据": "", "出处": ""}})
    assert found["档位超过红旗上限"] and found["和程序查的红旗不同"] == {"R4": ("有", "没有")}


@pytest.mark.parametrize("part", ["conclusion", "chapter5"])
def test_empty_part_is_found(tmp_path, monkeypatch, part): assert go(tmp_path, monkeypatch, **{part: ""})[2]["空的部分"] == [part]


def test_frozen_data_cannot_be_changed_or_replaced(tmp_path, monkeypatch):
    F = load("freeze"); monkeypatch.setattr(F, "HOME", tmp_path); out = F.freeze("v1", {"daily": ["000000"], "kept": ["000001"]}, lambda c: P | {"code": c})
    p = F.load("v1", "000001"); assert p["text"] == P["text"] and p["flags"] == FLAGS and p["group"] == "kept" and p["data"] == "v1"
    with pytest.raises(AssertionError): F.freeze("v1", {"daily": ["000000"]}, lambda c: P)
    f = out / "000000/input.txt"; assert not f.stat().st_mode & 0o222; f.chmod(0o644); f.write_text(P["text"] + " ")
    with pytest.raises(ValueError): F.load("v1", "000000")


def test_nothing_is_sent_beyond_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "OUT", tmp_path); sent = []
    with pytest.raises(SystemExit): asyncio.run(W.main([P, P], 0.7, transport=httpx.MockTransport(lambda r: sent.append(r)), key="not-a-real-key"))
    assert not sent


def test_page_footer_is_taken_out_of_a_sentence():
    spec = importlib.util.spec_from_file_location("equity_text", HERE.parent / "report_text.py"); R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
    page = lambda n: f"某某混合型证券投资基金2026 年中期报告 第{n}页 共57页"
    assert R.clean("\n".join(["本基金未发生", page(1), "这种情形。", page(2), "另一句。", page(3)])) == "本基金未发生\n这种情形。\n另一句。"


def test_report_names_in_chinese_are_found_in_the_block():
    label, forms = C.periods("2026年三季报")[0]; assert "2026年三季报" in forms and "2026Q3" in forms and "2025年年报" in C.periods("2025年年报")[0][1]


def test_the_model_can_be_changed(tmp_path, monkeypatch):
    dear = W.worst_call(); monkeypatch.setattr(W, "MODEL", "deepseek-flash"); meta, sent, _, _ = go(tmp_path, monkeypatch)
    assert sent[0]["model"] == meta["model"] == "deepseek-flash" and sent[0]["thinking"] == {"type": "enabled"} and sent[0]["reasoning_effort"] == "high" and all(64_000 in s.values() for s in sent) and W.worst_call() < dear / 2


def test_second_pass_reads_the_same_input_and_the_first_report(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch); first, second = (json.dumps(s["messages"], ensure_ascii=False) for s in sent); data = json.dumps(P["text"], ensure_ascii=False)[1:-1]
    assert data in first and data in second and "近一年跌了 20.15%〔" in second and "拿资料逐句核对报告" in second and "拿资料逐句核对报告" not in first
    assert meta["checked"] and meta["calls"] == {"write": 1, "check": 1} and meta["report"] == meta["first_report"] and (out / "report_first.md").read_text() == (out / "report_annotated.md").read_text()


def test_corrections_are_put_in_and_the_first_version_is_kept(tmp_path, monkeypatch):
    flag = dict(id="R6", status="有", evidence="改后", source="4 持仓")
    meta, _, found, out = go(tmp_path, monkeypatch, chapter2="近一年涨了 20.15%〔3 业绩和风险，2026-12-21〕。另一句。", checks=[dict(corrections=[fix("近一年涨了 20.15%", "近一年跌了 20.15%"), fix("做法一致", "", "档位的主要原因"), fix("没有资料。", "补充。", "结论")], red_flags=[flag], rating="观察")])
    assert not found["数字问题"] and meta["report"]["chapter2"].endswith("〕。另一句。") and meta["report"]["conclusion"] == "补充。" and meta["report"]["summary"] == "没有资料。" and meta["report"]["main_reasons"] == []
    assert meta["report"]["rating"] == "观察" and meta["first_rating"] == "值得考虑" and meta["report"]["red_flags"][5] == flag and "涨了 20.15%" in (out / "report_first.md").read_text() and "没有经过" not in (out / "report_annotated.md").read_text()


def test_a_sentence_that_is_not_in_the_report_is_asked_for_once_more(tmp_path, monkeypatch):
    bad, good = dict(corrections=[fix("近一年下跌 20.15%", "改后")]), dict(corrections=[fix("近一年跌了 20.15%", "改后")])
    meta, sent, _, _ = go(tmp_path, monkeypatch, checks=[bad, good]); assert len(sent) == 3 and "近一年下跌 20.15%" in json.dumps(sent[2]["messages"][-1], ensure_ascii=False) and meta["report"]["chapter2"].startswith("改后") and not meta["not_applied"]


def test_a_correction_that_never_fits_is_shown(tmp_path, monkeypatch):
    bad = dict(corrections=[fix("没有这一句", "改后"), fix("近一年跌了 20.15%", "改后")]); meta, sent, _, out = go(tmp_path, monkeypatch, checks=[bad, bad])
    assert len(sent) == 3 and [x["original"] for x in meta["not_applied"]] == ["没有这一句"] and meta["report"]["chapter2"].startswith("改后") and "有 1 处没能放进报告" in (out / "report_annotated.md").read_text()


def test_a_failed_check_keeps_the_first_version_and_says_so(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, checks=[None, None])
    assert len(sent) == 3 and meta["status"] == "ok" and not meta["checked"] and meta["report"] == meta["first_report"] and "没有经过第二遍核对" in (out / "report_annotated.md").read_text()


def test_a_sentence_that_stands_twice_is_left_alone():
    r = W.Report(**answer(chapter1="同一句。同一句。")); new, left = W.correct(r, W.Check(corrections=[fix("同一句。", "改", "一、它持有什么")], red_flags=[], rating="观察", rating_reason=""))
    assert new.chapter1 == r.chapter1 and len(left) == 1 and r.rating == "值得考虑"


ALIKE = '"称呼":"女士","同类比较":{"和最像的基金比":{"近1年":{"时间段":"x","相似度":"0.94 到 0.97","共几只":31},"近3年":"没有做"},"和全部主动股票基金比":{"近1年":{"共几只":3000}}}'


def test_program_notices_codes_wrong_title_and_peers_without_likeness():
    r = W.Report(**answer(chapter3="R4 说规模太小，其他基金和他们没有。", chapter4="他管理两年。", conclusion="R12A 不算。")); x = W.reminders(r, ALIKE); assert len(x) == 3 and x[0].endswith("：三、承担了什么风险") and x[1].endswith("：四、谁在管理") and "近1年 0.94 到 0.97" in x[2]
    assert W.reminders(W.Report(**answer(chapter2="相似度在 0.94 以上。", chapter4="她管理两年，其他基金没有。")), ALIKE) == [] and W.reminders(W.Report(**answer(chapter4="他管理两年。")), '"称呼":"女士","称呼":"先生"') == []


def test_what_the_program_noticed_reaches_only_the_second_pass(tmp_path, monkeypatch):
    meta, sent, _, _ = go(tmp_path, monkeypatch, chapter4="R4 说规模太小。", checks=[dict(corrections=[fix("R4 说规模太小。", "规模太小。", "四、谁在管理")])]); first, second = (json.dumps(s["messages"], ensure_ascii=False) for s in sent)
    assert "程序先查到的几处：" in second and "程序先查到的几处：" not in first and len(meta["reminders"][0]) == 1 and meta["reminders"][1] == []
