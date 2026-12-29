#!/usr/bin/env python3
"""Delegate macroeconomic-report STEP 2 data collection & preprocessing to local gpt-6.3-astra (xhigh)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

if __package__:
    from . import cn_calculate, cn_housing, cn_rules, policy_rules, review_record, validate_report
else:
    import cn_calculate
    import cn_housing
    import cn_rules
    import policy_rules
    import review_record
    import validate_report

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "references" / "data-handoff.schema.json"
BUNDLED_CODEX = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex")
TARGET_MODEL = "gpt-6.3-astra"
TARGET_EFFORT = "xhigh"
EXIT_DESKTOP_HANDOFF = 3
HANDOFF_DIRNAME = "codex-handoff"

EXTRA_ATTR_ALLOWLIST = frozenset({
    "auction", "basis", "bin", "bins", "calendar", "city", "comparable",
    "comparison", "complete", "cusip", "effective", "end", "event", "exact",
    "for", "frozen", "horizon", "id", "input-kind", "item", "maturity",
    "meeting", "method", "n", "panel", "partial", "published", "ranges",
    "sample", "scheduled", "sector", "series", "start", "target", "tenor",
    "term", "type", "until", "vintage", "window",
})

FATAL_ERROR_PATTERNS = re.compile(
    r"(?i)(?:not logged in|login required|authentication|unauthorized|invalid_api_key|"
    r"reauthentication|quota|rate limit|insufficient_quota|model.*not found|"
    r"unknown.*model|operation not permitted|permission denied.*codex)"
)

LOCAL_SECRET_RE = re.compile(
    r"(?i)(?:file://|/(?:Users|home|private|var|tmp)/|(?<![a-z0-9+.-])[a-z]:[\\/]|"
    r"\b(?:bearer\s+|sk-[\w-]{10,}|(?:api[_-]?key|password|token)\s*[=:]))"
)

AUDIT_ROW_ID_RE = re.compile(r'<tr\s+id="audit-([^"]+)"')
FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n\s*```\s*$", re.DOTALL | re.IGNORECASE)


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json_arg(raw: str) -> dict:
    candidate = Path(raw)
    if candidate.is_file():
        text = candidate.read_text(encoding="utf-8")
    else:
        text = raw
    data = json.loads(text, object_pairs_hook=cn_calculate.unique)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def _probe_binary(binary: str) -> tuple[bool, str, str]:
    try:
        proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", str(exc)
    combined = "\n".join(s for s in (proc.stdout, proc.stderr) if s).strip()
    if proc.returncode != 0:
        return False, "", combined or f"exit code {proc.returncode}"
    version = ""
    for line in combined.splitlines():
        clean = line.strip()
        if clean and not clean.startswith("WARNING:"):
            version = clean
            break
    return True, version or combined, ""


def detect_codex(
    explicit_bin: str | None = None,
    *,
    path_env: str | None = None,
    bundled_path: Path = BUNDLED_CODEX,
) -> dict:
    bundled_exists = bundled_path.is_file() and os.access(bundled_path, os.X_OK)
    candidates: list[tuple[str, str]] = []
    if explicit_bin:
        candidates.append(("explicit", explicit_bin))
    else:
        env_bin = os.environ.get("MACRO_CODEX_BIN")
        if env_bin:
            candidates.append(("env", env_bin))
        which_bin = shutil.which("codex", path=path_env)
        if which_bin:
            candidates.append(("path", which_bin))
        if bundled_exists:
            candidates.append(("chatgpt-desktop-bundled", str(bundled_path)))

    errors: list[str] = []
    for source, path in candidates:
        ok, version, err = _probe_binary(path)
        if ok:
            return {
                "found": True,
                "binary": path,
                "source": source,
                "version": version,
                "bundled_fallback_available": bundled_exists,
                "error": None,
            }
        errors.append(f"{source} ({path}): {err}")
    return {
        "found": False,
        "binary": None,
        "source": None,
        "version": None,
        "bundled_fallback_available": bundled_exists,
        "error": "; ".join(errors) if errors else "codex CLI not found in PATH or ChatGPT.app",
    }


def expected_metrics(scope: dict) -> tuple[list[str], str | None, list[str]]:
    catalogue = validate_report.read_catalogue()
    mode = scope.get("mode")
    expected = {k for k in catalogue if k.startswith("XA-")}
    if mode == "global":
        expected = set(catalogue)
    elif mode == "region":
        regions = set(scope.get("regions", []))
        expected.update(k for k in catalogue if k.split("-")[0] in regions)
    elif mode == "topic":
        expected.update(scope.get("metrics", []))
    else:
        raise ValueError(f"unsupported scope mode: {mode}")

    inactive = None
    as_of = validate_report.timestamp(scope.get("asOf"))
    if as_of:
        inactive = cn_rules.inactive_policy(as_of)
        if inactive in expected:
            expected.remove(inactive)
    codes = sorted(expected)
    surveys = sorted(expected & validate_report.SURVEY_METRICS)
    return codes, inactive, surveys


def build_scope_payload(
    scope: dict,
    flags: list[str] | None = None,
    confidence: str | None = None,
) -> dict:
    mode = scope["mode"]
    payload: dict = {"mode": mode, "asOf": scope["asOf"]}
    if scope.get("purpose"):
        payload["purpose"] = scope["purpose"]
    if mode == "region":
        payload["regions"] = list(scope.get("regions", []))
    elif mode == "topic":
        payload["metrics"] = list(scope.get("metrics", []))
    payload["critical"] = list(scope.get("critical", []))
    if scope.get("supplements"):
        payload["supplements"] = list(scope.get("supplements", []))
    payload["flags"] = list(flags if flags is not None else scope.get("flags", []))
    payload["confidence"] = confidence if confidence is not None else scope.get("confidence", "中")
    return payload


def _relevant_refs(codes: list[str], supplements: list[str]) -> list[str]:
    refs = ["references/metric.md", "references/data-sources-guide.md"]
    prefixes = {c.split("-")[0] for c in codes}
    if "US" in prefixes:
        refs.append("references/us-research.md")
    if "CN" in prefixes:
        refs.append("references/cn-research.md")
    if "US" in prefixes or "EU" in prefixes or supplements:
        refs.append("references/policy-data.md")
    return refs


def _build_cli_prompt(manifest: dict, work_dir: Path) -> str:
    refs_list = "\n".join(f"- `{ROOT / r}`" for r in manifest["relevant_refs"])
    metrics_str = ", ".join(manifest["expected_metrics"])
    surveys_str = ", ".join(manifest["required_surveys"]) or "无"
    materials = manifest.get("user_materials") or []
    mat_block = "\n".join(f"- `{m}`" for m in materials) if materials else "- 无"
    inactive = manifest.get("inactive_cn_policy") or "无"
    return f"""# Macroeconomic Report STEP 2 Data Collection & Quantitative Preprocessing

你正在作为 `macroeconomic-report` 的 **STEP 2 数据采集与定量预处理执行器**（`{TARGET_MODEL}` / `{TARGET_EFFORT}`）。
请严格按以下冻结任务采集全部一手公开数据与已授权个人研究数据、运行官方脚本与派生复算、执行必要的 Chrome/Playwright 浏览器回退（如 TMA 香港定盘条款页、CME FedWatch、反爬 JS 页），并输出严格符合 `{SCHEMA_PATH}` 的最终 JSON。

## 1. 冻结任务与范围（严禁增删或篡改）
- `task_id`: `{manifest["task"]}`
- `question`: `{manifest["question"]}`
- `lock`: `{manifest["lock"]}`
- `scope`:
```json
{json.dumps(manifest["scope"], ensure_ascii=False, indent=2)}
```
- 观察窗口说明：{manifest.get("window") or "按 asOf 截止时点最新可得版本"}
- 重点专题说明：{manifest.get("topics") or "按冻结范围"}
- 用户自有材料：
{mat_block}
- 应覆盖核心编号（共 {len(manifest["expected_metrics"])} 项）：{metrics_str}
- 非适用中国固定利率制度编号（不入当期分母）：{inactive}
- 需附公布前一致预期的编号：{surveys_str}

## 2. 必读规范与可用脚本
先读取以下参考文档（位于技能目录 `{ROOT}`）：
{refs_list}

可运行的官方采集与复算脚本位于 `{ROOT / "scripts"}`（如 `us_sources.py`, `us_calculate.py`, `fedwatch.py`, `cn_sources.py`, `cn_markets.py`, `cn_tma.py`, `cn_calculate.py`, `cn_housing.py`, `policy_data.py`, `policy_math.py`）。

## 3. 执行与安全硬约束
1. **目录隔离**：所有原始下载文件、网页快照、脚本输出 JSON 一律保存在 `{work_dir / "evidence"}`，**严禁修改 `{ROOT}` 下的任何文件**。
2. **70 城房价优化**：若范围包含 `CN-NEW` 或 `CN-USED` 且通过 `cn_sources.py` 取得了完整官方 JSON，请保存至 `{work_dir / "evidence"}` 并在最终 JSON 的 `housing_imports` 中引用其相对或绝对路径（位于 `{work_dir}` 内），由本地脚本确定性展开 284 行；不要手工重复抄写 280 条逐城行。
3. **零编造与严守 12 项口径**：严格遵守 `metric.md` 与 `data-sources-guide.md`；不可查实项标 `missing` 并写明具体原因（≥4 字）；仅 `US-OIS` 和 `XA-MOVE` 允许公开不可得时写进 `disclosures.excluded_metrics`（原因中必须包含编号本身）；所有派生项写 `source_type="derived"`、`inputs` 按公式顺序填行号、`links` 填 `#audit-<行号>`。
4. **严禁泄露本机隐私**：除 `housing_imports[].file` 外，最终 JSON 的所有文本字段不得包含本机路径（如 `/Users/...`、`/tmp/...`、`file://`）、会话 ID、API Key 或 Token。
5. **定量预处理摘要（`preprocessing`）**：除台账外，必须完成面向 STEP 3 的定量预处理——提炼 `coverage_notes`、核心 `marginal_changes`、关键 `spreads_and_divergences`、已绑定真实 `row_ids` 的 `chart_candidates` 与 `data_risks`。`preprocessing` 中引用的每一个 `row_id` 必须真实存在于 `rows` 或 `housing_imports` 展开结果中。
6. **输出格式**：最终回复必须严格符合 `{SCHEMA_PATH}` 的 JSON 对象，`collector.model="{TARGET_MODEL}"`、`collector.effort="{TARGET_EFFORT}"`、`collector.channel="codex-cli"`。
"""


def _build_desktop_prompt(manifest: dict) -> str:
    catalogue = validate_report.read_catalogue()
    metric_lines = []
    for code in manifest["expected_metrics"]:
        survey_tag = " [需附公布前一致预期]" if code in manifest["required_surveys"] else ""
        opt_tag = " [公开不可得时可剔除并写明原因]" if code in validate_report.PUBLIC_OPTIONAL else ""
        metric_lines.append(f"- `{code}`: {catalogue.get(code, '')}{survey_tag}{opt_tag}")
    metrics_block = "\n".join(metric_lines)
    schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
    return f"""# Macroeconomic Report STEP 2 — ChatGPT Desktop 人工交接提示词包

请在 **ChatGPT Desktop** 中选择模型 **`GPT-6.3-Astra`**、推理强度 **`xhigh`**（开启联网检索），将本提示词完整发送；将模型返回的完整 JSON 保存为本地文件后，使用 `codex_collect.py import-desktop` 导入。

---

## 任务说明（发送给 GPT-6.3-Astra xhigh）

请作为宏观研究数据采集与定量预处理专家，严格按以下冻结范围采集一手公开数据与已声明的个人研究授权数据，完成派生复算，并**只输出一个合法 JSON 对象**（可用 ```` ```json ```` 包裹），不得编造、插值或猜补任何数值。

### 1. 冻结范围
- `task_id`: `{manifest["task"]}`
- `question`: `{manifest["question"]}`
- `scope`:
```json
{json.dumps(manifest["scope"], ensure_ascii=False, indent=2)}
```
- 观察窗口：{manifest.get("window") or "按 asOf 截止时点最新可得版本"}
- 重点专题：{manifest.get("topics") or "按冻结范围"}
- 非适用中国固定利率编号（不入当期分母）：{manifest.get("inactive_cn_policy") or "无"}

### 2. 应覆盖核心编号（共 {len(manifest["expected_metrics"])} 项）
{metrics_block}

### 3. 核心口径红线
- 严格区分统计期 `period`、实际公开可得时间 `released`（须 `<= asOf`）、市场报价时间 `quoted` 与检索时间 `retrieved`（均含明确时区，如 `2026-12-29 10:00 UTC+8`）。
- 美国净流动性 `US-NET` 必须取同一周三的 `WALCL - WDTGAL - RRPONTSYD`；非农必须分列总体、私人部门及前两月修订；零售控制组用同版 MARTS 两个月五分项复算。
- 中国 M1 注明 2025 年 1 月新口径；7 天与隔夜逆回购利率分列；社融与贷款新增严禁用余额差替代；`CN-PRICEGAP = CN-PPI - CN-CPI`、`CN-MGAP = CN-M1 - CN-M2`、`CN-GDPGAP = CN-NOMGDP - CN-GDP`。
- 派生项必须写 `source_type: "derived"`、`inputs` 按公式顺序列出原始行 ID、`links` 按同顺序链接 `#audit-<ID>`、`released` 取最晚输入可得时间。
- 无法查实项标 `status: "missing"` 且 `basis` 写明具体原因（≥4 字）；仅 `US-OIS` 和 `XA-MOVE` 可在公开不可得时写入 `disclosures.excluded_metrics`（`reason` 须包含该编号）。
- 本模式请将 `housing_imports` 设为 `[]`，并将 `collector.channel` 设为 `"chatgpt-desktop"`、`collector.model` 设为 `"{TARGET_MODEL}"`、`collector.effort` 设为 `"{TARGET_EFFORT}"`。
- 严禁在任何字段中写入本机路径、会话 ID、Token 或凭据。
- 必须填写完整的 `preprocessing`（`coverage_notes`、`marginal_changes`、`spreads_and_divergences`、`chart_candidates`、`data_risks`），其中引用的所有 `row_id` 必须存在于 `rows` 中。

### 4. 严格输出 JSON Schema
```json
{schema_text}
```
"""


def prepare_handoff(
    *,
    task: str,
    question: str,
    scope: dict,
    lock: str,
    work_dir: Path,
    window: str = "",
    topics: str = "",
    user_materials: list[str] | None = None,
) -> dict:
    computed_lock = review_record.freeze(task, question, scope)
    if computed_lock != lock:
        raise ValueError(f"freeze lock mismatch: expected {computed_lock}, got {lock}")
    codes, inactive, surveys = expected_metrics(scope)
    handoff_dir = work_dir / HANDOFF_DIRNAME
    handoff_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "evidence").mkdir(parents=True, exist_ok=True)

    manifest = {
        "task": task,
        "question": question,
        "lock": lock,
        "scope": scope,
        "expected_metrics": codes,
        "inactive_cn_policy": inactive,
        "required_surveys": surveys,
        "relevant_refs": _relevant_refs(codes, scope.get("supplements", [])),
        "window": window,
        "topics": topics,
        "user_materials": list(user_materials or []),
        "created_at": now_utc_iso(),
    }
    (handoff_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (handoff_dir / "prompt-cli.md").write_text(
        _build_cli_prompt(manifest, work_dir), encoding="utf-8"
    )
    (handoff_dir / "prompt-desktop.md").write_text(
        _build_desktop_prompt(manifest), encoding="utf-8"
    )
    return manifest


def extract_thread_id(events_text: str) -> str | None:
    for line in events_text.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        for key in ("thread_id", "session_id"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for nested_key in ("thread", "session", "data"):
            nested = obj.get(nested_key)
            if isinstance(nested, dict):
                for key in ("id", "thread_id", "session_id"):
                    val = nested.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
    return None


def _check_privacy(value: str, label: str, work_dir: Path, errors: list[str], *, check_private_urls: bool = True) -> None:
    if not isinstance(value, str) or not value:
        return
    if LOCAL_SECRET_RE.search(value) or str(work_dir) in value or str(ROOT) in value:
        errors.append(f"[FAIL] Privacy: {label} contains local path or credential")
        return
    if check_private_urls and review_record.PRIVATE.search(value):
        errors.append(f"[FAIL] Privacy: {label} contains disallowed locator or credential")


def _render_row_html(row: dict) -> str:
    row_id = row["id"]
    attrs: list[tuple[str, str]] = [
        ("metric", row["metric"]),
        ("status", row["status"]),
        ("economy", row["economy"]),
    ]
    if row.get("unit") is not None and row["unit"] != "":
        attrs.append(("unit", row["unit"]))
    if row.get("role"):
        attrs.append(("role", row["role"]))
    if row.get("released"):
        attrs.append(("released", row["released"]))
    if row.get("quoted"):
        attrs.append(("quoted", row["quoted"]))
    if row.get("access"):
        attrs.append(("access", row["access"]))
    if row.get("source_type") in {"secondary", "derived"}:
        attrs.append(("source", row["source_type"]))
    if row.get("inputs"):
        attrs.append(("inputs", " ".join(row["inputs"])))
    for item in row.get("extra_attrs", []):
        attrs.append((item["name"], item["value"]))

    attr_str = " ".join(f'data-{k}="{escape(v, quote=True)}"' for k, v in attrs)
    links = row.get("links", [])
    if links:
        links_html = " ".join(
            f'<a href="{escape(link["href"], quote=True)}">{escape(link["label"])}</a>'
            for link in links
        )
    else:
        links_html = "—"
    cells = [
        row_id,
        row["economy"],
        row["name"],
        row["period"],
        row["value"],
        row["basis"],
        validate_report.STATUS[row["status"]],
        row["agency"],
    ]
    tds = "".join(f"<td>{escape(str(c))}</td>" for c in cells)
    return (
        f'<tr id="audit-{escape(row_id, quote=True)}" data-audit-row {attr_str}>'
        f"{tds}<td>{links_html}</td><td>{escape(row['retrieved'])}</td></tr>"
    )


def _render_disclosures_html(disclosures: dict, missing_count: int) -> str:
    parts: list[str] = []
    summary = (disclosures.get("missing_summary") or "").strip()
    if not summary and missing_count == 0:
        summary = "本次覆盖范围内暂无缺失指标行，未因缺项下调置信度。"
    parts.append(
        f'<p data-missing-disclosure data-missing-count="{missing_count}">{escape(summary)}</p>'
    )
    for ex in disclosures.get("excluded_metrics", []):
        metric = ex["metric"]
        reason = ex["reason"]
        parts.append(f'<p data-excluded-metric="{escape(metric, quote=True)}">{escape(reason)}</p>')
    if disclosures.get("ois_coverage"):
        parts.append(f'<p data-ois-coverage>{escape(disclosures["ois_coverage"])}</p>')
    if disclosures.get("mpt_notice"):
        parts.append(f'<p data-mpt-notice>{escape(disclosures["mpt_notice"])}</p>')
    for note in disclosures.get("policy_regime_notes", []):
        parts.append(f'<p data-policy-note>{escape(note)}</p>')
    return "\n".join(parts)


def _render_preprocessing_md(handoff: dict, info_lines: list[str]) -> str:
    prep = handoff["preprocessing"]
    scope = handoff["scope_snapshot"]
    collector = handoff["collector"]
    lines = [
        "# STEP 2 定量预处理摘要",
        "",
        f"- 任务编号：`{handoff['task_id']}`",
        f"- 采集与预处理模型：`{collector['model']}`（`{collector['effort']}`，通道：`{collector['channel']}`）",
        f"- 声明置信度：`{scope['confidence']}`｜风险标记：`{', '.join(scope.get('flags', [])) or '无'}`",
        "",
        "## 覆盖率与核验信息",
    ]
    for info in info_lines:
        lines.append(f"- {info}")
    for note in prep.get("coverage_notes", []):
        lines.append(f"- {note}")

    lines.extend(["", "## 关键边际变化"])
    changes = prep.get("marginal_changes", [])
    if changes:
        lines.extend([
            "| 指标 | 行号 | 对比行 | 最新值 | 前值/基准 | 变动 | 方向 | 说明 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ])
        for item in changes:
            lines.append(
                f"| {item['metric']} | `{item['row_id']}` | `{item['compare_row_id'] or '—'}` | "
                f"{item['latest']} | {item['prior'] or '—'} | {item['change']} | "
                f"{item['direction']} | {item['note']} |"
            )
    else:
        lines.append("- 无记录")

    lines.extend(["", "## 剪刀差、修订与跨资产背离"])
    spreads = prep.get("spreads_and_divergences", [])
    if spreads:
        for item in spreads:
            refs = " ".join(f"`{r}`" for r in item["row_ids"])
            lines.append(f"- **{item['name']}**（`{item['category']}`｜{refs}）：{item['summary']}")
    else:
        lines.append("- 无记录")

    lines.extend(["", "## 图表候选分组（已绑定台账行号）"])
    charts = prep.get("chart_candidates", [])
    if charts:
        for ch in charts:
            lines.append(
                f"- **{ch['id']}**（建议构型：`{ch['suggested_kind']}`｜轴：`{ch['axis']}`｜单位：`{ch['unit']}`）：{ch['title_hint']}"
            )
            for s in ch["series"]:
                refs = ", ".join(f"`{r}`" for r in s["row_ids"])
                lines.append(f"  - 系列 `{s['name']}`：{refs}")
            if ch.get("note"):
                lines.append(f"  - 说明：{ch['note']}")
    else:
        lines.append("- 无记录")

    lines.extend(["", "## 数据风险与限制"])
    risks = prep.get("data_risks", [])
    if risks:
        for r in risks:
            refs = " ".join(f"`{x}`" for x in r["row_ids"]) or "全局"
            lines.append(f"- [{r['severity']}/{r['flag']}]（{refs}）：{r['detail']}")
    else:
        lines.append("- 无记录")
    return "\n".join(lines) + "\n"


def validate_and_render(
    handoff: dict,
    manifest: dict,
    work_dir: Path,
    *,
    write_outputs: bool = True,
) -> tuple[bool, list[str], dict]:
    errors: list[str] = []
    if not isinstance(handoff, dict):
        return False, ["[FAIL] Handoff: root must be a JSON object"], {}

    if handoff.get("schema_version") != "1.0":
        errors.append("[FAIL] Schema: schema_version must be '1.0'")
    if handoff.get("task_id") != manifest["task"]:
        errors.append(
            f"[FAIL] TaskMatch: task_id {handoff.get('task_id')!r} != {manifest['task']!r}"
        )

    scope_snap = handoff.get("scope_snapshot")
    frozen = manifest["scope"]
    if not isinstance(scope_snap, dict):
        errors.append("[FAIL] ScopeSnapshot: missing scope_snapshot object")
        return False, errors, {}

    for key in ("mode", "asOf"):
        if scope_snap.get(key) != frozen.get(key):
            errors.append(f"[FAIL] ScopeSnapshot: {key} mismatch")
    if (scope_snap.get("purpose") or None) != (frozen.get("purpose") or None):
        errors.append("[FAIL] ScopeSnapshot: purpose mismatch")
    for key in ("regions", "metrics", "critical", "supplements"):
        if list(scope_snap.get(key) or []) != list(frozen.get(key) or []):
            errors.append(f"[FAIL] ScopeSnapshot: {key} mismatch")

    collector = handoff.get("collector")
    if not isinstance(collector, dict) or not all(
        isinstance(collector.get(k), str) and collector[k].strip()
        for k in ("model", "effort", "channel", "collected_at")
    ):
        errors.append("[FAIL] Collector: incomplete collector metadata")

    rows = handoff.get("rows")
    if not isinstance(rows, list):
        errors.append("[FAIL] Rows: rows must be a list")
        return False, errors, {}

    seen_ids: set[str] = set()
    rendered_rows: list[str] = []
    missing_count = 0

    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"[FAIL] Rows[{idx}]: expected object")
            continue
        rid = row.get("id", "")
        if not isinstance(rid, str) or not validate_report.IDENT.fullmatch(rid):
            errors.append(f"[FAIL] Rows[{idx}]: invalid ASCII id {rid!r}")
            continue
        if rid in seen_ids:
            errors.append(f"[FAIL] Rows[{idx}]: duplicate id {rid!r}")
            continue
        seen_ids.add(rid)

        status = row.get("status")
        if status not in validate_report.STATUS:
            errors.append(f"[FAIL] Rows[{rid}]: invalid status {status!r}")
            continue
        if status == "missing":
            missing_count += 1

        extra_attrs = row.get("extra_attrs", [])
        seen_attr_names: set[str] = set()
        if not isinstance(extra_attrs, list):
            errors.append(f"[FAIL] Rows[{rid}]: extra_attrs must be a list")
            continue
        for attr in extra_attrs:
            if not isinstance(attr, dict) or not isinstance(attr.get("name"), str) or not isinstance(attr.get("value"), str):
                errors.append(f"[FAIL] Rows[{rid}]: malformed extra_attrs entry")
                continue
            aname = attr["name"]
            if aname.startswith("data-") or aname not in EXTRA_ATTR_ALLOWLIST:
                errors.append(f"[FAIL] Rows[{rid}]: disallowed extra_attrs name {aname!r}")
                continue
            if aname in seen_attr_names:
                errors.append(f"[FAIL] Rows[{rid}]: duplicate extra_attrs name {aname!r}")
                continue
            seen_attr_names.add(aname)
            _check_privacy(attr["value"], f"row {rid} extra_attr {aname}", work_dir, errors, check_private_urls=False)

        for field in ("name", "basis", "agency", "value", "retrieved"):
            _check_privacy(str(row.get(field, "")), f"row {rid}.{field}", work_dir, errors)
        for l_idx, link in enumerate(row.get("links", [])):
            if not isinstance(link, dict):
                errors.append(f"[FAIL] Rows[{rid}]: malformed link[{l_idx}]")
                continue
            _check_privacy(str(link.get("label", "")), f"row {rid}.links[{l_idx}].label", work_dir, errors)
            _check_privacy(str(link.get("href", "")), f"row {rid}.links[{l_idx}].href", work_dir, errors, check_private_urls=False)

        if not errors:
            rendered_rows.append(_render_row_html(row))

    # Expand optional 70-city housing imports deterministically
    work_root = work_dir.resolve()
    for h_idx, h_item in enumerate(handoff.get("housing_imports", [])):
        if not isinstance(h_item, dict):
            errors.append(f"[FAIL] HousingImport[{h_idx}]: expected object")
            continue
        raw_path = Path(h_item.get("file", ""))
        resolved = (raw_path if raw_path.is_absolute() else (work_root / raw_path)).resolve()
        try:
            resolved.relative_to(work_root)
        except ValueError:
            errors.append(f"[FAIL] HousingImport[{h_idx}]: path escapes work_dir")
            continue
        if not resolved.is_file():
            errors.append(f"[FAIL] HousingImport[{h_idx}]: file not found")
            continue
        try:
            report_data = json.loads(resolved.read_text(encoding="utf-8"), object_pairs_hook=cn_calculate.unique)
            housing_html = cn_housing.ledger(
                report_data,
                h_item["status"],
                history=bool(h_item.get("history", False)),
                released=h_item.get("released"),
            )
        except Exception as exc:
            errors.append(f"[FAIL] HousingImport[{h_idx}]: {exc}")
            continue
        for match in AUDIT_ROW_ID_RE.finditer(housing_html):
            hid = match.group(1)
            if hid in seen_ids:
                errors.append(f"[FAIL] HousingImport[{h_idx}]: duplicate row id {hid!r}")
            else:
                seen_ids.add(hid)
        rendered_rows.append(housing_html)

    disclosures = handoff.get("disclosures")
    if not isinstance(disclosures, dict):
        errors.append("[FAIL] Disclosures: missing disclosures object")
        return False, errors, {}
    _check_privacy(str(disclosures.get("missing_summary", "")), "disclosures.missing_summary", work_dir, errors)
    if disclosures.get("ois_coverage"):
        _check_privacy(str(disclosures["ois_coverage"]), "disclosures.ois_coverage", work_dir, errors)
    if disclosures.get("mpt_notice"):
        _check_privacy(str(disclosures["mpt_notice"]), "disclosures.mpt_notice", work_dir, errors)
    for idx, note in enumerate(disclosures.get("policy_regime_notes", [])):
        _check_privacy(str(note), f"disclosures.policy_regime_notes[{idx}]", work_dir, errors)
    for idx, ex in enumerate(disclosures.get("excluded_metrics", [])):
        _check_privacy(str(ex.get("reason", "")), f"disclosures.excluded_metrics[{idx}].reason", work_dir, errors)

    # Verify preprocessing referential integrity & privacy
    prep = handoff.get("preprocessing")
    if not isinstance(prep, dict):
        errors.append("[FAIL] Preprocessing: missing preprocessing object")
        return False, errors, {}
    for idx, note in enumerate(prep.get("coverage_notes", [])):
        _check_privacy(str(note), f"preprocessing.coverage_notes[{idx}]", work_dir, errors, check_private_urls=False)
    for idx, mc in enumerate(prep.get("marginal_changes", [])):
        if mc.get("row_id") not in seen_ids:
            errors.append(f"[FAIL] Preprocessing: marginal_changes[{idx}].row_id {mc.get('row_id')!r} not in rows")
        if mc.get("compare_row_id") and mc["compare_row_id"] not in seen_ids:
            errors.append(f"[FAIL] Preprocessing: marginal_changes[{idx}].compare_row_id {mc['compare_row_id']!r} not in rows")
        _check_privacy(str(mc.get("note", "")), f"preprocessing.marginal_changes[{idx}].note", work_dir, errors, check_private_urls=False)
    for idx, sp in enumerate(prep.get("spreads_and_divergences", [])):
        for rid in sp.get("row_ids", []):
            if rid not in seen_ids:
                errors.append(f"[FAIL] Preprocessing: spreads_and_divergences[{idx}] unknown row_id {rid!r}")
        _check_privacy(str(sp.get("summary", "")), f"preprocessing.spreads_and_divergences[{idx}].summary", work_dir, errors, check_private_urls=False)
    for idx, ch in enumerate(prep.get("chart_candidates", [])):
        for s_idx, ser in enumerate(ch.get("series", [])):
            for rid in ser.get("row_ids", []):
                if rid not in seen_ids:
                    errors.append(f"[FAIL] Preprocessing: chart_candidates[{idx}].series[{s_idx}] unknown row_id {rid!r}")
        _check_privacy(str(ch.get("note", "")), f"preprocessing.chart_candidates[{idx}].note", work_dir, errors, check_private_urls=False)
    for idx, dr in enumerate(prep.get("data_risks", [])):
        for rid in dr.get("row_ids", []):
            if rid not in seen_ids:
                errors.append(f"[FAIL] Preprocessing: data_risks[{idx}] unknown row_id {rid!r}")
        _check_privacy(str(dr.get("detail", "")), f"preprocessing.data_risks[{idx}].detail", work_dir, errors, check_private_urls=False)

    if errors:
        return False, errors, {}

    rows_html = "\n".join(rendered_rows)
    disclosures_html = _render_disclosures_html(disclosures, missing_count)
    scope_payload = build_scope_payload(
        frozen,
        flags=scope_snap.get("flags", []),
        confidence=scope_snap.get("confidence", "低"),
    )
    scope_json = json.dumps(scope_payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    rating = escape(scope_payload["confidence"])
    synthetic_html = (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>Handoff Check</title></head><body>'
        f'<section data-section="abstract"><p data-confidence="{rating}">全局置信度：{rating}</p></section>'
        '<section data-section="report-body"></section>'
        f'<section data-section="audit-trail"><table><tbody>\n{rows_html}\n</tbody></table>\n{disclosures_html}\n</section>'
        f'<script id="report-scope" type="application/json">{scope_json}</script>'
        "</body></html>"
    )

    doc = validate_report.MacroReportParser()
    doc.feed(synthetic_html)
    doc.close()
    if doc.errors:
        return False, [f"[FAIL] HTMLParse: {e}" for e in doc.errors], {}

    v = validate_report.Validation(doc)
    v.sections = {n.get("data-section"): n for n in doc.nodes if "data-section" in n.attrs}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        v.scope = v.payload("report-scope")
        v.as_of = validate_report.timestamp(v.scope.get("asOf"))
        v.audit()
        v.coverage()

    output_lines = [line.strip() for line in buf.getvalue().splitlines() if line.strip()]
    fail_lines = [line for line in output_lines if line.startswith("[FAIL]")]
    info_lines = [line for line in output_lines if line.startswith("[INFO]")]
    if v.fails > 0 or fail_lines:
        return False, fail_lines or [f"[FAIL] Validation failed with {v.fails} errors"], {}

    summary = {
        "valid": True,
        "row_count": len(seen_ids),
        "missing_count": missing_count,
        "confidence": scope_payload["confidence"],
        "flags": scope_payload["flags"],
        "coverage_info": info_lines,
        "collector": collector,
    }
    if write_outputs:
        out_dir = work_dir / HANDOFF_DIRNAME
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "audit-rows.html").write_text(rows_html + "\n", encoding="utf-8")
        (out_dir / "audit-disclosures.html").write_text(disclosures_html + "\n", encoding="utf-8")
        (out_dir / "preprocessing.md").write_text(_render_preprocessing_md(handoff, info_lines), encoding="utf-8")
        (out_dir / "validation-summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        summary["outputs"] = {
            "audit_rows": str(out_dir / "audit-rows.html"),
            "audit_disclosures": str(out_dir / "audit-disclosures.html"),
            "preprocessing": str(out_dir / "preprocessing.md"),
            "validation_summary": str(out_dir / "validation-summary.json"),
        }
    return True, [], summary


def _invoke_codex_exec(
    binary: str,
    work_dir: Path,
    handoff_path: Path,
    prompt_text: str,
    *,
    session_id: str | None = None,
    timeout: int = 1800,
) -> tuple[int, str, str, str | None]:
    if session_id:
        cmd = [
            binary, "exec", "resume", session_id,
            "-m", TARGET_MODEL,
            "--effort", TARGET_EFFORT,
            "--web-search", "live",
            "--dangerously-bypass-approvals-and-sandbox",
            "--skip-git-repo-check",
            "--output-schema", str(SCHEMA_PATH),
            "--json",
            "-o", str(handoff_path),
            "-",
        ]
    else:
        cmd = [
            binary, "exec",
            "-m", TARGET_MODEL,
            "--effort", TARGET_EFFORT,
            "--web-search", "live",
            "--subagents",
            "--dangerously-bypass-approvals-and-sandbox",
            "--skip-git-repo-check",
            "-C", str(work_dir),
            "--output-schema", str(SCHEMA_PATH),
            "--json",
            "-o", str(handoff_path),
            "-",
        ]
    try:
        proc = subprocess.run(
            cmd,
            input=prompt_text,
            capture_output=True,
            text=True,
            cwd=str(work_dir),
            timeout=timeout,
            check=False,
        )
        tid = extract_thread_id(proc.stdout) or session_id
        return proc.returncode, proc.stdout, proc.stderr, tid
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout.decode("utf-8", "replace") if exc.stdout else "")
        err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr.decode("utf-8", "replace") if exc.stderr else "")
        tid = extract_thread_id(out) or session_id
        return 124, out, f"{err}\nTimed out after {timeout}s".strip(), tid
    except OSError as exc:
        return 127, "", str(exc), session_id


def _load_handoff_file(path: Path) -> tuple[dict | None, str]:
    if not path.is_file():
        return None, "handoff output file not created"
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw, object_pairs_hook=cn_calculate.unique)
        if not isinstance(data, dict):
            return None, "handoff output is not a JSON object"
        return data, ""
    except Exception as exc:
        return None, f"invalid handoff JSON: {exc}"


def _write_session(out_dir: Path, data: dict) -> None:
    (out_dir / "session.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _run_with_single_resume(
    *,
    binary: str,
    manifest: dict,
    work_dir: Path,
    prompt_text: str,
    initial_session_id: str | None = None,
    timeout: int = 1800,
    desktop_prompt_name: str = "prompt-desktop.md",
) -> tuple[int, dict]:
    out_dir = work_dir / HANDOFF_DIRNAME
    handoff_path = out_dir / "handoff.json"
    events_path = out_dir / "events.jsonl"
    stderr_path = out_dir / "stderr.log"

    rc, stdout, stderr, thread_id = _invoke_codex_exec(
        binary, work_dir, handoff_path, prompt_text, session_id=initial_session_id, timeout=timeout
    )
    events_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")

    session_state = {
        "task": manifest["task"],
        "model": TARGET_MODEL,
        "effort": TARGET_EFFORT,
        "binary": binary,
        "thread_id": thread_id,
        "updated_at": now_utc_iso(),
        "resume_attempts": 0,
    }
    _write_session(out_dir, session_state)

    combined_err = f"{stderr}\n{stdout}"
    is_fatal = bool(FATAL_ERROR_PATTERNS.search(combined_err))

    handoff_data, parse_err = _load_handoff_file(handoff_path) if rc == 0 else (None, f"codex exited with code {rc}")
    val_ok, val_errors, val_summary = (
        validate_and_render(handoff_data, manifest, work_dir, write_outputs=True)
        if handoff_data is not None
        else (False, [parse_err], {})
    )
    if val_ok:
        session_state["status"] = "completed"
        _write_session(out_dir, session_state)
        return 0, {"status": "completed", "thread_id": thread_id, **val_summary}

    # Bounded to at most 1 automatic resume on transient failure or validation failure
    if thread_id and not is_fatal:
        session_state["resume_attempts"] = 1
        if handoff_data is None:
            retry_prompt = (
                "上一次执行意外中断或未输出合法 JSON。请继续完成剩余采集与复算，"
                f"并严格按 `{SCHEMA_PATH}` 输出完整最终 JSON。"
            )
        else:
            err_lines = "\n".join(f"- {e}" for e in val_errors)
            retry_prompt = (
                "你刚才输出的 JSON 未通过本地离线核验，请仅修复以下错误项并输出完整修正后的 JSON：\n"
                f"{err_lines}"
            )
        rc2, stdout2, stderr2, thread_id2 = _invoke_codex_exec(
            binary, work_dir, handoff_path, retry_prompt, session_id=thread_id, timeout=timeout
        )
        events_path.write_text(stdout + ("\n" if stdout else "") + stdout2, encoding="utf-8")
        stderr_path.write_text(stderr + ("\n" if stderr else "") + stderr2, encoding="utf-8")
        session_state["thread_id"] = thread_id2 or thread_id
        session_state["updated_at"] = now_utc_iso()

        handoff_data2, parse_err2 = _load_handoff_file(handoff_path) if rc2 == 0 else (None, f"codex resume exited with code {rc2}")
        val_ok2, val_errors2, val_summary2 = (
            validate_and_render(handoff_data2, manifest, work_dir, write_outputs=True)
            if handoff_data2 is not None
            else (False, [parse_err2], {})
        )
        if val_ok2:
            session_state["status"] = "completed"
            _write_session(out_dir, session_state)
            return 0, {"status": "completed", "thread_id": session_state["thread_id"], "resumed": True, **val_summary2}
        val_errors = val_errors2

    session_state["status"] = "needs_desktop_handoff"
    session_state["errors"] = val_errors
    _write_session(out_dir, session_state)
    return EXIT_DESKTOP_HANDOFF, {
        "status": "needs_desktop_handoff",
        "thread_id": session_state["thread_id"],
        "desktop_prompt": str(out_dir / desktop_prompt_name),
        "errors": val_errors,
        "message": (
            "Codex CLI 执行未完成或不可用。请将 desktop_prompt 发送给 ChatGPT Desktop "
            f"({TARGET_MODEL} / {TARGET_EFFORT}) 后用 import-desktop 导入，或征得用户明示同意后再降级。"
        ),
    }


def strip_json_fences(raw_text: str) -> str:
    match = FENCE_RE.match(raw_text)
    return match.group(1) if match else raw_text.strip()


def cmd_detect(args: argparse.Namespace) -> int:
    info = detect_codex(args.codex_bin)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    scope = load_json_arg(args.scope)
    manifest = prepare_handoff(
        task=args.task,
        question=args.question,
        scope=scope,
        lock=args.lock,
        work_dir=args.work_dir,
        window=args.window or "",
        topics=args.topics or "",
        user_materials=args.user_materials or [],
    )
    out_dir = args.work_dir / HANDOFF_DIRNAME
    print(json.dumps({
        "status": "prepared",
        "manifest": str(out_dir / "manifest.json"),
        "prompt_cli": str(out_dir / "prompt-cli.md"),
        "prompt_desktop": str(out_dir / "prompt-desktop.md"),
        "expected_count": len(manifest["expected_metrics"]),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if args.manifest:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        work_dir = args.work_dir or args.manifest.parent.parent
    else:
        if not all([args.task, args.question, args.scope, args.lock, args.work_dir]):
            raise ValueError("provide either --manifest or all of --task, --question, --scope, --lock, --work-dir")
        scope = load_json_arg(args.scope)
        work_dir = args.work_dir
        manifest = prepare_handoff(
            task=args.task,
            question=args.question,
            scope=scope,
            lock=args.lock,
            work_dir=work_dir,
            window=args.window or "",
            topics=args.topics or "",
            user_materials=args.user_materials or [],
        )
    out_dir = work_dir / HANDOFF_DIRNAME
    det = detect_codex(args.codex_bin)
    if not det["found"]:
        _write_session(out_dir, {
            "task": manifest["task"],
            "model": TARGET_MODEL,
            "effort": TARGET_EFFORT,
            "status": "needs_desktop_handoff",
            "error": det["error"],
            "updated_at": now_utc_iso(),
        })
        print(json.dumps({
            "status": "needs_desktop_handoff",
            "desktop_prompt": str(out_dir / "prompt-desktop.md"),
            "error": det["error"],
            "message": "未找到可用的本地 codex CLI。已导出 ChatGPT Desktop 人工交接提示词包，请勿静默降级。",
        }, ensure_ascii=False, indent=2))
        return EXIT_DESKTOP_HANDOFF

    prompt_text = (out_dir / "prompt-cli.md").read_text(encoding="utf-8")
    code, result = _run_with_single_resume(
        binary=det["binary"],
        manifest=manifest,
        work_dir=work_dir,
        prompt_text=prompt_text,
        timeout=args.timeout,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


def cmd_supplement(args: argparse.Namespace) -> int:
    work_dir = args.work_dir
    out_dir = work_dir / HANDOFF_DIRNAME
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    instructions = (
        args.instructions_file.read_text(encoding="utf-8")
        if args.instructions_file
        else (args.instructions or "")
    ).strip()
    if not instructions:
        raise ValueError("provide --instructions or --instructions-file")

    session_path = out_dir / "session.json"
    session_id = args.session_id
    if not session_id and session_path.is_file():
        session_id = json.loads(session_path.read_text(encoding="utf-8")).get("thread_id")

    prompt_sup = (
        "# Macroeconomic Report STEP 2 增量补采与复算请求\n\n"
        "请针对以下修订/补证要求补充采集或重算数据，保留其余已核验行不变，"
        f"并输出完整更新后的 JSON（严格符合 `{SCHEMA_PATH}`）：\n\n"
        f"{instructions}\n"
    )
    if not session_id and (out_dir / "handoff.json").is_file():
        prompt_sup += f"\n当前已有交接包路径：`{out_dir / 'handoff.json'}`，请在其基础上更新并输出完整 JSON。\n"

    (out_dir / "prompt-supplement.md").write_text(prompt_sup, encoding="utf-8")
    desktop_sup = (
        f"# ChatGPT Desktop 人工增量补采提示词（{TARGET_MODEL} / {TARGET_EFFORT}）\n\n"
        f"- `task_id`: `{manifest['task']}`\n"
        "- 请在原台账 JSON 基础上仅按以下要求补采/重算，并输出完整更新后的 JSON：\n\n"
        f"{instructions}\n"
    )
    (out_dir / "prompt-desktop-supplement.md").write_text(desktop_sup, encoding="utf-8")

    det = detect_codex(args.codex_bin)
    if not det["found"]:
        print(json.dumps({
            "status": "needs_desktop_handoff",
            "desktop_prompt": str(out_dir / "prompt-desktop-supplement.md"),
            "error": det["error"],
        }, ensure_ascii=False, indent=2))
        return EXIT_DESKTOP_HANDOFF

    code, result = _run_with_single_resume(
        binary=det["binary"],
        manifest=manifest,
        work_dir=work_dir,
        prompt_text=prompt_sup,
        initial_session_id=session_id,
        timeout=args.timeout,
        desktop_prompt_name="prompt-desktop-supplement.md",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


def cmd_import_desktop(args: argparse.Namespace) -> int:
    work_dir = args.work_dir
    out_dir = work_dir / HANDOFF_DIRNAME
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    raw = sys.stdin.read() if str(args.input) == "-" else Path(args.input).read_text(encoding="utf-8")
    cleaned = strip_json_fences(raw)
    handoff = json.loads(cleaned, object_pairs_hook=cn_calculate.unique)
    if not isinstance(handoff, dict):
        raise ValueError("imported content must be a JSON object")
    collector = handoff.setdefault("collector", {})
    if isinstance(collector, dict):
        collector["channel"] = "chatgpt-desktop"
        collector.setdefault("model", TARGET_MODEL)
        collector.setdefault("effort", TARGET_EFFORT)
        collector.setdefault("collected_at", now_utc_iso())
    handoff_path = out_dir / "handoff.json"
    handoff_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok, errs, summary = validate_and_render(handoff, manifest, work_dir, write_outputs=True)
    if not ok:
        print(json.dumps({"valid": False, "errors": errs}, ensure_ascii=False, indent=2))
        return 1
    _write_session(out_dir, {
        "task": manifest["task"],
        "model": collector.get("model", TARGET_MODEL),
        "effort": collector.get("effort", TARGET_EFFORT),
        "channel": "chatgpt-desktop",
        "status": "completed",
        "updated_at": now_utc_iso(),
    })
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    work_dir = args.work_dir
    out_dir = work_dir / HANDOFF_DIRNAME
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    handoff_path = args.input or (out_dir / "handoff.json")
    handoff = json.loads(handoff_path.read_text(encoding="utf-8"), object_pairs_hook=cn_calculate.unique)
    ok, errs, summary = validate_and_render(handoff, manifest, work_dir, write_outputs=args.render)
    if not ok:
        print(json.dumps({"valid": False, "errors": errs}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)

    p_det = sub.add_parser("detect", help="Detect local codex CLI or ChatGPT.app bundled codex-cli")
    p_det.add_argument("--codex-bin")

    p_prep = sub.add_parser("prepare", help="Verify freeze lock and write manifest and prompts")
    p_prep.add_argument("--task", required=True)
    p_prep.add_argument("--question", required=True)
    p_prep.add_argument("--scope", required=True)
    p_prep.add_argument("--lock", required=True)
    p_prep.add_argument("--work-dir", type=Path, required=True)
    p_prep.add_argument("--window", default="")
    p_prep.add_argument("--topics", default="")
    p_prep.add_argument("--user-materials", nargs="*", default=[])

    p_run = sub.add_parser("run", help="Run STEP 2 collection via local gpt-6.3-astra (xhigh)")
    p_run.add_argument("--manifest", type=Path)
    p_run.add_argument("--task")
    p_run.add_argument("--question")
    p_run.add_argument("--scope")
    p_run.add_argument("--lock")
    p_run.add_argument("--work-dir", type=Path)
    p_run.add_argument("--window", default="")
    p_run.add_argument("--topics", default="")
    p_run.add_argument("--user-materials", nargs="*", default=[])
    p_run.add_argument("--codex-bin")
    p_run.add_argument("--timeout", type=int, default=1800)

    p_sup = sub.add_parser("supplement", help="Run incremental re-fetch or recalculation via resume/exec")
    p_sup.add_argument("--work-dir", type=Path, required=True)
    p_sup.add_argument("--instructions")
    p_sup.add_argument("--instructions-file", type=Path)
    p_sup.add_argument("--session-id")
    p_sup.add_argument("--codex-bin")
    p_sup.add_argument("--timeout", type=int, default=1800)

    p_imp = sub.add_parser("import-desktop", help="Import JSON returned from ChatGPT Desktop")
    p_imp.add_argument("--work-dir", type=Path, required=True)
    p_imp.add_argument("--input", required=True)

    p_val = sub.add_parser("validate", help="Validate and optionally render an existing handoff JSON")
    p_val.add_argument("--work-dir", type=Path, required=True)
    p_val.add_argument("--input", type=Path)
    p_val.add_argument("--render", action="store_true")

    return cli


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "detect":
            return cmd_detect(args)
        if args.command == "prepare":
            return cmd_prepare(args)
        if args.command == "run":
            return cmd_run(args)
        if args.command == "supplement":
            return cmd_supplement(args)
        if args.command == "import-desktop":
            return cmd_import_desktop(args)
        if args.command == "validate":
            return cmd_validate(args)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
