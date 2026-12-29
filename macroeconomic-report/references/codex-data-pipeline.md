# STEP 2 数据采集与定量预处理委托规程（`gpt-6.3-astra` / `xhigh`）

本手册规范 `macroeconomic-report` 将 **STEP 2（混合取数、官方与派生复算、浏览器回退核验、10 列审计台账构建与定量预处理摘要）** 统一交由本机 `gpt-6.3-astra`（`--effort xhigh`）执行的操作流程、失败降级边界与隐私红线。STEP 1、STEP 3、STEP 4、STEP 5（宿主同模型独立审阅 B / 仲裁 C）与 STEP 6 仍由宿主模型负责。

## 1. 固定模型与 CLI 探测顺序

- **目标模型与推理强度**：`gpt-6.3-astra` + `--effort xhigh`（固定启用 `--web-search live --subagents --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --output-schema references/data-handoff.schema.json`）。
- **CLI 发现优先级**（由 [scripts/codex_collect.py](../scripts/codex_collect.py) 自动探测）：
  1. 显式 `--codex-bin` 参数或环境变量 `MACRO_CODEX_BIN`
  2. `PATH` 中的 `codex`（如 `~/.local/bin/codex`）
  3. ChatGPT Desktop 内置 CLI：`/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex`
- **宿主沙箱说明**：当宿主运行在外部终端沙箱中时，执行 `codex_collect.py run` 或 `supplement` 需要放行本机 `~/.codex` 登录态、外网访问及本机 Chrome/Playwright；`prepare`、`import-desktop`、`validate` 均可在纯离线沙箱内执行。

## 2. 自宿主防递归约定

若当前执行 `macroeconomic-report` 的宿主本身已是运行在 Codex 中的 `gpt-6.3-astra (xhigh)`，禁止再嵌套拉起子 `codex exec` 进程。此时应直接由当前会话按 STEP 2 规则完成采集与复算，将符合 [data-handoff.schema.json](./data-handoff.schema.json) 的结果写入 `$tmp/codex-handoff/handoff.json`，并执行：

```bash
python3 "<skill_dir>/scripts/codex_collect.py" validate --work-dir "$tmp" --render
```

## 3. 标准调用命令

在 STEP 1 完成范围确认、`validate_report.py --catalog` 与 `review_record.py freeze` 后，使用同一个本次独占 `$tmp` 目录执行：

```bash
# 1. 探测本机 Codex CLI（可选预检）
python3 "<skill_dir>/scripts/codex_collect.py" detect

# 2. 执行 STEP 2 全量采集、复算、校验与确定性渲染
python3 "<skill_dir>/scripts/codex_collect.py" run \
  --task "$task" --question "$question" --scope "$scope" --lock "$lock" \
  --work-dir "$tmp" --window "$window" --topics "$topics"

# 3. STEP 3 或 STEP 5 修订期如需补采、重抓或复算（优先自动 resume 原会话）
python3 "<skill_dir>/scripts/codex_collect.py" supplement \
  --work-dir "$tmp" --instructions "核查并补采 ..."
```

执行成功后，`$tmp/codex-handoff/` 下会生成以下已通过 `validate_report.py` 规则复验的交接产物：
- `audit-rows.html`：可直接嵌入报告 `<tbody>` 的确定性 10 列台账行（含自动展开的 70 城房价行）。
- `audit-disclosures.html`：缺失披露、公开剔除说明（`US-OIS` / `XA-MOVE`）、OIS/MPT 声明与制度注记。
- `preprocessing.md`：供 STEP 3 深度分析直接阅读的定量预处理简报（覆盖率、边际变化、剪刀差/背离、图表候选绑定与数据风险）。

## 4. 退出码 `3` 与 ChatGPT Desktop 人工交接 SOP

`codex_collect.py run` / `supplement` 严格遵守委托链，**绝不静默降级回宿主模型直采**：
- 瞬时中断或离线校验失败时，脚本最多自动调用 `codex exec resume <thread_id>` 重试 1 次。
- 若本机无可用 CLI、登录失效、额度耗尽或重试后仍未通过，脚本返回退出码 **`3`**（`NEEDS_DESKTOP_HANDOFF`），并已在 `$tmp/codex-handoff/` 导出自包含提示词包 `prompt-desktop.md`（或增量 `prompt-desktop-supplement.md`）。
- 宿主遇到退出码 `3` 时**必须暂停**，向用户提供提示词包路径并请用户二选一：
  1. 在 **ChatGPT Desktop** 中选择 `GPT-6.3-Astra` + `xhigh`（开启联网）执行提示词包，将返回的 JSON 保存后执行：
     ```bash
     python3 "<skill_dir>/scripts/codex_collect.py" import-desktop --work-dir "$tmp" --input "<returned.json>"
     ```
  2. 或由用户显式授权本次改由宿主模型按 STEP 2 原规则直接采集。

## 5. 审阅边界、隐私与交付披露

- **审阅独立性**：STEP 5 独立审阅者 B 与仲裁者 C 必须始终为**与主笔 A 同模型的宿主全新独立任务**，严禁共享或复用 Codex 采集会话。
- **隐私隔离**：`session.json`、`events.jsonl`、`$tmp/evidence/` 等过程产物仅保留在 `$tmp` 中，严禁写入最终 HTML。`validate_report.py` 与 `review_record.py` 的 HTML 契约保持不变。
- **交付摘要披露**：仅在最终对话交付摘要中注明一行 STEP 2 执行模型与通道（例如：`数据采集与定量预处理：gpt-6.3-astra (xhigh) via codex-cli` 或 `chatgpt-desktop`），不泄露任何本机路径或会话 ID。
