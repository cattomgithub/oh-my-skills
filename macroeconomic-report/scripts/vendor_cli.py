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
        error = p.stderr[:2000].decode(errors="ignore")
        retry = re.search(r"RATE_LIMIT.*?retry after (\d+)s", error)
        if retry:
            raise Unavailable("RATE_LIMIT", int(retry[1]))
        raise Unavailable(name + (" not logged in" if "not logged in" in error else " request failed"))
    try:
        data = json.loads(p.stdout, parse_float=str)
    except (ValueError, RecursionError):
        raise Unavailable(f"{name} invalid JSON") from None
    if name == "hithink-finance":
        if not isinstance(data, dict) or data.get("ok") is not True or "data" not in data:
            raise Unavailable("Fuyao request failed")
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
        try:
            data = _run(name, args)
        except Unavailable as exc:
            if exc.args[0] != "RATE_LIMIT" or exc.args[1] > 65:
                raise
            time.sleep(exc.args[1] + 1)
            data = _run(name, args)
        if not isinstance(data, (list, dict)) or isinstance(data, dict) and data.get("error"):
            raise Unavailable("unexpected CLI response")
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.evidence[digest] = dict(provider=name, command=command, retrieved=now().isoformat())
        return data, digest, self.evidence[digest]["retrieved"]

    def futu(self, command, *options):
        return self.get("futu", command, *options)

    def fuyao(self, command, *options):
        return self.get("hithink-finance", command, *options)
