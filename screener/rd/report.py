"""One Excel file with the result of the RD-Agent run. Run after accept.py and random_picks.py.
screener/.venv/bin/python -m screener.rd.report"""
import json
from pathlib import Path
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

RD = Path("data/screener/rd"); TO = Path("exports/基金初筛_RDAgent结果.xlsx"); X = "1day.excess_return_with_cost."
KEEP = {"yearly after fees": "扣费年化", "deepest fall": "最大回撤", X + "annualized_return": "超额年化（对930950）", X + "information_ratio": "信息比率", X + "max_drawdown": "超额最大回撤", "IC": "IC", "band Rank IC": "波动档内 Rank IC"}
WORDS = {"fund_log_size": "基金规模（取对数）", "net_flow_4q": "近四个季度的资金净流入", "stock_share": "股票仓位", "manager_tenure": "基金经理任职月数", "net_flow_1q": "近一个季度的资金净流入", "stock_share_change": "股票仓位的变化", "manager_changes_3y": "近三年换基金经理的次数", "style_spread_beta_126": "近126天对大小盘风格差的敏感度", "manager_funds": "基金经理同时管几只基金", "bond_share": "债券仓位", "growth_value_beta_drift_126": "成长价值风格最近半年的变化", "post_fall_active_252": "市场跌超1%后第二天，平均比主动基金指数多赚多少", "style_neutral_skipped_active_126": "扣掉市场和大小盘影响后，前7到1个月之间的平均收益"}


def sheet(b, name, T, notes=(), pct=(), num=()):
    w = b.create_sheet(name)
    for n in notes: w.append([n]); w.cell(w.max_row, 1).alignment = Alignment(wrap_text=False)
    if notes: w.append([])
    w.append(list(T.columns)); h = w.max_row
    for c in w[h]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="2F5D7C"); c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in T.itertuples(index=False): w.append([None if pd.isna(v) else v for v in r])
    for i, c in enumerate(T.columns, 1):
        for r in range(h + 1, w.max_row + 1):
            z = w.cell(r, i); z.alignment = Alignment(wrap_text=True, vertical="top"); z.number_format = "0.0%" if c in pct else "0.000" if c in num else z.number_format
        w.column_dimensions[get_column_letter(i)].width = min(60, max(12, *(2 * len(str(v)) for v in [c, *T[c].astype(str).str.slice(0, 28)])))
    w.freeze_panes = w.cell(h + 1, 2)


if __name__ == "__main__":
    A, R = pd.read_pickle(RD / "accept.pkl"), pd.read_pickle(RD / "random.pkl"); T = json.load(open(RD / "trace.json")); runs = [json.loads(x) for x in open(RD / "runs.jsonl")]; cost = sum(json.loads(x)["cost"] for x in open(RD / "spent.jsonl"))
    A["方法"] = A["方法"].replace({"RD-Agent 最终选择": "RD-Agent 最终选择（原始种子）"}); m = A[["方法", "时期", *KEEP]].rename(columns=KEEP); g = m[m["方法"].str.startswith("RD-Agent")].groupby("时期")[list(KEEP.values())].mean().reset_index().assign(方法="RD-Agent，五个种子平均"); D = R["draws"].rename(columns=KEEP).groupby("时期")[list(KEEP.values())]
    rnd = [x.reset_index().assign(方法=n) for n, x in (("随机选基金，10组平均", D.mean()), ("随机选基金，10组最低", D.min()), ("随机选基金，10组最高", D.max()))]; m = pd.concat([g, m, *rnd])[["时期", "方法", *KEEP.values()]].sort_values("时期", key=lambda s: ~s.str.startswith("验收"), kind="stable")
    b = Workbook(); b.remove(b.active); pct = ["扣费年化", "最大回撤", "超额年化（对930950）", "超额最大回撤"]
    sheet(b, "结果对比", m, ["验收期是代理没看过的年份；研究期是它挑特征和模型时反复看的年份，所以会偏好看。", "同一套规则：5个波动档各20只，共100只，每月最多换10只，扣申赎费。930950 是中证主动股基指数。"], pct, ["信息比率", "IC", "波动档内 Rank IC"])
    sheet(b, "和随机选的差距", R["rows"].sort_values("时期", key=lambda s: ~s.str.startswith("验收"), kind="stable"), ["比随机多：年化收益减去10组随机组合的平均。上下限是95%范围，按6个月一段重新抽样；范围跨过0，就不能排除是运气。"], ["扣费年化", "随机选年化", "比随机多", "下限", "上限"])
    y = R["years"]; ys = [c for c in y.columns if str(c).isdigit()]; y = y.groupby("方法", sort=False)[ys].first().reset_index(); y.columns = [str(c) for c in y.columns]; sheet(b, "每年比随机多多少", y, ["2025年只到11月。"], [str(c) for c in ys])
    log = [{"轮次": "起点", "类型": "模型", "内容": "LightGBM，原45个输入", "接受": "", "输入个数": 45, **{v: runs[0]["result"][k] for k, v in KEEP.items()}}]
    for i, e in enumerate(T, 1):
        r = next((x for x in runs if e["result"] and x["kind"] == e["kind"] and e["hypothesis"] in x["hypothesis"] and abs(x["result"]["IC"] - e["result"]["IC"]) < 1e-12), None); log.append({"轮次": i, "类型": "特征" if e["kind"] == "factor" else "模型", "内容": e["hypothesis"].split("```")[0].split("Runnable implementation")[0].strip()[:600], "接受": "是" if e["decision"] else "否" if e["result"] else "没有可用结果", "输入个数": r["inputs"] if r else None, **({v: e["result"].get(k) for k, v in KEEP.items()} if e["result"] else {})})
    sheet(b, "每一轮", pd.DataFrame(log), [f"共{len(T)}轮，接受{sum(bool(e['decision']) for e in T)}轮，估算花费 ${cost:.2f}（含试跑）。成绩都是研究期 2019-2021 的。内容是代理的原文。"], pct, ["信息比率", "IC", "波动档内 Rank IC"])
    last = [e for e in T if e["decision"]]; f = []
    for e in last:
        for t in (e["tasks"] if isinstance(e["tasks"], list) else json.loads(e["tasks"])):
            if t.startswith("factor_name"): n = t.split("\n")[0].split(": ")[1]; f.append({"第几轮加入": T.index(e) + 1, "特征": n, "意思": WORDS[n]})
    assert len(f) == 13; sheet(b, "最终特征和模型", pd.DataFrame(f), ["最终模型：线性模型，58个输入（原45个加下面13个），59个参数。每个输入取最新值和近12个月加权平均各一半，再加权求和。", "训练：2011-12 到 2016-12；用 2017-03 到 2018-09 决定何时停。之后不再重新训练。"])
    b.save(TO); print(TO); print(m.round(4).to_string())
