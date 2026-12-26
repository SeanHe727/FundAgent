"""The report flow from a fund sheet to a reviewed report: chapters, ending, one review. With a made-up fund and pretended model answers. No data, no network."""
import asyncio, importlib.util, json, pathlib, sys

import httpx2 as httpx
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts/equity/report"; sys.path.insert(0, str(HERE))


def load(name):
    spec = importlib.util.spec_from_file_location(f"equity_{name}", HERE / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


W, C = load("write"), load("check"); ENDED, AUDIT, LOW = NAMES = list(C.FLAGS)
FLAGS = {k: {"结果": "没有", "依据": f"依据：{k}", "出处": "基金公告标题"} for k in NAMES}
PARTS = {"开头": "- 基金：测试基金（000000）。分析日期 2026-12-21〔基金档案〕\n- 现任经理：某某女士，2024-12-31 开始〔基金经理〕", "一": "前十大合计占净值 59.4%〔持仓〕", "二": "近1年 -20.2%，截止 2026-12-21〔业绩和风险〕\n另外 30 只，加上本基金共 31 只，相似程度 0.78 到 0.87〔同类和大盘背景〕", "三": "最大回撤 -60.2%〔业绩和风险〕", "四": "规模 3.74 亿元〔规模和持有人〕", "五": "管理费 1.20%〔基金档案〕", "六": "单个持有人占 20% 以上：没有〔基金报告〕"}
NOTES = dict(notes=[dict(number=1, text="草稿一句")], summary=["小结一句"])
P = dict(code="000000", name="测试基金", day="2026-12-21", flags=FLAGS, changes=[], parts=PARTS, text="\n\n".join(PARTS.values()))
FALL = "近一年跌了 20.2%〔业绩和风险，2026-12-21〕。相似程度 0.78 到 0.87〔同类和大盘背景〕。"
SAME = "没有问题的一句。"
ENDING = dict(summary=SAME, conclusion="结论一句。", rating="观察", main_reasons=["做法一致", "费用不高"])


def fix(part, original, revised, warning=""): return dict(part=part, original=original, revised=revised, evidence="资料原数字", kind="数字", warning=warning)


plain = lambda text, finish="stop": dict(text=text, finish=finish)


def go(tmp_path, monkeypatch, flags=FLAGS, only_notes=False, no_notes=False, draft=False, chapters_from=None, draft_from=None, **change):
    """change: the answers of a step in order, by its name with an s in front (s2_write=[...], sreview=[...]); None for an answer that cannot be read, a number for an HTTP error."""
    monkeypatch.setattr(W, "OUT", tmp_path); monkeypatch.setattr(C, "OUT", tmp_path); sent = []; queue = {k[1:]: list(v) for k, v in change.items()}

    def reply(request):
        body = json.loads(request.content); text = "".join(m["content"] for m in body["messages"] if m["role"] == "user"); asked = text.split("资料到这里结束。")[1]
        name = next(f"{n}_note" for n, t in enumerate("一二三四五", 1) if asked.startswith(f"现在只批注第{t}章")) if asked.startswith("现在只批注") else "review" if asked.startswith("现在核对") else "6_write" if asked.startswith("五章都已经写好") else next(f"{n}_write" for n, t in enumerate("一二三四五", 1) if asked.startswith(f"现在只写第{t}章")); sent.append((name, body))
        usual = dict(corrections=[], rating="观察", rating_reason="证据没有变") if name == "review" else NOTES if name.endswith("note") else ENDING if name == "6_write" else plain(FALL if name == "2_write" else SAME)
        x = queue[name].pop(0) if queue.get(name) else {}
        if isinstance(x, int): return httpx.Response(x, json={})
        return httpx.Response(200, json=dict(id="x", object="chat.completion", created=1, model="m", choices=[dict(index=0, finish_reason=(x or {}).get("finish", "stop"), message=dict(role="assistant", content="坏的回答" if x is None else (usual | x)["text"] if "text" in usual else json.dumps(usual | x, ensure_ascii=False)))], usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)))
    meta = asyncio.run(W.write(P | {"flags": flags}, transport=httpx.MockTransport(reply), key="not-a-real-key", only_notes=only_notes, no_notes=no_notes, draft=draft, chapters_from=chapters_from, draft_from=draft_from)); return meta, sent, C.check("000000") if meta["report"] else None, tmp_path / "000000"


ORDER = [*(f"{i}_note" for i in range(1, 6)), *(f"{i}_write" for i in range(1, 7)), "review"]; ONE, TWO = W.CHAPTERS[:2]
said = lambda body: "".join(m["content"] for m in body["messages"])


def test_each_chapter_gets_its_own_part_and_the_review_gets_everything(tmp_path, monkeypatch):
    meta, sent, found, out = go(tmp_path, monkeypatch); asked = dict((n, said(b)) for n, b in sent)
    assert [n for n, _ in sent] == ORDER and meta["status"] == "ok" and meta["checked"] and not meta["to_look_at"]
    for i, part in enumerate("一二三四五"):
        t = asked[f"{i + 1}_write"]; assert PARTS["开头"] in t and PARTS[part] in t and [x for x in "一二三四五六" if x != part and PARTS[x] in t] == (["六"] if part == "四" else [])
        assert t.count("【文件：") == 2 and f"【文件：{W.REFERENCES[i]}】" in t and "五个问题要连起来看" in t and "拿资料逐句核对报告" not in t
    assert PARTS["六"] in asked["6_write"] and PARTS["二"] not in asked["6_write"] and FALL in asked["6_write"]
    assert "\\u" not in asked["1_write"] and "已经写好的几章" not in asked["1_write"] and FALL in asked["3_write"]
    t = asked["review"]; assert all(x in t for x in PARTS.values()) and t.count("【文件：") == 8 and "草稿一句" not in t and "拿资料逐句核对报告" in t and all(f"【{k}】" in t for k in ("摘要", *W.CHAPTERS, "结论", "主要原因", "档位"))
    page = (out / "report_annotated.md").read_text(); order = [page.index(f"## {t}") for t in ("摘要", *W.CHAPTERS, "结论", "红旗检查", "档位的主要原因")]; assert order == sorted(order)
    assert not found["数字问题"] and not found["引用问题"] and not found["空的部分"] and found["红旗齐全"] and not found["档位超过红旗上限"] and not found["和程序查的红旗不同"]


SHEET = "## 二、业绩\n\n### 先看这几条\n第一段。\n\n- 甲 1.0\n  - 甲的细节\n- 乙 2.0\n\n收益 %：\n\n|年|收益|\n|-|-|\n|2025|3.0|\n\n|季|收益|\n|-|-|\n|一季|4.0|\n\n- 丙"


def test_passages_give_the_sheet_back_word_for_word():
    p = W.passages(SHEET); assert "\n".join(p) == SHEET and [x.split("\n")[0] for x in p if W.said_something(x)] == ["第一段。", "- 甲 1.0", "- 乙 2.0", "收益 %：", "|季|收益|", "- 丙"]
    notes = W.Notes(notes=[W.Note(number=4, text="两句\n批注【1】"), W.Note(number=2, text="甲的批注"), W.Note(number=99, text="没有这一段")], summary=["小结"]); t = W.noted(SHEET, notes)
    assert "|2025|3.0|\n【批注】两句 批注「1」【批注完】\n\n|季|" in t and "  - 甲的细节\n【批注】甲的批注【批注完】\n- 乙" in t and t.endswith("- 丙\n【本章小结】\n- 小结\n【小结完】") and "没有这一段" not in t
    assert W.re.sub(r"\n【批注】[^【]*【批注完】|\n【本章小结】[^【]*【小结完】", "", t) == SHEET and "【4】收益 %：" in W.numbered(SHEET) and "【5】\n|季|收益|" in W.numbered(SHEET)


def test_notes_are_made_from_the_whole_sheet_and_read_beside_it(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, s2_note=[dict(notes=[dict(number=1, text="差 77.7 个百分点")])]); asked = dict((n, said(b)) for n, b in sent); note = asked["2_note"]
    assert all(x in note for k, x in PARTS.items() if k != "二") and "【1】近1年 -20.2%" in note and "【文件：annotate.md】" in note and "现在只批注第二章" in note and "【1】" not in asked["2_write"]
    assert "【批注】差 77.7 个百分点【批注完】" in asked["2_write"] and "【本章小结】\n- 小结一句" in asked["2_write"] and "77.7。" in asked["2_write"] and "先回到资料里核对" not in asked["1_write"] and meta["numbers_only_in_notes"] == {TWO: ["77.7"]}
    assert "77.7" not in asked["3_write"] + asked["6_write"] + asked["review"] and "【批注】" not in asked["6_write"] and "77.7" in (out / "noted.md").read_text() and not meta["without_notes"]


def test_a_chapter_without_notes_is_still_written_and_named(tmp_path, monkeypatch):
    meta, sent, _, _ = go(tmp_path, monkeypatch, s1_note=[None, None]); t = dict((n, said(b)) for n, b in sent); assert meta["status"] == "ok" and meta["without_notes"] == [ONE] and "批注" not in t["1_write"] and PARTS["一"] in t["1_write"]


def test_the_notes_can_be_read_before_the_report_is_written(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, only_notes=True); assert meta["status"] == "notes" and [n for n, _ in sent] == ORDER[:5] and (out / "noted.md").exists() and not (out / "result.json").exists()
    meta, sent, _, _ = go(tmp_path, monkeypatch); assert meta["status"] == "ok" and [n for n, _ in sent] == ORDER[5:]


def test_a_draft_has_neither_notes_nor_a_review(tmp_path, monkeypatch):
    meta, sent, found, out = go(tmp_path, monkeypatch, draft=True, s1_write=[plain("差 77.7 个百分点〔持仓〕。")]); assert [n for n, _ in sent] == ORDER[5:11] and meta["status"] == "ok" and meta["draft"] and not meta["checked"] and meta["report"] == meta["first_report"]
    assert "批注" not in said(sent[0][1]).split("资料到这里结束。")[1] and "77.7" in meta["reminders"][ONE][0] and "没有经过第二遍检查" in (out / "report_annotated.md").read_text() and [x["数字"] for x in found["数字问题"]] == ["77.7"] and W.worst_call("write") < W.worst_call()


def test_a_report_without_notes_is_still_reviewed(tmp_path, monkeypatch):
    meta, sent, _, _ = go(tmp_path, monkeypatch, no_notes=True); assert [n for n, _ in sent] == ORDER[5:] and meta["checked"] and not meta["without_notes"] and "批注" not in said(sent[0][1]).split("资料到这里结束。")[1]


def test_the_ending_can_be_written_again_from_the_same_chapters(tmp_path, monkeypatch):
    first, _, _, old = go(tmp_path / "a", monkeypatch, no_notes=True, s1_write=[dict(text="第一次写的一句。")], sreview=[dict(corrections=[fix(ONE, "第一次写的一句。", "检查改过的一句。")])]); before = {f.name: f.read_bytes() for f in old.iterdir() if f.is_file()}
    meta, sent, _, out = go(tmp_path / "b", monkeypatch, no_notes=True, chapters_from="a"); assert [n for n, _ in sent] == ["6_write", "review"] and meta["checked"] and meta["chapters_from"] == "a"
    assert first["report"]["chapter1"] == "检查改过的一句。" and meta["report"]["chapter1"] == "第一次写的一句。" and "第一次写的一句。" in said(sent[0][1]) and before == {f.name: f.read_bytes() for f in old.iterdir() if f.is_file()}
    (old / "started.json").write_text(json.dumps(json.loads(before["started.json"]) | {"input": "other"}))
    with pytest.raises(AssertionError, match="other data"): go(tmp_path / "c", monkeypatch, no_notes=True, chapters_from="a")


def test_writing_thinks_less_than_the_review(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch); how = {n: (b["reasoning_effort"], W.EFFORT["review" if n == "review" else "write"][1] in b.values()) for n, b in sent}
    assert how == {n: ("max" if n == "review" else "high", True) for n in ORDER} and json.loads((out / "started.json").read_text())["effort"] == {"write": "high", "review": "max"}


def test_a_chapter_is_plain_text_and_a_cut_off_one_is_asked_for_again(tmp_path, monkeypatch):
    text = "第一段说“好”。\n\n第二段说\"坏\"。"; meta, sent, _, _ = go(tmp_path, monkeypatch, s1_write=[plain("写到一半", "length"), plain(text)]); one = [b for n, b in sent if n == "1_write"]
    assert meta["report"]["chapter1"] == text and len(one) == 2 and meta["errors"] == ["1_write: cut off"] and "response_format" not in one[0] and "JSON" not in said(one[0]) and sent[-1][1]["response_format"] == {"type": "json_object"}


def test_the_task_comes_after_the_material(tmp_path, monkeypatch):
    _, sent, _, _ = go(tmp_path, monkeypatch); t = dict((n, b["messages"][-1]["content"]) for n, b in sent)
    assert t["2_write"].index(PARTS["二"]) < t["2_write"].index("现在只写第二章") and t["review"].index(PARTS["六"]) < t["review"].index("现在核对") < t["review"].index(FALL)


def test_the_review_corrects_the_part_it_names(tmp_path, monkeypatch):
    meta, _, found, out = go(tmp_path, monkeypatch, s2_write=[plain("近一年涨了 20.2%〔业绩和风险〕。另一句。")], sreview=[dict(corrections=[fix(TWO, "近一年涨了 20.2%", "近一年跌了 20.2%"), fix(ONE, SAME, "改后。")])]); r = meta["report"]
    assert r["chapter2"] == "近一年跌了 20.2%〔业绩和风险〕。另一句。" and r["chapter1"] == "改后。" and r["chapter3"] == r["summary"] == SAME and meta["corrections"] == 2 and not meta["not_applied"]
    assert "近一年涨了 20.2%" in (out / "report_first.md").read_text() and not found["数字问题"] and "没有经过" not in (out / "report_annotated.md").read_text()


def test_a_correction_that_names_the_wrong_part_still_finds_its_sentence():
    texts = {ONE: "甲。", TWO: "乙。"}; new, left = W.correct(texts, [W.Correction(**fix(ONE, "乙。", "丙。"))]); assert new[TWO] == "丙。" and not left


def test_what_the_program_noticed_reaches_the_review(tmp_path, monkeypatch):
    meta, sent, found, _ = go(tmp_path, monkeypatch, s1_write=[plain("前十大合计占净值 59.4%〔持仓〕。")], s2_write=[plain("说他近一年涨了 20.2%，差 77.7 个百分点。")]); t = said(sent[-1][1])
    noticed = meta["reminders"][TWO]; assert len(noticed) == 5 and all(w in x for w, x in zip(("没有注明出处", "称呼", "0.78 到 0.87", "20.2", "77.7"), noticed))
    assert all(f"- {TWO}：{x}" in t for x in noticed) and not meta["reminders"][ONE] and [x["数字"] for x in found["数字问题"]] == ["20.2", "77.7"]


def test_a_warning_taken_away_is_listed(tmp_path, monkeypatch):
    doubt = "持仓可能和合同不符。"
    meta, _, _, _ = go(tmp_path, monkeypatch, s1_write=[plain(f"{doubt}第二句。第三句。")], sreview=[dict(corrections=[fix(ONE, doubt, "持仓和合同相符。"), fix(ONE, "第二句。", "", "没有依据"), fix(ONE, "第三句。", "改后。")], rating="不建议")])
    assert [x["what"] for x in meta["to_look_at"]] == ["删掉或减弱了提醒"] * 2 + ["档位从观察改成不建议"] and meta["to_look_at"][1]["warning"] == "没有依据"


def test_one_of_two_warnings_taken_away_is_listed():
    review = W.Review(corrections=[W.Correction(**fix(ONE, "最大的风险是甲，乙也构成明显疑问。", "最大的风险是甲。"))], rating="观察", rating_reason="没有变"); e = W.Ending(**ENDING)
    assert len(W.to_look_at(e, review)) == 1 and not W.to_look_at(e, review, review.corrections)


def test_red_flags_come_from_the_program_and_limit_the_rating(tmp_path, monkeypatch):
    best = dict(s6_write=[dict(rating="值得考虑")], sreview=[dict(rating="值得考虑")]); meta, sent, found, out = go(tmp_path / "a", monkeypatch, flags=FLAGS | {LOW: {"结果": "有", "依据": "原文", "出处": "基金报告"}}, **best)
    assert [x["id"] for x in meta["report"]["red_flags"]] == NAMES and meta["report"]["red_flags"][2]["status"] == "有" and f"| {LOW} | 有 | 原文 | 基金报告 |" in (out / "report_basic.md").read_text() and found["档位超过红旗上限"] and not found["和程序查的红旗不同"]
    assert "contract" not in said(sent[-1][1]) and not go(tmp_path / "b", monkeypatch, **best)[2]["档位超过红旗上限"]
    assert go(tmp_path / "c", monkeypatch, flags=FLAGS | {ENDED: {"结果": "有", "依据": "", "出处": ""}})[2]["档位超过红旗上限"]      # 观察 is still too good


def test_the_ending_is_corrected_too(tmp_path, monkeypatch):
    meta, _, _, _ = go(tmp_path, monkeypatch, sreview=[dict(corrections=[fix("主要原因", "做法一致", ""), fix("结论", "结论一句。", "改后。")], rating="不建议")]); r = meta["report"]
    assert r["main_reasons"] == ["费用不高"] and r["conclusion"] == "改后。" and r["rating"] == "不建议" and meta["first_rating"] == "观察"


def test_a_sentence_that_is_not_in_the_report_is_asked_for_once_more(tmp_path, monkeypatch):
    bad, good = dict(corrections=[fix(ONE, "没有这一句", "改后")]), dict(corrections=[fix(ONE, SAME, "改后")])
    meta, sent, _, _ = go(tmp_path, monkeypatch, sreview=[bad, good]); again = [b for n, b in sent if n == "review"]
    assert len(sent) == 13 and len(again) == 2 and "没有这一句" in json.dumps(again[1]["messages"][-1], ensure_ascii=False) and meta["report"]["chapter1"] == "改后" and not meta["not_applied"]


def test_a_correction_that_never_fits_is_shown(tmp_path, monkeypatch):
    bad = dict(corrections=[fix(ONE, "没有这一句", "改后"), fix(ONE, SAME, "改后")]); meta, _, _, out = go(tmp_path, monkeypatch, sreview=[bad, bad])
    assert [x["original"] for x in meta["not_applied"]] == ["没有这一句"] and meta["report"]["chapter1"] == "改后" and "有 1 处没能放进报告" in (out / "report_annotated.md").read_text()


def test_a_failed_review_keeps_the_report_and_says_so(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, sreview=[None, None])
    assert len(sent) == 13 and meta["status"] == "ok" and not meta["checked"] and meta["report"] == meta["first_report"] and "这份报告没有经过第二遍检查" in (out / "report_annotated.md").read_text()


def test_a_run_that_stopped_goes_on_without_paying_twice(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, s3_write=[402]); assert meta["status"] == "failed" and [n for n, _ in sent] == ORDER[:8] and not (out / "result.json").exists()
    meta, sent, _, _ = go(tmp_path, monkeypatch); assert meta["status"] == "ok" and [n for n, _ in sent] == ORDER[7:] and len(meta["calls"]) == 13
    with pytest.raises(AssertionError): go(tmp_path, monkeypatch)


def test_a_sentence_that_stands_twice_is_left_alone():
    new, left = W.correct({ONE: "同一句。同一句。", TWO: "另一句。"}, [W.Correction(**fix(ONE, "同一句。", "改")), W.Correction(**fix(TWO, "另一句。", ""))]); assert new == {ONE: "同一句。同一句。", TWO: ""} and len(left) == 1


def test_wrong_sign_and_missing_block_are_found(tmp_path, monkeypatch):
    _, _, found, _ = go(tmp_path, monkeypatch, s4_write=[plain("近一年涨了 20.2%〔业绩和风险，2026-12-21〕。经理看好科技〔经理原话，2025年三季报〕。")])
    assert [x["数字"] for x in found["数字问题"]] == ["20.2"] and [x["问题"] for x in found["引用问题"]] == ["没有这个资料块", "资料里没有 2025年三季"]


def test_frozen_data_cannot_be_changed_or_replaced(tmp_path, monkeypatch):
    F = load("freeze"); monkeypatch.setattr(F, "HOME", tmp_path); out = F.freeze("v1", {"daily": ["000000"], "kept": ["000001"]}, lambda c: P | {"code": c})
    p = F.load("v1", "000001"); assert p["text"] == P["text"] and p["flags"] == FLAGS and p["group"] == "kept" and p["data"] == "v1"
    with pytest.raises(AssertionError): F.freeze("v1", {"daily": ["000000"]}, lambda c: P)
    f = out / "000000/input.txt"; assert not f.stat().st_mode & 0o222; f.chmod(0o644); f.write_text(P["text"] + " ")
    with pytest.raises(ValueError): F.load("v1", "000000")


def test_nothing_is_sent_beyond_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "OUT", tmp_path); monkeypatch.setattr(W, "BUDGET", 0); monkeypatch.setattr(W, "TOGETHER", 1); sent = []
    with pytest.raises(SystemExit): asyncio.run(W.main([P, P], 1.5 * W.CALLS * W.worst_call(), transport=httpx.MockTransport(lambda r: sent.append(r)), key="not-a-real-key"))
    assert not sent


def test_a_run_stops_before_the_step_that_could_pass_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "TOGETHER", 1); monkeypatch.setattr(W, "BUDGET", W.CALLS * W.worst_call()); meta, sent, _, out = go(tmp_path, monkeypatch)
    assert len(sent) == 1 and meta["status"] == "failed" and "budget" in meta["errors"][0] and not (out / "result.json").exists()
    monkeypatch.setattr(W, "BUDGET", 100); meta, sent, _, _ = go(tmp_path, monkeypatch); assert meta["status"] == "ok" and len(sent) == 11


def test_page_footer_is_taken_out_of_a_sentence():
    spec = importlib.util.spec_from_file_location("equity_text", HERE.parent / "report_text.py"); R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
    page = lambda n: f"某某混合型证券投资基金2026 年中期报告 第{n}页 共57页"
    assert R.clean("\n".join(["本基金未发生", page(1), "这种情形。", page(2), "另一句。", page(3)])) == "本基金未发生\n这种情形。\n另一句。"


def test_the_model_can_be_changed(tmp_path, monkeypatch):
    cheap = W.worst_call(); monkeypatch.setattr(W, "MODEL", "deepseek-v4-pro"); meta, sent, _, _ = go(tmp_path, monkeypatch); first = sent[0][1]
    assert first["model"] == meta["model"] == "deepseek-v4-pro" and first["thinking"] == {"type": "enabled"} and W.worst_call() > 2 * cheap


def test_openai_can_write_the_ending_for_chapters_of_deepseek(tmp_path, monkeypatch):
    go(tmp_path / "a", monkeypatch, no_notes=True); monkeypatch.setattr(W, "MODEL", "gpt-6.2-sol"); meta, sent, _, out = go(tmp_path / "b", monkeypatch, no_notes=True, chapters_from="a", sreview=[500, 500]); ending, review = sent[0][1], sent[1][1]
    assert [n for n, _ in sent] == ["6_write", "review", "review"] and not meta["checked"] and meta["model"] == "gpt-6.2-sol" and meta["chapters_model"] == "deepseek-flash" and "thinking" not in ending and ending["store"] is False
    assert (ending["reasoning_effort"], ending["max_completion_tokens"]) == ("high", 32_000) and (review["reasoning_effort"], review["max_completion_tokens"]) == ("xhigh", 48_000) and 1.2 < 2 * W.worst_call() < 1.3
    (out / "result.json").unlink(); assert go(tmp_path / "b", monkeypatch, no_notes=True, chapters_from="a")[0]["checked"]      # a run that stopped halfway can go on


def test_openai_has_its_own_address_and_one_price_all_day():
    at = lambda h: W.dt.datetime(2026, 12, 22, h); u = dict(prompt_tokens=1_000_000, prompt_tokens_details=dict(cached_tokens=400_000), completion_tokens=100_000)
    assert W.cost("gpt-6.2-sol", u, at(2)) == W.cost("gpt-6.2-sol", u, at(5)) == pytest.approx(0.4 * 0.10 + 0.6 * 2.50 + 0.1 * 10) and W.cost("deepseek-flash", u, at(2)) == 2 * W.cost("deepseek-flash", u, at(5))
    assert "api.openai.com" in str(W.connect("gpt-6.2-sol", None, "x").base_url) and "api.deepseek.com" in str(W.connect("deepseek-flash", None, "x").base_url)


def test_minimax_has_its_own_address_price_and_thinking(tmp_path, monkeypatch):
    go(tmp_path / "a", monkeypatch, no_notes=True); monkeypatch.setattr(W, "MODEL", "MiniMax-M4"); meta, sent, _, _ = go(tmp_path / "b", monkeypatch, no_notes=True, chapters_from="a"); ending, review = sent[0][1], sent[1][1]
    assert meta["checked"] and ending["model"] == "MiniMax-M4" and ending["thinking"] == {"type": "enabled"} and (ending["reasoning_effort"], review["reasoning_effort"]) == ("high", "max") and "96000" in json.dumps(review) and "api.minimax.io" in str(W.connect("MiniMax-M4", None, "x").client.base_url)
    assert W.cost("MiniMax-M4", dict(prompt_tokens=1_000_000, completion_tokens=100_000), W.dt.datetime(2026, 12, 22, 2)) == pytest.approx(0.80 + 0.31)


def test_one_model_can_review_what_another_wrote(tmp_path, monkeypatch):
    go(tmp_path / "a", monkeypatch, no_notes=True, s6_write=[dict(conclusion="第一次写的结论。")], sreview=[dict(corrections=[fix("结论", "第一次写的结论。", "别的结论。")])]); monkeypatch.setattr(W, "MODEL", "gpt-6.2-sol")
    meta, sent, _, _ = go(tmp_path / "b", monkeypatch, no_notes=True, draft_from="a", sreview=[dict(corrections=[fix("结论", "第一次写的结论。", "Sol 改过的结论。")])])
    assert [n for n, _ in sent] == ["review"] and sent[0][1]["model"] == "gpt-6.2-sol" and "第一次写的结论。" in said(sent[0][1]) and meta["report"]["conclusion"] == "Sol 改过的结论。" and meta["first_report"]["conclusion"] == "第一次写的结论。" and (meta["draft_from"], meta["chapters_model"]) == ("a", "deepseek-flash")
    assert sent[0][1]["reasoning_effort"] == "xhigh"; monkeypatch.setattr(W, "REVIEW_EFFORT", "high"); _, sent, _, out = go(tmp_path / "c", monkeypatch, no_notes=True, draft_from="a")
    assert (sent[0][1]["reasoning_effort"], sent[0][1]["max_completion_tokens"]) == ("high", 48_000) and json.loads((out / "started.json").read_text())["effort"]["review"] == "high"


def test_a_long_chapter_is_only_marked(tmp_path, monkeypatch):
    long = "这一句很长，" * 300; meta, sent, found, out = go(tmp_path, monkeypatch, s1_write=[plain(long)]); assert "超过上限" not in said(sent[-1][1]).split("资料到这里结束。")[1]
    assert meta["report"]["chapter1"] == long and meta["over_length"] == [f"它持有什么 {W.size(long):,} 字，上限 {W.LIMIT[0]:,} 字"] and "超过建议的上限：它持有什么" in (out / "report_annotated.md").read_text()
    assert "chapter1" in found["没有出处的章"] and "chapter2" not in found["没有出处的章"]


def test_the_table_of_red_flags_uses_the_words_of_the_sheet():
    parts = {**PARTS, "六": "## 六、红旗\n\n- 已公告清盘或终止合同：没有。写清楚的依据（只看标题）〔基金公告标题〕"}; out = W.tidy_flags(P | {"parts": parts})
    assert out[ENDED] == {"结果": "没有", "依据": "写清楚的依据（只看标题）", "出处": "基金公告标题"} and out[AUDIT] == FLAGS[AUDIT]


def test_sentences_that_say_something_is_missing_are_listed(tmp_path, monkeypatch):
    s = "资料没有说明这件事。"; _, _, found, _ = go(tmp_path, monkeypatch, s4_write=[plain(s)]); assert found["说资料没有的句子"] == [dict(部分="chapter4", 原句=s)]
