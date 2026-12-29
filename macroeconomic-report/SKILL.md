---
name: macroeconomic-report
description: 生成或续审全球、美国、中国、欧元区、英国、日本、全球先行和跨资产宏观深度研报。STEP 2 数据采集、复算与定量预处理默认委派给本机 gpt-6.3-astra (xhigh)（经 Codex CLI 或 ChatGPT Desktop 人工交接），支持中美数据采集、公布前调查和历史复算，研究中国信用、70 城房价、资金市场、政策利率路径、通胀、国债、套息交易和关税。按用途区分公开与个人研究授权来源，核验数据版本，由宿主完成深度分析、单文件 HTML 成稿与同模型独立 Agent 复核（必要时仲裁），支持待审稿恢复。
---

# 🌐 宏观经济分析 Skill (`macroeconomic-report`)

本 Skill 用于以 [references/metric.md](./references/metric.md) 为完整数据底座、以 [references/analysis-framework.md](./references/analysis-framework.md) 为深度论证引擎、以 [references/chart-playbook.md](./references/chart-playbook.md) 为多样式可视化图谱，按用户确认的范围与主题产出**买方/券商级深度宏观研报**，并协同 `frontend-design`、`design-taste-frontend` 与 `kubai-icons` 动态定制交付**三段式独立单文件 HTML 研报**：**核心结论式摘要 → 命题驱动的深度研报正文（含多样式/复合 ECharts 内嵌图表与引用角标）→ 文末指标数据与出处核验附录**（默认浅色投研刊物基调 + Kubai 线性内联图标 + 打印 PDF 支持）。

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

1. **区分公开来源与个人研究授权**。按[来源指南](./references/data-sources-guide.md)使用免费免登录原件或指定的同口径转引。当前用户已明确个人非商业学习用途和部分数据授权，包括 TMA 香港离岸人民币定盘的自动采集。按[中国](./references/cn-research.md)和[美国](./references/us-research.md)取数约定冻结用途，限本人私人研究、采集和报告使用。其他用户、用途变更和对外发布不能继承这些授权。不给出密钥、会话或私有链接，不使用付费、登录、注册、试用、私有终端或绕过访问限制的方式。分别记录报价、可得、检索时间。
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
5. **置信度联动下调**：当关键指标缺失、存在初值、数据源冲突或宏观基本面与跨资产定价明显背离时，必须显式下调对应经济体及全局置信度（`高` / `中` / `低`），并在报告审计汇总栏说明原因。
6. **结论边界**：输出宏观周期定位、政策路径判断、跨资产交叉验证、大类资产方向倾向（`偏多` / `中性偏多` / `中性` / `中性偏空` / `偏空`）及证伪条件与风险，不给出具体交易点位。

## 🔄 六步工作流

主笔 A 负责写稿。每份正式报告必须获得同模型独立 Agent B 对本版的明确批准，主笔自检不能替代。重要解释分歧交由第三个同模型独立 Agent C 仲裁。只有 C 完成核查仍无法判定主次时，才请用户决定。需要审阅、仲裁或人工决定但未完成时，只能交付**待审稿**。研究置信度与稿件状态分别记录。

用户要求继续审阅已有报告时，先读[恢复与版本规则](./references/research-review.md#恢复已有文件)，沿用原始问题、窗口和截止时间，从未完成事项继续。不要直接在浏览器执行未知来源的 HTML。

```text
STEP 1 先问后做（范围/窗口/主题）
  → STEP 2 混合取数、复算与定量预处理（委派本机 gpt-6.3-astra xhigh via codex_collect.py，产出经核验台账与预处理摘要）
  → STEP 3 深度分析与命题提炼（analysis-framework.md：核心矛盾 + 四层论证 + 反数据堆砌）
  → STEP 4 生成三段式单文件 HTML 研报（html-report-contract.md + frontend-design + design-taste-frontend + kubai-icons）
  → STEP 5 初次静态检查、独立研究审阅、修订与复审（必要时仲裁和用户裁决）
  → STEP 6 本版技术验收与单文件交付（待审稿或正式版）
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
- [references/metric.md](./references/metric.md)
- [references/data-sources-guide.md](./references/data-sources-guide.md)
- 涉及中国时读[中国研究流程](./references/cn-research.md)，包括全球报告和引用中国数据的专题。
- 涉及欧美政策、资金压力、波动率时，先读 [references/policy-data.md](./references/policy-data.md) 决定是否冻结专题补充。

执行要求：

1. 宿主先执行 `python3 "<skill_dir>/scripts/validate_report.py" --catalog`，按已确认范围和 [HTML 契约](./references/html-report-contract.md) 冻结 `report-scope`、必需核验项和关键项。所有模式均检索全部 XA 编号，覆盖利率、利差、汇率、股票、商品、波动率与信用风险。取数前按照[审阅规范](./references/research-review.md#取数前冻结任务)执行 `review_record.py freeze`，在原任务保留范围、任务编号和摘要值。随后调用 `python3 "<skill_dir>/scripts/codex_collect.py" run --task "$task" --question "$question" --scope "$scope" --lock "$lock" --work-dir "$tmp"` 启动本机 `gpt-6.3-astra (xhigh)` 采集与定量预处理，并在通过本地 `validate_report.py` 规则复验后接收 `$tmp/codex-handoff/{audit-rows.html, audit-disclosures.html, preprocessing.md}`。若返回退出码 `3`，按[委托规程](./references/codex-data-pipeline.md#4-退出码-3-与-chatgpt-desktop-人工交接-sop)暂停并走 ChatGPT Desktop 人工交接或征求用户显式降级授权，严禁静默回退。
2. 以下第 2–6 条为 `gpt-6.3-astra (xhigh)` 在 STEP 2 必须严格执行的取数与复算准则：政策类数据遵循[政策规范](./references/policy-data.md)，使用 [policy_data.py](./scripts/policy_data.py)。美国研究先读[美国取数流程](./references/us-research.md)，运行 [us_sources.py](./scripts/us_sources.py)，脚本失败转公开网页。按授权采集 [FedWatch](./scripts/fedwatch.py)、ISM 和房贷数据，按需使用 MPT。八项公布前预期尽可能查机构报告和其他公开网页，逐源列示。
   - 中国研究用 [cn_sources.py](./scripts/cn_sources.py) 的 `--catalog` 定位 80 个编号，按截止日选用适用的逆回购固定利率，常规中国当期 79 项。核查官方原文和七项公布前调查。海关直连失败先查原始 XLS，再查具名公开转引。用 [cn_markets.py](./scripts/cn_markets.py) 采集中间价（外汇局优先）、中国货币网、中债和标普全球公开稿。用 [cn_tma.py](./scripts/cn_tma.py) 优先采集 TMA 香港定盘，直连失败按[离岸人民币流程](./references/cn-research.md#离岸人民币)用浏览器核验官网，允许在本人授权范围内代为确认该公开行情页使用条款。按[中国研究流程](./references/cn-research.md)逐项回退，用 [cn_calculate.py](./scripts/cn_calculate.py) 复算同比、融资、逆回购和利差，用 [cn_housing.py](./scripts/cn_housing.py) 生成逐城分量及 70 城等权涨幅。降权不改变当期分母。
3. 严格执行 [references/data-sources-guide.md](./references/data-sources-guide.md) 中的 **12 项特殊口径强制核验清单**，尤其是复合计算指标（如美国净流动性、零售销售控制组、PPI-CPI 剪刀差、M1-M2 剪刀差、主权利差、美日 10Y 同日利差）。
4. 按数据源指南逐条记录十格台账和版本可得时间。美国派生项用 [us_calculate.py](./scripts/us_calculate.py) 计算，校验器按原始分量复核。依据目录标记逐项附[公布前一致预期](./references/data-sources-guide.md#公布前一致预期)，与 FedWatch、OIS 分列，无法核实调查快照时标暂缺，禁止计算或声称超预期。涉及[全球流动性合计](./references/data-sources-guide.md#全球流动性合计的输入)时列全同频同期分量、汇率及覆盖限制。
5. US-OIS 和 XA-MOVE 保留已核验的节点或日期，展示实取范围与缺口，未取得当期值时按[HTML 契约](./references/html-report-contract.md#32-取数前锁定范围)在附录说明剔除原因，不改原任务。其余缺项在台账中登记 `暂缺` 并注明原因。
6. **图表历史序列纪律**：若计划绘制时间序列折线图/柱状图，必须确保序列中**每一个点**均来自已核验来源；若历史序列不足，改用截面对比图或象限散点图，并在审计说明中注明，严禁补齐虚拟曲线。

### 🧠 STEP 3: 深度分析、核心结论提炼与多样式图表规划

开始分析前，必须完整读取：

- `$tmp/codex-handoff/preprocessing.md`（STEP 2 `gpt-6.3-astra xhigh` 产出的定量预处理摘要与图表候选绑定）
- [references/analysis-framework.md](./references/analysis-framework.md)
- [references/chart-playbook.md](./references/chart-playbook.md)

若分析过程中发现缺证或需要补充采集、复算，调用 `python3 "<skill_dir>/scripts/codex_collect.py" supplement --work-dir "$tmp" --instructions "..."` 交回 `gpt-6.3-astra (xhigh)` 更新台账与预处理摘要。

严禁照指标清单逐条报流水账，按以下要求形成机构级深度研报骨架：

1. **核心命题先行 + 核心结论式摘要**：从全部已核验数据中提炼当期 **1～2 个最核心的宏观矛盾或预期差**；据此起草**券商首席“核心结论”体摘要**（1 句加粗总判断 + 3～5 条结构化核心结论，每条含加粗论断与 2～3 句精炼逻辑及 `[编号]` 角标 + 末尾 1 行置信度与缺失提示）。
2. **二八取舍与“零裸数据”铁律**：`metric.md` 全量台账归入文末核验附录，**正文严禁平铺全部指标**；正文只挑选真正驱动论证的关键数据作为论据（带 `[编号]` 角标），每引用一组数据必须同步解读“原因（结构/基数/修订）→ 改变了什么判断 → 传导去向”，杜绝裸报数字。
3. **四层论证 + 五大深化视角（正文更详尽丰富）**：每大章（`<h2>`）拆为 **2～3 个递进二级小节（`<h3>`）**，辅以少量核心论点提炼框（`<blockquote>`），以连贯中文论证段落展开“**立论 → 结构/修订/剪刀差拆解 → 机制与政策反应函数 → 定价校验与反面证伪**”，并主动融入五大深化视角：**历史纵深与周期坐标、四部门资产负债表与传导摩擦、市场共识 vs 预期差、基准/上行/下行三情景闭环推演、章节层次丰满化**。篇幅参考：单专题约 **4,000～6,500 字**，全球全景约 **6,000～10,000 字**。
4. **规划多样式嵌入式图表**：严格对照 [references/chart-playbook.md](./references/chart-playbook.md) 规划单专题 **3～5 张**、全球全景 **5～8 张**嵌入正文的图表。报告 ≥3 张图时**至少混搭 3 种不同图表构型**，相邻两图不得重复同一种单一基础构型；优先选用双轴组合、堆叠/瀑布拆解、剪刀差/走廊带、四象限散点、修订哑铃、横向排序+基准线、热力矩阵、雷达/桑基、单图多 `grid` 复合面板及小型多图（Small Multiples）。每张图明确**观点式图题 + 口径/统计期/来源编号副标题 + 1～2 句读图要点 + 相邻正文呼应**。
5. **跨资产校验、大类资产逻辑与置信度评级**：使用标准周期象限与边际动能标签、跨资产验证结论（`一致` / `部分背离` / `明显背离`）、5 档大类资产方向倾向（每行必填核心宏观驱动 + 可观测证伪条件），并按阈值评定全局置信度（`高` / `中` / `低`）。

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
     - `abstract`（核心结论式摘要：1 句加粗总判断 + 3～5 条结构化 `<li>` 核心结论 + 末尾 1 行置信度与缺失提示）
     - `report-body`（深度研报正文：`<h2>` + 2～3 个 `<h3>` 递进层次 + 饱满 `<p>` 论证段落 + 少量 `<blockquote>` 论点提炼框 + **全部多样式/复合 ECharts 图表直接嵌入其内部**，复杂复合/多 `grid` 图高度推荐 `340–460px`，支持 `"group"` 联动小型多图 + 可点击引用角标 `<a href="#audit-US-01">[US-01]</a>`）
     - `audit-trail`（文末指标数据与出处核验附录：**默认展开**，优先直接嵌入经 `codex_collect.py` 确定性渲染并通过核验的 `$tmp/codex-handoff/audit-rows.html` 与 `audit-disclosures.html`，避免手工转录台账出错；每行 `<tr id="audit-US-01" data-audit-row data-status="verified" data-economy="美国" data-metric="US-CPI" data-unit="%" data-released="…">` 含完整 10 字段、可核验出处与检索时间戳，支持经济体/状态/关键词三重筛选与计数对账）
   - 有可比数据时加载 ECharts 5 CDN。按契约原样内联 [assets/report.js](./assets/report.js)，始终包含范围 JSON `report-scope` 和合法 `<script id="report-chart-data" type="application/json">`（每个数据点绑定行编号、统计期、数值与单位，按需用 [policy_charts.py](./scripts/policy_charts.py) 从台账生成带预测期限、事件窗口或档位的配置，每张图含 `fallbackSummary` 及独立 HTML 降级容器；含 `group` 时自动 `echarts.connect`）、正文角标点击跳转与对应审计行高亮、`beforeprint` 自动取消筛选打印全量核验表并重绘图表、`@media print` 白底深字打印样式、缺失披露 `[data-missing-disclosure]` 与免责声明 `[data-disclaimer]`。
4. **文件命名、落盘与清理**：
   - 报告默认命名为 `{范围}-宏观经济分析报告-{YYYY-MM-DD}.html`（例如：`全球-宏观经济分析报告-2026-12-29.html`、`美国-宏观经济分析报告-2026-12-29.html`、`中美-宏观经济分析报告-2026-12-29.html`）。
   - 在用户指定目录或当前工作目录交付。用 `tempfile.TemporaryDirectory()` 在工作区外建立本次独占的暂存目录，工作稿、图标和视觉验收产物限于该目录。须暂停等待裁决、审阅中断或环境不支持时，先按 STEP 6 保存可恢复的待审稿，确认能读回后再清理。仅清理自己创建的暂存目录，禁止删除工作目录中的 `.taste-skill/` 或旧报告。

### STEP 5 独立研究审阅

先完整读取 [research-review.md](./references/research-review.md)。以下各步对应其中的操作命令与回执格式。

1. 对原始工作稿运行 `validate_report.py`，修正失败项，用 `review_record.py start` 核对原任务并创建待审稿。草稿目标通过后才发起审阅。
2. 使用宿主的独立任务工具，明确委派**与主笔 A 同模型、全新上下文**的宿主 B 只读审阅全部核心判断，独立回查和复算决定性证据（B 与仲裁 C 均保持宿主同模型独立任务，不得共享或复用 STEP 2 的 Codex 采集会话）。禁止假扮另一位审阅者或伪造回执。若独立任务无法建立、身份不符、超时或仅部分返回，保存已查和待查内容，标记未执行或未完成。
3. 主笔逐项回应。P0 事实错误、P1 推理缺陷必须修正或补证；凡涉及重新抓数、补采或复算，先调用 `python3 "<skill_dir>/scripts/codex_collect.py" supplement --work-dir "$tmp" --instructions "..."`（优先 `resume` 原采集会话）更新并校验台账包后再修订 HTML。撤回或收窄无依据判断后，保留原分母和缺口，只有其余判断均有独立支持且仍能回答原问题才可通过。重要 P2 解释分歧经回应仍未解决时委派独立 C，未决时按规则提交用户。P3 表达建议记录处理理由。
4. 修改研究内容须保留历史，重跑静态检查并交 B 复审本版。初审后最多两轮修订复审，未解决或无进展则留待审稿。追加核验、修订、仲裁和必要的用户答复，全部随同一份 HTML 保存。B 的批准仅适用于当前内容版本。

### STEP 6 技术验收与交付

选定目标 `draft`（待审稿）或 `final`（正式候选稿）。先核对当前任务、独立返回与稿件版本，再对包含完整记录的暂存文件执行以下验收。所有路径加引号，使用绝对路径。

1. **轨道一：强约束静态审计、结构与深度校验（必做）**

   ```bash
   python3 "<skill_dir>/scripts/validate_report.py" --target "$target" "<暂存报告绝对路径>"
   shasum -a 256 "<暂存报告绝对路径>"
   ```

   校验脚本位于 [scripts/validate_report.py](./scripts/validate_report.py)。
   - 若返回退出码非 `0`，根据 `[FAIL]` 项逐条修复 HTML 报告（如三段式区块缺失、图表未嵌入 `report-body`、缺失 URL/时间戳、JSON 语法错误、残留占位符、缺少缺失说明），复检变更。若连续两次同因失败且无新证据，停止重试并列出阻塞项，不将失败稿当作合格成品交付。无可比数据走下方无图流程。
   - **优先消除全部质量 `[WARN]`**：重点检查并补强 `AbstractConclusions`（摘要是否具备 ≥3 条结构化核心结论）、`AnalyticalDepth`（正文是否达到 ≥10 个 `<p>`、≥2 个 `<h3>` 且 ≥2,500 字符）、`ChartDiversity`（≥3 张图是否 ≥3 种不同构型且相邻不雷同）、`InBodyCitations`（`#audit-*` 角标是否完整有效）、`InlineIcons` 与 `PrintStyles`；仅在确认属于合理极简场景或环境缺失降级时保留，并在交付说明中写明原因。

2. **轨道二：浏览器交互与多视口验收（具备环境时执行）**

   当环境具备 Node 22+、Chrome/Chromium/Edge 且已安装 `design-taste-frontend` 时，运行：

   ```bash
   node "<skill_dir>/scripts/verify_report.mjs" "<暂存报告绝对路径>" "<design-taste-frontend-dir>"
   (cd "<本次独占的暂存目录>" && node "<design-taste-frontend-dir>/scripts/look.mjs" "<暂存报告绝对路径>" --kind site)
   ```

   [verify_report.mjs](./scripts/verify_report.mjs) 使用 design-taste-frontend 自带的 `scripts/lib/browser.mjs` 在隔离 Chrome 中打开本次生成的可信 HTML，实际操作经济体、状态、搜索、重置、隐藏行引用跳转、打印全量与筛选恢复，检查移动端断网降级和桌面端在线渲染。退出码 1 表示失败，修复后复检；2 表示 CDN 不可用，只能确认离线结果，交付时说明。缺浏览器模块时用可用浏览器手动执行上述操作，否则分别披露未测项目。不得用截图结果替代交互结果。

   使用图片读取工具检查 `.taste-skill/look/` 下生成的桌面与移动端截图，重点核查：刊物长文阅读宽度与舒适度、章节层级、嵌入式图表比例与溢出/裁切、引用角标与核验附录表格可读性、Kubai 图标对齐与留白。发现明显问题则修复报告并复检。

3. **核对并独占写入**。按[交付规则](./references/research-review.md#技术验收与交付)执行 `review_record.py deliver`，使用验收前记录的文件摘要。原文件有变化先复核，不能直接重算一个新摘要放行。已交付的待审稿和旧报告都不覆盖。正式稿还必须核实真实的 B 返回、必要的 C 裁决与用户答复。

4. **对话交付摘要**
   - 链接旁明确区分待审稿和正式版。待审稿说明原因、已审范围、未决问题和恢复条件，不把受质疑判断当成正式结论。正式报告注明本版独立复核结果与剩余限制。
   - 提供 HTML 报告的可点击文件链接，提示可直接在浏览器打开顺畅通读、点击正文 `[编号]` 角标直达核验出处，或打印导出 PDF（打印时自动白底深字并呈现全量核验附录）。
   - 正式版附 3～5 条精炼核心结论与主要矛盾摘要、全局置信度评级，以及重要数据缺失或市场背离提示。
   - 简要说明本次采用的视觉方向与核心色板、Kubai 图标启用情况（或降级原因）、STEP 2 数据采集与定量预处理执行模型及通道（如 `gpt-6.3-astra (xhigh) via codex-cli`、`chatgpt-desktop` 人工交接或经用户明示授权的降级，不向 HTML 写入本机路径或会话 ID），以及静态、交互、视觉三项验收结果（或各自未运行原因）。

## ⚠️ 错误处理与降级规则

- **Codex CLI 不可用或 STEP 2 执行失败**：严格按 [codex-data-pipeline.md](./references/codex-data-pipeline.md) 执行委托链（`PATH codex` → ChatGPT Desktop 内置 `codex-cli` → 瞬时故障或校验失败自动 `resume` 一次）。若仍失败或返回退出码 `3`，必须暂停并向用户提供 `prompt-desktop.md` 走 ChatGPT Desktop 人工交接回导；**未经用户明示同意，严禁静默回退由宿主模型直接采集**。

- **前端/图标外部 Skill 或运行环境缺失**：
  - 缺 `kubai-icons` 或 Node 18+：降级为纯排版/语义文字，禁止手搓伪造 SVG 或用 Emoji 充数，并在交付说明中显式披露。
  - 缺 `design-taste-frontend`、Node 22+ 或无头浏览器：按能力跳过无法运行的交互和视觉检查 并在交付说明中如实写明“浏览器视觉自检未运行”及原因，不得伪称已通过。
  - 缺 `frontend-design` / `design-taste-frontend` skill 文件：仍按 [references/html-report-contract.md](./references/html-report-contract.md) 内嵌的设计与反套路规范执行。

- **无联网能力或官方站不可达**：仅用能证明来源准入和原版时间的材料；若仍无法取数，如实说明受限范围，相关指标标 `暂缺`，置信度下调至 `低`，不得回退到模型记忆编造“最新数据”。
- **初值、修订与冲突**：仅采用信息截止时点前已公开的可比版本，在台账记录初值和修订发布时间及差额。冲突无法消解时标暂缺，说明影响并降级。
- **二手源兜底**：仅在专项约定允许时，用符合本次用途和授权范围的具名公开转引交叉核验，但须在“发布机构”注明原始统计机构、在“原始来源”附实际检索链接并注明为转引/二手来源。
- **历史数据不足以绘制折线图**：禁止伪造插值曲线；切换为当前期跨经济体横向对比柱状图或增长×通胀象限散点图，并在副标题注明数据截面期。
- **无可比较的数值**：优先执行 [HTML 契约的无图降级](./references/html-report-contract.md#34-图表与逐点核对)。缺乏证据时交付带范围、截止时点、可核实事实、缺失原因和待核清单的低置信度报告。免除图数、篇幅、强制定性、预测与结论条数要求，保留可核查的台账引用，说明相应警告，禁止硬凑判断。
- **校验连续失败**：排查具体行号、字段或交互问题，仅修复报告本身，不修改校验脚本绕过检查。遵循 STEP 6 的技术重试上限。
