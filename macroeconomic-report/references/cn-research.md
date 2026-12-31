# 中国研究取数与复算

适用单独中国、全球和使用中国指标的专题。以 [metric.md](./metric.md#中国) 的 80 个 CN 编号为准，按截止日选择适用的逆回购固定利率，常规中国当期 79 项。区域模式另查全部跨资产项。先冻结任务，再按发布期定位原件，核对版本和发布时间。脚本只返回候选，网页和脚本都须复核，检索时刻不能代替发布时刻。

## 本人的研究用途

当前用户仅作个人非商业学习研究，已确认以下许可。首次冻结使用 `"purpose":"personal-education"`，无须重复询问。许可限本人研究、私人保存和私人报告，其他用户、公开发布和商业用途不能继承。每条原始行按实际来源记录 `data-access="personal-authorized"` 或 `data-access="free-anonymous"`。具名转引另填 `data-source="secondary"`。没有相应许可时只核对独立可用的公开来源。仅[指定宏观基本面及事前调查](./vendor-research.md)可复用富途已有认证，按映射优先核同口径实值。社融、信贷、资金市场、国债和汇率沿用原渠道。禁止另行登录、试用、终端、带密钥请求或绕过访问限制。代为确认网页条款的授权仅限下文所述的 TMA 公开行情页。

| 发布方 | 采集顺序与使用边界 |
|---|---|
| 标普全球 | 中国制造业和服务业 PMI 分别直连当月公开稿，失败回原网页。保留当期冠名、统计月、版次、调整口径、总指数和已披露的分项。允许个人研究使用可得历史和私人制图。只有方向的分项不得猜数，订阅库不在采集路径内。 |
| 外汇局、中国外汇交易中心及中国货币网 | CN-FIX 首选[外汇局日表](https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do)，美元列按每 100 美元报价除以 100。缺失或日期不符时才用中国货币网每美元中间价。其他授权序列为 DR007、R007、16:30 在岸收盘和 CFETS 人民币指数。 |
| 中债、财政部 | 先用中债脚本取 8 个到期点。个别期限缺失时按下文补查同日数据，不覆盖已取得的有效点。国债、同业存单和中短票须核对曲线名称、估值日、期限和原始精度。 |
| 香港财资市场公会 TMA | 用户已确认本人研究获准自动采集 [USD/CNY(HK) Spot Rate](https://benchmark.tma.org.hk/benchmark/marketdata)（CNHFIX，原 Spot USD/CNY (HK) Fixing）。可查当期和历史，保留逐点证据供私人研究制图。按实际可用版本核验时点，不能凭授权假设网页实时可得。 |

## 采集入口

使用 Python 3.11+。下文从 Skill 目录运行，仓库根目录有可信虚拟环境时可用 `../.venv/bin/python3`。海关原始 XLS 与标普 PDF 的可选依赖分别为 `xlrd` 和 `pypdf`。每次抓取将 `$tmp` 指向新建的本次独占临时目录，保留各次证据，不覆盖。返回码 2、错误页、日期错位、缺列或时间证据不足时，保留有效分量，只对缺项回查网页。

```sh
python3 scripts/cn_sources.py --catalog
python3 scripts/cn_sources.py "$metric" --period "$period" --url "$release_url" --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source safe --date "$day" --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source cfets --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source chinabond --date "$day" --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source pmi --month "$month" \
  --manufacturing-url "$manufacturing_pdf" --services-url "$services_pdf" --output-dir "$tmp"
python3 scripts/cn_tma.py --purpose personal-education --date "$day" --output-dir "$tmp"
```

### 官方公告与转引

[cn_sources.py](../scripts/cn_sources.py) 的目录列出入口、处理脚本、计算要求、调查和常规正文取舍。按年 `YYYY`、季 `YYYYQn`、月 `YYYY-MM` 或日 `YYYY-MM-DD` 指定期次。提供该期具体原文 `--url`，可重复。逐份核对 `sources` 内的 `observation`、`component`、`calculator_inputs`、`operations`、`missing` 及报告里的 `errors`、`needs_web_check`。只有正文定位时回原表读数。

- CN-LPR1 和 CN-LPR5 按月提供[央行 LPR 公告](https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125440/3876551/index.html)，检查具体报价日所属月份及 1 年期、5 年期以上两档。正文混入其他月份时回原文核对。
- CN-YOUTH、CN-RRR 和 CN-DEFICIT 均先跑采集器。失败分别查[国家数据](https://data.stats.gov.cn/)的全国城镇不含在校生 16 至 24 岁失业率、[央行准备金公告](https://www.pbc.gov.cn/zhengcehuobisi/125207/125213/125434/index.html)和[财政部预算与决算](https://yss.mof.gov.cn/)。准备金率按生效日指定，分机构保留调整幅度（上调正、下调负，单位为百分点）与适用范围，水平另列。财政赤字核对全国金额和阶段，中央、地方、赤字率分开，不用一般公共预算收支直接相减代填。
- 海关五项 CN-IMPORT、CN-EXPORT、CN-US、CN-EU、CN-ASEAN 均先查海关美元表或具体附件。直连失败，使用官网或其他正常公开渠道取得的海关原始 XLS，保留可核对的海关原文地址和原始检索时刻，导入时刻另记。禁止执行宏。仍缺时查商务部、新华社、第一财经等明确转引海关的公开网页。脚本未覆盖的页面按同一标准人工核验。转引标明海关总署、实际引用页和 `secondary`，禁止用预期、人民币口径或累计同比代替美元当月同比。

```sh
python3 scripts/cn_sources.py "$metric" --period "$month" --url "$customs_release_url" \
  --xls-file "$sheet" --retrieved "$retrieved_with_offset" --output-dir "$tmp"
python3 scripts/cn_sources.py "$metric" --period "$month" --url "$public_repost_url" --output-dir "$tmp"
```

全国进出口读美元总表当月同比。地区出口分别核对两年同月货物出口金额、区域成员和版本，按下文 `--pair` 复算。某一期人民币金额、缺少可比成员证据或仅有地区同比的转引均不能代填原始分量。

### 市场指标和民间调查

[cn_markets.py](../scripts/cn_markets.py) 返回 `rows`、`evidence` 和 `attempts`。同一批可能包含多种访问类型，按每行 `access` 和对应证据的 URL 入账。将日期和回退原因写入核验说明，不将本地文件名、凭据或会话写入报告。

- `--source safe` 仅查中间价，指定日期时核实原表实际返回日期。只用外汇局时选 `--purpose public`。本人研究模式可自动回退中国货币网。`--source cfets` 也按上述顺序查中间价，同时采集其他四项。中国货币网读取当前快照，`--date` 只校验其日期。周指数注明篮子版本，日终加权回购利率不得用 FR007、FDR007 定盘代替。在岸收盘须标北京 16:30 的 `data-quoted`。不同观测日分列，缺日不延用。
- 中债脚本对 CN-CGB1、CN-CGB3、CN-CGB5、CN-CGB10、CN-CGB30、CN-MTN3 可自动回查同日[中债公开表](https://yield.chinabond.com.cn/cbweb-cbrc-web/cbrc/showCbrc)。CN-CGB2 可以采用[财政部国债曲线](https://yield.chinabond.com.cn/cbweb-czb-web/czb/czbIndex)的 2 年点，按实际披露的曲线定义和小数位记录，不要求精度与中债页面相同，不补小数、不混用地方债。CN-NCD 保留商业银行同业存单 AAA 到期曲线 1 年点。**公开表的 AAA 商业银行普通债曲线同时包含同业存单和其他银行债券，不能直接代替纯同业存单收益率曲线。**
- 在[标普全球 PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi)定位两份中国公开稿，传入各自 `/Public/Home/PressRelease/` 完整地址并去掉阅读器页码。脚本先直连 PDF。哪份失败就打开该份公开网页核验，可将同一稿可见原文保存为 UTF-8 纯文本，保留原 URL，加 `--manufacturing-text` 或 `--services-text` 并另记实际检索时刻。核对当月、前值和 50 荣枯线，服务业取经营活动指数。如原网页无法打开，人工核对可公开访问、明确引用标普同一调查的具名报道，限核对总指数，按实际报道链接标 `free-anonymous` 和 `secondary`。不要将转引文本当成标普原稿导入。原稿已披露分项用所属编号的 `input` 行，历史总指数用 `history`。

- 中国民间 PMI 应指定 `--month YYYY-MM` 和有时区的 `--as-of`。独立核对调查标题和解禁日期，允许两者在 PDF 文本层顺序互换。主标题中必须有明确调查月份，次月发布时间不能当调查月份。跨年按相邻月份检查。公开原稿可用 `--source pmi --offline`，按部门同时提供 `--manufacturing-url` 与 `--manufacturing-file`、`--services-url` 与 `--services-file`。文件可以是 PDF 或可见原文，`--manufacturing-text` 与 `--services-text`仍支持。带截止时间时，缺明确 UTC 解禁时间或晚于截止的稿件须另核原稿。使用独立输出目录，保留实际检索时刻。

### 离岸人民币

[cn_tma.py](../scripts/cn_tma.py) 先直连 [TMA 行情页](https://benchmark.tma.org.hk/benchmark/marketdata)，指定日期时再查[美元兑人民币（香港）即期汇率历史表](https://benchmark.tma.org.hk/benchmark/history/usd-cny-spot-rate)。可加 `--url "$repost_url"` 在失败后查具名公开网页或行情页的同日定盘。直连返回 403、条款页或动态空表时，先用浏览器核验官网再决定是否采用转引。

当前用户已明确授权为本人非商业研究代为接受 [TMA 公开行情页使用条款](https://benchmark.tma.org.hk/disclaimer?origin=/benchmark/marketdata)。在浏览器核对网站为 `benchmark.tma.org.hk`，如仍是该公开行情页的使用确认，可勾选「我已阅读并同意使用条款」并点击「确认」，无需重复征询。此授权不涵盖开户、付费订阅、商业使用、对外分发或其他网站。若条款实质变化或新增超出授权的义务，先核对变更。不要从浏览器提取、保存或移植会话凭据。

在「人民币」下读取「美元兑人民币(香港)即期汇率」，按日/月/年识别日期。官网注明该公开数据延迟至少 24 小时，不能把浏览当日当作定盘日。历史表横向列示日期，简体页面第二行可能标为「同业拆息」，只在上述专用历史页和汇率标题同时吻合时按日期列提取，核对与行情页重叠的观测，禁止将人民币香港银行同业拆息当作汇率。保留汇率标题和对应表格原文，按原始 URL 和带时区的实际检索时刻离线导入。浏览器确认不会授予独立 HTTP 请求访问权限。

```sh
python3 scripts/cn_tma.py --purpose personal-education --date "$day" --url "$actual_url" \
  --text "$visible_text" --retrieved "$retrieved_with_offset" --output-dir "$tmp"
```

- 核历史可按实际期数传 `--periods N`，`--date` 可限定末日，`--as-of` 限制版本。多期从专用历史页提取。支持日月年横表、纵表和逐格换行。导入历史表时可加 `--compare-text 行情页原文 --compare-retrieved 原始检索时刻` 复核重合日期。重合日不一致须回查。保留两份可见原文，不保存整页脚本、会话或验证内容。
- 从 `time_review` 取原始来源、摘要、日期和原精度值。仅对已取得三个时刻证据的观测传 `--fixing-times FILE`，表头 `source,sha256,period,value,quoted,published,released`。时间使用带时区的 ISO 格式。核对香港报价日、先后顺序、截止时点、检索时点和官网最短公开延迟。保留空缺，禁止从最低延迟、下载时间或计划时间反推。

- 同一基准的定盘用 `data-series="CNHFIX"`、`current` 或 `history`，单位为人民币/美元。TMA 原文用 `personal-authorized`，合规公开转引用 `free-anonymous` 和 `secondary`。按香港定盘日填写统计期，`data-quoted`、`data-published`、`data-released` 依次记录报价、首次发布和所用版本实际可得时刻。须满足报价 ≤ 首次发布 ≤ 实际可得，可得时刻不能晚于报告截止及检索时间。不得用计划发布时间、最低延迟或检索时刻倒推。缺证时先查原文，仍缺则标暂缺。
- 未取得定盘时，脚本可从[公开 USD/CNH 即期日表](https://china-snapshot.com/indicators/usd-cnh-offshore-yuan)获取候选，单列在 `supplements` 中。普通即期报价用 `data-series="CNH-SPOT" data-role="input"` 另列，标 `free-anonymous` 和 `secondary`，注明原报价商、时间和单位。时间证据不足仍须补核。保留定盘缺口，不拼接两种序列，不把异时点的在岸收盘和离岸定盘相减当作同步价差。

## 更新频率与正文取舍

降权只影响常规正文和图表。保留适用指标的核验、计算依赖和关键缺失对评级的影响。更新时保留真实统计期及原发布时刻，不能把上次公布值改标新月份。

- CN-TSFSTOCK、CN-LOANBAL、CN-HHBAL、CN-CORPBAL 四项余额绝对值放附录，杠杆、部门占比和资产负债表专题展开。正文优先解释社融单月增量、存量同比、政府债净融资和三类贷款新增。CN-CGB5 常规降权，在曲线中段、久期或期限结构出现异常时展开。
- CN-TARGET 按年度政府工作报告和目标调整更新。CN-DEFICIT 按预算、调整、执行及决算更新。CN-RRR 按政策事件查机构类别与生效日。没有新事件时复核最近适用版本。
- CN-CAPACITY 季度更新，产能约束专题展开。CN-YOUTH、CN-FXRES、CN-TREASURY 月度核对，分别在就业与居民信心、跨境资金与储备估值、集中发行与债券供给专题展开。
- CN-OMOIN、CN-OMOOUT 按操作和实际到期日逐笔核对。日常正文聚焦净投放，集中到期、跨季或流动性异常时拆分两端。

## 公布前一致预期

七项分别为季度实际 GDP 同比、官方制造业 PMI 总指数、规上工业增加值实际同比、CPI 同比、PPI 同比、社零名义同比及美元出口当月同比。按同一统计期和首次公布口径搜索，先查第一财经首席经济学家调研，再查路透公开调查、具名机构前瞻及对调查的公开转引。按月或季度加“调查、预测均值、中位数、Reuters poll”等检索，查不到再扩大公开渠道。单家自预测与市场共识分列，不将多家预测自行平均冒充调查。

```sh
python3 scripts/cn_sources.py CN-IP --period "$month" --consensus \
  --released "$first_release_with_offset" --url "$poll_url" --output-dir "$tmp"
```

`--released` 使用有时区的首次发布时间或已核实的未来日程。脚本对支持的公开网页逐源定位调查原文。逐条检查 `candidates` 与 `missing`，同一文章可能同时刊载预测和已公布数字。其他公开来源走浏览器复核。没有可靠快照仍登记同编号同统计期的 `consensus` 暂缺行。查不到调查时不声称高于或低于预期。

有证据时，调查行写 `data-for` 指向同单位、同口径首发实值。另填 `data-sample`（样本）、`data-method`（均值、中位数等）、`data-frozen`（调查截止）及 `data-released`（调查结果公开时间），在来源格显示调查机构、样本及方法。调查截止不晚于调查公开，调查公开严格早于实值首次发布。当前为修订值时关联首发历史行。实值尚未发布时用 `data-scheduled` 记录已核实日程，禁止计算预期差。每份调查单独计算首发减该预测，官方 PMI 保留原始百分制出处，将实值和调查值按相同数值记为指数点，预期差为点。其他六项实值和调查用 %，增速差用百分点。预期行不增加当期覆盖率。

## 计算与入账

名义 GDP 与分地区出口可将 [cn_sources.py](../scripts/cn_sources.py) 的两期 JSON 直接交给计算器。先核对可比范围、历史修订和单位，再运行 `python3 scripts/cn_calculate.py --pair "$current_json" "$prior_year_json" --vintage "$checked_vintage"`。结果保留两期金额、来源和时刻，输入次序固定为本期、上年同期。金额不同单位需先按原始换算依据统一后走下列标准输入。

[cn_calculate.py](../scripts/cn_calculate.py) 从标准输入读取单个 JSON 对象，结果只作复核候选。下例展示格式，数字为虚构测试值。

```sh
python3 scripts/cn_calculate.py <<'JSON'
{"metric":"CN-NOMGDP","period":"2026Q3","inputs":[
  {"series":"NOMINAL-GDP","period":"2026Q3","value":"105","unit":"亿元","vintage":"snapshot-A","basis":"current-price-quarter"},
  {"series":"NOMINAL-GDP","period":"2025Q3","value":"100","unit":"亿元","vintage":"snapshot-A","basis":"current-price-quarter"}
]}
JSON
```

将 `metric`、`period` 和 `inputs` 依序与报告原始行匹配。新增加工项的原始分量使用同一指标编号、独立行号及 `data-role="input"`，`period/value/unit` 对应统计期、值及单位。其他字段按原名加 `data-`，如 `data-series`、`data-city`、`data-id`、`data-basis`、`data-vintage`。布尔字段在 JSON 用 true，HTML 用 `"true"`。basis 为可比范围，vintage 标识经复核的同一可比快照。不同年份的原件可以有不同发布日期，不能凭同名标签忽略版本、修订、范围或币种差异。

派生行用 `data-source="derived"`，`data-inputs` 及第九格角标按输入顺序关联所有原始行，`data-released` 取最晚输入可得时间，附可读方法。同比与等权涨幅仅在最后四舍五入到百分数小数点后两位。原始金额保留精度。按下表选择一手观测或复算。

| 编号 | 原始分量与决策 |
|---|---|
| CN-NOMGDP | 依次取本季和上年同季现价 GDP 单季金额，`series=NOMINAL-GDP`，亿元，同 vintage、basis。计算（本期÷基期−1）×100。季调环比、不变价增速和年内累计均不能代替。 |
| CN-US、CN-EU、CN-ASEAN | 依次取本月、上年同月同地区货物出口美元金额，分别用 `EXPORT-US`、`EXPORT-EU`、`EXPORT-ASEAN`。两期单位一致，支持美元、千美元、万美元、百万美元、亿美元。欧盟、东盟按两期表注核对成员，范围变化时先查同口径重列数据，缺成员说明时先核实。确认修订版本后，按上式计算。全国进出口同比直接查美元总表。 |
| CN-OMOIN、CN-OMOOUT | 逐笔取常规逆回购，`series=REVERSE-REPO`，`id` 为唯一操作标识。分量 period 与 start 均为实际起息日，maturity 为经公告及顺延安排核实的到期日，金额为正数亿元。IN 按 start 汇总，OUT 按 maturity 汇总。核对当日各公告、主表及表后其他期限，排除买断式、MLF、国债买卖。单笔也按一笔汇总。源覆盖核实后结果行写 `complete=true`。无操作或到期仅在证据充分时链接同日 `VERIFIED-ZERO` 零值行。 |
| CN-INFRA、CN-INFRAEX | 逐期查表注，当前以含电热气水口径为主，另一口径单列。优先直接取公告明示的累计增速。旧口径重建须能证明金额可比，结果写 `comparable=true`。依次用本年另一口径金额、当年电热气水、上年同期另一口径金额、上年同期电热气水。统一为累计亿元、同 vintage 和 basis。计算含口径用 `INFRA-EXCL` 加 `UTILITIES`，计算剔除口径用 `INFRA-INCL` 减 `UTILITIES`，然后比较两年金额。不能直接对增速做加减。 |
| CN-LOANS、CN-HH、CN-CORP | 首选当月新增官方原值，其次核对[国家发改委等具名转引](https://www.ndrc.gov.cn/fgsj/tjsj/ssjj/202302/t20230228_1350348.html)的同口径当月值，最后用当月及上月年内累计新增金额做差。1 月只取 1 行。分别用 `YTD-LOANS`、`YTD-HH`、`YTD-CORP`，亿元、同 vintage 和 basis，每行需确认 `exact=true`。精度不足、仅有余额、跨年、口径修订不明时保留累计信息并将精确单月值记暂缺。社融的实体贷款不能顶替全部贷款。 |
| CN-CORP、CN-CORPBAL | 常规宏观研究采用央行「企（事）业单位」范围，新增、余额及分量均写 `data-sector="enterprise-institution"`。若专门研究纯企业，使用独立证据和 `enterprise`。注明范围，不把宽口径变化全数归因于民营企业或私人资本开支。 |
| CN-TREASURY | 先查[人民银行金融市场运行分析](https://www.pbc.gov.cn/jinrongshichangsi/147160/147173/index.html)的国债月度发行额，须核对范围是否覆盖所需类别。仅有政府债净融资或未列该项时，查[财政部逐笔公告](https://zwgls.mof.gov.cn/ywgg/)，按实际发行日归月，逐笔用 `BOOK-ENTRY` 或 `SAVINGS`，亿元、唯一 id，续发只算新增金额，核清当月各类发行后标 `complete=true`。计划、发行上限和政府债净融资均不替代。缺类别时列已核部分并保留总额暂缺。 |

六项标准公式 CN-GDPGAP、CN-PRICEGAP、CN-MGAP、CN-OMO、CN-CREDIT、CN-USSPREAD 按[来源指南](./data-sources-guide.md#四时间边界与可复算的口径)的指标顺序、单位和日期。计算器每个输入的 series 直接填分量指标编号，台账直接链接对应编号的实际行。禁止跨日补报价。

查到期量时，先用**原操作日**和对应历史公告调用采集器，核清每笔起息和实际到期日，再用目标到期日调用计算器。即使前期公告已知未来到期安排，也不能把计划归为已实现投放。公告候选只含金额和期限时，以下为补齐元数据后的虚构示例。

```json
{"metric":"CN-OMOOUT","period":"2026-12-29","complete":true,"inputs":[
  {"series":"REVERSE-REPO","id":"demo-1","period":"2026-12-28","start":"2026-12-28","maturity":"2026-12-29","value":"10","unit":"亿元"}
]}
```

### 70 城房价

按国家统计局住宅价格月表中的[新房和二手房总指数](https://www.stats.gov.cn/sj/zxfb/202612/t20261215_1966077.html)，每城权重 1/70。样本城市等权能描述典型城市的变动，免于把成交结构变化当作价格变化。标明「70 城等权平均涨幅，自行计算」，不解释为全国全部住宅成交额加权涨幅。分城市层级以及上涨、持平、下降城市数可作辅助。

1. 新房和二手房分别用 CN-NEW、CN-USED。各取 70 个官方样本城市，市内不再划分面积档。按当月发布的上月等于 100、上年同月等于 100 两列，分别求 `Σ(城市指数 − 100) / 70`。同比直接用同月同比指数，不能连乘城市平均环比。缺城、重复、混月、混版或口径不明时不缩小分母。
2. 计算器根字段 `comparison` 为 mom 或 yoy。输入 `series` 选 NEW-MOM、NEW-YOY、USED-MOM、USED-YOY，单位「指数」，每行有 city 与同一 vintage。环比作唯一当期行，同比作附加 input，缺该方向时写同比暂缺 input，结果行及该暂缺行用 `data-comparison="yoy"`，当期环比写 `data-comparison="mom"`，历史结果用 history。原始逐城指数都用 input。每个完整月份共 280 个原始点、4 个平均数，计入覆盖率的只有两项。
3. 在核实具体原文、统计期、发布时间、状态及版本后运行下列命令。把生成的行插入现有核验表 tbody，再执行全稿校验。任一方向缺列时，完整方向可独立复算，缺失方向单列暂缺。

```sh
python3 scripts/cn_sources.py CN-NEW --period "$month" --url "$housing_url" --output-dir "$tmp" > "$tmp/new.json"
python3 scripts/cn_housing.py --status "$checked_status" < "$tmp/new.json" > "$tmp/new-rows.html"
```

对 CN-USED 重复以上步骤，另用文件名。`--status` 按核实结果取 verified、preliminary 或 revised。原件未提取到时刻时另传核实的 `--released`，历史加 `--history`。仅处理一份已选中的公开原表，保留实际检索时间。

## 发布制度和缺项

- 按[国家统计局年度日程](https://www.stats.gov.cn/xw/tjxw/tzgg/202512/t20251224_1962137.html)核实春节合并期。脚本对 2012 年以来的相关项目按合并口径核对。规上工业、工业利润、固投及分项、房地产开发与销售、社零的 1—2 月合计写 2 月统计期和 `data-window="jan-feb"`，口径格明确合并期。产成品存货为 2 月末存量。禁止拆分相应单月。合并期调查也须同口径。财政收支和土地出让如只有累计，优先报告年内累计，不能把累计同比写成单月同比。
- 青年调查失业率自 2023 年 12 月起单列不含在校生序列，停发月份留空。M1 自 2025 年 1 月起纳入个人活期存款与非银行支付机构客户备付金，优先可比历史。基建按历期公告附注分段。不同制度序列不跨断点连线。
- 7 天期固定利率 CN-REPO7 仅留制度调整前观测，2026 年 11 月 2 日起用 CN-ON 记录隔夜固定利率。其后 7 天期多重价位操作仍参与操作量汇总。按北京日期在冻结时确定适用编号。另一编号不入当期分母，不写当期暂缺，保留制度说明及历史。专题明确选中非当期编号时，按原编号提供 history 行或注明历史缺失原因。
- 具体口径只有近似值时，允许补充具名、可核对、同口径的公开研究转引并标 secondary。相近口径和估计仅作解释，保留原项暂缺。出现未消解冲突、证据不全或关键缺失，按现有规则披露、降级并收窄判断。
