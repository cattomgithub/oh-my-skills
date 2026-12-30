# 任务冻结、主笔自检和单文件交付

使用 [report_record.py](../scripts/report_record.py) 管理任务信息。下列变量均按本次任务赋值，文件路径使用绝对路径。每条命令成功后再继续，工作稿和候选文件分别保存。

```sh
tool="$skill_dir/scripts/report_record.py"
check="$skill_dir/scripts/validate_report.py"
```

## 取数前冻结任务

为每个新任务生成唯一的 `task`，例如 `uuid.uuid4().hex`。将用户原问题、观察窗口、重点与材料边界概括成可在报告中展示的单行 `question`，不含网址、文件路径、会话或凭据。用 [report-scope](./html-report-contract.md#32-取数前锁定范围) 的 JSON 作为 `scope`，事先确定截止时点、范围、关键项、[专题补充和用途](./policy-data.md)。

```sh
lock=$(printf '%s' "$scope" | python3 "$tool" freeze --task "$task" --question "$question")
```

在原任务保留问题、编号、范围和 `lock`，用于[采集、补采](./codex-data-pipeline.md)和成稿核对。研究中可更新 `flags` 和 `confidence`，不得事后缩小范围以隐藏缺口。用户更改问题、范围、用途或截止时点时另行冻结新任务。

## 写入任务信息

用 `python3 "$check" "$base"` 检查工作稿。主笔完成[证据自检](./data-sources-guide.md#证据自检)与[论证自检](./analysis-framework.md#论证自检)，同步修订图文、评级和[判断与证据绑定](./html-report-contract.md#判断与证据绑定)。将自检后的工作稿与取数前保存的任务相核对。

```sh
python3 "$tool" attach "$base" --task "$task" --question "$question" --lock "$lock" -o "$candidate"
```

`attach` 检查冻结摘要、支持性证据及其依赖，自动写入原问题和内容摘要。工作稿通过基础校验后仍须执行此步。需要修改时回到工作稿，更新后用新的输出路径生成候选文件。

## 技术验收与交付

按 [STEP 6](../SKILL.md) 对 `$candidate` 执行静态、交互与视觉验收。使用验收前记录的**完整文件** SHA-256，不能以冻结摘要或 HTML 中的内容摘要代替。文件有变动时重新自检、生成候选文件并验收。检查失败时先解决问题，无法完成的项目按 STEP 6 说明原因和限制。

```sh
python3 "$tool" deliver "$candidate" --sha256 "$file_sha" --dest "$final_path"
```

使用脚本返回的实际路径交付。脚本复查候选文件并独占创建 `.html`，重名时自动追加序号，写入后逐字节读回。读回成功再清理临时目录。

## 恢复已有报告

1. 保留原件，先离线执行 `python3 "$check" "$previous"`，不要执行未知 HTML 的脚本。核对原任务、问题、材料边界、用途与截止时点。沿用当时可得版本。无法证明适用的来源须重新核查或标暂缺。
2. 有完整任务信息的报告可直接提取工作副本。对旧格式，仅核验原任务与内容版本，历史状态不作为新报告结论的依据。无任务信息的工作稿不能自动恢复。缺少原约定、记录残缺或版本不符时，保留原件并核实任务，不能擅自补写摘要。

   ```sh
   python3 "$tool" extract "$previous" -o "$editable"
   ```

3. 如需补采且仅有单文件，先按[单文件恢复](./codex-data-pipeline.md#3-补采复算与单文件恢复)对**原件**执行 `restore` 和 `supplement`。在工作副本中更新台账及图文、补齐证据绑定，保留仍实际引用的研报。旧审阅归档提取时保留原文，重新绑定前须移除摘要、正文与图注中的可见数据脚注。以该副本作为 `$base`，沿用原任务参数重新执行 STEP 5–6，另存交付。
