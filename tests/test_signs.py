"""Signs in the report check: a fall may be printed as -37.57% or as 跌了 37.57%, but not as a gain."""
import pathlib, re, sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts/equity/report"))
from signs import matches, numbers, sign_fits, tidy


def ok(sentence, value, pool):
    s = tidy(sentence); m = re.search(r"-?" + re.escape(value), s); same = matches(float(value), len(value.split(".")[1]), 1, pool); assert same
    return sign_fits(s, m.start(), m.end(), same)


@pytest.mark.parametrize("sentence", ["近三年收益是 -37.57%。", "近三年收益是 −37.57%。", "近三年跌了 37.57%。", "近三年亏损约 37.57%。", "近三年亏损超过 37.57%。", "最大回撤为 37.57%。",
                                      "沪深300涨了一成，基金却下跌 37.57%。", "三年里有 37.57% 的亏损。", "收益率为负 37.57%。", "全年下滑（-37.57%）。", "三只基金分别跌了 12.10%、37.57% 和 5.20%。", "跑输约 37.57 个百分点。", "两者相差 37.57 个百分点。"])
def test_fall_written_as_a_fall(sentence): assert ok(sentence, "37.57", [-37.57])


@pytest.mark.parametrize("sentence", ["近三年收益是 37.57%。", "近三年收益是 +37.57%。", "近三年涨了 37.57%。", "指数下跌，基金却上涨 37.57%。", "这只基金有涨跌，收益 37.57%。", "今年跑输约 24.30 个百分点；近三年收益 37.57%。", "回撤很大，近三年收益 37.57%。"])
def test_fall_written_as_a_gain_is_found(sentence): assert not ok(sentence, "37.57", [-37.57])


@pytest.mark.parametrize("sentence,right", [("近一年收益 20.15%。", True), ("近一年涨了 20.15%。", True), ("近一年收益 +20.15%。", True), ("近一年收益 -20.15%。", False), ("近一年下跌 20.15%。", False), ("收益率为负20.15%。", False), ("收益率为负 20.15%。", False), ("收益是负的20.15%。", False), ("收益倒退20.15%。", False), ("现金占比低于 20.15%。", True),
                                            ("前十大占比从高位下降到 20.15%。", True), ("费率区间是 10%-20.15%。", True)])
def test_gain(sentence, right): assert ok(sentence, "20.15", [20.15]) is right


def test_both_signs_in_the_material_cannot_be_told_apart(): assert ok("近一年收益 20.15%。", "20.15", [20.15, -20.15])


def test_numbers_keep_their_sign_but_not_the_dash_of_a_date():
    assert numbers({"a": -3.5, "b": "2025-12-21", "代码": "600519", "c": None, "d": True}) == [-3.5, 2025.0, 12.0, 21.0]
    assert numbers("利润 -1.2亿元，10%-20%") == [-1.2, -1.2e8, 10.0, 20.0]
