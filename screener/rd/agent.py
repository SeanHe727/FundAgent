"""Our funds as an RD-Agent scenario. Only the classes that RD-Agent lets a user swap are here; its own loop, coders, feedback and choice between factor and model are used as they are."""
import json, time
import numpy as np, pandas as pd
from rdagent.core.developer import Developer
from rdagent.core.exception import FactorEmptyError, ModelEmptyError
from rdagent.scenarios.qlib.experiment.factor_experiment import QlibFactorExperiment
from rdagent.scenarios.qlib.experiment.model_experiment import QlibModelExperiment
from rdagent.scenarios.qlib.experiment.quant_experiment import QlibQuantScenario
from rdagent.scenarios.qlib.proposal.model_proposal import QlibModelHypothesis2Experiment
from rdagent.scenarios.qlib.proposal.quant_proposal import QlibQuantHypothesisGen
from . import make as K

LOG = K.RD / "runs.jsonl"; S = K.SPLIT
TASK = f"""We choose among about 500 to 2,000 Chinese actively managed equity mutual funds (NOT stocks). At the last trading day of every month a model scores every fund in the pool; a fund is in the pool with at least 24 months of history and a market beta of at least 0.5.
Target: the fund's total return over the NEXT 3 MONTHS, standardised (z-score) among the funds of the same month, so only differences between funds of one month count.
Portfolio: funds are split into five equal bands by 24-month volatility and the 20 best scores of every band are held, 100 funds in all, bought at the next day's value. At most 10 of the 100 funds are exchanged each month. Buying costs 0.15%, selling 0.5%. The benchmark is the CSI active equity fund index.
Funds behave differently from stocks: there is one value a day and no volume; return differences between funds come mostly from style and sector exposure and from manager skill, and are small and persistent or suddenly reversing. Short-term momentum reverses after market falls. Trading is slow, so a useful signal must hold for several months.
Data split: training {S['train_start'][:7]} to {S['train_end'][:7]} (about 28,500 fund-months), validation {S['valid_start'][:7]} to {S['valid_end'][:7]} (about 17,000), test {S['test_start'][:7]} to {S['test_end'][:7]}. The model is trained once and then used for the whole test period."""
BACK = {None: "The background of the scenario is as follows:\n" + TASK + "\nTwo things can be researched: factors (new inputs) and models (PyTorch networks).",
        "factor": TASK + """
This time, I need your help with the research and development of factors. A factor is one number per fund and month end, computed only from data known on that day, that helps to predict the target.
It is defined by name, description, formulation and variables, with every hyperparameter (window length and so on) fixed. The same measure over two windows is two factors.
A factor that differs between funds is turned into its place among the funds of the month before it reaches the model, so scaling it or taking a monotonic transformation changes nothing. The 45 base inputs listed in the data description are always used by the model; a factor that repeats one of them adds nothing and one that correlates 0.99 or more with an existing input is dropped.
Looking into the future is forbidden and tested: every factor is recomputed with the data after June 2019 removed, and it is rejected if any earlier value changes (for example by shift(-1), by a mean over the whole history, or by filling backwards).""",
        "model": TASK + """
This time, I need your help with the research and development of the model. The model is a PyTorch network that takes the inputs of one fund at one month end and predicts the target.
It is defined by name, description, architecture, hyperparameters, training_hyperparameters and model type: "Tabular" (inputs of the current month) or "TimeSeries" (inputs of the last 12 month ends).
The signal is very weak (a good monthly IC is 0.03 to 0.08) and the training set is small, so small, well-regularised networks usually beat large ones."""}
ENVIRON = "Python 3.11 on macOS (Apple M4, CPU only, no GPU), with numpy, pandas, scipy, scikit-learn, lightgbm, torch 2 and tables. No network access; files can be written only in the working directory."
FACE = {"factor": """Your python code should contain the import part, a function named "calculate_{factor_name}" and a main part that calls it under "if __name__ == '__main__'". Do not write any try-except block; errors are caught and reported to you.
The file is run with "python factor.py". It reads the .h5 files of the data description from the working directory and saves the result to "result.h5" there with key "data": a pandas DataFrame with the MultiIndex (datetime, instrument) and exactly one column named after the factor.""",
        "model": """Your python code should contain: 1. the imports; 2. a subclass of torch.nn.Module with __init__ and forward; 3. a variable "model_cls" set to that class. It is saved as "model.py" and used by "from model import model_cls".
Tabular: model_cls(num_features=n), input (batch_size, num_features). TimeSeries: model_cls(num_features=n, num_timesteps=12), input (batch_size, num_timesteps, num_features), oldest month first. The output shape is always (batch_size, 1). num_features changes as factors are added, so never hard-code it; no other argument is passed.
Do not write any try-except block or main part. The network must not assume anything about which funds share a batch."""}
SHAPE = {"factor": """A DataFrame with the MultiIndex (datetime: last trading day of the month, instrument: such as "OF000001") and one float column. Missing values are allowed. For example:
datetime    instrument
2015-01-30  OF000001     -0.0018
            OF000011      0.0057
2018-12-28  OF000001      0.0024""", "model": "A tensor of shape (batch_size, 1)."}
USE = {"factor": "The factor values are added to the 45 base inputs and the factors accepted so far, the current best model (LightGBM until a network is accepted) is trained once on the training months, and the portfolio described above is traded through the test period with fees.",
       "model": "The network is trained once on the training months with Adam and mean squared error, keeping the epoch with the lowest validation loss, on the 45 base inputs plus the accepted factors; its scores then drive the portfolio described above through the test period with fees."}


class FundScenario(QlibQuantScenario):
    def __init__(self):
        self._source_data = (K.RD / "give/part/README.md").read_text(); self._rich_style_description = "Funds"; self._experiment_setting = str(S)
    def background(self, tag=None): return BACK[tag]
    def join(self, d, tag): return d[tag] if tag else d["factor"] + "\n" + d["model"]
    def interface(self, tag=None): return self.join(FACE, tag)
    def output_format(self, tag=None): return self.join(SHAPE, tag)
    def simulator(self, tag=None): return self.join(USE, tag)
    def get_runtime_environment(self, tag=None): return ENVIRON
    def get_scenario_all_desc(self, task=None, filtered_tag=None, simple_background=None, action=None):
        if filtered_tag in ("Tabular", "TimeSeries"): filtered_tag = "model"
        if filtered_tag is None and action is None and not simple_background: action = "factor" if type(task).__name__ == "FactorTask" else "model"
        return super().get_scenario_all_desc(task, filtered_tag, simple_background, action) + "\n------Runtime environment------\n" + ENVIRON


SMALL = "The training set has about 28,500 samples (61 months) and the validation set about 17,000 (19 months); samples of one month are strongly related, so the effective size is far smaller. Keep the network small and choose the training hyperparameters accordingly. Do not generate a GNN. If an earlier model is good but its hyperparameters are not, you may return the same model with other values."


class FundHypothesisGen(QlibQuantHypothesisGen):
    def prepare_context(self, trace):
        c, ok = super().prepare_context(trace)
        if self.targets == "model": c["RAG"] = "1. Monthly fund inputs can be used as they are (Tabular) or as a sequence of 12 months (TimeSeries).\n2. " + SMALL
        return c, ok


class FundModelExperiment(QlibModelHypothesis2Experiment):
    def prepare_context(self, hypothesis, trace): c, ok = super().prepare_context(hypothesis, trace); c["RAG"] = SMALL; return c, ok


def codes(exp):
    """The factors of one experiment that ran and passed the coder's checks."""
    fb = exp.prop_dev_feedback or [None] * len(exp.sub_workspace_list); return {t.factor_name: w.file_dict["factor.py"] for t, w, f in zip(exp.sub_tasks, exp.sub_workspace_list, fb) if w and f and w.file_dict.get("factor.py")}


def values(C):
    """Values of the factors that run on the full history and do not see the future, and why the others were left out."""
    V, no = {}, {}
    for n, code in C.items():
        try:
            if not K.honest(code): no[n] = "it looks into the future: earlier values change when the data after June 2019 is removed"; continue
            d = K.ready(K.factor(code).iloc[:, [0]].set_axis([n], axis=1))
            if n in d: V[n] = d[n]
            else: no[n] = "more than 70% of its values are missing or it is nearly constant"
        except K.Bad as e: no[n] = "it failed on the full data: " + str(e)[-600:]
    return V, no


def twins(V, X):
    """New factors that repeat an input the model already has: mean correlation inside the months of 0.99 or more, RD-Agent's own limit."""
    t = X.index.get_level_values(0); Z = X.groupby(t).rank(); Z = Z - Z.groupby(t).transform("mean"); sd = (Z ** 2).groupby(t).sum() ** .5; out = {}
    for n, v in V.items():
        a = v.groupby(t).rank(); a = a - a.groupby(t).transform("mean"); c = Z.mul(a, axis=0).groupby(t).sum().div(sd).div((a ** 2).groupby(t).sum() ** .5, axis=0).mean().abs()
        if c.max() >= .99: out[n] = f"it repeats {c.idxmax()}"
    return out


class Runner(Developer):
    def accepted(self, exp):
        C, model = {}, None
        for b in exp.based_experiments:
            if isinstance(b, QlibModelExperiment): model = b
            elif b.sub_tasks: C |= codes(b)
        return C, model

    def run(self, exp, kind, X, model, note, C):
        job = dict(type=model.sub_tasks[0].model_type, training=model.sub_tasks[0].training_hyperparameters or {}) if model is not None else {}; code = model.sub_workspace_list[0].file_dict["model.py"] if model is not None else None
        t0 = time.time(); pred, log, name = K.train(X, job, code); r = K.score(pred, name); num = r[[isinstance(v, (int, float)) for v in r]].astype(float); num["1day.excess_return_with_cost.annualized_return "] = num["1day.excess_return_with_cost.annualized_return"]; num.name = "0"          # RD-Agent's bandit asks for this name with a space at its end
        exp.result = num; exp.stdout = (note + "\n" + log)[-2500:]
        with open(LOG, "a") as f: f.write(json.dumps(dict(time=time.strftime("%F %T"), kind=kind, run=name, hypothesis=str(exp.hypothesis), factors=C, inputs=X.shape[1], new=[t.factor_name for t in exp.sub_tasks] if kind == "factor" else [], tasks=[t.get_task_information() for t in exp.sub_tasks], job=job, model=code, note=note, log=log, result=r.to_dict(), seconds=round(time.time() - t0)), ensure_ascii=False) + "\n")
        return exp

    def first(self, exp):
        """The starting point: LightGBM on our 45 inputs."""
        b = exp.based_experiments[-1]
        if b.result is None: self.run(b, "start", K.base(), None, "", {})


class FactorRunner(Runner):
    def develop(self, exp):
        self.first(exp); old, model = self.accepted(exp); X = K.base(); V, _ = values(old); X = pd.concat([X, *[v.rename(n) for n, v in V.items()]], axis=1); new, no = values({n: c for n, c in codes(exp).items() if n not in V}); same = twins(new, X); no |= same; new = {n: v for n, v in new.items() if n not in same}
        note = "".join(f"Factor {n} was left out: {w}\n" for n, w in no.items())
        if not new: raise FactorEmptyError("No factor of this round could be used. " + (note or "None of them passed the code checks."))
        try: return self.run(exp, "factor", pd.concat([X, *[v.rename(n) for n, v in new.items()]], axis=1), model, note, {n: c for n, c in (old | codes(exp)).items() if n in V or n in new})
        except K.Bad as e: raise FactorEmptyError(str(e)[-1500:])


class ModelRunner(Runner):
    def develop(self, exp):
        self.first(exp); old, _ = self.accepted(exp); V, _ = values(old); X = pd.concat([K.base(), *[v.rename(n) for n, v in V.items()]], axis=1); w = exp.sub_workspace_list[0]
        if w is None or not w.file_dict.get("model.py"): raise ModelEmptyError("model.py is empty")
        try: return self.run(exp, "model", X, exp, "", {n: c for n, c in old.items() if n in V})
        except K.Bad as e: raise ModelEmptyError(str(e)[-1500:])
