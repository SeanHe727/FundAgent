"""Runs RD-Agent's factor and model loop on our funds until the money is spent. The key is read into this process only; it is in no environment and no file of the run.
PYTHONPATH=. data/screener/rd/env/bin/python -m screener.rd.loop LIMIT_IN_DOLLARS HOURS [LOOPS] [resume]"""
import asyncio, json, os, sys, time
from . import make as K

BIN = str(K.ROOT / "screener/rd/bin"); GIVE = K.RD / "give"; MODEL = "gpt-6.1-terra"; MOST = 20000; BOOK = K.RD / "spent.jsonl"          # MOST: tokens one answer may have
A = "screener.rd.agent."
SET = dict(LITELLM_MODE="PRODUCTION", CHAT_MODEL=MODEL, EMBEDDING_MODEL="text-embedding-3-small", REASONING_EFFORT="medium", CHAT_STREAM="False", MAX_RETRY="6", RETRY_WAIT_SECONDS="5", LITELLM_LOCAL_MODEL_COST_MAP="True", MULTI_PROC_N="1", STEP_SEMAPHORE="1", ENABLE_MLFLOW="False",
           WORKSPACE_PATH=str(K.RD / "work/ws"), PICKLE_CACHE_FOLDER_PATH_STR=str(K.RD / "work/cache"), PROMPT_CACHE_PATH=str(K.RD / "work/prompts.db"), ARTIFACT_SIGNING_KEY_PATH=str(K.RD / "work/sign.key"), LOG_TRACE_PATH=str(K.RD / "log/run"), MLFLOW_DISABLE_AGENT_HINT="1",
           FACTOR_CoSTEER_data_folder=str(GIVE / "all"), FACTOR_CoSTEER_data_folder_debug=str(GIVE / "part"), FACTOR_CoSTEER_python_bin=BIN + "/python", FACTOR_CoSTEER_file_based_execution_timeout="600", FACTOR_CoSTEER_max_loop="5", MODEL_CoSTEER_max_loop="5",
           QLIB_QUANT_scen=A + "FundScenario", QLIB_QUANT_quant_hypothesis_gen=A + "FundHypothesisGen", QLIB_QUANT_model_hypothesis2experiment=A + "FundModelExperiment", QLIB_QUANT_factor_runner=A + "FactorRunner", QLIB_QUANT_model_runner=A + "ModelRunner", QLIB_QUANT_action_selection="bandit",
           **{f"QLIB_QUANT_{k}": v for k, v in K.SPLIT.items()})


class Spent(BaseException): """Not an Exception, so that no retry can catch it."""


def spent(): return sum(json.loads(x)["cost"] for x in open(BOOK)) if BOOK.exists() else 0.


def book(cost, **k):
    with open(BOOK, "a") as f: f.write(json.dumps(dict(time=time.strftime("%F %T"), cost=cost, **k)) + "\n")


def guard(limit):
    """Every request goes through here: refused if its dearest possible answer could pass the limit, and booked by the tokens OpenAI reports, thinking included."""
    import litellm, rdagent.oai.backend.litellm as L
    key = next(x.split("=", 1)[1].strip().strip("\"'") for x in (K.ROOT / ".env").read_text().splitlines() if x.startswith("OPENAI_API_KEY=")); litellm.openai_key = key; litellm.api_key = key; litellm.telemetry = False; litellm.drop_params = True; chat, embed = litellm.completion, litellm.embedding
    def completion(messages, **k):
        worst = sum(len(str(m["content"])) for m in messages) / 2.5 * 1.25e-6 + MOST * 5e-6
        if spent() + worst > limit: raise Spent(f"spent {spent():.3f} of {limit}")
        for x in ("temperature", "max_tokens", "stream"): k.pop(x, None)
        t = time.time()
        try: r = chat(messages=messages, max_completion_tokens=MOST, timeout=600, **k)
        except litellm.Timeout: book(worst, what="timeout"); raise
        u = r.usage; book(litellm.completion_cost(completion_response=r, model=MODEL), what="chat", into=u.prompt_tokens, out=u.completion_tokens, seconds=round(time.time() - t), id=r.id); return r
    def embedding(model, input, **k):
        if spent() + .01 > limit: raise Spent(f"spent {spent():.3f} of {limit}")
        r = embed(model=model, input=input, **k); book(r.usage.prompt_tokens * 2e-8, what="embedding", into=r.usage.prompt_tokens); return r
    L.completion, L.embedding = completion, embedding


def local():
    """RD-Agent tries networks in a conda or Docker environment; here it is the sandbox."""
    import rdagent.components.coder.model_coder.model as M
    from rdagent.utils.env import LocalConf, LocalEnv
    M.QlibCondaConf = lambda: LocalConf(default_entry="python main.py", bin_path=BIN, enable_cache=False, running_timeout_period=300, live_output=False)
    def env(conf): e = LocalEnv(conf=conf); e.conf.extra_volumes = None; return e
    M.QlibCondaEnv = env
    import pandas as pd, rdagent.components.coder.factor_coder.eva_utils as E
    ends = set(pd.read_hdf(GIVE / "part/fund_month.h5").index.get_level_values(0).unique())
    def dates(self, implementation, gt_implementation):          # RD-Agent's own check calls every table "daily", and its reviewer then turns down correct month-end tables
        _, d = self._get_df(gt_implementation, implementation)
        if d is None or "datetime" not in d.index.names: return "There is no datetime index to check.", False
        t = set(pd.to_datetime(d.index.get_level_values("datetime"))); miss = len(ends - t); return (f"The dates are fine: {len(ends & t)} of the {len(ends)} month ends are there" + (", one row per month end." if t <= ends else ", next to other days, which are ignored.") + " This trial uses a sample on purpose, 80 funds from 2015-01 to 2018-12; the same code is run on all funds and months up to 2021-12 afterwards, so the end of the dates is not a fault.") if miss <= 24 else f"{miss} of the {len(ends)} month ends (last trading days, the dates of fund_month.h5) are missing.", miss <= 24
    E.FactorDatetimeDailyEvaluator.evaluate = dates


def main(limit, hours, loops=None, resume=False):
    from rdagent.app.qlib_rd_loop.conf import QUANT_PROP_SETTING as P
    from rdagent.app.qlib_rd_loop.quant import QuantRDLoop
    guard(limit); local(); import numpy as np, random; np.random.seed(0); random.seed(0); a = time.time(); print("start", time.strftime("%F %T"), "already spent", round(spent(), 4), flush=True)
    q = QuantRDLoop.load(K.RD / "log/run", checkout=True) if resume else QuantRDLoop(P); q.loop_n = loops; q.step_n = None; q.plan["features"] = {c: "ready made" for c in K.base()}
    try: asyncio.run(q.run(loop_n=loops, all_duration=f"{hours}h")); end = "loops or time used up"
    except Spent as e: end = str(e)
    H = q.trace.hist; print("END", end, "| loops kept in the trace", len(H), "accepted", sum(bool(f) for _, f in H), "| spent", round(spent(), 4), "| hours", round((time.time() - a) / 3600, 2), flush=True)
    with open(K.RD / "trace.json", "w") as f: json.dump([dict(kind=e.hypothesis.action, hypothesis=e.hypothesis.hypothesis, reason=e.hypothesis.reason, tasks=[t.get_task_information() for t in e.sub_tasks], result=None if e.result is None else e.result.to_dict(), decision=bool(b), observations=b.observations, evaluation=b.hypothesis_evaluation) for e, b in H], f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    os.environ.update(SET); os.environ.pop("OPENAI_API_KEY", None); v = sys.argv[1:]; main(float(v[0]), float(v[1]), int(v[2]) if len(v) > 2 and v[2].isdigit() else None, "resume" in v)
