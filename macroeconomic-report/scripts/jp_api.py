"""Bounded e-Stat 3.0 and public Dashboard transports for the Japan collector."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlencode

ESTAT = "https://api.e-stat.go.jp/rest/3.0/app/json/"
DASHBOARD = "https://dashboard.e-stat.go.jp/api/1.0/Json/"
SERVICE, ACCOUNT = "jp.go.e-stat.api", "MacroResearch"
MAX_BYTES = 16_000_000


def keychain():
    """Read this application's login item. Never request a password on stdin."""
    if sys.platform != "darwin":
        return None
    try:
        result = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICE,
                                 "-a", ACCOUNT, "-w"], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=40)
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    if result.returncode or not re.fullmatch(rb"[a-zA-Z0-9_-]{40}", value):
        return None
    return value.decode("ascii")


def _request(url):
    # Keep credentials off argv, environment, stderr and disk. -q skips .curlrc.
    # No redirects, no URL globbing, no remote URL or headers supplied by a reply.
    binary = "/usr/bin/curl" if sys.platform == "darwin" else shutil.which("curl")
    if not binary or not url.isascii() or any(c in url for c in '"\n\r\\'):
        raise ValueError("invalid request")
    try:
        result = subprocess.run([binary, "-q", "--silent", "--fail", "--globoff", "--compressed",
                                 "--proto", "=https", "--connect-timeout", "10", "--max-time", "40",
                                 "--max-filesize", str(MAX_BYTES), "--config", "-"],
                                input=('url = "' + url + '"\n').encode("ascii"),
                                capture_output=True, timeout=45)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("API transport unavailable") from None
    if result.returncode or not 0 < len(result.stdout) <= MAX_BYTES:
        raise ValueError("invalid API response")
    return result.stdout


def _many(items):
    return items if isinstance(items, list) else [items]


class Client:
    def __init__(self, purpose):
        self.personal = purpose == "personal-education"
        self.issues, self.evidence, self._metadata = {}, {}, {}
        self._key = None
        self.keychain_status = "unused" if self.personal else "disabled"

    def issue(self, key, message):
        self.issues[key] = message

    def ready(self):
        if self.keychain_status == "unused":
            self._key = keychain()
            self.keychain_status = "available" if self._key else "unavailable"
        return bool(self._key)

    @staticmethod
    def dashboard_url(endpoint, params):
        if endpoint not in {"getData", "getIndicatorInfo"}:
            raise ValueError("unsupported Dashboard endpoint")
        return DASHBOARD + endpoint + "?" + urlencode(params)

    def _record(self, key, data):
        # Digest only the public result. e-Stat echoes appId in PARAMETER.
        public = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        self.evidence[key] = dict(sha256=sha256(public).hexdigest(),
                                  retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def dashboard(self, endpoint, params):
        url = self.dashboard_url(endpoint, params)
        try:
            # Some Dashboard definition strings contain literal newlines.
            data = json.loads(_request(url).decode("utf-8-sig"), strict=False)
            self._record(url, data)
            return data
        except (ValueError, RecursionError):
            raise ValueError("invalid Dashboard response") from None

    def _estat(self, endpoint, params):
        roots = {"getMetaInfo": "GET_META_INFO", "getStatsData": "GET_STATS_DATA",
                 "getStatsList": "GET_STATS_LIST"}
        if endpoint not in roots or not self.ready():
            raise ValueError("e-Stat access unavailable")
        query = urlencode({"lang": "J", **params})
        url = ESTAT + endpoint + "?appId=" + self._key + "&" + query
        label = endpoint + "?" + query
        try:
            payload = json.loads(_request(url).decode("utf-8-sig"))[roots[endpoint]]
            status = str(payload["RESULT"]["STATUS"])
            if status != "0":
                if re.fullmatch("[0-9]{1,5}", status):
                    self.issue(label, "e-Stat API status " + status)
                raise ValueError("API status")
            data = {k: payload[k] for k in ("METADATA_INF", "STATISTICAL_DATA", "DATALIST_INF") if k in payload}
            if self._key in json.dumps(data, ensure_ascii=False):
                raise ValueError("unexpected credential echo")
            self._record(label, data)
            return data
        except (ValueError, LookupError, TypeError, RecursionError):
            # Never return a remote error message, exception context or request URL.
            raise ValueError("invalid e-Stat response") from None

    def meta(self, sid):
        if sid not in self._metadata:
            self._metadata[sid] = self._estat("getMetaInfo", {"statsDataId": sid})["METADATA_INF"]
        return self._metadata[sid]

    def values(self, sid, params):
        values, start = [], 1
        for _ in range(10):
            query = dict(params, statsDataId=sid, metaGetFlg="N", startPosition=start, limit=10000)
            data = self._estat("getStatsData", query)["STATISTICAL_DATA"]
            info = data["RESULT_INF"]
            table = data.get("TABLE_INF", {})
            if table.get("@id", sid) != sid:
                raise ValueError("wrong data table")
            if sid in self._metadata:
                meta = self._metadata[sid]["TABLE_INF"]
                for k in ("UPDATED_DATE", "OPEN_DATE", "SURVEY_DATE"):
                    if k in table and table[k] != meta.get(k):
                        raise ValueError("e-Stat edition changed during collection")
            values.extend(_many(data["DATA_INF"]["VALUE"]))
            if not info.get("NEXT_KEY"):
                if len(values) != int(info["TOTAL_NUMBER"]):
                    raise ValueError("incomplete e-Stat response")
                return values
            start = int(info["NEXT_KEY"])
            if start != len(values) + 1:
                raise ValueError("invalid e-Stat pagination")
        raise ValueError("e-Stat slice too large")

    def search(self, params):
        try:
            result = self._estat("getStatsList", params)["DATALIST_INF"]
            if result.get("RESULT_INF", {}).get("NEXT_KEY"):
                raise ValueError("ambiguous search page")
            return _many(result["TABLE_INF"])
        except (KeyError, TypeError, AttributeError):
            raise ValueError("invalid table list") from None
