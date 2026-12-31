# 富途与同花顺认证取数

本人的私人非商业研究使用 `purpose=personal-education`。本机现有授权的富途牛牛 CLI 和同花顺金融数据 API（Fuyao）可以直接作为正式数据来源。按本页指定顺序取数，符合[指标口径](./metric.md)且证据齐全时允许标 `verified`，常规初值、修订值仍按原状态入账。无须另找公开转引才可核验。一般用途、其他用户和对外发布不继承授权。仅由官方 CLI 复用现有认证，禁止读取令牌文件、输出认证内容、传递个人链接或调用交易命令。失败回到原渠道。

## 一次取数及分工

在本轮内层工作区执行 [--preflight](./evidence-protocol.md)，保存两家状态，不查看或转存认证响应。ready 只表示官方 CLI 报告已有认证，not_logged_in、probe_failed、unavailable 等分别指未登录、探测未成功、命令缺失。受限时保留状态并回原件，不将探测或沙箱错误归咎于网站。

个人研究在 STEP 2 的证据目录中执行。所有窗口和范围同时受冻结清单约束。使用现有 Python 环境，执行前确认两个 CLI 可执行。各区域采集器仍处理补项、版本和回退。未列入认证映射的项目按原流程。

### 受限环境下的单项复核

先在受托沙箱保留预检及普通初采。沙箱中的未登录不能证明外层也未登录。若本轮要求的 US-FEDWATCH 或 XA-IRON 未取到，且沙箱内相应预检为 probe_failed、not_logged_in、network_error、launch_error，或预检 ready 但相应业务命令报网络、启动或请求失败，只为对应的以下命令单独申请一次沙箱外自动审核。说明来源、指标及本轮 evidence 目录。期数沿用初采，示例为 3 期。

```sh
"$py" -B "$skill_dir/scripts/vendor_sources.py" --manifest "$manifest" --metrics US-FEDWATCH --no-news > watch-recheck.json
"$py" -B "$skill_dir/scripts/xa_sources.py" --manifest "$manifest" --metrics XA-IRON --no-browser --periods 3 > iron-recheck.json
```

每条命令只使用一个供应商，在本次执行环境重新做认证预检。保留内层 auth.json，复核另用新文件名。对照 sandbox、provider_status、issues、attempts 及实际候选，在 review.metrics 的 files 和 note 记录差异。不要输出原始认证响应、重置凭据、附加输入文件或提升整批采集权限。审核拒绝、明确无权限、限流、外层仍失败或未登录时停止复核，按原渠道回退。缺期、口径不符、时点晚于截止不触发提权。退出 2 时检查已有候选及待核原因。

### 常规初采

```sh
python3 -B "$skill_dir/scripts/vendor_sources.py" --manifest "$manifest" --days 90 --periods 6 --upcoming 14 > vendor.json
python3 -B "$skill_dir/scripts/xa_sources.py" --manifest "$manifest" --periods 23 --no-browser > markets.json
```

- `vendor_sources.py --catalog` 无网络，列出优先级及可用 ID。根据观察窗口选择 1–366 个回查日和 1–100 条历史观测。年度长窗口按证据需要另查原始数据。日历一次最多 31 天、每页至多 100 条，沿 page_flag 翻至 completed。失败、限流重试后仍超额、缺列、口径变化时查 `issues`、`fallback` 和待核行。needs_period 列出仍需绑定统计期的编号。退出码 2 保留成功候选。退出码 0 也须核验。
- `routes.futu=primary` 时先用符合要求的富途行。原渠道补全细项、版本、实际可得时间或缺期。`supplement` 时原渠道优先，同口径的富途行可补缺。`lead` 只提供新闻检索线索。相同统计期的不同统计对象、调整方式或版本分别处理。相同口径同版的实质冲突回查原件，未解决时标暂缺。一个编号只计一个 current。
- `candidate` 是采集中间角色。核对后转为 current 或 history，分项仅作 input。按 `period`、`series`、`vintage` 和适用的实际生效日对齐。日历经常省略统计期，不可把公布月当作统计月或固定倒推一个月。优先用对应的明确历史期次或同份发布同一时刻、只有一个明确统计期的固定分项组，或从具名发布日程和原表核准。复核后可加 `--event-map FILE`，CSV 表头为 `indicator_id,event_time,metric,series,unit,period`，event_time 为详情 URL 中的 Unix 秒，单位为换算后单位。只允许匹配本次事件，禁止覆盖已知统计期和数值。缺统计期、版次、单位或可得时刻的行不能入账。
- [逐项映射表](./futu-calendar.tsv)中的短 ID 取自经济日历详情链接，按 2026-12-31 实测的地区、精确标题和中文详情核对。verified_event 只用于定位历史样本，不能当作新事件的时间。长 ID 见 [HISTORY](../scripts/vendor_rules.py)，来自宏观指标目录与历史样本。两个命名空间分开。禁止用模糊标题选项或把平台同名指标视为等价。变更 ID 前核实新详情与原发布口径。
- 日历显示的百分数直接以 % 记。历史 PERCENT 的小数乘 100。非农月变动按千人统一，日历万人乘 10、历史人数除以 1000。日历初请和续请按人统一，万人乘 10000。日本贸易差额的亿日元乘 100 为百万日元。核实实际样本倍率、季调、版本，不能再重复换算。日历秒、历史时间字符串和市场毫秒戳分别处理。零值保留，空值不补。

## 哪些指标先用富途

| 范围 | 优先项目和复核重点 |
| --- | --- |
| 美国增长与价格 | 实际 GDP 季环比折年率、ISM 两项、耐用品总额、工业生产、总体和核心 PCE 价格与 CPI。GDP 三版分开。ISM 的分项作 input，行业明细和其余分项回原件。PPI 仍按 BLS 最终需求。 |
| 美国就业与消费 | 非农总量和私人新增、失业率、参与率、时薪、初请、续请、JOLTS、密大信心及两项通胀预期、实际 PCE 环比、ADP 月报、U-6、平均工时。79 初请和 96 续请英文重名。密大总指数 198/208，排除预期分项 200/210。历史前值不可直接作两次非农修订。 |
| 中国基本面 | 实际 GDP、官方制造及非制造、工业增加值、两项民间 PMI、工业利润、固投总额、CPI、PPI、社零、城镇失业率、M1/M2、两档 LPR、外储、美元进出口同比。537 是工业同比，536 是环比。2025 年起 M1 核新口径并写 basis=M1-2025，合并期写 window=jan-feb。两道剪刀差照原式复算。社融、信贷、资金市场、国债及汇率路线不动。 |
| 欧洲及英国 | 欧元区、德法实际 GDP，欧元区两项 PMI、总体和核心 HICP、失业率、消费者信心、DFR、MRO，英国 Bank Rate 和不含奖金薪资。确认 GDP 季调及日历调整、HICP 排除项、薪资 KAI9。DFR/MRO 用生效日，保留决议时间。工业生产和零售只作补充。 |
| 日本 | 实际 GDP 及折年率、大型制造与非制造短观、东京两项 CPI、失业率、工业生产、会议目标利率、未季调贸易余额与日元进出口同比。日历 8060 对应会议，不用月度 1003000081。全国剔生鲜 CPI 只核 275，排除 1003000063。工资及投资计划须另核范围。专题 CI、景气观察仅在冻结时补充。 |
| 补充与线索 | 美国财政收支、开工、成屋、新屋、许可、FHFA 仅作补充。MBA 房贷不能替代 PMMS。韩国全月出口和台湾外销订单可补实值。全球运输、印度 GDP、关税、韩国月内和芯片、全球 PMI 及 GDPNow 查 news_leads，逐条核标题、日期和原发布方，未核新闻不直接进表。 |

## 政策、预期及历史时点

1. US-FEDWATCH 优先富途 `macro-fed-watch-target-rate`。从 `vendor_sources.py` 的 `policy.US-FEDWATCH` 核下一次 FOMC 会议及全部档位。按[浏览器补证](./codex-data-pipeline.md#浏览器补证)单独执行 `fedwatch.py --personal-education --cme-only --live --as-of "$iso_cutoff"`，不对认证 CLI 一起提权。保留零概率与精度，逐档 %，不补零或归一化。CME Current 负责补证和整组回退，单独诊断用 `--cme-only`。原报价时间能核实才写 quoted。只有在截止前已经观测到同口径完整富途分布时，允许用平台观测快照，省略 quoted，写 observed 和同一时刻的 released，basis 明示“富途观测，原报价时刻未披露”。不得将观测伪称 CME 报价、回填较早的截止时点或用于分钟级事件归因。若两路时间不同，数值相同也不能移植时间。没有来源报价、又在任务冻结后才发起的查询仅作检索线索，优先寻找此前留存的快照或截止前 CME 记录。用 vendor_sources.py 的 --snapshot 回读旧任务中截止前已存的完整观测，核实为待议会议才可用。核过完整档位才写 complete=true。所有档使用同一响应摘要、纽约日期和 meeting，series 为本档、ranges 为完整列表，最大档作 current，并列取低档。
2. 美联储与纽约联储原件用于政策、有效日、历史 SEP、资金分位及更正。富途补上下限、IORB、EFFR 和 WALCL。1003000013 仅核日度上限，决议用 77。IORB 写 effective。WALCL 只用周三美元金额，换算百万美元。富途点阵图只按核过 SEP 版次的完整年份计 COUNT 和 bin，逐年保留人数及 bins。联储原表补长期档、版次和缺年。统计量按原规则复算。
3. 目录 22 项预期使用映射表中 survey=yes 的 25 个事件类型。查 `consensus_snapshots`，只存实际值为空且预测已在公布前出现的事件。observed 是观测上界，scheduled 是该事件计划时间。用 `--snapshot 之前的vendor.json` 再读事前证据，必须同一 ID、事件时刻、统计期和序列。pending=true 仅表示晚于本次截止，留供以后复核。事后的 consensus、predict_value 和 previous 不足以证明事前预期。继续查具名原调查，保留分歧。中国、日本按各自调查规则分级。两地 B 级保留事前预期，仅 A 级可算预期差。不可用本机保存时间冒充调查冻结时刻。

## 跨资产和台账

个人研究的 `xa_sources.py` 优先富途 US..SPX、US..IXIC、US..VIX、HK.800000、JP..N225 的不复权日线，以及同花顺 000300.SH 日线。原市场来源保留回退。可用 `--no-vendors` 对照原线路，`--offline` 不调用 CLI。核实日线结束和公开可得时间。time_key 及日 K 的日期零点不能当作报价或发布时间。用 --market-times 按原值、来源和交易日回读核实的时间，日经保留东京收盘时刻。日历对齐包含半日市。XA-RVOL 冻结后自动计算五个股指的 20/60/120/252 日候选，也可用 `--rvol 20 60`。核对交易日历和全部输入、时间后按原专题规则登记 history。铁矿石见[大商所日表和同花顺备选](./global-research.md#铁矿石日行情)。

- 认证原始行写 `source_type=secondary`、`access=personal-authorized`，agency 写原发布机构，来源标签明确写富途或同花顺金融数据 API。第九格只链接采集器给出的无凭据 source。凭据、账户、会话及私有跳转链接不得出现在报告中。只在本次 evidence 留存允许的返回结果和摘要。
- 将 series、候选的 attrs 各键转为 extra_attrs 的 name/value 字符串，特别是 provider（futu 或 fuyao）、provider-id、provider-value（换算前原值）、evidence-sha256（对应 CLI 数据摘要）。日历行 item=actual 或 consensus，宏观历史行 item=value。FedWatch 的 provider-id=target-rate，点阵图用 dot-plot，逐档写原数。保留统计期、实际可得时间、精度、版本与原有专项字段。哈希用于定位本地证据，离线校验器不证明外部响应真实性。派生行只链接已核分量，不继承认证属性。
