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

## 用 Qlib 核对

Qlib 装在单独的环境里：`uv venv --python 3.12 data/screener/qlib_env`，再 `uv pip install --python data/screener/qlib_env/bin/python -r screener/requirements.qlib.lock.txt`。LightGBM 的 `libomp` 处理方法同上。

1. `screener/.venv/bin/python -m screener.qlib_export` 把月度和每日数据转成 Qlib 的格式。
2. `data/screener/qlib_env/bin/python screener/qlib_train.py 收益3`（以及 `回撤3`）用 Qlib 训练，预测和我们的逐位相同。
3. `data/screener/qlib_env/bin/python screener/qlib_backtest.py month 名单`（或 `daily`）用 Qlib 的换仓和回测。名单是 `data/screener/qlib/scores/` 里的分数文件。

用在基金上要注意三点：Qlib 的中国市场默认设置把一期涨跌 9.5% 以上的当成涨跌停，不买也不卖，要设 `limit_threshold=None`；没有 `day_future.txt` 时，滚动任务会在最后一天报错；它假设赎回的钱当天就能再买，没有到账时间。

## 实验矩阵（61 组，全部由 Qlib 训练）

先把数据写成 Qlib 格式（`qlib_export`），然后：

```
screener/.venv/bin/python -m screener.matrix_data                      # 统一基金池、三种参考周期、两种标签
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python screener/matrix_train.py first 12 百分位 lgb      # 第一层：lgb forest ridge double
PYTHONHASHSEED=0 data/screener/qlib_env/bin/python screener/matrix_train.py join                     # 36 组融合
screener/.venv/bin/python -m screener.matrix_eval lists                 # 每组的名单
data/screener/qlib_env/bin/python screener/qlib_backtest.py daily 后_E01 前_E01                       # 动态调仓
screener/.venv/bin/python -m screener.matrix_eval tables                # 对比表
```

## 阶段 1：Rank IC 排查

`screener/checks/` 里的脚本都从仓库根目录运行：`PYTHONPATH=. data/screener/qlib_env/bin/python screener/checks/<名字>.py`，结果写到 `data/screener/stage1/`。

- `leak_check.py`：清盘基金覆盖、截断数据重算输入、换数据源重算收益。
- `cause.py`：把 Rank IC 拆成风格部分和基金自己的部分，按年、按基金类型统计。
- `missing.py`：假设漏掉一些清盘基金，Rank IC 最多会变多少。
- `fewer.py 1|2`：每月只用 550 只基金训练 LightGBM。
- `spread.py`：入选基金的实际排名每 5% 一档，以及第二层学到的权重。

结论：早期的高 Rank IC 不是数据问题。风格部分从约 0.21 降到约 -0.03，基金自己的部分从约 0.11 降到约 0.05，但每年都不是负的。
- `bands.py`：波动五档内部的 Rank IC，按同期行情和两个区间分开（行情只能事后知道，只用于诊断；要先跑 `cause.py`）。

## 阶段 2：六种预测目标

只改预测目标，其他和实验矩阵一样（24 个月、三种模型、等权融合）。

1. `python -m screener.targets labels` 生成四种新目标。
2. `data/screener/qlib_env/bin/python screener/targets_train.py 目标 lgb|forest|ridge` 训练，随机森林每次约 7 分钟。
3. `python -m screener.targets blend`，再 `lists`，然后用 `qlib_backtest.py daily` 回测 `后_T..` 和 `前_T..`。
4. `python -m screener.targets tables` 出总表。

## 阶段 3：每个月权重相同

`targets_train.py 目标 模型 每月等权` 训练，然后 `python -m screener.months blend`、`lists`、Qlib 回测 `后_W..` 和 `前_W..`，最后 `python -m screener.months tables`。结果和原来的权重分不出好坏，所以默认仍是每只基金等权。

## 三项诊断（不重新训练）

- `checks/inputs.py`：每个输入特征在波动档内的 Rank IC，按年份和行情分开。
- `checks/inputs_later.py`：每个月只用以前的结果选特征，看规律还在不在（先跑 `inputs.py`）。
- `checks/held.py`：推荐名单和实际持仓的重合、各自收益。`qlib_backtest.py` 的每日模式现在会另存每月名单后第一天的持仓。
- `checks/starts.py`：同一条换仓规则从不同月份开始，看六因子的领先是不是运气。

## 阶段 4：精简输入特征

- `market.py`：8 个市场数字，都是名单当时就知道的。
- `inputs_train.py 精简8|精简16|精简8加市场 lgb|forest|ridge`：每次重新训练时，只用当时已有结果的月份挑特征。加 `check` 会检查没有用到未来数据，不写文件。
- `fewer_inputs.py lists|tables`：做名单，和全部特征比较。
- 结果：没有一种可靠地好过全部特征。精简8 在早期更差；精简16 和全部特征差不多；更多市场信息没有帮助。

## RD-Agent 试验

`rd/` 让微软的 RD-Agent（提交 484776c）在我们的基金数据上自己提特征、自己设计模型。它写的代码在沙盒里运行：不能联网，读不到密钥，只能写自己的文件夹。数据、环境和记录在 `data/screener/rd/`，不进 git。

1. `rd/data.py` 准备给代理的数据（只到 2021 年底）和验收用的数据。
2. `rd/loop.py 金额上限 小时数` 启动，花到上限自动停；`rd/agent.py` 是场景和打分，`rd/make.py`、`rd/fit.py`、`rd/score.py` 是算特征、训练和回测。必须保留 `LITELLM_MODE=PRODUCTION`，否则 LiteLLM 会自己读 `.env`，密钥会进日志。
3. `rd/accept.py` 用代理没看过的 2022-01 到 2025-11 验收；`rd/random_picks.py` 和 10 组随机选的基金比较；`python -m screener.rd.report` 出 Excel。

结果（39 轮，接受 7 轮，$4.77）：研究期超额从每年 1.1% 升到 3.9%，但在没看过的年份，最终选择（2.5%）和起点的 LightGBM（2.5%）一样，找到的 13 个特征没有带来可靠的提高。所以不用它替换现在的主架构。

## 和随机选基金对比

任何结果旁边都要放随机选的成绩：同一套规则、同样扣费。先跑 `checks/held.py`，再依次跑：

- `checks/random_main.py 0 19`（Qlib 环境）：20 组随机组合，主要和早期两段。
- `checks/shape.py`：波动档内，分数从高到低各段的未来 3 个月收益。
- `checks/decay.py`：选中后 1 到 12 个月，每月还多赚多少。
- `checks/why.py`、`checks/why_report.py`：每一步各赚或亏多少，出 Excel。

结论：早期四路等权每年比随机多 4.4 个点（范围 2.0 到 7.4）；2019 到 2025.11 只多 0.7（-2.6 到 +3.3）。主因是预测变弱（档内 Rank IC 从 .177 到 .050），不是换仓规则；换仓限制和手续费又吃掉一部分。最大回撤 -39.0%，随机平均 -44.7%。

## 按波动档分别建模

`bands_train.py 目标 one|five|number 叶子 种子`（Qlib 环境）训练，`bands_look.py lists|signal` 做名单、比较排名能力，`qlib_backtest.py daily` 回测，`bands_table.py` 出表。

结果：五个模型没有可靠地好过一个统一模型。预测档内排名时，2019 到 2025.11 档内 Rank IC 是 .036 对 .041，最高波动档从 .019 降到 -.005；早期 .127 对 .159，可靠地更差。汇总后按预测收益选 100 只也不如每档 20 只稳：2019 年以后，统一模型少 2.2 个点（范围 -3.9 到 -0.7），早期多 1.3 个点。默认不变：一个模型，每档 20 只。

## 只选低波动三档

`calm_run.py 第几份 共几份`（Qlib 环境）回测前三档 60 只、前四档 80 只和同范围随机组合，`python -m screener.calm_table` 出表和净值图。分档仍按全部基金计算，不重新训练。

结果（四路等权，2019 到 2025.11，扣费）：前三档 60 只、每月最多换 6 只，年化 14.2%，回撤 -34.3%；全部 100 只是 13.9%，-39.0%。比同范围随机多 2.6 个点（-0.1 到 +4.2），全部 100 只时是 0.7。最多换 10 只时是 13.3%，-37.2%。注意：选前三档是看过这段成绩后定的，早期的选基优势没有变大。

## 高波动两档：什么样的基金公司更好

`python -m screener.company build|signal|gates` 算出 15 个公司指标（规模、基金数、经理数、产业覆盖、是否依赖一位明星等）并逐个测试；`company_run.py 第几份 共几份`（Qlib 环境）只在前 20 家公司里买第四、第五档，`python -m screener.company_table` 出表。公司按基金页面上现在的管理人算，规模只算主动权益基金。

结果（2019 到 2025.11，扣费，各档 20 只，每月最多换 4 只，随机选 20 组平均）：全部公司 14.8%，规模前 20 家 15.2%，经理人数前 20 家 15.5%，最不依赖明星的 20 家 16.1%（比全部公司多 1.3 个点，-0.3 到 +2.5）。回撤都在 -50% 到 -52%，下跌月没有少亏。2016 到 2018 年没有优势。用四路融合选时，限定公司没有稳定的好处。公司指标适合作参考，不适合作硬门槛。

## 高波动两档：公司擅长的行业是否匹配

`python -m screener.match build|signal|blends`，`match_run.py 第几份 共几份`（Qlib 环境），`python -m screener.match_table`。行业用净值和 10 个行业指数推算，不是真实持仓。同行业深度：同公司、行业相近、不同经理的基金有几只；同行业业绩：这些基金近三年扣掉市场和行业后的收益。

结果：同行业深度在两段时期的高波动 IC 都是正的（0.057、0.031），同行业业绩没有用（0.031、-0.011）。但给四路融合加分后，2019 到 2025.11 年化没有提高（四路 15.1%，加深度 15.1%，加不依赖明星 14.7%，加三项 14.3%），单独按公司选还不如随机。高波动的机器学习和公司指标研究到此结束。

## 高波动两档：五维综合评分

`python -m screener.five build|signal`，`match_run.py 第几份 共几份 five`（Qlib 环境），`python -m screener.five_table`。公司 25%、经理 25%、策略 20%、历史表现 20%，费用 10% 没有历史数据所以空着，其余按比例放大。权重和方向在看结果前定好。

结果（2019 到 2025.11，扣费）：五维评分 12.3%，加四路 12.7%，公司三指标 14.7%，都不如四路 15.1% 和随机 14.8%。事后发现单看近三年下跌捕获率（越低越好）是 17.0%，回撤 -43.6%，两段时期都超过 20 组随机；这是从 12 个指标里挑出来的，优势范围 -1.3 到 +4.6 个点。

`python -m screener.holdings` 每 4 秒一次慢慢下载 1,000 只高波动基金的持仓（到 2025 年），可以中断后继续。

## 低波动三档：上涨、下跌两路模型

`python -m screener.updown labels|scores|signal`，训练用 `targets_train.py 上涨日 lgb` 等，回测 `updown_run.py 第几份 共几份`（Qlib 环境），`python -m screener.updown_table`；高波动逐年对比 `python -m screener.year_lines`。

结果（前三档 60 只，换 6，2019 到 2025.11，扣费）：四路 14.2%，历史双捕获率 13.1%，只看上涨 12.3%，只看下跌 9.4%（回撤 -27.3%），两路等权 12.2%。两个模型的排名几乎相反（-0.92），学到的主要是最近 60 天的市场敏感度，合起来互相抵消。保留四路。

高波动用的下跌捕获率：基准 930950 月收益；往前 36 个月里 930950 下跌的月份，基金平均月收益除以指数平均月收益；至少 5 个这样的月份，不够按档内中间名次；历史不足三年用已有月份；档内从低到高各取 20 只，每月最多换 4 只。

八路版（每边三个模型加一路人工六因子，`updown eight|eight_signal`，`updown_run.py 第几份 共几份 eight`，`updown_table eight`）：2019 到 2025.11 年化 13.4%，回撤 -38.9%，比 6 路的 12.2% 好，仍不如四路的 14.2%；2019 到 2021 年比四路多 2.8 个点，2022 年以后少 2.8 个点。

两边都进前 25%（`python -m screener.both`）：2019 年以后每月平均只有 7 只符合，之后真的两边都进前 25% 的只占 2.4%（全部基金是 1.6%）。年化 9.3%，留到掉出前半再卖是 10.1%，低于四路 14.2% 和随机 60 只的 11.7%。每月要换掉约四分之三，费用高。事后真正两边都好的基金一个季度多赚 13.9%，但事先认不出来。

上涨、下跌预测各自的命中率（`python -m screener.hits`，再 `python -m screener.hits_report`；没有重新训练）：预测前 25% 的基金，实际上涨日也进前 25% 的：三模型 39.2%，四模型 37.9%，60 天 Beta 42.9%，120 天 Beta 40.0%；下跌日：51.4%、50.6%、54.3%、51.8%（随便猜 25%）。60 天 Beta 在两边都比模型准，三个时期都是。四模型预测攻守都进前 25% 的基金，进攻对 25.7%，防御对 26.4%，两边都对 2.8%，两边都错 50.7%，和全部基金（25%、25%、1.6%、51.7%）几乎一样。
