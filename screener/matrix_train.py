"""The experiment matrix, part 2: every model trained by Qlib on exactly the same rows and dates. Runs in Qlib's own environment with PYTHONHASHSEED=0:
data/screener/qlib_env/bin/python screener/matrix_train.py first 6|12|24 标准化|百分位 lgb|forest|ridge|double [seed]     first layer
data/screener/qlib_env/bin/python screener/matrix_train.py join                                                    second layer, all 36 settings"""
import contextlib, copy, io, logging, pathlib, sys, time, warnings
import numpy as np, pandas as pd, qlib
from qlib.contrib.model.double_ensemble import DEnsembleModel
from qlib.contrib.model.gbdt import LGBModel
from qlib.contrib.model.linear import LinearModel
from qlib.data.dataset import DatasetH
from qlib.data.dataset.handler import DataHandlerLP
from qlib.data.dataset.loader import StaticDataLoader
from qlib.data.dataset.weight import Reweighter
from qlib.model.base import Model
from qlib.model.ens.ensemble import AverageEnsemble
from qlib.workflow import R
from qlib.workflow.task.gen import RollingGen
from sklearn.ensemble import RandomForestRegressor

HOME = pathlib.Path("data/screener/qlib").resolve(); OUT = HOME / "matrix"; H, THREADS = 3, 4
FIRST, LATER = "2013-12-31", "2015-12-31"          # first forward scores of the first layer; from the second date on the second layer has two years of them to learn from
LGB = dict(learning_rate=.03, num_leaves=7, min_data_in_leaf=500, bagging_fraction=.7, bagging_freq=1, feature_fraction=.7, lambda_l2=10, num_threads=THREADS, verbosity=-1)


class Forest(Model):
    """scikit-learn's random forest behind Qlib's model interface."""
    def __init__(self, **k): self.model = RandomForestRegressor(**k)
    def fit(self, dataset, reweighter=None): d = dataset.prepare("train", col_set=["feature", "label"], data_key=DataHandlerLP.DK_L); self.model.fit(d["feature"].values, d["label"].values.squeeze(), sample_weight=None if reweighter is None else reweighter.reweight(d).values); return self
    def predict(self, dataset, segment="test"): x = dataset.prepare(segment, col_set="feature", data_key=DataHandlerLP.DK_I); return pd.Series(self.model.predict(x.values), x.index)


class SameMonths(Reweighter):
    """Every month of the training part counts the same, however many funds it has; the weights average 1, so that the penalties of the models keep their size."""
    def __init__(self): pass
    def reweight(self, data): t = pd.Series(data.index.get_level_values("datetime"), data.index); return len(data) / t.nunique() / t.map(t.value_counts())


MAKE = {"lgb": lambda s: LGBModel(loss="mse", num_boost_round=300, seed=s, **LGB),
        "forest": lambda s: Forest(n_estimators=200, min_samples_leaf=200, max_features=1 / 3, max_samples=.3, n_jobs=THREADS, random_state=s),
        "ridge": lambda s: LinearModel(estimator="ridge", alpha=10, fit_intercept=True),
        "double": lambda s: DEnsembleModel(base_model="gbm", loss="mse", num_models=3, enable_sr=True, enable_fs=True, alpha1=1, alpha2=1, bins_sr=10, bins_fs=5, decay=.5, sample_ratios=[.8, .7, .6, .5, .4], sub_weights=[1, 1, 1], epochs=300, seed=s, **LGB),          # Qlib's own settings for the two extra steps; every round is the same LightGBM as above
        "nnls": lambda s: LinearModel(estimator="nnls", fit_intercept=True)}


def walk(X, y, make, first, seed=1, last="2025-10-31", weights=None):
    """Refit every 3 months on all earlier months whose 3-month outcome was complete by then. Returns the forward scores and the weights of linear models."""
    months = [pd.Timestamp(d) for d in (HOME / "month/calendars/day.txt").read_text().split()]; a = [m for m in months if m >= pd.Timestamp(first) - pd.Timedelta(days=30)][0]; b = [m for m in months if m <= pd.Timestamp(last)][-1]
    H_ = DataHandlerLP(data_loader=StaticDataLoader(pd.concat({"feature": X, "label": y.to_frame("y")}, axis=1)), learn_processors=[{"class": "DropnaLabel"}])
    task = dict(dataset={"class": "DatasetH", "module_path": "qlib.data.dataset", "kwargs": dict(handler=H_, segments=dict(train=(months[1], months[months.index(a) - 1]), test=(a, b)))}); share = lambda t: {"dataset": {**t["dataset"], "kwargs": {**t["dataset"]["kwargs"], "segments": copy.deepcopy(t["dataset"]["kwargs"]["segments"])}}}
    out, w = [], {}
    for t in RollingGen(step=3, rtype=RollingGen.ROLL_EX, trunc_days=H, ds_extra_mod_func=None, task_copy_func=share).generate(task):
        g = t["dataset"]["kwargs"]["segments"]; assert months.index(g["train"][1]) + H <= months.index(g["test"][0]); np.random.seed(seed); model = make(seed); name = type(model).__name__
        data = DatasetH(handler=H_, segments={**g, "valid": (g["train"][1], g["train"][1])} if name == "DEnsembleModel" else g)          # DoubleEnsemble insists on a validation part; without early stopping it is only printed, never used
        with contextlib.redirect_stdout(io.StringIO()): model.fit(data, **({"verbose_eval": 0} if name == "LGBModel" else {}), **({"reweighter": weights} if weights is not None else {}))
        out.append(model.predict(data))
        if name == "LinearModel": w[g["test"][0]] = pd.Series(model.coef_, X.columns)
    return pd.concat(out).rename("score"), pd.DataFrame(w).T


def even(s): g = s.groupby(level="datetime"); return (s - g.transform("mean")) / g.transform("std")          # one scale for all parts before they are joined


def join(L):
    for n in (6, 12, 24):
        for lab in ("标准化", "百分位"):
            P = pd.DataFrame({m: even(pd.read_parquet(OUT / f"{n}_{lab}_{m}.parquet")["score"]) for m in ("lgb", "forest", "ridge")}); P["人工六因子"] = even(L["人工六因子"].reindex(P.index))
            for k, X in {"三模型": P.iloc[:, :3], "四路": P}.items():
                AverageEnsemble()({c: X[[c]].rename(columns={c: "score"}) for c in X}).loc[LATER[:7]:].rename("score").to_frame().to_parquet(OUT / f"{n}_{lab}_{k}等权.parquet")
                for how in ("nnls", "ridge"): s, w = walk(X, L[lab].reindex(X.index), MAKE[how], LATER); s.to_frame().to_parquet(OUT / f"{n}_{lab}_{k}{how}.parquet"); w.to_csv(OUT / f"weights_{n}_{lab}_{k}{how}.csv"); print(n, lab, k, how, w.mean().round(3).to_dict(), flush=True)


if __name__ == "__main__":
    warnings.filterwarnings("ignore"); qlib.init(provider_uri=str(HOME / "month"), region="cn", logging_level=logging.WARNING); R.log_metrics = lambda **k: None; L = pd.read_parquet(OUT / "labels.parquet")
    if sys.argv[1] == "join": join(L)
    else:
        n, lab, m = sys.argv[2:5]; seed = int(sys.argv[5]) if len(sys.argv) > 5 else 1; t = time.time(); X = pd.read_parquet(OUT / f"inputs_{n}.parquet"); s, w = walk(X, L[lab], MAKE[m], LATER if m == "double" else FIRST, seed); s.to_frame().to_parquet(OUT / f"{n}_{lab}_{m}{'' if seed == 1 else '_s' + str(seed)}.parquet"); print(n, lab, m, seed, len(s), "scores", round(time.time() - t), "s", flush=True)
