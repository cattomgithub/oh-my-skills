# 主笔的分析、版式与自检手册

完成数据交接再按需读取。

### 🧠 STEP 3: 深度分析、核心结论提炼与多样式图表规划

全球报告按[正文取舍](./global-research.md#正文取舍)处理 `research` 和 `comparisons`。GL-KR10、GL-INDIA、GL-CBASSETS、GL-MONEY、XA-NASDAQ、XA-SILVER 常规降权。GL-BDI、GL-SCFI、XA-IRON 专题优先。明确点题或构成关键反证时展开。保留全部核验项、关键项与完备率规则。

开始分析前，必须完整读取：

- `$tmp/codex-handoff/preprocessing.md`（STEP 2 `gpt-6.3-astra xhigh` 产出的定量预处理摘要与图表候选绑定）
- [references/analysis-framework.md](./analysis-framework.md)
- [references/chart-playbook.md](./chart-playbook.md)

若分析中需要补采或复算，按[补采与单文件恢复](./codex-data-pipeline.md#3-补采复算与单文件恢复)执行 `codex_collect.py supplement`，更正旧行时逐条传 `--update-row`。核对实际变更及仍待补证项，自宿主使用 `--prepare-only`。

严禁照指标清单逐条报流水账，按以下要求形成机构级深度研报骨架：

1. **公开研报融合 + 主线提纲与多空辩论先行**：先研读 STEP 2 移交的 `preprocessing.md`（含定量变化与 `public_research` 公开研报摘要），再针对本期核心争议点**自主联网补充检索截止时点前已公开的近期权威研报**（央行货币政策执行报告专栏/工作论文、BIS/IMF/OECD 报告、大行/券商公开宏观研报、PIIE/Bruegel/CF40 等智库文章）。研报中的[公布前调查与具名转引](./data-sources-guide.md#公布前一致预期)按原取数规则处理，新增台账数据走补采。动笔前先确定 **1～2 个核心宏观矛盾**与 **2～3 个市场焦点辩题（主流共识 vs 本报告预期差 vs 证伪信号）**，据此起草**券商首席“核心结论”体摘要**（1 句加粗总判断 + 3～5 条结构化核心结论，无数据脚注 + 末尾 1 行置信度提示，评「高」时不提轻微缺项）。
2. **正文数据极简、论理优先 & 零正文脚注**：`metric.md` 全量台账归入文末核验附录，**正文严禁平铺指标或充当表格复读机**；每段（180～320 字）原则上仅留 **1～3 个关键锚点数字**，≥75% 篇幅用于“原因（结构/基数/修订）→ 部门博弈与传导机制 → 政策反应函数 → 资产定价与预期差”。**摘要、正文与图注严禁出现 `[编号]` / `#audit-*` 数据脚注**；正文默认不讨论未获取数据，立足现有数据把逻辑讲透。
3. **四层论证 + 五大深化视角（正文更详尽丰富）**：每大章（`<h2>`）围绕一个核心辩题拆为 **2～3 个递进二级小节（`<h3>`）**，辅以少量核心论点提炼框（`<blockquote>`），以连贯中文论证段落展开“**立论 → 结构/修订/剪刀差拆解 → 机制与政策反应函数 → 定价校验与反面证伪**”，并自然融入公开研报的框架交锋（Steelman + Critique）与五大深化视角：**历史纵深与周期坐标、四部门资产负债表与传导摩擦、市场共识 vs 预期差、基准/上行/下行三情景闭环推演、章节层次丰满化**。篇幅参考：单专题约 **4,000～6,500 字**，全球全景约 **6,000～10,000 字**。
4. **规划多样式嵌入式图表**：严格对照 [references/chart-playbook.md](./chart-playbook.md) 规划单专题 **3～5 张**、全球全景 **5～8 张**嵌入正文的图表。报告 ≥3 张图时**至少混搭 3 种不同图表构型**，相邻两图不得重复同一种单一基础构型；优先选用双轴组合、堆叠/瀑布拆解、剪刀差/走廊带、四象限散点、修订哑铃、横向排序+基准线、热力矩阵、雷达/桑基、单图多 `grid` 复合面板及小型多图（Small Multiples）。每张图明确**观点式图题 + 自然语言口径/统计期/来源机构副标题（无编号角标） + 1～2 句读图要点 + 相邻正文呼应**。
5. **跨资产校验、大类资产逻辑与置信度评级**：使用标准周期象限与边际动能标签、跨资产验证结论（`一致` / `部分背离` / `明显背离`）、5 档大类资产方向倾向（每行必填核心宏观驱动 + 可观测证伪条件），并按新阈值评定全局置信度（`高` / `中` / `低`）。

### 📝 STEP 4: 生成三段式单文件 HTML 研报

生成报告前，必须先读取：

- [references/html-report-contract.md](./html-report-contract.md)
- [references/chart-playbook.md](./chart-playbook.md)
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
   - 严格落实 [references/html-report-contract.md](./html-report-contract.md) 的全部强约束契约：HTML5 基础、零占位符/零 `TBD`/`TODO`，以及全部 3 个顶层 `data-section`：
     - `abstract`（核心结论式摘要：1 句加粗总判断 + 3～5 条结构化 `<li>` 核心结论，无数据脚注 + 末尾 1 行置信度提示，评「高」时不提轻微缺项）
     - `report-body`（深度研报正文：`<h2>` + 2～3 个 `<h3>` 递进层次 + 饱满 `<p>` 论证段落 + 少量 `<blockquote>` 论点提炼框 + **全部多样式/复合 ECharts 图表直接嵌入其内部**，复杂复合/多 `grid` 图高度推荐 `340–460px`，支持 `"group"` 联动小型多图；**正文与图注严禁出现 `[编号]` / `#audit-*` 数据脚注**）
     - `audit-trail`（文末指标数据与出处核验 + 参考研报附录：**默认折叠，展开后保留完整表格**，优先直接嵌入经 `codex_collect.py` 确定性渲染并通过核验的 `$tmp/codex-handoff/audit-rows.html`、`audit-disclosures.html` 与 `research-refs.html`（按[文献格式](./html-report-contract.md#33-台账与交互控件)逐条补入 STEP 3 参考资料，填写可见标题、公开链接与发布时间，添加首篇时移除空清单提示），避免手工转录台账出错；每行 `<tr id="audit-US-01" data-audit-row data-status="verified" data-economy="美国" data-metric="US-CPI" data-unit="%" data-released="…">` 含完整 10 字段、可核验出处与检索时间戳，支持经济体/状态/关键词三重筛选与计数对账）
   - 按[判断与证据绑定](./html-report-contract.md#判断与证据绑定)为摘要结论、正文每个 `h2` 和额外核心判断写不可见的 `data-evidence` 属性（**不写可见正文角标**）。
   - 有可比数据时加载 ECharts 5 CDN。按契约原样内联 [assets/report.js](../assets/report.js)，始终包含范围 JSON `report-scope` 和合法 `<script id="report-chart-data" type="application/json">`（每个数据点绑定行编号、统计期、数值与单位，按需用 [policy_charts.py](../scripts/policy_charts.py) 从台账生成带预测期限、事件窗口或档位的配置，每张图含 `fallbackSummary` 及独立 HTML 降级容器；含 `group` 时自动 `echarts.connect`）、附录派生行分量点击跳转与对应审计行高亮、`beforeprint` 自动取消筛选打印全量核验表并重绘图表、`@media print` 白底深字打印样式、缺失披露 `[data-missing-disclosure]` 与免责声明 `[data-disclaimer]`。
4. **文件命名、落盘与清理**：
   - 报告默认命名为 `{范围}-宏观经济分析报告-{YYYY-MM-DD}.html`（例如：`全球-宏观经济分析报告-2026-12-29.html`、`美国-宏观经济分析报告-2026-12-29.html`、`中美-宏观经济分析报告-2026-12-29.html`）。
   - 在用户指定目录或当前工作目录交付。沿用 STEP 2 在工作区外建立的独占暂存目录，工作稿、图标和视觉验收产物限于该目录。等待人工回导或需要继续修订时保留工作成果。通过验收并读回后才可清理本次暂存，按留存约定保留回放所需证据，禁止删除工作目录中的 `.taste-skill/` 或旧报告。

### STEP 5 主笔研究自检

1. 对工作稿运行 `validate_report.py`，修正失败项。主笔按[证据自检](./data-sources-guide.md#证据自检)回查所有关键项和决定性依据，沿派生链复算，再按[论证自检](./analysis-framework.md#论证自检)核对原问题、结论、反证、情景与评级。
2. 发现错误或证据不足时，按 STEP 3 补采、复算，检查台账变动并同步修订各处引用和图文。无法核实的判断应收窄或撤回，保留原分母、缺口及影响。若多种解释都合理，说明各自成立条件和可区分它们的后续观测。
3. 自检完成后按[写入任务信息](./report-workflow.md#写入任务信息)执行 `report_record.py attach`，将生成的候选文件交给 STEP 6。静态校验不能替代主笔核查原始证据和推理。


## 研究与图表降级

- **前端/图标外部 Skill 或运行环境缺失**：
  - 缺 `kubai-icons` 或 Node 18+：降级为纯排版/语义文字，禁止手搓伪造 SVG 或用 Emoji 充数，并在交付说明中显式披露。
  - 缺 `design-taste-frontend`、Node 22+ 或无头浏览器：按能力跳过无法运行的交互和视觉检查 并在交付说明中如实写明“浏览器视觉自检未运行”及原因，不得伪称已通过。
  - 缺 `frontend-design` / `design-taste-frontend` skill 文件：仍按 [references/html-report-contract.md](./html-report-contract.md) 内嵌的设计与反套路规范执行。

- **无联网能力或官方站不可达**：仅用能证明来源准入和原版时间的材料；若仍无法取数，如实说明受限范围，相关指标标 `暂缺`，置信度下调至 `低`，不得回退到模型记忆编造“最新数据”。
- **初值、修订与冲突**：仅采用信息截止时点前已公开的可比版本，在台账记录初值和修订发布时间及差额。冲突无法消解时标暂缺，说明影响并降级。
- **二手源兜底**：仅在专项约定允许时，用符合本次用途和授权范围的具名公开转引交叉核验，但须在“发布机构”注明原始统计机构、在“原始来源”附实际检索链接并注明为转引/二手来源。
- **历史数据不足以绘制折线图**：禁止伪造插值曲线；切换为当前期跨经济体横向对比柱状图或增长×通胀象限散点图，并在副标题注明数据截面期。
- **无可比较的数值**。按 [HTML 契约的无图降级](./html-report-contract.md#34-图表与逐点核对)交付低置信度报告，注明范围、截止时点、缺失原因和待核清单。至少为一条已核实事实标注 `data-core-claim` 和 `data-evidence`（不写正文数据脚注）。免除图数、篇幅、强制定性、预测与结论条数要求，说明相应警告。若无任何可核实事实，说明阻塞与所缺材料，禁止硬凑判断。
