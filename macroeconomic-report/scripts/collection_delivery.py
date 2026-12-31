"""Small CLI receipts for immutable, validated STEP 2 files. No full ledger in the final message."""

from __future__ import annotations

import re

if __package__:
    from . import evidence_store as evidence
else:
    import evidence_store as evidence

ATTEMPT = re.compile(r"delivery-[A-Za-z0-9_-]{6,64}")


def receipt(attempt, candidate, checks):
    return dict(
        attempt=attempt,
        handoff_sha256=evidence.digest(candidate),
        browser_checks_sha256=evidence.digest(checks),
    )


def seal(work, attempt, manifest, candidate, review):
    root = evidence.root_for(work)
    folder = root / attempt
    if not ATTEMPT.fullmatch(attempt) or folder.is_symlink() or not folder.is_dir():
        raise ValueError("use this turn's delivery directory")
    checks = evidence.bind(manifest, candidate, root, review, strict=True, reparse=True)
    previous = work / "codex-handoff" / "browser-checks.json"
    if previous.is_file():
        request = evidence.read_json(evidence.read(previous.parent, "supplement-request.json"))
        protect_evidence(
            evidence.read_json(evidence.read(previous.parent, previous.name)), checks, set(request["allowed"])
        )
    raw, index = evidence.encode(candidate), evidence.encode(checks)
    for name, content in (("candidate.json", raw), ("browser-checks.json", index)):
        with (folder / name).open("xb") as stream:
            stream.write(content)
    return receipt(attempt, raw, index)


def accept(work, manifest, attempt, claimed):
    """Consume exactly these bytes. A raw JSON response or caller-provided path is never accepted."""
    if not ATTEMPT.fullmatch(attempt) or claimed.get("attempt") != attempt:
        raise ValueError("expected the current receipt, not a full ledger or another attempt")
    root = evidence.root_for(work)
    raw = evidence.read(root, attempt + "/candidate.json")
    index = evidence.read(root, attempt + "/browser-checks.json")
    if claimed != receipt(attempt, raw, index):
        raise ValueError("candidate/checklist digest differs from receipt")
    candidate, checks = evidence.read_json(raw), evidence.read_json(index)
    if (
        candidate.get("housing_imports")
        or evidence.encode(candidate) != raw
        or evidence.encode(checks) != index
    ):
        raise ValueError("need canonical sealed bytes, with housing already expanded")
    if checks != evidence.bind(manifest, candidate, root, checks["review"], strict=True):
        raise ValueError("checklist does not bind this candidate and its originals")
    return candidate, checks


def validate_index(directory, manifest, handoff, summary, *, reparse=False):
    path = directory / "browser-checks.json"
    if not summary.get("browser_checks_sha256"):
        if path.exists() or reparse:
            raise ValueError("missing evidence index digest")
        return None  # Existing pre-receipt baseline.
    index = evidence.read(directory, path.name)
    if evidence.digest(index) != summary["browser_checks_sha256"]:
        raise ValueError("browser-checks.json changed after publication")
    checks = evidence.read_json(index)
    if checks.get("handoff_sha256") != summary["handoff_sha256"]:
        raise ValueError("checklist belongs to a different ledger")
    expected = evidence.bind(
        manifest,
        handoff,
        evidence.root_for(directory.parent),
        checks["review"],
        strict=checks["strict"],
        reparse=reparse,
    )
    if checks != expected:
        raise ValueError("evidence, metric ownership or row references have changed")
    return checks


def protect_evidence(previous, current, allowed):
    """Changes to a report must not silently orphan earlier checks or rebind old files."""
    prior = {r["name"]: r for r in previous["runs"]}
    fresh = {r["name"]: r for r in current["runs"]}
    if any(fresh.get(k) != v for k, v in prior.items()):
        raise ValueError("supplement dropped or changed a prior capture")
    index = {record["metric"]: record for record in current["checks"]}
    for record in previous["checks"]:
        if not set(record["row_ids"]) - set(allowed):
            continue
        fresh = index[record["metric"]]
        if not set(record["files"]) <= set(fresh["files"]):
            raise ValueError(f"supplement dropped prior files for {record['metric']}")
        for key, runs in record["matched_rows"].items():
            if key not in allowed and not set(runs) <= set(fresh["matched_rows"].get(key, [])):
                raise ValueError(f"supplement orphaned verified row {key}")
    if any(
        current["files"][path] != value
        for path, value in previous["files"].items()
        if path in current["files"]
    ):
        raise ValueError("source file changed, use a new evidence file name")


def instructions(script, python, work, attempt):
    suffix = "-" + attempt if (work / "codex-handoff" / "handoff.json").exists() else ""
    return f"""
## 本次实际交接指令
你在 evidence 目录工作。台账完整文件遵守 data-handoff.schema.json，最终消息只允许短回执。
请在当前目录生成本轮独立的台账文件及 review JSON（补采先读已验收 browser-checks.json 中的 review，延续未改行依据）。
使用下列命令进行最后校验和封存，文件参数相对 evidence，可换成本轮的文件名。
"{python}" -B "{script}" seal --work-dir "{work}" --attempt {attempt} --input ledger{suffix}.json --review review{suffix}.json
此命令只读验收区，允许执行。失败请修复本轮候选再次校验，成功后原样返回输出的三个字符串字段。
严禁重写已封存文件、手填摘要或再输出整个台账。仅本轮的 {attempt} 有效。
"""
