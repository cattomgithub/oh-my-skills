# 中国研究取数与复算

适用单独中国、全球和使用中国指标的专题。以 [metric.md](./metric.md#中国) 的 82 个 CN 编号为准。区域模式另查全部跨资产项。冻结任务后，按实际发布期定位原件，核对版本和发布时间，再生成十格台账。脚本返回的是候选，检索时刻不能代替发布时刻，网页回退也需要独立复核。

## 本人的研究用途

当前用户已说明仅作个人非商业学习研究，确认以下范围的许可。首次冻结使用 `"purpose":"personal-education"`，无须再问。许可限本人研究、私人保存和私人报告，不随 Skill 转移给其他用户、公开发布或商业用途。依赖该许可的原始行写 `data-access="personal-authorized"`，其他公开原件写 `data-access="free-anonymous"`。转引另写 `data-source="secondary"`。没有相应许可时只用独立可用的公开来源，受限项保留暂缺及原因。禁止登录、试用、终端、带密钥请求和绕过访问限制。

| 发布方 | 授权与取数边界 |
|---|---|
| 标普全球 | 采集中国制造业、服务业的公开月报和新闻稿，含总指数、其中可得的分项、历史及私人制图。保留当期冠名（如财新、RatingDog）、版次、统计月、调整口径及原文定位。新闻稿只描述方向的分项不能猜数字，未开放的订阅库不在采集路径内。 |
| 中国外汇交易中心、中国货币网 | 可直接采集 DR007、R007、3M Shibor、中间价、16:30 在岸收盘、CFETS 人民币指数并在上述用途内处理、存储和制图。日终加权区别于 FR007、FDR007 定盘。按实际观测日记录各项，周指数注明篮子版本。 |
| 中债 | 采集同一估值机构的国债到期曲线 1、2、3、5、10、30 年，商业银行同业存单 AAA 1 年及中短期票据 AAA 3 年。只用对应到期点。核对交易日和曲线全称。 |
| 香港财资市场公会 TMA | CN-USDCNH 只在确有必要时人工少量、非系统地引用已延迟至少 24 小时的 [Spot USD/CNY (HK) Fixing](https://benchmark.tma.org.hk/benchmark/marketdata)。不自动查询、不按日积累、不作为时序或图表输入。例行任务不逐次摘取。无符合条件的单次引用则保留暂缺，不能用实时 CNH 行情代替。 |

TMA 单次引用在一份报告中最多一条数值行，角色为 `current`，单位 `人民币/美元`，标 `data-use="one-off"`。统计期为香港当地定盘日，`data-quoted` 是定盘时刻，`data-published` 是最初发布时刻，`data-released` 是延迟版本经核实的实际可得时刻。最初发布到可得至少 24 小时，且后者不晚于截止及检索时间。不得从最低延迟倒推可得时刻。静态校验能检查单稿内的条数和时序，跨报告的使用频率由主笔和独立审阅者确认。[许可问答第 8、11 问](https://www.tma.org.hk/TMA%20Notice%20on%20Licensing%20Regime%20with%20FAQ.pdf#page=6)

## 采集入口

命令从 Skill 目录运行，`$tmp` 指向本次独占暂存目录，每次抓取使用新的输出目录。不要覆盖原始版本。失败码 2、缺列、空表、错误页或不匹配的期次都要改查对应的公开原件。保留已取得的其他分量。不要在 HTML 报告暴露本地文件、密钥或会话。

脚本以 Python 3.11+ 运行。以下命令的 `python3` 代表所选解释器。仓库根目录有可信的本项目虚拟环境时，可从 Skill 目录用 `../.venv/bin/python3`。海关 XLS 和 PMI PDF 的可选解析依赖分别为 `xlrd` 和 `pypdf`，本次验证版本为 2.0.2 和 7.4.2。缺少依赖时仍可核对公开工作表或使用下述公开新闻稿文本回退。

```sh
python3 scripts/cn_sources.py --catalog
python3 scripts/cn_sources.py "$metric" --period "$period" --url "$release_url" --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source cfets --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source chinabond --date "$day" --output-dir "$tmp"
python3 scripts/cn_markets.py --purpose personal-education --source pmi --month "$month" \
  --manufacturing-url "$manufacturing_pdf" --services-url "$services_pdf" --output-dir "$tmp"
```

- [cn_sources.py](../scripts/cn_sources.py) 的目录给出每个编号的处理程序、原件入口、预期标记和计算依赖。按年 `YYYY`、季度 `YYYYQn`、月 `YYYY-MM` 或操作日 `YYYY-MM-DD` 指定期次。先在发布机构定位该期公告，给出具体 `--url`，可重复提供。按 `sources` 中的 `observation`、`component`、`calculator_inputs`、`operations` 等逐份检查。只有正文片段时回原表读数，`missing`、`errors` 和 `needs_web_check` 说明需补核事项。海关旧 XLS 可用可选依赖 `xlrd` 读取，直连失败时从官网取公开原件并加 `--xls-file "$sheet" --retrieved "$retrieved_with_offset"`，`--url` 保留单个实际海关附件或发布页。导入时间与原始检索时间分列，不执行宏。
- [cn_markets.py](../scripts/cn_markets.py) 返回 `rows` 和 `evidence`。中债可选估值日。中国货币网读取发布方公开快照，`--date` 用来校验日期，不能据此请求任意历史。周度、日度快照可不同日，禁止拼接成同日数据。CN-USDCNY 必须标 `data-quoted` 为北京当日 16:30，周指数用点，汇率用人民币/美元，利率用 %。历史回查发布方公开日表或同版存档，缺日不延用。外汇局[人民币中间价日表](https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do)以每 100 美元报价时除以 100，中国货币网每美元报价不重复换算。
- 在[标普全球 PMI](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi)定位两份中国公开新闻稿，使用各自指向 `/Public/Home/PressRelease/` 的完整链接，去掉阅读器页码。可选 `pypdf` 读取 PDF。无法直接读取时用浏览器核验同一公开原文，将全文保存为 UTF-8 纯文本，保留原 URL，加 `--manufacturing-text` 或 `--services-text` 并指向相应文本文件。另记实际检索时刻。校对当月值、前值和 50 荣枯线，服务业取经营活动指数，勿取综合产出。脚本优先定位标题值，另按公开全文抄核各项实际披露的分项，使用所属编号的 `input` 行，历史标题值用 `history`。缺一份保留另一份的有效候选。
- 原始值的授权、出处、单位、统计期、版本、报价和实际可得时间经核实后才可写入报告。正文一律说明来源限制。任务原约定发生变化时重新判断用途。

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
| CN-INFRA、CN-INFRAEX | 优先直接取公告明示的含或不含电热气水累计增速。旧口径重建须能证明金额可比，结果写 `comparable=true`。依次用本年另一口径金额、当年电热气水、上年同期另一口径金额、上年同期电热气水。统一为累计亿元、同 vintage 和 basis。计算含口径用 `INFRA-EXCL` 加 `UTILITIES`，计算剔除口径用 `INFRA-INCL` 减 `UTILITIES`，然后比较两年金额。不能直接对增速做加减。 |
| CN-LOANS、CN-HH、CN-CORP | 首选当月新增官方原值，其次具名同口径原文转引，最后用当月及上月年内累计新增金额做差。1 月只取 1 行。分别用 `YTD-LOANS`、`YTD-HH`、`YTD-CORP`，亿元、同 vintage 和 basis，每行需确认 `exact=true`。精度不足、仅有余额、跨年、口径修订不明时保留累计信息并将精确单月值记暂缺。社融的实体贷款不能顶替全部贷款。 |
| CN-CORP、CN-CORPBAL | 常规宏观研究采用央行「企（事）业单位」范围，新增、余额及分量均写 `data-sector="enterprise-institution"`。若专门研究纯企业，使用独立证据和 `enterprise`。注明范围，不把宽口径变化全数归因于民营企业或私人资本开支。 |
| CN-TREASURY | 优先月度国债毛发行直报，未列时按实际发行日归月，逐笔用 `BOOK-ENTRY` 或 `SAVINGS`，亿元、唯一 id，续发只算新增金额，核清当月各类发行后标 `complete=true`。计划、发行上限和政府债净融资均不替代。缺类别时列已核部分并保留总额暂缺。 |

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
- 7 天期固定利率 CN-REPO7 仅留制度调整前观测，2026 年 11 月 2 日起用 CN-ON 记录隔夜固定利率。其后 7 天期多重价位操作仍参与操作量汇总。超出制度适用期的当期项说明原因，保留历史和原编号。
- 具体口径只有近似值时，允许补充具名、可核对、同口径的公开研究转引并标 secondary。相近口径和估计仅作解释，保留原项暂缺。出现未消解冲突、证据不全或关键缺失，按现有规则披露、降级并收窄判断。
