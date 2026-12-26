"""Every method gives one score per fund and month, higher is better. Rules need no training; models have fit(X, pct) and score(X), where pct is the future percentile."""
import numpy as np
from lightgbm import LGBMClassifier, LGBMRanker
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import Lasso

RULES = {
    "V1 过去1个月涨幅": lambda x: x.r1, "V1 过去3个月涨幅": lambda x: x.r3, "V1 过去6个月涨幅": lambda x: x.r6,
    "V2 过去1个月跌幅": lambda x: -x.r1,
    "V3 过去3个月去掉最近1个月": lambda x: x.r3x1, "V3 过去6个月去掉最近1个月": lambda x: x.r6x1,
    "V4 多因子评分": lambda x: x.r3 + x.r6 + x.r12 - x.vol12 + x.drawdown + x.in_falls,          # three for return, three for risk, equal weights, fixed beforehand
}
CORES = 8


class Classifier:
    def __init__(self, top, model): self.top, self.model = top, model
    def fit(self, X, pct, months): self.model.fit(X, (pct > 1 - self.top).astype(int)); return self
    def score(self, X): return self.model.predict_proba(X)[:, 1]


class Forest(Classifier):
    def __init__(self, top=.2, leaf=200, trees=200): super().__init__(top, RandomForestClassifier(trees, min_samples_leaf=leaf, max_features="sqrt", max_samples=.3, n_jobs=CORES, random_state=1))


class Boost(Classifier):
    def __init__(self, top=.2, leaves=15, trees=200): super().__init__(top, LGBMClassifier(num_leaves=leaves, n_estimators=trees, learning_rate=.03, min_child_samples=500, subsample=.7, subsample_freq=1, colsample_bytree=.7, reg_lambda=10, n_jobs=CORES, random_state=1, verbose=-1))


class Ranker:
    def __init__(self, leaves=15, trees=200): self.model = LGBMRanker(num_leaves=leaves, n_estimators=trees, learning_rate=.03, min_child_samples=500, subsample=.7, subsample_freq=1, colsample_bytree=.7, reg_lambda=10, lambdarank_truncation_level=200, n_jobs=CORES, random_state=1, verbose=-1)
    def fit(self, X, pct, months):
        grade = (pct > .7).astype(int) + (pct > .8) + (pct > .9); _, n = np.unique(months, return_counts=True); self.model.fit(X, grade, group=n); return self          # rows must be sorted by month
    def score(self, X): return self.model.predict(X)


class Linear:
    """LASSO on the percentiles; market readings are the same for every fund of a month and are left out."""
    def __init__(self, alpha=.001): self.model = Lasso(alpha=alpha)
    def cut(self, X): return X.drop(columns=["mkt3", "mkt12", "spread"], errors="ignore")
    def fit(self, X, pct, months): self.model.fit(self.cut(X), pct - .5); return self
    def score(self, X): return self.model.predict(self.cut(X))


MODELS = {"V5 随机森林": (Forest, [dict(top=t) for t in (.1, .2, .3, .5)]),
          "V6 LightGBM 分类": (Boost, [dict(top=t, leaves=l) for t in (.1, .2, .3, .5) for l in (7, 31)]),
          "V7 LightGBM 排序": (Ranker, [dict(leaves=l, trees=n) for l in (7, 31) for n in (100, 300)]),
          "V8 线性模型": (Linear, [dict(alpha=a) for a in (.0003, .001, .003)])}
