# 基金初筛

从主动股票基金里每月选出 100 只，交给 Fund Analyst。不调用大模型。数据在 `data/screener/`，不进仓库。

## 环境

```bash
python3.12 -m venv screener/.venv && screener/.venv/bin/pip install -r screener/requirements.lock.txt
```

Mac 上 LightGBM 缺少 `libomp`，借用 scikit-learn 自带的那一份：给 `lib_lightgbm.dylib` 用 `install_name_tool -add_rpath` 加上 `sklearn/.dylibs` 的完整路径，再用 `codesign -f -s -` 重新签名。

## 顺序

在仓库根目录，用 `screener/.venv/bin/python -m` 依次运行：`screener.sources bulk`，`screener.sources closed`，`screener.panel`，`screener.compare tune`，`screener.compare score 3 1 6`，`screener.compare report`。测试是 `pytest tests/test_screener.py`。

`compare.py` 载入数据时截掉 2025-11-30 之后的部分，留作最后一次检验。需要本地已有 `data/tables/all_names.csv` 和 `data/universe/rating_seen.csv`。
