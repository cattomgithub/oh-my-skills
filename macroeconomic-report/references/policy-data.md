# 央行政策、资金市场和历史波动率

美国、欧元区、[日本](./jp-research.md)、央行专题和风险分析使用本规范。依次确定范围、取得原表、核对版本、分组复算、绑定图表。参见[来源准入](./data-sources-guide.md)、[台账契约](./html-report-contract.md)和[图表选型](./chart-playbook.md)。

## 1. 取数前

[富途优先级与凭据规则](./vendor-research.md)适用于本人学习研究。FedWatch 优先富途，CME 补证或回退。联储政策、点阵图、余额与隔夜利率的认证行按具体序列核实，原始表保留。XA-RVOL 可使用已核富途日线和同花顺沪深 300。

- 遵循[个人研究授权与取数流程](./us-research.md)。调查、政策决定、央行预测、实际资金利率、FedWatch、期权模型、OIS 和政策事件变化分别留档，不互相代填。CME 的个人研究授权限 FedWatch 页面及其数据，不扩展至其他产品。
- 全景和区域报告依 [metric.md](./metric.md) 计入核心编号。专题补充在 `report-scope.supplements` 写选中的下列编号数组，与任务同时冻结。没有额外选项可省略。每项至少登记一条 `input` 或 `history`，查不到也写缺失原因。禁用 `current`，不参与覆盖率，不列入 `critical`。若核心结论依靠补充证据且证据缺失，撤回结论或将置信度降为低。
- 可选编号为 `US-SME-GAP`、`US-SOFR-DISP`、`US-EFFR-DISP`、`EU-SMA-ESTR`、`US-FOMC-REACTION`、`XA-US5`、`XA-US30`、`XA-RVOL`。仅在明确的个人研究或教育任务中可再选 `US-MPT-PATH` 和 `US-MPT-RISK`，同时冻结 `"purpose":"personal-education"`。本用户已说明个人学习研究用途，按需直接选用 MPT。其他使用者用途不明时跳过 MPT。其余任务可省略 purpose。
- [日本十项研究补充](./jp-research.md#十项研究补充)由 jp_sources.py 采集，随 supplements 冻结。日本项目使用月或季，原件与 API 同版对照。
- 日经 225 的自动采集、历史与实现波动率计算仅用本人已确认的[个人研究授权](./jp-research.md#相关行情与全球分量)。日银 ETF 月末账面净减少为主值，计划和明确披露的成交额只作补充分量，日银中性利率估计、调查与实际政策目标分列。
- 不因选取额外证据扩大核心分母。未列入本次核心范围的上游分量用原始编号的 input 行。每个纳入范围的核心编号仅选一个当期代表值，其余同版分量用 input，旧版用 history。空档写 missing，不跨期拼接。

## 2. 取得公开原表

[policy_data.py](../scripts/policy_data.py) 只需 Python 3.11+ 标准库，逐个数据集向官方地址发起匿名 HTTPS 请求，向标准输出写 JSON。下列日期是调用格式示例，实际按研究窗口及来源目录选择。仅收集任务用到的系列和期次，在本次暂存目录保留必要证据。

```sh
reader="$skill_dir/scripts/policy_data.py"
python3 "$reader" sofr --days 90
python3 "$reader" effr --days 90
python3 "$reader" iorb --period 2026-12-09
python3 "$reader" sep --period 2026-12-09
python3 "$reader" sme --period 2026-10
python3 "$reader" events --start 2026-01-01 --end 2026-12-28
python3 "$reader" shocks --start 2026-01-01 --end 2026-12-28
python3 "$reader" estr --days 90
python3 "$reader" dfr --days 135
python3 "$reader" mro --days 135
python3 "$reader" sma --period 2026-12
python3 "$reader" treasury --period 2026
```

`--days` 是最近观测条数。可再以 `--start`、`--end` 过滤已取得的观察日或生效日，过滤不会自动扩展原文件历史。对跨年窗口逐年取表。脚本失败时先检查发布方原始目录及本期格式，按同样限制人工核对可见公开表，仍无合格证据标暂缺。不得从登录页、错误响应或空单元格提取零值。

### 版本与时间

1. 输出标有 `candidate_only`。取数器记录真实来源和检索时间，保留小数为字符串供复算。观察日过滤不能证明当时已公开。须另核实原文版本、发布日与时区，按 `data-released ≤ asOf` 入账。日期精度不足时按[时间边界](./data-sources-guide.md#四时间边界与可复算的口径)处理。若只有当前文件，无法证明历史版本时，不能用于当时判断。
2. 第四格 period 用源地观察日、SEP 决议日、调查截止日或事件日（YYYY-MM-DD）。第六格把下文的版本、预测期、档位、样本、事件窗口、延迟和时区写给读者。第九格直接链接本期结果文件。调查日历、方法和许可链接放表外，不替代数据原文。第十格检索时间须不早于该版可得时间。
3. 公开行写 `data-access="free-anonymous"`。个人授权行按美国取数流程另标。所有自行计算的行写 `data-source="derived"`，按下列顺序在 `data-inputs` 和第九格逐个链接行编号，使用最晚输入可得时间。额外记录更正标记；修订版和初值分行。日终延迟允许，需标明最后有效日，若滞后足以影响主判断则用 stale 降级。

## 3. 资金利率和政策决定

[纽约联储 API](https://markets.newyorkfed.org/static/docs/markets-api.html) 的 SOFR 和 EFFR 按 effectiveDate 标记交易日，次一发布日公布。基准行 `data-series="RATE"`、单位 %。P01、P25、P75、P99 用 %，VOLUME 用十亿美元，均沿用各自基准编号的 input。四分位必须按观察日、基准、版本匹配。报告展示时按[纽约联储条款的 Reference Rates 专节](https://www.newyorkfed.org/privacy/termsofuse)填入数据名称、发布方、规定的来源及免责声明，包括适用的第三方声明。

- 从 [FOMC 日历](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)的声明和实施说明核对政策区间、决定日、生效日及调整幅度。EFFR 内的 target 仅作交叉检查。IORB 用实施说明中的生效时间，记录 `data-effective`，已知下一次生效日加排他上界 `data-until`。用于利差的每日 input 必须由完整的有效期公告支持，第四格写实际适用的交易日。检查期间临时决定，禁止直接拿上次抓取值向后填充。
- [ECB 统计](https://www.ecb.europa.eu/stats/financial_markets_and_interest_rates/euro_short-term_rate/html/index.en.html) 取 EST.B.EU000A2X2A25.WT、FM.D.U2.EUR.4F.KR.DFR.LEV、FM.D.U2.EUR.4F.KR.MRR_FR.LEV。按统计状态和参考日对齐，€STR 次一 TARGET 营业日发布，假期不补。DFR、€STR 同为 RATE、%。DFR 与 MRO 的走廊仍用同生效日口径。遵守 [ECB 署名和复用要求](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html)。
- 核心利差 `US-SOFR-EFFR`、`US-SOFR-IORB`、`US-EFFR-IORB`、`EU-ESTR-DFR` 只链接同日相应 RATE，依名称先后相减乘 100，单位 bp。最近一日分量不齐时披露缺口和较早的可比日。
- 专题 `US-SOFR-DISP`、`US-EFFR-DISP` 用 `data-series="IQR"` 对应 P75−P25，TAIL 对应 P99−P01。以高分位、低分位的顺序链接同版输入，差乘 100 得 bp。结合成交规模，分开季末与持续资金压力。

## 4. SEP 点阵图

用日历中的 accessible HTML Figure 2。每版每个预测年和长期各成一组，`data-horizon` 为四位年或 Longer run。每档沿用 US-DOTS，`data-series="COUNT"`，`data-bin` 是利率百分数本身，单位 人，`data-bins` 填核对的原表档位总数。原表格内明确的无点空格可记零人，缺行缺列不得记零。各年人数对照原文注释，允许某年少报。

- 逐年按人数展开，使用 [policy_math.dots](../scripts/policy_math.py) 线性插值分位。N 用人，MIN、P25、P50、P75、MAX 用 %，IQR 用 bp。每个统计量必须链接同版同年度所有 COUNT 行。下一自然年 P50 为当期代表，缺失则按原范围披露。汇总表四舍五入精度与原档复算精度分列。
- REVISION 用同一预测年度本版、上一版 P50，差乘 100 得 bp。比较长期点位、上下界和分歧时保留每版样本量，不能推断匿名参与者身份或投票数。

## 5. 政策调查

所有调查记录 `data-start` 问卷发出日、第四格截止日、`data-released` 结果公开时刻、`data-horizon` 实际预测期限、`data-item` 预测对象。按轮次、期限、对象、群体独立分组。路径每组必须有 P25、P50、P75 三条 `data-series`，利率为 %。分布每档写 PROB、`data-bin` 和 %，含公开的零概率档，舍入容差为各档末位半单位之和，禁用归一化。切换版本时先比对桶边界和预测期限，禁止按列序强拼。调查不能代替主要经济发布项的 consensus。

### 纽约联储 SME

[按轮次找 Data 和 Results](https://www.newyorkfed.org/markets/market-intelligence/survey-of-market-expectations)。问卷常在会前发出，结果通常在会后三周左右发布。survey_release_date 是发卷日，不能当作结果公开日。结果发布时点无法证明时，不作会前证据。使用目标利率的 question_tag，保留样本量 count 为 `data-n`，`data-panel` 取 Combined、Dealer 或 Participant，`data-item="FFTR"`。原始表小数比例乘 100，读取器已转换，按官方结果显示精度核对并消除 Excel 浮点尾数。

- US-SME-PATH 取 path_of_modes 的 pctl25/50/75，映射为 P25/50/75。最近一轮 Combined 最早列示会议的 P50 为代表，说明会议是否已经结束。长期和十年均值按实际问题另列。专题 US-SME-GAP 依次链接同轮同预测期 Dealer、Participant 的 P50，差乘 100 得 bp。
- US-SME-DIST 取 probability_distribution 的 avg，按原文保留开口档、上下界和原始档数 data-bins。以最近一轮 Combined 首次列示会议最大概率档为代表，并列取较低档。年末和长期另组，不能拿众数路径代替平均概率。

### ECB SMA

[调查目录](https://www.ecb.europa.eu/stats/ecb_surveys/sma/html/all-releases.en.html)及[历史日历](https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/list_of_sma_survey_round_dates.csv)。按会议月匹配[实际发布列表](https://www.ecb.europa.eu/stats/ecb_surveys/sma/html/index_include.en.html)的结果链接和公开日，另核历史日历中的 `survey_sent`、`survey_deadline`、`results_publication`。不能将文件名日期或 vintage_date 当成公开日。CSV 无法读取时按[欧洲回退规则](./eu-research.md#官方统计和政策)操作电脑查官方 CSV 或结果 PDF。兼容 ISO 和日/月/年格式，时间戳为月末时保留原期限，另查会议日。

- EU-SMA-PATH 的 data-item 为 DFR、MRO、MLF。MEDIAN 映射为 P50，首列 DFR 中位数作代表。专题 EU-SMA-ESTR 用同源 ESTR。原表已经是百分数。
- EU-SMA-DIST 取 DFR_SIZE_DIST_FIRST/SEC 的 MEAN。data-item 为 FIRST 或 SEC，分别对应发卷时未来前两次会议。按问卷逐档核实调整基点，data-bin 规范为 `<-75 -75 -50 -25 -10 0 10 25 50 75 >75` 中的一项，HTML 转义尖括号。FIRST 的 0 bp 档为代表。会议已过时只称该轮预期。只采用 2023 年 10 月起明确询问未来两次会议的分布，保留原表期限。此前轮次保留其他路径，不能用利率变动次序替换会议次序。

## 6. FOMC 事件

[旧金山联储 USMPD](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/) 原工作簿取 MP1 和 MP2，图 2 时间序列 CSV 取 SHOCK，分别为当次意外、下次预期变化和综合政策冲击。原始百分点乘 100 转为 bp，脚本已换算。使用研究机构发布的事件结果，遵循[引用要求](https://www.frbsf.org/site-policies/)。

- data-series 为 MP1、MP2、SHOCK，data-window 为 statement（声明 30 分钟）、press（记者会 70 分钟）、full（完整事件）、minutes（纪要 30 分钟）。当期代表选最新可证的完整事件。纪要无综合 SHOCK 则不造数。各窗口独立取原表，禁止自行相加。
- data-event 写事件开始基准时刻，按源表 date_time 与会议日程核准源时区、夏令时。SHOCK 关联同日事件时间。data-released 是这版研究结果可得时刻，不可用事件发生时刻代替。专题 US-FOMC-REACTION 另列 UST2Y、UST10Y、ED1 至 ED4 的同窗变化，保留合约制度切换说明。不能填入现券收益率水平、OIS 路径或会前概率。

## 7. 可选模型和实现波动率

- [亚特兰大联储 MPT](https://www.atlantafed.org/en/research-and-data/data/market-probability-tracker) 启用前核对工作簿 LICENSE、DICTIONARY 及用途，在附录加可见 `<p data-mpt-notice>亚特兰大联储 MPT 仅限个人或教育用途。该模型估计三个月平均 SOFR，公开分档可能不完整。</p>`。调用 `python3 "$reader" mpt --personal-education --start 2026-12-01 --end 2026-12-24`。不附送原始工作簿，不用于对外分发。
- 第四格为观察日，data-horizon 为参考季度起日，data-target 为该观察日目标区间。US-MPT-PATH 使用 MEAN、MODE、P25、P75（bp）。US-MPT-RISK 使用 CUT、HIKE（平均 SOFR 低于或高于当时目标区间的概率，%）。分档如需展示，BIN 另写 data-bin 与 `data-partial="true"`，标出已列分档合计。不能将余数补成尾部、强制加满 100% 或解释为某次会议行动概率。
- [美国财政部](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)取同日 CMT 2Y、5Y、10Y、30Y，新增 5Y、30Y 仅作补充。实现波动率 XA-RVOL 以 data-series 标的编号、data-window 为 20/60/120/252。利率用连续 N 次收益率日差乘 100 的样本标准差，单位 bp/日。现有金银铜油、美元兑日元、欧元兑美元及五个股指用正价格对数日收益率乘 100 的样本标准差，单位 %/日。均不年化，四舍五入到四位。
- 按标的交易或定价日历核实连续性，确认后才可写 `data-calendar="complete"`，第六格说明日历和窗口。按从早到晚顺序链接 N+1 条同编号、同单位、同口径原始行，第四格为末日。调用 [policy_math.realized](../scripts/policy_math.py) 复算。遇停报、缺点、断档或不支持的换月不得缩短窗口冒充完整结果。实现波动率不替代 VIX、MOVE、CVOL 等隐含指标。
