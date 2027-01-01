# US-OIS 美元 SOFR 远期节点

在全球、美国或点名 US-OIS 的任务中，先查 [DTCC 公开披露](https://pddata.dtcc.com/)，再核可用的具名报价和机构估值。一个合格节点即可保留当期指标。报告记录节点的实际起止、成交或报价时间、公开时点、出处和缺口。保留机构给出的精度，不从成交推断加息概率、日终中间价或完整政策路径。

## 采集与回读

在本次 evidence 目录运行。使用预检返回的 Python 和新建的输出目录。日期范围从清单读取。

```sh
"$py" -B "$scripts/us_ois.py" --manifest "$manifest" --output-dir ois --market
"$py" -B "$scripts/us_ois.py" --manifest "$manifest" --output-dir ois --replay
```

首次命令默认检查截止前最近 3 个已结束的 UTC 报告日。`--days` 可选 1 至 14，长假或缺档可扩大查找范围。`--limit` 默认选 12 个节点，最多 100 个。`--market` 另读 BlueGamma 免登录表，单独记录模型线索。独立诊断可用带时区的 `--as-of` 替代清单。

- 回读 `ois/us-ois.json`。检查 `attempts` 每项来源、状态和原因，`rejected` 各类过滤计数，`files` 留存件及摘要，`model_leads` 仅作线索。`research_routes` 是资料索引，未出现在实际尝试记录中的链接不能声称已查。浏览器或人工补查另存证据。
- `rows` 是标准台账候选。先核实来源与交易条件，再原样采用。保留一个 current，其余同日区间列 input，过期或较早样本列 history。将 `ois_coverage` 放入 disclosures，列明来源、实际区间和未覆盖期限。估值作为当期时把 `required_flags` 中的 estimated 合入 flags。保留估值方法及限制。
- 在 `review.metrics["US-OIS"]` 记录 method、note 和 files。直接取得成交用 direct，具名转引用 secondary，只有失败时用 blocked。files 包含 `ois/us-ois.json`、本次采用的压缩档和摘录等 evidence 相对路径。补采选新目录，保留旧证据及未改行原始来源。
- 返回 0 表示取得当期候选，2 表示未取得当期，1 表示配置、证据或校验出错。回读只检查本地留存件和重算的候选，不访问网络。返回 2 仍要查看历史行和失败原因。同一任务无当期证据时用 `excluded_reason` 结合实际尝试记录写入 `disclosures.excluded_metrics`，不额外补一个 missing 当期行。其他来源已经核实当期时不可剔除。

离线重建可使用官方原文件名，逐日重复 `--archive`。另有公开报价时可追加一次或多次 `--quotes`。已禁用网络时不要加 `--market`。请替换示例日期和文件名。

```sh
"$py" -B "$scripts/us_ois.py" --manifest "$manifest" --output-dir ois-check \
  --offline --archive CFTC_CUMULATIVE_RATES_2026_12_30.zip --quotes reviewed-quotes.json
```

## DTCC 的筛选和时间口径

1. [DTCC PPD 快速指南的 Cumulative Slice Reports 节](https://kgc0418-tdw-data2-0.s3.amazonaws.com/gtr/static/gtr/docs/RT_PPD_quick_ref_guide.pdf)按 UTC 归集当日公开的交易。quoted 为 Execution Timestamp，period 取纽约执行日。released 采用成交披露所属 UTC 日的 23:59:59 上界，time-kind=day。它描述当日成交在公开渠道出现的最迟日界，不能解释为 ZIP 本身的生成时刻或逐笔首发时刻。不得据此解释盘中事件反应。只用已结束的报告日。核实 [DTCC 更正公告](https://pddata.dtcc.com/ppd/info-center)，重发日档如无截止前同版证据须弃用。交易后新的公开更正可能改变后续任务的核验结果。
2. 查 CFTC Rates 中 NEWT/TRAD、单币种美元、UPI FISN 为 USD OIS、浮动基准明确为 SOFR 的交易。排除 Term SOFR、跨币种、非标准条款、组合、价差、其他付款、嵌入期权和两条或零条固定腿的记录。缺少非标准条款标志时仍需核对其他字段。同批所有已读取报告日先查原披露号与更正、撤销、终止、修改和重复 ID。受影响原交易剔除，更正记录不冒充新增成交。未取得的档案无法参与这项交叉核查。
3. [CFTC 数据元素 67](https://www.cftc.gov/media/8266/Part43_45TechnicalSpecification03012023REDLINE/download)的固定利率以年化小数表示。按固定腿实际位置读取并乘 100 显示百分数，保留两腿计息代码。合约本身的起息日必须晚于常规即期起息日，到期日晚于起息日。[合约规格](https://www.cftc.gov/sites/default/files/filings/orgrules/23/07/rules0724234386.pdf)和[美国固收休市表](https://www.sifma.org/resources/guides-playbooks/holiday-schedule)用于 T+2 初筛。2027 年另核[债券市场假期表](https://www.kiplinger.com/investing/stock-market-holidays)。脚本对未覆盖年份保守排除执行后七个日历日内起息的合约。特殊休市、非标准营业日历和未明确交易惯例的样本需复查，不能用该筛选规则反推合约日期。
4. 同日同区间同方法取最后一笔可核记录。按实际日期对照[美联储日历](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)、[2027 年原安排](https://www.federalreserve.gov/newsevents/pressreleases/monetary20250905a.htm)和[2026 年 11 月 12 日修订](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm)。2027 年 10 月只作策略讨论。相邻决议日精确匹配用于排序，不证明交易意图。优先近期成交或报价，再考虑机构估值。同一来源日优先相邻决议区间和短区间。候选超过七个日历日，或在截止日已起息，保守降为历史。未确认短期相对期限仍在未来时同样只保留历史。

## 具名公开报价与报告摘录

可用 `--quotes` 导入单个 JSON 对象或对象数组。先由采集者核对原文，留存公开资料标题、网址、实际摘录与时间证据。脚本核字段一致性，不替代原文查证。以下合成数据只说明格式，正式任务须替换为实际来源。

```json
{
  "agency": "Synthetic Research",
  "currency": "USD",
  "benchmark": "SOFR",
  "instrument": "OIS",
  "method": "quote",
  "source_type": "secondary",
  "url": "https://example.org/research.pdf",
  "quote_date": "2026-12-29",
  "published_date": "2026-12-30",
  "time_kind": "day",
  "tenor": "1Mx3M",
  "rate": "425",
  "unit": "bp",
  "excerpt": "USD SOFR OIS 1Mx3M 425bp"
}
```

- 区间可选 `start + end`、`start + term` 或 `tenor`。起止日用 YYYY-MM-DD。相对期限 1Mx3M 表示一个月后起息、期限三个月。明确起息且只给期限时，原样记录 term，例如 3M，不猜营业日调整后的到期日。摘录可含原表的列名、单位和同一行的 ISO 日期，保留可核文本。
- 报价用 quote，具名机构估值用 estimate。精确报价传带时区的 `quoted`。仅核到纽约报价日时传 `quote_date`，不得另填模拟时刻。公开时点用 `released` 和 `time_kind`，支持 release、observed、day。只证实纽约公开日时可用 `published_date` 和 day，按纽约日末判定。时间另有证据时附 `time_source` 公开链接。原始利率用字符串，单位只接受 %、bp 或 decimal。
- 常见失败分别记录为 access_denied、login_required、rate_limited、no_archive、timeout、network_or_io、dtcc_schema、invalid_archive、incomplete_utc_publication_day、not_sofr_ois_quote、missing_or_ambiguous_interval、after_cutoff_or_retrieval 等。访问被拒、登录受限或限流时停止该路径，保留已核实的其他来源。

## 公开路径与边界

| 路径 | 可用于本次研究的内容 |
|---|---|
| [BlueGamma 3M SOFR 远期表](https://www.bluegamma.io/sofr-forward-curve)、[建曲线方法](https://www.bluegamma.io/documentation/methodology/how-to-bootstrap-the-yield-curve) | 可核公开年末锚点和网页更新时间。公开表没有完整合约起止定义，保留为模型线索。其[联邦基金政策路径](https://www.bluegamma.io/central-banks/central-bank-interest-rate-forecasts/federal-reserve-interest-rate-forecast)是另一种模型输出。无需登录、试用或进入付费曲线 |
| [美联储 2026 年 7 月货币政策报告图 35](https://www.federalreserve.gov/monetarypolicy/2026-07-mpr-part1.htm) | 基于 EFFR OIS 估计的政策路径，可用于比较，不能当作 SOFR 成交 |
| [英格兰银行 2026 年 10 月 Mann 演讲图 2](https://www.bankofengland.co.uk/speech/2026/october/catherine-mann-nomura-investor-conference) | 区分美国 SOFR OIS 和调查，观察日为 2026 年 7 月 20 日。缺精确原表时不从像素推数 |
| [FAB 2026 年 8 月 21 日日评第 3 页](https://www.bankfab.com/-/media/fab-uds/investment-banking/market-insights/daily-market-chatter/2026/august/20260821.pdf?view=1) | 具名转引 Bloomberg 美元 SOFR OIS 5、10、30 年报价，未披露远期起息，不能直接填表 |
| 个人认证接口 | 只查[授权映射](./vendor-research.md)及同口径资料。隔夜 SOFR、FedWatch 概率、期货和基金利率目标各有独立口径 |
| [单期平价曲线推导](../scripts/ois_curve.py) | 仅限已冻结补充项 US-OIS-FWD。须同版、同起息、明确支付滞后、单期 ACT/360 和双腿同付。保留两条原始输入与独立推导行，不替代 US-OIS |

**2027 年 1 月 1 日单次实测**　按北京时间 2027-01-01 01:40 截止，脚本直接取得 12 月 28、29、30 日三个公开日档。共 624 条通过逐笔初筛，排除关联变更或重复标识 74 条，同日同区间同方法去重 255 条。默认取 12 个实际节点，独立离线回读匹配。首个样本见 [12 月 30 日 DTCC 日档](https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/CFTC_CUMULATIVE_RATES_2026_12_30.zip)，披露号 7164414728000000101，执行于 19:24:02 UTC，2027 年 1 月 27 日至 3 月 17 日，固定年率 4.38361%。BlueGamma 另取得四个模型线索。该验证没有回填原报告或提交真实交易档案。完整候选仍须结合当次截止、重发公告和原件复核。

## 个人认证渠道复核

2027-01-01，本机两套 CLI 在授权环境均报告 ready。富途美国宏观目录返回 24 个顶层条目，经济日历分别搜索 SOFR 和 OIS，未找到具备远期起息、到期、美元 SOFR OIS 固定利率和观察时点的同口径接口。同花顺金融数据 API 的 CLI 0.2.12 能力目录及 symbol search 检查了 SOFR、OIS、隔夜指数掉期，没有返回对应标的。结果仅适用于本次 CLI 版本、接口和授权，不能推断供应商的全部产品。目录或接口变更后在个人研究模式重新核实。只有预检 ready 才进行只读查询，绝不导出认证响应。

## 单期平价报价的单独推导

需要单独研究曲线时，首次准备显式加入 `--supplements US-OIS-FWD`。按[SOFR OIS 定价和支付滞后说明](https://btrm.org/wp-content/uploads/2024/03/BTRM-WP15_SOFR-OIS-Curve-Construction_Dec-2020.pdf)和[曲线构建示例](https://www.quantlibguide.com/Curve%20bootstrapping.html)先核定两条真实报价的同版、计息和支付约定。下列脚本仅适用于两个共用起息日、单期、固定浮动同日支付的美元 SOFR 平价 OIS。需要精确报价时刻、实际日期、同版原件，不能只用网站的模糊期限名。多次付息、缺基准、跨币种、价差、插值、推测支付日的情形均不支持。

```sh
"$py" -B "$scripts/ois_curve.py" --manifest "$manifest" --file curve.json
```

合成格式示例，实际运行必须换成可核实来源和内容。

```json
{
  "agency": "Synthetic Research", "source": "https://www.bis.org/statistics/",
  "quoted": "2026-03-02T15:00:00-05:00", "released": "2026-03-02T16:00:00-05:00",
  "retrieved": "2026-03-03T09:00:00-05:00", "currency": "USD", "index": "SOFR",
  "instrument": "OIS", "kind": "par", "compounding": "daily_compounded", "day_count": "ACT/360",
  "coupons": 1, "spread_bp": 0, "joint_payment": true, "payment_lag_bd": 2, "unit": "%",
  "spot": "2026-03-04",
  "points": [{"end":"2026-04-06","par_pct":"4.00"},{"end":"2026-06-04","par_pct":"4.20"}]
}
```

以 S 为实际起息日，T1、T2 为两个实际到期日，R 为用小数表示的平价利率。在确定性单曲线模型下，用 P(S,T) = 1 / (1 + R × ACT(S,T)/360) 分别恢复相对贴现因子。远期年化百分数为 (P(S,T1)/P(S,T2) − 1) × 36000 / ACT(T1,T2)。这一步忽略随机利率下的支付滞后凸性调整。原始两行标记 input，推导行标记 history，附原始分量和计算方法，不计入 US-OIS 完备率。把输入文件和对应原文登记到 review.metrics 的 files。未获得符合全部约定的来源时保留缺口，不把合成样例当作实测。
