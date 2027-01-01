# STEP 2 原件与交接

## 委派边界

在本轮 evidence 下工作。本文中 `$scripts` 为 Skill 的 scripts 绝对路径，`$py` 为预检解释器，`$manifest` 为冻结清单绝对路径。文件参数默认相对 evidence，使用普通文件，不用符号链接。不要上传、读取或转存凭据。以下动作不需要修改仓库。

1. 个人研究在受托进程内先执行 `"$py" -B "$scripts/vendor_sources.py" --manifest "$manifest" --preflight > auth.json`。只调用两家官方 CLI 的 auth status，不输出原始响应。退出 2 表示至少一家不可用，保留文件。另按常规 vendor_sources.py 和 xa_sources.py --no-browser 初采。预检正常不保证业务调用成功。其他用途不做认证预检。
2. 对动态补证或完整文件回读，使用下面的 capture 和 replay。优先留存结构化源文件。补证不覆盖已有候选。其他采集器仍按区域手册使用原件和专用文件入口。
3. 制作 `ledger.json` 全量台账和 `review.json`。执行本轮提示给出的 `codex_collect.py seal`，它会展开住房、复查原件、校验完整台账、生成行号索引并输出短回执。最终只回复原样回执。自宿主没有本轮 attempt，改用 `validate --work-dir "$tmp" --input "$tmp/evidence/ledger.json" --review review.json --render`。人工 ChatGPT Desktop 仍用原交接 Schema。

## 捕获和离线回读

```sh
"$py" -B "$scripts/source_replay.py" capture --manifest "$manifest" --name hsi --route hsi --periods 2
"$py" -B "$scripts/source_replay.py" replay --manifest "$manifest" --name hsi
```

首次命令只采一个来源。macOS 浏览器每条单独申请沙箱外审核，保留 Chrome 自身沙箱与全新配置。直连、认证初采、带文件导入、replay、seal、validate 留在工作区沙箱。仅 US-FEDWATCH 和 XA-IRON 遇认证环境问题时按[单项复核](./vendor-research.md#受限环境下的单项复核)另行审核，review.preflight 始终引用内层预检。所有 capture 各用新 name，限英文、数字、下划线、连字符。记录在 records/名称/capture.json。原件只保存必要的静态表、可见文字、目录链接和二进制文件，原始响应摘要与留存件摘要分开。读目录时保留日期、标题、原始 href，尤其是日银每日汇率的 PDF 链接。

有 rows 时在浏览器关闭后另跑 replay，读 records/名称/replay.json 的 matched。0 表示取得候选且无待办，2 仍需补证，1 表示采集或校验失败。即使退出 2 也要检查 rows。无行时记录失败，不宣称回读通过。回读对齐编号、序列、期次、数值、单位、版本、来源及已有时间和分量。不得改写记录。直连 xa 不查认证和动态股指，应用分类结果选择补证。重复指标的时点核定优先使用同版 --market-times 回读，保留原始报价时刻。失败或缺期可另开名称补证。被拒、启动失败、登录墙、验证码或 403 时停止同条件访问，保留缺口。不要将相同材料包装成独立来源。

| route | 操作与来源限制 |
|---|---|
| xa | 直连用 --route xa，不调用浏览器与认证 CLI。可加 --metrics、--periods。用 --file URL FILE 可离线组合多个留存件，另加 --market-times、--market-calendar 对应 CSV。直连与浏览器分开。 |
| csi、hsi、metals、move、eod、copper | 隔离浏览器读取中证、恒指、金银、Investing MOVE、EODData MOVE 和铜的可见面板与表格。move 和 eod 分别执行，文件回读不能证明浏览器成功。 |
| dce | 前一日最大持仓选约，读取 N+1 张日表核对相邻交易序号、合约、持仓合计和同约结算。失败后用普通公开日表，每日重复 --iron-text FILE，或 --file 大商所日行情URL FILE 导入核准 CSV。认证备用按原流程另核。 |
| cme | 自动读 Current，另存独立可见档位，保留首尾零档。失败后可用 --file 官方CME页面URL FILE 导入带独立单元格的快照，纯文本另传 --ranges 各档。缺档不得拼接、补零、回推时刻。 |
| tma、tma-history | 兼容名称，仅分别访问港交所、台湾期交所。禁止直访 TMA，CNHFIX 必须有明确香港基准证据。交易所原文可用 --file 原始URL FILE --retrieved 带时区取回时间，时间证明用 --fixing-times。 |
| archive | 用 --snapshot snapshots/文件.json 读取本次冻结的 bonds、watch、csi、jgb、dce 之一。日债滞后保留 history，行情观测上界写 time-kind=observed。 |
| cme-history | 只读官方历史文件，传 --meeting、--scale、--retrieved，非标准历史表另需 --ranges，见[快照规则](./snapshots.md)。不得视作当期。 |
| gl | --metrics 指定一组韩国关税厅、韩国产业部门、台湾、印度或 GL-PMI。目录缺失可用 --url 指定已核官方永久链接，或 --file URL FILE 直接导入官方原文。仅使用该组原稿，不以新闻搜索摘要作原件。 |
| pmi | --metrics 指定中国单项、欧元区单项或同稿两项、全球单项。--url 为标普官方 PressRelease 永久链接，--month 核调查月。已获官方稿用 --file URL FILE 导入 PDF 或核准可见文字。欧元区初终值分开，全球须核制造业总指数及解禁。具名转引单列，不能当作标普原稿。 |

## 证据索引与时间

`review.json` 只含本次实际记录。以下是结构示例，省略不适用字段，补采沿用已验收索引的 review，保留既有 runs 和受保护行的 files。预检、补采材料、候选及 review 使用新文件名，保留原始证据。

```json
{
  "preflight": "auth.json",
  "runs": ["hsi", "dce"],
  "calendar": "calendar.csv",
  "metrics": {
    "XA-IRON": {"method": "blocked", "note": "未取得相邻交易日的完整表格"},
    "CN-PRIVSVC": {"method": "secondary", "files": ["survey.txt"], "note": "具名报道核对标题值，原稿未取得"}
  }
}
```

- runs 填本轮使用的 capture 名称，包括有记录的失败。metrics 按需补录其他来源及说明，method 限 direct、web、secondary、vendor、file、derived、blocked。files 仅取任务内获准的留存件，附 note。行号由程序从最终台账生成，不要手抄。已匹配记录的 series、vintage、来源 URL、数值、单位及已有时刻必须与原件一致。输入多个版本时单列。FRED 使用与 capture 相同的真实有界查询 URL，不能去掉查询参数另换为序列首页。被明确标成 history 的观测不得改作当期。
- 个人研究凡涉及上述动态指标，均需有对应捕获记录，或在 metrics 写明未启动的实际原因及补证路径。无可匹配记录的当期非认证实值须用 web、secondary、direct 或 file 附说明和真实留存件，不可将此类标成自动回读成功。结果里明确分列浏览器、文件、直连、转引和缺口。
- 新委派的非暂缺行情原始行（XA 及日本、德意法基准券，包括 history、input）在 extra_attrs 写 time-kind 和 time-source 公开 URL。实际发布用 release，已见同值的时间上界用 observed，已证实公开日期的当地日末 23:59:59 用 day。实际报价另写 quoted。计划发布、最短延迟、抓取时间、文件修改时间不能证明发布。上界不得当成精确发布。相同观测按实际发布优先、最早已证上界其次，实际发布冲突或晚于已证上界时须回查。--market-times 在原列（可含 sha256）后支持追加 time_kind,time_source。派生时刻取最晚分量。
- 休市和已到期日用统一的 calendar CSV（metric,period,state,source，state 为 closed 或 due）。已确认滞后、已过完整发布日但缺版的日债和受影响利差只作 history，当期缺证保留 missing，不从分母移除。未核实的空档列待办。日债以东京已结束的下一营业日判断，09:30 只是发布时间下限，额外假期按原日历补证。

## SOFR 远期独立记录

新任务中 US-OIS 由 [us_ois.py](./us-ois.md) 独立采集。保存每份原件和 us-ois.json，在 review.metrics 对应 files 登记该汇总及原件，不填入通用 capture 的 runs。seal 和 validate --replay 重新读取 ZIP 或具名摘录并核对选中的行、时点和文件摘要。没有合格当期成交时仍须保留真实来源尝试。可回读的当期节点不能静默剔除。旧版及单文件恢复不追补不存在的回执。
