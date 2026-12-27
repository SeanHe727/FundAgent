"""Trains one model once and scores every later month. Runs inside the sandbox (screener/rd/bin/python), because the network's code is the agent's.
The folder holds x.parquet (all inputs, ready made), y.parquet (outcomes of the training and validation months only), job.json and, for a network, model.py.
The way of training is that of Qlib's GeneralPTNN, which RD-Agent uses: Adam, mean squared error, the best epoch on the validation months."""
import torch          # first: it brings the threading library that LightGBM needs
import json, time
import numpy as np, pandas as pd

STEPS = 12          # months a TimeSeries model looks back


def blocks(X, steps):
    """For every row the numbers of the rows of the same fund 11 ... 0 months earlier; -1 where the fund was not in the pool."""
    m, f = X.index.get_level_values(0), X.index.get_level_values(1); mi = pd.factorize(m, sort=True)[0]; fi = pd.factorize(f)[0]; at = np.full((fi.max() + 1, mi.max() + 1 + steps), -1); at[fi, mi + steps] = np.arange(len(X)); return np.stack([at[fi, mi + steps - k] for k in range(steps - 1, -1, -1)], axis=1)


def network(X, y, train, valid, job):
    from model import model_cls
    torch.set_num_threads(6); torch.manual_seed(job.get("seed", 0)); np.random.seed(job.get("seed", 0)); h = job["training"]; num = lambda k, d: float(h.get(k, d) if h.get(k, d) is not None else d); series = job["type"] == "TimeSeries"
    A = torch.tensor(np.vstack([X.values, np.zeros((1, X.shape[1]))]), dtype=torch.float32); B = torch.tensor(blocks(X, STEPS)) if series else None; take = (lambda i: A[B[i]]) if series else (lambda i: A[i]); Y = torch.tensor(y.values, dtype=torch.float32)
    net = model_cls(num_features=X.shape[1], **({"num_timesteps": STEPS} if series else {})); size = sum(p.numel() for p in net.parameters()); print(f"model parameters: {size}")
    opt = torch.optim.Adam(net.parameters(), lr=num("lr", 1e-3), weight_decay=num("weight_decay", 1e-4)); batch, patience, epochs = int(num("batch_size", 256)), int(num("early_stop", 10)), int(num("n_epochs", 100)); tr, va = torch.tensor(np.flatnonzero(train)), torch.tensor(np.flatnonzero(valid))
    def run(i): net.eval(); r = torch.no_grad(); r.__enter__(); out = torch.cat([net(take(j)).reshape(-1) for j in i.split(4096)]); r.__exit__(None, None, None); return out
    best, state, since, t0 = np.inf, None, 0, time.time()
    for e in range(epochs):
        net.train(); total = 0
        for j in tr[torch.randperm(len(tr))].split(batch):
            if len(j) < 2: continue
            loss = ((net(take(j)).reshape(-1) - Y[j]) ** 2).mean(); opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_value_(net.parameters(), 3.0); opt.step(); total += loss.item() * len(j)
        v = float(((run(va) - Y[va]) ** 2).mean()); better = v < best
        if e < 5 or better or e % 10 == 0: print(f"epoch {e}: train {total / len(tr):.5f} valid {v:.5f}{' best' if better else ''}")
        if better: best, state, since = v, {k: p.clone() for k, p in net.state_dict().items()}, 0
        else: since += 1
        if since >= patience: print("early stop at epoch", e); break
        if time.time() - t0 > job.get("seconds", 600): print("training time is over at epoch", e); break
    assert state is not None, "the loss was never a number"; net.load_state_dict(state); return run(torch.arange(len(X))).numpy()


def trees(X, y, train, valid):
    """The same LightGBM as in our own screener, with the number of trees chosen on the validation months."""
    import lightgbm as lgb
    p = dict(objective="mse", learning_rate=.03, num_leaves=7, min_data_in_leaf=500, bagging_fraction=.7, bagging_freq=1, feature_fraction=.7, lambda_l2=10, num_threads=6, verbosity=-1, seed=1 + job.get("seed", 0)); d = lgb.Dataset(X.values[train], y.values[train]); m = lgb.train(p, d, 1000, valid_sets=[lgb.Dataset(X.values[valid], y.values[valid])], callbacks=[lgb.early_stopping(50, verbose=False)])
    use = pd.Series(m.feature_importance("gain"), X.columns); print("trees", m.best_iteration, "most used inputs", ", ".join(use.nlargest(12).index)); return m.predict(X.values)


if __name__ == "__main__":
    job = json.load(open("job.json")); X = pd.read_parquet("x.parquet"); y = pd.read_parquet("y.parquet")["y"].reindex(X.index); t = X.index.get_level_values(0); has = y.notna().values; train, valid = has & (t <= pd.Timestamp(job["train_end"])), has & (t >= pd.Timestamp(job["valid_start"]))
    s = network(X, y, train, valid, job) if job["type"] != "LightGBM" else trees(X, y, train, valid); s = pd.Series(np.asarray(s, dtype="float64"), X.index); assert np.isfinite(s).all(), "some predictions are not numbers"
    v = pd.DataFrame({"s": s[valid], "y": y[valid]}); print("inputs", X.shape[1], "training rows", int(train.sum()), "validation rows", int(valid.sum()), "validation IC", round(float(v.groupby(level=0).apply(lambda d: d.s.corr(d.y)).mean()), 4)); assert s.groupby(level=0).std().min() > 1e-9, "a month's predictions are all the same"; s.rename("score").to_frame().to_parquet("pred.parquet")
