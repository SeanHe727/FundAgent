"""The check at the end: what the agent chose, on the years it never saw (lists 2021-12 to 2025-10, traded 2022-01 to 2025-11), next to our own methods. Fixed before any result of those years was looked at.
PYTHONPATH=. data/screener/rd/env/bin/python -m screener.rd.accept
The agent's choice is the last experiment it accepted: its factors and its model, trained once on 2011-12 to 2016-12 as during the research. Every portfolio starts anew in January 2022."""
import json, sys
import numpy as np, pandas as pd
from . import make as K

NEW = ("2021-12", "2025-10"); SEEDS = 5


def inputs(factors, where):
    X = K.base(where); return pd.concat([X, *[K.ready(K.factor(c, where).iloc[:, [0]].set_axis([n], axis=1)) for n, c in factors.items()]], axis=1)


def chosen():
    """Every accepted experiment of the full run, in order, with the code of its factors and its model."""
    T = json.load(open(K.RD / "trace.json")); R = [json.loads(x) for x in open(K.RD / "runs.jsonl")]; out = []
    for e in T:
        if e["decision"] and e["result"]: r = [x for x in R if x["kind"] == e["kind"] and x["hypothesis"].find(e["hypothesis"]) >= 0 and abs(x["result"]["IC"] - e["result"]["IC"]) < 1e-12]; assert r, e["hypothesis"]; out.append(r[-1])
    return out


def ours():
    """Our own scores, refitted every three months, and the six factors: the same numbers as in the earlier stages."""
    from ..targets import path
    even = lambda s: (s - s.groupby(level=0).transform("mean")) / s.groupby(level=0).transform("std"); L = pd.read_parquet(K.OUT / "labels.parquet")["人工六因子"]; P = {m: pd.read_parquet(path("档内排名", m))["score"] for m in ("lgb", "forest", "ridge")}; P = pd.DataFrame(P); D = P.apply(even)
    return {"我们的四路等权（每季重训）": D.assign(six=even(L.reindex(P.index))).mean(axis=1), "我们的三模型（每季重训）": D.mean(axis=1), "人工六因子": L}


if __name__ == "__main__":
    A = chosen(); last = A[-1]; rows = []
    def line(name, pred, tag):
        for per, (a, b) in (("研究期 2019-2021", K.LISTS), ("验收期 2022-2025.11", NEW)): rows.append({"方法": name, "时期": per} | K.score(pred, f"{tag}{'' if per[0] == '研' else '_new'}", a, b).to_dict())
    def agent(name, r, seed=0):
        X = inputs(r["factors"], "full"); job = r["job"] | ({"seed": seed} if seed else {}); p, log, n = K.train(X, job, r["model"]); old = pd.read_parquet(K.RD / f"work/models/{r['run']}/pred.parquet")["score"]; c = pd.DataFrame({"a": p["score"], "b": old}).dropna()
        if not seed: print(name, "rows", len(c), "rank correlation with the scores of the research run", round(c.groupby(level=0).corr("spearman").iloc[0::2]["b"].mean(), 5), flush=True)
        line(name, p, n); return X
    X = agent("RD-Agent 最终选择", last)
    for s in range(1, SEEDS): agent(f"RD-Agent 最终选择，随机种子{s}", last, s)
    B = K.base("full"); p, log, n = K.train(B, {}); line("LightGBM，原45个输入，只训练一次", p, n)
    if last["factors"] and last["job"]: p, log, n = K.train(X, {}); line("LightGBM，加上它的特征，只训练一次", p, n)
    if last["job"]: p, log, n = K.train(B, last["job"], last["model"]); line("它的模型，原45个输入", p, n)
    for name, s in ours().items(): line(name, s.rename("score").to_frame(), "our_" + K.md5(name)[:8])
    T = pd.DataFrame(rows); T.to_pickle(K.RD / "accept.pkl"); keep = {"IC": "IC", "band Rank IC": "档内IC", "yearly after fees": "扣费年化", "deepest fall": "最大回撤", "1day.excess_return_with_cost.annualized_return": "超额年化", "1day.excess_return_with_cost.information_ratio": "信息比率", "1day.excess_return_with_cost.max_drawdown": "超额回撤"}
    pd.options.display.width = 250; pd.options.display.unicode.east_asian_width = True; print(T[["方法", "时期", *keep]].rename(columns=keep).round(4).to_string())
