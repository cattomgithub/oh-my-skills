# 任务冻结、主笔自检和单文件交付

使用 [report_record.py](../scripts/report_record.py) 管理任务信息。下列变量均按本次任务赋值，文件路径使用绝对路径。每条命令成功后再继续，工作稿和候选文件分别保存。

```sh
tool="$skill_dir/scripts/report_record.py"
check="$skill_dir/scripts/validate_report.py"
```

## 取数前冻结任务

新任务优先用 [report_start.py](../scripts/report_start.py) 一次完成环境探测和准备。示例见 [Skill 入口](../SKILL.md)。指定 --work-dir 时传工作区外尚不存在的目录。默认使用本机独占暂存目录。宿主保留命令返回的 question、task、manifest 路径、lock 及 context_sha256。预检发现外层权限受限时按[委派规程](./codex-data-pipeline.md)单独审核。不要靠忽略 stderr 的目录列表判定归档为空。

新版 scope.mandate 记录观察类型、起止日、专题、公开 URL 和本地材料的内容摘要。时间戳在 asOf 中。仅在本机清单中保留本地路径。清单另绑定实际初次选中的快照、材料和预检信息。相同目录重试沿用原始集合，补采不能换材料。旧清单、旧报告按原冻结规则回读，缺失的信息不可凭空补写。手工旧版调用如需最新约束，先用上述入口构建新版 scope。

维护旧入口时为每个新任务生成唯一的 `task`，例如 `uuid.uuid4().hex`。将用户原问题、观察窗口、重点与材料边界概括成可在报告中展示的单行 `question`，不含网址、文件路径、会话或凭据。用 [report-scope](./html-report-contract.md#32-取数前锁定范围) 的 JSON 作为 `scope`，事先确定截止时点、范围、关键项、[专题补充和用途](./policy-data.md)。

```sh
lock=$(printf '%s' "$scope" | python3 "$tool" freeze --task "$task" --question "$question")
```

在原任务保留问题、编号、范围和 `lock`，用于[采集、补采](./codex-data-pipeline.md)和成稿核对。研究中可更新 `flags` 和 `confidence`，不得事后缩小范围以隐藏缺口。用户更改问题、范围、用途或截止时点时另行冻结新任务。

## 写入任务信息

用 `python3 "$check" "$base"` 检查工作稿。主笔完成[证据自检](./data-sources-guide.md#证据自检)与[论证自检](./analysis-framework.md#论证自检)，同步修订图文、评级和[判断与证据绑定](./html-report-contract.md#判断与证据绑定)。将自检后的工作稿与取数前保存的任务相核对。

```sh
python3 "$tool" attach "$base" --manifest "$manifest" --lock "$lock" -o "$candidate"
```

正式委派走 --manifest，检查当前清单、回读索引、原样内联的 audit-rows.html、风险标志和评级。仅恢复已有报告且本轮没有新交接包时用 --task "$task" --question "$question" --lock "$lock" 代替 --manifest 与 --lock。无需重复拼接原文。

`attach` 检查冻结摘要、支持性证据及其依赖，自动写入原问题和内容摘要。工作稿通过基础校验后仍须执行此步。需要修改时回到工作稿，更新后用新的输出路径生成候选文件。

## 技术验收与交付

在当前候选上记录文件 SHA-256。每条命令各自执行。下列变量取绝对路径，$taste 是本机受信任的 design-taste-frontend 目录。

```sh
accept="$skill_dir/scripts/report_acceptance.py"
file_sha=$(shasum -a 256 "$candidate" | awk '{print $1}')
python3 -B "$accept" static "$candidate" --sha256 "$file_sha"
python3 -B "$accept" interactive "$candidate" --sha256 "$file_sha" --skill-dir "$taste"
python3 -B "$accept" visual "$candidate" --sha256 "$file_sha" --skill-dir "$taste"
```

macOS 在首次运行 interactive 和 visual 前为各自完整命令分别申请一次沙箱外审核，不提前启动 Chrome。交互验收实际操作附录开合、筛选、隐藏行引用与打印恢复。视觉验收核对五档视口，按返回路径打开 overview.jpg、story.jpg 和需复核的各档截图，检查阅读宽度、标题、图表、引用、折叠附录入口与可访问性。出现严重错误用 review --reject --note 记录，修改工作稿并重新验收。目视核查通过后填写真实结论。

```sh
python3 -B "$accept" review "$candidate" --sha256 "$file_sha" --note "$visual_findings"
python3 -B "$accept" status "$candidate" --sha256 "$file_sha"
python3 -B "$tool" deliver "$candidate" --sha256 "$file_sha" --dest "$final_path"
```

- 只在 status 的 ready 为 true 时签发。收据和证据存于候选同级 .report-acceptance/摘要，改稿需重新 attach 和完整验收。旧报告通过 extract 升级已知的旧交互脚本，保留原件。
- 退出 1 表示失败。保留本轮原件、日志及工作稿，按错误修复，连续两次同因且无新证据停止该路径。退出 2 仅按程序确认的断网降级或依赖缺失处理，交付时逐项说明。确实缺少环境时执行 `python3 -B "$accept" unavailable "$candidate" --sha256 "$file_sha" --skill-dir "$taste" --reason "$reason"`，外层审核明确被拒才附加 --review-denied。不得将已发生的失败改成未运行。无法运行视觉轨道时不做虚假 review。
- 脚本独占写入，以实际返回路径为准。读回成功前不得清理。成功后按个人留存约定保留需要复盘的本机交接包和原件，清理仅限本次独占暂存区。仅保留 HTML 可恢复正文和台账，不能恢复原件及采集凭证。不得把原件或会话记录提交到仓库。

## 恢复已有报告

1. 保留原件，先离线执行 `python3 "$check" "$previous"`，不要执行未知 HTML 的脚本。核对原任务、问题、材料边界、用途与截止时点。沿用当时可得版本。无法证明适用的来源须重新核查或标暂缺。
2. 有完整任务信息的报告可直接提取工作副本。对旧格式，仅核验原任务与内容版本，历史状态不作为新报告结论的依据。无任务信息的工作稿不能自动恢复。缺少原约定、记录残缺或版本不符时，保留原件并核实任务，不能擅自补写摘要。

   ```sh
   python3 "$tool" extract "$previous" -o "$editable"
   ```

3. 如需补采且仅有单文件，先按[单文件恢复](./codex-data-pipeline.md#3-补采复算与单文件恢复)对**原件**执行 `restore` 和 `supplement`。在工作副本中更新台账及图文、补齐证据绑定，保留仍实际引用的研报。旧审阅归档提取时保留原文，重新绑定前须移除摘要、正文与图注中的可见数据脚注。以该副本作为 `$base`，沿用原任务参数重新执行 STEP 5–6，另存交付。
