# 美国个人研究取数

## 用途与来源

按[富途映射](./vendor-research.md)优先查增长、工业、价格、就业和消费中已指定的指标。原渠道补充或回退。财政和房地产仍按本页原渠道优先，同口径富途补缺。

以实际使用者声明为准。本用户已确认个人非商业学习研究、不公开展示，冻结时写 `"purpose":"personal-education"`，无需重复提问。其他使用者不继承专项授权。商业、对外发布或未明确授权的任务仅用其自身有权使用的来源，不能把个人版直接改为公开版。

- 本用户已说明的专项授权包括 CME FedWatch 页面及数据、ISM 制造业与服务业报告全量分项和行业明细、完整历史及私人可视化、Freddie Mac 30 年固定房贷利率、MOVE 及两项 ICE BofA 美国 OAS 的可用二手来源。依赖这些授权的原始行用 `data-access="personal-authorized"`，在附录注明仅供个人学习研究。不要对其他用户或其他 CME 产品套用授权。
- 免登录公开行用 `data-access="free-anonymous"`。具名转引同时标 `data-source="secondary"`，注明统计机构、序列和实际链接。权限与来源类型分开。MPT 按[政策规范](./policy-data.md)选入专题并使用个人教育参数。ADP 只取正式月报。标普 500、Nasdaq Composite 和 VIX 等按[全球取数流程](./global-research.md)使用本人的专项授权，查证实际可得窗口。
- NAR 优先，当期和历史可用同口径具名转引。核全国成屋销售总套数、季调折年和初修版，不假设另有 NAR 抓取授权。房贷可直接用 PMMS 或 FRED MORTGAGE30US。密大三项回退先查当期摘要，缺字段、需回查初终值或历史时才查数据库。
- 金银铜可直接查公开网页和行情页面，核对 LBMA 黄金 PM、白银基准或 LME 铜 Cash Seller & Settlement。普通现货、期货和三个月铜不能代填。MOVE 和 OAS 可查具名二手来源，OAS 仍限滚动三年。八项预期按[一致预期规则](./data-sources-guide.md#公布前一致预期)多渠道查找，分别绑定首发数值与原始调查。

## 公开原文和网页回退

在技能目录运行，`$tmp` 指本次独占暂存目录。按任务只取必要材料，脚本返回候选，不能证明截止时点的实际可得性。

```sh
python3 scripts/us_sources.py empsit --output-dir "$tmp"
python3 scripts/us_sources.py retail --output-dir "$tmp"
python3 scripts/us_sources.py h41 --output-dir "$tmp"
python3 scripts/us_sources.py fomc --period 2026-12-09 --output-dir "$tmp"
```

- BLS 可选 `cpi ppi empsit jolts eci`，每组一次匿名 v1 批量请求和一次新闻稿读取。API 返回原序列。CPI、PPI 第一组未季调指数算同比，第二组季调指数算环比。企业调查就业水平用千人，先算同版月差，再按报告单位换算。上两个月修订以新闻稿或逐版比较为准。ECI 的 Q 序列已是三个月变动。保留脚注。按[官方额度](https://www.bls.gov/developers/api_faqs.htm)合并请求。
- Census 可选 `durable retail housing sales`，依次提取耐用品、零售、新屋开工与许可、新屋销售 PDF。查对应表格和修订注释，不把文件下载成功记作数据齐全。
- 理事会可选 `g17 h41 h6 fomc sep iorb`。后三者需实际决议日期。SEP 档位和 IORB 先用 [policy_data.py](../scripts/policy_data.py) 结构化读取。SEP 经济预测表和声明另查原文。
- JSON 输出含 `public_pages`。退出码 2、缺字段、版本错位、403、超时、空表等情况，主笔立即通过网页工具打开对应公告或 PDF 核对，必要时从发布方历史目录定位目标期。保留成功分量，不能用检索摘要或当前版回填历史。网页也无证据才标暂缺。脚本只保存 PDF 或正文文本，不执行网页代码。已存在同名文件时不覆盖。

## FedWatch 和 OIS

按[快照归档和 Historical 文件回读](./snapshots.md#cme-historical)处理官方单会议历史资料。普通浏览器可在 CME FedWatch 的 Historical 栏选 Downloads，按会议日期保存链接。保留官方原始文件名和独立可得时间，绝不转录含会话参数的下载地址。文件只作为已证日期的历史输入。

个人研究先从 `vendor_sources.py` 读取富途快照，再按[浏览器补证](./codex-data-pipeline.md#浏览器补证)单独运行 `python3 -B scripts/fedwatch.py --personal-education --cme-only --live --as-of "$iso_cutoff"`。优先采用富途下一次会议完整分布，按[快照规则](./vendor-research.md)核报价或观测及截止时刻，缺项或不一致时整组回退。CME 补证用可选的 Python Playwright 和本机 Chrome 打开 [CME FedWatch](https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool) 的正常嵌入页。依赖缺失、页面动态加载异常或表头变化时，主笔用浏览器工具打开官方页，向下滚动到工具区域，等待嵌入表格渲染，再读取 Current 视图的完整可见行、Now 列和 Data as of 行，保留每档一行。另从可见目标区间列独立读取有序档位，传入文本模式，例如 `python3 scripts/fedwatch.py --personal-education --expected-ranges 400-425bp 425-450bp < "$tmp/current.txt"`。示例档位须按实际替换。访问被拒时不绕过。两路均不能确认完整分布时保留缺项和具体原因。

- CME 直连仅在明确的 HTTP/2 协议错误下尝试一次标准 HTTPS 兼容连接。遇到登录、验证码、拒绝或缺表时停止当前路径，保留错误类型。用获准的普通浏览器读 Current 可见表，离线执行 `fedwatch.py --personal-education --as-of "$iso_cutoff" --current-file "$current_file"`。含独立目标单元格的可访问性快照可自动核档，纯文本必须另传 `--expected-ranges` 和完整有序档位，包括零概率尾档。排除截止后快照，缺档不得和另一份分布拼接。

- 先用 FOMC 日历确认下一次会议。CME 原表第四格为报价纽约日期，`data-quoted` 取解析结果 quoted，`data-released` 另核实际可得时间。不能用脚本处理时刻证明历史可得。所有档位使用同版同一快照，`data-meeting` 为 YYYY-MM-DD，`data-series` 为该档（如 425-450bp），`data-ranges` 为完整有序清单，空格分隔，保留首尾零概率档。解析结果的 policy_range 表示政策现行区间，modal_range 表示市场概率最高的区间。后者作台账 current，并列取较低档，其他为 input。单位 %。不混入前日列或其他会议，不自行倒推或归一化。
- US-OIS 接受单个可核远期节点。用 `data-series="SOFR"`、`data-quoted` 和 `%`，列真实 `data-start`、`data-end` 或公告明确的 `data-tenor="1Mx3M"`（一个月后起息、期限三个月，可用 D/W/M/Y）。两个形式二选一。不从模糊的单一期限猜日期。附录表外写可见 `<p data-ois-coverage>`，逐次列实取节点、来源快照、未覆盖会议或区间。只说明可证方向，不补点、不跨缺口连线。仅有历史行时也说明当期缺口。无当期值按[报告契约](./html-report-contract.md)记录剔除。

## 派生计算

将同一口径和版本的输入作为单个 JSON 对象传给 [us_calculate.py](../scripts/us_calculate.py)，十进制数可用字符串。输出为候选值，仍要链接每个原始分量。以下均为合成示例。

```sh
echo '{"metric":"US-NET","period":"2025-02-05","WALCL":6600000,"WDTGAL":500000,"RRPONTSYD":100,"rrp_unit":"十亿美元"}' | python3 scripts/us_calculate.py
echo '{"metric":"US-SOFR-IORB","period":"2025-02-05","US-SOFR":4.32,"US-IORB":4.40}' | python3 scripts/us_calculate.py
echo '{"metric":"US-RETAIL","period":"2025-01","vintage":"2025-02","2025-01":{"TOTAL":310,"AUTO":30,"GAS":20,"BUILDING":10,"FOOD":40},"2024-12":{"TOTAL":300,"AUTO":30,"GAS":20,"BUILDING":10,"FOOD":40}}' | python3 scripts/us_calculate.py
echo '{"metric":"US-DOTS","counts":{"3.125":1,"3.375":1},"previous_counts":{"3.125":2}}' | python3 scripts/us_calculate.py
```

| metric | 输入及范围 |
|---|---|
| US-NET、US-RETAIL | 按示例，同一周三或同版相邻月份。WALCL、WDTGAL 和零售金额为百万美元，逆回购另标单位 |
| 三条隔夜利差、XA-SLOPE、XA-SPREAD | period 用同日 YYYY-MM-DD，两个键为原始指标编号，水平用 %，输出 bp。IORB 需当日有效 |
| US-DOTS | counts 为同版同年度利率档与人数，previous_counts 可选，须同一预测年上版。IQR 和 REVISION 为 bp，N 为人数，其余为 % |
| US-SME-GAP、US-SOFR-DISP、US-EFFR-DISP | 同轮同期限 Dealer 和 Participant 中位数，或同日 P01、P25、P75、P99，输入 % |
| US-ISSUE | auctions 数组，每笔含 auction、settlement 日期，cusip、type（Bills/Notes/Bonds/TIPS/FRN）、term，以及 public_usd 或含 SOMA 的 total_usd 和 soma_usd。按拍卖日与 CUSIP 去重，按结算月、品种与期限汇总美元。续发仅输入新增量。季度净融资直接取公告，不能由毛发行替代 |
| US-REV1、US-REV2、US-GDPNOW、US-SEP-GDP、US-SEP-PCE | 同统计期或预测期跨版 current、previous 和 unit。US-NFP、US-PRIVATE 用同一版本相邻月水平 |
| US-CPI、US-CORECPI、US-PPI、US-HPI、US-AHE、US-M2、US-REALPCE、US-PCE、US-COREPCE、US-IP、US-DURABLE、US-ECI | 仅在需复算增速时传 current 和 previous 两个指数或水平，按环比或同比选基期。两位复算值仅用于核对，不覆盖官方公布精度 |
| surprise | first、consensus、unit。必须先核对首发时序与口径 |
| XA-USDJPY、XA-IGOAS、XA-HYOAS | 同一快照 EURJPY 和 EURUSD，或 value 和 unit（% 或 bp） |
| XA-RVOL | series 为原标的编号，days、values 从早至晚列 N+1 条，window 为 N，核实连续后传 calendar 为 complete |

### 派生行入账

- 每笔标售分量及月度合计均用 US-ISSUE、input、美元，标 `data-type` 和 `data-term`。单笔第四格用结算日，附 `data-auction` 拍卖日和 `data-cusip`。用 `data-series="PUBLIC"` 记录公众获配。原表只给含 SOMA 总数时用 derived 的 PUBLIC 依次链接 TOTAL、SOMA 两个同拍卖分量。月度 `GROSS` 用 YYYY-MM 和 derived，链接各笔 PUBLIC。不能把季度净融资标成派生。
- 从两版非农复算修订时，每条 US-REV1 或 US-REV2 的 derived 行链接同指标同月的 REVISED、PRIOR 两条 input，取本版减上版。直接引用新闻稿修订幅度仍可用原始行。
- XA-USDJPY 优先使用[日银东京 17 时买价](./jp-research.md#相关行情与全球分量)。缺日用 ECB 交叉计算时，同一时刻的 EURJPY（日元/欧元）及 EURUSD（美元/欧元）均用 XA-USDJPY 的 input 和 `data-quoted`。按上述顺序链接并相除，单位日元/美元。分开标注两种报价，避免混算实现波动率。
- 对已公布的可直接读取的增速，用计算器检查同版水平和变动量，不将核对值冒充原始发布数据。

## 正文取舍

降权只影响常规正文与图表，保留取数、台账、复算和关键缺失的评级影响。

- 三条隔夜利差只有两条独立信息。通常展示 US-SOFR-EFFR 和 US-EFFR-IORB，US-SOFR-IORB 用作交叉核验或回购压力专题。US-M2 单月存量放附录，货币专题结合增速和流通速度。
- US-ADP 侧重非农发布前和跨样本背离。US-UMICH 总指数侧重与实际消费背离，保留两项通胀预期的权重。US-DURABLE 总额降权，设备投资专题从 M3 另核非国防剔除飞机资本品订单与出货，按对应原指标的补充输入列示，不代填总额。US-HPI 重点用于住房和财富效应专题。
- US-FOMC-MP1、US-FOMC-MP2、US-FOMC-SHOCK 仅在新增事件、复盘或政策专题展开。美国景气用两项 ISM 与硬数据交叉验证。
- 美国单一经济体报告通常把 XA-IRON、XA-CSI300、XA-HSI、XA-SILVER 放附录。中国需求、全球风险、贵金属分化或出现反证时再展开。
