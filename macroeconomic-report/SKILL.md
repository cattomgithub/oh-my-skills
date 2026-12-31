---
name: macroeconomic-report
description: 生成、恢复或修订全球、美国、中国、欧元区、英国、日本和跨资产宏观深度研报，支持政策路径、信用、通胀、房价、流动性等专题。按用途区分公开和个人研究授权来源，默认委派本机 gpt-6.3-astra (xhigh) 采集、复算和预处理数据，由主笔分析、自检并交付可追溯的单文件 HTML 报告。
---

# 🌐 宏观经济分析 Skill (`macroeconomic-report`)

本 Skill 用于以 [references/metric.md](./references/metric.md) 为完整数据底座、以 [references/analysis-framework.md](./references/analysis-framework.md) 为深度论证引擎、以 [references/chart-playbook.md](./references/chart-playbook.md) 为多样式可视化图谱，按用户确认的范围与主题产出**买方/券商级深度宏观研报**，并协同 `frontend-design`、`design-taste-frontend` 与 `kubai-icons` 动态定制交付**三段式独立单文件 HTML 研报**：**核心结论式摘要 → 命题驱动的深度研报正文（含多样式/复合 ECharts 内嵌图表、正文零数据脚注）→ 文末指标数据核验与参考研报附录**（默认浅色投研刊物基调 + Kubai 线性内联图标 + 打印 PDF 支持）。

## ✅ 适用范围

- **全球全景宏观报告**：覆盖美国、中国、欧元区及英国、日本、全球先行指标及跨资产指标六大板块
- **区域 / 单经济体宏观深度报告**：如仅聚焦美国、中国、欧元区/英国或日本（仍强制附带跨资产交叉验证指标）
- **宏观专题分析**：如美元净流动性、全球通胀与工资传导、欧债主权利差、日元套息交易、关税调整与外需先行指标等
- **材料复盘**。从用户提供的表格、公告或研报摘录提取待核问题，只引用可独立复核且符合本次用途的数据。

## 🚫 不适用范围

- 单只个股深度分析（请使用 `stock-analysis` skill）
- 具体股票推荐、买卖点位、目标价、止损价或仓位指令
- 无来源、无统计期的纯主观宏大叙事或猜数式预测

## 🧭 核心原则（极严审计红线）

1. **区分公开来源与个人研究授权**。按[来源指南](./references/data-sources-guide.md)使用公开原件、本人授权的认证接口或指定的同口径转引。当前用户已明确个人非商业学习用途和部分数据授权，包括 港交所或台湾期交所转发的香港离岸人民币定盘、S&P Global 欧元区 PMI、Boursorama 意法十年债备选行情自动采集、欧洲四项公开事前调查及日本经济新闻社许可的日经 225 私人研究自动采集与计算。全球先行和跨资产的专项许可见[全球取数流程](./references/global-research.md)。按[中国](./references/cn-research.md)、[美国](./references/us-research.md)、[欧洲](./references/eu-research.md)和[日本](./references/jp-research.md)取数约定冻结用途，限本人私人研究、采集和报告使用。其他用户、用途变更和对外发布不能继承这些授权。本人另授权日本采集器从本机登录钥匙串使用已注册的 e-Stat API，限个人研究。不给出密钥、会话或私有链接。本人授权按[富途与同花顺取数规则](./references/vendor-research.md)复用两套官方 CLI 的认证。指标定义、统计期、版次、单位和可得时点核实后，接口数值可直接作为已核验数据。除上述途径外，禁止使用需凭据、付费、登录、注册、试用或私有终端的来源，禁止绕过访问限制。分别记录报价、可得、检索时间。
2. **零编造纪律**：严禁编造、插值、猜补任何历史或最新数值。仅 US-OIS、XA-MOVE 按公开可得性保留或说明后剔除，其余无法查实或尚未发布的指标须标 `暂缺`。
3. **完整审计元数据**：每一条已核验数据均须记录以下字段，并写入文末审计溯源清单：
   - **统计期**（如 `2026Q3`、`2026-11`、`2026-12-23`）
   - **数值与单位**（保留原始精度与符号）
   - **口径标签**（如季调/未季调、同比/环比/折年、初值/修订值/终值）
   - **状态标记**（`已核验` / `初值` / `修订值` / `暂缺`）
   - **发布机构**（官方机构全称或简称）
   - **可核验出处**（原始材料或具名转引的实际 HTTP(S) 链接，自行计算的结果回指分量，禁止伪造 URL）
   - **检索时间戳**（格式 `YYYY-MM-DD HH:MM TZ`，如 `2026-12-29 02:50 UTC+8`）
4. **强制遵循指标口径**：严格执行 [references/metric.md](./references/metric.md) 与 [references/data-sources-guide.md](./references/data-sources-guide.md) 中的 12 项特殊口径核验规则（如美元净流动性同日周三计算、中国 M1 2025 年 1 月新口径、中国 7 天期与 2026 年 11 月 2 日起隔夜固定利率分列、社融与贷款“余额变动≠当月新增”等）。
5. **务实置信度评级与立足现有数据**：按未四舍五入的当期完备率确定基础评级。**完备率 ≥ 80% 默认高，55% ≤ 完备率 < 80% 上限中，完备率 < 55% 上限低**。常规初值（`preliminary`）、合规具名转引（`secondary`）、局部缺口（`partial`）与跨资产背离（`divergent`）**不自动下调置信度**；缺失关键项（缺失 1 项上限中、`≥ 2` 项上限低）或存在 `conflict` / `offline-limited` / `estimated` / `stale` 时按[置信度标准](./references/analysis-framework.md#5-置信度评级标准)取最严格上限。无图降级仍评低。正文应立足现有数据深入分析，不反复渲染未获取数据的影响；全部缺失明细统一沉淀在文末附录。
6. **结论边界**：输出宏观周期定位、政策路径判断、跨资产交叉验证、大类资产方向倾向（`偏多` / `中性偏多` / `中性` / `中性偏空` / `偏空`）及证伪条件与风险，不给出具体交易点位。

## 🔄 六步工作流

STEP 2 及后续补采、复算沿用数据采集委派。宿主担任主笔，负责分析、写稿、研究自检、技术验收和交付。

修订已有报告时先按[恢复规则](./references/report-workflow.md#恢复已有报告)核对原始问题、窗口和截止时间。不要在浏览器执行未知来源的 HTML。

```text
STEP 1 先问后做（范围/窗口/主题）
  → STEP 2 混合取数、复算与定量预处理（委派本机 gpt-6.3-astra xhigh via codex_collect.py，产出经核验台账与预处理摘要）
  → STEP 3 深度分析与命题提炼（analysis-framework.md：核心矛盾 + 四层论证 + 反数据堆砌）
  → STEP 4 生成三段式单文件 HTML 研报（html-report-contract.md + frontend-design + design-taste-frontend + kubai-icons）
  → STEP 5 主笔研究自检、修订与任务信息写入
  → STEP 6 技术验收与单文件交付
```

### 🔎 STEP 1: 先问后做 —— 对齐范围、时间窗口与重点主题

在启动大规模数据检索前，先向用户确认以下 3 项关键参数：

1. **覆盖范围**：全球全景（默认覆盖全部六大板块），还是指定经济体（如美国 + 中国、仅日本等）或特定专题？
2. **观察时间窗口**：最新一期快评、近 1 个月、近 1 个季度，还是自定义起止日期？按窗口确定信息截止时点和时区，历史复盘以当时可得版本为准。
3. **重点主题与自有材料**：是否有特别关注的议题（如流动性、再通胀、关税、套息交易）或需要优先采用的本地数据/文件？

- 若用户在首轮指令中**已明确全部 3 项**，只需简短复述确认后直接进入 STEP 2，避免冗余追问。
- 若缺少任一项关键参数，使用简洁直接的提问一次补齐，获得确认后再开始取数。

### 📥 STEP 2: 通用混合取数、复算与定量预处理（委派 `gpt-6.3-astra xhigh`）

宿主完成 STEP 1 范围确认与冻结后，**整个 STEP 2（混合取数、官方/派生脚本执行、Chrome/Playwright 浏览器回退、10 列台账构建与面向 STEP 3 的定量预处理摘要）默认委派给本机 `gpt-6.3-astra (xhigh)` 执行**，操作规程详见 [references/codex-data-pipeline.md](./references/codex-data-pipeline.md)（若当前宿主本身已是 Codex 下的 `gpt-6.3-astra xhigh`，按该手册防递归约定直接本地执行并过检）。

开始取数前，必须读取以下参考文档：

- [references/codex-data-pipeline.md](./references/codex-data-pipeline.md)
- [快照归档和复测](./references/snapshots.md)。个人研究按冻结前已有快照做回读，不回填后见数据。prepare 支持 `--snapshot-dir`，默认使用本机个人目录。CLI 的实际路径及版本保存在本地验收摘要。交接目录仅供宿主写入。
- [原件保存、时间判定和短回执](./references/evidence-protocol.md)
- [references/metric.md](./references/metric.md)
- 本人研究先读[认证来源优先级和 ID 映射](./references/vendor-research.md)。
- [references/data-sources-guide.md](./references/data-sources-guide.md)
- 涉及中国时读[中国研究流程](./references/cn-research.md)，包括全球报告和引用中国数据的专题。
- 涉及欧元区、英国或欧洲专题时读[欧洲研究流程](./references/eu-research.md)，包括全球报告。
- 所有报告先读[全球先行与跨资产流程](./references/global-research.md)。本人私用冻结 `purpose=personal-education`，数据许可不向其他用户或用途延伸。
- 日本、日债、日元、日经 225 或全球流动性分量按[日本研究流程](./references/jp-research.md)执行。所有报告含日本相关跨资产。
- 涉及欧美政策、资金压力、波动率时，先读 [references/policy-data.md](./references/policy-data.md) 决定是否冻结专题补充。

执行要求：

先按[执行权限与 CLI 探测](./references/codex-data-pipeline.md#1-执行权限与-cli-探测)运行 `codex_collect.py detect`，读回采集 Python、缺失依赖及宿主沙箱状态。Antigravity Desktop 先核实本轮委派命令能访问 Codex 和暂存目录，按需单次审核。直连、认证初采与文件下载在 Codex 工作区沙箱内执行。仅 US-FEDWATCH 和 XA-IRON 在受限环境下按[认证单项复核](./references/vendor-research.md#受限环境下的单项复核)分开申请审核。macOS 隔离 Chrome 首次启动前单独申请该浏览器命令的沙箱外审核。审核拒绝或仍受限时保留证据、记录原因并按来源回退，不重复启动。

1. 宿主先执行 `python3 "<skill_dir>/scripts/validate_report.py" --catalog`，按已确认范围和 [HTML 契约](./references/html-report-contract.md) 确定 `report-scope`、必需核验项和关键项。本人日本区域及全球报告在首次冻结前将[十项日本研究补充](./references/jp-research.md#十项研究补充)加入 `supplements`，专题按需选取，保持日本 30 项分母。所有模式均保留全部 XA 编号，覆盖利率、利差、汇率、股票、商品、波动率与信用风险。按[取数前冻结任务](./references/report-workflow.md#取数前冻结任务)执行 `report_record.py freeze`，保留原问题、范围、任务编号和冻结摘要。按[委托规程](./references/codex-data-pipeline.md#2-初次采集与自宿主)运行 `codex_collect.py prepare` 和 `run --manifest`，传入窗口、专题和获准材料。自宿主也须先 prepare，再本地执行及校验，避免递归。委派使用 Approve for me，允许子代理、实时搜索、隔离浏览器及外部材料读取。受托进程先做认证状态预检。首次采集、补采按[原件协议](./references/evidence-protocol.md)在独立目录保存、回读并用 seal 封存完整候选，CLI 最终只回传短回执。宿主等待退出码 0 后运行 `codex_collect.py validate --work-dir "$tmp" --replay`，核对回执、台账、browser-checks.json、原件与行号，全部通过后接收台账和预处理摘要。已验收台账原地改动必须拒绝，修订走 supplement。
   - 本人 `personal-education` 先运行 [vendor_sources.py](./scripts/vendor_sources.py) `--manifest`，按 [ID 映射](./references/futu-calendar.tsv) 及 routes 选取首选、补充和回退。优先富途指定宏观项及 FedWatch，原渠道补字段或回退。股指和 VIX 由 xa_sources.py 优先查富途，沪深 300 优先同花顺，铁矿石大商所优先、同花顺备选。中国社融与信贷、资金市场、国债和汇率流程不变。以下原渠道规则继续适用于对应原件及缺项。
2. 以下第 2–6 条为 `gpt-6.3-astra (xhigh)` 在 STEP 2 必须严格执行的取数与复算准则：政策类数据遵循[政策规范](./references/policy-data.md)，原表使用 [policy_data.py](./scripts/policy_data.py)。美国研究先读[美国取数流程](./references/us-research.md)，运行 [us_sources.py](./scripts/us_sources.py)，脚本失败转公开网页。按授权采集 [FedWatch](./scripts/fedwatch.py)、ISM 和房贷数据，按需使用 MPT。八项公布前预期尽可能查机构报告和其他公开网页，逐源列示。
   - 中国研究用 [cn_sources.py](./scripts/cn_sources.py) 的 `--catalog` 定位 80 个编号，按截止日选用适用的逆回购固定利率，常规中国当期 77 项。CN-INFRAEX、CN-TREASURY 只在 topic.metrics 点名时采集。核查官方原文和七项公布前调查。海关直连失败优先由宿主在普通 Chrome 按官方年份导航取得两期第 2 表美元 XLS，按[原件回读](./references/snapshots.md#海关分区出口)复算，缺口再查具名公开转引。用 [cn_markets.py](./scripts/cn_markets.py) 采集中间价（外汇局优先）、中国货币网、中债和标普全球公开稿。香港定盘只取港交所或台湾期交所具名转发，禁止直连或在浏览器访问 TMA。中国具名事前调查按 A/B/C 分级，A、B 级保留，只有 A 级计算预期差。按[中国研究流程](./references/cn-research.md)逐项回退，用 [cn_calculate.py](./scripts/cn_calculate.py) 复算同比、融资、逆回购和利差，用 [cn_housing.py](./scripts/cn_housing.py) 生成逐城分量及 70 城等权涨幅。降权不改变当期分母。
   - 欧洲研究按冻结清单运行 [eu_sources.py](./scripts/eu_sources.py)，用 [eu_calculate.py](./scripts/eu_calculate.py) 复算四项利差。按[欧洲研究流程](./references/eu-research.md)执行 `browser_tasks` 和 `survey_search`。脚本失败由采集模型操作浏览器查 PMI 原稿、MPC 和 ONS，操作电脑查 ECB SMA 历次结果。意法债必要时按本人许可自动采集 Boursorama，四项预期尽量多源核实。普通研究采用可比的最新可得版本，时点复盘核准历史版本。按研究增量选择正文，降权不减分母。
   - 所有模式运行 [xa_sources.py](./scripts/xa_sources.py) `--manifest` 并加 `--no-browser`，按[浏览器补证](./references/codex-data-pipeline.md#浏览器补证)单独核实动态来源，同日复算利差，按授权读取中证和恒指动态页面，铁矿石按[大商所日行情](./references/global-research.md#铁矿石日行情)前一交易日持仓量选约，取当日同约结算价。隔离浏览器失败时，宿主可用 Computer Use 在普通 Chrome 直接读取 168 原址并[留存相邻两日可见表](./references/snapshots.md#大商所普通浏览器日表)。按实际时间核查，禁止复制浏览器会话。大商所日表无需 API，同花顺仅按本人授权回退。检查 `coverage`、`issues` 与 `browser_tasks`，按[时间补证](./references/global-research.md#时间补证与相对表现)核对可得性和空档。冻结了 GL 编号时运行 [gl_sources.py](./scripts/gl_sources.py) `--manifest`，仅在单独补证时对指定指标加 `--browser`。下载并解读[全球制造业 PMI 官方 PDF](./references/global-research.md#全球制造业-pmi-原稿)，已下载的批准原件优先用 pmi_import.py 回读。逐件复核中美欧关税公告、附件和生效阶段。BDI 仅查公开具名二手，SCFI 取官方综合值。四地流动性仅用同频完整共同期，拆分固定汇率货币变化、汇率贡献与分央行资产变化。
   - 日本区域或日本研究项另外运行 [jp_sources.py](./scripts/jp_sources.py) 读取冻结清单。按[日本研究流程](./references/jp-research.md)逐项回查原件、春斗轮次和三项事前调查。检查 e-Stat、Dashboard 和七项公开文件回退，核对 api.checks、supplement_releases 及原件时间。日本 A、B 级调查逐源列示，仅 A 级可算预期差，机构预测分开。工业生产回查公开工作簿，贸易明细与全国总额分列。使用 [jp_calculate.py](./scripts/jp_calculate.py) 复算两项名义 GDP 结构占比、一般会计财政收支、文件版剔软件投资及 JP-ETF 主值（月末账面净减少）。实际成交额有披露时单列。XA-USDJPY 首选日银东京 17 时买价，缺日用 ECB 同快照交叉复算。按[日本正文取舍](./references/jp-research.md#正文取舍)突出服务通胀、固定工资、进口价格传导与企业投资。本人 personal-education 可按许可自动采集、保存日经 225 历史并在私人报告中计算制图。
3. 严格执行 [references/data-sources-guide.md](./references/data-sources-guide.md) 中的 **12 项特殊口径强制核验清单**，尤其是复合计算指标（如美国净流动性、零售销售控制组、PPI-CPI 剪刀差、M1-M2 剪刀差、主权利差、美日 10Y 同日利差）。
4. 按数据源指南逐条记录十格台账和版本可得时间。美国派生项用 [us_calculate.py](./scripts/us_calculate.py) 计算，校验器按原始分量复核。依据目录标记逐项附[公布前一致预期](./references/data-sources-guide.md#公布前一致预期)，与 FedWatch、OIS 分列，无法核实调查快照时标暂缺，禁止计算或声称超预期。涉及[全球流动性合计](./references/data-sources-guide.md#全球流动性合计的输入)时列全同频同期分量、汇率及覆盖限制。
5. US-OIS 和 XA-MOVE 保留已核验的节点或日期，展示实取范围与缺口，未取得当期值时按[HTML 契约](./references/html-report-contract.md#32-取数前锁定范围)在附录说明剔除原因，不改原任务。其余缺项在台账中登记 `暂缺` 并注明原因。
6. **图表历史序列纪律**：若计划绘制时间序列折线图/柱状图，必须确保序列中**每一个点**均来自已核验来源；若历史序列不足，改用截面对比图或象限散点图，并在审计说明中注明，严禁补齐虚拟曲线。

### 🧠 STEP 3: 深度分析、核心结论提炼与多样式图表规划

全球报告按[正文取舍](./references/global-research.md#正文取舍)处理 `research` 和 `comparisons`。GL-KR10、GL-INDIA、GL-CBASSETS、GL-MONEY、XA-NASDAQ、XA-SILVER 常规降权。GL-BDI、GL-SCFI、XA-IRON 专题优先。明确点题或构成关键反证时展开。保留全部核验项、关键项与完备率规则。

开始分析前，必须完整读取：

- `$tmp/codex-handoff/preprocessing.md`（STEP 2 `gpt-6.3-astra xhigh` 产出的定量预处理摘要与图表候选绑定）
- [references/analysis-framework.md](./references/analysis-framework.md)
- [references/chart-playbook.md](./references/chart-playbook.md)

若分析中需要补采或复算，按[补采与单文件恢复](./references/codex-data-pipeline.md#3-补采复算与单文件恢复)执行 `codex_collect.py supplement`，更正旧行时逐条传 `--update-row`。核对实际变更及仍待补证项，自宿主使用 `--prepare-only`。

严禁照指标清单逐条报流水账，按以下要求形成机构级深度研报骨架：

1. **公开研报融合 + 主线提纲与多空辩论先行**：先研读 STEP 2 移交的 `preprocessing.md`（含定量变化与 `public_research` 公开研报摘要），再针对本期核心争议点**自主联网补充检索截止时点前已公开的近期权威研报**（央行货币政策执行报告专栏/工作论文、BIS/IMF/OECD 报告、大行/券商公开宏观研报、PIIE/Bruegel/CF40 等智库文章）。研报中的[公布前调查与具名转引](./references/data-sources-guide.md#公布前一致预期)按原取数规则处理，新增台账数据走补采。动笔前先确定 **1～2 个核心宏观矛盾**与 **2～3 个市场焦点辩题（主流共识 vs 本报告预期差 vs 证伪信号）**，据此起草**券商首席“核心结论”体摘要**（1 句加粗总判断 + 3～5 条结构化核心结论，无数据脚注 + 末尾 1 行置信度提示，评「高」时不提轻微缺项）。
2. **正文数据极简、论理优先 & 零正文脚注**：`metric.md` 全量台账归入文末核验附录，**正文严禁平铺指标或充当表格复读机**；每段（180～320 字）原则上仅留 **1～3 个关键锚点数字**，≥75% 篇幅用于“原因（结构/基数/修订）→ 部门博弈与传导机制 → 政策反应函数 → 资产定价与预期差”。**摘要、正文与图注严禁出现 `[编号]` / `#audit-*` 数据脚注**；正文默认不讨论未获取数据，立足现有数据把逻辑讲透。
3. **四层论证 + 五大深化视角（正文更详尽丰富）**：每大章（`<h2>`）围绕一个核心辩题拆为 **2～3 个递进二级小节（`<h3>`）**，辅以少量核心论点提炼框（`<blockquote>`），以连贯中文论证段落展开“**立论 → 结构/修订/剪刀差拆解 → 机制与政策反应函数 → 定价校验与反面证伪**”，并自然融入公开研报的框架交锋（Steelman + Critique）与五大深化视角：**历史纵深与周期坐标、四部门资产负债表与传导摩擦、市场共识 vs 预期差、基准/上行/下行三情景闭环推演、章节层次丰满化**。篇幅参考：单专题约 **4,000～6,500 字**，全球全景约 **6,000～10,000 字**。
4. **规划多样式嵌入式图表**：严格对照 [references/chart-playbook.md](./references/chart-playbook.md) 规划单专题 **3～5 张**、全球全景 **5～8 张**嵌入正文的图表。报告 ≥3 张图时**至少混搭 3 种不同图表构型**，相邻两图不得重复同一种单一基础构型；优先选用双轴组合、堆叠/瀑布拆解、剪刀差/走廊带、四象限散点、修订哑铃、横向排序+基准线、热力矩阵、雷达/桑基、单图多 `grid` 复合面板及小型多图（Small Multiples）。每张图明确**观点式图题 + 自然语言口径/统计期/来源机构副标题（无编号角标） + 1～2 句读图要点 + 相邻正文呼应**。
5. **跨资产校验、大类资产逻辑与置信度评级**：使用标准周期象限与边际动能标签、跨资产验证结论（`一致` / `部分背离` / `明显背离`）、5 档大类资产方向倾向（每行必填核心宏观驱动 + 可观测证伪条件），并按新阈值评定全局置信度（`高` / `中` / `低`）。

### 📝 STEP 4: 生成三段式单文件 HTML 研报

生成报告前，必须先读取：

- [references/html-report-contract.md](./references/html-report-contract.md)
- [references/chart-playbook.md](./references/chart-playbook.md)
- 当前环境中已安装的 `frontend-design`、`design-taste-frontend` 与 `kubai-icons`（含 `styles/line/SKILL.md`）的 `SKILL.md`

严禁硬套旧式 BI 看板卡片墙或固定样式，按以下 4 步动态定制生成：

1. **两阶段视觉规划（`frontend-design` + `design-taste-frontend`）**：
   - 屏幕默认采用浅色高可读投研刊物基调（用户明确指定暗色或其它风格时遵从用户），`@media print` 始终强制白底深字。
   - **Pass 1**：按本期报告主题制定 4–6 个命名 Hex 色板（画布、表面、主/次墨色、1 个主题强调色、克制语义色）、1–2 组字体层级（正文舒适行宽约 `680–780px`、数值启用 `tabular-nums`）、刊物级留白与粘性目录导航，以及**唯一一个视觉记忆点**；确保 ECharts 图表色盘与报告色板统一。
   - **Pass 2**：对照反 AI 模板味清单自审并修订（剔除暖米色 `#F4F1EA` 配陶土色 `#D97757`、统一圆角阴影 SaaS 卡片套娃、全大写英文眉标、中点串联元数据、非顺序 `01/02` 编号徽章、散装悬浮/逐块淡入动画及 Emoji 图标）。
   - 严禁首屏堆 KPI 卡片墙、严禁用 Tab 割裂正文阅读流、严禁在正文塞入六维全量明细大表；正文表格仅限于跨资产校验简表、大类资产逻辑与证伪矩阵、前瞻观察日历等精炼对照表。
2. **Kubai 图标导出与内联（`kubai-icons`）**：
   - 默认选用 `kubai-line` 线性风格（24 网格、`--variant outline` 或克制使用 `--variant line-duo`、`--stroke` 在 `1.5–2.25` 匹配字重、`--color currentColor`）。
   - 先查 `kubai-icons/styles/line/CATALOG.md`，克制选取 **6–12 个**高语义图标（用于目录导航、章节/附录标识、图注/出处提示、警示与筛选/导出按钮），通过 `export.mjs` 导出至临时目录后静态内联进单文件 HTML。
   - 每个内联 `<svg>` 必须添加 `data-icon-source="kubai"`；同一图标多次复用且含 `<clipPath>` / `<mask>` 时做好 `<symbol>`+`<use>` 或 ID 后缀去重；严禁手写 SVG 冒充 Kubai 图标，也严禁用 Emoji 替代图标。少量交互控件可按需内联轻悬停动效，且必须在 `prefers-reduced-motion` 与 `@media print` 回退静态。
3. **按三段式契约手写单文件 HTML**：
   - 严格落实 [references/html-report-contract.md](./references/html-report-contract.md) 的全部强约束契约：HTML5 基础、零占位符/零 `TBD`/`TODO`，以及全部 3 个顶层 `data-section`：
     - `abstract`（核心结论式摘要：1 句加粗总判断 + 3～5 条结构化 `<li>` 核心结论，无数据脚注 + 末尾 1 行置信度提示，评「高」时不提轻微缺项）
     - `report-body`（深度研报正文：`<h2>` + 2～3 个 `<h3>` 递进层次 + 饱满 `<p>` 论证段落 + 少量 `<blockquote>` 论点提炼框 + **全部多样式/复合 ECharts 图表直接嵌入其内部**，复杂复合/多 `grid` 图高度推荐 `340–460px`，支持 `"group"` 联动小型多图；**正文与图注严禁出现 `[编号]` / `#audit-*` 数据脚注**）
     - `audit-trail`（文末指标数据与出处核验 + 参考研报附录：**默认展开**，优先直接嵌入经 `codex_collect.py` 确定性渲染并通过核验的 `$tmp/codex-handoff/audit-rows.html`、`audit-disclosures.html` 与 `research-refs.html`（按[文献格式](./references/html-report-contract.md#33-台账与交互控件)逐条补入 STEP 3 参考资料，填写可见标题、公开链接与发布时间，添加首篇时移除空清单提示），避免手工转录台账出错；每行 `<tr id="audit-US-01" data-audit-row data-status="verified" data-economy="美国" data-metric="US-CPI" data-unit="%" data-released="…">` 含完整 10 字段、可核验出处与检索时间戳，支持经济体/状态/关键词三重筛选与计数对账）
   - 按[判断与证据绑定](./references/html-report-contract.md#判断与证据绑定)为摘要结论、正文每个 `h2` 和额外核心判断写不可见的 `data-evidence` 属性（**不写可见正文角标**）。
   - 有可比数据时加载 ECharts 5 CDN。按契约原样内联 [assets/report.js](./assets/report.js)，始终包含范围 JSON `report-scope` 和合法 `<script id="report-chart-data" type="application/json">`（每个数据点绑定行编号、统计期、数值与单位，按需用 [policy_charts.py](./scripts/policy_charts.py) 从台账生成带预测期限、事件窗口或档位的配置，每张图含 `fallbackSummary` 及独立 HTML 降级容器；含 `group` 时自动 `echarts.connect`）、附录派生行分量点击跳转与对应审计行高亮、`beforeprint` 自动取消筛选打印全量核验表并重绘图表、`@media print` 白底深字打印样式、缺失披露 `[data-missing-disclosure]` 与免责声明 `[data-disclaimer]`。
4. **文件命名、落盘与清理**：
   - 报告默认命名为 `{范围}-宏观经济分析报告-{YYYY-MM-DD}.html`（例如：`全球-宏观经济分析报告-2026-12-29.html`、`美国-宏观经济分析报告-2026-12-29.html`、`中美-宏观经济分析报告-2026-12-29.html`）。
   - 在用户指定目录或当前工作目录交付。沿用 STEP 2 在工作区外建立的独占暂存目录，工作稿、图标和视觉验收产物限于该目录。等待人工回导或需要继续修订时保留工作成果。交付读回成功后仅清理自己创建的暂存目录，禁止删除工作目录中的 `.taste-skill/` 或旧报告。

### STEP 5 主笔研究自检

1. 对工作稿运行 `validate_report.py`，修正失败项。主笔按[证据自检](./references/data-sources-guide.md#证据自检)回查所有关键项和决定性依据，沿派生链复算，再按[论证自检](./references/analysis-framework.md#论证自检)核对原问题、结论、反证、情景与评级。
2. 发现错误或证据不足时，按 STEP 3 补采、复算，检查台账变动并同步修订各处引用和图文。无法核实的判断应收窄或撤回，保留原分母、缺口及影响。若多种解释都合理，说明各自成立条件和可区分它们的后续观测。
3. 自检完成后按[写入任务信息](./references/report-workflow.md#写入任务信息)执行 `report_record.py attach`，将生成的候选文件交给 STEP 6。静态校验不能替代主笔核查原始证据和推理。

### STEP 6 技术验收与交付

验收前保存候选文件的完整 SHA-256。所有检查针对同一份候选文件，路径加引号并使用绝对路径。任何修改都要回到工作稿，重新自检受影响内容、写入任务信息并验收。

1. **轨道一：强约束静态审计、结构与深度校验（必做）**

   ```bash
   file_sha=$(shasum -a 256 "$candidate" | awk '{print $1}')
   python3 "$skill_dir/scripts/validate_report.py" "$candidate"
   ```

   校验脚本位于 [scripts/validate_report.py](./scripts/validate_report.py)。
   - 若返回退出码非 `0`，根据 `[FAIL]` 项逐条修复 HTML 报告（如三段式区块缺失、图表未嵌入 `report-body`、缺失 URL/时间戳、JSON 语法错误、残留占位符、缺少缺失说明），复检变更。若连续两次同因失败且无新证据，停止重试并列出阻塞项，不将失败稿当作合格成品交付。无可比数据走下方无图流程。
   - **优先消除全部质量 `[WARN]`**：重点检查并补强 `AbstractConclusions`（摘要是否具备 ≥3 条结构化核心结论）、`AnalyticalDepth`（正文是否达到 ≥10 个 `<p>`、≥2 个 `<h3>` 且 ≥2,500 字符）、`ProseDataDensity`（正文数字密度是否克制、避免短句报数堆砌）、`ChartDiversity`（≥3 张图是否 ≥3 种不同构型且相邻不雷同）、`PublicResearchRefs`（附录 `[data-research-refs]` 是否列出合规公开研报）、`InlineIcons` 与 `PrintStyles`；同时确保 `NoBodyFootnotes` 与 `BrokenAuditLinks` 为 `0 FAIL`。仅在确认属于合理极简场景或环境缺失降级时保留 `[WARN]`，并在交付说明中写明原因。

2. **轨道二：浏览器交互与多视口验收（具备环境时执行）**

   当环境具备 Node 22+、Chrome/Chromium/Edge 且已安装 `design-taste-frontend` 时，运行以下命令。macOS 上分别为两条浏览器命令申请本次沙箱外审核。核验程序在启动前检查进程隔离状态，若提示仍受限，停止本轮本地浏览器启动，包括外部 `look.mjs`，另用可用工具验收或披露未测项。

   ```bash
   node "$skill_dir/scripts/verify_report.mjs" "$candidate" "<design-taste-frontend-dir>"
   (cd "$tmp" && node "<design-taste-frontend-dir>/scripts/look.mjs" "$candidate" --kind site)
   ```

   [verify_report.mjs](./scripts/verify_report.mjs) 使用 design-taste-frontend 自带的 `scripts/lib/browser.mjs` 在隔离 Chrome 中打开本次生成的可信 HTML，实际操作经济体、状态、搜索、重置、隐藏行引用跳转、打印全量与筛选恢复，检查移动端断网降级和桌面端在线渲染。退出码 1 表示失败，修复后复检；2 表示 CDN 不可用，只能确认离线结果，交付时说明。缺浏览器模块时用可用浏览器手动执行上述操作，否则分别披露未测项目。不得用截图结果替代交互结果。

   使用图片读取工具检查 `.taste-skill/look/` 下生成的桌面与移动端截图，重点核查：刊物长文阅读宽度与舒适度、章节层级、嵌入式图表比例与溢出/裁切、正文纯净度与核验附录表格可读性、Kubai 图标对齐与留白。发现明显问题则修复报告并复检。

3. **核对并独占写入**。按[交付规则](./references/report-workflow.md#技术验收与交付)执行 `report_record.py deliver`，传入验收前记录的完整文件摘要。使用实际返回的路径，不覆盖旧报告。

4. **对话交付摘要**
   - 提供 HTML 报告的可点击文件链接，提示可直接在浏览器打开顺畅通读、在文末附录筛选查阅全量核验出处与参考公开研报，或打印导出 PDF（打印时自动白底深字并呈现全量核验附录）。
   - 附 3～5 条精炼核心结论与主要矛盾摘要、全局置信度评级、主笔自检结果，以及重要数据缺失或市场背离提示。无图降级按下方规则说明可核实事实与限制。
   - 简要说明本次采用的视觉方向与核心色板、Kubai 图标启用情况（或降级原因）、STEP 2 数据采集与定量预处理执行模型及通道（如 `gpt-6.3-astra (xhigh) via codex-cli`、`chatgpt-desktop` 人工交接或经用户明示授权的降级，不向 HTML 写入本机路径或会话 ID），以及静态、交互、视觉三项验收结果（或各自未运行原因）。

## ⚠️ 错误处理与降级规则

- **Codex CLI 不可用或 STEP 2 执行失败**。按[委托规程](./references/codex-data-pipeline.md#4-退出码-3-与-chatgpt-desktop-人工交接-sop)处理。退出码 `3` 时暂停，提供本轮返回的 `desktop_prompt`（全量或增量），在人工回导前保留暂存目录。未经明示授权严禁静默回退由宿主模型直采。

- **前端/图标外部 Skill 或运行环境缺失**：
  - 缺 `kubai-icons` 或 Node 18+：降级为纯排版/语义文字，禁止手搓伪造 SVG 或用 Emoji 充数，并在交付说明中显式披露。
  - 缺 `design-taste-frontend`、Node 22+ 或无头浏览器：按能力跳过无法运行的交互和视觉检查 并在交付说明中如实写明“浏览器视觉自检未运行”及原因，不得伪称已通过。
  - 缺 `frontend-design` / `design-taste-frontend` skill 文件：仍按 [references/html-report-contract.md](./references/html-report-contract.md) 内嵌的设计与反套路规范执行。

- **无联网能力或官方站不可达**：仅用能证明来源准入和原版时间的材料；若仍无法取数，如实说明受限范围，相关指标标 `暂缺`，置信度下调至 `低`，不得回退到模型记忆编造“最新数据”。
- **初值、修订与冲突**：仅采用信息截止时点前已公开的可比版本，在台账记录初值和修订发布时间及差额。冲突无法消解时标暂缺，说明影响并降级。
- **二手源兜底**：仅在专项约定允许时，用符合本次用途和授权范围的具名公开转引交叉核验，但须在“发布机构”注明原始统计机构、在“原始来源”附实际检索链接并注明为转引/二手来源。
- **历史数据不足以绘制折线图**：禁止伪造插值曲线；切换为当前期跨经济体横向对比柱状图或增长×通胀象限散点图，并在副标题注明数据截面期。
- **无可比较的数值**。按 [HTML 契约的无图降级](./references/html-report-contract.md#34-图表与逐点核对)交付低置信度报告，注明范围、截止时点、缺失原因和待核清单。至少为一条已核实事实标注 `data-core-claim` 和 `data-evidence`（不写正文数据脚注）。免除图数、篇幅、强制定性、预测与结论条数要求，说明相应警告。若无任何可核实事实，说明阻塞与所缺材料，禁止硬凑判断。
- **校验连续失败**：排查具体行号、字段或交互问题，仅修复报告本身，不修改校验脚本绕过检查。遵循 STEP 6 的技术重试上限。
