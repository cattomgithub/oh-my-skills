# 全球先行与跨资产取数

## 使用范围

按[指标目录](./metric.md#全球先行指标)和[来源指南](./data-sources-guide.md)冻结任务。本用户在 2026-12-30 确认下列许可用于个人非商业学习。现有许可包括可用的公开历史采集、个人保存、计算、私人报告及图表。本人另授权[富途和同花顺指定项目](./vendor-research.md)使用已有认证。优先级以该表为准，以下原渠道作补充和回退。范围仅限本人，不公开展示、分发或借用登录凭据。本人使用时冻结 `purpose="personal-education"`。其他使用者不继承。没有专项用途时，采集器仍处理无须这些授权的公开统计和派生项。

- 全球 BDI 的许可限公开具名二手来源，SCFI 限官方综合点位，全球制造业 PMI 与本人已有的两项欧元区 PMI 授权范围一致，优先查官方新闻稿。无须订购完整数据库。
- 金、银、铜用下表同基准行情。标普 500、纳斯达克综合、VIX、沪深 300 和恒生指数均按本人在相应来源获准的范围使用。日经 225、MOVE、两项 ICE BofA OAS 延续[日本](./jp-research.md#相关行情与全球分量)和[美国](./us-research.md#用途与来源)原有条款。
- XA-IRON 先取大商所免登录公开日表，同花顺金融数据 API 为备选。证据不全时保留当期缺失和原因。仅 XA-MOVE 在核实查无当期公开值后可按[规则](./data-sources-guide.md#美国及相关跨资产的取数约定)说明并剔除。
- 依赖许可的原始行用 `access=personal-authorized`。与来源类型分开，具名转引用 `source_type=secondary`，列明发布方、转引方和实际取值网址。普通匿名原件用 `free-anonymous`。复算行用 `derived`，只链接分量，不带原始访问标签。校验器检查范围、来源、序列和单位。申请入口、付费终端或其他同名产品都不在本授权范围内。

## 调用和回读

个人研究同时运行 vendor_sources.py。富途可补韩国全月出口和台湾外销订单。新闻只查发布线索。跨资产默认先查富途五项和同花顺沪深 300，原渠道仍可用 --no-vendors 核对。冻结 XA-RVOL 后在 realized_volatility 读取五个股指附加候选。

在技能目录用已具备依赖的 Python。HTML、CSV、XML 和公开 API 无须注册。解析全球新闻稿 PDF 用 `pypdf`，需要动态页面时使用可选 Python `playwright` 和本机 Chrome，无用户配置、无登录。CLI 在标准输出写 JSON。正式任务读取已冻结的 manifest，不能覆写用途、截止时间或扩大范围。

```sh
python3 -B scripts/xa_sources.py --manifest "$manifest" --periods 23 --no-browser
python3 -B scripts/gl_sources.py --manifest "$manifest" --periods 3
```

所有任务运行 [xa_sources.py](../scripts/xa_sources.py)。仅在范围含 GL 时运行 [gl_sources.py](../scripts/gl_sources.py)。期数按问题所需调节，示例 23 个交易日不代表所有市场的自然月。单独诊断时可选 `--catalog`、`--metrics`、带时区的 `--as-of`、`--purpose` 和 `--periods`。两者均支持重复 `--file URL FILE` 指定确切来源及其原件，`--offline` 禁止网络及浏览器。全球采集可用重复 `--url URL` 定位已经发现的官方原稿，跨资产用 `--no-browser` 禁用自动浏览器。不要将网页中的脚本、宏、请求凭据或登录缓存作为数据。

按[浏览器补证](./codex-data-pipeline.md#浏览器补证)单独执行动态来源命令，macOS 先申请审核。XA-IRON 单独核对大商所，即使非浏览器首轮已返回同花顺备选也不能跳过。下例要求冻结对应个人研究指标，第三条离线回读在工作区沙箱内运行。

```sh
python3 -B scripts/gl_sources.py --manifest "$manifest" --browser --metrics GL-PMI
python3 -B scripts/xa_sources.py --manifest "$manifest" --no-vendors --metrics XA-CSI300 XA-HSI --periods 23
python3 -B scripts/gl_sources.py --manifest "$manifest" --metrics GL-PMI --periods 1 --offline --file "$permalink" "$pdf"
```

1. 仅在 `candidate_only` 结果中选择能够回查原件的行。核 `requested`、`rows`、`missing`、`evidence`、`issues`、`attempts`、`browser_tasks`。退出码 2 提示仍需复核或参数不合法，先看是否存在完整 JSON。即使 `missing` 为空，也须检查时间、最新一期和覆盖缺口。历史零散时核交易日和版本，不能插值。
2. 浏览器未装或直连失败时，采集模型依据返回的入口和检索词，用公开网页工具查原始公告。遇登录、验证码或拒绝即停止该路径。可将合规取得的公开原件或页面可见文本保存在任务 evidence 下，用原稿 URL 回读。在报告中只列实际来源。不能将目录、搜索摘要、文件路径或浏览器快照哈希当作数值证据。
3. 分清统计期、报价时刻 `quoted`、版本可得时刻 `released` 和检索时间 `retrieved`。程序按可验证的时间过滤。只有日级版本信息的时间上界（`precision=day`）只用于筛选，不能当作精确发布时刻。未确定可得时刻的候选需查原件及发布日历，不得用检索时刻或常规延迟代替。早于原版发布的历史复盘不可使用后来修订值。仍缺证据时登记暂缺。
4. 采集脚本输出是中间结果。按[交接规程](./codex-data-pipeline.md)补全十列台账，`series` 等按 schema 写入 `extra_attrs`。合并多个批次后统一重编号，重建 `inputs` 及 `#audit-` 链接。跨资产同市场同序列同日只保留一份可比观测，日债区域编号与 XA 编号按要求分别入账。

## 正文取舍

两套采集器的 `research` 和 `validate_report.py --catalog` 标出下列取舍。全球常规研报仍核对 12 项 GL 和 22 项 XA。仅调整正文、图表和预处理重点，不减少采集、关键项、附录或完备率分母。专题明确涉及、数据出现重要背离或足以推翻判断时展开。

| 常规降权的 6 项 | 何时使用 |
|---|---|
| GL-KR10 | 月初用前 10 日作预警。同月前 20 日公布后重点看前 20 日，月报发布后看全月及半导体。工作日错位、临时抢运时拆开比较，嵌套窗口不重复计证。 |
| GL-INDIA | 用实际 GDP 确认印度内需，在新兴市场分化专题展开，避免据上季度数据判断当月全球制造业拐点。 |
| GL-MONEY | 原始美元合计放附录。优先比较固定汇率变化、各地本币增速和汇率贡献。 |
| GL-CBASSETS | 原始美元合计放附录。扩缩表和紧急投放时解释分央行贡献、资产结构及政策工具，区分总资产和可用流动性。 |
| XA-NASDAQ | 标普 500 为美股大盘基准。纳综与其同向时合并解释，成长风格、集中度或实际利率敏感度变化时看相对表现。 |
| XA-SILVER | 常规避险与工业需求分别参考黄金、铜。金银分化、光伏用银、库存和矿端冲击时展开。 |

**另外 3 项专题优先。** GL-BDI 用于干散货、铁矿煤炭和运力周期。GL-SCFI 用于上海出口抢运、集装箱运力、绕航与物流成本。XA-IRON 用于中国地产、基建、钢铁和补库。三者只在相应专题或提供关键反证时重点展开。运价需结合运力和航线，铁矿石需结合库存和换月。

有两期以上可比数据时核对 `comparisons`。每组的 `row_ids` 只指向本批候选，写入 `preprocessing.spreads_and_divergences` 前，先复核截止时间、初修版和口径，再绑定全部正式证据行。比较结果不新增当期编号或覆盖率，也不能冒充单项原值、作为未绑定的图表点。

## 全球先行的 12 个编号

| 编号 | 首选材料与核对方式 |
|---|---|
| GL-KR10、GL-KR20、GL-KREXPORT | 韩国关税厅月内及全月出口公告，亦可用[韩国政策简报](https://www.korea.kr/)转载的关税厅原文。原始出口同比与日均同比分列，核对两年的工作日数，初值与终值分开。同月同版冲突不覆盖。 |
| GL-KRCHIP | [产业通商部门](https://english.motir.go.kr/eng/article/EATCLdfa319ada)月报的全月半导体出口同比。总出口、ICT、非半导体及目的地数据不得代填。 |
| GL-INDIA | [MoSPI](https://www.mospi.gov.in/latest-releases) 英文 Quarterly Estimates 季报，不变价 GDP 同比。保留财年，财年 Q1 对应起始年自然 Q2，Q4 对应下一年自然 Q1。 |
| GL-TWORDERS | [经济部统计处](https://www.moea.gov.tw/Mns/dos_e/home/Home.aspx) Export Orders 的美元总额同比，优先月报 Table 3 并核电子产品。分清新台币、美元、当月和累计。 |
| GL-TARIFF | [中国财政部](https://gss.mof.gov.cn/gzdt/zhengcefabu/)、[USTR](https://ustr.gov/issue-areas/presidential-tariff-actions)、[欧委会](https://policy.trade.ec.europa.eu/news_en)逐经济体核公告和附件，公布日和生效日分列。见下方回读流程。 |
| GL-PMI | 从[英文发布目录](https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en)下载 JPMorgan Global Manufacturing PMI 官方新闻稿 PDF，核调查月、UTC 解禁时刻与标题总指数，序列 `JPM-GLOBAL-MFG`，单位点。 |
| GL-BDI | [市況研究社](https://www.shikyo.biz/baltic_dry_index.htm)和 [Investing 日表](https://www.investing.com/indices/baltic-dry-historical-data)的 Baltic Dry Index 综合点位。序列 `BDI`，按实际发布日、点入账。 |
| GL-SCFI | [上海航运交易研究所（筹）](https://www.sse.net.cn/index/singleIndex?indexType=scfi)本期和上期综合指数，序列 `SCFI`，按周发布日、点入账。历史查询要求登录时停用该路径。不得改用 CCFI、SCFIS 或航线美元价。 |
| GL-CBASSETS、GL-MONEY | 见下方四地复算。 |

### 目录回退

韩国、印度、台湾的动态目录无法提取链接时，按 `browser_tasks` 中的 `search` 在对应发布方核对标题、统计期和版本。把已核对的公开永久链接逐行放入 UTF-8 文本，最多 48 条。用 `--release-list FILE` 补采，可与 `--file URL FILE` 配合，编号、域名和授权范围仍受冻结清单约束。仅在发现的链接确为统计原稿时使用，不填写搜索页和临时跳转。网页限流或拒绝时停止该路径，允许用公开网页工具读到的原文或附件，按原网址 `--offline --file URL FILE` 回读。离线模式不传链接清单。

韩国月内两项检查工作日与未调整出口增速。全月同时查产业部门初值和关税厅终值，按同版比较。台湾外销订单应另查英文月报 Table 3 的 U.S. Million、Total 和 Electronic Products 行，保留与新闻稿各自的来源和版次。不得将新闻稿发布时间直接移植至另一个 PDF。

### 全球制造业 PMI 原稿

使用 `--browser --pmi-dir "$tmp/evidence"` 时，目录和原稿共用同一隔离标签。目录命中后点击对应条目的 View More。若在新标签直接显示 PDF，按原始永久链接导出文件。浏览器触发下载时，读取下载的 PDF。即使没有可预览的网页，也要检查下载结果。保留该条目的 `/Public/Home/PressRelease/` 官方永久链接。直连失败时可用正常浏览器公开下载的原稿或用户提供的同稿回读，勿把目录、下载路径或阅读器内部地址写入台账。

本人已授权且冻结 GL-PMI 时，在线命令加 `--pmi-dir "$tmp/evidence"`，将通过口径和截止时间检查的 PDF 按发布编号保存在本任务的证据目录，供浏览器关闭后阅读。核对 `evidence` 的 `retained_pdf` 和文件摘要，同名异版不覆盖。

原始文件名为 32 位十六进制发布编号时，用 `--pmi-pdf` 回读，可重复传入多份。由文件名匹配的链接还须与目录原链接核对，文件名本身不能证明来源。改名文件用 `--file "$permalink" "$pdf"`。正式任务用冻结清单，独立诊断改用 `--purpose personal-education` 和带时区的截止时刻。

```sh
python3 -B scripts/gl_sources.py --manifest "$manifest" --metrics GL-PMI --periods 1 \
  --offline --pmi-pdf "$pdf"
```

核对 PDF 第一页标题、调查月、禁发截止、摘要和正文总指数。结合原稿解读新订单、出口订单、产出、就业、交货时间和价格。区分扩张与扩张放缓，结合交货延迟和投入成本判断供给约束。分项只有方向时仅作定性解释。禁止用产出指数、年内平均、上月值、综合 PMI、地区数据或图形位置代替当月总指数。截止前尚未解禁的原稿不得入账。

### 关税事件与运价历史

- 关税先查 `tariff_review` 的 `directories`、`unscanned` 和 `pending`。对照命中与查阅数量，必要时继续翻查目录，逐一打开待核公告和官方附件。核准商品、税目、税率、原产地、豁免和各阶段生效时间，区分落款与公开时间。存在未核实的更新、同日或日期不明公告时，`blocked_current` 提示不能把旧记录当当期。离线仅检查所给材料，未查到不能推断没有调整。
- 按原公告 URL 用 `--file URL FILE` 回读 UTF-8 CSV。每个商品和生效阶段一行，表头 `economy,product,announced,effective,measure`。经济体为 CN、US 或 EU，日期为 YYYY-MM-DD。可追加 `released` 或 `released,attachment`，前者用带时区的实际公开时刻，后者为该经济体官方附件链接。对照原件核实后再合并全部相关公告。尚未实施时只列已宣布，日内有明确生效时刻时按该时刻判定。
- SCFI 先用公开的两期综合值。补历史可重复传 `--scfi-snapshot FILE` 回读此前保存的官方单期 HTML，或以 `--file https://www.sse.net.cn/index/scfilist FILE` 回读已核的官方 `date,SCFI` 历史 CSV。查 `scfi_history.periods` 和 `gaps`，超过一周的间隔核发布日历。同日冲突须回查，缺期不插值。

### 四地流动性

由 [gl_liquidity.py](../scripts/gl_liquidity.py)采集和复算，按[分量顺序与单位](./data-sources-guide.md#全球流动性合计的输入)保留全部 input，取最新共同月。缺项时可保存已有分量，禁止对缺项月份生成合计。合计为十亿美元，最后一步四舍五入到两位，可得时间取最后一个分量。只有欧美日中四地，不能当作世界全覆盖数据。

- 央行资产取 [BIS CBTA](https://data.bis.org/topics/CBTA) 同频、断点调整的美元金额。美国为 `M.US.B.XDC.USD.B`，中、欧、日为 `M.{CN,XM,JP}.B.USD._Z.B`。核对数量级，不重复换汇或叠加欧元区成员国。只有任务允许且没有共同月时才能加 `--allow-quarterly` 统一取季末。
- 货币代理取[美国 H.6](https://www.federalreserve.gov/releases/h6/current/)未季调 M2，可用 [FRED M2NS](https://fred.stlouisfed.org/data/M2NS.txt)同序列转引。[人民银行](https://www.pbc.gov.cn/diaochatongjisi/116219/index.html)取货币供应量工作簿或金融统计报告的 M2 余额。[ECB](https://data-api.ecb.europa.eu/service/data/BSI/M.U2.N.V.M30.X.1.U2.2300.Z01.E?format=csvdata)取未季调 M3 余额。[日银](https://www.boj.or.jp/en/statistics/money/ms/index.htm)取 MD02 的 MAM1NAM2M2MO 或月报。美日月均与中国、欧元区月末分列。用 [BIS XRU](https://data.bis.org/topics/XRU) 月末每美元本币数分别除人民币、欧元、日元余额后加上美国余额，注明汇率影响。
- `liquidity_coverage` 列示最后共同期、各分量末期、缺项和待核时刻。对照实际工作簿或数据文件的发布页，确认整份文件的版次与公开时刻后，可传 `--liquidity-times FILE`，UTF-8 CSV 表头为 `source,sha256,released`。依次填原始公开 URL、`evidence` 中该文件的完整摘要和带时区的真实可得时间。源文件更新后须重新核实，离线可用 `--file` 指定对应版次。不得把当前版的时间当作历史月份的首发时刻。
- `--periods` 至少为 2 且最近完整期与相邻前期输入齐备时，`comparisons` 返回用原始精度计算的 `change_pct` 及四地 `contributions_pp`。央行按各地美元增量除以上期总额。货币先用上月末汇率折算本月余额，给出 `local_change_pct`、固定汇率环比 `fixed_fx_change_pct` 与各地固定汇率贡献。实际环比减固定汇率环比为汇率贡献 `fx_pp`。增速单位为 %，贡献单位为百分点，均在末步保留四位。禁止跨缺期比较或把美元折算变化直接解释为政策松紧。

## 跨资产的 22 个编号

| 编号 | 采集和复核 |
|---|---|
| XA-US2、XA-US10、XA-TIPS | 美国财政部 XML 名义曲线 BC_2YEAR、BC_10YEAR 及实际曲线 TC_10YEAR，单位 %。 |
| XA-JP10、XA-NIKKEI、XA-USDJPY | 复用[日本市场读取器](../scripts/jp_sources.py)，不启动 e-Stat。日债核下一营业日发布，日经取 NK225 收盘，美元兑日元首选日银东京 17 时买价。缺日才取 ECB 同快照 EURJPY 除以 EURUSD，保留两个带相同报价时间的 input。 |
| XA-SLOPE、XA-SPREAD | [美债 10Y 减 2Y、美债 10Y 减日债 10Y](../scripts/us_calculate.py)，按同一交易日期复算，百分数差乘 100 得 bp。异地收盘时间分列，休市不补值。 |
| XA-EURUSD | ECB 欧元参考汇率美元列，美元/欧元，90 日表不足查历史表。 |
| XA-SP500、XA-NASDAQ、XA-VIX | FRED SP500、NASDAQCOM 价格指数收盘，VIX 优先 [Cboe 官方日表](https://www.cboe.com/tradable-products/vix/vix-historical-data)，回退 FRED VIXCLS。授权行 series 为 SP500、NASDAQCOM、VIXCLS，单位点。FRED 链接须对应具体序列，保留可得范围。 |
| XA-CSI300、XA-HSI | [中证](https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300)与[恒指](https://www.hsi.com.hk/en-hk/indexes/all-indexes/index-details/?seriesCode=hsi)官网动态面板，序列 000300、HSI，单位点。检查更新时间、涨跌与昨收。历史取官网一年图中明确标注日期和点位的提示框。恒指允许按下方收市面板规则补前一交易日，不从图形位置反推。可用原页面文本或已核收盘 CSV `series,date,close` 回读，特殊交易时段另查。 |
| XA-GOLD、XA-SILVER | [GoldSilver](https://goldsilver.com/price-charts/historical-london-fix/) 的 Gold PM、Silver (Noon)，序列 LBMA-GOLD-PM-USD、LBMA-SILVER-USD，美元/金衡盎司。伦敦下午和中午拍卖时刻不能直接当作成交发布时刻，未公布时跳过。 |
| XA-COPPER | [Westmetall](https://www.westmetall.com/en/markdaten.php?action=table&field=LME_Cu_cash) 的 Cash-Settlement，序列 LME-CU-CASH，美元/公吨。历史年度加 `&year=YYYY`，排除三月合约和库存。 |
| XA-OIL | [EIA](https://www.eia.gov/dnav/pet/hist/rwtcd.htm)库欣 WTI FOB 现货，按周表映射交易日，保留缺日及合法负价格。 |
| XA-IRON | [大商所日行情](http://www.dce.com.cn/dce/channel/list/168.html)选铁矿石期货，按前一交易日持仓量选约，取本交易日该合约的结算价。见下文。 |
| XA-MOVE | [Investing](https://www.investing.com/indices/ice-bofaml-move-historical-data)及 [EODData](https://www.eoddata.com/stockquote/INDEX/MOVE.htm) 的 ICE MOVE 收盘，单位点。仅保留获准查得的日期，不跨断档连线。 |
| XA-IGOAS、XA-HYOAS | 对应 FRED BAMLC0A0CM、BAMLH0A0HYM2，两者均须在请求前及解析后限制纽约截止日 D 的 (D−3年, D] 窗口。百分数乘 100 得 bp，保留原始精度。 |

### 时间补证与相对表现

行情可得性和最新适用日按[原件协议](./evidence-protocol.md#证据索引与时间)统一处理。旧表头仍可作为候选输入。新记录在最后追加 time_kind,time_source，输入多条独立证据时必须能对齐同样的数值、单位和版本。日银汇率的目录、原始 href 和带日期 PDF 必须一同保存。

1. 逐项检查 `coverage` 的实际首尾、期数、`gaps`、`missing_releases` 和 `day_bounds`。跨工作日间隔先查市场日历。利差的 `input_last` 反映分量末日，异地休市不得跨日填平。OAS 的 `allowed_first`、`allowed_last` 只限定允许窗口，实际首尾可能更短。按 `browser_tasks` 查验原件。
2. 核对日债下一营业日可得版本和日银当日汇率稿的真实公开时间。ECB 交叉两项须为同一报价时刻。WTI 按 EIA 表的 `edition_day` 判断该版是否可用，`next_edition` 只作预告。金银空白日查伦敦定价日历。经核实后可用 `--file URL FILE` 回读 [LBMA](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices) 或[世界黄金协会](https://www.gold.org/goldhub/data/gold-prices)同基准公开摘录。表头 `series,date,value`，序列用上表名称，后者仅限黄金。MOVE 按两个具名来源核对缺口，不能把仅有历史数据当作当期。
3. 用 `--market-times FILE` 回读 UTF-8 CSV，表头 `metric,series,period,value,unit,source,quoted,released`，也支持末列追加 `sha256` 绑定原件。一行只补一条原始观测，按候选的编号、序列、交易日、数值、单位、实际原件 URL 匹配，OAS 用 bp。两个时刻须带时区，未查实报价时刻可留空，实际可得时刻必填。利差和交叉汇率补原始分量，禁止给派生值另填时间。核对不匹配、晚于截止或仅有日级上界的记录，未核准不得作日内证据。
4. `comparisons` 比较纳综相对标普、白银相对黄金。对每组取最近两个共同观测日，以终值除以起值减一，计算各自简单收益率，`excess_pp` 为两者之差（百分点）。`end_is_current=false` 表示共同末日未同时覆盖双方当期。检查实际日期和收盘或定价时差，不能宣称同步反应。共同日期不足时不生成该比较。

#### 股指收盘与日历

- 沪深 300 分栏提取点位、涨跌额和昨收，旧文本粘连时只接受满足昨收加涨跌额等于现值的唯一拆分。恒指全日按香港时间 16:08–16:10、已核半日按 12:08–12:10 检查。若一年图漏前一日，只在收市面板不晚于截止、相邻交易日均有日历依据时取可见的 Previous Close。它不能证明历史公开时刻。
- [交易日规则](../scripts/index_sessions.py)在有富途交易日历时优先用其已覆盖的时段。独立浏览器与离线补采采用港交所 [2025](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2024/ce_SEHK_CT_063_2024.pdf)、[2026](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf)、[2027](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2026/cc_SEHK_CT_077_2026.pdf) 年度通告和上交所 [2026](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20251222_10802510.shtml)、[2027](https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml) 休市表。未覆盖的年份提示复核，不猜测半日市。单看行数不足以证明最新一期，检查 `coverage.expected_last`、`current`、`gaps`。
- 跨资产、欧债可传 `--market-calendar FILE`，CSV 表头 `metric,period,state,source`。每行是经原件复核的日历事实。`closed` 表示该日休市，`due` 表示截止时该日观测应已可得。后者需要发布证据，不能单凭日期为周一至周五判断。迟于最新候选的已核应有日期会使旧值只作历史，关联利差也须复核。普通工作日间隔只提示复核，不能直接判断为缺数。
- 从 `time_review` 取待补证原始行，逐条核准后再转换成上述 CSV。若附 `sha256`，必须与本次原始文件或认证数据摘要匹配。缩短 FRED 窗口时可沿用时间证据中同序列、相同截止日、覆盖目标区间的原始查询，仍执行 OAS 滚动三年限制。不同版本不得混用。
- 四地流动性的 `time_review` 按原件去重，列名与 `--liquidity-times` 相同。`latest_common` 是完整共同期，`latest_fully_timed` 是所有分量均有可核实时刻的共同期，`newer_incomplete` 提示是否有更晚的未齐期间。实际可得时间不能用日末上界代填。

### 铁矿石日行情

隔离 Chrome 如果首响应是 412，等待正常跳转和日表组件，不能仅凭首状态判断。若仍为 400 或无有效表，不能推断网站不可用。宿主或采集模型用 Computer Use 在普通 Chrome 直接检查[168 原址](http://www.dce.com.cn/dce/channel/list/168.html)的公开日表，检查侧栏“行情统计 → 日行情 → 期货 → 铁矿石”。地址栏可能仍为 162，务必核对实际日表的查询日期、交易序号、前结算与结算列。只摘录公开表，禁止读取或复制浏览器用户配置、会话或验证信息。下述两张完整日表为首选。本人另允许以下同口径回退。

- 只有一张当日日表，且能独立确认前一交易日、无交割月更替时，可将 12 个月及 TOTAL 按下文 CSV 回读，另传 `--iron-previous YYYY-MM-DD`。用每个当日持仓减持仓变化还原选约日持仓，核前日总量，保留原始表。写 item=position-change、calendar=complete、position-total 和全部 positions。此时不要求两天年内交易序号。
- 隔离页失败或期数不足时，个人模式自动从同花顺获取逐合约日线。仅使用上市至最后交易日期间的交割月，持仓与 I8888 汇总核对。按前日持仓选约，只取当日同约 basis-history 的 settle_price 原值，禁用主连、连续、现货、最新价和收盘价代替。前后两天由连续交易日序列确定。认证行保留 attrs 中的 calendar、calendar-sha256、position-total、item=settle_price 及认证证据，免填 selection-no、trade-no。
- 同花顺金融数据 API 的基差表可能显示整元。收盘只接受与日线相同或日线尾数 0.5 向上显示为相邻整数。另按[铁矿石合约](https://np-newsimg.dfcfw.com/download/A2_cms_f_20260313161330300337?abc157.pdf=&direct=1)和[大商所行情字段](https://www.dfitc.com.cn/dfitc/resource/cms/article/362287/371917/大连商品交易所Level-1行情数据内容明细表.pdf)核实同约日线成交额、成交量、每手 100 吨与 0.5 元/吨价位。只用成交数据校验，禁止拿复算均价填补或修改结算列。缺结算、疑似结算价被取整或与原表冲突时，逐日记入 issues，保留其余合格日期，缺最新日时旧日只作历史。回查大商所日表，勿以重复提权处理数据滞后。

[大商所延时行情](http://www.dce.com.cn/dce/channel/list/162.html)可以核对合约和结算列。采集与审计用其侧栏「行情统计 → 日行情」的[日表原件](http://www.dce.com.cn/dce/channel/list/168.html)。按 `public`、`free-anonymous` 处理，无须注册或调用大商所 API。

1. [隔离浏览器](../scripts/xa_iron_browser.py)在日行情内选择「期货 → 铁矿石」，按上海截止时间往前查，取 N 期至少需要 N+1 张日表。核对表内查询日期和「本年第几个交易日」，默认日期可能已指向下一交易日。未收盘、仅显示总计零、期权或夜盘面板都不能当作日终表。
2. 隔离浏览器无法加载时，由采集模型检查正常浏览器中已公开可见的日行情。只读页面，不读取登录信息、会话、后台请求或私有接口。若出现访问限制或验证码，不绕过。不能取得原表时保留缺口。正常页面内用日期框向下键展开日历，按完整年月日选择，等待表头日期与行同步。品种和合约在固定列，报价在滚动列，逐行配对并保留总计。
3. [选约程序](../scripts/xa_iron.py)核对持仓及持仓变化合计、相邻日序号、同约前结算价和持仓变化。使用前一交易日全表持仓量最大合约，并列取最近交割月。仅用当日同约的「结算价」，单位元/吨。不得使用成交量排名、主连、最新价、收盘价或昨结算代替。换月分开注明，不把两个不同合约的价差当作同一合约日涨跌。跨年复核上年末和新年首个交易日。
4. 正常浏览器可见表格可整理成 UTF-8 CSV 回读。每个交易日每个合约一行，按下列表头保留交易日、年内交易序号、合约、持仓量、结算价、前结算价、持仓量变化。去除数值千分位，最后补对应日表的 TOTAL 行，使用原表持仓及变化总计，两列价格留空。也可回读浏览器返回的 JSON 快照数组。请保存在任务 evidence 目录内。

```csv
date,ordinal,contract,open_interest,settlement,previous_settlement,change
```

```sh
python3 -B scripts/xa_sources.py --manifest "$manifest" --metrics XA-IRON --periods 3 \
  --offline --file 'http://www.dce.com.cn/dce/channel/list/168.html' "$daily_csv"
```

已有普通浏览器两日原表时可在冻结前[存入本地快照](./snapshots.md#大商所普通浏览器日表)，在新任务回读。若普通浏览器日行情原址也不可用，采集器可从 162 的“行情统计”进入“日行情”。遇拒绝访问或验证即停。普通浏览器日表可只保存查询日期、交易序号、报价表头和完整逐行数字、品种表头、合约及总计，支持可见行文本和含 `- row "..."` 的表格快照。每个交易日一个 `--iron-text FILE`，配合 `--offline --metrics XA-IRON`。N 期准备 N+1 张表，不能与同源 `--file` 混用。仍按相邻序号、逐约价格和持仓合计校验。

5. 台账 `series=DCE-I-SETTLE`、`contract=iYYMM`。将候选的 `selection_day`、`selection_no`、`trade_no`、`open_interest` 和 `positions` 分别写为 `selection-day`、`selection-no`、`trade-no`、`open-interest`、`positions` 字符串属性。最后一项包含选约日全部合约持仓，以空格分隔各个 `iYYMM=手数`。审计器重新选择最大持仓合约。仅有查询日期时另核实际公开时间，勿将网页刷新时间或收盘时刻当发布时间。
