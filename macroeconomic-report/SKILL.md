---
name: macroeconomic-report
description: 基于 references/metric.md 全球宏观指标体系的深度宏观研报技能。采用先问后做范围对齐、通用混合取数（不强绑定单一平台）、命题驱动与五大深化视角论证（反数据堆砌）、极严审计溯源与跨资产交叉验证流程，协同 frontend-design、design-taste-frontend 与 kubai-icons 动态定制生成三段式单文件 HTML 研报（核心结论式摘要 → 深度详尽正文含多样式高阶 ECharts 内嵌图表 → 文末默认展开的指标数据与出处核验附录，默认浅色投研刊物基调，含打印 PDF 支持及浏览器多视口视觉验收）。当用户要求进行全球宏观全景分析、美国/中国/欧元区/英国/日本或全球先行指标宏观研报、通胀/流动性/套息交易/关税专题分析，或要求按指标清单生成宏观分析报告时触发。
---

# 🌐 宏观经济分析 Skill (`macroeconomic-report`)

本 Skill 用于以 [references/metric.md](./references/metric.md) 为完整数据底座、以 [references/analysis-framework.md](./references/analysis-framework.md) 为深度论证引擎、以 [references/chart-playbook.md](./references/chart-playbook.md) 为多样式可视化图谱，按用户确认的范围与主题产出**买方/券商级深度宏观研报**，并协同 `frontend-design`、`design-taste-frontend` 与 `kubai-icons` 动态定制交付**三段式独立单文件 HTML 研报**：**核心结论式摘要 → 命题驱动的深度研报正文（含多样式/复合 ECharts 内嵌图表与引用角标）→ 文末指标数据与出处核验附录**（默认浅色投研刊物基调 + Kubai 线性内联图标 + 打印 PDF 支持）。

## ✅ 适用范围

- **全球全景宏观报告**：覆盖美国、中国、欧元区及英国、日本、全球先行指标及跨资产指标六大板块
- **区域 / 单经济体宏观深度报告**：如仅聚焦美国、中国、欧元区/英国或日本（仍强制附带跨资产交叉验证指标）
- **宏观专题分析**：如美元净流动性、全球通胀与工资传导、欧债主权利差、日元套息交易、关税调整与外需先行指标等
- **用户投喂数据复盘**：基于用户提供的表格、公告或研报摘录，补齐必要官方公开数据并输出可视化报告

## 🚫 不适用范围

- 单只个股深度分析（请使用 `stock-analysis` skill）
- 具体股票推荐、买卖点位、目标价、止损价或仓位指令
- 无来源、无统计期的纯主观宏大叙事或猜数式预测

## 🧭 核心原则（极严审计红线）

1. **通用混合取数优先级（不强绑定单一平台）**：
   - 第一优先：用户提供的文件、表格或文本数据（仍须核验统计期与口径）
   - 第二优先：当前环境已安装且可用的金融数据工具、CLI 或 MCP
   - 第三优先：通过联网检索获取官方统计机构、央行、财政部及权威财经源数据（详见 [references/data-sources-guide.md](./references/data-sources-guide.md)）
2. **零编造纪律**：严禁编造、插值、猜补任何历史或最新数值。无法查实或当前尚未发布的指标，必须显式标注为 `暂缺`，绝不静默删除或模糊替代。
3. **完整审计元数据**：每一条已核验数据均须记录以下字段，并写入文末审计溯源清单：
   - **统计期**（如 `2026Q3`、`2026-11`、`2026-12-23`）
   - **数值与单位**（保留原始精度与符号）
   - **口径标签**（如季调/未季调、同比/环比/折年、初值/修订值/终值）
   - **状态标记**（`已核验` / `初值` / `修订值` / `暂缺`）
   - **发布机构**（官方机构全称或简称）
   - **可核验出处**（公开数据为已访问的原始 HTTP(S) 链接，私有材料为文件别名、记录定位和提供时间，自行计算的结果回指分量，禁止伪造 URL）
   - **检索时间戳**（格式 `YYYY-MM-DD HH:MM TZ`，如 `2026-12-29 02:50 UTC+8`）
4. **强制遵循指标口径**：严格执行 [references/metric.md](./references/metric.md) 与 [references/data-sources-guide.md](./references/data-sources-guide.md) 中的 12 项特殊口径核验规则（如美元净流动性同日周三计算、中国 M1 2025 年 1 月新口径、中国 7 天期与 2026 年 11 月 2 日起隔夜固定利率分列、社融与贷款“余额变动≠当月新增”等）。
5. **置信度联动下调**：当关键指标缺失、存在初值、数据源冲突或宏观基本面与跨资产定价明显背离时，必须显式下调对应经济体及全局置信度（`高` / `中` / `低`），并在报告审计汇总栏说明原因。
6. **结论边界**：输出宏观周期定位、政策路径判断、跨资产交叉验证、大类资产方向倾向（`偏多` / `中性偏多` / `中性` / `中性偏空` / `偏空`）及证伪条件与风险，不给出具体交易点位。

## 🔄 五步固定工作流

```text
STEP 1 先问后做（范围/窗口/主题）
  → STEP 2 混合取数与全量审计台账（metric.md + data-sources-guide.md）
  → STEP 3 深度分析与命题提炼（analysis-framework.md：核心矛盾 + 四层论证 + 反数据堆砌）
  → STEP 4 生成三段式单文件 HTML 研报（html-report-contract.md + frontend-design + design-taste-frontend + kubai-icons）
  → STEP 5 双轨验收与交付（scripts/validate_report.py + design-taste-frontend/look.mjs --kind site）
```

### 🔎 STEP 1: 先问后做 —— 对齐范围、时间窗口与重点主题

在启动大规模数据检索前，先向用户确认以下 3 项关键参数：

1. **覆盖范围**：全球全景（默认覆盖全部六大板块），还是指定经济体（如美国 + 中国、仅日本等）或特定专题？
2. **观察时间窗口**：最新一期快评、近 1 个月、近 1 个季度，还是自定义起止日期？按窗口确定信息截止时点和时区，历史复盘以当时可得版本为准。
3. **重点主题与自有材料**：是否有特别关注的议题（如流动性、再通胀、关税、套息交易）或需要优先采用的本地数据/文件？

- 若用户在首轮指令中**已明确全部 3 项**，只需简短复述确认后直接进入 STEP 2，避免冗余追问。
- 若缺少任一项关键参数，使用简洁直接的提问一次补齐，获得确认后再开始取数。

### 📥 STEP 2: 通用混合取数与审计台账构建

开始取数前，必须读取以下两份参考文档：

- [references/metric.md](./references/metric.md)
- [references/data-sources-guide.md](./references/data-sources-guide.md)

执行要求：

1. 执行 `python3 "<skill_dir>/scripts/validate_report.py" --catalog`，按已确认范围和 [HTML 契约](./references/html-report-contract.md) 冻结 `report-scope`、必需核验项和关键项，并**始终额外包含“跨资产指标”板块**（2Y/10Y 美债、10Y TIPS、美日 10Y 利差、USD/JPY、EUR/USD）用于交叉验证。
2. 按混合取数优先级逐项采集：先梳理用户材料，再调用环境已有金融工具，最后针对官方一手源联网检索。
3. 严格执行 [references/data-sources-guide.md](./references/data-sources-guide.md) 中的 **12 项特殊口径强制核验清单**，尤其是复合计算指标（如美国净流动性、PPI-CPI 剪刀差、M1-M2 剪刀差、主权利差、美日 10Y 同日利差）。
4. 按数据源指南逐条记录十格台账和版本可得时间，复算派生项。实际值和公布前预期分别留档，无法核实预期快照时不得计算或声称超预期。
5. 凡查不到或尚未公布的数据，在台账中登记 `状态 = 暂缺` 并注明原因（如“统计局尚未披露”或“官方页暂不可达”），严禁跳过或猜补。
6. **图表历史序列纪律**：若计划绘制时间序列折线图/柱状图，必须确保序列中**每一个点**均来自已核验来源；若历史序列不足，改用截面对比图或象限散点图，并在审计说明中注明，严禁补齐虚拟曲线。

### 🧠 STEP 3: 深度分析、核心结论提炼与多样式图表规划

开始分析前，必须完整读取：

- [references/analysis-framework.md](./references/analysis-framework.md)
- [references/chart-playbook.md](./references/chart-playbook.md)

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
     - `audit-trail`（文末指标数据与出处核验附录：**默认展开**，每行 `<tr id="audit-US-01" data-audit-row data-status="verified" data-economy="美国" data-metric="US-CPI" data-unit="%" data-released="…">` 含完整 10 字段、可核验出处与检索时间戳，支持经济体/状态/关键词三重筛选与计数对账）
   - 有可比数据时加载 ECharts 5 CDN。按契约原样内联 [assets/report.js](./assets/report.js)，始终包含范围 JSON `report-scope` 和合法 `<script id="report-chart-data" type="application/json">`（每个数据点绑定行编号、统计期、数值与单位，每张图含 `fallbackSummary` 及独立 HTML 降级容器；含 `group` 时自动 `echarts.connect`）、正文角标点击跳转与对应审计行高亮、`beforeprint` 自动取消筛选打印全量核验表并重绘图表、`@media print` 白底深字打印样式、缺失披露 `[data-missing-disclosure]` 与免责声明 `[data-disclaimer]`。
4. **文件命名、落盘与清理**：
   - 报告默认命名为 `{范围}-宏观经济分析报告-{YYYY-MM-DD}.html`（例如：`全球-宏观经济分析报告-2026-12-29.html`、`美国-宏观经济分析报告-2026-12-29.html`、`中美-宏观经济分析报告-2026-12-29.html`）。
   - 在用户指定目录或当前工作目录交付。用 `tempfile.TemporaryDirectory()` 在工作区外建立本次独占的暂存目录，草稿、图标和视觉验收产物限于该目录。双轨验收后按下方脚本独占创建最终文件。仅清理自己创建的暂存目录，禁止删除工作目录中的 `.taste-skill/` 或旧报告。

### ✅ STEP 5: 双轨验收与交付

对暂存的最终 HTML 执行双轨验收，静态检查通过且可运行的交互、视觉检查未发现未解决错误后原样复制交付。所有路径加引号，使用绝对路径。

1. **轨道一：强约束静态审计、结构与深度校验（必做）**

   ```bash
   python3 "<skill_dir>/scripts/validate_report.py" "<暂存报告绝对路径>"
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

3. **安全落盘**。使用以下 Python 逻辑，`draft` 为已验收的草稿路径，`output` 为交付目录，`name` 为不含路径分隔符的报告文件名。遇到重名自动追加序号，交付实际路径。

   ```python
   from itertools import count
   from pathlib import Path

   content = Path(draft).read_bytes()
   base = Path(output) / Path(name).name
   for n in count(1):
       dest = base if n == 1 else base.with_name(f"{base.stem}-{n}{base.suffix}")
       try:
           with dest.open("xb") as stream:
               stream.write(content)
           break
       except FileExistsError:
           continue
   print(dest)
   ```

4. **对话交付摘要**
   - 提供 HTML 报告的可点击文件链接，提示可直接在浏览器打开顺畅通读、点击正文 `[编号]` 角标直达核验出处，或打印导出 PDF（打印时自动白底深字并呈现全量核验附录）。
   - 附 3～5 条精炼核心结论与主要矛盾摘要、全局置信度评级，以及重要数据缺失或市场背离提示。
   - 简要说明本次采用的视觉方向与核心色板、Kubai 图标启用情况（或降级原因）及静态、交互、视觉三项验收结果（或各自未运行原因）。

## ⚠️ 错误处理与降级规则

- **前端/图标外部 Skill 或运行环境缺失**：
  - 缺 `kubai-icons` 或 Node 18+：降级为纯排版/语义文字，禁止手搓伪造 SVG 或用 Emoji 充数，并在交付说明中显式披露。
  - 缺 `design-taste-frontend`、Node 22+ 或无头浏览器：按能力跳过无法运行的交互和视觉检查 并在交付说明中如实写明“浏览器视觉自检未运行”及原因，不得伪称已通过。
  - 缺 `frontend-design` / `design-taste-frontend` skill 文件：仍按 [references/html-report-contract.md](./references/html-report-contract.md) 内嵌的设计与反套路规范执行。

- **无联网能力或官方站不可达**：优先依赖用户数据与本机工具；若仍无法取数，如实说明受限范围，相关指标标 `暂缺`，置信度下调至 `低`，不得回退到模型记忆编造“最新数据”。
- **初值、修订与冲突**：仅采用信息截止时点前已公开的可比版本，在台账记录初值和修订发布时间及差额。冲突无法消解时标暂缺，说明影响并降级。
- **二手源兜底**：当个别官方网页难以解析时，可采用权威财经聚合源交叉核验，但须在“发布机构”注明原始统计机构、在“原始来源”附实际检索链接并注明为转引/二手来源。
- **历史数据不足以绘制折线图**：禁止伪造插值曲线；切换为当前期跨经济体横向对比柱状图或增长×通胀象限散点图，并在副标题注明数据截面期。
- **无可比较的数值**：优先执行 [HTML 契约的无图降级](./references/html-report-contract.md#34-图表与逐点核对)。缺乏证据时交付带范围、截止时点、可核实事实、缺失原因和待核清单的低置信度报告。免除图数、篇幅、强制定性、预测与结论条数要求，保留可核查的台账引用，说明相应警告，禁止硬凑判断。
- **校验连续失败**：排查具体行号、字段或交互问题，仅修复报告本身，不修改校验脚本绕过检查。遵循 STEP 5 的重试上限。
