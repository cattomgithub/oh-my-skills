# 日本研究取数与核验

适用日本 30 项、全球研究中的日本分量，以及所有报告共同的日债、美日利差、美元兑日元及日经 225。JP-ETF 主值取月末信托账面净减少。公布前调查、政策计划、实际成交披露及全球合计的日本输入单列，均不扩大日本分母。

## 执行与回退

本用户已确认个人非商业学习研究，并声明取得日本经济新闻社对本次日经 225 相关使用的许可。为本人冻结 `purpose="personal-education"`。仅限私人自动采集、保存历史、复算、制图与个人报告，不公开展示、商业分发或转授。一般任务或其他用户不得继承。本人还授权本机日本采集器使用已配置的 e-Stat API。[富途指定项目及调查](./vendor-research.md)可复用已有授权，高价值项目优先富途。以下为原表补充及回退规则。禁止在采集时注册、登录、转交凭据或绕过限制。

沿用 [STEP 2 委派](./codex-data-pipeline.md)。在任务证据目录工作，选择有 pypdf 的现有 Python 3.11+ 解释器。CSV、XML、网页、XLSX 和 ZIP 用标准库。macOS 可用 Swift 和 PDFKit 回退，扫描版春斗首页可通过 Vision 离线识别，标记 `scan=true` 时逐项对照原图。缺少依赖或识别不可靠时用隔离浏览器读原页。

```sh
jp="$skill_dir/scripts/jp_sources.py"
manifest="$tmp/codex-handoff/manifest.json"
python3 -B "$jp" --catalog
python3 -B "$jp" --api-catalog
python3 -B "$jp" --manifest "$manifest" --periods 3 > "$tmp/evidence/jp-initial.json"
```

- [采集器](../scripts/jp_sources.py)使用冻结清单的范围、用途、时区截止。专题或补采可传 `--metrics JP-GDP JP-CONS JP-EQUIP`，只取冻结范围内的子集。独立检查不传 manifest 时默认只取 JP，无专项授权。另选 XA-NIKKEI 时须明确个人用途。禁止用独立检查改写冻结条件。
- `--periods` 为每组目标观察期数，1–365，受目录可用长度限制。工资、GDP 可取同版历史。单一最新月报仅代表该版。春斗保留年内所有可得轮次，政策保留多个财年及计划，派生项保留所需分量。更早时点按发布档案逐期回查，尤其是统计局滚动页面、旧版短观与决算，不将今天下载的修订值回填首发。
- 输出只作候选。检查 `rows`、`evidence`、`attempts`、`issues`、`missing`、`browser_tasks`、`surveys` 和 `survey_search`。返回码 2 表示已有结果仍需补核，保留成功项并逐项处理。返回码 0 也须核实原件和时点。退回较早一期时写明最新一期缺口与滞后。报告分母内所有缺证项保留暂缺和原因。
- 由采集模型在浏览器核对真实数据页、链接、表头、发布版本和可得时间。传 `--file 原始URL 文件` 可复用目录或文档，支持重复指定。PDF 可改用保留表头和日期的 UTF-8 可见原文。文件只匹配脚本原来会读取的 URL。加 `--offline` 时须同时提供目录及所需原件。解析仍失败时允许依据原件人工核实后入账。记录网页或原表的真实地址，不能将本地路径、哈希当来源。
- `published_month` 或 `publication_day` 为公开精度，日期按日本当地日末作可得上界，月精度按月末作保守上界，写清精度及原始证据。不得把上界当作日内发布时间，历史复盘或同日调查以可核验的实际先后为准。季度 GDP、工资和调查版本不得混用。行情另记 `quoted`。缺 `released` 的候选须查证实际可得时间，不能用检索时间、报价或公告日程代填。
- 交接时重映射唯一 id 与有序 inputs，给各原始行填机构、统计期、数值、单位、口径、出处、发布与检索时刻。下述 series、vintage、item、horizon、start、end 等放入 `extra_attrs`，只写名称，HTML 自动加 data-。每编号选一个 current，同口径旧期和首发版作 history，附加信息和分量用 input。派生结果用 derived、access=null，并按分量顺序逐个链接。调查缺证独立于实值。

## 统计接口与发布版本

[接口客户端](../scripts/jp_api.py)用 curl，经 HTTPS 向固定官方地址读取数据。运行环境需要可用的 curl。只有本人 `personal-education` 且本次选中了相关表时才从 macOS 登录钥匙串读取服务 `jp.go.e-stat.api`、账户 `MacroResearch`。不得在提示词、命令参数、环境变量、链接、异常、证据或交接文件内写应用 ID。注册 API 的响应会回显 ID，禁止直接保存响应。只保存采集器输出的公开字段和数据摘要。无法读取时记录状态，继续匿名接口和原件。其他用户不得继承个人凭据。

- [e-Stat 3.0](https://www.e-stat.go.jp/api/api-info/api-spec) 用 getMetaInfo 核实表、字段、地区和单位，getStatsData 分页查询，getStatsList 定位跨年海关表。仅以采集器给出的公开统计表详情 URL 作为注册接口的出处，`access=personal-authorized`。不要将查询请求写入报告。参见[使用条款](https://www.e-stat.go.jp/api/terms-of-use)与[署名说明](https://www.e-stat.go.jp/api/api-info/credit)。
- [Dashboard](https://dashboard.e-stat.go.jp/static/api?language=ja) 无需登记。按指标代码、调查、频率、地区、原值或季调、单位、基期与速报标志过滤。出处使用采集器返回的完整公开查询，`access=free-anonymous`。独立的 e-Stat 公开月报文件和各部门原件同样可匿名核验。
- `--api-catalog` 列出可用编号、表号和系列。独立测试使用 `--api-only`，只检查 API 数值、分量和口径，缺少原件和首发时刻，返回 0 也不代表报告已验收。正式运行省略该选项。仅查原件用 `--no-api`。`--offline` 不读取钥匙串或网络，仅复用指定公开原件。
- 完整采集的顶层 `rows` 是发布原件和同版派生结果，`missing` 跟踪主来源缺口。另查 `api.rows`、`api.supplements`、`api.trade_details`、`api.evidence` 和 `api.issues`。独立诊断直接返回该 api 对象。`api.missing` 仅反映能否取到对应系列的数值候选，不能代替时点审核。跨资产、分量和检查值不扩大日本分母。
- 发布方原件和 API 分别以 J、JA 开头的行号关联。核对 `api.checks` 中的指标、系列、单位、统计期和最新已知版本。先看 `different_vintage` 和 `later_snapshot`，再审查 `conflict`、`different_base`、`unit_mismatch`、`check_unrounded_levels` 和末期滞后。不得挑选恰好同值的旧版。冲突未消解时保留证据、写入风险并按规则处理置信度。中间缺期禁止插值或跨缺口连线。
- `open_date` 是表公开日，`updated` 是数据库更新日，`table_opened` 来自公开详情页的日本时间。`edition_available` 只在表号、公开日、更新时间日期和截止均匹配时给出，代表该表版本的可用时间，不能用作每条数据的首发时间。未核实发布时刻的行留在候选区。历史复盘拒用截止后才更新的表，`snapshot_only` 只能帮助定位原件。重新核实原件后才可填 released。缺原件时可从 `api.fallback_ids` 核验全国 CPI 或家庭金额的同版数据，仍须核对当期与修订版本。
- GDP 实际季调表 [0003113542](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003113542) 分开读取环比、折年率和内外需贡献。名义季调表 [0003109785](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003109785) 复算两项占比。API 计算保留有序 inputs，正式交接用带发布时刻的同版分量重新计算。内阁府旧季度首发、二次、最新版本下的历史值分列。
- CPI 表 [0004052037](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0004052037) 选同比字段 3，东京 13100、全国 00000，综合 0001、剔生鲜 0161、再剔能源 0178。按[统计局基期说明](https://www.stat.go.jp/data/cpi/2025/sokyu.html)沿用各基期公布的同比，2025 年各月同比保留 2020 年口径。table_base_year 和 base_year 分列。基期、分类或单位不匹配就回查，禁止用拼接后的指数重新计算同比。东京工作簿最后一个月是速报，之前为确报。
- 家计表 [0002070001](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0002070001) 全国 00000、金额 01、消费支出 059、家庭类型 03。Dashboard 补齐实际同比、工资、季调失业率及历史。工资保留速报、确报和后续修订。工业生产指数相邻月复算只核验工作簿。M2 将亿日元换成十亿日元，优先和日银后续修订的未季调月均余额按公布精度比较，`rounded_match` 标注舍入。
- 海关接口按 00350300 动态定位全国概况商品表，只取中、美两个伙伴的机械及运输设备出口、矿物燃料进口，金额千日元，按月份标记版本。明细不能相加替代全国贸易数据。正式台账用海关月报及其 XML，保留同月各公告 edition，排除上旬和前二十日。

## 十项研究补充

个人日本区域和全球报告在首次冻结时纳入以下十项。专题按研究问题选择。沿用已经冻结的旧任务，不追加未选择的编号。所有补充写入 `scope.supplements`，只允许 input 或 history，缺证也需登记暂缺，不计入 current、critical 或覆盖率。命令行的 `--supplements all` 是独立测试简写，清单模式禁止超出已冻结范围。正式交接读取 `api.supplements`、`supplement_releases` 和 `missing_supplements`，按原始来源与发布版本逐行确认。JS 开头的行号表示补充原件。

| 编号 | series 与频率 | 来源和口径 |
| --- | --- | --- |
| JP-MACH | MACH 月 | [0003355222](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003355222) 民间机械订单剔船舶和电力，季调，百万日元。MACH-MOM 仅作相邻月复核，不能作为独立台账行 |
| JP-LEAD、JP-COINC | LEAD、COINC 月 | [0003446461](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003446461) 先行、一致 CI，2020 年为 100，点 |
| JP-SERVICECPI | SERVICECPI 月 | 全国 CPI 0220 服务同比，% |
| JP-PROFIT、JP-ACTCAPEX | PROFIT、ACTCAPEX 季 | [0003060191](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003060191) 非金融保险业全规模法人经常利润、剔软件名义设备投资实绩，未季调，百万日元。与短观计划分列 |
| JP-WATCH | WATCH 月 | [0003348423](https://www.e-stat.go.jp/stat-search/database?statdisp_id=0003348423) 全国季调景气现状方向 DI，点。前景 WATCH-OUTLOOK 作为同编号附加行 |
| JP-FIXEDPAY | FIXEDPAY 月 | Dashboard 0302020001000030000，固定支付工资同比，含加班、不含奖金，%。核厚劳省工资指数表 |
| JP-IMPORTJPY、JP-IMPORTFX | IMPORTJPY、IMPORTFX 月 | Dashboard 0703060401000030010、0703060402000030010，日元和合同货币计价进口物价同比，2020 年基准，%。核日银 CGPI |

固定工资和两项进口物价的当月速报填 flash、preliminary，确报及历史已修订月填 final 并记录原件实际状态。分析时同看机械订单、短观计划、企业投资实绩与 GDP 设备投资占比。对照两种计价的进口物价、服务 CPI、固定工资与实际消费，区分汇率、成本和购买力变化。

### 七项原始文件回退

完整采集同时核对 e-Stat 注册接口和[公开工作簿](../scripts/jp_public.py)。无注册凭据、注册表不可用或只需匿名取数时，原表可独立取得。用 `--no-api --metrics JP-ETF --supplements all --periods 3` 复测原件，`--api-only` 不查原件。仅在已选择的补充范围内运行，原始记录见 `supplement_releases`。

| 编号 | 匿名原件与校验 |
| --- | --- |
| JP-MACH | [内阁府机械订单](https://www.esri.cao.go.jp/jp/stat/juchu/juchu.html)主要需求者长期表，季调月次的民需、剔除船舶与电力，百万日元。按对应月发布页核对日期。 |
| JP-LEAD、JP-COINC | [景气动向指数](https://www.esri.cao.go.jp/jp/stat/di/di.html)长期表的标准 CI 先行、一致列，核对 2020 基期及目录发布日。避开参考列、DI 和累计 DI。 |
| JP-WATCH | [景气观察工作簿](https://www5.cao.go.jp/keizai3/watcher.html)全国季调分领域合计，两张方向性表分别取现状与前景，用[月度发布目录](https://www5.cao.go.jp/keizai3/watcher_index.html)匹配版本。 |
| JP-SERVICECPI | [统计局月报公开文件](https://www.e-stat.go.jp/stat-search/files?page=1&layout=dataset&toukei=00200573&cycle=1)表 2-1，商品与服务分类全国月次同比，地区 00000、服务 0220。使用原表公布同比及其基期。 |
| JP-PROFIT、JP-ACTCAPEX | [财务省法人企业统计](https://www.mof.go.jp/pri/reference/ssc/results/data.htm)的[公开季度文件](https://www.e-stat.go.jp/stat-search/files?page=1&layout=dataset&toukei=00350600&cycle=2)，表 2 取全规模经常利润，表 8 取全规模新设额合计及其中软件。均为未季调、剔除金融保险业，目录财年的 1–3 月归下一自然年 Q1。 |

- 七项公开工作簿原始行使用 `free-anonymous`。依次引用采集器返回的 `source` 文件与 `directory` 版本页，保留文件真实地址。机械订单和景气观察引用对应月的版本页。法人表 2、8 的 `vintage` 写文件 `statInfId`，不要把开放文件和注册数据库表混用。
- 若同一期有多条来源，先核查版本与精度。同版吻合保留一套台账和复核证据。优先使用有可得时间的同口径原件，原件失败可按已核实的注册表版本回退。检查 `api.checks` 和 `missing_supplements`，冲突和历史缺期不得静默覆盖。滚动表的版本时间仅证明该版历史何时可见。
- 原件失效、工作簿换版或目录未覆盖历史月份时，用浏览器核对对应发行档案。仅有统计期和日期的材料按公开日末保守处理，未找到可靠同口径版本时保留暂缺。

## 日本 30 项

以下列出正式 series 及额外口径。月用 YYYY-MM，季用 YYYYQn，日用 YYYY-MM-DD，春斗用 YYYY，日本财年用起始年 FYyyyy。

| 核验项 | 取数、版本和校验 |
| --- | --- |
| JP-GDP、JP-ANNUAL | [内阁府历年目录](https://www.esri.cao.go.jp/jp/sna/data/data_list/sokuhou/files/files_sokuhou.html)按发布日选择实际季调环比 REAL-QOQ 和折年率 REAL-SAAR，均为 %。分别读取 ritu-jk 和 nritu-jk。国内需求 DOMESTIC、净出口 NET-EXPORTS 的季度贡献用 kiyo-jk，单位百分点，归 JP-GDP input。vintage 为 first 配 preliminary、second 或 revised 配 revised，第一版历史另列。 |
| JP-CONS、JP-EQUIP | 同版 gaku-mk 名义季调结构占比 CONS-SHARE、EQUIP-SHARE。私营企业设备投资排除住宅，不能用年度占比或增长贡献代填。 |
| JP-FORECAST | [日银展望](https://www.boj.or.jp/en/mopo/outlook/index.htm)用发布月，REAL-GDP-MEDIAN 取委员实际增速预测中位数 %，horizon 为目标财年。当前代表取本财年，比较时固定目标年，区间不取均值。 |
| JP-MFG、JP-NONMFG、JP-CAPEX | [短观摘要](https://www.boj.or.jp/en/statistics/tk/index.htm)的大型制造业和大型非制造业实际景气 DI 均用 LARGE-DI，单位点。下一季预测用 LARGE-OUTLOOK 作 input。大型全行业含土地、不含软件和研发的投资计划同比用 LARGE-ALL-LAND 和 %，horizon 写实际计划财年。3 月调查可能同时列两财年，核对 Forecast 栏。 |
| JP-TOKYO、JP-TOKYOCORE | [东京都区部](https://www.stat.go.jp/data/cpi/sokuhou/tsuki/index-t.html)的综合和剔生鲜同比用 TOKYO-ALL、TOKYO-EX-FRESH。中旬速报用 flash 配 preliminary，确报用 final。核查基期。 |
| JP-CORE、JP-CORECORE | [全国月报](https://www.stat.go.jp/data/cpi/sokuhou/tsuki/index-z.html)第 2、3 项，同比 %。JP-EX-FRESH 剔生鲜，JP-EX-FRESH-ENERGY 再剔能源。 |
| JP-WAGE、JP-REALWAGE | [厚劳省](https://www.mhlw.go.jp/toukei/list/30-1a.html)先查工资指数第 1 表再查概况。5 人及以上事业所全部产业现金工资总额名义、实际同比用 CASH-YOY、REAL-EX-RENT-YOY。实际工资按剔除自有住房估算租金的指数平减。速报 flash、确报 final。 |
| JP-BASE、JP-PAY | [连合历次春斗](https://www.jtuc-rengo.or.jp/activity/roudou/shuntou/)用 BASE-ONLY 的明确披露纯加薪样本、TOTAL-INCL-STEP 的含定期晋薪总涨幅，均为加权 %。item 写轮次数字，sample 分别填各自工会数量。first、interim、final 依次配 preliminary、revised、verified。 |
| JP-UR | [劳动力调查](https://www.stat.go.jp/data/roudou/sokuhou/tsuki/index.html)全国季调完全失业率 UR-SA，%。 |
| JP-HHSPEND、JP-REALCONS | [家计调查](https://www.stat.go.jp/english/data/kakei/156.htm)第一组两人及以上家庭，HOUSEHOLD-2+ 名义日元、HOUSEHOLD-REAL-YOY 实际同比 %。不取第二组工薪家庭。 |
| JP-IP | [e-Stat](https://www.e-stat.go.jp/stat-search/files?page=1&layout=dataset&toukei=00550300&tstat=000001022877&cycle=1&tclass1=000001078035&tclass2val=0)定位月报，工作簿「鉱工業」Production 季调环比 PRODUCTION-SA-MOM，% 。查同版 PDF 第一页或[经济产业省](https://www.meti.go.jp/statistics/tyo/iip/result-1.html)回退。flash 初值、final 确报。Dashboard 的季调水平和复算环比只供交叉核验。 |
| JP-FXINT | [财务省](https://www.mof.go.jp/policy/international_policy/reference/feio/data/index.html)的 INTERVENTION 为实际公告期总额，亿日元，start、end 为起止日，period=end。零值须有原文。季度披露后再列 QUARTER 合计、DAILY 逐日交易及 item 方向、horizon 季度，均为 input。 |
| JP-RATE | [政策决定](https://www.boj.or.jp/en/mopo/mpmdeci/index.htm)按公告日，CALL-TARGET 为无担保隔夜拆借利率目标，%，包括维持会议。中性利率仅用 NEUTRAL-ESTIMATE input，注明估计、method、来源及模型假设，不视作政策目标。 |
| JP-BUY | [日银月度实绩](https://www.boj.or.jp/en/statistics/boj/fm/juqf/index.htm)的 JGB-ACTUAL 用当月国债买入，亿日元。季度计划 JGB-PLAN、[分期限操作](https://www.boj.or.jp/en/statistics/boj/fm/ope/index.htm) JGB-AWARD 另列 input。月度操作表按要约日取常规固定利率国债中标额，剔除浮息与通胀挂钩债，item 为剩余期限。报价、中标面额和资金结算数分开。 |
| JP-ETF | 月度主值 ETF-BOOK-DECREASE 为 ETF 信托账面净减少。以[每旬账户](https://www.boj.or.jp/en/statistics/boj/other/acmai/index.htm)相邻月末 ETF-BOOK 复算，排除 J-REIT。[年度计划](https://www.boj.or.jp/en/mopo/measures/term_cond/etf_s1.htm)用 ETF-PLAN、十亿日元/年，另记决议日及生效月。只有明确披露月度市场实际成交金额才另加 ETF-SALES、亿日元。计划、成交额及原始余额仅作 input。成交额未披露不影响主值。 |
| JP-JGB10、JP-JGB30 | [财务省日表及历史 CSV](https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/index.htm)查 10Y、30Y，series=JGB10、JGB30，%，[东京 15 时观察，下一营业日 09:30 发布](https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/qa.htm)。日英当期与历史四表逐版核对 jgb_editions，可传 --market-calendar 核实休市并读取[先前留存的观测](./snapshots.md)。若末期滞后，复查日文表和假期，保留最近可核实日并披露时滞。 |
| JP-DEFICIT | [会计检查院](https://www.jbaudit.go.jp/report/)一般会计决算，GA-BALANCE，万亿日元，赤字为负。采用其已调整的税収等和財政経費，按原表精度计算，注明分量有舍入。查[定义及注 11–13](https://report.jbaudit.go.jp/org/r06/2024-r06-0712-0.htm)及[财务省决算](https://www.mof.go.jp/policy/budget/budger_workflow/account/index.html)。不得代入总收入、法定结余或基础财政收支。 |
| JP-TRADE、JP-EXPORT、JP-IMPORT | [海关月报](https://www.customs.go.jp/toukei/shinbun/happyou_e.htm)优先 XML，失败查同版 HTML、PDF。全国未季调日元余额 BALANCE 用百万日元，出口 EXPORT-YOY 和进口 IMPORT-YOY 为金额同比 %。各自标 provisional 初值、detailed 详值或 revised 修订，收支按较早阶段。 |

## 计算与派生录入

使用 [jp_calculate.py](../scripts/jp_calculate.py) 复算。输入为两个 JSON 对象的有序数组，逐项含 id、metric、series、period、value（纯数字）、unit、vintage 和带时区的 ISO released，role=input。各输入用派生结果所属的编号，引用原件。报告检验使用相同公式。

```sh
python3 -B "$skill_dir/scripts/jp_calculate.py" JP-CONS "$tmp/evidence/cons-inputs.json"
```

| 结果 | 左、右输入顺序 | 算法 |
| --- | --- | --- |
| JP-CONS | CONSUMPTION-SA、GDP-SA | 同版同季名义十亿日元相除乘 100，四舍五入至两位 % |
| JP-EQUIP | EQUIPMENT-SA、GDP-SA | 同上 |
| JP-DEFICIT | ADJ-REVENUE、FISCAL-EXPENSE | 同一财年一般会计调整后收入减含利息的财政经费。两行及结果的 vintage 均为 FYyyyy |
| JP-ETF | ETF-BOOK、ETF-BOOK | 前月末减本月末，千日元，结果为本月 ETF-BOOK-DECREASE，口径写“账面净减少”，不填 vintage。以较晚分量可得时刻入账。正为减少、负为净增加，零变化可记录。相邻月缺一则当月暂缺。不得解释成市价成交额。 |
| JP-ACTCAPEX 公开表 8 | CAPEX-TOTAL、CAPEX-SOFTWARE | 同季同文件原表新设合计减软件，百万日元。两项 input，结果 ACTCAPEX 用 derived、history，三行用相同文件 vintage。注册接口的 225 字段已剔软件，直接记录原始 history。 |

旧台账若以实际成交额为主项，修订时保留原始凭证和历史含义，按授权更新范围重新取得两个月末余额并复算。禁止把成交金额直接改名为账面净减少。预处理若只填净减少额本身，正负方向按该指标的符号填写。若比较两个月的净减少额，变化量为两次净减少额之差。

## 公布前一致预期

JP-GDP 取首次公布的实际 GDP 季调环比，跨年 2 月对应上一年 Q4。JP-CORE 取全国剔生鲜 CPI 同比。JP-RATE 取本次会议的目标水平。排除折年率、修订预测、东京物价、综合 CPI 和单次加息幅度。

- 默认按首发日查 Scotiabank 周报的 Consensus 及 [GGMA 公开文章](https://ggma-app.com/public-articles)的 Day Ahead 日历。后者只接受标有 consensus 的相应行，检查公开及更新时刻。目录日期仅作定位。按日本当地日期与首次发布匹配。显式 `--week YYYY-MM-DD` 只查指定周报。周报只有日期时按多伦多当日日末作为可得上界，标注精度。
- `survey_search` 中 B 级表示已有公开调查，仍可继续补查 A 级。逐源查 Reuters、具名机构前瞻和保留原始时点的公开日历。保留分歧，不混入前值或机构自身预测。只使用免费匿名来源。证据不全且不能确认时序的 `lead` 仅供检索。
- 每次可多次传入 `--survey-file FILE`，UTF-8 CSV 可合并多个来源。必填 metric、period、series、value、unit、agency、source、released。其余列可空或省略，已知时刻使用含时区的 ISO 格式。旧格式文件继续可用。

```csv
metric,period,series,value,unit,agency,source,sample,method,frozen,released,first_release,grade
```

| 证据 | 使用规则 |
| --- | --- |
| A 完整调查 | 样本、统计方法、冻结时刻、公开时刻、同口径首发时间齐全。冻结 ≤ 公开 < 首发 ≤ 截止。允许 surprise，按首发实值减调查值计算百分点。 |
| B 具名公开预期 | 调查字段不全，但可核对统计期、口径、数值及首发前公开的原始快照。保留 consensus，来源格明示 B 级及未披露字段，不计算或宣称预期差。 |
| C 机构观点 | 单家预测或方向性观点仅作研究参考。CSV 中单家数值预测必须显式 grade=C，返回 reference。文字观点直接进入公开研究参考，不能替代调查。 |

CSV 未填 grade 时按证据完整性选 A 或 B。显式 A 缺证、时间倒置或口径错误会报错，保留其他有效行。A、B 交接将 grade 写入 `extra_attrs` 的 `survey-grade`，已有字段 sample、method、frozen 如实填写。没有分级标记的旧调查仍按 A 校验。用 for 关联同编号、同统计期、同 series、basis、unit 的首发实值。修订后另存初值 history。只有 C 或无法证实预期时，另保留暂缺调查行。

调查与首发同一日本自然日时必须有可核对的具体时刻，两行都标 `exact=true`，不能以日末或预告时刻判断先后。全国 CPI 优先查 e-Stat 公开月报表 1-1 的实际公开时分，核对 `time_source`，若只有日期则同日调查暂留线索。未公布时仅允许按已核实的官方日程填 scheduled，关联当期暂缺行，不算预期差。

## 正文取舍

保持 30 个核验编号和 10 项补充的角色。按 `research` 和当期问题选择正文，降权不改变采集、关键项或覆盖率。

- 优先对照春斗纯加薪、固定支付工资、实际工资、全国服务 CPI 和实际消费。将日元与合同货币进口价格配对，结合汇率和能源价格分辨成本冲击，勿将二者差额直接当作汇率贡献。
- 用法人经常利润、核心机械订单、短观计划、法人实际投资核验企业扩张意愿与执行。范围和软件、土地口径不同，比较方向，避免直接计算兑现率。
- 常规降权 JP-ANNUAL、JP-HHSPEND、JP-CONS、JP-EQUIP、JP-DEFICIT、JP-TOKYO、JP-COINC。跨国可比、长期结构、财政、食品冲击和周期转折专题再展开。JP-JGB10 与 XA-JP10 共用原件、分别入账，正文只解释一次。
- JP-FORECAST 看同一财年修正，JP-PAY 看春斗轮次和样本，JP-UR 看就业转折，JP-FXINT 看实际干预事件，JP-TRADE 看能源或外需结构变化，JP-LEAD 和 JP-WATCH 看预警或与实际数据背离。未更新时沿用最近可得版本并标出统计期，不反复解释旧数。
- 延迟披露时区分观察期、发布日和版本。春斗扫描件对照原图。财政决算按财年核实勘误。日债、美债、汇率和股票分别标本地报价与可得时刻。重要时滞确实影响判断时才按 stale 处理，正常发布周期不自动降级。

## 相关行情与全球分量

- XA-NIKKEI 优先富途 JP..N225 日线，回退依次尝试[日经官方英文 CSV](https://indexes.nikkei.co.jp/nkave/historical/nikkei_stock_average_daily_en.csv)、日文 CSV 和[日线表](https://indexes.nikkei.co.jp/en/nkave/archives/data)。确认收盘而非盘中，NK225、点、personal-authorized。常规东京收盘自 2024-11-05 起为 15:30，之前 15:00。特殊日回查公告。保留所用日期及历史覆盖，缺日不补。不把该许可用于其他指数、调查或第三方。日经实现波动率沿用[专题规则](./policy-data.md)。
- XA-JP10 可与 JP-JGB10 共用原件，分别入账。XA-SPREAD 只按同日 XA-US10 减 XA-JP10 再乘 100 得 bp，按[美国复算](./us-research.md)核验，两地休市不填补。XA-USDJPY 优先[日银美元兑日元](https://www.boj.or.jp/en/statistics/market/forex/fxdaily/index.htm)东京 17 时买价 BOJ-17-BID，日元/美元。原件缺口才用 ECB-CROSS，取[欧洲央行](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml)同日同快照 EURJPY 除以 EURUSD，核实两行 quoted 相同，依次链接两项 input。不同来源的报价时间分列，避免混算实现波动率。
- GL-CBASSETS 日本分量取 [BIS CBTA](https://data.bis.org/topics/CBTA) 同频断点调整美元总资产 JP-CB。GL-MONEY 取[日银](https://www.boj.or.jp/en/statistics/money/ms/index.htm)未季调 M2 月均余额 JP-M2 和 [BIS 月末汇率](https://data.bis.org/topics/XRU) JPY-PER-USD。使用[匿名批量包](https://data.bis.org/bulkdownload)避开单序列接口故障。均只作 input，按[全球合计](./data-sources-guide.md#全球流动性合计的输入)四地同期间计算，不能以日本输入表示合计已完成。
