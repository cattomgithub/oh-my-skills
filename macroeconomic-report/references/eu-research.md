# 欧洲取数流程

适用于全球、欧元区、英国和涉及其分量的专题。正式目录含 EU 30 项、UK 3 项。四项公布前调查附在原编号下，`EU-SMA-ESTR` 仅为预先冻结的可选专题。

## 范围和执行

本用户已声明取得 ICE 荷兰 TTF 和 S&P Global 欧元区 PMI 的个人学习研究授权。按本人私人、非商业、不对外发布的用途，冻结 `purpose="personal-education"`。仅 `EU-TTF` 与 `EU-PMIMFG`、`EU-PMISVC` 的相应原件使用 `personal-authorized`。其他使用者、一般用途、对外分发、其他产品与其他数据商不继承。不要登录、传凭据、购买、注册、接受其他服务条款或绕过访问限制。公开二手来源须核对其自身许可。

沿用 [STEP 2](./codex-data-pipeline.md) 委派、补采和证据目录。执行器先运行以下命令，后续补采另存新文件。

```sh
eu="$skill_dir/scripts/eu_sources.py"
manifest="$tmp/codex-handoff/manifest.json"
python3 -B "$eu" --catalog
python3 -B "$eu" --manifest "$manifest" --periods 12 > "$tmp/evidence/eu-initial.json"
```

- 使用已核验的任务清单，不另设截止时刻和用途。可用 `--metrics` 限定清单中的子集。计算项目自动带出输入，范围外分量仅用 input 或 history。独立测试可用 `--purpose personal-education --as-of 2026-12-30T10:00+08:00 --metrics EU-CORRIDOR EU-ESTR-DFR`，未声明用途时禁用授权输入。
- `--periods` 是每个来源每项的观察期数上限，按需保留额外同日计算分量。可重复传入 `--sma-round YYYY-MM`、`--hicp-release 2-DDMMYYYY-ap`、`--week YYYY-MM-DD`。按发布机构真实目录选版本。历史研究使用当时的发布原稿，动态下载表不能证明当时版本。
- 输出只作候选。先看 `missing`、`issues`、`attempts`、`survey_search`，再核对 `rows`、`surveys` 与 `evidence`。退出码 2 保留成功项，表示需要网页补查。遇到 403、动态表、截断或缺值，使用原站公开网页、普通隔离浏览器、原始公告或获准材料，未能核实就保留暂缺及原因，不从分母剔除。退出码 0 也需要核对原件、许可、版本和时刻。
- 同时记录来源、实际可得时间、检索时间、统计期及季调口径。下载时刻、修改时间、网页更新时间、日表交易日和预定发布日期不能直接充当首发时刻。候选 `id` 限本次运行，合并时给每行分配唯一编号，重映射有序 `inputs` 和每个链接。将下列附加字段放入交接 `extra_attrs`，HTML 自动加 `data-` 前缀。多条来源冲突按原始证据处理，禁止凭最新下载覆盖原有版本。

## 官方统计和政策

[Eurostat API](https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-introduction) 的维度和转换见 [eu_tables.py](../scripts/eu_tables.py)。记录每期成员口径，按原件用 `--area EA19`、`EA20` 或 `EA21`。脚本按截止年份选择初始口径，跨成员变动时期需分段核对。

| 指标 | 原表与字段 |
| --- | --- |
| EU-GDP、EU-DEGDP、EU-FRGDP | namq_10_gdp，B1GQ、SCA、CLV_PCH_PRE，实际季环比非折年率，查首发与修订。 |
| EU-DEIP、EU-IP | sts_inpr_m 中德国制造业 C 与欧元区工业 B–D 分列，PRD、SCA、PCH_PRE。 |
| EU-FORECAST | [ECB 历次预测](https://www.ecb.europa.eu/mopo/devel/ecana/html/table.en.html)取 Real GDP。vintage 为预测月份，horizon 为目标年份。相同目标年比较，旧表多情景或区间回查原稿。 |
| EU-HICP、EU-COREHICP | 新表 prc_hicp_minr 的 RCH_A，series 分别为 TOTAL 和 TOT_X_NRG_FOOD，后者剔除能源、食品、酒和烟草。能源 NRG 与服务 SERV 用 EU-HICP 的 input。能源基数效应须另核可比历史。 |
| EU-WAGE | [ECB 季度协商工资同比](https://data-api.ecb.europa.eu/service/data/INW/Q.U2.N.INWR.000000.4F0.GY.IX?format=csvdata)。旧 STS.Q.U2.N.INWR.000000.3.ANR 只核到 2025Q3。不可用 EWT 前瞻跟踪值或 INWX 剔除一次性支付口径代填。 |
| EU-UR、EU-RETAIL、EU-CONFIDENCE | une_rt_m 总体季调失业率，sts_trtu_m 的 G47、VOL_SLS 季调及日历调整环比，ei_bsco_m 的 BS-CSMCI 季调余额。 |
| EU-DEFICIT、EU-DEDEF、EU-FRDEF | gov_10q_ggnfa，S13、B9、PC_GDP、SCA。保留财政余额符号，负值表示赤字。 |
| EU-DFR、EU-MRO、EU-ESTR | ECB 官方日频有效利率与 €STR，用 RATE 和 %。决议日与生效日分列。€STR 在下一 TARGET 营业日发布，按交易归属日匹配 DFR。 |
| EU-SMA-PATH、EU-SMA-DIST | 按[政策手册](./policy-data.md#ecb-sma)读取[历次结果日历](https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/list_of_sma_survey_round_dates.csv)。默认最近已到公布日的轮次，截止日当天另核时刻。DFR、MRO、MLF 各期限 P25/P50/P75，FIRST 和 SEC 两次会议各 11 档，保留零概率。首个 DFR P50 和 FIRST 0 bp 各作代表。可选 ESTR 路径只用 input/history。 |
| UK-BANK | 优先 [英格兰银行 MPC 决议](https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes)，包含维持不变的会议。用公布日作 period，会议结束日写 meeting。用 `--mpc-month YYYY-MM` 指定最近已公布轮次，必要时加 `--mpc-file` 读取原网页 HTML 或可见原文。利率变更表、BIS D:GB 只核对水平。 |
| UK-SERVICE、UK-WAGE | [ONS D7NN](https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7nn/mm23) 服务 CPI 同比，[ONS KAI9](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms) 大不列颠全经济常规周薪季调三个月均值同比，不含奖金。直取失败，用 `--ons-csv UK-WAGE "$file"` 等导入官网 CSV 或带 Series ID 和逐月行的网页原文。 |

HICP 优先查[发布目录](https://ec.europa.eu/eurostat/en/news/euro-indicators)，从终值原文回查初值。vintage=flash 配 preliminary，vintage=final 配 verified 或 revised。同一统计期初终值分别留存，数值相同也不合并。历史版本取原件，例如 [2026 年 11 月初值](https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-01122026-ap)与[完整发布](https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-17122026-ap)。

## 授权数据和市场报价

- **EU-PMIMFG、EU-PMISVC**　先按调查月查 [S&P Global 新闻稿](https://www.spglobal.com/market-intelligence/en/solutions/products/pmi)。初值同稿，终值分别在制造业和综合报告。逐个传 `--pmi-url "$pdf_url"`，有可选 pypdf 时读取 PDF。直取失败，打开对应公开稿，用 `--pmi-file "$pdf_url" "$file"` 读取该稿的 PDF 或 UTF-8 可见原文，保留 UTC 解禁时刻、冠名、调查月份与标题。取制造业总指数 MFG-PMI、服务业商务活动 SVC-ACTIVITY，单位点，vintage=flash 或 final。制造业产出指数、综合产出和前值均不可代用。只按用户授权采集和在私人研究中使用这两项，不默认扩展到全部分项、行业库或其他经济体。
- **EU-TTF**　按用户授权查 [ICE Endex 日终报告](https://www.ice.com/report/159)、[产品 27996665](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures)及[到期表](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures/expiry)。取荷兰天然气月合约 TFM 的官方日结算价，限本人采集、历史保存、复算和私人报告制图。允许具名公开同口径转引，须经自身许可核验，标 secondary、free-anonymous。现货、普通收盘、最后成交、日合约及其他交易所价格均不能代填。
- 从获准的 ICE 原件按下列列名整理 CSV 后传 `--ttf-csv "$file"`。这是规范化输入，并非假定交易所原始下载列名。只填真实结算日记录，每日一条。使用 ICE Endex、TFM、EUR/MWh，contract 为 YYYY-MM，日期为 YYYY-MM-DD，quoted 与 released 须有明确时区。prev_expiry 和 expiry 抄取相邻合约的 LTD，不能用最终结算日 FSD。要求前一合约 LTD < 交易日 ≤ 本合约 LTD，节假日查实际到期表。脚本只检查输入是否自洽，仍要回查原表。台账使用 series=TFM、contract、prev-expiry、expiry，单位欧元/MWh。换月单列说明，不把跨合约价差当作同合约涨跌。

```csv
exchange,symbol,unit,date,contract,settlement,prev_expiry,expiry,quoted,released
```

有多个月合约时也可以将结算记录按上表去掉 prev_expiry、expiry 两列，传 `--ttf-strip "$file"`。脚本尝试下载 [ICE TFM 到期 CSV](https://www.ice.com/api/productguide/spec/27996665/expiry/csv)，也可用 `--ttf-expiries "$calendar"` 读取同一产品的原表。按 Contract Symbol（例如 Jan27）和 LTD（美国月/日/年）匹配，逐交易日自动选出唯一近月。当前表可能已移除过期合约。相邻月份未覆盖时查历史原件，不能推算或用后月代替。

## 十年期主权债券

三国均按当地交易日 YYYY-MM-DD 取基准券到期收益率，保留 %，记录报价时刻、时区、实际可得时间和换券信息。核对日表列名及计价时点。不确定报价时刻时继续查源，不能填入猜测的收盘时刻或检索时刻。用同日可比分量计算，日期不齐时保留缺口及较早的公共交易日。

| 编号与 series | 一手来源和回退 |
| --- | --- |
| EU-DE10 BUND10 | [德国央行当期十年期联邦债](https://www.bundesbank.de/en/statistics/money-and-capital-markets/interest-rates-and-yields/daily-yields-of-current-federal-securities-772220)日表 BBSSY.D.REN.EUR.A630.000000WT1010.A。跳过无报价日。 |
| EU-IT10 BTP10 | 先查[意大利央行 BDS](https://www.bancaditalia.it/statistiche/basi-dati/bds/index.html) 的 BMK0200。按[方法文件第 13、16 页](https://www.bancaditalia.it/pubblicazioni/metodi-e-fonti-note/metodi-note-2026/MFN_note-met_it_20260515.pdf#page=16)取十年期 BTP 的逐日税前到期收益率。该日表随月报更新，BMK0100 为月均值。将核对过的 BDS 导出整理为 CSV，列为 `table,benchmark,unit,date,gross_yield`，前三列分别为 BMK0200、BTP10、%，时间按日。用 `--btp-csv "$file"` 优先装入。未覆盖日期查 [ITABM10A](https://www.boursorama.com/bourse/taux/cours/2xITABM10A/)。 |
| EU-FR10 OAT10 | 先查[法国央行 OAT 档案](https://www.banque-france.fr/fr/publications-et-statistiques/statistiques/taux-et-cours/taux-indicatifs-des-bons-du-tresor-et-oat)。本次最新找到 2024 年 6 月 28 日的单券公告，须核实当期十年基准券。未更新时查 [FRABM10A](https://www.boursorama.com/bourse/taux/cours/2xFRABM10A/)。[TEC 10](https://www.banque-france.fr/fr/statistiques/taux-et-cours/indices-obligataires-2026-12-01)是插值恒定期限，不能代填。 |

[ECB 协调长期利率](https://www.ecb.europa.eu/stats/financial_markets_and_interest_rates/long_term_interest_rates/html/index.en.html)仅提供月均。意法二手行情标 secondary 和 free-anonymous，记录原始市场、数据商和实际页面。Boursorama 的 J−1 页面按 tradeDate 与逐日表核对，provider_clock 不含时区，不直接作为已核报价时刻。快照精度通常高于历史表。另可采用符合使用许可且同口径的公开二手行情，披露时点差异。

## 四项复算

[eu_calculate.py](../scripts/eu_calculate.py) 和报告校验器使用相同的 Decimal 公式。核验后用以下命令复算，文件是按表中左右顺序排列的两个 JSON 对象组成的数组。每个对象写 id、metric、period、series、value、unit 及带时区的 ISO released。结果 source_type=derived，单位 bp，released 取较晚输入时间。最终 inputs、links 与两条原始台账行同序。

```sh
python3 -B "$skill_dir/scripts/eu_calculate.py" EU-FRSPREAD "$tmp/evidence/fr-de.json"
```

| 结果 | 左输入 | 右输入 | 日期 |
| --- | --- | --- | --- |
| EU-CORRIDOR | EU-MRO | EU-DFR | 同一有效日 |
| EU-ESTR-DFR | EU-ESTR | EU-DFR | €STR 归属日 |
| EU-ITSPREAD | EU-IT10 | EU-DE10 | 同交易日 |
| EU-FRSPREAD | EU-FR10 | EU-DE10 | 同交易日 |

四式均为（左百分数 − 右百分数）× 100。禁止用相邻日、节假日补值或月均值。原始分量不齐时结果记暂缺。

## 公布前一致预期

EU-GDP 季环比首发、EU-HICP 与 EU-COREHICP 初值同比、UK-BANK 议息决定逐项处理。先查公开机构周报，再查具名媒体调查及保留原始时间戳的经济日历。逐源列示，机构自预测单列，保留已披露的样本、方法、调查冻结时间、公开时间及版本，不买商业数据库。

- 提供真实周报日期 `--week YYYY-MM-DD`，脚本通过可选 pypdf 查 Scotiabank 的 Consensus 列及页码。不指定时按已发现的通胀初值、英国利率事件寻找前一期周报。逐期核对首发时间。可参照 [GDP](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261023.pdf#page=16)、[两项通胀](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261127.pdf#page=9)、[Bank Rate](https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/english/documents/the-global-week-ahead/globalweekahead20261211.pdf#page=16)和 [MNI 核心通胀调查](https://media.marketnews.com/Nov2025_EZCPI_Preview_f9ff9e4dc0.pdf#page=1)。不得沿用样例数值。
- 按[事前调查规则](./data-sources-guide.md#公布前一致预期)写同周期、同口径的 consensus，for 关联首发。只有日期的调查用当地日末作上界，同日时序不明确不采信。尚未公布时使用已核实的 scheduled，实际行记暂缺。公布后缺证保留暂缺调查行。预期差只用首发减对应调查，缺少任何一方都不计算。SMA 不代替发布前调查。
