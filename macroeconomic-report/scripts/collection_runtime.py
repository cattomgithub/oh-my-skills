"""Choose the local collector Python and guard isolated Chrome before process launch."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = ("playwright.sync_api", "pypdf", "xlrd")
_launch_failed = False
PROBE = """
import importlib, json, sys
available = []
for name in sys.argv[1:]:
    try:
        importlib.import_module(name)
    except (ImportError, OSError, RuntimeError, SyntaxError):
        continue
    available.append(name)
print(json.dumps(available))
"""


def _probe(executable):
    try:
        result = subprocess.run([str(executable), "-E", "-B", "-c", PROBE, *DEPENDENCIES],
                                cwd=ROOT, capture_output=True, text=True, timeout=8, check=True)
        return set(json.loads(result.stdout))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None


@lru_cache(maxsize=1)
def collector_python():
    # Preserve venv symlinks. Never discover interpreters in the incoming evidence directory.
    roots = [ROOT]
    if (ROOT.parent / ".git").exists():
        roots.append(ROOT.parent)
    candidates = [root / ".venv/bin/python3" for root in roots] + [Path(sys.executable)]
    best, available = sys.executable, set()
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():
            continue
        found = _probe(candidate)
        if found is None:
            continue
        if len(found) > len(available):
            best, available = str(candidate), found
        if available.issuperset(DEPENDENCIES):
            break
    return best, tuple(name for name in DEPENDENCIES if name not in available)


def macos_sandbox():
    """Query the current process, including sandboxing inherited from an outer host."""
    if sys.platform != "darwin":
        return "not-applicable"
    try:
        import ctypes
        # A null operation queries sandbox membership without attempting a restricted action.
        check = ctypes.CDLL("/usr/lib/libsandbox.1.dylib").sandbox_check
        check.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int)
        check.restype = ctypes.c_int
        result = check(os.getpid(), None, 0)
    except (ImportError, AttributeError, OSError):
        return "unknown"
    return {0: "outside", 1: "inside"}.get(result, "unknown")


def host_review():
    """Report outer-host constraints without opening Codex configuration or credentials."""
    sandbox = macos_sandbox()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config = home / "config.toml"
    try:
        config.stat()
    except FileNotFoundError:
        state = "absent"
    except PermissionError:
        state = "access_denied"
    except OSError:
        state = "unknown"
    else:
        state = "readable" if os.access(config, os.R_OK) else "access_denied"
    return {
        "sandbox": sandbox,
        "config_access": state,
        "antigravity_review_required": sandbox in {"inside", "unknown"} or state == "access_denied",
    }


class BrowserUnavailable(ValueError):
    """Failure before navigation. No publisher response has been observed."""


def require_chrome_access():
    state = macos_sandbox()
    if state in {"inside", "unknown"}:
        raise BrowserUnavailable(f"macOS sandbox {state}, Chrome not started. Request review for the "
                                 "browser command only or use saved public evidence.")


def page_error(stage, exc):
    """Log only a fixed stage and a classified failure. Driver errors may contain private URLs."""
    code = re.search(r"\bnet::(ERR_[A-Z0-9_]{1,60})\b", str(exc))
    reason = code[1] if code else ("timeout" if "timeout" in str(exc).lower() else "render failed")
    return f"{stage}: {reason}"


@contextmanager
def isolated_chrome(*, http1=False):
    global _launch_failed
    require_chrome_access()
    if _launch_failed:
        raise BrowserUnavailable("Chrome startup already failed in this collector, use saved public evidence")
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable("need Python Playwright and local Chrome or saved public evidence") from exc
    # A non-persistent context never attaches to the user's running browser.
    cwd = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="macro-downloads-", dir=cwd if cwd.name == "evidence" else None) as tmp:
        started = False
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True,
                                             downloads_path=tmp, args=["--disable-http2"] if http1 else [])
                started = True
                try:
                    yield browser, Error
                finally:
                    browser.close()
        except (Error, OSError) as exc:
            if not started:
                _launch_failed = True
                raise BrowserUnavailable("Chrome could not start, use saved public evidence") from exc
            if isinstance(exc, OSError):
                raise
            raise ValueError(page_error("Chrome page or attachment", exc)) from exc


if __name__ == "__main__":
    # Also used by the Node report verifier. This check does not launch a browser.
    try:
        require_chrome_access()
    except BrowserUnavailable as exc:
        sys.exit(str(exc))
