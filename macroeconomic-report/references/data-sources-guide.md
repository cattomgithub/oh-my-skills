# 宏观数据源导航与 12 项口径核验清单

本手册配合 [metric.md](./metric.md) 使用，规定 `macroeconomic-report` 的混合取数优先级、各经济体一手官方数据源目录、12 项强制口径核验规则以及标准审计台账格式。

---

## 一、混合取数路由与优先级

按以下顺序逐级取数，不强绑定单一平台：

| 优先级 | 来源类型 | 适用场景 | 审计标注要求 |
| --- | --- | --- | --- |
| P1 | **用户提供材料**（CSV/Excel/PDF/文本/截图） | 用户自带内部研究表、终端导出数据或指定快照 | 在来源格写“用户提供”、文件名或材料别名及工作表/行号/页码/消息定位，记录提供时间；按下文私有来源规则核验，无需公开 URL |
| P2 | **环境已有金融工具 / CLI / MCP** | 当前环境已安装并登录可用的行情、宏观或资讯工具 | 保留接口返回的发布机构与数据日期；无公开原文时按私有来源登记可复核的快照名、工具与记录定位，不用机构首页冒充原始出处 |
| P3 | **联网检索一手源** | 统计局、央行、财政部、海关及原始调查机构、交易所、指数编制机构 | 必须保存直接对应数据的公告页或数据库查询页 URL 及精确检索时间戳 |
| P4 | **权威二手聚合源交叉核验** | 当一手 PDF/动态页面难以直接解析或需补齐长序列核对时 | 在“发布机构”同时标注原始发布方，URL 填写实际访问页面，口径栏注明“权威聚合源转引，待官方终核” |

> **禁止来源**：无明确出处的自媒体文章、匿名论坛截图、AI 二次汇总且无原始链接的内容。

---

## 二、分板块数据源目录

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

### 7. 景气、需求、金融市场与全球流动性取数表

下表按核验编号定位。链接用于找发布方和序列，取数后仍须保存对应统计期的公告、查询结果或授权快照。指数公司、行业协会、交易所和调查机构是各自产品的原始发布方。方法页、产品目录、无指定期次的首页均不能证明某个数值。付费、延时、地区或历史权限受限时优先核对同一序列的获授权快照，仍无证据就标暂缺。不同指数、替代合约和相近期限不能互相填补。

#### 美国

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| US-ISMMFG US-ISMSVC | [ISM PMI Reports](https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/) | 分别查 Manufacturing 和 Services 月报的标题指数 |
| US-SPMFG US-SPSVC | [S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | US Manufacturing PMI、US Services Business Activity Index，同期 Flash 和 Final 分版 |
| US-DURABLE | [美国人口普查局 M3 预报](https://www.census.gov/manufacturing/m3/adv/current/index.html) | New orders，全部耐用品，含运输设备 |
| US-IP | [美联储 G.17](https://www.federalreserve.gov/releases/g17/) | Industrial production，Total index |
| US-UMICH US-INF1 US-INF5Y10Y | [密歇根大学 Surveys of Consumers](https://www.sca.isr.umich.edu/) | Index of Consumer Sentiment、未来一年及未来 5 至 10 年价格变动预期中位数，核对同版次 |
| US-REALPCE US-SAVING | BEA [消费支出](https://www.bea.gov/data/consumer-spending/main)与[个人收入](https://www.bea.gov/data/income-saving/personal-income) | Personal Income and Outlays 月报，Real PCE 与 Personal saving rate |
| US-ADP | [ADP National Employment Report](https://adpemploymentreport.com/Default.aspx) | 私营就业总变动，区分月报和周度估计 |
| US-ECI | [BLS ECI](https://www.bls.gov/eci/) | Civilian workers，Total compensation，三个月变动 |
| US-U6 US-HOURS | BLS 就业报告 [A-15](https://www.bls.gov/news.release/empsit.t15.htm)、[B-2](https://www.bls.gov/news.release/empsit.t18.htm) | 分别取 U-6 季调列、Total private 的平均周工时 |
| US-EXISTING | [美国全国房地产经纪人协会 NAR](https://www.nar.realtor/research-and-statistics/housing-statistics/existing-home-sales) | Existing-Home Sales，全国总量 |
| US-NEWHOME US-PERMITS | 美国人口普查局[新屋销售](https://www.census.gov/construction/nrs/)、[住宅建设](https://www.census.gov/construction/nrc/) | 分别取 New Houses Sold 与 Units Authorized，勿用开工量替代许可 |
| US-MORTGAGE US-HPI | [Freddie Mac PMMS](https://www.freddiemac.com/pmms)、[FHFA HPI 数据集](https://www.fhfa.gov/data/house-price-index) | 分别取 30-Year Fixed Rate 与 Monthly Purchase-Only HPI |
| US-RESERVES | [美联储 H.4.1 表 1](https://www.federalreserve.gov/releases/h41/current/) | Reserve balances with Federal Reserve Banks，周三列，区别于周平均 |
| US-SOFR US-EFFR | 纽约联储 [SOFR](https://www.newyorkfed.org/markets/reference-rates/sofr)、[EFFR](https://www.newyorkfed.org/markets/reference-rates/effr) | 取基准利率，保留交易日和次日发布信息，核查更正 |
| US-IORB US-M2 | 美联储 [IORB](https://www.federalreserve.gov/monetarypolicy/reserve-balances.htm)、[H.6](https://www.federalreserve.gov/releases/h6/current/) | 分别取实施说明的生效值、月度季调 M2 余额 |
| US-FEDWATCH | [CME FedWatch](https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool) | 指定会议的 30 天联邦基金期货隐含概率分布，保留快照时间、区间和概率，核对总和约为 100% |
| US-OIS | [LSEG IRS/OIS](https://www.lseg.com/en/data-catalogue/fixed-income/derived/ird-composite-interest-rate-swap-irs-overnight-index-swap-ois) 或同基准授权曲线 | 默认 USD SOFR OIS，取可核实的远期曲线节点，首个完整会议间隔为当期行，后续节点作 input。记录曲线版本、起止日、报价时区及计息约定。只有即期互换报价时不得直接当成隐含路径 |

两类定价以纽约当地时间标注快照，单位均为 `%`。FedWatch 各区间共用同一 `data-released` 和会议决议日 `data-meeting="YYYY-MM-DD"`，`data-series` 写目标区间（如 `425-450bp`）。同一快照每个区间仅一行，概率在 0 至 100 之间，合计容差为各行末位半个单位之和。OIS 用 `data-series` 写浮动端（如 `SOFR`），`data-start` 与 `data-end` 写远期起止日（YYYY-MM-DD），满足快照日早于起日、起日早于止日。口径格同步展示这些属性。无法取得完整分布或远期信息时标暂缺，不从单一概率猜补余项。

#### 中国

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| CN-TARGET | [国务院公报](https://www.gov.cn/gongbao/)、[政府工作报告全文转载示例](https://www.moe.gov.cn/jyb_xwfb/xw_zt/moe_357/2026/2026_zt03/baogao/202603/t20260314_1430876.html) | 查对应年度《政府工作报告》主要预期目标，保留“左右”或区间原文，使用转载时注明原发布方 |
| CN-UR CN-YOUTH | [国家数据](https://data.stats.gov.cn/)、[国家统计局分年龄口径说明](https://www.stats.gov.cn/sj/zxfb/202401/t20240117_1946641.html) | 月度城镇调查失业率与不含在校生的 16 至 24 岁失业率，按制度适用期记录 |
| CN-PRIVMFG CN-PRIVSVC | [S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | China General Manufacturing / Services 月报。按原公告写财新或 RatingDog 等当期名称，核对更名时的序列连续性 |
| CN-PROFIT CN-INVENTORY CN-CAPACITY | [国家统计局发布库](https://www.stats.gov.cn/sj/zxfb/) | 查“全国规模以上工业企业利润”的利润总额、产成品存货及季度“全国规模以上工业产能利用率”。保留 1 至 2 月合并口径 |
| CN-DR007 CN-R007 | [全国银行间同业拆借中心（中国货币网）](https://www.chinamoney.com.cn/chinese/) | 货币市场 → 质押式回购行情，分别取存款类机构和全市场 7 天加权平均利率。禁止用定盘 FDR007、FR007 代替 |
| CN-SHIBOR | [中国货币网 Shibor](https://www.chinamoney.com.cn/chinese/bkshibor/) | 表中 3M 报价，年化 % |
| CN-NCD | [中债收益率曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 商业银行同业存单到期收益率曲线（AAA）1 年点，记录曲线全称 |
| CN-OMOIN CN-OMOOUT CN-OMO | [人民银行公开市场业务交易公告](https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125431/125475/index.html) | 按当日及前期每笔公告核对实际交割和到期日，考虑节假日顺延。同日常规逆回购跨期限汇总，不含买断式逆回购、MLF、国债买卖。附各笔定位，无公告不推定为零 |
| CN-CGB1 CN-CGB2 CN-CGB3 CN-CGB5 CN-CGB10 CN-CGB30 | [中债国债收益率曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 到期收益率，同一估值日 1、2、3、5、10、30 年，不能混用即期、远期或单券成交价 |
| CN-MTN3 CN-CREDIT | [中债中短期票据与国债曲线](https://yield.chinabond.com.cn/cbweb-mn/yield_main) | 取 AAA 中短期票据与国债 3 年点，保持估值机构一致 |
| CN-USSPREAD | [中债](https://yield.chinabond.com.cn/cbweb-mn/yield_main)与[美国财政部每日国债利率](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve) | 人民币国债 10 年减美元国债 10 年，双方均有报价的同日计算 |
| CN-FXRES | [国家外汇管理局外汇储备](https://www.safe.gov.cn/safe/whcb/index.html) | 查月末外汇储备规模，注明估值与交易变动的区别 |
| CN-FIX CN-USDCNY | 中国外汇交易中心[中间价](https://www.chinamoney.com.cn/chinese/bkccpr/)与[银行间外汇行情](https://www.chinamoney.com.cn/chinese/) | 分别取美元中间价、在岸 USD/CNY 即期 16:30 北京时间收盘价，区别于夜盘 |
| CN-USDCNH | [香港财资市场公会 TMA](https://benchmark.tma.org.hk/benchmark/marketdata) | Spot USD/CNY (HK) Fixing，离岸定盘，注明香港时间及授权范围，不与在岸收盘视为同步 |
| CN-CFETS | [中国外汇交易中心人民币汇率指数](https://www.chinamoney.com.cn/chinese/bkrmbidx/) | 取 CFETS 篮子，保留基期和权重版本，区别于 BIS、SDR 篮子 |

#### 欧元区、日本及全球

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| EU-PMIMFG EU-PMISVC | [S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | Eurozone Manufacturing PMI 与 Services Business Activity Index，保留当期冠名、初终版 |
| EU-IP | [Eurostat 产业生产月表 sts_inpr_m](https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en) | 欧元区工业（不含建筑），经季节及日历调整的月环比 |
| EU-TTF | [ICE Endex Dutch TTF Natural Gas Futures](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures) | 取尚在交易的最近交割月结算价，合约最后交易日后换月 |
| JP-UR | [日本总务省劳动力调查](https://www.stat.go.jp/english/data/roudou/results/month/index.html) | Unemployment rate，季调月值 |
| JP-HHSPEND JP-REALCONS | [日本总务省家计调查](https://www.stat.go.jp/english/data/kakei/156.htm) | Two-or-more-person households，同版消费支出金额与实际同比 |
| JP-IP | [日本经济产业省 IIP](https://www.meti.go.jp/english/statistics/tyo/iip/index.html) | Production 季调指数月变动，核查基年及速报、确报 |
| JP-FXINT | [日本财务省外国為替平衡操作](https://www.mof.go.jp/policy/international_policy/reference/feio/index.html) | 保留每次月报起止日，不能强行改为自然月。季度逐日明细仅在披露后使用，零干预须有公告 |
| GL-PMI | [J.P.Morgan / S&P Global PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi) | J.P.Morgan Global Manufacturing PMI 月报，标题指数 |
| GL-BDI | [波罗的海交易所干散货指数](https://www.balticexchange.com/en/data-services/market-information0/dry-services.html) | Baltic Dry Index，交易所发布日或同版授权快照 |
| GL-SCFI | [上海航运交易所](https://www.sse.net.cn/index/singleIndex?indexType=scfi) | SCFI 综合指数，区分 CCFI 及单条航线美元运价 |
| GL-CBASSETS | [BIS 央行总资产 CBTA](https://data.bis.org/topics/CBTA)、[BIS 批量数据](https://data.bis.org/bulkdownload) | 分别取美国、中国、欧元区、日本央行美元金额，核对频率、断点调整及欧元体系合并范围，禁止再加成员国央行 |
| GL-MONEY | [美联储 H.6](https://www.federalreserve.gov/releases/h6/current/)、[中国人民银行金融统计](https://www.pbc.gov.cn/diaochatongjisi/)、[ECB 货币总量](https://www.ecb.europa.eu/stats/money_credit_banking/monetary_aggregates/html/index.en.html)、[日本银行 Money Stock](https://www.boj.or.jp/en/statistics/money/ms/index.htm)、[BIS 汇率 XRU](https://data.bis.org/topics/XRU) | 用四地月度未季调货币存量和期末汇率按下文折算，分别披露月均或月末属性。不能用 US-M2 季调值或 CN-M2 同比代替 |

#### 股票、商品及风险偏好

| 核验项 | 发布方与检索入口 | 取数定位 |
| --- | --- | --- |
| XA-SP500 XA-NASDAQ | [标普道琼斯指数](https://www.spglobal.com/spdji/en/indices/equity/sp-500/)、[Nasdaq COMP](https://indexes.nasdaqomx.com/Index/Overview/COMP) | S&P 500 及纳斯达克综合指数，区别于纳斯达克 100 |
| XA-CSI300 XA-HSI XA-NIKKEI | [中证指数](https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300)、[恒生指数公司](https://www.hsi.com.hk/en-hk/indexes/all-indexes/index-details/?seriesCode=hsi)、[日本经济新闻社](https://indexes.nikkei.co.jp/en/nkave/index/profile?idx=nk225) | 查 000300、HSI、Nikkei 225 各自价格指数，不使用 ETF、期货或全收益指数代填 |
| XA-GOLD XA-SILVER | [LBMA 贵金属价格](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices) | 分别查 LBMA Gold Price PM 和 LBMA Silver Price 美元档，保留定价时间与授权版本 |
| XA-COPPER | [伦敦金属交易所 LME Official Prices](https://www.lme.com/en/market-data/reports-and-data/lme-official-prices) | LME Copper，Cash Seller & Settlement，不用三个月期价代替 |
| XA-OIL | [美国能源信息署 EIA](https://www.eia.gov/dnav/pet/hist/rwtcd.htm) | Cushing, OK WTI Spot Price FOB 日表，观察日和可得日分记 |
| XA-IRON | [大连商品交易所](https://www.dce.com.cn/) | 行情数据 → 日行情，取铁矿石 i 系列上一交易日持仓量最大合约（并列选近月）的当日结算价，保留选约及结算快照，不将换月价差解释为当日涨跌 |
| XA-VIX XA-MOVE | [Cboe VIX 历史数据](https://www.cboe.com/tradable-products/vix/vix-historical-data)、[ICE Data Indices MOVE](https://developer.ice.com/fixed-income-data-services/catalog/ice-data-indices-move-index) | 各自现货指数收盘点位。MOVE 等如需授权，使用可复查的同版记录 |
| XA-IGOAS XA-HYOAS | ICE Data Indices 经 FRED 发布的 [BAMLC0A0CM](https://fred.stlouisfed.org/series/BAMLC0A0CM) 与 [BAMLH0A0HYM2](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) | 分别为投资级与高收益公司债相对美债基准曲线的 OAS。原单位 % 乘 100 得 bp，已经为 bp 不再换算，核对历史窗口及使用权限 |

#### 公布前一致预期

`--catalog` 标有“公布前一致预期”的主要发布项，进入本次范围且有当期实际值时，各附一条同统计期的 `consensus` 调查行。亦对任何用于判断预期差的其他发布逐项取证。调查行沿用实际指标编号，不把多个经济体的调查合成一个数。先查用户授权的公布前调查快照，再查 [Reuters Polls / LSEG](https://www.lseg.com/en/data-catalogue/economics/economic-macro-forecasts/reuters-polls-consensus) 等具名经济学家调查或有明确时间和方法的原始调查稿。产品介绍、事后改写的经济日历和央行预测均不能作为调查快照。

记录调查机构、对象与样本量、冻结时刻、统计方法和同版定位。按第四节绑定首发，当前为修订值时另列同一统计期的首发历史行。缺合格调查或首发版本时，仍保留对应指标与统计期的调查行，标暂缺并说明原因。FedWatch、OIS 和调查预期分开核验，前两者分别为期货隐含概率和互换定价，均不能代替调查。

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
| 12 | **跨资产指标** | 只报绝对收益率或混用市场基准 | 计算美债 10Y 减 2Y 斜率并结合 10Y TIPS 实际利率。美日利差与 USD/JPY 联动，注明交叉汇率算法。股指用价格指数，商品注明币种、单位、定价时刻及合约，OAS 统一为 bp。跨时区市场同时列当地观察日与可得时间，休市不补值 |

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
| CN-OMO | 同一操作日 CN-OMOIN 减 CN-OMOOUT，分量均为非负数，输入与输出单位为亿元。无一侧发生时须核实为零 |
| CN-CREDIT、CN-USSPREAD | 同日 CN-MTN3 减 CN-CGB3、CN-CGB10 减 XA-US10，利率用 %，差乘 100 得 bp |

### 全球流动性合计的输入

两项均是固定四地样本的研究代理。取各自最新共同月份 `YYYY-MM`。若四地央行总资产缺乏共同月频且任务允许季频，可统一采用同一季度末存量 `YYYYQn` 并明确披露。指定月频的任务仍须标暂缺。禁止混频、跨期拼接、向前填充、缺项缩小样本或将增速相加。明确月均和月末统计的差异，区分本币数量变化与美元折算影响。

每个分量用所属合计的 `data-metric`、`data-role="input"` 和下列 `data-series` 单列，来源格记录原单位与换算。合计行必须用 `data-source="derived"` 和下列顺序的输入行编号。可得时间取最晚输入时刻，输出单位为 `十亿美元`，只在合计后四舍五入到两位小数。

| 指标 | 分量的 data-series 顺序 | 算法 |
| --- | --- | --- |
| GL-CBASSETS | `US-CB CN-CB EA-CB JP-CB` | BIS 各地美元值统一为十亿美元，四项相加，不重复折汇 |
| GL-MONEY | `US-M2 CN-M2 EA-M3 JP-M2 CNY-PER-USD EUR-PER-USD JPY-PER-USD` | 前四项单位依次为十亿美元、十亿元人民币、十亿欧元、十亿日元。后三项为每美元的本币数量，单位依次写人民币/美元、欧元/美元、日元/美元。美国余额加上其余三项各自除以相应汇率的结果。所有分量必须为正 |

这些 `data-series` 只标识合计内的分量，不替换正式指标编号。即使名称相近，也要按合计所需口径单独核验。

## 五、标准审计台账字段规范

STEP 2 采集的每条记录应包含以下 10 个标准字段，直接映射至 HTML 报告审计表与 `scripts/validate_report.py` 校验项：

| 字段 | 示例 | 必填规则 |
| --- | --- | --- |
| `编号` | `US-01`、`CN-08`、`XA-02` | 唯一索引，便于正文 `[来源]` 锚点回溯 |
| `经济体` | `美国` / `中国` / `欧元区` / `英国` / `日本` / `全球先行` / `跨资产` | 与 `metric.md` 板块对应 |
| `指标名称` | `美国美元净流动性（周度代理）` | 简洁规范，复合口径写明子项 |
| `统计期` | `2026-12-23` / `2026-11` / `2026Q3` | 已知则保留，调查暂缺也须沿用实际值统计期，仅统计期本身未知时写 `—` |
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
