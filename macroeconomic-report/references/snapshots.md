# 截止前留存与离线复核

仅限本人非商业学习。日常留存独立于本次报告冻结，不得调整已有任务截止时点。只通过官方只读命令调用现有认证。执行前在可信环境下选择项目 Python。下文从技能目录执行，`$py` 为仓库虚拟环境绝对路径，`$manifest` 为本轮清单，`$cutoff` 为同一时刻的带时区 ISO 格式。正式采集时在 evidence 下工作并改用脚本绝对路径。

## 留存

```sh
"$py" -B scripts/snapshots.py --personal-education --take bonds watch calendar jgb csi
```

可只选一项。默认目录为 `~/Library/Application Support/macroeconomic-report/snapshots`，可用 `--store` 指定私有目录。按来源和完整文件摘要追加版本。每项分别报告成功或失败，部分成功退出 2。脚本不创建计划任务，不在报告冻结后把新观测倒填。建议在各市场公布后留存中债、日债及收盘，在重要数据公布前留存经济日历和 FedWatch，定期独立执行同一命令即可积累历史。

- `bonds` 只存中债三条原曲线的标准期限表、估值日、链接和原始摘要。保留 6 个国债期限、3 年 AAA 中短票及 1 年 AAA 存单。用 `cn_markets.py --purpose personal-education --source chinabond --offline --snapshot "$file" --as-of "$cutoff" --output-dir .` 从留存表复算同日信用利差。只在已见同版数值时填 observed 上界，不把常规发布时间写成当日首发。
- `watch` 保留完整富途下一次会议分布，`calendar` 只保留未来 30 天内中国七项实值尚空且已见预测的事件。只保存必要的业务字段和证据摘要。按具体会议、事件 ID、首发、统计期及档位匹配。日程改变须复核，不得用后来公布的预测回填。
- `jgb` 留存财务省日英文当期 CSV 的有界历史、取回证据及版本摘要。日本采集器对照当期和历史四表，日文历史档含昭和、平成和令和，输出 jgb_editions。通过 --market-calendar 导入有来源的额外东京休市日。09:30 只是下限。日债过期只作历史，不可据此把美日利差列作当期。
- `csi` 组合富途上交所交易日历与同花顺 000300.SH 日线，使用原收盘和证据摘要。沪深 300 需要 N+1 个连续收盘，日历不足不计算。可在 `xa_sources.py` 或 `source_replay.py capture --route csi --file 官方地址 表格` 额外重复 `--csi-history FILE` 导入同来源的历史可见原表或已核 series,date,close CSV。日历确定的休市提示框记入 excluded_tooltips，禁止推断漏掉的交易日。不同来源收盘冲突时复核，不自动补值。

可在调查原文出现后用 `snapshots.py --personal-education --poll FILE` 保存逐源审核记录。每个 UTF-8 JSON 对象含 metric、period、source（公开调查链接）、pollster、excerpt（含调查期、统计口径、原始数值和预测性质的短摘录）、value、unit、kind（survey 或 institution）、published、first_release。sample、method、frozen 可选。同日精确时序须核实后写 exact=true。日期时刻带时区。仅具名调查且时间合格方可标 A 或 B。调查已迟发、来源不明、实际与预测混杂都不进入有效预期，单家预测为 C 级。

已验收的个人研究包可用下列命令核查并保留具名调查。命令先复验已封存原件和台账，再保存调查元数据、首发期次、来源和证据摘要。仍需保留原交接包。相同来源和样本的记录按发布时间去重，原调查和转发不能当成两份独立调查。新任务在 manifest.snapshots 中把这种记录标为 survey，按编号、统计期、首发口径逐项匹配，不沿用旧任务行号。初次运行没有先前调查时仍查公开原文。

```sh
"$py" -B "$scripts/snapshots.py" --personal-education --retain-surveys "$tmp" --store "$store"
```

## 首次冻结前的可见性检查

个人研究优先使用 `report_start.py`。需要单独排查时运行 `codex_collect.py detect`，自定义目录追加 `--snapshot-dir "$store"`。按显式目录、`MACRO_SNAPSHOT_DIR`、个人默认目录的顺序选择。预检只列目录，不能凭文件数判断适用性。禁止屏蔽目录访问错误后统一按无快照处理。

核对首次准备结果的 `snapshot_preflight` 和 `snapshot_count`。准备时 `checked` 是本次涉及类别的文件数，`eligible` 与 `by_kind` 记录入选数，`excluded` 记录晚于截止、过期、范围外、已过会议、旧版和重复等原因。无合格项也应保留检查结果。

| 状态 | 处理 |
|---|---|
| `accessible` | 能列出目录。仅探测阶段使用，下一步按清单和截止日筛选。 |
| `accessible_with_eligible_snapshots` | 可读且入选。按清单逐批回读。 |
| `accessible_but_empty`、`no_eligible_vintage` | 所查类别为空或没有合格版本。沿用标准来源，保留缺口。 |
| `directory_missing` | 核实目录和宿主环境。若在受限的 Antigravity 中看不到预期存档，在首次冻结前审核本次准备命令。自定义目录不存在时修正路径。 |
| `access_denied` | 停止首次准备，未生成清单。只为本次命令申请一次审核。仍被拒时保留现场并说明受限范围。 |

旧任务即使入选数为零也不重新扫描。首次冻结后发现漏选时，在新目录另建任务，保留原截止，核实历史时点后再使用。不得覆盖原清单或修改既有快照。

## 本轮委派

1. 在 `prepare` 上使用 `--snapshot-dir "$store"` 或使用默认目录。仅读取冻结范围内且在截止前已经保存的快照，复制到本轮 `evidence/snapshots`。摘要写入 manifest.snapshots。重新执行同一清单及离线回读不依赖外部归档目录。旧材料只作历史，不得把到期的会议、曲线或过时交易日当作最新。
2. 内层预检后按原流程运行 vendor_sources.py，自动读取清单中已冻结的 watch 和 calendar。按调查机构、期次、来源及可得时间审核 poll 和 survey。xa_sources.py 自动读取 csi，日债两条采集路径均自动使用 jgb。
3. 候选回读时从 manifest.snapshots 选择最新合格的 bonds、watch、csi、jgb，每种各用新名称。存在 dce 普通浏览器日表时也按本法回读。不对 calendar、poll 或 survey 使用本命令。示例中的 name 和 file 分别是本批名称及清单内以 snapshots/ 开头的相对文件名。

```sh
"$py" -B "$scripts/source_replay.py" capture --manifest "$manifest" --route archive --name "$name" --snapshot "$file" --periods 253
"$py" -B "$scripts/source_replay.py" replay --manifest "$manifest" --name "$name"
```

4. 把所有实际捕获的批次加入 review.runs。快照只证明该时点已见，time-kind=observed、time-source=原始出处，使用原始 observed 和实际检索时刻，不编造 quoted。认证原始行保留所有供应商属性，FedWatch 用完整档位及 observed、complete=true。实际市场原件若能证明更早的发布时刻，按原件协议补充核查。不同版本有冲突须单列，避免静默覆盖。

### 大商所普通浏览器日表

隔离浏览器 412 或 400 只代表该环境的取数结果。宿主有 Computer Use 能力时，可在普通 Chrome 新标签打开[大商所日行情 168 原址](http://www.dce.com.cn/dce/channel/list/168.html)，选择期货、铁矿石。只读可见内容，禁止导出或移植浏览器配置和会话。获取本日及前一交易日，等查询日期和交易序号切换，分别保留表头、12 列报价、持仓总计、合约及品种表头。不要把成交量或前结算价误读成结算价。

先按 [日表规则](./global-research.md#铁矿石日行情)核实两个日表，再运行下方命令保留快照。只保存必要的可见表格行。备案时间只证明已见上界。对已冻结任务晚于截止时取得的材料，不得倒填。另行冻结任务可用 --route archive --snapshot 相对文件名 --periods 1，按前日持仓确定合约，用本日同约结算复算。任务进行中也可用已有 --iron-text 入口，公开时间需要另外核实。

```sh
"$py" -B "$scripts/snapshots.py" --personal-education --store "$store" --iron-text "$previous" --iron-text "$today"
```

## CME Historical

按[官方使用说明](https://www.cmegroup.com/tools-information/quikstrike/cme-fedwatch-tool-user-guide.html)在所选会议的 Historical 下载资料。本入口只读取真实已下载文件，支持无宏 XLS、XLSX、UTF-8 CSV，首列日期，其余列按目标区间从低至高。核实所选会议与完整档位。官网 FedMeeting_YYYYMMDD.csv 单会期文件的 60 列固定表头从 0–25 至 1475–1500 bp，比例格式用 --scale fraction，自动严格匹配原表头，省略 --ranges。各日仅取两端空列之间的连续非空区间，保留原表明确的零，内部缺档拒收。其他表格独立传入包括零概率端点的 --ranges。百分数表示选 percent，比例表示选 fraction，不自动猜倍率。多工作表用 --sheet 选定原表。

```sh
"$py" -B "$scripts/source_replay.py" capture --manifest "$manifest" --name cmehistory --route cme-history \
  --file https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool "$file" \
  --meeting "$meeting" --scale "$scale" --retrieved "$retrieved" --periods 30
"$py" -B "$scripts/source_replay.py" replay --manifest "$manifest" --name cmehistory
```

独立诊断可用 `fedwatch.py --personal-education --historical-file FILE --meeting YYYY-MM-DD --scale percent --retrieved TIME --as-of TIME --expected-ranges ...`。只允许同份快照全档 history，item=CME-HISTORICAL，observed 与 released 记录已有文件的可得上界，不填 quoted。没有在截止前留存时不把事后下载的历史曲线用于过去判断。缺档、空格、重复日、缩放错误、非连续区间或错误会议均须复核。此路径不填当期空缺。

## 海关分区出口

直连或隔离浏览器返回 412 时，记录受限环境。宿主可用 Computer Use 从普通 Chrome 打开[统计月报](https://www.customs.gov.cn/customs/302249/zfxxgk/fdzdgknr/302274/302277/2026/index.html)。如果碰到验证码、登录或明确拒绝，停止该路径。不读取会话，不复制浏览器配置。两个年份都从页面的年份入口进入，历史目录可能使用数字栏目 ID，不能用年份替换 URL 猜测地址。定位“表名（美元）”中的第 2 表“进出口商品国别（地区）总值表”，按月进入，核对原文标题、发布时间和文件链接。点击下载保存 XLS 原件。部分年份只显示工作表预览。沿用原文件名，记录取得时刻，按下载结果核对二进制格式。

表中“累计比去年同期”列不可代填当月增速。按两期官方原始工作簿的当月美元金额复算，比较表注中的区域成员。保留两期原始精度，明确这是两份首刊值的比值。若官方另给出修订后的可比增速，单列版本和适用范围。没有同版可比原额时不能把两次首刊值的计算结果声称为官方经修订同比。

`customs_pair.py` 将原表与计算结果放在新目录。每个 --table 依次传月份、海关公开网址、原始 XLS、原检索时间和该版已核可得时间。下载时文件和检索时间均传 -，可得时间传 - 表示仅用当时已见的上界。缺成员表注时用 --members 传已核的分期 JSON，以 YYYY-MM、CN-EU 或 CN-ASEAN 两级键定位，每条保留 members（成员两位代码数组）、source（海关表注网址）、note（证据说明）。仅缺个别区域时保留其他已核分量。

```sh
"$py" -B "$scripts/customs_pair.py" --output-dir customs --as-of "$cutoff" \
  --table "$month" "$url" "$xls" "$retrieved" "$published" \
  --table "$prior_month" "$prior_url" "$prior_xls" "$prior_retrieved" "$prior_published"
"$py" -B "$scripts/customs_pair.py" --replay customs/pair.json --as-of "$cutoff"
```

三组同比按本月和上年同月的美元出口绝对金额计算。逐一核对单位、成员、统计范围和版本。review.metrics 的各个对应条目通过 files 登记两份留存件及 pair.json。无法核对原件时按中国手册回退。

## 全球制造业 PMI

用户批准的已下载原件通过 prepare 的 --user-materials 指定。也可将本轮正常浏览器下载的原件保存在 evidence 下。单独运行 `pmi_import.py --manifest "$manifest" --month "$month" --name globalpmi` 将自动筛选已批准的原名 PDF，保留官方 URL 和摘要，再进行 capture、replay。可重复 --pdf 指定证据目录中的原稿。改名文件须另传 --url；可选 --listing 指定已留存的原始目录作交叉核对。重名同稿去重，不同版本冲突时停止。核调查月、标题、解禁时刻，禁止从下载时间或文件目录猜测。纳入 review.runs 和该项 files，不宣称官网直连成功。

