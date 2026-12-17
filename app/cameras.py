"""Cameras: read-only snapshots from the factory NVR, plus what the vision agent sees.

Safety:
- The NVR is reached only on the factory LAN (private IP addresses only). Nothing is
  exposed to the internet; the London GPU gets frames through this platform over the VPN.
- We only ever GET snapshot URLs. Use a "Live View only" NVR user.
- The NVR password is stored in the database (``meta`` key ``cameras``) and is never
  sent back to the browser or to agents.

Brands:
- hikvision: ``/ISAPI/Streaming/channels/{ch}02/picture`` (sub-stream, small JPEG),
  falls back to ``{ch}01`` (main stream) when the sub-stream has no snapshot.
- dahua:     ``/cgi-bin/snapshot.cgi?channel={ch}``
- custom:    any path with ``{ch}`` in it.
"""
from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
import urllib.error
import urllib.request

DEFAULTS = {
    "brand": "hikvision",
    "host": "",          # NVR LAN address, e.g. 192.168.1.64
    "port": 80,
    "user": "",
    "password": "",
    "channels": 32,
    "names": {},         # {"1": "میز برش", ...}
    "hidden": [],        # channel numbers not shown (empty / unused inputs)
    "custom_path": "/cgi-bin/snapshot.cgi?channel={ch}",
}
BRANDS = ("hikvision", "dahua", "custom")
CACHE_SECONDS = 2.0
MAX_PARALLEL = 4       # an NVR copes badly with dozens of simultaneous snapshot requests
OBS_KEEP_DAYS = 14

_cache = {}            # ch -> (time, bytes)
_cache_lock = threading.Lock()
_nvr_slots = threading.BoundedSemaphore(MAX_PARALLEL)
_ch_locks = {}


class CameraError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def load_settings(conn) -> dict:
    row = conn.execute("SELECT value FROM meta WHERE key = 'cameras'").fetchone()
    s = json.loads(json.dumps(DEFAULTS))
    if row:
        try:
            s.update({k: v for k, v in json.loads(row["value"]).items() if k in DEFAULTS})
        except (ValueError, AttributeError):
            pass
    return s


def public_settings(s: dict) -> dict:
    out = {k: v for k, v in s.items() if k != "password"}
    out["has_password"] = bool(s.get("password"))
    return out


def _check_host(host: str) -> str:
    host = (host or "").strip()
    if not host:
        return ""
    if not re.match(r"^[0-9.]+$", host):
        raise CameraError("آدرس دستگاه ضبط باید IP شبکه داخلی باشد (مثلاً 192.168.1.64)", 400)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise CameraError("آدرس IP نامعتبر است", 400)
    if not ip.is_private or ip.is_loopback:
        raise CameraError("فقط آدرس شبکه داخلی کارخانه مجاز است", 400)
    return host


def save_settings(conn, data: dict) -> dict:
    s = load_settings(conn)
    for k in DEFAULTS:
        if k == "password":
            # Empty means "keep the current password".
            if data.get("password"):
                s["password"] = str(data["password"])
            continue
        if k in data and data[k] is not None:
            s[k] = data[k]
    if s["brand"] not in BRANDS:
        raise CameraError("نوع دستگاه نامعتبر است", 400)
    s["host"] = _check_host(s["host"])
    try:
        s["port"] = int(s["port"])
        s["channels"] = int(s["channels"])
    except (TypeError, ValueError):
        raise CameraError("پورت و تعداد کانال باید عدد باشند", 400)
    if not 1 <= s["port"] <= 65535 or not 1 <= s["channels"] <= 128:
        raise CameraError("پورت یا تعداد کانال نامعتبر است", 400)
    s["user"] = str(s["user"] or "")[:64]
    names = s.get("names") or {}
    if not isinstance(names, dict):
        raise CameraError("نام دوربین‌ها نامعتبر است", 400)
    s["names"] = {str(int(k)): str(v)[:40] for k, v in names.items()
                  if str(k).isdigit() and 1 <= int(k) <= s["channels"] and str(v).strip()}
    s["hidden"] = sorted({int(c) for c in (s.get("hidden") or []) if str(c).isdigit() and 1 <= int(c) <= s["channels"]})
    s["custom_path"] = str(s["custom_path"] or "")
    if s["brand"] == "custom" and ("{ch}" not in s["custom_path"] or not s["custom_path"].startswith("/")):
        raise CameraError("مسیر عکس باید با / شروع شود و {ch} داشته باشد", 400)
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('cameras', ?)", (json.dumps(s, ensure_ascii=False),))
    with _cache_lock:
        _cache.clear()
    return s


def channel_list(s: dict) -> list:
    hidden = set(s.get("hidden") or [])
    return [{"ch": ch, "name": s["names"].get(str(ch)) or ("دوربین %d" % ch)}
            for ch in range(1, s["channels"] + 1) if ch not in hidden]


def _urls(s: dict, ch: int) -> list:
    base = "http://%s:%d" % (s["host"], s["port"])
    if s["brand"] == "hikvision":
        return [base + "/ISAPI/Streaming/channels/%d02/picture" % ch,
                base + "/ISAPI/Streaming/channels/%d01/picture" % ch]
    if s["brand"] == "dahua":
        return [base + "/cgi-bin/snapshot.cgi?channel=%d" % ch]
    return [base + s["custom_path"].replace("{ch}", str(ch))]


def _opener(s: dict, url: str):
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    pm.add_password(None, url, s["user"], s["password"])
    # ProxyHandler({}): never send NVR traffic through a system proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       urllib.request.HTTPDigestAuthHandler(pm),
                                       urllib.request.HTTPBasicAuthHandler(pm))


def _fetch(s: dict, ch: int) -> bytes:
    last = None
    for url in _urls(s, ch):
        try:
            with _opener(s, url).open(url, timeout=6) as r:
                body = r.read(5 * 1024 * 1024)
            if body[:2] == b"\xff\xd8":
                return body
            last = CameraError("دستگاه ضبط برای دوربین %d عکس برنگرداند" % ch)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise CameraError("نام کاربری یا رمز دستگاه ضبط اشتباه است")
            if e.code == 403:
                raise CameraError("کاربر دستگاه ضبط اجازه دیدن زنده ندارد")
            last = CameraError("دوربین %d در دسترس نیست (%d)" % (ch, e.code))
        except (urllib.error.URLError, OSError) as e:
            last = CameraError("دستگاه ضبط جواب نمی‌دهد (%s)" % getattr(e, "reason", e))
    raise last or CameraError("دوربین در دسترس نیست")


def snapshot(s: dict, ch: int) -> bytes:
    if not s["host"]:
        raise CameraError("آدرس دستگاه ضبط هنوز در تنظیمات وارد نشده است", 409)
    if not 1 <= ch <= s["channels"]:
        raise CameraError("دوربین پیدا نشد", 404)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(ch)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        lock = _ch_locks.setdefault(ch, threading.Lock())
    with lock:  # several viewers of one camera -> one NVR request
        with _cache_lock:
            hit = _cache.get(ch)
            if hit and time.time() - hit[0] < CACHE_SECONDS:
                return hit[1]
        with _nvr_slots:
            body = _fetch(s, ch)
        with _cache_lock:
            _cache[ch] = (time.time(), body)
        return body


# --------------------------------------------------------------------------- #
# Observations from the vision agent (London GPU)
# --------------------------------------------------------------------------- #

def _utc(t=None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _int(v, lo=0, hi=1000):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return None


def add_observations(conn, source: str, items) -> int:
    if not isinstance(items, list) or len(items) > 500:
        raise CameraError("فهرست مشاهدات نامعتبر است", 400)
    now = _utc()
    n = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        ch = _int(it.get("ch"), 1, 128)
        if ch is None:
            continue
        data = it.get("data")
        data = json.dumps(data, ensure_ascii=False)[:4000] if data is not None else None
        ts = it.get("ts") if isinstance(it.get("ts"), str) and re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", it["ts"]) else now
        conn.execute("INSERT INTO camera_obs(ch, ts, people, vehicles, busy, data, source) VALUES (?,?,?,?,?,?,?)",
                     (ch, ts, _int(it.get("people")), _int(it.get("vehicles")), _int(it.get("busy"), 0, 100), data, source[:40]))
        n += 1
    conn.execute("DELETE FROM camera_obs WHERE ts < ?", (_utc(time.time() - OBS_KEEP_DAYS * 86400),))
    return n


def latest_observations(conn, max_age_s: int = 300) -> dict:
    since = _utc(time.time() - max_age_s)
    out = {}
    for r in conn.execute("""SELECT o.ch, o.ts, o.people, o.vehicles, o.busy, o.data FROM camera_obs o
            JOIN (SELECT ch, MAX(id) AS id FROM camera_obs WHERE ts >= ? GROUP BY ch) m ON m.id = o.id""", (since,)):
        d = dict(r)
        try:
            d["data"] = json.loads(d["data"]) if d["data"] else None
        except ValueError:
            d["data"] = None
        out[str(r["ch"])] = d
    return out


def hourly(conn, ch: int, hours: int = 24) -> list:
    """People / busy per hour for one camera (for the detail view)."""
    since = _utc(time.time() - hours * 3600)
    return [dict(r) for r in conn.execute(
        """SELECT substr(ts, 1, 13) AS hour, MAX(people) AS people_max, ROUND(AVG(people), 1) AS people_avg,
                  MAX(vehicles) AS vehicles_max, ROUND(AVG(busy)) AS busy_avg, COUNT(*) AS samples
           FROM camera_obs WHERE ch = ? AND ts >= ? GROUP BY hour ORDER BY hour""", (ch, since))]
