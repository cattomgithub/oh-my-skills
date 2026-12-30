# 宏观报告验收记录

## 复现方式

在仓库根目录使用项目 Python 环境，指定可信的 `design-taste-frontend` 目录。浏览器用例需要 Node 22+、Chrome 或兼容浏览器以及可访问的 ECharts CDN。

```sh
PYTHONDONTWRITEBYTECODE=1 MACRO_BROWSER_SKILL="$HOME/.codex/skills/design-taste-frontend" \
  .venv/bin/python3 -B -m unittest discover -s macroeconomic-report/tests -p 'test_*.py' -v
```

不设置 `MACRO_BROWSER_SKILL` 时会跳过七项浏览器检查。完整验收要求这些检查实际运行。测试使用[合成研究材料](fixtures/source.txt)及[报告样本](report_samples.py)，所有数字、机构和观测时间均为虚构。样本中的网址用于检查格式。

## 日本 e-Stat 和 Dashboard 实采

2026-12-30，基于 `5e58629`。项目虚拟环境全量 320 项通过，含 73 项日本测试和 7 项隔离 Chrome 测试，0 跳过。核心目录仍有 243 个编号，日本仍为 30 项。十项补充由 `scope.supplements` 在交接前冻结，只用作 input 或 history。

在 macOS 登录钥匙串已配置 [日本研究流程](../references/jp-research.md#统计接口与发布版本) 中的条目时，可从仓库根目录复测。将输出重定向到本次任务证据目录。测试记录中的数量属于当次返回，后续月份和发布版本会变化。

```sh
jp=macroeconomic-report/scripts/jp_sources.py
.venv/bin/python3 -B "$jp" --api-catalog
.venv/bin/python3 -B "$jp" --api-only --purpose personal-education --periods 12 --supplements all --metrics JP-GDP JP-ANNUAL JP-CONS JP-EQUIP JP-TOKYO JP-TOKYOCORE JP-CORE JP-CORECORE JP-WAGE JP-REALWAGE JP-UR JP-HHSPEND JP-REALCONS JP-IP JP-TRADE JP-EXPORT JP-IMPORT GL-MONEY
.venv/bin/python3 -B "$jp" --purpose personal-education --periods 3 --supplements all
```

- 两个 API 各序列 12 期检查返回码 0，36 份响应摘要，264 行核心相关数据、分量和复算，144 行研究补充及附加序列，48 行中美贸易样本。两套接口的 12 期两人以上家庭支出均一致。跨年检查含 2025 年 12 月和 2026 年 1–11 月。未将账户、凭据或接口原始响应写入夹具。
- 日本全量原件测试以 --metrics 显式选取 30 项及 GL-MONEY 日本分量。29/30 项取得候选。JP-ETF 缺公开月度实际成交金额，年度计划和账面净变化没有补入。65 次比较中 62 次同值，3 次 M2 与日银月报按公布精度一致。保留了日银原始速报和次月发布的修订值。
- 另用 prepare_handoff 真实冻结 17 个日本指标和 GL-MONEY，选中 10 个补充。用 --manifest 对其中日本相关子集实采 2 期，主项和补充均无缺口，43 次完全一致、2 次按 M2 公布精度一致。三期与十二期重叠的 114 行相符。
- 完整采集返回码 2。除 ETF 外还有春斗扫描件、财政决算可得时间、日债报价及公开时间、全球合计分量和三项事前调查需要按手册核实。本项验收覆盖真实采集与离线校验，未委派真实模型生成完整研报。

## 欧洲来源复核与浏览器回退

2026 年 12 月 30 日在 `263eb8e` 基础上执行全量回归。247 项通过，0 失败，0 跳过，含 7 项隔离 Chrome 测试。欧洲专项共 38 项，含[回退和历史轮次](test_eu_fallbacks.py)。全目录 243 个编号及顺序不变，欧元区 30 项、英国 3 项，四项调查和可选专题不计入当期分母。

另在临时目录复核真实来源，未将授权原表、价格或本机路径写入夹具。

- [ECB 官方目录](https://www.ecb.europa.eu/stats/ecb_surveys/sma/html/all-releases.en.html)从 2021 年 6 月至 2026 年 12 月共 45 轮。全部读到政策利率及 €STR 路径。核对 2022 年 2 月问卷标签、2025 年 4 月实际发布日与 2026 年 7 月文件名差异。[2023 年 9 月](https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/ecb.smar230918_september.en.pdf#page=6)的两次变动不可充当未来两次会议。[10 月起](https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/ecb.smar231030_october.en.pdf#page=6)共 26 轮会议分布，52 组各 11 档，概率合计均在原表舍入容差内。
- 经浏览器导出的 S&P Global 2026 年 4 月三份新闻稿，解析出制造业和服务业各自初终值。英国三项官方网页可打开，按 MPC 和 ONS 公开文本片段验证补录。脚本的官方直连仍有 403。四项事前调查在 Scotiabank 有匹配样本，另用 MNI 历史预览验证总体与核心通胀调查。Boursorama 意法备选行情按个人授权复测，核对访问类型和同日配对。
- 按 [ICE 月合约规则](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures)及[到期页](https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures/expiry)核对 TFM、单位和相邻月份 LTD 字段。日终报告直连和浏览器访问受限，未核实真实结算价。结算、错列、到期日冲突及换月仅用合成价格测试。以上为分来源验证，未执行完整模型采集、Desktop 会话或当期研报交付。

## 欧洲采集与复算

在 `8f28fa9` 上扩展欧洲流程。2026 年 12 月 30 日运行 234 项测试，全部通过，含 7 项 Chrome 测试。目录 243 个编号和顺序不变。[欧洲读取测试](test_eu_sources.py)与[欧洲审计测试](test_eu_research.py)共 25 项，覆盖四个派生值、授权原件、重复或错日、主权基准券、换月、调查、交接和回读。

另行联网检查来源可用性，不将真实报价或授权原件写入测试夹具。首轮 28 个正式编号得到候选数据。按 EU 与 UK 冻结清单复测，使用公开原文补充两项 ONS 时间序列、英格兰银行决议以及 2026 年 4 月 PMI 初终值后，33 项中有 32 项取得样例。四项预期从三份有日期的周报中解析。2026 年 12 月 SMA 三条政策路径及可选 €STR 路径均有样例，前两次会议各 11 档。意法用具名二手行情，报价时刻与时区仍须逐日复核。不同月份样例不代表当期完整覆盖。

本次未能直接下载 ICE 日终报告和到期 CSV，TTF 仅用合成数据测试结算、合约选择与换月。意大利央行 BMK0200 只核实官方口径，导入用合成数据。未启动真实 STEP 2 模型或 Desktop 人工交接。

## 公开研报、正文脚注与置信度回归

在 `28f7323` 基础上修复后，运行 **209 项，全部通过，0 失败，0 跳过**。包含 7 项隔离 Chrome 测试。未调用真实采集模型或人工 Desktop 会话。

- [研报交接](test_handoff_checks.py)与[补采](test_handoff_workflow.py)覆盖日期和时区、敏感链接、占位符、空清单、增量文献变动、回滚及渲染片段复验。CLI 与 Desktop 共用[取数与评级规则](test_handoff_desktop.py)。
- [报告质量](test_report_quality.py)覆盖拆分与组合脚注、隐藏内容、断网摘要、图表标注、数字密度和文献逐条核验。14 组置信度场景逐一验证高、中、低，包含 55% 和 80% 两个边界。合格样本完成绑定和提取，超限样本只产生对应评级错误。
- [浏览器验收](test_report_browser.py)覆盖 390 像素断网和 1440 像素在线布局、打印恢复和实际鼠标点击。保留来源行可见，筛掉目标行再点击派生链接。禁用点击、隐藏研报标题或日期、在 ECharts 画布副标题中插入脚注均触发预期失败。
- [单文件恢复](test_report_record.py)验证带独立审阅日志的旧归档可提取含脚注的副本，重新绑定须遵守现行规则。额外用 `d30b013` 的旧审阅样本核对原件和工作副本字节，普通、299 行和无图三种新样本完成交付、提取、恢复和准备补采。

## 历史记录 · 移除独立审阅流程

macOS、Python 3.15.3、Node 26.15.1、Chrome。修改前运行 194 项，修改后运行 **188 项，全部通过，0 失败，0 跳过**。原有 36 项审阅相关测试改为 28 项报告测试，其他测试从 158 项增加到 160 项，新增单文件恢复校验与写入中断保护。修改前后 `validate_report.py --catalog` 输出的 243 项逐字节一致。

| 检查 | 验收结果 |
|---|---|
| [取数委派](test_codex_collect.py)和[重试、补采](test_handoff_workflow.py) | 本机 CLI 探测与空输入参数检查通过。模拟采集验证指定模型、强度、首次委派、续跑、自宿主、失败交接和逐行修订权限。 |
| [交接校验](test_handoff_checks.py)和[Desktop 回导](test_handoff_desktop.py) | 299 行 HTML 恢复、补采、模拟回导成功。保留原问题、任务锁和原始文件。拒绝错锁、任务信息缺失、擅改基线和重复恢复。 |
| [证据与数据质量](test_report_quality.py) | 截止时间、派生计算、评级上限、图表逐点对应、核心判断依据、输入循环、可见角标、无图事实和行号长度均有正例或反例。暂缺行可披露，不能作为支持性证据。 |
| [任务与交付](test_report_record.py) | 工作稿可单独静态检查。绑定后支持字节级提取与修订。验收后变更、损坏的旧格式、混合任务信息和未绑定的直接交付均被拒绝。重名交付保留原文件。 |
| [浏览器与单文件](test_report_browser.py) | 三段结构、台账行序、缺失统计、图表绑定正常。实际操作筛选、搜索、重置、隐藏行角标跳转、打印全量与恢复。模拟 CDN 不可用时返回 2，并显示离线摘要。 |

### 当时的额外验收

- **历史兼容**。使用修改前生成的三份不同状态的旧格式报告，分别含 299、40、40 行。新旧程序分别执行离线恢复、准备补采和模拟 Desktop 回导，各组恢复台账和已验证交接包的 SHA-256 均一致。旧文件保持不变。全景、区域、专题的冻结摘要均与原实现一致。
- **主笔自检**。对照[原始材料](fixtures/source.txt)检查一份带有三处研究错误、基础静态检查仍通过的短稿。主笔纠正了就业统计月份，保留截止日前初值，撤回缺少公布前快照的预期差，以及仅凭利差推断投资者净买入的结论。按[报告流程](../references/report-workflow.md)重新写入任务信息并验收。此演练验证自检指引的可用性，脚本无法独立判定论据的真实性或因果关系。
- **多视口与打印**。普通 40 行、大型 299 行、无图 23 行样本分别通过 390 像素断网与 1440 像素在线交互检查。大型样本有 37 项当期指标和 6 行暂缺。普通样本在 320、390、768、1024、1440 像素下完成截图检查，修正了窄屏表格拆分日期的问题。两种视口的 PDF 均为 5 页，保留原问题、40 行检索时间及免责声明。核对 PDF 提取文本时需注意字体编码可能把“长”映射为形近的“⻓”。
- **通过范围**。普通和大型样本保留正文较短、未嵌入图标两项警告。无图样本另有摘要条数警告。正式报告质量阈值未放宽。未发起真实付费模型请求、人工 Desktop 会话或实时宏观数据采集。数据源可用性及账户权限需要在实际取数时核实。
