"""Stand-alone Wi-Fi barcode scanners, one per station.

A scanner joins the factory Wi-Fi and reports every scan to the platform by itself,
with no phone or PC next to it. Two ways, depending on what the scanner supports:

1. HTTP (most "Wi-Fi / network" scanners and every Android scanner terminal):
       http://<platform>:8000/api/device/scan?key=<scanner key>&code=<scanned text>
   (GET or POST; POST may also send JSON {"key": ..., "code": ...} or the code as the body).
   Answer: 200 when recorded, 409/404 with the reason when not (the scanner beeps red).
2. TCP "client mode" (cheap Wi-Fi scanners): the scanner opens a TCP connection to
   <platform>:<scanner_tcp_port> and sends one line per scan. The scanner is recognised
   by its fixed IP address (set it in Settings). Each line is answered "OK ..." or "ERR ...".

Every scan is the same as scanning that piece at that station in the app: the
stage is completed, skipped earlier stages are recorded automatically, and a second
scan of the same piece is harmless.
"""
from __future__ import annotations

import ipaddress
import logging
import secrets
import socketserver
import threading
import time

from . import auth, domain

log = logging.getLogger("faraz.scanners")


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def list_scanners(conn) -> list:
    return [dict(r) for r in conn.execute(
        "SELECT id, name, station, ip, active, created_at, last_seen, last_code, last_result, scans "
        "FROM scanners ORDER BY active DESC, station, name")]


def _check_station(station):
    if station not in domain.STAGE_NAMES:
        raise domain.DomainError("ایستگاه نامعتبر است")
    return station


def _check_ip(ip):
    ip = (ip or "").strip()
    if not ip:
        return None
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        raise domain.DomainError("آدرس IP اسکنر نامعتبر است")
    return ip


def create_scanner(conn, actor_id, data: dict) -> dict:
    name = domain._clean_text(data.get("name"), "نام اسکنر", 60, required=True)
    station = _check_station(data.get("station"))
    ip = _check_ip(data.get("ip"))
    key = "fjs_" + secrets.token_urlsafe(18)
    cur = conn.execute("INSERT INTO scanners(name, station, key_hash, ip, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                       (name, station, auth._token_hash(key), ip, _now()))
    domain.log_activity(conn, actor_id, "admin", "اسکنر «%s» برای ایستگاه %s اضافه شد" % (name, domain.STAGE_NAMES[station]))
    return {"id": cur.lastrowid, "key": key}


def update_scanner(conn, actor_id, scanner_id: int, data: dict) -> None:
    row = conn.execute("SELECT * FROM scanners WHERE id = ?", (scanner_id,)).fetchone()
    if row is None:
        raise domain.NotFound("اسکنر پیدا نشد")
    station = _check_station(data.get("station", row["station"]))
    ip = _check_ip(data.get("ip", row["ip"]))
    active = 1 if data.get("active", row["active"]) else 0
    name = domain._clean_text(data.get("name", row["name"]), "نام اسکنر", 60, required=True)
    conn.execute("UPDATE scanners SET name = ?, station = ?, ip = ?, active = ? WHERE id = ?",
                 (name, station, ip, active, scanner_id))


def _find(conn, key=None, ip=None):
    if key:
        return conn.execute("SELECT * FROM scanners WHERE key_hash = ? AND active = 1",
                            (auth._token_hash(key.strip()),)).fetchone()
    if ip:
        return conn.execute("SELECT * FROM scanners WHERE ip = ? AND active = 1", (ip,)).fetchone()
    return None


def device_scan(db, code: str, key: str = None, ip: str = None) -> tuple:
    """Record one scan. Returns (http_status, result dict)."""
    code = (code or "").strip()
    with db.write() as conn:
        sc = _find(conn, key=key, ip=ip)
        if sc is None:
            return 401, {"ok": False, "error": "اسکنر شناخته نشد (کلید یا IP در تنظیمات ثبت نشده)"}
        if not code:
            return 400, {"ok": False, "error": "کدی خوانده نشد"}
        status = 200
        try:
            row = domain.resolve_piece(conn, code)
            res = domain.complete_stage(conn, None, row, sc["station"], "اسکنر %s" % sc["name"])
            out = {"ok": True, "result": res["result"], "message": res["message"], "code": row["code"],
                   "station": sc["station"]}
        except domain.DomainError as e:
            status = 404 if isinstance(e, domain.NotFound) else 409
            out = {"ok": False, "error": e.message, "station": sc["station"]}
        conn.execute("UPDATE scanners SET last_seen = ?, last_code = ?, last_result = ?, scans = scans + 1 WHERE id = ?",
                     (_now(), code[:80], (out.get("message") or out.get("error") or "")[:200], sc["id"]))
        return status, out


# --------------------------------------------------------------------------- #
# TCP client-mode scanners
# --------------------------------------------------------------------------- #

class _Handler(socketserver.StreamRequestHandler):
    timeout = 600

    def handle(self):
        ip = self.client_address[0]
        db = self.server.db
        while True:
            try:
                line = self.rfile.readline(512)
            except OSError:
                return
            if not line:
                return
            code = line.decode("utf-8", "replace").strip("\r\n\x00 \t")
            if not code:
                continue
            try:
                status, out = device_scan(db, code, ip=ip)
            except Exception:  # never let one bad scan kill the listener
                log.exception("scanner tcp")
                status, out = 500, {"error": "خطای داخلی"}
            reply = ("OK " + out.get("message", "")) if status == 200 else ("ERR " + out.get("error", ""))
            try:
                self.wfile.write((reply + "\r\n").encode("utf-8"))
            except OSError:
                return


class _TcpServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_tcp(db, host: str, port: int):
    """Start the TCP listener for client-mode scanners (port 0 = off)."""
    if not port:
        return None
    srv = _TcpServer((host, int(port)), _Handler)
    srv.db = db
    threading.Thread(target=srv.serve_forever, daemon=True, name="scanners-tcp").start()
    log.info("Scanner TCP listener on port %s", port)
    return srv
