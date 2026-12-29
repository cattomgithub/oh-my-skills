# 宏观数据源导航与 12 项口径核验清单

本手册配合 [metric.md](./metric.md) 使用，规定 `macroeconomic-report` 的混合取数优先级、各经济体一手官方数据源目录、12 项强制口径核验规则以及标准审计台账格式。

---

## 一、混合取数路由与优先级

按以下顺序逐级取数，不强绑定单一平台：

| 优先级 | 来源类型 | 适用场景 | 审计标注要求 |
| --- | --- | --- | --- |
| P1 | **用户提供材料**（CSV/Excel/PDF/文本/截图） | 用户自带内部研究表、终端导出数据或指定快照 | 在来源格写“用户提供”、文件名或材料别名及工作表/行号/页码/消息定位，记录提供时间；按下文私有来源规则核验，无需公开 URL |
| P2 | **环境已有金融工具 / CLI / MCP** | 当前环境已安装并登录可用的行情、宏观或资讯工具 | 保留接口返回的发布机构与数据日期；无公开原文时按私有来源登记可复核的快照名、工具与记录定位，不用机构首页冒充原始出处 |
| P3 | **联网检索一手官方源** | 默认主力路径，覆盖统计局、央行、财政部、海关等权威发布 | 必须保存直接对应数据的官方公告页/数据库页面 URL 及精确检索时间戳 |
| P4 | **权威二手聚合源交叉核验** | 当一手 PDF/动态页面难以直接解析或需补齐长序列核对时 | 在“发布机构”同时标注原始发布方，URL 填写实际访问页面，口径栏注明“权威聚合源转引，待官方终核” |

> **禁止来源**：无明确出处的自媒体文章、匿名论坛截图、AI 二次汇总且无原始链接的内容。

---

## 二、分板块官方一手数据源目录

### 1. 美国

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 实际 GDP 及分项贡献 | U.S. Bureau of Economic Analysis (BEA) | `https://www.bea.gov/data/gdp/gross-domestic-product` |
| GDPNow 即时预测 | Federal Reserve Bank of Atlanta | `https://www.atlantafed.org/cqer/research/gdpnow` |
| SEP 经济预测摘要、点阵图、联邦基金目标利率 | Federal Reserve Board (FOMC) | `https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm` |
| PCE / 核心 PCE 物价指数 | U.S. Bureau of Economic Analysis (BEA) | `https://www.bea.gov/data/personal-consumption-expenditures-price-index` |
| CPI-U、核心 CPI-U、最终需求 PPI | U.S. Bureau of Labor Statistics (BLS) | `https://www.bls.gov/cpi/`、`https://www.bls.gov/ppi/` |
| 非农就业 (NFP)、平均时薪、JOLTS | U.S. Bureau of Labor Statistics (BLS) | `https://www.bls.gov/ces/`、`https://www.bls.gov/jlt/` |
| 失业率、劳动参与率 | BLS 家庭调查 (CPS) | `https://www.bls.gov/cps/` |
| 初请 / 续请失业金人数 | U.S. Department of Labor (DOL) | `https://www.dol.gov/ui/data.pdf` |
| 零售销售控制组、新屋开工 | U.S. Census Bureau | `https://www.census.gov/retail/`、`https://www.census.gov/construction/nrc/` |
| 美联储总资产 (H.4.1)、ON RRP、TGA | Federal Reserve / FRED / U.S. Treasury | `https://www.federalreserve.gov/releases/h41/`、`https://fred.stlouisfed.org/`、`https://fiscaldata.treasury.gov/` |
| 联邦财政赤字、国债发行 | U.S. Treasury | `https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/` |

### 2. 中国

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| GDP、PMI、工业增加值、固投、房地产、社零、CPI/PPI | 国家统计局 (NBS) | `https://www.stats.gov.cn/sj/` |
| M1/M2、社融规模、人民币贷款、LPR、逆回购操作、降准 | 中国人民银行 (PBOC) | `https://www.pbc.gov.cn/diaochatongjisi/`、`https://www.pbc.gov.cn/zhengcehuobisi/` |
| 财政收支、赤字预算与决算、国债与专项债发行、土地出让 | 财政部 (MOF) | `https://www.mof.gov.cn/zhengwuxinxi/caizhengshuju/` |
| 美元计价进出口及分国别/地区拆分 | 海关总署 (GACC) | `https://www.customs.gov.cn/customs/302249/zfxxgk/2799825/302274/` |

### 3. 欧元区及英国

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 欧元区 GDP、HICP、失业率、零售销售、财政赤字 | Eurostat | `https://ec.europa.eu/eurostat/` |
| 欧洲央行经济预测、DFR/MRO、协商工资、消费者信心 | ECB / European Commission | `https://www.ecb.europa.eu/stats/`、`https://data.ecb.europa.eu/` |
| 德国 GDP 与制造业产出、法国 GDP 与财政赤字 | Destatis / INSEE | `https://www.destatis.de/`、`https://www.insee.fr/` |
| 德、意、法 10 年期国债收益率 | ECB / 各国央行 | `https://data.ecb.europa.eu/`、Bundesbank、Banque de France、Banca d'Italia |
| 英国政策利率、服务业 CPI、常规薪资（不含奖金） | Bank of England / ONS | `https://www.bankofengland.co.uk/`、`https://www.ons.gov.uk/` |

### 4. 日本

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 实际 GDP 及内外需分项 | 内阁府 ESRI | `https://www.esri.cao.go.jp/en/sna/menu.html` |
| 政策利率、经济预测、短观调查 (Tankan)、购债与 ETF 出售 | 日本央行 (BOJ) | `https://www.boj.or.jp/en/` |
| 东京都区部与全国 CPI / 核心 / 核心核心 | 总务省统计局 (MIC) | `https://www.stat.go.jp/english/data/cpi/` |
| 每月勤劳统计（名义与实际工资） | 厚生劳动省 (MHLW) | `https://www.mhlw.go.jp/english/database/db-l/` |
| 春斗加薪幅度（初值/修订/终值） | 日本劳动组合总联合会 (Rengo) | `https://www.jtuc-rengo.or.jp/` |
| 10Y / 30Y 日债收益率、财政赤字、贸易收支 | 日本财务省 (MOF) | `https://www.mof.go.jp/english/` |

### 5. 全球先行指标

| 研究范围 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 韩国出口与半导体出口（前10日/20日/全月） | 韩国关税厅 (KCS) / MOTIE | `https://www.customs.go.kr/`、`https://english.motie.go.kr/` |
| 印度实际 GDP（不变价同比） | MoSPI | `https://www.mospi.gov.in/` |
| 台湾外销订单（含电子产品） | 台湾经济部统计处 (MOEA) | `https://www.moea.gov.tw/` |
| 关税调整事件（公布日 vs 生效日） | USTR / 中国商务部 / 欧委会 | `https://ustr.gov/`、`https://www.mofcom.gov.cn/`、`https://policy.trade.ec.europa.eu/` |

### 6. 跨资产指标

| 资产类别 | 推荐一手源 | 核验要点 |
| --- | --- | --- |
| 2Y / 10Y 美债、10Y TIPS 实际收益率 | U.S. Treasury / FRED | 确认使用同一交易日 CMT（恒定期限）收盘口径 |
| 美日 10Y 国债利差 | U.S. Treasury + MOF Japan | 只取双方均有观测的同一交易日期相减，同时注明两个市场各自的时区与收盘时点。不得跨日填充 |
| USD/JPY、EUR/USD 及交叉汇率 | ECB / FRED / BOJ | 标明报价方向与日期，衍生交叉汇率注明计算公式与基准币种 |

---

## 三、12 项 `metric.md` 特殊口径强制核验清单

生成报告前，逐条核对适用范围内的规则，避免口径误用：

| 序号 | 指标 / 板块 | 常见错误（严禁） | 强制正确处理 |
| --- | --- | --- | --- |
| 1 | **美国美元净流动性** | 拿周三总资产减周五 TGA 或不同日期的 ON RRP | 必须取**同一周三**的 `美联储总资产 − TGA 余额 − ON RRP 中标额`；若某项缺同日值，该周标 `暂缺`。禁止用邻日、周平均或延用上期，换算单位见下文 |
| 2 | **美国非农就业 (NFP)** | 只报总体新增，忽略私人部门与历史修订 | 必须分别列示总体与私人部门新增，并核对**前两个月修订方向和幅度** |
| 3 | **中国 GDP 与价格剪刀差** | 只看实际 GDP 增速，混淆同比/环比 | 区分实际同比与季调环比，计算**同季名义与实际 GDP 同比增速差**；另算 **`PPI 同比 − CPI 同比`** 观察上下游利润分化 |
| 4 | **中国固投 —— 基建口径** | 只列一个“基建投资”数字却不注明是否含水电燃气 | **必须分别跟踪并列示**：① 含电力、热力、燃气及水生产和供应业；② 不含电力、热力、燃气及水生产和供应业 |
| 5 | **中国 M1 / M2 剪刀差** | 直接与 2024 年及以前旧口径 M1 简单拼接不加说明 | 计算 `M1 同比 − M2 同比`；并**强制注明：2025 年 1 月起，M1 纳入个人活期存款和非银行支付机构客户备付金** |
| 6 | **中国逆回购利率与降准** | 把 7 天期与隔夜固定利率混写成同一条政策利率序列 | **7 天期固定利率历史**与 **2026 年 11 月 2 日起的隔夜固定利率**必须**分列展示**；降准按适用机构类别记录幅度，并结合银行净息差观察贷款定价 |
| 7 | **中国社融与人民币贷款** | **用月末贷款余额之差代替当月新增贷款** | 社融区分单月增量、累计增量、月末存量与存量同比，跟踪政府债融资贡献；人民币贷款总额及居民/企业中长期贷款**分别跟踪当月新增与月末余额**，严禁用余额变动代替当月新增 |
| 8 | **欧元区 GDP、HICP 与 ECB 走廊** | 把欧元区季环比当成美式折年率；混用初值/终值 | GDP 注明季调及日历调整后的**非折年环比**；HICP 标明**初值/终值**并拆分能源基数与服务价格；比较**同一生效日**的 `MRO − DFR` 差值 |
| 9 | **欧洲主权利差** | 仅列各国绝对收益率而不算利差 | 分别计算**同日**意债 (BTP) 与法债 (OAT) 相对德债 (Bund) 的 10Y 利差（bp） |
| 10 | **日本 CPI、工资与春斗** | 混淆东京/全国、核心/核心核心，或混用春斗轮次 | 明确区分东京都区部 vs 全国、核心（剔生鲜）vs 核心核心（再剔能源）；工资区分名义与实际；春斗区分基本工资与总薪资，并标注初值/修订值/终值 |
| 11 | **全球先行指标（韩/印/台/关税）** | 忽视韩工作日差异、印度财年错位、台湾接单≠出口 | 韩国对照前 10 日/前 20 日/全月并说明工作日差异；印度对齐财年与自然季度（不变价同比）；台湾区分外销订单与实际出口；关税按经济体与商品类别区分**公布日与生效日** |
| 12 | **跨资产指标** | 只报绝对收益率或忽视汇率基准 | 计算 `10Y − 2Y` 美债名义斜率并结合 `10Y TIPS` 实际利率；`美日 10Y 利差` 取同日数据并联动 `USD/JPY` 评估套息交易风险；注明交叉汇率计算依据 |

---

## 四、时间边界与可复算的口径

- 先锁定报告信息截止时点 `asOf`（含时区）。历史复盘默认使用窗口结束时已经公开的版本，最新报告用本次信息截止时点。取数可以晚于截止时点。每行分别记录统计期、该版实际可得时间 `data-released` 和本次检索时间。数据修订用修订发布时间，不能回填到初值发布日期。行情用该市场收盘/报价时刻，派生项用最晚输入可得时间。历史快照不可证实时标暂缺，不得猜测时分；仅知发布日时可用发布地当日结束作为可得上界并注明，不能据此判断日内先后。用户明确要求事后修订复盘时另设截止时点并标明事后视角，不能混入原时点判断。
- 数值预期差要求可核验的**公布前**具名调查或预测快照、样本/统计口径、时区及冻结时刻。调查、首次公布值的指标、统计期、基准、单位一致。调查行 `data-role="consensus" data-for="US-01"`，`data-released` 为快照实际公开时刻，严格早于 US-01 初次发布，保留调查原链或私有定位。将调查样本与方法记入来源格，口径格与实值保持相同。预期差行 `data-role="surprise" data-inputs="US-01 US-02"` 依次引用实值与调查，计算实值减调查中位数（或标明的均值），百分数之差为百分点。若当前为修订值，另列首次公布的历史行。缺可靠快照、日内时序不明或口径不一时登记预期暂缺，禁算超预期幅度和方向。叙事共识、市场隐含路径、调查预期分开。
- 派生值单列，`data-inputs` 填有序、空格分隔的**行编号**，与结果同统计期。原始分量用当期或历史行，超出范围的计算输入用 `data-role="input"`。自行计算的结果推荐用 `data-source="derived"`，第九格按输入顺序给每个分量一个 `href="#audit-行编号"` 的可点击角标，原始分量各自提供可核验出处。发布机构格注明“自行计算”及源机构，不编造结果链接。缺分量则结果暂缺。所有派生计算保留输入精度。

| 派生编号 | 分量顺序与输出 |
| --- | --- |
| US-NET | US-WALCL 减 US-TGA 再减 US-RRP。分量的 `data-series` 分别填 [WALCL](https://fred.stlouisfed.org/series/WALCL)、[WDTGAL](https://fred.stlouisfed.org/series/WDTGAL)、[RRPONTSYD](https://fred.stlouisfed.org/series/RRPONTSYD) 对应口径代码，直接取等价官方值时另注明真实出处。同一周三时点，禁止 [WTREGEN 周均值](https://fred.stlouisfed.org/series/WTREGEN)。前两项及输出用百万美元，ON RRP 若为十亿美元须乘 1,000，已换算为百万美元的不能重复乘 |
| XA-SLOPE、XA-SPREAD | XA-US10 分别减 XA-US2、XA-JP10。利率用 %，差乘 100 得 bp；只在同一交易日计算，缺一方时该日标暂缺 |
| EU-ITSPREAD、EU-FRSPREAD、EU-CORRIDOR | 同日 EU-IT10 或 EU-FR10 减 EU-DE10，同生效日 EU-MRO 减 EU-DFR。利率用 %，差乘 100 得 bp |
| CN-PRICEGAP、CN-MGAP、CN-GDPGAP | 同月 CN-PPI 减 CN-CPI、CN-M1 减 CN-M2，同季 CN-NOMGDP 减 CN-GDP。输入均为同比 %，输出为百分点 |

## 五、标准审计台账字段规范

STEP 2 采集的每条记录应包含以下 10 个标准字段，直接映射至 HTML 报告审计表与 `scripts/validate_report.py` 校验项：

| 字段 | 示例 | 必填规则 |
| --- | --- | --- |
| `编号` | `US-01`、`CN-08`、`XA-02` | 唯一索引，便于正文 `[来源]` 锚点回溯 |
| `经济体` | `美国` / `中国` / `欧元区` / `英国` / `日本` / `全球先行` / `跨资产` | 与 `metric.md` 板块对应 |
| `指标名称` | `美国美元净流动性（周度代理）` | 简洁规范，复合口径写明子项 |
| `统计期` | `2026-12-23` / `2026-11` / `2026Q3` | 缺失时写 `—` |
| `数值` | `5,820,000 百万美元` / `+2.4%` / `暂缺` | 含单位与正负号 |
| `口径说明` | `同日周三，总资产-TGA-ON RRP`、`季调环比折年` | 特殊口径须明示；缺失时写具体原因，至少 4 字 |
| `状态` | `verified`（已核验）/ `preliminary`（初值）/ `revised`（修订值）/ `missing`（暂缺） | 对应 HTML `data-status` 属性 |
| `发布机构` | `Federal Reserve / U.S. Treasury` | 官方全称或公认缩写 |
| `原始来源` | 可点击 `<a href="https://...">链接文本</a>` | 非缺失公开来源须有真实 `http(s)://` 原文，私有材料填定位信息 |
| `检索时间戳` | `2026-12-29 02:50 UTC+8` | 状态非 `missing` 时必填 `YYYY-MM-DD HH:MM TZ` |

每行十格按上表固定顺序。维度从 [metric.md](./metric.md) 取得，勿额外插列。`data-status` 用英文，状态格显示对应中文。来源类型默认为 public，转引写 `data-source="secondary"`，正文说明影响。私有材料示例为 `data-source="private" data-file="月报.xlsx" data-locator="就业表 B8" data-provided="2026-12-28 09:00 UTC+8"`，来源格展示“用户提供 月报.xlsx 就业表 B8”。内部工具快照可用经授权的材料别名并注明工具和记录编号。禁止泄露绝对路径、凭据或私有链接。记录实际提供时间。若是未公开的自有观测，使用能够证明该版已存在的时刻作为 `data-released`，只有本次提供时间可证时以该时间为界。不得伪造早于提供时刻的公开时间。时间统一用 UTC、Z 或明确偏移（如 UTC+8、+08:00），避免歧义时区。公开链接须人工打开核对指标、期次及口径，离线校验只检查格式和字面地址。

## 独立复核

- B 自行打开获准访问的原始材料，按[审阅规则](./research-review.md)记录实际核验时间、单位、原始版次或链接定位、复算结果和限制。合并同一来源的读取时仍需逐行核对。不要把主笔的摘录、图表一致或有效网址直接当成独立核实。
- 从所有预设关键项出发，加入任何足以改变判断方向、强度、时点、基准情景或评级的依据。沿 `data-inputs` 查到原始分量，包含决定性的历史基准、调查和附加数据。即使 `critical` 为空或当期完备率为 100%，仍要主动发现关键证据。
- 取得同版官方归档或有权访问的同版原始快照时可完成复核。只有转引时注明来源局限，不能声称查到原文。实际版本以 `asOf` 为界，核验操作可以晚于该时点。
- B 无权查阅或无法复访时，记为 unavailable 并说明原因，不凭此断言 A 记录了错误数据。若 A 也无法证明原始数值或同口径冲突无法消解，台账相应项及依赖结果标暂缺，重新评级。正式稿的决定性依据必须实际核实，单纯降低置信度不能弥补证据缺失。
- 有冲突时记录 conflict，保留先前检查结果，纠正或撤回后由 B 复审。私有材料仅传递经授权的内容和必要别名。审阅记录引用行号，不重复内嵌材料原文、私有链接或请求凭据。
