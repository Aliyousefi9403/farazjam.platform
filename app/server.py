"""HTTP server: JSON API + static web app. Standard library only.

Design notes
* One SQLite connection per request (cheap), writes serialized by Database.write().
* Every error is caught and turned into JSON; one bad request can never kill the server.
* Auth: session cookie (HttpOnly, SameSite=Strict). State-changing requests must carry the
  ``X-FJ-Client`` header, which a cross-site form cannot set (CSRF protection).
"""
from __future__ import annotations

import csv
import io
import json
import logging
import mimetypes
import os
import re
import threading
import time
import traceback
from email.utils import formatdate
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import admin, auth, cameras, domain, finance, insights, optyway, scanners
from .db import Database

log = logging.getLogger("farazjam.http")

MAX_BODY = 2 * 1024 * 1024
ROLE_RANK = {"floor": 1, "office": 2, "manager": 3, "admin": 4}
VERSION = "1.0.0"

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- #
# Routing
# --------------------------------------------------------------------------- #

ROUTES = []


def route(method: str, pattern: str, role: str | None = "floor", write: bool = False):
    """Register a handler. ``role`` is the minimum role (None = public)."""
    regex = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$")

    def deco(fn):
        ROUTES.append((method, regex, fn, role, write))
        return fn
    return deco


class Request:
    def __init__(self, app, handler, method, path, query, body, user, token, params):
        self.app = app
        self.handler = handler
        self.method = method
        self.path = path
        self.query = query
        self.body = body
        self.user = user
        self.token = token
        self.params = params
        self.set_cookie = None

    @property
    def cfg(self):
        return self.app.cfg

    @property
    def db(self):
        return self.app.db

    def q(self, name, default=None):
        vals = self.query.get(name)
        return vals[0] if vals else default

    def json(self) -> dict:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise HttpError(400, "درخواست نامعتبر است")
        if not isinstance(data, dict):
            raise HttpError(400, "درخواست نامعتبر است")
        return data

    def int_param(self, name) -> int:
        try:
            return int(self.params[name])
        except (KeyError, ValueError):
            raise HttpError(404, "پیدا نشد")

    def require(self, role: str):
        if ROLE_RANK.get(self.user["role"], 0) < ROLE_RANK[role]:
            raise HttpError(403, "شما دسترسی به این بخش ندارید")


class Raw:
    """A non-JSON response (CSV download etc.)."""

    def __init__(self, body: bytes, content_type: str, filename: str | None = None):
        self.body = body
        self.content_type = content_type
        self.filename = filename


# --------------------------------------------------------------------------- #
# Auth and meta
# --------------------------------------------------------------------------- #


def _user_json(u) -> dict:
    station = u["station"] if "station" in u.keys() else None
    return {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"],
            "role_name": auth.ROLE_NAMES.get(u["role"], u["role"]), "station": station,
            "station_name": domain.STAGE_NAMES.get(station) if station else None}


def _check_station(req, stage):
    """A phone locked to one station may only record that station's work."""
    station = req.user["station"] if "station" in req.user.keys() else None
    if station and stage != station:
        raise HttpError(403, "این دستگاه فقط برای ایستگاه «%s» است" % domain.STAGE_NAMES.get(station, station))


@route("POST", "/api/login", role=None)
def api_login(req):
    data = req.json()
    username = domain.norm_digits(str(data.get("username") or "")).strip()
    pin = domain.norm_digits(str(data.get("pin") or "")).strip()
    key = (req.handler.client_address[0], username.lower())
    if req.app.throttle.blocked(key):
        raise HttpError(429, "تعداد تلاش‌ها زیاد بود؛ ۱۰ دقیقه بعد دوباره امتحان کنید")
    with req.db.read() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
    if user is None or not auth.verify_pin(pin, user["pin_hash"]):
        req.app.throttle.fail(key)
        time.sleep(0.4)
        raise HttpError(401, "نام کاربری یا رمز اشتباه است")
    req.app.throttle.reset(key)
    with req.db.write() as conn:
        token = auth.create_session(conn, user["id"], int(req.cfg.session_days),
                                    req.handler.headers.get("User-Agent", ""))
    req.set_cookie = token
    return {"user": _user_json(user)}


@route("POST", "/api/logout", role=None)
def api_logout(req):
    if req.token:
        with req.db.write() as conn:
            auth.delete_session(conn, req.token)
    req.set_cookie = ""
    return {"ok": True}


@route("GET", "/api/me", role=None)
def api_me(req):
    return {"user": _user_json(req.user) if req.user else None, "demo": req.app.demo,
            "company_name": req.cfg.company_name}


@route("GET", "/api/meta")
def api_meta(req):
    with req.db.read() as conn:
        glass_types = admin.list_glass_types(conn)
        on = domain.enabled_stages(conn)
        labels = domain.label_settings(conn)
    return {
        "stages": [{"code": c, "name": domain.STAGE_NAMES[c]} for c in on],
        "stages_all": [{"code": c, "name": n, "on": c in on} for c, n in domain.STAGES],
        "labels": labels,
        "piece_status": domain.PIECE_STATUS,
        "order_states": domain.ORDER_STATE_NAMES,
        "roles": auth.ROLE_NAMES,
        "glass_types": glass_types,
        "config": req.cfg.public(),
        "version": VERSION,
        "demo": req.app.demo,
    }


@route("GET", "/api/version")
def api_version(req):
    return {"v": req.db.data_version()}


@route("GET", "/api/health", role=None)
def api_health(req):
    return {"ok": True, "version": VERSION, "uptime_s": int(time.time() - req.app.started)}


@route("GET", "/api/dashboard")
def api_dashboard(req):
    with req.db.read() as conn:
        return domain.dashboard(conn, req.cfg)


@route("GET", "/api/activity")
def api_activity(req):
    with req.db.read() as conn:
        return {"items": domain.recent_activity(conn, min(int(req.q("limit", 100)), 500))}


@route("GET", "/api/search")
def api_search(req):
    with req.db.read() as conn:
        return domain.search(conn, req.cfg, req.q("q", ""))


# --------------------------------------------------------------------------- #
# Orders and customers
# --------------------------------------------------------------------------- #


@route("GET", "/api/orders")
def api_orders(req):
    with req.db.read() as conn:
        return {"items": domain.list_orders(conn, req.cfg, req.q("status", "open"), req.q("q", ""),
                                            int(req.q("limit", 300)))}


@route("POST", "/api/orders", role="office", write=True)
def api_order_create(req):
    data = req.json()
    with req.db.write() as conn:
        order_id = domain.create_order(conn, req.user["id"], data, req.cfg)
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, order_id)


@route("GET", "/api/orders/{id}")
def api_order(req):
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, req.int_param("id"))


@route("PATCH", "/api/orders/{id}", role="office", write=True)
def api_order_update(req):
    oid = req.int_param("id")
    with req.db.write() as conn:
        domain.update_order(conn, req.user["id"], oid, req.json())
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, oid)


@route("POST", "/api/orders/{id}/lines", role="office", write=True)
def api_order_add_lines(req):
    oid = req.int_param("id")
    with req.db.write() as conn:
        domain.add_lines(conn, req.user["id"], oid, req.json().get("lines"))
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, oid)


@route("DELETE", "/api/orders/{id}/lines/{line}", role="office", write=True)
def api_order_delete_line(req):
    oid = req.int_param("id")
    with req.db.write() as conn:
        domain.delete_line(conn, req.user["id"], oid, req.int_param("line"))
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, oid)


@route("POST", "/api/orders/{id}/cancel", role="office", write=True)
def api_order_cancel(req):
    oid = req.int_param("id")
    with req.db.write() as conn:
        domain.cancel_order(conn, req.user["id"], oid)
    with req.db.read() as conn:
        return domain.order_detail(conn, req.cfg, oid)


@route("GET", "/api/customers")
def api_customers(req):
    with req.db.read() as conn:
        return {"items": domain.list_customers(conn, req.q("q", ""), int(req.q("limit", 50)))}


@route("GET", "/api/customers/{id}")
def api_customer(req):
    with req.db.read() as conn:
        return domain.customer_detail(conn, req.cfg, req.int_param("id"))


# --------------------------------------------------------------------------- #
# Pieces and scanning
# --------------------------------------------------------------------------- #


@route("GET", "/api/pieces/{code}")
def api_piece(req):
    with req.db.read() as conn:
        row = domain.resolve_piece(conn, req.params["code"])
        return domain.piece_view(conn, row["id"])


@route("POST", "/api/scan", write=True)
def api_scan(req):
    data = req.json()
    _check_station(req, data.get("stage"))
    with req.db.write() as conn:
        result = domain.scan(conn, req.user["id"], data.get("code"), data.get("stage"))
    with req.db.read() as conn:
        result["station"] = domain.station_stats(conn, req.cfg, data.get("stage"))
    return result


@route("POST", "/api/pieces/{id}/broken", write=True)
def api_piece_broken(req):
    data = req.json()
    with req.db.write() as conn:
        row = domain.get_piece_row(conn, req.int_param("id"))
        return domain.mark_broken(conn, req.user["id"], row, data.get("stage"), data.get("reason"),
                                  data.get("remake", True) is not False)


@route("POST", "/api/pieces/{id}/undo", write=True)
def api_piece_undo(req):
    with req.db.write() as conn:
        row = domain.get_piece_row(conn, req.int_param("id"))
        return domain.undo_last(conn, req.user, row)


@route("GET", "/api/stations/{stage}")
def api_station(req):
    if req.params["stage"] not in domain.STAGE_NAMES:
        raise HttpError(404, "ایستگاه پیدا نشد")
    with req.db.read() as conn:
        return domain.station_stats(conn, req.cfg, req.params["stage"])


# --------------------------------------------------------------------------- #
# Cutting
# --------------------------------------------------------------------------- #


@route("GET", "/api/cutting/queue")
def api_cut_queue(req):
    with req.db.read() as conn:
        return {"groups": domain.cutting_queue(conn), "batches": domain.list_batches(conn, "planned")}


@route("GET", "/api/cutting/batches")
def api_batches(req):
    with req.db.read() as conn:
        return {"items": domain.list_batches(conn, req.q("status", "all"))}


@route("POST", "/api/cutting/batches", role="manager", write=True)
def api_batch_create(req):
    data = req.json()
    with req.db.write() as conn:
        bid = domain.create_batch(conn, req.user["id"], data.get("piece_ids"), req.cfg, data.get("notes"))
    with req.db.read() as conn:
        return domain.batch_detail(conn, req.cfg, bid)


@route("GET", "/api/cutting/batches/{id}")
def api_batch(req):
    with req.db.read() as conn:
        b = domain.batch_detail(conn, req.cfg, req.int_param("id"))
        b["fill"] = insights.fill_suggestions(conn, req.cfg, req.int_param("id"))
        return b


@route("POST", "/api/cutting/batches/{id}/add", role="manager", write=True)
def api_batch_add(req):
    with req.db.write() as conn:
        n = domain.batch_add_pieces(conn, req.user["id"], req.int_param("id"), req.json().get("piece_ids"), req.cfg)
    return {"added": n}


@route("POST", "/api/cutting/batches/{id}/cut", write=True)
def api_batch_cut(req):
    data = req.json()
    with req.db.write() as conn:
        res = domain.mark_batch_cut(conn, req.user["id"], req.int_param("id"), data.get("broken_ids"))
    with req.db.read() as conn:
        res["batch"] = domain.batch_detail(conn, req.cfg, req.int_param("id"))
    return res


@route("POST", "/api/cutting/batches/{id}/cancel", role="manager", write=True)
def api_batch_cancel(req):
    with req.db.write() as conn:
        domain.cancel_batch(conn, req.user["id"], req.int_param("id"))
    return {"ok": True}


@route("GET", "/api/cutting/batches/{id}/csv")
def api_batch_csv(req):
    with req.db.read() as conn:
        b = domain.batch_detail(conn, req.cfg, req.int_param("id"))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["width_mm", "height_mm", "qty", "thickness_mm", "glass_type", "codes", "customers"])
    for s in b["sizes"]:
        w.writerow([s["w"], s["h"], s["qty"], b["thickness"], b["glass_type"], " ".join(s["codes"]),
                    " / ".join(s["customers"])])
    body = ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel shows Persian correctly
    return Raw(body, "text/csv; charset=utf-8", "cut-batch-%d.csv" % b["batch_no"])


@route("GET", "/api/cutting/batches/{id}/optyway", role="office")
def api_batch_optyway(req):
    with req.db.read() as conn:
        b = domain.batch_detail(conn, req.cfg, req.int_param("id"))
        s = optyway.load_settings(conn)
    return {"batch_no": b["batch_no"], "thickness": b["thickness"], "glass_type": b["glass_type"],
            "status": b["status"], "settings": s, "codes": optyway.key_codes(b, s),
            "file_name": optyway.file_name(b, s),
            "file_preview": optyway.file_bytes(b, s).decode(s["file_encoding"], errors="replace")}


@route("GET", "/api/cutting/batches/{id}/optyway/file", role="office")
def api_batch_optyway_file(req):
    with req.db.read() as conn:
        b = domain.batch_detail(conn, req.cfg, req.int_param("id"))
        s = optyway.load_settings(conn)
    return Raw(optyway.file_bytes(b, s), "text/plain", optyway.file_name(b, s))


@route("POST", "/api/cutting/batches/{id}/optyway/send", role="office")
def api_batch_optyway_send(req):
    with req.db.read() as conn:
        b = domain.batch_detail(conn, req.cfg, req.int_param("id"))
        s = optyway.load_settings(conn)
    path = optyway.write_file(b, s)
    log.info("optyway file written: %s", path)
    return {"ok": True, "path": path}


# --------------------------------------------------------------------------- #
# Cameras (NVR snapshots, read-only) and vision observations
# --------------------------------------------------------------------------- #


def _camera_call(fn):
    try:
        return fn()
    except cameras.CameraError as e:
        raise HttpError(e.status, e.message)


@route("GET", "/api/cameras", role="manager")
def api_cameras(req):
    with req.db.read() as conn:
        s = cameras.load_settings(conn)
        obs = cameras.latest_observations(conn)
    return {"settings": cameras.public_settings(s), "channels": cameras.channel_list(s), "observations": obs}


@route("GET", "/api/cameras/{ch}/snapshot.jpg", role="manager")
def api_camera_snapshot(req):
    ch = req.int_param("ch")
    with req.db.read() as conn:
        s = cameras.load_settings(conn)
    body = _camera_call(lambda: cameras.snapshot(s, ch))
    return Raw(body, "image/jpeg")


@route("GET", "/api/cameras/{ch}/hourly", role="manager")
def api_camera_hourly(req):
    with req.db.read() as conn:
        return {"items": cameras.hourly(conn, req.int_param("ch"), min(int(req.q("hours", 24)), 24 * 14))}


@route("POST", "/api/cameras/settings", role="admin", write=True)
def api_camera_settings(req):
    with req.db.write() as conn:
        s = _camera_call(lambda: cameras.save_settings(conn, req.json()))
        domain.log_activity(conn, req.user["id"], "admin", "تنظیمات دوربین‌ها تغییر کرد")
    return {"settings": cameras.public_settings(s), "channels": cameras.channel_list(s)}


@route("POST", "/api/cameras/observations", role="office", write=True)
def api_camera_observations(req):
    data = req.json()
    source = req.user.get("agent") if isinstance(req.user, auth.TokenUser) else req.user["username"]
    with req.db.write() as conn:
        n = _camera_call(lambda: cameras.add_observations(conn, source or "agent", data.get("items")))
    return {"saved": n}


# --------------------------------------------------------------------------- #
# Stations, label printing, Wi-Fi scanners, order estimate, sales (Sepidar)
# --------------------------------------------------------------------------- #


@route("POST", "/api/settings/stages", role="admin", write=True)
def api_set_stages(req):
    with req.db.write() as conn:
        return domain.set_enabled_stages(conn, req.user["id"], req.json().get("stages"))


@route("GET", "/api/settings/labels", role="office")
def api_label_settings(req):
    with req.db.read() as conn:
        return {"settings": domain.label_settings(conn)}


@route("POST", "/api/settings/labels", role="manager", write=True)
def api_label_settings_save(req):
    with req.db.write() as conn:
        return {"settings": domain.save_label_settings(conn, req.user["id"], req.json())}


@route("GET", "/api/print/jobs", role="office")
def api_print_jobs(req):
    with req.db.read() as conn:
        return {"items": domain.list_print_jobs(conn, min(int(req.q("limit", 30)), 200))}


@route("POST", "/api/print/jobs/{id}/cancel", role="office", write=True)
def api_print_job_cancel(req):
    with req.db.write() as conn:
        domain.cancel_print_job(conn, req.user["id"], req.int_param("id"))
    return {"ok": True}


@route("POST", "/api/print/jobs/{id}/retry", role="office", write=True)
def api_print_job_retry(req):
    with req.db.write() as conn:
        domain.retry_print_job(conn, req.user["id"], req.int_param("id"))
    return {"ok": True}


@route("POST", "/api/print/order/{id}", role="office", write=True)
def api_print_order(req):
    with req.db.write() as conn:
        return {"count": domain.queue_order_labels(conn, req.user["id"], req.int_param("id"))}


@route("POST", "/api/print/batch/{id}", write=True)
def api_print_batch(req):
    sheet = req.json().get("sheet")
    with req.db.write() as conn:
        return domain.queue_batch_labels(conn, req.cfg, req.user["id"], req.int_param("id"),
                                         int(sheet) if sheet not in (None, "") else None)


@route("GET", "/api/cutting/batches/{id}/plan")
def api_batch_plan(req):
    with req.db.read() as conn:
        plan = domain.batch_label_plan(conn, req.cfg, req.int_param("id"))
        jobs = [dict(r) for r in conn.execute(
            "SELECT id, title, count, status, created_at, done_at FROM print_jobs WHERE kind = 'batch' AND ref_id = ? "
            "ORDER BY id DESC LIMIT 10", (req.int_param("id"),))]
    return {"sheets": plan["sheets"], "sheet_count": plan["sheet_count"], "jobs": jobs}


@route("POST", "/api/orders/estimate", role="office")
def api_order_estimate(req):
    data = req.json()
    with req.db.read() as conn:
        return insights.estimate_new_order(conn, req.cfg, data.get("lines"), bool(data.get("priority")))


@route("GET", "/api/device/scan", role=None)
@route("POST", "/api/device/scan", role=None)
def api_device_scan(req):
    key, code = req.q("key"), req.q("code")
    if req.method == "POST" and req.body:
        text = req.body.decode("utf-8", "replace").strip()
        if text.startswith("{"):
            try:
                d = json.loads(text)
                key, code = d.get("key") or key, d.get("code") or d.get("barcode") or code
            except ValueError:
                pass
        elif "=" in text and ("code=" in text or "key=" in text):
            form = parse_qs(text)
            key = (form.get("key") or [key])[0]
            code = (form.get("code") or form.get("barcode") or [code])[0]
        elif not code:
            code = text
    status, out = scanners.device_scan(req.db, code, key=key)
    if status != 200:
        raise HttpError(status, out.get("error") or "خطا")
    return out


@route("GET", "/api/scanners", role="admin")
def api_scanners(req):
    with req.db.read() as conn:
        return {"items": scanners.list_scanners(conn), "tcp_port": int(req.cfg.scanner_tcp_port)}


@route("POST", "/api/scanners", role="admin", write=True)
def api_scanner_create(req):
    with req.db.write() as conn:
        return scanners.create_scanner(conn, req.user["id"], req.json())


@route("PATCH", "/api/scanners/{id}", role="admin", write=True)
def api_scanner_update(req):
    with req.db.write() as conn:
        scanners.update_scanner(conn, req.user["id"], req.int_param("id"), req.json())
    return {"ok": True}


@route("GET", "/api/finance", role="manager")
def api_finance(req):
    with req.db.read() as conn:
        return finance.summary(conn, req.cfg)


@route("POST", "/api/finance/import", role="admin", write=True)
def api_finance_import(req):
    files = req.json().get("files") or []
    out = []
    with req.db.write() as conn:
        for f in files[:12]:
            try:
                out.append(finance.import_text(conn, str(f.get("name")), str(f.get("text") or "")))
            except finance.FinanceError as e:
                raise HttpError(400, e.message if hasattr(e, "message") else str(e))
    return {"imported": out}


@route("GET", "/api/optyway/settings", role="office")
def api_optyway_settings(req):
    with req.db.read() as conn:
        return {"settings": optyway.load_settings(conn), "defaults": optyway.DEFAULTS,
                "encodings": list(optyway.ENCODINGS)}


@route("POST", "/api/optyway/settings", role="admin", write=True)
def api_optyway_settings_save(req):
    with req.db.write() as conn:
        return {"settings": optyway.save_settings(conn, req.json())}


# --------------------------------------------------------------------------- #
# Furnace
# --------------------------------------------------------------------------- #


@route("GET", "/api/furnace/loads")
def api_loads(req):
    with req.db.read() as conn:
        return {"items": domain.list_loads(conn)}


@route("POST", "/api/furnace/loads", write=True)
def api_load_open(req):
    _check_station(req, "tempering")
    with req.db.write() as conn:
        lid = domain.open_load(conn, req.user["id"], req.json().get("notes"))
    with req.db.read() as conn:
        return domain.load_detail(conn, lid)


@route("GET", "/api/furnace/loads/{id}")
def api_load(req):
    with req.db.read() as conn:
        return domain.load_detail(conn, req.int_param("id"))


def _load_action(req, fn, *args):
    _check_station(req, "tempering")
    lid = req.int_param("id")
    with req.db.write() as conn:
        res = fn(conn, req.user["id"], lid, *args) or {}
    with req.db.read() as conn:
        res["load"] = domain.load_detail(conn, lid)
    return res


@route("POST", "/api/furnace/loads/{id}/add", write=True)
def api_load_add(req):
    return _load_action(req, domain.load_add, req.json().get("code"))


@route("POST", "/api/furnace/loads/{id}/remove", write=True)
def api_load_remove(req):
    return _load_action(req, domain.load_remove, int(req.json().get("piece_id") or 0))


@route("POST", "/api/furnace/loads/{id}/fire", write=True)
def api_load_fire(req):
    return _load_action(req, domain.fire_load)


@route("POST", "/api/furnace/loads/{id}/unload", write=True)
def api_load_unload(req):
    return _load_action(req, domain.load_unload, req.json().get("code"))


@route("POST", "/api/furnace/loads/{id}/close", write=True)
def api_load_close(req):
    return _load_action(req, domain.close_load, bool(req.json().get("confirm")))


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #


@route("GET", "/api/dispatch/ready")
def api_ready(req):
    with req.db.read() as conn:
        return {"items": domain.ready_for_dispatch(conn, req.cfg), "deliveries": domain.list_deliveries(conn)}


@route("POST", "/api/deliveries", role="office", write=True)
def api_delivery_create(req):
    with req.db.write() as conn:
        did = domain.create_delivery(conn, req.user["id"], req.json())
    with req.db.read() as conn:
        return domain.delivery_detail(conn, req.cfg, did)


@route("GET", "/api/deliveries/{id}")
def api_delivery(req):
    with req.db.read() as conn:
        return domain.delivery_detail(conn, req.cfg, req.int_param("id"))


@route("POST", "/api/deliveries/{id}/dispatch", write=True)
def api_delivery_dispatch(req):
    did = req.int_param("id")
    with req.db.write() as conn:
        res = domain.dispatch_delivery(conn, req.user["id"], did)
    with req.db.read() as conn:
        res["delivery"] = domain.delivery_detail(conn, req.cfg, did)
    return res


@route("POST", "/api/deliveries/{id}/cancel", role="office", write=True)
def api_delivery_cancel(req):
    with req.db.write() as conn:
        domain.cancel_delivery(conn, req.user["id"], req.int_param("id"))
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Offcuts and labels
# --------------------------------------------------------------------------- #


@route("GET", "/api/offcuts")
def api_offcuts(req):
    with req.db.read() as conn:
        return {"items": domain.list_offcuts(conn, req.q("status", "available"), req.q("thickness"),
                                             req.q("glass_type"))}


@route("POST", "/api/offcuts", write=True)
def api_offcut_create(req):
    with req.db.write() as conn:
        oid = domain.create_offcut(conn, req.user["id"], req.json())
    with req.db.read() as conn:
        return dict(conn.execute("SELECT * FROM offcuts WHERE id = ?", (oid,)).fetchone())


@route("POST", "/api/offcuts/{id}/status", write=True)
def api_offcut_status(req):
    data = req.json()
    with req.db.write() as conn:
        domain.set_offcut_status(conn, req.user["id"], req.int_param("id"), data.get("status"),
                                 data.get("used_for"))
    return {"ok": True}


def _ids(value):
    if not value:
        return None
    try:
        return [int(x) for x in str(value).split(",") if x.strip()]
    except ValueError:
        raise HttpError(400, "شناسه نامعتبر")


@route("GET", "/api/labels")
def api_labels(req):
    with req.db.read() as conn:
        items = domain.labels(conn, req.cfg, piece_ids=_ids(req.q("pieces")),
                              batch_id=int(req.q("batch")) if req.q("batch") else None,
                              order_id=int(req.q("order")) if req.q("order") else None,
                              offcut_ids=_ids(req.q("offcuts")))
    return {"items": items, "label": {"w": req.cfg.label_width_mm, "h": req.cfg.label_height_mm},
            "company_name": req.cfg.company_name}


@route("POST", "/api/labels/printed", write=True)
def api_labels_printed(req):
    with req.db.write() as conn:
        domain.mark_labels_printed(conn, req.json().get("piece_ids"))
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Insights, suggestions inbox, agent API
# --------------------------------------------------------------------------- #


@route("GET", "/api/insights", role="manager")
def api_insights(req):
    with req.db.read() as conn:
        return insights.overview(conn, req.cfg)


@route("POST", "/api/insights/run", role="manager", write=True)
def api_insights_run(req):
    with req.db.write() as conn:
        n = insights.run_rules(conn, req.cfg)
    return {"created": n}


@route("GET", "/api/suggestions", role="manager")
def api_suggestions(req):
    with req.db.read() as conn:
        return {"items": insights.list_suggestions(conn, req.q("status", "pending"), min(int(req.q("limit", 100)), 500))}


@route("POST", "/api/suggestions", role="office", write=True)
def api_suggestion_add(req):
    """Agents (API token with scope 'suggest') post proposals here. A person decides in the app."""
    data = req.json()
    source = req.user.get("agent") if isinstance(req.user, auth.TokenUser) else req.user["username"]
    title = domain._clean_text(data.get("title"), "عنوان", 200, required=True)
    with req.db.write() as conn:
        sid = insights.add_suggestion(conn, source or "agent", str(data.get("kind") or "note"), title,
                                      str(data.get("body") or ""), data.get("payload"), int(data.get("priority") or 0),
                                      data.get("dedupe_key"))
    return {"id": sid, "duplicate": sid is None}


@route("POST", "/api/suggestions/{id}/decide", role="manager", write=True)
def api_suggestion_decide(req):
    with req.db.write() as conn:
        insights.decide_suggestion(conn, req.user["id"], req.int_param("id"), req.json().get("status"))
    return {"ok": True}


@route("GET", "/api/agent/snapshot", role="office")
def api_agent_snapshot(req):
    with req.db.read() as conn:
        return insights.agent_snapshot(conn, req.cfg)


@route("POST", "/api/admin/customers/import", role="admin", write=True)
def api_customers_import(req):
    with req.db.write() as conn:
        return admin.import_customers(conn, req.user["id"], req.json().get("text"))


@route("GET", "/api/admin/tokens", role="admin")
def api_tokens(req):
    with req.db.read() as conn:
        return {"items": admin.list_tokens(conn)}


@route("POST", "/api/admin/tokens", role="admin", write=True)
def api_token_create(req):
    with req.db.write() as conn:
        token = admin.create_token(conn, req.user["id"], req.json())
    return {"token": token}


@route("POST", "/api/admin/tokens/{id}/revoke", role="admin", write=True)
def api_token_revoke(req):
    with req.db.write() as conn:
        admin.revoke_token(conn, req.user["id"], req.int_param("id"))
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Admin
# --------------------------------------------------------------------------- #


@route("GET", "/api/users", role="admin")
def api_users(req):
    with req.db.read() as conn:
        return {"items": admin.list_users(conn)}


@route("POST", "/api/users", role="admin", write=True)
def api_user_create(req):
    with req.db.write() as conn:
        admin.create_user(conn, req.user["id"], req.json())
    with req.db.read() as conn:
        return {"items": admin.list_users(conn)}


@route("PATCH", "/api/users/{id}", role="admin", write=True)
def api_user_update(req):
    with req.db.write() as conn:
        admin.update_user(conn, req.user["id"], req.int_param("id"), req.json())
    with req.db.read() as conn:
        return {"items": admin.list_users(conn)}


@route("POST", "/api/me/pin", write=True)
def api_my_pin(req):
    data = req.json()
    with req.db.read() as conn:
        row = conn.execute("SELECT pin_hash FROM users WHERE id = ?", (req.user["id"],)).fetchone()
    if not auth.verify_pin(domain.norm_digits(str(data.get("old_pin") or "")), row["pin_hash"]):
        raise HttpError(400, "رمز فعلی اشتباه است")
    new = auth.validate_pin(domain.norm_digits(str(data.get("new_pin") or "")))
    with req.db.write() as conn:
        conn.execute("UPDATE users SET pin_hash = ? WHERE id = ?", (auth.hash_pin(new), req.user["id"]))
    return {"ok": True}


@route("GET", "/api/glass-types", role="office")
def api_glass_types(req):
    with req.db.read() as conn:
        return {"items": admin.list_glass_types(conn, include_inactive=True)}


@route("POST", "/api/glass-types", role="manager", write=True)
def api_glass_type_add(req):
    with req.db.write() as conn:
        admin.add_glass_type(conn, req.user["id"], req.json().get("name"))
    with req.db.read() as conn:
        return {"items": admin.list_glass_types(conn, include_inactive=True)}


@route("PATCH", "/api/glass-types/{id}", role="manager", write=True)
def api_glass_type_toggle(req):
    with req.db.write() as conn:
        admin.set_glass_type_active(conn, req.user["id"], req.int_param("id"), bool(req.json().get("active")))
    with req.db.read() as conn:
        return {"items": admin.list_glass_types(conn, include_inactive=True)}


@route("GET", "/api/admin/backups", role="admin")
def api_backups(req):
    return {"items": req.db.list_backups(req.cfg.path("backup_dir"))[:100],
            "dir": req.cfg.path("backup_dir")}


@route("POST", "/api/admin/backup", role="admin", write=True)
def api_backup_now(req):
    path = req.db.backup(req.cfg.path("backup_dir"), int(req.cfg.backup_keep), "manual")
    return {"ok": True, "name": os.path.basename(path)}


# --------------------------------------------------------------------------- #
# The application and request handler
# --------------------------------------------------------------------------- #


class App:
    def __init__(self, cfg, db: Database, web_root: str, demo: bool = False):
        self.cfg = cfg
        self.db = db
        self.web_root = os.path.abspath(web_root)
        self.demo = demo
        self.throttle = auth.LoginThrottle()
        self.started = time.time()
        self._static_cache = {}
        self._static_lock = threading.Lock()

    def static_file(self, rel: str):
        """Return (body, etag, content_type) or None. Cached in memory, refreshed on mtime change."""
        rel = rel.lstrip("/") or "index.html"
        full = os.path.abspath(os.path.join(self.web_root, rel))
        if not full.startswith(self.web_root + os.sep) or not os.path.isfile(full):
            return None
        mtime = os.path.getmtime(full)
        with self._static_lock:
            hit = self._static_cache.get(full)
            if hit and hit[0] == mtime:
                return hit[1:]
        with open(full, "rb") as fh:
            body = fh.read()
        etag = '"%x-%x"' % (int(mtime), len(body))
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json", "application/manifest+json"):
            ctype += "; charset=utf-8"
        with self._static_lock:
            self._static_cache[full] = (mtime, body, etag, ctype)
        return body, etag, ctype


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                               "script-src 'self'; connect-src 'self'; font-src 'self'; media-src 'self' blob:; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FarazJam/" + VERSION
    sys_version = ""
    app: App = None  # set by make_server

    # Quiet default logging; we log ourselves.
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        start = time.time()
        status = 500
        try:
            parts = urlsplit(self.path)
            path = parts.path
            if path.startswith("/api/"):
                status = self._api(method, path, parse_qs(parts.query))
            else:
                status = self._static(method, path)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            log.error("Unhandled error on %s %s\n%s", method, self.path, traceback.format_exc())
            try:
                self._send_json(500, {"error": "خطای داخلی سرور؛ دوباره امتحان کنید"})
            except Exception:
                pass
        finally:
            ms = (time.time() - start) * 1000
            if self.path.startswith("/api/") and not self.path.startswith("/api/version"):
                log.info("%s %s %s %d %.0fms", self.client_address[0], method, self.path[:200], status, ms)

    # --- API ---

    def _token(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            c = SimpleCookie()
            c.load(raw)
            m = c.get(auth.SESSION_COOKIE)
            return m.value if m else None
        except Exception:
            return None

    def _api(self, method, path, query) -> int:
        app = self.app
        if method == "HEAD":
            method = "GET"
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._send_json(413, {"error": "درخواست بیش از حد بزرگ است"})
            self.close_connection = True
            return 413
        body = self.rfile.read(length) if length else b""

        match = None
        allowed = False
        for m, regex, fn, role, write in ROUTES:
            mo = regex.match(path)
            if mo:
                allowed = True
                if m == method:
                    match = (fn, role, write, mo.groupdict())
                    break
        if match is None:
            code = 405 if allowed else 404
            self._send_json(code, {"error": "مسیر پیدا نشد" if code == 404 else "روش نامعتبر"})
            return code
        fn, role, write, params = match

        bearer = self.headers.get("Authorization", "")
        if bearer.startswith("Bearer "):
            # Agents: API token, no cookies (so no CSRF risk). Read-only, plus posting suggestions.
            with app.db.read() as conn:
                agent = auth.user_for_api_token(conn, bearer[7:].strip())
            if agent is None:
                self._send_json(401, {"error": "کلید دسترسی نامعتبر است", "code": "auth"})
                return 401
            allowed_write = (path in ("/api/suggestions", "/api/cameras/observations") and method == "POST"
                             and agent["scope"] == "suggest")
            # The vision agent may read camera snapshots (the human camera screen is manager-only).
            camera_read = method == "GET" and (path == "/api/cameras" or path.startswith("/api/cameras/"))
            if (method != "GET" and not allowed_write) or role is None or (
                    ROLE_RANK[role] > ROLE_RANK["office"] and not camera_read):
                self._send_json(403, {"error": "این کلید فقط اجازه خواندن و ثبت پیشنهاد دارد"})
                return 403
            req = Request(app, self, method, path, query, body, agent, None, params)
            return self._run(req, fn, method)

        if method != "GET" and self.headers.get("X-FJ-Client") != "1" and path != "/api/device/scan":
            self._send_json(403, {"error": "درخواست نامعتبر (CSRF)"})
            return 403

        token = self._token()
        user = None
        if token:
            with app.db.read() as conn:
                user = auth.user_for_token(conn, token)
            if user is not None and (not user["last_seen"] or user["last_seen"][:13] != time.strftime(
                    "%Y-%m-%dT%H", time.gmtime())):
                # Touch last_seen at most hourly (without bumping data_version for everyone).
                with app.db.read() as conn:
                    try:
                        conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?",
                                     (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), auth._token_hash(token)))
                    except Exception:
                        pass
        if role is not None:
            if user is None:
                self._send_json(401, {"error": "لطفاً وارد شوید", "code": "auth"})
                return 401
            if ROLE_RANK.get(user["role"], 0) < ROLE_RANK[role]:
                self._send_json(403, {"error": "شما دسترسی به این بخش ندارید"})
                return 403

        req = Request(app, self, method, path, query, body, user, token, params)
        return self._run(req, fn, method)

    def _run(self, req, fn, method) -> int:
        app = self.app
        try:
            result = fn(req)
            status = 200
        except HttpError as e:
            result, status = {"error": e.message}, e.status
        except domain.DomainError as e:
            result, status = {"error": e.message, **({"data": e.data} if e.data else {})}, e.status
        except ValueError as e:
            result, status = {"error": str(e) or "مقدار نامعتبر"}, 400
        if isinstance(result, Raw):
            headers = {}
            if result.content_type == "image/jpeg":
                headers["Cache-Control"] = "no-store"
            if result.filename:
                headers["Content-Disposition"] = 'attachment; filename="%s"' % result.filename
            self._send(status, result.body, result.content_type, headers, method == "HEAD")
            return status
        extra = {}
        if req.set_cookie is not None:
            if req.set_cookie:
                extra["Set-Cookie"] = "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict" % (
                    auth.SESSION_COOKIE, req.set_cookie, int(app.cfg.session_days) * 86400)
            else:
                extra["Set-Cookie"] = "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict" % auth.SESSION_COOKIE
        self._send_json(status, result, extra)
        return status

    # --- static ---

    def _static(self, method, path) -> int:
        if method not in ("GET", "HEAD"):
            self._send_json(405, {"error": "روش نامعتبر"})
            return 405
        found = self.app.static_file(path)
        if found is None:
            if "." in os.path.basename(path):
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return 404
            found = self.app.static_file("index.html")  # SPA fallback
            if found is None:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return 404
        body, etag, ctype = found
        cache = "no-cache"
        if path.startswith("/fonts/") or path.startswith("/vendor/"):
            cache = "public, max-age=604800"
        if self.headers.get("If-None-Match") == etag:
            self._send(304, b"", None, {"ETag": etag, "Cache-Control": cache}, True)
            return 304
        self._send(200, body, ctype, {"ETag": etag, "Cache-Control": cache}, method == "HEAD")
        return 200

    # --- low level ---

    def _send_json(self, status, data, headers=None):
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        h = {"Cache-Control": "no-store"}
        h.update(headers or {})
        self._send(status, body, "application/json; charset=utf-8", h)

    def _send(self, status, body, ctype, headers=None, head_only=False):
        self.send_response(status)
        if ctype:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Date", formatdate(usegmt=True))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head_only and status != 304:
            self.wfile.write(body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second copy silently share the port.
    allow_reuse_address = os.name != "nt"
    request_queue_size = 64

    def handle_error(self, request, client_address):
        log.warning("Connection error from %s", client_address[0])


def make_server(app: App, host: str, port: int) -> Server:
    handler = type("BoundHandler", (Handler,), {"app": app, "timeout": 60})
    return Server((host, port), handler)
