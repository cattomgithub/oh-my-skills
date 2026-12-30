"""Offline checks shared by CLI, Desktop and self-hosted STEP 2 handoffs."""
from __future__ import annotations

from datetime import date
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

if __package__:
    from . import report_record, validate_report
else:
    import report_record
    import validate_report


# This is the closed subset used by data-handoff.schema.json. Refuse unknown
# constraints instead of silently accepting data under a changed contract.
_KEYWORDS = {"$schema", "title", "type", "properties", "additionalProperties", "required", "items", "enum"}
_TYPES = {dict: "object", list: "array", str: "string", bool: "boolean", type(None): "null"}


def schema_errors(handoff: dict, schema_path: Path) -> list[str]:
    """Validate every nested object before any field is indexed or rendered."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = []

    def check(value, spec, path):
        if spec.keys() - _KEYWORDS:
            errors.append(f"[FAIL] Schema: {path} uses an unsupported schema constraint")
            return
        allowed = spec["type"]
        if _TYPES.get(type(value)) not in (allowed if isinstance(allowed, list) else [allowed]):
            errors.append(f"[FAIL] Schema: {path} expected {allowed}")
        elif "enum" in spec and value not in spec["enum"]:
            errors.append(f"[FAIL] Schema: {path} must be one of {spec['enum']}")
        elif isinstance(value, dict):
            fields = spec["properties"]
            if spec["additionalProperties"] is False and value.keys() - fields.keys():
                errors.append(f"[FAIL] Schema: unexpected field in {path}")
            for key in spec["required"]:
                if key not in value:
                    errors.append(f"[FAIL] Schema: {path}.{key} is required")
            for key, child in fields.items():
                if key in value:
                    check(value[key], child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                check(item, spec["items"], f"{path}[{index}]")
        elif isinstance(value, str) and re.search(r"[\x00\ud800-\udfff]", value):
            errors.append(f"[FAIL] Schema: {path} contains invalid text")

    check(handoff, schema, "handoff")
    return errors


_URL = re.compile(r"""https?://[^\s<>"'，。；、）]+""", re.I)
_PATH = re.compile(
    r"file:/|/(?:Users|home|private|var|tmp|Volumes|root|etc|opt|mnt|Library|Applications)/|"
    r"(?<![a-z0-9+.-])(?:[a-z]:|\.{1,2})[\\/]|~[/\\]|\\\\\w", re.I
)
_SECRET = re.compile(
    r"(?<![a-z0-9])(?:bearer\s+\S|sk-[a-z0-9_-]{10,}|"
    r"(?:(?:api|registration)[_ -]?key|(?:estat[_ -]?)?app(?:lication)?[_ -]?id|password|passwd|(?:access[_ -]?|refresh[_ -]?)?token|"
    r"signature|cookie|session(?:[_ -]?id)?|thread[_ -]?id|(?:会话|线程)(?:\s*id|编号)?)"
    r"(?:['\"]?\s*[:=：]|\s+[a-z0-9_-]{8,}))", re.I
)


def _directories(work_dir, root):
    # A raw --work-dir "." would match every decimal point in the ledger.
    return [str(p) for p in (work_dir.resolve(), root.resolve()) if p != p.parent]


def _private(text, directories, *, href=False):
    def local(text):
        return _PATH.search(text) or any(directory in text for directory in directories)

    def unsafe_url(url):
        if not validate_report.is_valid_public_url(url)[0]:
            return True
        parts = urlsplit(url)
        # /Public/Home/PressRelease/ is the required S&P Global PMI route.
        # Local filenames in query arguments or fragments are still private.
        return local(unquote(parts.query)) or local(unquote(parts.fragment))

    if _SECRET.search(unquote(text)):
        return True
    if href:
        if text.startswith("#audit-"):
            return not report_record.ID.fullmatch(text[7:])
        return unsafe_url(text)
    return any(unsafe_url(m[0].rstrip(").,;")) for m in _URL.finditer(text)) or local(unquote(_URL.sub("", text)))


def private_text(value: str, work_dir: Path, root: Path) -> bool:
    """Check free text before including it in a Desktop prompt."""
    return bool(_private(value, _directories(work_dir, root)))


def private_url(value: str) -> bool:
    """Check a complete external reference, including its query and fragment."""
    return value.startswith("#") or bool(_private(value, (), href=True))


def privacy_errors(handoff: dict, work_dir: Path, root: Path) -> list[str]:
    """Inspect all strings, treating public web paths separately from local paths."""
    errors = []
    directories = _directories(work_dir, root)

    def walk(value, path):
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")
        elif isinstance(value, str) and not re.fullmatch(r"housing_imports\[\d+\]\.file", path):
            if _private(value, directories, href=path.endswith((".href", ".url"))):
                errors.append(f"[FAIL] Privacy: {path} contains a private locator, credential or invalid URL")

    walk(handoff, "")
    for index, row in enumerate(handoff.get("rows", [])):
        if not report_record.ID.fullmatch(row["id"]):
            errors.append(f"[FAIL] Rows[{index}]: invalid ASCII row id (1–80 characters)")
        if row["status"] == "missing" and any(link["href"].startswith("#") for link in row["links"]):
            errors.append(f"[FAIL] Privacy: rows[{index}] missing rows may only link to public web sources")
    return errors


def _period(period):
    """Return a comparable period and frequency for the report's supported formats."""
    if re.fullmatch(r"\d{4}Q[1-4]", period):
        return "quarter", period
    if re.fullmatch(r"FY\d{4}", period):
        return "fiscal-year", period
    suffix = {4: "-01-01", 7: "-01", 10: ""}.get(len(period))
    if suffix is not None:
        try:
            day = date.fromisoformat(period + suffix)
            if day.isoformat() == period + suffix:
                return len(period), day
        except ValueError:
            pass
    return None, None


def _comparable(latest, prior):
    """Allow both earlier periods and earlier vintages of one observation."""
    if prior.metric != latest.metric or prior.unit != latest.unit:
        return False
    roles = {r.node.get("data-role") or "current" for r in (latest, prior)}
    if len(roles) > 1 and roles != {"current", "history"}:
        return False
    for key in ("series", "comparison", "basis", "horizon", "window", "panel", "bin", "contract",
                "sector", "city", "tenor", "item", "meeting", "term"):
        if prior.node.get("data-" + key) != latest.node.get("data-" + key):
            return False
    # A single release code can cover both annual and sequential changes.
    # Free-form source descriptions and vintage labels can otherwise differ.
    basis = [set(re.findall("同比|环比", r.basis)) for r in (prior, latest)]
    if all(basis) and basis[0] != basis[1]:
        return False
    freq, current = _period(latest.period)
    prev_freq, previous = _period(prior.period)
    if not freq or freq != prev_freq:
        return False
    return previous < current or (previous == current and prior.released < latest.released)


def _change_matches(change, direction, delta, unit):
    if direction != ("up" if delta > 0 else "down" if delta < 0 else "flat"):
        return False
    # The existing slope example includes a short explanation after the
    # signed amount. Further numbers belong in the note, outside this field.
    units = {"百分点": delta, "bp": delta * 100} if unit == "%" else {unit: delta}
    for suffix, expected in units.items():
        amount = re.fullmatch(r"([+−-]?[\d.,]+\s*" + re.escape(suffix)
                              + r")(?:[\s，,；（(：:][^\d]*)?", change.strip())
        if amount and validate_report.numeric(amount[1], suffix) == expected:
            return True
    return False


def preprocessing_errors(handoff: dict, rows: dict) -> list[str]:
    """Reconcile the quantitative brief against verified, expanded observations."""
    errors = []
    prep = handoff["preprocessing"]

    def fail(path, reason):
        errors.append(f"[FAIL] Preprocessing: {path} {reason}")

    def numeric_row(key, path):
        row = rows.get(key)
        if row is None:
            fail(path, "unknown row_id")
        elif row.status == "missing" or row.number is None:
            fail(path, "requires a non-missing numeric observation")
        else:
            return row

    for index, item in enumerate(prep["marginal_changes"]):
        path = f"marginal_changes[{index}]"
        latest = numeric_row(item["row_id"], path + ".row_id")
        if latest is None:
            continue
        if (item["metric"] != latest.metric
                or validate_report.numeric(item["latest"], latest.unit) != latest.number):
            fail(path, "metric, latest or unit differs from ledger")
        if item["compare_row_id"] is not None:
            prior = numeric_row(item["compare_row_id"], path + ".compare_row_id")
            if prior is None:
                continue
            if (not _comparable(latest, prior)
                    or validate_report.numeric(item["prior"] or "", prior.unit) != prior.number):
                fail(path, "need a matching earlier observation and prior value with unit")
                continue
            delta = latest.number - prior.number
        else:
            if item["prior"] is not None:
                fail(path, "prior requires compare_row_id")
            if item["change"] == "—" and item["direction"] == "mixed":
                continue
            # A calculated slope or surprise is already a signed difference.
            # A calculated balance, currency cross or basket is still a level.
            difference = (
                latest.metric in validate_report.FORMULAS.keys() - {"US-NET"}
                or latest.metric in {"US-REV1", "US-REV2", "US-SME-GAP", "US-SOFR-DISP", "US-EFFR-DISP"}
                or latest.metric == "JP-ETF" and latest.node.get("data-series") == "ETF-BOOK-DECREASE"
                or latest.node.get("data-role") == "surprise"
                or latest.metric == "US-DOTS" and latest.node.get("data-series") in {"IQR", "REVISION"}
            )
            if latest.node.get("data-source") != "derived" or not difference:
                fail(path, "change requires a comparison or a calculated difference")
                continue
            delta = latest.number
        if not _change_matches(item["change"], item["direction"], delta, latest.unit):
            fail(path, "change, unit or direction differs from ledger")

    for index, item in enumerate(prep["spreads_and_divergences"]):
        path = f"spreads_and_divergences[{index}]"
        if not item["row_ids"]:
            fail(path, "missing evidence")
        for key in item["row_ids"]:
            numeric_row(key, path)

    for index, chart in enumerate(prep["chart_candidates"]):
        path = f"chart_candidates[{index}]"
        if not chart["series"]:
            fail(path, "requires a series")
        for j, series in enumerate(chart["series"]):
            label = f"{path}.series[{j}]"
            if not series["row_ids"]:
                fail(label, "missing evidence")
            for key in series["row_ids"]:
                row = numeric_row(key, label)
                if row and chart["unit"] != row.unit:
                    fail(label, "chart unit differs from ledger")

    # Validation.coverage enforces confidence caps using the scope flags.
    flags = handoff["scope_snapshot"]["flags"]
    for index, risk in enumerate(prep["data_risks"]):
        path = f"data_risks[{index}]"
        if risk["flag"] != "other" and risk["flag"] not in flags:
            fail(path, "risk flag missing from scope_snapshot.flags")
        if any(key not in rows for key in risk["row_ids"]):
            fail(path, "unknown row_id")

    as_of = validate_report.timestamp(handoff["scope_snapshot"]["asOf"])
    seen_urls = set()
    for index, ref in enumerate(prep["public_research"]):
        path = f"public_research[{index}]"
        for key, value in ref.items():
            if key in {"title", "institution", "key_viewpoint"} and not value.strip():
                fail(f"{path}.{key}", "must be non-empty")
            elif validate_report.TOKEN.search(value):
                fail(f"{path}.{key}", "contains a placeholder")
        try:
            validate_report.research_publication_iso(ref["published_date"], as_of)
        except ValueError as exc:
            fail(f"{path}.published_date", str(exc))
        if private_url(ref["url"]):
            fail(f"{path}.url", "invalid public research URL")
        if ref["url"] in seen_urls:
            fail(f"{path}.url", "duplicate public research URL")
        seen_urls.add(ref["url"])
    return errors
