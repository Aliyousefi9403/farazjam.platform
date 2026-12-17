"""Tiny client for the platform's agent API (standard library only)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class PlatformError(Exception):
    pass


class Platform:
    def __init__(self, base_url: str, token: str, timeout: int = 30):
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _req(self, method: str, path: str, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error")
            except Exception:
                msg = str(e)
            raise PlatformError("%s %s -> %s: %s" % (method, path, e.code, msg))
        except urllib.error.URLError as e:
            raise PlatformError("cannot reach platform at %s (%s)" % (self.base, e.reason))

    def get_bytes(self, path: str, timeout: int = 15) -> bytes:
        """Raw GET (camera snapshots). Raises PlatformError with the platform's Persian message."""
        req = urllib.request.Request(self.base + path, headers={"Authorization": "Bearer " + self.token})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error")
            except Exception:
                msg = str(e)
            raise PlatformError("GET %s -> %s: %s" % (path, e.code, msg))
        except urllib.error.URLError as e:
            raise PlatformError("cannot reach platform at %s (%s)" % (self.base, e.reason))

    def post(self, path: str, body) -> dict:
        return self._req("POST", path, body)

    def snapshot(self) -> dict:
        return self._req("GET", "/api/agent/snapshot")

    def get(self, path: str) -> dict:
        return self._req("GET", path)

    def suggest(self, source_kind: str, title: str, body: str = "", payload=None, priority: int = 0,
                dedupe_key: str | None = None) -> dict:
        """Propose something. It appears in the app's 'هوش تولید' inbox for a manager to approve."""
        return self._req("POST", "/api/suggestions", {"kind": source_kind, "title": title, "body": body,
                                                      "payload": payload, "priority": priority, "dedupe_key": dedupe_key})
