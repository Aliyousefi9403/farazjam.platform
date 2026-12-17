"""Faraz Jam automatic label printing - office side.

Runs on the PC that runs the platform. Takes the platform's print queue (table print_jobs)
in order and turns each label into a 60 x 40 mm 1-bit bitmap (.fjb) in a shared folder.
The Sony laptop (Sony.ps1) prints every .fjb it finds on the TE200 label printer, in name order.

What gets queued is decided by the platform (Settings -> label printing):
- "on order entry": a new order, extra lines and remakes print right away;
- "per cutting batch": labels print when the batch is sent to cutting, sheet by sheet,
  each sheet starting with a header label ("sheet 2 of 5 - 10 pieces").

    python printing\\print_office.py test            one test label
    python printing\\print_office.py watch           leave running (Office-watch.bat)
    python printing\\print_office.py order 1042      reprint every label of one order
    python printing\\print_office.py batch 7         reprint every label of a cutting batch

The platform itself is not changed. Labels are drawn by headless Microsoft Edge (Tahoma,
Persian shaping) using the platform's own QR payloads, so every label scans in the app.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from app import domain  # noqa: E402
from app.config import load_config  # noqa: E402

DPMM = 8                       # TE200 = 203 dpi = 8 dots per mm
LABEL_BYTES = 60 * DPMM * 40 * DPMM // 8
SETTINGS = os.path.join(HERE, "print-settings.json")
DEFAULT_FOLDER = r"\\192.168.1.150\Salon\FJ-Print"


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def settings() -> dict:
    s = {"folder": DEFAULT_FOLDER, "browser": ""}
    if os.path.exists(SETTINGS):
        with open(SETTINGS, "r", encoding="utf-8-sig") as fh:
            s.update(json.load(fh))
    if os.environ.get("FJ_PRINT_FOLDER"):
        s["folder"] = os.environ["FJ_PRINT_FOLDER"]
    return s


def find_browser(s: dict) -> str:
    cands = [s.get("browser") or "", os.environ.get("FJ_BROWSER", "")]
    for k in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        base = os.environ.get(k)
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    cands += [shutil.which("msedge") or "", shutil.which("chromium") or "", shutil.which("google-chrome") or ""]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("Microsoft Edge was not found. Put its full path in printing\\print-settings.json as \"browser\".")


def render(items: list, browser: str) -> list:
    """Draw labels in headless Edge; returns one bytes object (19200 bytes) per item."""
    qr = open(os.path.join(ROOT, "web", "vendor", "qrcode.js"), encoding="utf-8").read()
    js = open(os.path.join(HERE, "label.js"), encoding="utf-8").read()
    data = json.dumps(items, ensure_ascii=False).replace("<", "\\u003c")
    html = ("<!doctype html><meta charset=utf-8><body><script>" + qr + "</script><script>const ITEMS=" + data
            + ",D=" + str(DPMM) + ";</script><script>" + js + "</script></body>")
    tmp = tempfile.mkdtemp(prefix="fjlabel")
    try:
        page = os.path.join(tmp, "label.html")
        with open(page, "w", encoding="utf-8") as fh:
            fh.write(html)
        url = "file:///" + page.replace("\\", "/").lstrip("/")
        args = [browser, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--disable-background-networking",
                "--user-data-dir=" + os.path.join(tmp, "profile"), "--dump-dom", url]
        res = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=90)
        m = re.search(rb"FJOUT(\[.*?\])FJEND", res.stdout, re.S)
        if not m:
            raise RuntimeError("label drawing failed (browser output empty)")
        bits = [base64.b64decode(b) for b in json.loads(m.group(1).decode("utf-8"))]
        if len(bits) != len(items) or any(len(b) != LABEL_BYTES for b in bits):
            raise RuntimeError("label drawing returned a wrong size")
        return bits
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def publish(folder: str, piece_id: int, data: bytes, seq: list) -> str:
    """Atomic write: tmp file then rename, so the Sony never reads half a file."""
    seq[0] += 1
    name = "%s-%03d-%09d.fjb" % (time.strftime("%Y%m%d%H%M%S"), seq[0] % 1000, piece_id)
    tmp = os.path.join(folder, name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, os.path.join(folder, name))
    return name


def open_db(cfg):
    path = os.path.join(cfg.path("data_dir"), "farazjam.db")
    if not os.path.exists(path):
        raise SystemExit("Platform database not found: " + path)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def send(conn, cfg, items, folder, browser, seq) -> int:
    if not items:
        return 0
    done = 0
    for i in range(0, len(items), 40):
        chunk = items[i:i + 40]
        bits = render(chunk, browser)
        for it, b in zip(chunk, bits):
            publish(folder, it["id"], b, seq)
            say("queued", it["code"], it.get("customer_name") or ("ورق %s" % it.get("sheet_no", "") if it.get("kind") == "sheet" else ""))
        if any(it.get("kind") == "piece" for it in chunk):
            try:
                domain.mark_labels_printed(conn, [it["id"] for it in chunk if it.get("kind") == "piece"])
            except sqlite3.Error:
                pass  # only a counter; never stop printing for it
        done += len(chunk)
    return done


def test_item(cfg) -> dict:
    return {"kind": "piece", "id": 0, "code": "TEST-01", "payload": "FJTEST-01", "order_no": 1001,
            "customer_name": "مشتری آزمایشی", "width_mm": 1255, "height_mm": 800, "thickness": 6,
            "glass_type": "شفاف", "tempered": 1, "pane": None, "spacer_mm": None, "holes": 2, "edging": 1,
            "unit_no": 1, "total_units": 3, "priority": 1, "remake": False}


def _bump(conn):
    try:
        conn.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'data_version'")
    except sqlite3.Error:
        pass


def watch(conn, cfg, folder, browser):
    say("Printing the platform's label queue in order. Leave this window open. Stop with Ctrl+C.")
    seq = [0]
    while True:
        job = None
        try:
            job = conn.execute("SELECT * FROM print_jobs WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
            if job is None:
                time.sleep(2)
                continue
            items = domain.print_job_items(conn, cfg, job)
            say("job %d: %s (%d labels)" % (job["id"], job["title"], len(items)))
            send(conn, cfg, items, folder, browser, seq)
            conn.execute("UPDATE print_jobs SET status = 'done', error = NULL, done_at = ? WHERE id = ? AND status = 'queued'",
                         (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), job["id"]))
            _bump(conn)
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # network share down, Edge busy...: wait and try again, never quit
            say("problem:", exc, "- trying again in 15 s")
            try:
                if job is not None:
                    conn.execute("UPDATE print_jobs SET error = ? WHERE id = ?", (str(exc)[:300], job["id"]))
                    _bump(conn)
            except Exception:
                pass
            time.sleep(15)


def main(argv):
    if not argv or argv[0] not in ("test", "watch", "order", "batch"):
        print(__doc__)
        return 2
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    cfg = load_config(ROOT)
    s = settings()
    folder = s["folder"]
    browser = find_browser(s)
    os.makedirs(folder, exist_ok=True)
    say("Label folder:", folder)
    cmd = argv[0]
    if cmd == "test":
        publish(folder, 0, render([test_item(cfg)], browser)[0], [0])
        say("Test label queued. The Sony laptop should print it within a few seconds.")
        return 0
    conn = open_db(cfg)
    if cmd == "watch":
        watch(conn, cfg, folder, browser)
        return 0
    key = argv[1] if len(argv) > 1 else input("Number: ").strip()
    if cmd == "order":
        row = conn.execute("SELECT id FROM orders WHERE order_no = ?", (key,)).fetchone()
        if not row:
            raise SystemExit("Order not found: " + key)
        items = domain.labels(conn, cfg, order_id=row["id"])
    else:
        items = domain.labels(conn, cfg, batch_id=int(key))
    say("labels:", send(conn, cfg, items, folder, browser, [0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
