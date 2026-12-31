"""Read-only official CLIs. No token access, shell, login flow, log echo or network on import."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


class Unavailable(ValueError):
    pass


COMMANDS = {
    "futu": {"economic-calendar-list", "macro-indicator-history", "macro-fed-watch-target-rate",
             "macro-fed-watch-dot-plot", "history-kline", "trading-days", "search"},
    "hithink-finance": {"index history", "symbol search", "futures daily", "futures basis-history"},
}


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _failure(name, stdout, stderr):
    """Classify locally. Never pass through CLI messages, user details or authentication JSON."""
    for raw in (stderr, stdout):
        if not raw or len(raw) > 32_768:
            continue
        try:
            reply = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if not isinstance(reply, dict):
            continue
        error = reply.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if code == "UPSTREAM_NETWORK_FAILURE":
            return Unavailable(f"{name} network error")
        if code == "FUYAO_4001":
            return Unavailable(f"{name} rate limited")
        if code == "FUYAO_2001":
            return Unavailable(f"{name} not logged in")
        if code in ("FUYAO_2003", "FUYAO_2004", "PERMISSION_DENIED"):
            return Unavailable(f"{name} permission denied")
        token = reply.get("token")
        if name == "futu" and isinstance(token, dict) and token.get("status") == "not logged in":
            return Unavailable("futu not logged in")
    error = stderr[:2000].decode(errors="ignore")
    retry = re.search(r"RATE_LIMIT.*?retry after (\d{1,6})s", error)
    if retry:
        return Unavailable("RATE_LIMIT", int(retry[1]))
    if re.search(r"\bPERMISSION_DENIED\b|permission denied", error, re.I):
        return Unavailable(f"{name} permission denied")
    if re.search(r"operation not permitted|\bEACCES\b|\bEPERM\b|read-only file system", error, re.I):
        return Unavailable(f"{name} local access error")
    if re.search(r"no such host|network is unreachable|\bENOTFOUND\b|dial tcp|i/o timeout", error, re.I):
        return Unavailable(f"{name} network error")
    return Unavailable(name + (" not logged in" if "not logged in" in error.lower() else " request failed"))


def _run(name, args):
    exe = shutil.which(name)
    if not exe and name == "futu":
        exe = str(Path.home()/".futu/bin/futu")
    if not exe or not os.access(exe, os.X_OK):
        raise Unavailable(f"{name} unavailable")
    command = [exe, *args, "--format", "json"]
    if name == "futu":
        command.extend(["--source", "skill"])
    try:
        p = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=35)
    except (subprocess.SubprocessError, OSError):
        raise Unavailable(f"{name} timeout or launch failure") from None
    if p.returncode or not p.stdout or len(p.stdout) > 16_000_000:
        raise _failure(name, p.stdout, p.stderr)
    try:
        data = json.loads(p.stdout, parse_float=str)
    except (ValueError, RecursionError):
        raise Unavailable(f"{name} invalid JSON") from None
    if name == "hithink-finance":
        if not isinstance(data, dict) or data.get("ok") is not True or "data" not in data:
            raise _failure(name, p.stdout, p.stderr)
        data = data["data"]
    return data


class Client:
    """One lazy auth probe per provider and collection. Keep only public request evidence."""
    def __init__(self):
        self.auth = {}
        self.evidence = {}
        self.status = {}

    def probe(self, name):
        """Expose only bounded categories. A probe failure is not a logged-out account."""
        if name not in COMMANDS:
            raise ValueError("unknown provider")
        if name not in self.status:
            try:
                reply = _run(name, ["auth", "status"])
                raw = reply if isinstance(reply, dict) else {}
                if name == "hithink-finance":
                    flag = raw.get("connected")
                else:
                    token = raw.get("token")
                    state = token.get("status") if isinstance(token,dict) else None
                    flag = {"logged in":True, "not logged in":False}.get(state) if isinstance(state,str) else None
                status = "ready" if flag is True else "not_logged_in" if flag is False else "unknown_response"
            except Unavailable as exc:
                status = {"RATE_LIMIT":"rate_limited", f"{name} unavailable":"unavailable",
                          f"{name} network error":"network_error", f"{name} permission denied":"permission_denied",
                          f"{name} local access error":"launch_error",
                          f"{name} rate limited":"rate_limited",
                          f"{name} not logged in":"not_logged_in",
                          f"{name} timeout or launch failure":"launch_error"}.get(exc.args[0], "probe_failed")
            self.status[name] = status
            self.auth[name] = status == "ready"
        return self.status[name]

    def preflight(self):
        return {name:self.probe(name) for name in COMMANDS}

    def get(self, name, command, *options):
        if command not in COMMANDS.get(name, set()):
            raise ValueError("unsupported read operation")
        status = self.probe(name)
        if status != "ready":
            raise Unavailable(name + " " + status.replace("_"," "))
        args = command.split() + [str(v) for v in options]
        for attempt in range(2):
            try:
                data = _run(name, args)
                break
            except Unavailable as exc:
                if attempt or exc.args[0] != "RATE_LIMIT" or exc.args[1] > 65:
                    raise Unavailable(f"{command}: {exc.args[0]}") from None
                time.sleep(exc.args[1] + 1)
        if not isinstance(data, (list, dict)) or isinstance(data, dict) and data.get("error"):
            raise Unavailable("unexpected CLI response")
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.evidence[digest] = dict(provider=name, command=command, retrieved=now().isoformat())
        return data, digest, self.evidence[digest]["retrieved"]

    def futu(self, command, *options):
        return self.get("futu", command, *options)

    def fuyao(self, command, *options):
        return self.get("hithink-finance", command, *options)
