# 携程 TCOM / 9961（2026-12-08）

在项目根目录运行下文命令。

财务事实与逐项来源：`data/companies/TCOM/profile.json`；全部估值假设：
`data/companies/TCOM/valuation-inputs.json`；计算结果与阅读报告：
`output/TCOM-valuation/valuation.json`、`output/TCOM-valuation/report.html`。

使用TTM收入665.22亿元人民币，避免旺季Q3乘四。复用`quant.growth.estimate`的5年FCFF+永续终值，新增全年收入锚点及其他权益索偿扣除，NVDA季度周数逻辑保留。
基准股权价值2116亿元人民币，49.32美元/ADS；按分析汇率7.83换算386.15港元/普通股。
核心判断区间45–60美元；保守/乐观完整情景32.27/71.36美元。
每ADS对应1普通股，不套用A/H折价。所有增长、利润率、折现率、资产折价及现金预留均为分析假设。
2025年CFO减购建资产135.82亿元仅为历史分析代理，不能冒充公司官方FCF或2026Q3现金流。
报价参考仅为已核实2026-12-04收盘39.76美元，非12月8日实时价格。

重新计算（输出为USD，港元换算假设见profile）：

```bash
python3 -c 'import json; from pathlib import Path; from quant.growth import estimate; print(json.dumps(estimate(json.loads(Path("data/companies/TCOM/valuation-inputs.json").read_text())), ensure_ascii=False, indent=2))'
```

## 携程2026年财报明细表（截至2026-12-08）

阅读入口：[携程2026财报表格汇总](financials/2026/report.html)。
整理2026报告期已发布的Q1、Q2/H1、Q3财报，保留全部20个分页表区块，包括：
资产负债表、分业务收入及完整利润表、每股收益与加权股数、费用内股权激励、
GAAP/Non-GAAP及调整后EBITDA调节、中期US GAAP与IFRS利润及资产负债调节。
原表比较期、人民币/美元便利换算列和所有调节列保留；不把半年度值冒充单季度。
2026Q4及全年尚未披露；2026年发布的2025年年报属于上一报告年度，没有混入2026数据。

- `data/companies/TCOM/financials/2026/raw/`：港交所原始PDF及布局提取文本，包含处罚公告。
- `tables.json`：每表每行的原始显示值、带符号数值、单位、期间、会计口径、来源及PDF页码；原PDF SHA-256摘要可复核。
- `analysis.json`：从明细表计算季度指标，附增长放缓判断及处罚详情。
- `validation.json`：473项校验，涵盖收入分部、利润汇总、资产负债平衡、EBITDA/非GAAP/IFRS调节、跨公告重复披露及半年累计。

三份季度/中期公告均未披露完整现金流量表，明确标记为未披露，不能用净利润或EBITDA填充。
原表横线以`raw_values`保留，数值字段为`null`，不普遍等同于零。
IFRS差异表横向勾稽时按“无调整”解释横线；这不改变原始值。
每股数据不是百万元，股数也不受美元换算影响。

增长判断采用同季度同比：Q1收入增速17.19%、Q2为5.52%、Q3为4.99%，支持“今年以来集团收入增长放缓”，
不等于所有业务收缩或未来必然继续减速。Q2国际平台收入增速和Q3订单金额增速不可拼接为同一口径。

处罚决定2026-07-25收到、07-27公告，费用在Q2/H1确认。罚款35.21亿元、没收违法所得16.58亿元，
另退酒店保证金1.22亿元；财报列示处罚费用51.80亿元。公告前两项合计51.79亿元，与财报差100万元，
保留差异而不擅自归因为确定的舍入。未核实支付日期，不把费用确认等同现金支付。

离线重新生成全部JSON和HTML（Python标准库，无需网络）：

```bash
python3 scripts/prepare_tcom_financials.py
python3 -m unittest discover -s tests -v
```

原始PDF文本使用运行时提供的`pypdf.PdfReader(...).pages[i].extract_text(extraction_mode="layout")`提取，
`PAGE n`标记对应PDF的1起始页码；原PDF为最终依据。重新下载或替换来源后应重新提取并复核，
不能只更新摘要或删除失败校验。
