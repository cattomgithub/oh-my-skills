# 宏观数据源导航与 12 项口径核验清单

本手册配合 [metric.md](./metric.md) 使用，规定 `macroeconomic-report` 的混合取数优先级、各经济体一手官方数据源目录、12 项强制口径核验规则以及标准审计台账格式。

---

## 一、混合取数路由与优先级

本人个人研究优先级见[富途和同花顺](./vendor-research.md)。两套官方 CLI 在已有授权下可直接提供已核验数值，原渠道按项补充和回退。无专项授权时优先免费、无账号、无需注册或 API Key 的公开资料。用户已声明的个人研究授权按[中国取数流程](./cn-research.md)、[美国取数流程](./us-research.md)、[欧洲取数流程](./eu-research.md)、[日本取数流程](./jp-research.md)和[全球取数流程](./global-research.md)另行记录，不能推广到其他人或商业用途。除上述渠道外，仅日本采集器可按本人授权使用已配置的 e-Stat API，限 personal-education 和钥匙串中的应用凭据。其他渠道仍不使用登录接口、试用套餐、付费终端、带凭据工具或受限缓存。不得为了取数登录、购买或绕过限制。

1. 原渠道优先发布方的免费公开表格、统计接口和正式公告。使用无登录会话确认具体数值、单位、统计期、版本、许可及实际可得时间。匿名公开行写 `data-access="free-anonymous"`，依赖个人专项授权的行写 `data-access="personal-authorized"`。主笔自检时核对来源与实际用途是否相符。
2. 专项规则允许时，可用符合相同条件的具名转引，标 secondary 并保留原机构和实际引用页。若指定源或同口径证据不可得，登记暂缺。仅 US-OIS、XA-MOVE 可按[专项约定](#美国及相关跨资产的取数约定)剔除。
3. 可用延迟一小时或更长的公开行情，也可采用最新已发布日终值。保留源时区、延迟说明和确切报价时刻 `data-quoted`。欧洲十年期主权基准券只核到日表时按[欧洲日频规则](./eu-research.md#十年期主权债券)处理。以真实公开可得时间 `data-released` 对比截止时间。只有最短延迟说明时，不能把报价时间加最短延迟当成已公开证明。标明实际滞后，不能据延迟数据推断发布后几分钟的反应。
4. [政策与资金市场](./policy-data.md)适用于利率、SEP、政策调查、事件研究和实现波动率。注意区分源数据、研究机构模型和自行计算结果。
5. **公开研报与机构文献边界**：央行货币政策执行报告专栏/工作论文、BIS/IMF/OECD 报告、大行与券商公开发布的宏观研报及权威智库文章，可由 STEP 2 预采摘要（`public_research`）并由 STEP 3 主笔按需补查，用于启发分析框架、提炼市场共识与多空辩题；只引用截至 `asOf` 已公开的版本。观点和分析框架列入文末「参考研报与公开文献」（`[data-research-refs]`），不得充当已公布的实值。同一文献中的可核验数据按原有取数规则处理。符合[公布前一致预期](#公布前一致预期)条件的调查逐源写入十列台账的 `consensus` 行，机构自身预测可单列并标明性质。专项允许的同口径具名转引标 `secondary`，保留原机构与实际链接。

## 二、分板块数据源目录

### 1. 美国

先按[脚本与网页回退流程](./us-research.md)读取。BLS 使用 API v1.0 和新闻稿，修订单查各版新闻稿。Census、美联储理事会先用脚本。失败后打开对应公开网页，核对原文、版本、发布时间与表格。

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
| 零售销售控制组、新屋开工 | U.S. Census Bureau | 分别取 [MARTS 表 1](https://www.census.gov/retail/marts/www/marts_current.pdf) 季调金额自行复算、[住宅建设月报](https://www.census.gov/construction/nrc/) |
| 美联储总资产、TGA、ON RRP | 美联储、纽约联储 | [H.4.1 表 5 周三列](https://www.federalreserve.gov/releases/h41/current/)、[纽约联储逆回购操作结果](https://www.newyorkfed.org/markets/desk-operations/reverse-repo) |
| 联邦财政赤字、国债发行 | U.S. Treasury | [MTS 赤字](https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/)、[季度融资公告示例](https://home.treasury.gov/news/press-releases/sb0675)、[国债拍卖结果](https://www.treasurydirect.gov/auctions/announcements-data-results/announcement-results-press-releases/) |

### 2. 中国

按[中国研究流程](./cn-research.md)匹配来源、期次和发布制度。该流程指定的来源顺序优先于通用规则。运行 `python3 scripts/cn_sources.py --catalog` 查每个编号的入口与处理方式。月报、余额表和增量表分开读取。按任务年份进入统计目录。

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| GDP、PMI、工业增加值、固投、房地产、社零、CPI/PPI | 国家统计局 (NBS) | `https://www.stats.gov.cn/sj/` |
| M1/M2、社融、人民币贷款、LPR、逆回购、降准 | 中国人民银行 (PBOC) | [调查统计司](https://www.pbc.gov.cn/diaochatongjisi/116219/index.html)、[2026 年统计表](https://www.pbc.gov.cn/diaochatongjisi/116219/116319/2026ntjsj/index.html)、[公开市场公告](https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125431/125475/index.html) |
| 财政收支、赤字预算与决算、国债与专项债发行、土地出让 | 财政部 (MOF) | `https://www.mof.gov.cn/zhengwuxinxi/caizhengshuju/` |
| 美元计价进出口及分国别/地区拆分 | 海关总署 (GACC) | [海关月报示例目录](https://www.customs.gov.cn/customs/302249/zfxxgk/fdzdgknr/302274/302277/2026/index.html)，五项先查海关公开表，失败可导入原始 XLS，再查具名公开转引。全国用美元总表当月同比，地区用两年同月美元出口额复算 |

### 3. 欧元区及英国

先按[欧洲取数流程](./eu-research.md)运行 [eu_sources.py](../scripts/eu_sources.py)。使用 Eurostat 同一季度表交叉核对欧元区及德法。德债优先德国央行，意债查 BDS 的 BMK0200，法债查当期 OAT。意法可按本人许可自动采集 Boursorama 对应基准券，记 `secondary` 和 `personal-authorized`。其他同口径具名转引另核许可。普通日频研究可披露仅核到交易日，实际可得时间仍需有据。ECB 协调长期利率是月均值，CNO-TEC 10 是恒定期限指数，均不能代填基准券日值。

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 欧元区 GDP、HICP、失业率、零售销售、财政赤字 | Eurostat | `https://ec.europa.eu/eurostat/` |
| 欧洲央行经济预测、DFR/MRO、协商工资、消费者信心 | ECB / European Commission | `https://www.ecb.europa.eu/stats/`、`https://data.ecb.europa.eu/` |
| 德国 GDP 与制造业产出、法国 GDP 与财政赤字 | Destatis / INSEE | `https://www.destatis.de/`、`https://www.insee.fr/` |
| 德、意、法 10 年期国债收益率 | ECB / 各国央行 | `https://data.ecb.europa.eu/`、Bundesbank、Banque de France、Banca d'Italia |
| 英国政策利率、服务业 CPI、常规薪资（不含奖金） | Bank of England / ONS | `https://www.bankofengland.co.uk/`、`https://www.ons.gov.uk/` |

### 4. 日本

按[日本研究流程](./jp-research.md)用 [jp_sources.py](../scripts/jp_sources.py) 核对全部 30 项及相关跨资产。按[两套统计接口](./jp-research.md#统计接口与发布版本)核对日本统计局 Dashboard、e-Stat 数据库、官方公告与文件。e-Stat 注册接口只引用相应公开统计表，标 personal-authorized。免注册 Dashboard 和公开工作簿标 free-anonymous。日经 225 的私人许可仅用于本人的自动采集、历史、分析和制图。事前调查限具名公开资料。七项补充支持[匿名文件回退](./jp-research.md#七项原始文件回退)。季度结构占比、一般会计收支、公开表 8 剔软件设备投资和 ETF 账面净减少按 [jp_calculate.py](../scripts/jp_calculate.py) 复算。

| 指标类别 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 实际 GDP 及内外需分项 | 内阁府 ESRI | `https://www.esri.cao.go.jp/en/sna/menu.html` |
| 政策利率、经济预测、短观调查 (Tankan)、购债与 ETF 账面变化 | 日本央行 (BOJ) | `https://www.boj.or.jp/en/` |
| 东京都区部与全国 CPI / 核心 / 核心核心 | 总务省统计局 (MIC) | `https://www.stat.go.jp/english/data/cpi/` |
| 每月勤劳统计（名义与实际工资） | 厚生劳动省 (MHLW) | `https://www.mhlw.go.jp/english/database/db-l/` |
| 春斗加薪幅度（初值/修订/终值） | 日本劳动组合总联合会 (Rengo) | `https://www.jtuc-rengo.or.jp/` |
| 10Y / 30Y 日债收益率、财政赤字、贸易收支 | 日本财务省 (MOF) | `https://www.mof.go.jp/english/` |

### 5. 全球先行指标

[全球采集器](../scripts/gl_sources.py)按冻结清单取数。授权和公开回退路径见[全球先行与跨资产流程](./global-research.md)。

| 研究范围 | 官方发布机构 | 推荐站点 / 检索入口 |
| --- | --- | --- |
| 韩国出口与半导体出口（前10日/20日/全月） | 韩国关税厅 (KCS) / MOTIE | `https://www.customs.go.kr/`、`https://english.motir.go.kr/` |
| 印度实际 GDP（不变价同比） | MoSPI | `https://www.mospi.gov.in/` |
| 台湾外销订单（含电子产品） | 台湾经济部统计处 (MOEA) | `https://www.moea.gov.tw/` |
| 关税调整事件（公布日 vs 生效日） | USTR / 中国商务部 / 欧委会 | `https://ustr.gov/`、`https://www.mofcom.gov.cn/`、`https://policy.trade.ec.europa.eu/` |

### 6. 跨资产指标

[跨资产统一采集器](../scripts/xa_sources.py)覆盖常规 22 项。XA-IRON 使用大商所公开日行情，无需 API。重复的日本行情只需采集一次。

| 资产类别 | 推荐一手源 | 核验要点 |
| --- | --- | --- |
| 2Y / 10Y 美债、10Y TIPS 实际收益率 | U.S. Treasury / FRED | 确认使用同一交易日 CMT（恒定期限）收盘口径 |
| 美日 10Y 国债利差 | U.S. Treasury + MOF Japan | 只取双方均有观测的同一交易日期相减，同时注明两个市场各自的时区与收盘时点。不得跨日填充 |
| USD/JPY、EUR/USD 及交叉汇率 | ECB / FRED / BOJ | USD/JPY 优先日银东京 17 时买价，备选 ECB 同日同快照 EURJPY ÷ EURUSD。标明报价方向与时点，分列不同来源 |

### 7. 景气、需求、金融市场与全球流动性取数表

下表按核验编号定位。链接用于找发布方和序列，取数后仍须保存对应统计期的公开公告或查询结果。指数公司、行业协会、交易所和调查机构是各自产品的原始发布方。方法页、产品目录、无指定期次的首页均不能证明某个数值。延迟可接受，付费、登录、地区或历史权限受限时只核对同一序列的合规公开版本，仍无证据就标暂缺。不同指数、替代合约和相近期限不能互相填补。

#### 美国

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| US-ISMMFG US-ISMSVC | [ISM PMI Reports](https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/) | 个人学习研究按期收集 Manufacturing 和 Services 的全部可得数据，含总指数、表中分项、行业与可得历史。总指数各一条当期行，其他数据按下文入账 |
| US-DURABLE | [美国人口普查局 M3 预报](https://www.census.gov/manufacturing/m3/adv/current/index.html) | New orders，全部耐用品，含运输设备 |
| US-IP | [美联储 G.17](https://www.federalreserve.gov/releases/g17/) | Industrial production，Total index |
| US-UMICH US-INF1 US-INF5Y10Y | [密歇根大学 Surveys of Consumers](https://www.sca.isr.umich.edu/) | 先读当月官方摘要的信心指数、未来一年与未来 5 至 10 年通胀预期中位数，缺字段、需历史或复核版本时再尝试[完整数据库](https://data.sca.isr.umich.edu/)。核对初终版及[公开滞后期](https://data.sca.isr.umich.edu/faq.php)，不能把后来终值回填为初值 |
| US-REALPCE US-SAVING | BEA [消费支出](https://www.bea.gov/data/consumer-spending/main)与[个人收入](https://www.bea.gov/data/income-saving/personal-income) | Personal Income and Outlays 月报，Real PCE 与 Personal saving rate |
| US-ADP | [ADP National Employment Report](https://adpemploymentreport.com/Default.aspx) | 个人研究只取正式月报季调私营就业总变动，不用周报代填 |
| US-ECI | [BLS ECI](https://www.bls.gov/eci/) | Civilian workers，Total compensation，三个月变动 |
| US-U6 US-HOURS | BLS 就业报告 [A-15](https://www.bls.gov/news.release/empsit.t15.htm)、[B-2](https://www.bls.gov/news.release/empsit.t18.htm) | 分别取 U-6 季调列、Total private 的平均周工时 |
| US-EXISTING | [NAR 全国成屋销售](https://www.nar.realtor/research-and-statistics/housing-statistics/existing-home-sales)优先，也可核对 [FRED EXHOSLUSM495S](https://fred.stlouisfed.org/data/EXHOSLUSM495S) | 当期、历史均可用其他平台的同口径数据。转引标 secondary，注明原机构 NAR，核对全国、季调折年、总套数、月份及版本，排除挂牌量、价格和待完成销售 |
| US-NEWHOME US-PERMITS | 美国人口普查局[新屋销售](https://www.census.gov/construction/nrs/)、[住宅建设](https://www.census.gov/construction/nrc/) | 分别取 New Houses Sold 与 Units Authorized，勿用开工量替代许可 |
| US-MORTGAGE US-HPI | [Freddie Mac PMMS](https://www.freddiemac.com/pmms)或 [FRED MORTGAGE30US](https://fred.stlouisfed.org/series/MORTGAGE30US)、[FHFA HPI 数据集](https://www.fhfa.gov/data/house-price-index) | 分别取 30-Year Fixed Rate 与 Monthly Purchase-Only HPI |
| US-RESERVES | [美联储 H.4.1 表 1](https://www.federalreserve.gov/releases/h41/current/) | Reserve balances with Federal Reserve Banks，周三列，区别于周平均 |
| US-SOFR US-EFFR | 纽约联储 [SOFR](https://www.newyorkfed.org/markets/reference-rates/sofr)、[EFFR](https://www.newyorkfed.org/markets/reference-rates/effr) | 取基准利率，保留交易日和次日发布信息，核查更正 |
| US-IORB US-M2 | 美联储 [IORB](https://www.federalreserve.gov/monetarypolicy/reserve-balances.htm)、[H.6](https://www.federalreserve.gov/releases/h6/current/) | 分别取实施说明的生效值、月度季调 M2 余额 |
| US-FEDWATCH | 富途目标区间概率，备选 [CME FedWatch](https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool) | 个人研究授权下读取 Current 页下一次会议的 Now 全部区间概率及零概率档，分开报价、可得与检索时间 |
| US-SOFR-EFFR US-SOFR-IORB US-EFFR-IORB | [纽约联储](https://markets.newyorkfed.org/static/docs/markets-api.html)、[美联储实施说明](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) | 三项利差逐项取同一归属日基准，乘 100 得 bp |
| US-SME-PATH US-SME-DIST | [纽约联储 SME](https://www.newyorkfed.org/markets/market-intelligence/survey-of-market-expectations) | 结果 XLSX，调查路径和分档概率分列 |
| US-FOMC-MP1 US-FOMC-MP2 US-FOMC-SHOCK | [旧金山联储 USMPD](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/) | MP1、MP2 取工作簿，综合冲击取第二幅图 CSV |
| EU-ESTR EU-ESTR-DFR | [ECB €STR](https://www.ecb.europa.eu/stats/financial_markets_and_interest_rates/euro_short-term_rate/html/index.en.html) | 交易归属日的 €STR 与 DFR，利差以 bp 记录 |
| EU-SMA-PATH EU-SMA-DIST | [ECB SMA](https://www.ecb.europa.eu/stats/ecb_surveys/sma/html/all-releases.en.html) | 同轮调查政策路径与两次会议的利率变动分布，结果日查历史日历 |
| US-OIS | [DTCC](https://pddata.dtcc.com/)或具名公开研究、市场报价中的美元 SOFR OIS 远期节点 | 允许只有部分节点，接受明确日期或相对远期期限。优先会议间隔，取可核的最近未来节点作当期行，其他区间用 input。区分交易、报价、估值。记录已披露计息约定，缺失注明。不得用平价曲线或期货概率代填 |

OIS 保留来源时区和纽约日期，单位 `%`。按[美国取数流程](./us-research.md)标明 `data-series` 和远期区间，附录展示实取节点和缺失范围。FedWatch 分布不完整时标暂缺，不猜补概率。OIS、MOVE 按下文剔除规则处理。

#### 中国

本用户确认标普全球两份中国 PMI 公开稿、中国货币网和中债指定指标、TMA 香港离岸人民币定盘的个人学习研究许可，含 TMA 自动采集。按[中国研究流程](./cn-research.md)逐条标记实际使用的来源及权限。公开备选与授权原件分开记录，转引须核实原始发布方和口径。

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| CN-TARGET | [国务院公报](https://www.gov.cn/gongbao/)、[政府工作报告全文转载示例](https://www.ln.gov.cn/web/zwgkx/zfgzbg/zyzfgzbg/2026031609022955591/index.shtml) | 查对应年度《政府工作报告》主要预期目标，保留“左右”或区间原文，使用转载时注明原发布方 |
| CN-UR CN-YOUTH | [国家数据](https://data.stats.gov.cn/)、[国家统计局分年龄口径说明](https://www.stats.gov.cn/sj/zxfb/202401/t20240117_1946641.html) | 月度城镇调查失业率与不含在校生的 16 至 24 岁失业率，按制度适用期记录 |
| CN-PRIVMFG CN-PRIVSVC | [S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | 优先脚本直连 China General Manufacturing / Services 两份公开稿，失败逐份回原网页核验，必要时以具名公开转引复核同一总指数。按原公告写财新或 RatingDog 等当期名称，核对更名时的序列连续性 |
| CN-PROFIT CN-INVENTORY CN-CAPACITY | [国家统计局发布库](https://www.stats.gov.cn/sj/zxfb/) | 查“全国规模以上工业企业利润”的利润总额、产成品存货及季度“全国规模以上工业产能利用率”。保留 1 至 2 月合并口径 |
| CN-DR007 CN-R007 | [全国银行间同业拆借中心（中国货币网）](https://www.chinamoney.com.cn/chinese/) | 货币市场 → 质押式回购行情，分别取存款类机构和全市场 7 天加权平均利率。禁止用定盘 FDR007、FR007 代替 |
| CN-NCD | [中债收益率曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 商业银行同业存单到期收益率曲线（AAA）1 年点，记录曲线全称。公开表中的 AAA 商业银行普通债曲线同时包含其他银行债券，不能代替纯同业存单 |
| CN-OMOIN CN-OMOOUT CN-OMO | [人民银行公开市场业务交易公告](https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125431/125475/index.html) | 按当日及前期每笔公告核对实际交割和到期日，考虑节假日顺延。同日常规逆回购跨期限汇总，不含买断式逆回购、MLF、国债买卖。附各笔定位，无公告不推定为零 |
| CN-CGB1 CN-CGB2 CN-CGB3 CN-CGB5 CN-CGB10 CN-CGB30 | [中债国债收益率曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 先用中债脚本。1、3、5、10、30 年点缺失时可查同日[中债公开表](https://yield.chinabond.com.cn/cbweb-cbrc-web/cbrc/showCbrc)，2 年可查[财政部国债曲线](https://yield.chinabond.com.cn/cbweb-czb-web/czb/czbIndex)，注明曲线定义及原始精度。不能用单券成交价代替 |
| CN-MTN3 CN-CREDIT | [中债中短期票据与国债曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 优先中债脚本。AAA 中短期票据与国债 3 年点可回查同日中债公开表，保持估值机构一致 |
| CN-USSPREAD | [中债](https://yield.chinabond.com.cn/cbweb-mn/yield_main)与[美国财政部每日国债利率](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve) | 人民币国债 10 年减美元国债 10 年，双方均有报价的同日计算 |
| CN-FXRES | [国家外汇管理局外汇储备](https://www.safe.gov.cn/safe/whcb/index.html) | 查月末外汇储备规模，注明估值与交易变动的区别 |
| CN-FIX CN-USDCNY | [外汇局中间价日表](https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do)、中国货币网[中间价](https://www.chinamoney.com.cn/chinese/bkccpr/)及[银行间外汇行情](https://www.chinamoney.com.cn/english/mdtqapspt/) | 美元中间价首选外汇局日表，每 100 美元报价除以 100。缺时用中国货币网每美元报价，不重复换算。在岸 USD/CNY 取北京 16:30 收盘 |
| CN-USDCNH | [香港财资市场公会 TMA](https://benchmark.tma.org.hk/benchmark/marketdata)、[基准定义](https://benchmark-api.tma.org.hk/listing/6/listing_file1/Specifications%20of%20Spot%20USDCNY%28HK%29%20Rate.pdf) | 本人授权下先自动采集 USD/CNY(HK) Spot Rate（CNHFIX），失败再查公开网页或行情页。留存报价和实际可得时间。普通 USD/CNH 即期只作补充 |
| CN-CFETS | [中国外汇交易中心人民币汇率指数](https://www.chinamoney.com.cn/chinese/bkrmbidx/) | 取 CFETS 篮子，保留基期和权重版本，区别于 BIS、SDR 篮子 |

#### 欧元区、日本及全球

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| EU-PMIMFG EU-PMISVC | [S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | 本人个人研究授权下查公开新闻稿的制造业总指数与服务业商务活动，保留冠名、调查月及初终版 |
| EU-IP | [Eurostat 产业生产月表 sts_inpr_m](https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en) | 欧元区工业（不含建筑），经季节及日历调整的月环比 |
| EU-TTF | [ICE Endex Dutch TTF Natural Gas Futures](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures) | 按本人 ICE 授权取 TFM 近月结算价和历史。最后交易日后换月，允许来源和使用条件可核的同口径转引 |
| JP-UR | [日本总务省劳动力调查](https://www.stat.go.jp/english/data/roudou/results/month/index.html) | Unemployment rate，季调月值 |
| JP-HHSPEND JP-REALCONS | [日本总务省家计调查](https://www.stat.go.jp/english/data/kakei/156.htm) | Two-or-more-person households，同版消费支出金额与实际同比 |
| JP-IP | [日本经济产业省 IIP](https://www.meti.go.jp/statistics/tyo/iip/result-1.html)、[e-Stat 月报](https://www.e-stat.go.jp/stat-search/files?page=1&layout=dataset&toukei=00550300&tstat=000001022877&cycle=1&tclass1=000001078035&tclass2val=0) | Production 季调指数月变动，核查基年及速报、确报 |
| JP-FXINT | [日本财务省外国為替平衡操作](https://www.mof.go.jp/policy/international_policy/reference/feio/index.html) | 保留每次月报起止日，不能强行改为自然月。季度逐日明细仅在披露后使用，零干预须有公告 |
| GL-PMI | [J.P.Morgan / S&P Global PMI](https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en) | 个人许可与欧元区两项 PMI 相同。按[原稿流程](./global-research.md#全球制造业-pmi-原稿)下载并解读 PDF，核调查月与 UTC 解禁时刻，仅以全球制造业标题指数入账 |
| GL-BDI | [市況研究社](https://www.shikyo.biz/baltic_dry_index.htm)等具名公开二手来源 | 仅限本人获准采集、保存历史、计算与私人制图的 Baltic Dry Index，记发布日、原发布方和转引方 |
| GL-SCFI | [上海航运交易研究所（筹）](https://www.sse.net.cn/index/singleIndex?indexType=scfi) | 本人按许可取 SCFI 综合指数，区分 CCFI 及单条航线美元运价 |
| GL-CBASSETS | [BIS 央行总资产 CBTA](https://data.bis.org/topics/CBTA)、[BIS 批量数据](https://data.bis.org/bulkdownload) | 分别取美国、中国、欧元区、日本央行美元金额，核对频率、断点调整及欧元体系合并范围，禁止再加成员国央行 |
| GL-MONEY | [美联储 H.6](https://www.federalreserve.gov/releases/h6/current/)、[中国人民银行金融统计](https://www.pbc.gov.cn/diaochatongjisi/)、[ECB 货币总量](https://www.ecb.europa.eu/stats/money_credit_banking/monetary_aggregates/html/index.en.html)、[日本银行 Money Stock](https://www.boj.or.jp/en/statistics/money/ms/index.htm)、[BIS 汇率 XRU](https://data.bis.org/topics/XRU) | 用四地月度未季调货币存量和期末汇率按下文折算，分别披露月均或月末属性。不能用 US-M2 季调值或 CN-M2 同比代替 |

#### 股票、商品及风险偏好

金、银、铜均可直接在公开网页、行情页取得，不强制从交易所或基准管理人官网下载。必须能确认下表同一基准、币种、单位、报价日与时点。MOVE 和两项 OAS 允许使用个人研究授权范围内可核验的具名二手来源。金银铜、标普 500、纳斯达克综合、VIX、沪深 300 和恒生指数按本人已确认的个人研究授权采集当期及可用历史，保存、计算与制图只供本人使用。转引标 `secondary`，注明原发布方并链接实际使用页。

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| XA-SP500 XA-NASDAQ | [标普道琼斯指数](https://www.spglobal.com/spdji/en/indices/equity/sp-500/)、[Nasdaq COMP](https://indexes.nasdaqomx.com/Index/Overview/COMP) | S&P 500 及纳斯达克综合指数，区别于纳斯达克 100 |
| XA-CSI300 XA-HSI XA-NIKKEI | [中证指数](https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300)、[恒生指数公司](https://www.hsi.com.hk/en-hk/indexes/all-indexes/index-details/?seriesCode=hsi)、[日本经济新闻社](https://indexes.nikkei.co.jp/en/nkave/index/profile?idx=nk225) | 查 000300、HSI、Nikkei 225 各自价格指数，不使用 ETF、期货或全收益指数代填 |
| XA-GOLD XA-SILVER | [LBMA 贵金属价格](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices)或 [GoldSilver 伦敦日表](https://goldsilver.com/price-charts/historical-london-fix/)，可查[世界黄金协会](https://www.gold.org/goldhub/data/gold-prices)的可见基准数据 | 分别按“LBMA Gold Price PM USD”与“LBMA Silver Price USD”及定价日查行情，保留定价时间与授权版本。核实字段，排除盘中现货价、周均价或其他定盘基准 |
| XA-COPPER | [伦敦金属交易所 LME Official Prices](https://www.lme.com/en/market-data/reports-and-data/lme-official-prices)或 [Westmetall 日表](https://www.westmetall.com/en/markdaten.php?action=table&field=LME_Cu_cash) | LME Copper，Cash Seller & Settlement。转引核对 Cash-Settlement 栏、币种和日期，不取相邻的 3-month 或 stock |
| XA-OIL | [美国能源信息署 EIA](https://www.eia.gov/dnav/pet/hist/rwtcd.htm) | Cushing, OK WTI Spot Price FOB 日表，观察日和可得日分记 |
| XA-IRON | [大商所日行情](http://www.dce.com.cn/dce/channel/list/168.html)、[延时行情](http://www.dce.com.cn/dce/channel/list/162.html) | 仅用延时页交叉核对。从期货日行情取铁矿石 i 系列上一交易日持仓量最大合约（并列选近月）的当日结算价，保留选约及结算快照，不将换月价差解释为当日涨跌 |
| XA-VIX XA-MOVE | [Cboe VIX 历史数据](https://www.cboe.com/tradable-products/vix/vix-historical-data)、[ICE MOVE 定义](https://developer.ice.com/fixed-income-data-services/catalog/ice-data-indices-move-index)、[Investing 日表](https://www.investing.com/indices/ice-bofaml-move-historical-data)、[EODData MOVE](https://www.eoddata.com/stockquote/INDEX/MOVE.htm) | MOVE 仅取公开可查交易日的收盘点位，公开转引标 secondary 并注明 ICE、转引页和观察日，保留不连续的已核实日期 |
| XA-IGOAS XA-HYOAS | ICE Data Indices 经 FRED 发布的 [BAMLC0A0CM](https://fred.stlouisfed.org/series/BAMLC0A0CM) 与 [BAMLH0A0HYM2](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) | 分别为投资级与高收益公司债相对美债基准曲线的 OAS。原单位 % 乘 100 得 bp，已经为 bp 不再换算，仅取研究截止日向前滚动三年，限制下载、输入、图表和统计范围，核对实际可得起点及使用权限 |

#### 美国及相关跨资产的取数约定

1. **个人学习研究**。按已确认的 ISM 授权采集全部可得分项、行业明细和完整历史，允许在私人报告中使用并制图。各分项和行业数值用所属 PMI 编号的 `input` 行，历史总指数用 `history`。保留报告、月份、表名、行列、版本、季调与扩散指数或比例等单位。非数值行业信息同源分组列示。NAR 成屋销售优先官方，可用同口径转引。
2. **FedWatch**。个人研究用 [fedwatch.py](../scripts/fedwatch.py) 先读富途，再以 CME 同会议 Current 补证或整组回退。缺源报价时刻的完整事前观测按[快照规则](./vendor-research.md)留档。按独立档位清单检查完整性和舍入误差。未取得完整分布时在分母内标暂缺。不用调查、SOFR 期权模型、OIS 和事件变化代填。
3. **可剔除范围**。只对 US-OIS、XA-MOVE 逐次查公开渠道。能验证多少就用多少，不插值、不购买、不依赖终端。仅部分节点或日期可用时写明范围与空档，不跨空档连线。只有历史值时保留历史行。没有可用当期值时按[附录约定](./html-report-contract.md#32-取数前锁定范围)说明并剔除相应当期项。OIS 需有可核远期区间或明确远期期限及基准。缺少这些信息的公开平价期限表不能替代。两项均无证据时，不据此判定资产一致或推断政策路径。
4. **国债发行**。US-ISSUE 的主项取财政部 Treasury Announces Marketable Borrowing Estimates 公告回顾段的自然季度实际私人部门持有可交易国债净融资（privately-held net marketable borrowing），按 `YYYYQn`、`十亿美元`、`data-series="NET-MARKETABLE-PRIVATE"` 记账。净偿还记负。未来季度计划、上次预测、现金余额、财政赤字单列，不能覆盖实际值。分析期限供给另取 TreasuryDirect 正式拍卖结果，按发行结算日归月、按 Bills / Notes / Bonds / TIPS / FRN 和期限分组，取公众获配面值，剔除 SOMA 追加，续发只计新增获配。以拍卖日期和 CUSIP 等去重。各月毛发行按[派生行规则](./us-research.md#派生行入账)作为 `input`，不与季度净融资混加。
5. **美债信用利差**。XA-IGOAS、XA-HYOAS 的每个数值均限纽约截止日 D 往前推三年的区间 `(D−3年, D]`，闰日周年无对应日用 2 月 28 日。查询时限制起止日，优先收集窗口内日度走势，用 bp。来源窗口更短时按实际可得日期截断，不补旧值或用窗口外历史比较。仍须遵守原报告时点与来源许可。

#### 公布前一致预期

22 项均允许富途有时序证据的同口径事前快照，必须符合下列地区条件。平台预测与统计机构实值分别留证。

日本 JP-GDP 季调环比首发、JP-CORE 全国剔生鲜同比、JP-RATE 会议政策利率按[日本事前调查](./jp-research.md#公布前一致预期)核实。完整调查为 A 级。样本、方法或冻结时刻不全但能确认首发前已公开的同口径具名调查为 B 级，注明缺项并保留 consensus。只有 A 级允许计算预期差。机构自身预测为 C 级，仅作背景。时序或口径无法核实时保留暂缺调查行，不影响实值。日经指数许可不延伸至调查。

欧元区 GDP、HICP、核心 HICP 和英国 Bank Rate 按[欧洲事前调查](./eu-research.md#公布前一致预期)逐源查机构前瞻、具名媒体调查与保留原始时间的日历。用户确认本人个人学习研究获准采集这四项公开调查。尽可能查 Scotiabank、MNI、Reuters 及带原始时点的其他来源，逐源保留分歧。仅依赖该授权的四项调查行可用 `personal-authorized`，公开匿名证据保留 `free-anonymous`。首发前因时间或版本缺证而无法核实时保留暂缺，不计算预期差。

中国七项为 CN-GDP、CN-PMI、CN-IP、CN-CPI、CN-PPI、CN-RETAIL、CN-EXPORT。按[中国调查核验步骤](./cn-research.md#公布前一致预期)从公开具名调查及机构前瞻逐源取证，保留样本、统计方法、冻结及公开时间，缺证保留暂缺行。实值暂缺时可仅列有可靠日程的待公布预期。

美国以下八项尽可能从公开渠道收集公布前预期。先查既有机构周报，再按统计期、发布时间查其他机构预告、具名媒体调查及有原始时间戳的公开经济日历。逐项记录查找结果。优先有明确日期、页码、统计期与列名的机构周报或公布前调查稿。下列为定位示例，每期重新查找实际对应的原始页面，不能沿用示例数值。

| 编号 | 预期口径 | 公开定位示例 |
| --- | --- | --- |
| US-GDP | 实际季度环比折年率，首发与修订预测分列 | [TD Economics 周报第 4 页](https://economics.td.com/domains/economics.td.com/documents/reports/bottom-line/USBottomLine_20261023.pdf#page=4) |
| US-CPI US-CORECPI | 总体与核心，环比、同比各自对应实值 | [Scotiabank 预告第 9 页](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261204.pdf#page=9) |
| US-COREPCE | 核心 PCE 价格，避免取成总体或实际消费 | [Scotiabank 预告第 9 页](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261218.pdf#page=9) |
| US-NFP US-UR US-ISMMFG US-ISMSVC | 非农人数、失业率、制造业与服务业标题指数 | [TD 第 4 页](https://economics.td.com/domains/economics.td.com/documents/reports/bottom-line/USBottomLine_20261127.pdf#page=4)、[Scotiabank 第 9 页](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261127.pdf#page=9) |

取 Consensus 或 Consensus Forecast 列。BNS 等机构自预测可单列并标明性质，不能冒充市场共识。Latest/Last Period 是前值。公开预期不一致时按来源分行、具名并附原链即可，不择一、不求平均、不自动标记实值冲突。各行分别关联首次公布值，仅按各自来源计算预期差。冻结时刻、样本数或方法未披露则如实注明，不能据此丢弃时序、口径可核实的公开预期。若已知周报日期但无时分，按发布地日末作可得上界；同日时序不能确认则不得计算预期差。事后更新的日历若无原始快照不采信。

`--catalog` 标记的发布项进入范围且有当期值时，附同编号同统计期的 `consensus` 行，无可靠记录也须记暂缺。其他经济体仅采用公开具名调查。当前为修订值时，用同一统计期首发历史行绑定调查；尚未公布时，实际值标暂缺，可用 `data-for` 指向该行，调查行加 `data-scheduled` 标明已核实的未来发布时间并附官方日程，不计算预期差。调查、FedWatch、OIS 独立留档。

---

## 三、12 项 `metric.md` 特殊口径强制核验清单

生成报告前，逐条核对适用范围内的规则，避免口径误用：

| 序号 | 指标 / 板块 | 常见错误（严禁） | 强制正确处理 |
| --- | --- | --- | --- |
| 1 | **美国美元净流动性** | 拿周三总资产减周五 TGA 或不同日期的 ON RRP | 必须取**同一周三**的 `美联储总资产 − TGA 余额 − ON RRP 中标额`；若某项缺同日值，该周标 `暂缺`。禁止用邻日、周平均或延用上期，换算单位见下文 |
| 2 | **美国非农就业 (NFP)** | 只报总体新增，忽略私人部门与历史修订 | 必须分别列示总体与私人部门新增，并核对**前两个月修订方向和幅度** |
| 3 | **中国 GDP 与价格剪刀差** | 只看实际 GDP 增速，混淆同比/环比 | 区分实际同比与季调环比，计算**同季名义与实际 GDP 同比增速差**；另算 **`PPI 同比 − CPI 同比`** 观察上下游利润分化 |
| 4 | **中国固投与住宅** | 把不同基建口径接为一条序列，或用部分城市代替 70 城 | 含与不含电热气水的基建分别追踪，缺项仅在两年可比金额齐备时重建。住宅按新房、二手房分别计算 70 城等权环比及同比 |
| 5 | **中国 M1 / M2 剪刀差** | 直接与 2024 年及以前旧口径 M1 简单拼接不加说明 | 计算 `M1 同比 − M2 同比`；并**强制注明：2025 年 1 月起，M1 纳入个人活期存款和非银行支付机构客户备付金** |
| 6 | **中国逆回购利率与降准** | 把 7 天期与隔夜固定利率混写成同一条政策利率序列 | **7 天期固定利率历史**与 **2026 年 11 月 2 日起的隔夜固定利率**必须**分列展示**；降准按适用机构类别记录幅度，并结合银行净息差观察贷款定价 |
| 7 | **中国社融与人民币贷款** | 月末余额差冒充当月新增贷款 | 社融分列单月增量、月末存量与存量同比，单独核对政府债券净融资。人民币各项贷款、住户及企（事）业单位中长期贷款分别跟踪新增和余额，缺直接披露时仅对可比、精确的年内累计新增做差 |
| 8 | **欧元区 GDP、HICP 与 ECB 走廊** | 把欧元区季环比当成美式折年率；混用初值/终值 | GDP 注明季调及日历调整后的**非折年环比**；HICP 标明**初值/终值**并拆分能源基数与服务价格；以 DFR 为政策锚，核验**同一生效日**的 `MRO − DFR` 差值，差值不变时常规降权 |
| 9 | **欧洲主权利差** | 仅列各国绝对收益率而不算利差 | 分别计算**同日**意债 (BTP) 与法债 (OAT) 相对德债 (Bund) 的 10Y 利差（bp） |
| 10 | **日本 CPI、工资与春斗** | 混淆东京/全国、核心/核心核心，或混用春斗轮次 | 明确区分东京都区部 vs 全国、核心（剔生鲜）vs 核心核心（再剔能源）；工资区分名义与实际；春斗区分基本工资与总薪资，并标注初值/修订值/终值 |
| 11 | **全球先行指标（韩/印/台/关税）** | 忽视韩工作日差异、印度财年错位、台湾接单≠出口 | 韩国对照前 10 日/前 20 日/全月并说明工作日差异；印度对齐财年与自然季度（不变价同比）；台湾区分外销订单与实际出口；关税按经济体与商品类别区分**公布日与生效日** |
| 12 | **跨资产指标** | 只报绝对收益率或混用市场基准 | 计算美债 10Y 减 2Y 斜率并结合 10Y TIPS 实际利率。美日利差与 USD/JPY 联动，注明交叉汇率算法。股指用价格指数，商品注明币种、单位、定价时刻及合约，OAS 统一为 bp。跨时区市场同时列当地观察日与可得时间，休市不补值 |

---

## 四、时间边界与可复算的口径

- 先锁定报告信息截止时点 `asOf`（含时区）。历史复盘默认使用窗口结束时已经公开的版本，最新报告用本次信息截止时点。取数可以晚于截止时点。每行分别记录统计期、该版实际可得时间 `data-released` 和本次检索时间。数据修订用修订发布时间，不能回填到初值发布日期。行情用该市场收盘/报价时刻，派生项用最晚输入可得时间。历史快照不可证实时标暂缺，不得猜测时分；仅知发布日时可用发布地当日结束作为可得上界并注明，不能据此判断日内先后。用户明确要求事后修订复盘时另设截止时点并标明事后视角，不能混入原时点判断。
- 数值预期差要求可核验的**公布前**具名调查或预测快照、统计口径和带时区的可得时刻。美国八项按上文公开取数规定，其他调查同时核实样本及冻结时刻。调查、首次公布值的指标、统计期、基准、单位一致。调查行 `data-role="consensus" data-for="US-01"`，`data-released` 为快照实际公开时刻，严格早于 US-01 初次发布，保留公开调查原链。将调查样本与方法记入来源格，口径格与实值保持相同。预期差行 `data-role="surprise" data-inputs="US-01 US-02"` 依次引用实值与调查，计算实值减该来源公布的对应预期值，按原文注明统计方法，百分数之差为百分点。若当前为修订值，另列首次公布的历史行。缺可靠快照、日内时序不明或口径不一时登记预期暂缺，禁算超预期幅度和方向。叙事共识、市场隐含路径、调查预期分开。
- 派生值单列，`data-inputs` 填有序、空格分隔的**行编号**，除日本 ETF 相邻月末账面净减少、零售环比、SEP 跨版修正、国债月度标售汇总和实现波动率窗口外均与结果同统计期。原始分量用当期或历史行，超出范围的计算输入用 `data-role="input"`。美元净流动性、零售控制组及跨资产派生项必须用 `data-source="derived"`，第九格按输入顺序给每个分量一个 `href="#audit-行编号"` 的可点击角标，原始分量各自提供可核验出处。发布机构格注明“自行计算”及源机构，不编造结果链接。缺分量则结果暂缺。所有派生计算保留输入精度。

| 派生编号 | 分量顺序与输出 |
| --- | --- |
| US-RETAIL | 用同一次 MARTS 发布的本月和上月季调列（含上月修订）。各月依次取零售及餐饮总额、汽车及零件经销商、加油站、建材园艺供应商、餐饮服务及饮酒场所，分别用 TOTAL、AUTO、GAS、BUILDING、FOOD。控制组金额为总额减四项，环比 = (本月金额 − 上月金额) ÷ 上月金额 × 100，最终四舍五入两位，单位 %。按本月五项再上月五项顺序链接 10 个 US-RETAIL 的 `input` 行。各行使用对应 `data-series`、实际所属月份 YYYY-MM、同版发布时间及单位百万美元。不能减各分项增速。 |
| US-SOFR-EFFR、US-SOFR-IORB、US-EFFR-IORB、EU-ESTR-DFR | 按编号先后分别以 SOFR 减 EFFR、SOFR 减 IORB、EFFR 减 IORB、€STR 减 DFR。当日有效的 RATE 水平用 %，差乘 100 得 bp。结果使用最晚输入可得时间 |
| US-NET | US-WALCL 减 US-TGA 再减 US-RRP。分量的 `data-series` 分别填 [WALCL](https://fred.stlouisfed.org/series/WALCL)、[WDTGAL](https://fred.stlouisfed.org/series/WDTGAL)、[RRPONTSYD](https://fred.stlouisfed.org/series/RRPONTSYD) 对应口径代码，直接取等价官方值时另注明真实出处。同一周三时点，禁止 [WTREGEN 周均值](https://fred.stlouisfed.org/series/WTREGEN)。前两项及输出用百万美元，ON RRP 若为十亿美元须乘 1,000，已换算为百万美元的不能重复乘 |
| XA-SLOPE、XA-SPREAD | XA-US10 分别减 XA-US2、XA-JP10。利率用 %，差乘 100 得 bp；只在同一交易日计算，缺一方时该日标暂缺 |
| EU-ITSPREAD、EU-FRSPREAD、EU-CORRIDOR | 同日 EU-IT10 或 EU-FR10 减 EU-DE10，同生效日 EU-MRO 减 EU-DFR。利率用 %，差乘 100 得 bp |
| CN-PRICEGAP、CN-MGAP、CN-GDPGAP | 同月 CN-PPI 减 CN-CPI、CN-M1 减 CN-M2，同季 CN-NOMGDP 减 CN-GDP。输入均为同比 %，输出为百分点 |
| CN-OMO | 同一操作日 CN-OMOIN 减 CN-OMOOUT，分量均为非负数，输入与输出单位为亿元。无一侧发生时须核实为零 |
| CN-CREDIT、CN-USSPREAD | 同日 CN-MTN3 减 CN-CGB3、CN-CGB10 减 XA-US10，利率用 %，差乘 100 得 bp |

日本的 JP-CONS、JP-EQUIP、JP-DEFICIT、JP-ETF 账面净减少及公开文件版 JP-ACTCAPEX 按[日本计算与派生录入](./jp-research.md#计算与派生录入)核对。

中国另按[中国计算与入账规则](./cn-research.md#计算与入账)复核上年同期、累计流量、70 城和逐笔操作。这些输入允许按对应公式跨期，取最晚分量可得时间。

### 全球流动性合计的输入

两项均是固定四地样本的研究代理。取各自最新共同月份 `YYYY-MM`。若四地央行总资产缺乏共同月频且任务允许季频，可统一采用同一季度末存量 `YYYYQn` 并明确披露。指定月频的任务仍须标暂缺。禁止混频、跨期拼接、向前填充、缺项缩小样本或将增速相加。明确月均和月末统计的差异，区分本币数量变化与美元折算影响。

每个分量用所属合计的 `data-metric`、`data-role="input"` 和下列 `data-series` 单列，来源格记录原单位与换算。合计行必须用 `data-source="derived"` 和下列顺序的输入行编号。可得时间取最晚输入时刻，输出单位为 `十亿美元`，只在合计后四舍五入到两位小数。

| 指标 | 分量的 data-series 顺序 | 算法 |
| --- | --- | --- |
| GL-CBASSETS | `US-CB CN-CB EA-CB JP-CB` | BIS 各地美元值统一为十亿美元，四项相加，不重复折汇 |
| GL-MONEY | `US-M2 CN-M2 EA-M3 JP-M2 CNY-PER-USD EUR-PER-USD JPY-PER-USD` | 前四项单位依次为十亿美元、十亿元人民币、十亿欧元、十亿日元。后三项为每美元的本币数量，单位依次写人民币/美元、欧元/美元、日元/美元。美国余额加上其余三项各自除以相应汇率的结果。所有分量必须为正 |

这些 `data-series` 只标识合计内的分量，不替换正式指标编号。即使名称相近，也要按合计所需口径单独核验。按[四地流动性](./global-research.md#四地流动性)补证整版时间，分解相邻完整期的本币变化、固定汇率贡献和央行资产变化，保留原始合计及全部输入。

## 五、标准审计台账字段规范

STEP 2 采集的每条记录应包含以下 10 个标准字段，直接映射至 HTML 报告审计表与 `scripts/validate_report.py` 校验项：

| 字段 | 示例 | 必填规则 |
| --- | --- | --- |
| `编号` | `US-01`、`CN-08`、`XA-02` | 唯一索引，供 `data-evidence`、图表逐点核验和派生行追溯使用 |
| `经济体` | `美国` / `中国` / `欧元区` / `英国` / `日本` / `全球先行` / `跨资产` | 与 `metric.md` 板块对应 |
| `指标名称` | `美国美元净流动性（周度代理）` | 简洁规范，复合口径写明子项 |
| `统计期` | `2026-12-23` / `2026-11` / `2026Q3` | 已知则保留，调查暂缺也须沿用实际值统计期，仅统计期本身未知时写 `—` |
| `数值` | `5,820,000 百万美元` / `+2.4%` / `暂缺` | 含单位与正负号 |
| `口径说明` | `同日周三，总资产-TGA-ON RRP`、`季调环比折年` | 特殊口径须明示；缺失时写具体原因，至少 4 字 |
| `状态` | `verified`（已核验）/ `preliminary`（初值）/ `revised`（修订值）/ `missing`（暂缺） | 对应 HTML `data-status` 属性 |
| `发布机构` | `Federal Reserve / U.S. Treasury` | 官方全称或公认缩写 |
| `原始来源` | 可点击 `<a href="https://...">链接文本</a>` | 非缺失公开来源须有真实 `http(s)://` 原文，禁止受限来源 |
| `检索时间戳` | `2026-12-29 02:50 UTC+8` | 状态非 `missing` 时必填 `YYYY-MM-DD HH:MM TZ` |

每行十格，维度见 [metric.md](./metric.md)。匿名公开原始数据用 `data-access="free-anonymous"`，依赖个人授权时用 `data-access="personal-authorized"`。来源类型默认 public，转引标 secondary。派生结果链接原始行。禁止把密钥、会话、受限下载链接和私有文件写入报告。时区用 UTC、Z 或明确偏移。校验器只能核对声明、来源路径和数据结构，无法证明链接仍免费或可用于本任务。

## 证据自检

- 主笔查阅获准访问的原始材料，核对使用条款、实际可得时间、统计期、单位、口径、原始版次、复算结果和限制。合并同一来源的读取时仍需逐行核对。仅凭采集摘要、图表一致或网址有效无法确认数值准确。
- 从所有预设关键项出发，加入任何足以改变判断方向、强度、时点、基准情景或评级的依据。沿 `data-inputs` 查到原始分量，包含决定性的历史基准、调查和附加数据。即使 `critical` 为空或当期完备率为 100%，仍要主动发现关键证据。
- 取得同版官方归档或有权访问的同版原始快照时可完成复核。只有转引时注明来源局限，不能声称查到原文。实际版本以 `asOf` 为界，核验操作可以晚于该时点。
- 原始数值无法证明或同口径冲突无法消解时，相关行及依赖结果标暂缺，说明原因，发生冲突时在 `flags` 记录 `conflict`。同步收窄或撤回依赖这些行的判断，修订证据绑定、图表与评级。单纯降低置信度不能弥补证据缺失。
