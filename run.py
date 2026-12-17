"""Start the Faraz Jam factory platform.

    python run.py                 normal start (creates the database on first run)
    python run.py --demo          start with demo data in data-demo/ (safe to play with)
    python run.py --port 8080     different port
    python run.py --reset-pin admin   set a new PIN for a user and exit
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:  # the Windows embeddable Python does not add the script folder
    sys.path.insert(0, ROOT)

import argparse  # noqa: E402
import logging  # noqa: E402
import logging.handlers  # noqa: E402
import secrets  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

from app import auth, domain, finance, insights, scanners  # noqa: E402
from app.config import load_config  # noqa: E402
from app.db import Database, utcnow  # noqa: E402
from app.server import VERSION, App, make_server  # noqa: E402

log = logging.getLogger("farazjam")


def setup_logging(log_dir: str) -> None:
    os.makedirs(log_dir, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(os.path.join(log_dir, "server.log"), maxBytes=5 * 1024 * 1024,
                                              backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)


def lan_addresses():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packet is sent
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def ensure_admin(db: Database, data_dir: str) -> None:
    with db.write() as conn:
        domain.seed_reference_data(conn)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            return
        pin = "".join(secrets.choice("0123456789") for _ in range(6))
        conn.execute("INSERT INTO users(username, full_name, role, pin_hash, active, created_at) "
                     "VALUES ('admin', 'مدیر سیستم', 'admin', ?, 1, ?)", (auth.hash_pin(pin), utcnow()))
    path = os.path.join(data_dir, "FIRST_ADMIN_PIN.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("username: admin\nPIN: %s\n\nChange it after the first login (Settings), then delete this file.\n" % pin)
    log.warning("Created user 'admin' with PIN %s (also saved in %s)", pin, path)


def background_jobs(db: Database, cfg, stop: threading.Event) -> None:
    interval = max(0.25, float(cfg.backup_interval_hours)) * 3600
    last_backup = 0.0
    last_rules = 0.0
    last_finance = 0.0
    finance_seen = {}
    while not stop.wait(60):
        try:
            if time.time() - last_backup >= interval:
                db.backup(cfg.path("backup_dir"), int(cfg.backup_keep), "auto")
                last_backup = time.time()
            with db.read() as conn:
                auth.purge_expired_sessions(conn)
            if time.time() - last_rules >= 3600:
                with db.write() as conn:
                    n = insights.run_rules(conn, cfg)
                if n:
                    log.info("Rule agent added %d suggestions", n)
                last_rules = time.time()
            if cfg.finance_dir and time.time() - last_finance >= 600:
                last_finance = time.time()
                for r in finance.import_folder(db, cfg.finance_dir, finance_seen):
                    log.info("Sepidar %s %s: %d rows imported", r["src"], r["kind"], r["rows"])
        except Exception:
            log.exception("Background job failed (will retry)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Faraz Jam factory platform")
    ap.add_argument("--config", help="path to config.json (default: ./config.json)")
    ap.add_argument("--demo", action="store_true", help="use a separate demo database filled with sample data")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--reset-pin", metavar="USERNAME", help="set a new PIN for a user and exit")
    args = ap.parse_args(argv)

    overrides = {}
    if args.host:
        overrides["host"] = args.host
    if args.port:
        overrides["port"] = args.port
    if args.demo:
        overrides.update(data_dir="data-demo", backup_dir="data-demo/backups", log_dir="data-demo/logs")
    cfg = load_config(ROOT, args.config, overrides)
    setup_logging(cfg.path("log_dir"))

    db = Database(os.path.join(cfg.path("data_dir"), "farazjam.db"))
    db.init()

    if args.reset_pin:
        pin = input("New PIN for %s: " % args.reset_pin).strip()
        pin = auth.validate_pin(domain.norm_digits(pin))
        with db.write() as conn:
            n = conn.execute("UPDATE users SET pin_hash = ?, active = 1 WHERE username = ?",
                             (auth.hash_pin(pin), args.reset_pin)).rowcount
        print("PIN updated." if n else "No such user.")
        return 0 if n else 1

    if args.demo:
        from app.seed import seed_demo
        with db.read() as conn:
            empty = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        if empty:
            log.info("Creating demo data (takes a few seconds)...")
            seed_demo(db, cfg)
    else:
        ensure_admin(db, cfg.path("data_dir"))

    try:
        db.backup(cfg.path("backup_dir"), int(cfg.backup_keep), "startup")
    except Exception:
        log.exception("Startup backup failed")

    app = App(cfg, db, os.path.join(ROOT, "web"), demo=args.demo)
    try:
        httpd = make_server(app, cfg.host, int(cfg.port))
    except OSError as e:
        log.error("Cannot listen on port %s: %s. Is the server already running?", cfg.port, e)
        return 2
    with db.write() as conn:
        n = domain.reroute_active(conn, None)
    if n:
        log.info("Routes of %d pieces updated to the active stations", n)
    try:
        scanners.start_tcp(db, cfg.host, int(cfg.scanner_tcp_port))
    except OSError as e:
        log.warning("Scanner TCP port %s not available: %s", cfg.scanner_tcp_port, e)
    stop = threading.Event()
    threading.Thread(target=background_jobs, args=(db, cfg, stop), daemon=True, name="jobs").start()

    print("")
    print("=" * 60)
    print("  Faraz Jam platform %s %s" % (VERSION, "(DEMO)" if args.demo else ""))
    print("  On this PC:     http://localhost:%s" % cfg.port)
    for ip in lan_addresses():
        print("  Phones (WiFi):  http://%s:%s" % (ip, cfg.port))
    print("  Stop: close this window or press Ctrl+C")
    print("=" * 60)
    print("")
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        httpd.server_close()
        log.info("Server stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
