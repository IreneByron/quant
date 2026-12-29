# Q · 股票量化研究

Python 3.9+，仅使用标准库，无需安装第三方依赖。

[量化学习计划与进度打卡](docs/learning/README.md) · [第 1 课：读懂日线 CSV](docs/learning/01-market-data.md)

## 海外股票日内研究

用两份固定随机种子的合成五分钟行情，在北美和亚太时区分别重放同一策略。

```bash
python3 scripts/generate_intraday_demo.py output/intraday-demo
python3 -m quant intraday --data output/intraday-demo/demo_na.csv --fast 4 --slow 12 --output output/intraday-na
python3 -m quant intraday --data output/intraday-demo/demo_apac.csv --fast 4 --slow 12 --output output/intraday-apac
```

每份输入对应一个标的和一种计价货币。用有授权的历史行情替换合成文件时，保留以下字段。

```csv
timestamp,session,last_bar,open,high,low,close,volume
2024-01-02T09:30:00-05:00,2024-01-02,0,100,102,99,101,10000
```

时间戳为 K 线开始时刻，使用交易所当地时间和 UTC 偏移。每个交易日只在最后一根标记 `last_bar=1`，该标记应来自事先可知的交易时段。数据须覆盖完整交易日，并按时间严格递增。交易所日历、半日市、午休和缺失 K 线由数据准备阶段核对。

每个交易日重新预热均线，只用已完成的日内 K 线产生信号，在下一根开盘模拟成交。最后一根开盘退出持仓，当日结束时为空仓。默认手续费 1 bp、滑点 5 bp，可经命令行修改。模型使用整数股、仅做多，未模拟盘口、排队、部分成交、容量或市场专属税费。

每次运行输出 `summary.json`、逐根净值 `curve.csv` 和模拟成交 `trades.csv`。最大回撤和 Sharpe 使用每日结束净值，Sharpe 按 252 交易日年化。两个市场分别记账，无汇率换算或组合汇总。合成样本仅用于流程验证，尚无真实市场样本外结果或券商实盘记录。

## 美股日线快速开始

在此目录执行：

```bash
python3 -m quant demo-data
python3 -m quant backtest
open output/report.html
python3 -m quant paper
python3 -m quant paper
python3 -m unittest discover -s tests -v
```

示例 CSV 是固定随机种子生成的**合成行情**，不是美股历史价格；仅跳过周末，不代表真实交易所日历。默认 DEMO 为虚构标的。示例结果只验证程序流程。

## 使用真实历史数据

准备一个标的的日线 CSV，每行一个已完成交易日，按日期严格递增：

```csv
date,open,high,low,close,volume
2024-01-02,100,103,99,102,1000000
2024-01-03,102,104,101,103,1200000
```

```bash
python3 -m quant backtest --data data/AAPL.csv --fast 20 --slow 60 --cash 100000 --allocation 0.9 --fee-bps 1 --slippage-bps 5 --output output/aapl
python3 -m quant paper --data data/AAPL.csv --symbol AAPL --db aapl.sqlite
```

至少需要 slow + 1 根日线。输入须来自同一价格口径；不要混用复权收盘价和未复权开盘价。当前不处理拆股、分红、退市和汇率；使用未处理公司行动的数据会使结果失真，使用复权价格的模拟股数也不代表实际券商股数。请自行通过有授权的数据源导出 CSV；本版未接入在线行情服务。

## 策略与成交规则

20 日均线高于 60 日均线时持有多头，否则清仓。只在空仓时买入，不每日再平衡。默认入场资金比例 90%，是可修改的演示参数；价格变化后仓位可超过该比例。仅整数股，无融资、卖空或期权。

交易日 t 的开盘订单只使用 t-1 及更早的收盘数据。信号从 slow 根数据后开始。成交价按开盘价叠加不利滑点，费用按成交金额计算（1 bp = 0.01%）；买入股数同时受资金约束。没有模拟流动性、部分成交、价差、税费、真实订单排队。

## 输出

- summary.json：总收益、最大回撤（负数）、最终净值、日收益年化 Sharpe（无风险利率按 0，252 日假设）。指标包含暖启动期间的空仓日。
- curve.csv：现金、股数、净值及买入持有基准。基准为首日收盘买入的分数股理论曲线，不计成本，与策略执行时点不同。
- trades.csv：日期、方向、数量、成交价和费用。
- report.html：可离线打开的净值对比图。

## 本地模拟账户

paper 是**本地逐日重放模拟器**，并非券商模拟盘。首次运行会处理全部输入历史；随后在同一 CSV 追加已完成日线并再次运行，只处理新增日期。数据库以事务记录现金、持仓和逐日成交，重复运行不重复成交。需始终提供完整历史；已处理数据被修改、删除，或者参数/标的变化会拒绝继续，请使用新的数据库重新模拟。

一份数据库对应一个标的和一套参数。当前无定时调度或券商连接，也不会生成真实订单。下一阶段可在选定券商与行情源后增加数据同步、真实交易日历、模拟盘适配和订单对账。期权链、到期、行权指派与组合保证金需另行实现。

回测是基于假设的模拟结果，不代表实际业绩。参考：
https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-47

## 公司研究资料

财报、数据来源和估值假设按标的归档在 [公司资料目录](data/companies/)。具体研究见各标的目录中的说明或报告。

## 金融知识库

[金融知识库](docs/finance/README.md) 收录供研究和回测参考的金融概念。首篇是 [PCE 与美国通胀](docs/finance/pce.md)。

## 财报 HTML 的升降显示规则

同比、环比和较上年末的差额及变动率统一使用 **红色 `+` 表示上升，绿色 `-` 表示下降**。持平用默认文字颜色显示 `0` 或 `0.00%`。颜色只用于变动列，原始报表金额保留原有正负号和默认颜色。

跨越零值时标明「由负转正」或「由正转负」，分别沿用红色 `+` 和绿色 `-`。比较基数为零且发生变动时，标明「基数为零」，不显示百分比。

## 期权定价与到期盈利概率

`python3 -m quant.options <行情快照.json>` 用美式 CRR 二叉树估算每股和每张合约的理论权利金，并按不同股价漂移假设计算到期盈利及价内概率。可用 `--side long` 切换买方，`--premium` 输入每股实际成交权利金，`--fee-per-contract` 输入每张合约的总费用。标的示例及输入来源见公司资料目录。

这是单腿分析工具，不接入实时行情或券商。到期概率假设股价服从对数正态分布且仓位留至到期，不模拟提前指派、报价滑点或资金占用。定价中的股息输入是连续股息率，不直接模拟离散派息。

研究跨年期权时，可参考[圣诞老人行情的统计窗口](docs/finance/santa-claus-rally.md)。
