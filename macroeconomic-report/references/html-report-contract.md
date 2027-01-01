# 三段式单文件 HTML 宏观研报生成契约

本契约规定 `macroeconomic-report` 在 STEP 4 研报生成、STEP 5 主笔自检和 STEP 6 双轨验收时使用的视觉规范、Kubai 图标、三段式 DOM、证据绑定与交互脚本。

本文件采用**深度投研刊物阅读范式**：只锁定三段式结构（**摘要 → 研报正文含内嵌图表 → 文末指标数据与出处核验附录**）、交互与极严审计红线，把配色、字体、版式与图标细节交给 `frontend-design`、`design-taste-frontend` 与 `kubai-icons` 按每期主题动态定制。

---

## 一、视觉与设计协同契约（`frontend-design` × `design-taste-frontend`）

### 1.1 生成前必读

在 STEP 4 动笔写 HTML 前，若运行环境已安装以下 skill，必须先读取各自 `SKILL.md`：

- `frontend-design`（主题美学方向、两阶段视觉规划与反 AI 味自审）
- `design-taste-frontend`（长文刊物排版纪律、直白文案与 `look.mjs --kind site` 浏览器视觉验收）
- `kubai-icons` 及 `styles/line/SKILL.md`（默认线性图标的导出与使用规则）
- [chart-playbook.md](./chart-playbook.md)（ECharts 5 多样式投研图谱、多 `grid` 复合与小型多图规范）

若环境中缺少上述某个 skill 文件，仍按本节与第二节内嵌的核心规范执行，并在交付说明中注明。

### 1.2 默认基调与冲突裁决

- **屏幕默认基调**：浅色、高可读性的机构投研刊物基调（不限定死某一种白灰或深蓝配色，由 `frontend-design` 按每期主题定制）。若用户在指令中明确要求暗色或特定视觉风格，优先遵从用户。
- **打印强制基调**：无论屏幕主题明暗，`@media print` 必须始终强制为白底深字、去阴影、去冗余装饰，确保打印导出 PDF 清晰可读。
- **冲突裁决优先级**：
  1. 极严审计合规与数据可读性（零编造、全溯源、可点击 URL、时间戳、缺失披露）
  2. 用户显式提出的视觉、风格或图标偏好
  3. 本契约规定的三段式研报结构、单文件交付与打印 PDF 要求
  4. 单个前端 skill 的一般性偏好（例如 `design-taste-frontend` 的“单色图标”原则与 `kubai-line` 的 `outline` / `currentColor` 天然一致；若用户明确要求 `kubai-duotone` 或分层动态风格，以用户为准，且整份报告保持单一图标风格不混用）

### 1.3 两阶段视觉设计流程（`frontend-design`）

每次生成研报必须先完成以下两步思考，再开始编写 HTML/CSS：

1. **Pass 1：紧扣本期主题的设计方案**
   - **Color（4–6 个命名 Hex 色板）**：明确定义画布底色、抬升/引用表面色、主墨色、次/弱墨色、**1 个契合本期主题的强调色**，以及克制的语义状态色（正/偏多、警示/初值、负/偏空、暂缺）。**ECharts 图表色盘、坐标轴线与 Tooltip 必须复用同一套 CSS 变量/色板值**，避免图表与正文脱节。
   - **Type（1–2 组克制字体与层级）**：围绕中文长文深度阅读设定舒适的正文字号（约 15.5–16.5px）、充裕行高（约 1.72–1.85）与清晰标题阶梯；所有数值、表格数字、时间戳与角标统一启用 `font-variant-numeric: tabular-nums`。
   - **Layout（长文刊物布局与对齐）**：明确阅读主栏、桌面端目录导航与图表适度外扩（breakout）比例；多用留白、段落节奏与细分隔线表达结构，而非把每段话框进卡片里。
   - **Focal Point（唯一视觉记忆点）**：遵循“Spend boldness in one place”——整份研报只让一个元素成为视觉焦点（例如研报刊头主标题与摘要核心命题区，或最关键的一张核心机制主图），其余正文区域保持安静克制，服务于连贯深度阅读。

2. **Pass 2：反 AI 默认套路自审（必须显式检查）**
   生成代码前，若 Pass 1 方案落入以下任意常见 AI 生成套路，必须改写并换掉：
   - 暖米色背景（如 `#F4F1EA`）配高对比衬线体与陶土色强调（如 `#D97757`）
   - 近黑背景配荧光绿或亮朱红单色霓虹点缀
   - “SaaS 卡片套娃”：所有段落和图表都切成相同圆角、相同浅灰阴影的独立小卡片，或滥用渐变背景装饰
   - 每个标题上方都挂一条 tracked-out 全大写英文眉标（eyebrow label）
   - 用中点强行拼接元数据字符串（如 `A · B · C`），或泛滥使用 `词 — 片段` 模板标签
   - 给**非顺序/非流程**的内容强加 `01 / 02 / 03` 编号徽章
   - 对每张卡片加悬浮上浮、对每个章节加逐块淡入上滑（fade-and-slide-up）等无意义散装动画
   - 使用 Emoji 替代功能图标或章节标识

### 1.4 深度投研刊物阅读排版纪律（`design-taste-frontend`）

- **核心结论式摘要（`data-section="abstract"`）**：采用“券商首席核心结论体”排版——顶部以醒目版式呈现 **1 句加粗总判断（Headline Thesis）**，下方以 `<ol>`/`<ul>` 呈现 **3～5 条结构化核心结论**（每条 = 加粗一句论断 + 2～3 句精炼逻辑，无数据脚注），末尾附紧凑 **1 行置信度提示**（评「高」时不提轻微缺项，仅降为「中/低」时用一句话简要提示主要约束）。严禁退化为整段泛泛综述，也严禁铺设大型 KPI 卡片墙。
- **长文阅读体验与丰富层次**：正文栏宽控制在舒适范围（约 `680–780px`），桌面宽屏可配轻巧的粘性目录大纲（TOC），移动端自然收拢为顶部或折叠目录；每个大章（`<h2>`）建议拆为 **2～3 个递进 `<h3>` 二级小节**，搭配饱满 `<p>` 论证段落与少量克制的 `<blockquote>` 核心论点提炼框，拉开长文阅读节奏。
- **多样式图表自然嵌入论述**：`<figure>` 图表放在对应论证章节内部（可在桌面端适度比正文栏略宽），并严格遵循 [chart-playbook.md](./chart-playbook.md) 的多样性规则（≥3 图至少 3 种不同构型、相邻不重复）；多 `grid` 复合面板、热力图、桑基图与 2×2 小型多图（Small Multiples，支持单实例多 `grid` 或同 `<figure>` 内多画布 + `echarts.connect` 联动）推荐容器高度 **`340–460px`**，确保桌面与移动端均无标签重叠裁切。
- **明确禁止看板化堆砌**：
  - 禁止首屏铺设 KPI 卡片墙；
  - 禁止用 Tab 把分经济体正文切碎隐藏（读者应能从头顺畅读到尾）；
  - 禁止在正文里塞入六维全量指标明细大表；正文表格严格克制，仅限直接服务论点的精炼对照表（如跨资产定价校验简表、大类资产逻辑与证伪矩阵、前瞻观察日历）。
- **直白专业文案**：采用主动、精准的投研中文，删除空洞套话与夸张形容词；按钮与链接名称直指动作（如“导出 PDF”“重置筛选”，而非“点击此处”）。
- **验收与可选启发**：STEP 6 浏览器验收使用 `look.mjs <报告路径> --kind site`；若想跳出固有排版思路，可在英文简述下可选调用 `design-taste-frontend/scripts/style.mjs site` 作为版式启发，但不强制套用。

---

## 二、Kubai Icons 导出与单文件内联契约（`kubai-icons`）

### 2.1 默认风格与克制用量

- **默认风格**：线性风格 `kubai-line`（24×24 网格，圆润线条，与中文投研长文协调）。
  - 变体：默认 `--variant outline`（`--color currentColor` 单色线条，天然契合 `design-taste-frontend`）；仅在确需极克制层级区分时考虑 `--variant line-duo`。
  - 线宽：`--stroke` 按旁边文字字重在 `1.5–2.25` 之间选取（正文字重 400 常用 `1.75` 或 `2`）。
- **克制用量**：全报告聚焦 **6–12 个**高语义图标，仅用于目录导航、章节/附录标识、图注/出处提示、风险警示、搜索筛选与导出 PDF 按钮；**禁止在正文段落或数据行内到处堆砌装饰图标**。

### 2.2 已核验常用宏观图标参考表（来自 `kubai-icons/styles/line/CATALOG.md`）

| 语义类别 | 推荐图标名（`--only` 直接可用） |
| --- | --- |
| 图表与趋势 | `chart-quadrant`、`chart-line-up`、`chart-bar`、`chart-combined`、`gauge`、`trending-up`、`trending-down`、`trending-up-down` |
| 央行、货币与金融 | `landmark`、`banknote`、`coins`、`scale`、`currency-dollar`、`currency-euro`、`currency-yuan`、`percent` |
| 时间与日历 | `calendar`、`clock` |
| 交互、审计与警示 | `search`、`filter`、`triangle-alert`、`circle-check`、`circle-alert`、`link`、`eye` |

如需其它图标，先查 `kubai-icons/styles/line/CATALOG.md` 确认真实名称后再导出。

### 2.3 标准导出命令与内联流程

先将所需图标导出至临时目录，读取 `.svg` 内容内联进 HTML，完成后删除临时目录：

```bash
node "<kubai-icons-dir>/styles/line/export.mjs" \
  --only landmark,chart-quadrant,scale,triangle-alert,calendar,search,filter,link \
  --stroke 1.75 --variant outline --color currentColor --size 18 --out <temp_dir>
```

### 2.4 单文件内联与工程避坑规范

1. **来源标记与无障碍**：每个内联 `<svg>` 必须添加 `data-icon-source="kubai"`；当图标与文字并排作辅助识别时，同时添加 `aria-hidden="true"`。**严禁手写简化 SVG 路径冒充 Kubai 图标**。
2. **SVG 内部 ID 冲突防护**：同一导出 SVG 若包含 `<clipPath id="...">` 或 `<mask id="...">`，在页面中复用多次时严禁直接重复粘贴相同 `id`；必须改用隐藏 `<svg style="display:none" aria-hidden="true"><symbol id="icon-xxx" viewBox="0 0 24 24">...</symbol></svg>` + `<use href="#icon-xxx">`，或为每次内联的内部 ID 加唯一后缀。
3. **悬停微动效（按需）**：默认静态内联 SVG；仅对少量关键交互控件（如导出 PDF、重置筛选）按需按 `kubai-line` 的 `motion.mjs` 内联轻悬停动效。所有动效必须遵守：
   - `@media (prefers-reduced-motion: reduce)` 下直达静止状态；
   - `@media print` 下保持清晰静态 SVG。
4. **新画图标边界**：优先复用 `kubai-line` 内置 1,663 个图标；仅当目录确无合适隐喻且用户明确需要时，才按 `kubai-line/GUIDE.md` 新画并通过 `check.mjs` 自检后再导出。
5. **无环境降级规则**：若运行环境未安装 `kubai-icons` 或缺少 Node 18+，降级为纯排版/语义文字，**禁止手搓伪造 SVG 或用 Emoji 充数**，并在最终交付说明中如实说明原因。

---

## 三、交付结构与审计数据

### 3.1 单文件骨架

用 HTML5 doctype、`<html lang="zh-CN">`、UTF-8、`<meta name="viewport" content="width=device-width, initial-scale=1.0">` 和非空标题。正文按顺序各出现一次 `data-section="abstract"`、`data-section="report-body"`、`data-section="audit-trail"`，三者互不嵌套。摘要、正文、核验附录标题、任务声明和免责声明始终可见。附录内部由脚本生成折叠控件，初始收起。页尾使用可见 `<footer data-disclaimer>`，含“免责声明”和不少于 15 字的说明。清除文字、属性及 JSON 中的双花括号标记及未完成模板词。生成内容时转义 HTML 文本与属性。JSON 用严格序列化（Python 设置 `allow_nan=False`，把小于号编码为 `\u003c`），不得拼接用户输入为可执行代码。

### 3.2 取数前锁定范围

在 `<script id="report-scope" type="application/json">` 保存本次计划。示例仅说明格式，时间、关键项、风险与评级由本次任务决定。

```json
{"mode":"region","regions":["US","CN"],"asOf":"2026-12-28 18:00 UTC+8","critical":["US-COREPCE","CN-CPI"],"flags":["partial"],"confidence":"中"}
```

- 新任务从本轮 manifest.scope 复制范围，保留完整 mandate，按实际结果补 flags 和 confidence。上方旧版示例仅说明基础字段。比较结论采用[可复算片段](./research-checks.md)，核对图题、正文、离线摘要和图中起止日期。
- `global` 覆盖 [metric.md](./metric.md) 末列的所有常规编号，不带子集。区域模式 `region` 只填非空 `regions` 数组，取这些经济体常规编号。专题模式 `topic` 只填非空 `metrics` 编号数组，按用户的专题确定。CN-INFRAEX 和 CN-TREASURY 只在 topic.metrics 明确选择时计入当期，常规中国 77 项、全球 239 项。全部模式自动检索所有 XA 项。先运行 `python3 "<skill_dir>/scripts/validate_report.py" --catalog`，不可事后删掉难以取数的指标。
- 冻结时按 `asOf` 对应的北京日期划分固定利率制度。2026-11-02 以前 `CN-ON` 不计当期，自该日起 `CN-REPO7` 不计当期。适用的利率仍须核验。非适用的编号不填当期行、不标为当期关键项、不使用 `data-excluded-metric`，在附录说明制度切换。若专题明确选择非当期编号，须以 `history` 行列出对应历史或缺证原因。
- 仅 `US-OIS` 和 `XA-MOVE` 可因公开渠道未取到当期值而剔除。保留冻结计划，附录表外逐项写可见说明，例如 `<p data-excluded-metric="US-OIS">US-OIS 已查公开曲线，仅有平价报价，剔除当期远期路径。</p>`。按实际查询记录来源、时间、原因，不写当期行，不计入分母。保留查到的历史行。有一个有效当期点即保留该项，注明覆盖限制，不能同时声明剔除。被指定为关键项时，缺证仍限制评级。
- `critical` 列出主判断依赖的关键编号，可为空。按[置信度规则](./analysis-framework.md#5-置信度评级标准)填 `flags`（`conflict`、`stale`、`divergent`、`offline-limited`、`partial`、`estimated`；无额外风险填空数组）。**按未四舍五入的完备率评级，完备率 ≥ 80% 时默认高，多项限制并存时取最严格上限**。无图降级、完备率 `< 55%`、缺失 `≥ 2` 项 `critical`、或存在 `conflict`/`offline-limited` 时上限为「低」；`55% ≤ 完备率 < 80%`、缺失 `1` 项 `critical`、或存在 `estimated`/`stale` 时上限为「中」；常规初值（`preliminary`）、合规具名转引（`secondary`）、局部缺口（`partial`）和跨资产背离（`divergent`）不再自动下调置信度。摘要内放唯一 `<p data-confidence="高">全局置信度：高</p>`（降级为中/低时可附一句主要约束）。附录展示分母、实得数、缺失行数和降级依据。
- 每个未剔除的应覆盖编号**恰好一条**当期行。历史序列和初次公布快照另开 `data-role="history"` 行，额外计算分量用 `input`。调查与预期差用 `consensus`、`surprise`。附加行沿用指标编号，各有独立行编号，不增加覆盖率。具体时点与计算见[数据源指南](./data-sources-guide.md)。
- [富途或同花顺认证原始行](./vendor-research.md)限本人，须标 secondary 和 personal-authorized。用 provider、provider-id、provider-value、evidence-sha256 与 series 绑定无凭据链接和同口径数值。保持专项校验。
- 中国按[专用契约](./cn-research.md)绑定授权、调查冻结、分部门口径、合并期及逐笔分量。CN-NEW、CN-USED 各用 70 城等权环比作当期行，同比另作附加行。中国调查 A、B 级可入账，只有 A 级可算预期差。CN-USDCNH 禁止访问 TMA，使用港交所或台湾期交所转发的香港定盘，CUS 到期值仅限历史。公开转引标 `secondary`，定盘用 `data-series="CNHFIX"`，普通离岸即期只能用 `data-role="input" data-series="CNH-SPOT"`，分列时点和来源。中国同比及月度汇总按具体公式允许跨期输入。
- 目录标记的主要发布项有当期值时，须附同编号同统计期的一条或多条调查行，无可靠调查也要登记暂缺。SME、SMA 是独立调查，不占用这些行。[FedWatch 和 OIS](./us-research.md) 分档、分节点入账。FedWatch 采集需要个人用途、授权标记、报价时间或已核富途观测时间、会议日和完整档位清单。OIS 有节点时附录写可见 `data-ois-coverage` 说明实取与缺口。美元净流动性、零售控制组、收益率曲线斜率、跨市场及资金利差、净投放及[全球流动性合计](./data-sources-guide.md#全球流动性合计的输入)须用 `data-source="derived"` 并按公式顺序链接全部分量。
- 欧洲按[欧洲取数契约](./eu-research.md)核对个人授权、初终版、十年期基准券、调查和四项同日利差。EU-DE10、EU-IT10、EU-FR10 若仅核到交易日，填 `data-quote-precision="day"`，省略 `data-quoted`，口径格明确日频与时点限制，仍须核实可得时间。Boursorama 仅对本人两项意法备选标 `secondary` 和 `personal-authorized`。四项欧洲公开事前调查依授权使用时只在 `consensus` 行标此访问类型。
- [全球先行与跨资产](./global-research.md)按来源和用途标授权。GL-BDI 须具名二手，GL-SCFI 须官方综合指数，GL-PMI 须全球制造业原稿。四地合计与两项利差只接受同一期间的完整输入及末项可得时刻。XA-IRON 按[铁矿石日行情](./global-research.md#铁矿石日行情)核对来源链接、相邻交易日证据、持仓快照、合约及当日结算价。
- 日本按[日本研究契约](./jp-research.md)核对 series、区域、季度版本、春斗轮次、调查冻结时刻及派生分量。日本 e-Stat 注册接口限定本人 personal-education，单条原始行仅链接该编号对应的公开统计表详情页，标 personal-authorized。Dashboard 仅用采集器返回的精确公开查询，标 free-anonymous。不得嵌入应用凭据或注册接口请求。日本十项补充须预先冻结，限 input 或 history。七项匿名工作簿先链接原件再链接版本目录。JP-ACTCAPEX 公开表 8 用同版两行 input 复算为 derived history。JP-ETF 的 current 使用相邻两个月末 ETF-BOOK 计算 ETF-BOOK-DECREASE，千日元，计划与实际成交额限 input。日本调查用 data-survey-grade="A" 或 "B"，只有 A 可计算预期差，同一日本日的调查和首发均须 data-exact="true"。日经 225 自动采集用本人 personal-education、personal-authorized、NK225 及东京收盘时刻。
- 按[政策数据契约](./policy-data.md)冻结 `supplements` 和用途。例如 `"supplements":["XA-US5","XA-US30","XA-RVOL"]`。这些编号只可作为 input 或 history，逐项披露，不计核心分母。MPT 还需明确个人或教育用途和可见使用声明。原任务未选的专题不得事后加入。

新委派的行情原始行保留 `data-time-kind`、`data-time-source`，区分 release、observed 和 day，时间证据见[原件协议](./evidence-protocol.md#证据索引与时间)。日末和已见报道仅证明上界，不能用于断言精确事件时刻。派生行保留分量引用。

### 3.3 台账与交互控件

附录使用有稳定 ID 的普通 `<section id="sec-audit" data-section="audit-trail">`，在一级子节点写 `<h2>指标数据与出处核验附录</h2>`。主笔按原样放入披露、筛选控件、表格和参考研报。所有行都保留在 HTML 中，勿预先隐藏、筛除或再包一层折叠标签。将打印按钮置于附录之外，免责声明作为附录的同级元素。

[report.js](../assets/report.js) 在浏览器中把附录增强为原生 `details[data-audit-panel]`，标题、总行数和展开入口组成 `summary`，可用鼠标或键盘开合。附录初始收起，禁用脚本时全部内容仍可读。目录链接到 `#sec-audit` 会展开，关键字或筛选改变时保持展开。链接定位被筛除的分量行时自动解除筛选、滚动并高亮。手动收起再展开保留当前筛选。

附录只有核验表的 `tbody` 存放数据，每行十个独立单元格，固定顺序为编号、经济体、指标名称、统计期、数值、口径说明、状态、发布机构、原始来源、检索时间戳。编号仅用 ASCII 字母、数字、下划线和短横线。渲染时完整闭合表格元素。来源、时间、状态与派生规则遵循[数据源指南](./data-sources-guide.md)。例为结构示意，勿照抄为事实。

```html
<tr id="audit-XA-01" data-audit-row data-status="missing" data-economy="跨资产" data-metric="XA-US2">
  <td>XA-01</td><td>跨资产</td><td>美债 2Y</td><td>2026-12-23</td><td>暂缺</td>
  <td>对应交易日观测尚未核实</td><td>暂缺</td><td>—</td><td>—</td><td>—</td>
</tr>
```

- 非缺失行必须用 `data-released` 标记所用版本的实际可得时间。原始数值须有直接链接和访问类型。免费匿名来源用 `data-access="free-anonymous"`。依赖专项授权的指定编号仅在冻结 `"purpose":"personal-education"` 时使用 `data-access="personal-authorized"`。二手来源同时标 `data-source="secondary"`。禁用 private。除上述欧洲日频例外，延迟行情另写 `data-quoted`，满足报价 ≤ 公开可得 ≤ 截止和检索时间。数字行加 `data-unit`，数值格只放与单位一致的一个十进制数及单位，如 `data-unit="%"` 配 `+2.40%`。水平或比率没有自然单位时使用“点”“倍”等明确口径。文本事件可无单位，值用描述性文字开头，日期放统计期列。统计期使用规范字符串，日度 `YYYY-MM-DD`，月度 `YYYY-MM`，季度 `YYYYQn`。
- 缺失行的第六格写具体原因。附录内 `<p data-missing-disclosure data-missing-count="1">…</p>` 统计所有状态为 missing 的行，包括历史行，说明哪些项暂缺及是否影响置信度（评「高」时可说明占比低且未下调置信度）。正文、筛选菜单或备注提到“暂缺”不改变状态。`#audit-*` 跳转链接仅用于附录派生行第 9 列指向分量行（如 `<a href="#audit-XA-01">[XA-01]</a>`），**严禁在摘要、正文或图注中出现任何 `[编号]` / `#audit-*` 数据脚注**。
- **参考研报与公开文献（`[data-research-refs]`）**：位于 `audit-trail` 内、指标表外，使用 `<div data-research-refs><h3>参考研报与公开文献</h3><ul>...</ul></div>` 列出本次 STEP 2 与 STEP 3 实际参考的公开研报、央行专栏、国际组织报告或智库文章，每篇使用独立的 `li`，附非空可见标题、无凭据及会话参数的公开 HTTP(S) 原文链接、机构、发布时间和核心参考要点。日期写在 `time` 内，`datetime` 与可见文本须相符，例如 `<time datetime="2025-02-06">2025-02-06</time>`。不得晚于 `asOf`，截止日当天须有带时区的具体可得时刻，例如 `<time datetime="2025-02-08T07:30:00+08:00">2025-02-08 07:30 UTC+8</time>`。无合适文献时保留空清单说明，补入首篇时移除 `[data-research-empty]`。文献清单与台账表格分开，研报中可核验的调查及转引按[数据源指南](./data-sources-guide.md#公布前一致预期)入账。
- 以下 ID 是 [交互脚本](../assets/report.js) 的接口。经济体与状态下拉框的第一项均为 `value="all"`，按行属性的实际值补全所有可选择项，经济体用中文全称，状态用英文值。按钮设 `type="button"`，为三个输入控件提供可访问名称。

| 元素 | ID |
| --- | --- |
| 经济体、状态 select | `auditEconomyFilter`、`auditStatusFilter` |
| 关键词 input、重置 button | `auditSearchInput`、`auditResetBtn` |
| 计数 output、打印 button | `auditVisibleCount`、`printReportBtn` |

### 3.4 图表与逐点核对

每个图使用一个 `<figure>`，含图题、自然语言来源机构与统计期副标题（严禁写 `[编号]` 角标）、读图提示和正文引用。一个小型多图面板可以有多个画布。同一图内每个画布都有一个默认隐藏的静态摘要兄弟元素，文案与 JSON 的 `fallbackSummary` 一致。

```html
<div id="rates" data-chart style="height:320px"></div>
<p id="fallback-rates" hidden>两期读数见附录，后一期比前一期高 0.2 个百分点。</p>
```

有图时仅加载一次 `<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>`，置于交互脚本之前。所有图表配置放在唯一的 `<script id="report-chart-data" type="application/json">` 中。以下虚构数值仅演示绑定格式。

```json
{"charts":[{"id":"rates","title":"两期对比","fallbackSummary":"两期读数见附录，后一期比前一期高 0.2 个百分点。","option":{
  "xAxis":{"type":"category","data":["2026-10","2026-11"]},"yAxis":{"type":"value","name":"%"},
  "series":[{"type":"line","data":[
    {"value":2.1,"audit":"US-01","period":"2026-10","unit":"%"},
    {"value":2.3,"audit":"US-02","period":"2026-11","unit":"%"}
  ]}]}}]}
```

- 每个数据点使用上述对象，`audit` 指向行编号，不带 `audit-`。数值、单位、统计期须与该行完全一致。观察日轴用完整统计期。按预测期限作图时，`horizon` 与行的 data-horizon 和预测轴类别一致，period 仍为原观察日。政策调查分档点加 `bucket` 对应 data-bin，事件点加 `window` 对应 data-window。真实缺口仅可用匹配 missing 行的 `value:null`，保留断点，不连线。无有效数值的系列不画。
- 支持 bar、line、scatter、heatmap、radar、sankey、treemap、boxplot、pie 和组合。多维数值按维度给等长的 `value`、`audit`、`period`、`unit` 数组；热力图的前两维是格子索引，仅第三维绑定单个观测。桑基图用 `data` 命名节点、`links` 绑定每条流量。树图逐层绑定。统计量、贡献值、分位、可视化所用衍生值也要先在台账记录并注明计算依据。只使用直接 series 数据，不用 dataset、encode、函数或替换数据的媒体配置。参考[图表手册](./chart-playbook.md)。
- 当没有至少两个可比较的数值时允许无图。已有两个及以上数字但量纲、口径或时间窗无法合理比较时，另填 `notComparable: true` 并在原因中具体解释不兼容之处，人工复核。保留完整范围、缺失行、披露、控件和交互脚本。省略 CDN 与画布，改用 `{"charts":[],"noChartReason":"可核验的数值不足，无法进行图形比较"}`，正文用可见的 `<p data-no-chart>` 原样展示本次真实原因，全局置信度低。不得为过检编造值或放空图。

## 四、交互与打印验收

将 [assets/report.js](../assets/report.js) **原文内联**在两个 JSON 脚本和全部控件之后、`</body>` 之前的 `<script id="report-runtime">` 内，不要引用本地外部文件。脚本处理精确筛选、重置、引用跳转、高亮、逐图降级、组联动、重绘及打印前后保存恢复。为 `.is-highlighted` 设置清晰可见的高亮，保留 `[hidden] { display: none !important; }`。静态摘要独立保存在 HTML 中，即使 JSON 损坏也能显示。

按 [交付规则](./report-workflow.md#技术验收与交付) 对同一 SHA-256 执行 [report_acceptance.py](../scripts/report_acceptance.py) 的四个阶段。先做 `static`，再分别做 `interactive` 和 `visual`。读取本轮视觉结果中的 `overview.jpg` 与 `story.jpg`，检查桌面和手机的折叠标题、行数提示、正文和图表是否裁切，最后用 `review --note` 记录目视结果。需修正时用 `review --reject --note`，保留失败现场。静态校验无法证明来源内容真实、叙述准确或主题范围选择合理。

浏览器交互覆盖初始收起、展开、目标被筛除的引用跳转、断网摘要、在线渲染和实际打印。打印前自动展开并重置筛选，打印后恢复原筛选及折叠状态。交互失败的版本不能签发，截图通过也不例外。旧的已绑定单文件可只读验证，`report_record.py extract` 在工作副本中升级已知旧交互脚本，保留原 HTML。

### 打印样式最低要求

```css
@media print {
  @page { size: A4 portrait; margin: 12mm; }
  body { background: #FFFFFF !important; color: #111827 !important; }
  nav, .no-print, .audit-controls { display: none !important; }
  figure, tr, blockquote { break-inside: avoid; }
  table { break-inside: auto; }
  thead { display: table-header-group; }
  a { color: inherit; text-decoration: none; }
  svg { animation: none !important; transition: none !important; }
}
```

表格在一层普通可滚动容器中呈现，打印时应取消容器的限高、滚动及表头粘滞。禁止把整张附录表设为不可分页。达到 1,000 行时，交互脚本会自动追加 A3 横向、固定十列宽度、8pt、适度内边距和长字换行的专用样式。Chrome 验收优先使用 CSS 指定的纸张。不得缩减证据行数、删去图表或屏蔽打印错误来获得通过。

## 判断与证据绑定

在工作稿中，为摘要每个顶层 `li` 或 `[data-conclusion-item]`、正文每个 `h2` 和摘要或正文内其他标有 `data-core-claim` 的核心判断写入**对读者不可见的** `data-evidence` 属性。列出实际支持该判断的台账**行编号**，以空格分隔，去重且不加 `audit-` 前缀。各行及其递归引用的 `data-inputs` 分量都须存在、非暂缺且依赖关系无环。**摘要、正文与图注严禁出现可见的 `[编号]` 或 `<a href="#audit-...">` 数据脚注**（非旧版归档报告检出即 `[FAIL]`）。

以下结构示例假设 N、Nov、Dec 为就业数据：

```html
<li data-evidence="N Nov Dec">就业增量放缓，企业扩招动能边际降温。</li>
<h2 data-evidence="N Nov Dec">就业增量连续两个月放缓</h2>
```

无图时仍须在摘要或正文中标出至少一条已核实事实，例如 `<p data-core-claim data-evidence="N">本期就业人数继续扩张。</p>`。若没有任何可核实事实，说明阻塞和待核清单，不生成缺乏依据的成品。

按[写入任务信息](./report-workflow.md#写入任务信息)生成候选文件。脚本在 `audit-trail` 开头、指标表外自动插入唯一可见的 `p#report-mandate`，以纯文本展示原问题，并用 `data-task`、`data-scope` 和 `data-content-sha256` 保存任务编号、冻结摘要和内容摘要。不要手写、更改或隐藏该节点。筛选、断网、窄屏和打印时保留原问题，确保它不参与台账计数。
