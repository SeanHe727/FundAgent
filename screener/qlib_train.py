"""Our two three-month models trained by Qlib: its data handler, its rolling task generator and its LightGBM wrapper. Runs in Qlib's own environment:
data/screener/qlib_env/bin/python screener/qlib_train.py 收益3|回撤3"""
import copy, pathlib, sys, time
import pandas as pd, qlib
from qlib.data.dataset.handler import DataHandlerLP
from qlib.data.dataset.loader import StaticDataLoader
from qlib.utils import init_instance_by_config
from qlib.workflow import R
from qlib.workflow.task.gen import RollingGen

HOME = pathlib.Path("data/screener/qlib").resolve(); HORIZON = 3
LGB = dict(learning_rate=.03, num_leaves=7, min_data_in_leaf=500, bagging_fraction=.7, bagging_freq=1, feature_fraction=.7, lambda_l2=10, num_threads=4, seed=1, num_boost_round=300)


def table(goal):
    T = pd.read_parquet(HOME / "table.parquet"); return pd.concat({"feature": T.drop(columns=["收益3", "回撤3"]), "label": T[[goal]]}, axis=1)


def tasks(handler, months, first="2015-12-31", last="2025-11-30"):
    """Refit every 3 months on everything before; trunc_days drops the months whose outcome was not complete yet."""
    a = [m for m in months if m >= pd.Timestamp(first) - pd.Timedelta(days=30)][0]; i = months.index(a)
    task = dict(model={"class": "LGBModel", "module_path": "qlib.contrib.model.gbdt", "kwargs": LGB}, dataset={"class": "DatasetH", "module_path": "qlib.data.dataset", "kwargs": dict(handler=handler, segments=dict(train=(months[1], months[i - 1]), test=(a, pd.Timestamp(last))))})
    share = lambda t: {"model": copy.deepcopy(t["model"]), "dataset": {**t["dataset"], "kwargs": {**t["dataset"]["kwargs"], "segments": copy.deepcopy(t["dataset"]["kwargs"]["segments"])}}}          # one handler for all tasks
    return RollingGen(step=3, rtype=RollingGen.ROLL_EX, trunc_days=HORIZON, ds_extra_mod_func=None, task_copy_func=share).generate(task)


if __name__ == "__main__":
    goal = sys.argv[1]; qlib.init(provider_uri=str(HOME / "month"), region="cn", exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm", "kwargs": {"uri": f"sqlite:///{HOME}/runs_{goal}.db", "default_exp_name": goal}}); T = table(goal); months = [pd.Timestamp(d) for d in (HOME / "month/calendars/day.txt").read_text().split()]
    H = DataHandlerLP(data_loader=StaticDataLoader(T), learn_processors=[{"class": "DropnaLabel"}]); out, t0 = [], time.time(); J = tasks(H, months); print(len(J), "tasks; first", J[0]["dataset"]["kwargs"]["segments"], "last", J[-1]["dataset"]["kwargs"]["segments"], flush=True)
    R.log_metrics = lambda **k: None          # one line per tree and refit would be 24,000 database writes; the summary below is what is kept
    for t in J: model, data = init_instance_by_config(t["model"]), init_instance_by_config(t["dataset"]); model.fit(data, verbose_eval=0); out.append(model.predict(data))
    pd.concat(out).rename("score").to_frame().to_parquet(HOME / f"pred_{goal}.parquet"); print(goal, "done", round(time.time() - t0), "s")
