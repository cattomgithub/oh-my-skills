# 研究边界与采集细则

由采集进程在已冻结范围内按需读取。无需主笔在启动前重新阅读各地区取数实现。

## 🧭 核心原则（极严审计红线）

1. **区分公开来源与个人研究授权**。按[来源指南](./data-sources-guide.md)使用公开原件、本人授权的认证接口或指定的同口径转引。当前用户已明确个人非商业学习用途和部分数据授权，包括 港交所或台湾期交所转发的香港离岸人民币定盘、S&P Global 欧元区 PMI、Boursorama 意法十年债备选行情自动采集、欧洲四项公开事前调查及日本经济新闻社许可的日经 225 私人研究自动采集与计算。全球先行和跨资产的专项许可见[全球取数流程](./global-research.md)。按[中国](./cn-research.md)、[美国](./us-research.md)、[欧洲](./eu-research.md)和[日本](./jp-research.md)取数约定冻结用途，限本人私人研究、采集和报告使用。其他用户、用途变更和对外发布不能继承这些授权。本人另授权日本采集器从本机登录钥匙串使用已注册的 e-Stat API，限个人研究。不给出密钥、会话或私有链接。本人授权按[富途与同花顺取数规则](./vendor-research.md)复用两套官方 CLI 的认证。指标定义、统计期、版次、单位和可得时点核实后，接口数值可直接作为已核验数据。除上述途径外，禁止使用需凭据、付费、登录、注册、试用或私有终端的来源，禁止绕过访问限制。分别记录报价、可得、检索时间。
2. **零编造纪律**：严禁编造、插值、猜补任何历史或最新数值。仅 US-OIS、XA-MOVE 按公开可得性保留或说明后剔除，其余无法查实或尚未发布的指标须标 `暂缺`。
3. **完整审计元数据**：每一条已核验数据均须记录以下字段，并写入文末审计溯源清单：
   - **统计期**（如 `2026Q3`、`2026-11`、`2026-12-23`）
   - **数值与单位**（保留原始精度与符号）
   - **口径标签**（如季调/未季调、同比/环比/折年、初值/修订值/终值）
   - **状态标记**（`已核验` / `初值` / `修订值` / `暂缺`）
   - **发布机构**（官方机构全称或简称）
   - **可核验出处**（原始材料或具名转引的实际 HTTP(S) 链接，自行计算的结果回指分量，禁止伪造 URL）
   - **检索时间戳**（格式 `YYYY-MM-DD HH:MM TZ`，如 `2026-12-29 02:50 UTC+8`）
4. **强制遵循指标口径**：严格执行 [references/metric.md](./metric.md) 与 [references/data-sources-guide.md](./data-sources-guide.md) 中的 12 项特殊口径核验规则（如美元净流动性同日周三计算、中国 M1 2025 年 1 月新口径、中国 7 天期与 2026 年 11 月 2 日起隔夜固定利率分列、社融与贷款“余额变动≠当月新增”等）。
5. **务实置信度评级与立足现有数据**：按未四舍五入的当期完备率确定基础评级。**完备率 ≥ 80% 默认高，55% ≤ 完备率 < 80% 上限中，完备率 < 55% 上限低**。常规初值（`preliminary`）、合规具名转引（`secondary`）、局部缺口（`partial`）与跨资产背离（`divergent`）**不自动下调置信度**；缺失关键项（缺失 1 项上限中、`≥ 2` 项上限低）或存在 `conflict` / `offline-limited` / `estimated` / `stale` 时按[置信度标准](./analysis-framework.md#5-置信度评级标准)取最严格上限。无图降级仍评低。正文应立足现有数据深入分析，不反复渲染未获取数据的影响；全部缺失明细统一沉淀在文末附录。
6. **结论边界**：输出宏观周期定位、政策路径判断、跨资产交叉验证、大类资产方向倾向（`偏多` / `中性偏多` / `中性` / `中性偏空` / `偏空`）及证伪条件与风险，不给出具体交易点位。

## 数据来源与复算

1. 本人 `personal-education` 先运行 [vendor_sources.py](../scripts/vendor_sources.py) `--manifest`，按 [ID 映射](./futu-calendar.tsv) 及 routes 选取首选、补充和回退。优先富途指定宏观项及 FedWatch，原渠道补字段或回退。股指和 VIX 由 xa_sources.py 优先查富途，沪深 300 优先同花顺，铁矿石大商所优先、同花顺备选。中国社融与信贷、资金市场、国债和汇率流程不变。以下原渠道规则继续适用于对应原件及缺项。
2. 政策类数据遵循[政策规范](./policy-data.md)，原表使用 [policy_data.py](../scripts/policy_data.py)。美国研究先读[美国取数流程](./us-research.md)，运行 [us_sources.py](../scripts/us_sources.py)，脚本失败转公开网页。按授权采集 [FedWatch](../scripts/fedwatch.py)、ISM 和房贷数据，按需使用 MPT。八项公布前预期尽可能查机构报告和其他公开网页，逐源列示。
   - 中国研究用 [cn_sources.py](../scripts/cn_sources.py) 的 `--catalog` 定位 80 个编号，按截止日选用适用的逆回购固定利率，常规中国当期 77 项。CN-INFRAEX、CN-TREASURY 只在 topic.metrics 点名时采集。核查官方原文和七项公布前调查。海关直连失败优先由宿主在普通 Chrome 按官方年份导航取得两期第 2 表美元 XLS，按[原件回读](./snapshots.md#海关分区出口)复算，缺口再查具名公开转引。用 [cn_markets.py](../scripts/cn_markets.py) 采集中间价（外汇局优先）、中国货币网、中债和标普全球公开稿。香港定盘只取港交所或台湾期交所具名转发，禁止直连或在浏览器访问 TMA。中国具名事前调查按 A/B/C 分级，A、B 级保留，只有 A 级计算预期差。按[中国研究流程](./cn-research.md)逐项回退，用 [cn_calculate.py](../scripts/cn_calculate.py) 复算同比、融资、逆回购和利差，用 [cn_housing.py](../scripts/cn_housing.py) 生成逐城分量及 70 城等权涨幅。降权不改变当期分母。
   - 欧洲研究按冻结清单运行 [eu_sources.py](../scripts/eu_sources.py)，用 [eu_calculate.py](../scripts/eu_calculate.py) 复算四项利差。按[欧洲研究流程](./eu-research.md)执行 `browser_tasks` 和 `survey_search`。脚本失败由采集模型操作浏览器查 PMI 原稿、MPC 和 ONS，操作电脑查 ECB SMA 历次结果。意法债必要时按本人许可自动采集 Boursorama，四项预期尽量多源核实。普通研究采用可比的最新可得版本，时点复盘核准历史版本。按研究增量选择正文，降权不减分母。
   - 所有模式运行 [xa_sources.py](../scripts/xa_sources.py) `--manifest` 并加 `--no-browser`，按[浏览器补证](./codex-data-pipeline.md#浏览器补证)单独核实动态来源，同日复算利差，按授权读取中证和恒指动态页面，铁矿石按[大商所日行情](./global-research.md#铁矿石日行情)前一交易日持仓量选约，取当日同约结算价。隔离浏览器失败时，宿主可用 Computer Use 在普通 Chrome 直接读取 168 原址并[留存相邻两日可见表](./snapshots.md#大商所普通浏览器日表)。按实际时间核查，禁止复制浏览器会话。大商所日表无需 API，同花顺仅按本人授权回退。检查 `coverage`、`issues` 与 `browser_tasks`，按[时间补证](./global-research.md#时间补证与相对表现)核对可得性和空档。冻结了 GL 编号时运行 [gl_sources.py](../scripts/gl_sources.py) `--manifest`，仅在单独补证时对指定指标加 `--browser`。下载并解读[全球制造业 PMI 官方 PDF](./global-research.md#全球制造业-pmi-原稿)，已下载的批准原件优先用 pmi_import.py 回读。逐件复核中美欧关税公告、附件和生效阶段。BDI 仅查公开具名二手，SCFI 取官方综合值。四地流动性仅用同频完整共同期，拆分固定汇率货币变化、汇率贡献与分央行资产变化。
   - 日本区域或日本研究项另外运行 [jp_sources.py](../scripts/jp_sources.py) 读取冻结清单。按[日本研究流程](./jp-research.md)逐项回查原件、春斗轮次和三项事前调查。检查 e-Stat、Dashboard 和七项公开文件回退，核对 api.checks、supplement_releases 及原件时间。日本 A、B 级调查逐源列示，仅 A 级可算预期差，机构预测分开。工业生产回查公开工作簿，贸易明细与全国总额分列。使用 [jp_calculate.py](../scripts/jp_calculate.py) 复算两项名义 GDP 结构占比、一般会计财政收支、文件版剔软件投资及 JP-ETF 主值（月末账面净减少）。实际成交额有披露时单列。XA-USDJPY 首选日银东京 17 时买价，缺日用 ECB 同快照交叉复算。按[日本正文取舍](./jp-research.md#正文取舍)突出服务通胀、固定工资、进口价格传导与企业投资。本人 personal-education 可按许可自动采集、保存日经 225 历史并在私人报告中计算制图。
3. 严格执行 [references/data-sources-guide.md](./data-sources-guide.md) 中的 **12 项特殊口径强制核验清单**，尤其是复合计算指标（如美国净流动性、零售销售控制组、PPI-CPI 剪刀差、M1-M2 剪刀差、主权利差、美日 10Y 同日利差）。
4. 按数据源指南逐条记录十格台账和版本可得时间。美国派生项用 [us_calculate.py](../scripts/us_calculate.py) 计算，校验器按原始分量复核。依据目录标记逐项附[公布前一致预期](./data-sources-guide.md#公布前一致预期)，与 FedWatch、OIS 分列，无法核实调查快照时标暂缺，禁止计算或声称超预期。涉及[全球流动性合计](./data-sources-guide.md#全球流动性合计的输入)时列全同频同期分量、汇率及覆盖限制。
5. US-OIS 和 XA-MOVE 保留已核验的节点或日期，展示实取范围与缺口，未取得当期值时按[HTML 契约](./html-report-contract.md#32-取数前锁定范围)在附录说明剔除原因，不改原任务。其余缺项在台账中登记 `暂缺` 并注明原因。
6. **图表历史序列纪律**：若计划绘制时间序列折线图/柱状图，必须确保序列中**每一个点**均来自已核验来源；若历史序列不足，改用截面对比图或象限散点图，并在审计说明中注明，严禁补齐虚拟曲线。

美国 OIS 另按[远期节点规程](./us-ois.md)运行专用脚本。未取到完整曲线时仍保留单个合格节点。
