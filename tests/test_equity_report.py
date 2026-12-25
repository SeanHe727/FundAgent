"""The report flow from a fund sheet to a checked report, chapter by chapter, with a made-up fund and pretended model answers. No data, no network."""
import asyncio, importlib.util, json, pathlib, sys

import httpx2 as httpx
import pytest

HERE = pathlib.Path(__file__).resolve().parents[1] / "scripts/equity/report"; sys.path.insert(0, str(HERE))


def load(name):
    spec = importlib.util.spec_from_file_location(f"equity_{name}", HERE / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


W, C = load("write"), load("check"); NUMBERS = [f"R{i}" for i in range(1, 13)]
FLAGS = {k: {"结果": "没有", "依据": f"依据{k}", "出处": "基金公告标题"} for k in NUMBERS if k not in ("R3", "R6")}
PARTS = {"开头": "- 基金：测试基金（000000）。分析日期 2026-12-21〔基金档案〕\n- 现任经理：某某女士，2024-12-31 开始〔基金经理〕", "一": "前十大合计占净值 59.4%〔持仓〕", "二": "近1年 -20.2%，截止 2026-12-21〔业绩和风险〕\n另外 30 只，加上本基金共 31 只，相似程度 0.78 到 0.87〔同类和大盘背景〕", "三": "最大回撤 -60.2%〔业绩和风险〕", "四": "规模 3.74 亿元〔规模和持有人〕", "五": "管理费 1.20%〔基金档案〕", "六": "单个持有人占 20% 以上：没有〔基金报告〕"}
P = dict(code="000000", name="测试基金", day="2026-12-21", flags=FLAGS, changes=[], parts=PARTS, text="\n\n".join(PARTS.values()))
FALL = "近一年跌了 20.2%〔业绩和风险，2026-12-21〕。相似程度 0.78 到 0.87〔同类和大盘背景〕。"
SAME = "没有问题的一句。"
ENDING = dict(summary=SAME, conclusion="结论一句。", rating="观察", main_reasons=["做法一致", "费用不高"], contract=dict(status="没有", evidence="行业不限", source="基金档案"))


def fix(original, revised): return dict(original=original, revised=revised, evidence="资料原数字", kind="数字")


def go(tmp_path, monkeypatch, flags=FLAGS, **change):
    """change: the answers of a step in order, by its name with an s in front (s2_write=[...]); None for an answer that cannot be read, a number for an HTTP error."""
    monkeypatch.setattr(W, "OUT", tmp_path); monkeypatch.setattr(C, "OUT", tmp_path); sent = []; queue = {k[1:]: list(v) for k, v in change.items()}

    def reply(request):
        body = json.loads(request.content); text = "".join(m["content"] for m in body["messages"] if m["role"] == "user"); check = "现在只核对" in text
        i = 6 if "摘要、结论、档位" in text.split("资料到这里结束。")[1][:40] else next(n for n, t in enumerate("一二三四五", 1) if f"第{t}章" in text.split("资料到这里结束。")[1]); name = f"{i}_{'check' if check else 'write'}"; sent.append((name, body))
        usual = (dict(corrections=[]) | (dict(rating="观察", rating_reason="证据没有变", contract=None) if i == 6 else {})) if check else ENDING if i == 6 else dict(text=FALL if i == 2 else SAME)
        x = queue[name].pop(0) if queue.get(name) else {}
        if isinstance(x, int): return httpx.Response(x, json={})
        return httpx.Response(200, json=dict(id="x", object="chat.completion", created=1, model="m", choices=[dict(index=0, finish_reason="stop", message=dict(role="assistant", content="坏的回答" if x is None else json.dumps(usual | x, ensure_ascii=False)))], usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)))
    meta = asyncio.run(W.write(P | {"flags": flags}, transport=httpx.MockTransport(reply), key="not-a-real-key")); return meta, sent, C.check("000000") if meta["report"] else None, tmp_path / "000000"


ORDER = [f"{i}_{k}" for i in range(1, 7) for k in ("write", "check")]
said = lambda body: "".join(m["content"] for m in body["messages"])


def test_each_chapter_gets_its_own_part_and_its_own_page_of_the_skill(tmp_path, monkeypatch):
    meta, sent, found, out = go(tmp_path, monkeypatch); asked = dict((n, said(b)) for n, b in sent)
    assert [n for n, _ in sent] == ORDER and meta["status"] == "ok" and meta["checked"]
    for i, part in enumerate("一二三四五"):
        for step in ("write", "check"):
            t = asked[f"{i + 1}_{step}"]; assert PARTS["开头"] in t and PARTS[part] in t and not any(PARTS[x] in t for x in "一二三四五六" if x != part)
            assert t.count("【文件：") == (2 if step == "write" else 3) and f"【文件：{W.REFERENCES[i]}】" in t and "五个问题要连起来看" in t and ("拿资料逐句核对报告" in t) == (step == "check")
    assert PARTS["六"] in asked["6_write"] and PARTS["二"] not in asked["6_write"] and FALL in asked["6_write"] and "单个持有人占 20% 以上" in asked["6_write"]
    assert "\\u" not in asked["1_write"] and "已经写好并核对过的几章" not in asked["1_write"] and FALL in asked["3_write"]
    page = (out / "report_annotated.md").read_text(); order = [page.index(f"## {t}") for t in ("摘要", *W.CHAPTERS, "结论", "红旗检查", "档位的主要原因")]; assert order == sorted(order)
    assert not found["数字问题"] and not found["引用问题"] and not found["空的部分"] and found["红旗齐全"] and not found["档位超过红旗上限"] and not found["和程序查的红旗不同"]


def test_the_task_comes_after_the_material(tmp_path, monkeypatch):
    _, sent, _, _ = go(tmp_path, monkeypatch); t = dict((n, b["messages"][-1]["content"]) for n, b in sent)
    assert t["2_write"].index(PARTS["二"]) < t["2_write"].index("现在只写第二章") and t["2_check"].index("现在只核对") < t["2_check"].index(FALL)


def test_a_corrected_chapter_is_what_later_steps_read(tmp_path, monkeypatch):
    meta, sent, found, out = go(tmp_path, monkeypatch, s2_write=[dict(text="近一年涨了 20.2%〔业绩和风险〕。另一句。")], s2_check=[dict(corrections=[fix("近一年涨了 20.2%", "近一年跌了 20.2%")])])
    later = "".join(said(b) for n, b in sent if n[0] > "2"); assert "近一年跌了 20.2%" in later and "近一年涨了 20.2%" not in later and meta["corrections"]["2_check"] == 1
    assert meta["report"]["chapter2"] == "近一年跌了 20.2%〔业绩和风险〕。另一句。" and "近一年涨了 20.2%" in (out / "report_first.md").read_text() and not found["数字问题"] and "没有经过" not in (out / "report_annotated.md").read_text()


def test_what_the_program_noticed_reaches_the_check_of_that_chapter(tmp_path, monkeypatch):
    meta, sent, found, _ = go(tmp_path, monkeypatch, s1_write=[dict(text="前十大合计占净值 59.4%〔持仓〕。")], s2_write=[dict(text="R4 说他近一年涨了 20.2%，差 77.7 个百分点。")]); t = dict((n, said(b)) for n, b in sent)
    noticed = meta["reminders"][W.CHAPTERS[1]]; assert len(noticed) == 6 and all(w in x for w, x in zip(("没有注明出处", "红旗编号", "称呼", "0.78 到 0.87", "20.2", "77.7"), noticed))
    assert all(x in t["2_check"] for x in noticed) and "程序先查到的几处：" not in t["1_check"] and [x["数字"] for x in found["数字问题"]] == ["20.2", "77.7"]


def test_red_flags_come_from_the_program_except_the_sixth(tmp_path, monkeypatch):
    changed = dict(status="有", evidence="改后", source="持仓"); meta, _, found, _ = go(tmp_path, monkeypatch, flags=FLAGS | {"R4": {"结果": "有", "依据": "", "出处": ""}}, s6_write=[dict(rating="值得考虑")], s6_check=[dict(rating="值得考虑", contract=changed)])
    f = {x["id"]: x for x in meta["report"]["red_flags"]}; assert list(f) == NUMBERS and f["R3"]["status"] == "没查到" and f["R4"]["status"] == "有" and f["R6"] == dict(id="R6", **changed) and f["R7"]["evidence"] == "依据R7"
    assert found["档位超过红旗上限"] and meta["first_report"]["red_flags"][5]["status"] == "没有"


def test_the_ending_is_corrected_too(tmp_path, monkeypatch):
    meta, _, _, _ = go(tmp_path, monkeypatch, s6_check=[dict(corrections=[fix("做法一致", ""), fix("结论一句。", "改后。")], rating="不建议")]); r = meta["report"]
    assert r["main_reasons"] == ["费用不高"] and r["conclusion"] == "改后。" and r["rating"] == "不建议" and meta["first_rating"] == "观察"


def test_a_sentence_that_is_not_in_the_chapter_is_asked_for_once_more(tmp_path, monkeypatch):
    bad, good = dict(corrections=[fix("没有这一句", "改后")]), dict(corrections=[fix(SAME, "改后")])
    meta, sent, _, _ = go(tmp_path, monkeypatch, s1_check=[bad, good]); again = [b for n, b in sent if n == "1_check"]
    assert len(sent) == 13 and len(again) == 2 and "没有这一句" in json.dumps(again[1]["messages"][-1], ensure_ascii=False) and meta["report"]["chapter1"] == "改后" and not meta["not_applied"]


def test_a_correction_that_never_fits_is_shown(tmp_path, monkeypatch):
    bad = dict(corrections=[fix("没有这一句", "改后"), fix(SAME, "改后")]); meta, _, _, out = go(tmp_path, monkeypatch, s1_check=[bad, bad])
    assert [x["original"] for x in meta["not_applied"]] == ["没有这一句"] and meta["report"]["chapter1"] == "改后" and "有 1 处没能放进报告" in (out / "report_annotated.md").read_text()


def test_a_failed_check_keeps_the_chapter_and_says_so(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, s2_check=[None, None])
    assert len(sent) == 13 and meta["status"] == "ok" and meta["unchecked"] == [W.CHAPTERS[1]] and f"{W.CHAPTERS[1]}没有经过第二遍核对" in (out / "report_annotated.md").read_text()


def test_a_run_that_stopped_goes_on_without_paying_twice(tmp_path, monkeypatch):
    meta, sent, _, out = go(tmp_path, monkeypatch, s3_write=[402]); assert meta["status"] == "failed" and [n for n, _ in sent] == ORDER[:5] and not (out / "result.json").exists()
    meta, sent, _, _ = go(tmp_path, monkeypatch); assert meta["status"] == "ok" and [n for n, _ in sent] == ORDER[4:] and len(meta["calls"]) == 13
    with pytest.raises(AssertionError): go(tmp_path, monkeypatch)


def test_a_sentence_that_stands_twice_is_left_alone():
    new, left = W.correct({"a": "同一句。同一句。", "b": "另一句。"}, W.ChapterCheck(corrections=[fix("同一句。", "改"), fix("另一句。", "")]).corrections); assert new == {"a": "同一句。同一句。", "b": ""} and len(left) == 1


def test_wrong_sign_and_missing_block_are_found(tmp_path, monkeypatch):
    _, _, found, _ = go(tmp_path, monkeypatch, s4_write=[dict(text="近一年涨了 20.2%〔业绩和风险，2026-12-21〕。经理看好科技〔经理原话，2025年三季报〕。")])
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
    assert first["model"] == meta["model"] == "deepseek-v4-pro" and first["thinking"] == {"type": "enabled"} and first["reasoning_effort"] == "high" and all(32_000 in b.values() for _, b in sent) and W.worst_call() > 2 * cheap


def test_the_check_is_told_how_long_the_chapter_is(tmp_path, monkeypatch):
    long = "这一句很长，" * 300; meta, sent, found, out = go(tmp_path, monkeypatch, s1_write=[dict(text=long)]); t = dict((n, said(b)) for n, b in sent)
    assert f"建议 {W.LENGTH[0]} 字左右，上限 {W.LIMIT[0]} 字，现在是 {W.size(long)} 字" in t["1_check"] and "已经超过上限" in t["1_check"] and "已经超过上限" not in t["2_check"] and f"上限 {W.LIMIT[1]} 字" in t["2_check"] and "这一章建议" not in t["6_check"]
    assert meta["report"]["chapter1"] == long and meta["over_length"] == [f"它持有什么 {W.size(long):,} 字，上限 {W.LIMIT[0]:,} 字"] and "超过建议的上限：它持有什么" in (out / "report_annotated.md").read_text()
    assert "chapter1" in found["没有出处的章"] and "chapter2" not in found["没有出处的章"]


def test_the_table_of_red_flags_uses_the_words_of_the_sheet():
    parts = {**PARTS, "六": "## 六、红旗\n\n- 1. 已公告清盘或终止合同：没有。写清楚的依据（只看标题）〔基金公告标题〕"}; out = W.tidy_flags(P | {"parts": parts})
    assert out["R1"] == {"结果": "没有", "依据": "写清楚的依据（只看标题）", "出处": "基金公告标题"} and out["R2"] == FLAGS["R2"]


def test_sentences_that_say_something_is_missing_are_listed(tmp_path, monkeypatch):
    s = "资料没有说明这件事。"; _, _, found, _ = go(tmp_path, monkeypatch, s4_write=[dict(text=s)]); assert found["说资料没有的句子"] == [dict(部分="chapter4", 原句=s)]
