"""Tests: python -m unittest discover -s tests -v"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import admin, optyway, auth, cameras, domain, finance, insights, packing, scanners  # noqa: E402
from app.config import load_config  # noqa: E402
from app.db import Database, utcnow  # noqa: E402
from app.server import App, make_server  # noqa: E402


def make_env(all_stages=True):
    tmp = tempfile.mkdtemp(prefix="fj-test-")
    cfg = load_config(ROOT, None, {"data_dir": tmp, "backup_dir": os.path.join(tmp, "b"),
                                    "log_dir": os.path.join(tmp, "l")})
    db = Database(os.path.join(tmp, "t.db"))
    db.init()
    with db.write() as conn:
        domain.seed_reference_data(conn)
        if all_stages:  # the generic flow tests exercise every stage
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('stages', ?)", (json.dumps(domain.STAGE_CODES),))
        for username, role in (("admin", "admin"), ("office", "office"), ("floor", "floor")):
            conn.execute("INSERT INTO users(username, full_name, role, pin_hash, active, created_at) "
                         "VALUES (?, ?, ?, ?, 1, ?)", (username, username, role, auth.hash_pin("1234"), utcnow()))
    return tmp, cfg, db


ORDER = {
    "customer": {"name": "آقای آزادفر", "phone": "۰۹۱۲۱۲۳۴۵۶۷"},
    "due_date": "2030-01-01",
    "lines": [
        {"kind": "single", "qty": 2, "width_mm": "3100", "height_mm": "2180", "a_thickness": 10,
         "a_type": "سوپرکلیر", "a_tempered": True, "edging": True, "holes": 0},
        {"kind": "double", "qty": 1, "width_mm": 2150, "height_mm": 2310, "a_thickness": 6, "a_type": "سوپرکلیر",
         "a_tempered": True, "b_thickness": 6, "b_type": "سوپرکلیر", "b_tempered": True, "spacer_mm": 12,
         "edging": True, "holes": 0},
    ],
}


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()
        with self.db.write() as conn:
            self.oid = domain.create_order(conn, 1, ORDER, self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pieces(self):
        with self.db.read() as conn:
            return conn.execute("SELECT * FROM pieces ORDER BY id").fetchall()

    def test_order_creates_pieces_with_routes(self):
        ps = self.pieces()
        self.assertEqual([p["code"] for p in ps], ["1001-01", "1001-02", "1001-03A", "1001-03B"])
        self.assertEqual(ps[0]["route"], "cutting,edging,washing,tempering,qc")
        self.assertEqual(ps[2]["route"], "cutting,edging,washing,tempering,qc,assembly")
        with self.db.read() as conn:
            c = conn.execute("SELECT phone FROM customers").fetchone()
        self.assertEqual(c["phone"], "09121234567")

    def test_validation_messages(self):
        bad = dict(ORDER, lines=[dict(ORDER["lines"][0], width_mm="abc")])
        with self.db.write() as conn:
            with self.assertRaises(domain.DomainError) as ctx:
                domain.create_order(conn, 1, bad, self.cfg)
        self.assertIn("ردیف 1", ctx.exception.message)

    def test_scan_auto_completes_and_is_idempotent(self):
        with self.db.write() as conn:
            r = domain.scan(conn, 3, "1-1", "washing")
        self.assertEqual(r["result"], "done")
        self.assertEqual([a["stage"] for a in r["auto"]], ["cutting", "edging"])
        self.assertEqual(r["piece"]["current_stage"], "tempering")
        with self.db.write() as conn:
            r2 = domain.scan(conn, 3, "1001-01", "edging")
        self.assertEqual(r2["result"], "already")

    def test_persian_keyboard_code(self):
        with self.db.write() as conn:
            r = domain.scan(conn, 3, "۱۰۰۱-۰۳ش", "cutting")
        self.assertEqual(r["piece"]["code"], "1001-03A")

    def test_assembly_needs_both_panes(self):
        with self.db.write() as conn:
            domain.scan(conn, 3, "1001-03A", "qc")
            with self.assertRaises(domain.DomainError):
                domain.scan(conn, 3, "1001-03A", "assembly")
        with self.db.write() as conn:
            domain.scan(conn, 3, "1001-03B", "qc")
            r = domain.scan(conn, 3, "1001-03A", "assembly")
        self.assertEqual(r["result"], "ready")
        self.assertEqual(r["piece"]["partner"]["status"], "ready")

    def test_undo_reverts_group(self):
        with self.db.write() as conn:
            domain.scan(conn, 3, "1-1", "washing")
        with self.db.read() as conn:
            user = conn.execute("SELECT * FROM users WHERE id = 3").fetchone()
        with self.db.write() as conn:
            r = domain.undo_last(conn, user, domain.get_piece_row(conn, 1))
        self.assertEqual(r["piece"]["current_stage"], "cutting")

    def test_broken_creates_remake(self):
        with self.db.write() as conn:
            r = domain.mark_broken(conn, 3, domain.get_piece_row(conn, 1), "edging", "ترک")
        self.assertEqual(r["remake"]["code"], "1001-01R1")
        self.assertEqual(r["remake"]["current_stage"], "cutting")
        with self.db.read() as conn:
            o = domain.order_detail(conn, self.cfg, self.oid)
        self.assertEqual(o["pieces"], 4)
        self.assertEqual(o["broken"], 1)

    def test_cutting_batch_flow(self):
        with self.db.read() as conn:
            q = domain.cutting_queue(conn)
        self.assertEqual(len(q), 2)  # 10mm and 6mm groups
        g10 = [g for g in q if g["thickness"] == 10][0]
        with self.db.write() as conn:
            bid = domain.create_batch(conn, 2, [p["id"] for p in g10["pieces"]], self.cfg)
        with self.db.read() as conn:
            b = domain.batch_detail(conn, self.cfg, bid)
        self.assertEqual(b["estimate"]["count"], 2)  # 3100x2180 fits one per sheet
        self.assertEqual(b["sizes"][0]["qty"], 2)
        with self.db.write() as conn:
            r = domain.mark_batch_cut(conn, 3, bid, [g10["pieces"][1]["id"]])
        self.assertEqual(r, {"done": 1, "broken": 1})
        with self.db.read() as conn:
            q = domain.cutting_queue(conn)
        self.assertIn("1001-02R1", [p["code"] for g in q for p in g["pieces"]])

    def test_furnace_missing_pieces_become_broken(self):
        with self.db.write() as conn:
            lid = domain.open_load(conn, 3)
            domain.load_add(conn, 3, lid, "1-1")
            domain.load_add(conn, 3, lid, "1-2")
            domain.fire_load(conn, 3, lid)
            domain.load_unload(conn, 3, lid, "1-1")
            pending = domain.close_load(conn, 3, lid)
        self.assertFalse(pending["closed"])
        self.assertEqual([p["code"] for p in pending["missing"]], ["1001-02"])
        with self.db.write() as conn:
            done = domain.close_load(conn, 3, lid, confirm=True)
        self.assertEqual(done["broken"], 1)
        with self.db.read() as conn:
            p1 = domain.piece_view(conn, 1)
            p2 = domain.piece_view(conn, 2)
        self.assertEqual(p1["current_stage"], "qc")
        self.assertEqual(p2["status"], "broken")
        self.assertEqual(p2["replaced_by"]["code"], "1001-02R1")

    def test_dispatch_and_loading_plan(self):
        with self.db.write() as conn:
            for code in ("1001-01", "1001-02", "1001-03A", "1001-03B"):
                domain.scan(conn, 3, code, "qc")
            domain.scan(conn, 3, "1001-03A", "assembly")
        with self.db.read() as conn:
            ready = domain.ready_for_dispatch(conn, self.cfg)
        self.assertTrue(ready[0]["complete"])
        with self.db.write() as conn:
            did = domain.create_delivery(conn, 2, {"order_ids": [self.oid], "capacity_kg": 100})
        with self.db.read() as conn:
            d = domain.delivery_detail(conn, self.cfg, did)
        self.assertEqual(d["units"], 3)
        self.assertTrue(d["over_capacity"])
        self.assertEqual(d["plan"][0]["width_mm"], 3100)
        with self.db.write() as conn:
            domain.dispatch_delivery(conn, 3, did)
        with self.db.read() as conn:
            o = domain.order_detail(conn, self.cfg, self.oid)
        self.assertEqual(o["state"], "dispatched")

    def test_cancel_order(self):
        with self.db.write() as conn:
            domain.cancel_order(conn, 2, self.oid)
            with self.assertRaises(domain.DomainError):
                domain.scan(conn, 3, "1-1", "cutting")

    def test_dashboard_runs(self):
        with self.db.write() as conn:
            domain.scan(conn, 3, "1-1", "cutting")
        with self.db.read() as conn:
            d = domain.dashboard(conn, self.cfg)
        self.assertEqual(d["today"]["done"]["cutting"]["count"], 1)
        self.assertEqual(d["orders"]["open"], 1)


class CustomerImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_import_csv(self):
        text = "\ufeffکد,نام طرف حساب,تلفن همراه,آدرس\n101,آقای کریمی,09120000000,تهران\n102,شرکت نوین,,\n,,,\n"
        with self.db.write() as conn:
            r = admin.import_customers(conn, 1, text)
            again = admin.import_customers(conn, 1, text.replace(",,,\n", "") + "103;x\n")
        self.assertEqual(r["added"], 2)
        self.assertEqual(again["added"], 0)
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM customers WHERE name = 'آقای کریمی'").fetchone()
        self.assertEqual(row["phone"], "09120000000")
        self.assertIn("101", row["notes"])


class OptyWayTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()
        with self.db.write() as conn:
            small = {"customer": {"name": "مشتری"}, "lines": [
                {"kind": "single", "qty": 3, "width_mm": 800, "height_mm": 505, "a_thickness": 10, "a_type": "سوپرکلیر"}]}
            domain.create_order(conn, 1, small, self.cfg)
            ids = [r["id"] for r in conn.execute("SELECT id FROM pieces")]
            self.bid = domain.create_batch(conn, 2, ids, self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def batch(self):
        with self.db.read() as conn:
            return domain.batch_detail(conn, self.cfg, self.bid), optyway.load_settings(conn)

    def test_key_codes_and_file(self):
        b, s = self.batch()
        codes = optyway.key_codes(b, s)
        self.assertEqual(len(codes), 3)
        self.assertTrue(codes[0]["payload"].startswith("800\t505\t1\t"))
        self.assertTrue(codes[0]["payload"].endswith("\r"))
        with self.db.write() as conn:
            s = optyway.save_settings(conn, {"mode": "sizes", "units": "cm", "decimal_sep": ",", "rows_per_qr": "5",
                                             "file_dir": self.tmp, "file_header": "THK {thickness}"})
        b, s = self.batch()
        codes = optyway.key_codes(b, s)
        self.assertEqual(len(codes), 1)
        self.assertEqual(codes[0]["payload"], "80\t50,5\t3\t\r")
        data = optyway.file_bytes(b, s).decode("cp1252")
        self.assertEqual(data.splitlines()[0], "THK 10")
        self.assertIn("80;50,5;3;", data)
        path = optyway.write_file(b, s)
        self.assertTrue(os.path.exists(path))

    def test_bad_template_rejected(self):
        with self.db.write() as conn:
            with self.assertRaises(optyway.SettingsError):
                optyway.save_settings(conn, {"key_row": "{width}{TAB}"})


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()
        with self.db.write() as conn:
            self.oid = domain.create_order(conn, 1, ORDER, self.cfg)
            small = {"customer": {"name": "مشتری دوم"}, "lines": [
                {"kind": "single", "qty": 3, "width_mm": 800, "height_mm": 500, "a_thickness": 10, "a_type": "سوپرکلیر"}]}
            domain.create_order(conn, 1, small, self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fill_suggestions_use_free_sheet_space(self):
        with self.db.write() as conn:
            big = [r["id"] for r in conn.execute("SELECT id FROM pieces WHERE width_mm = 3100")]
            bid = domain.create_batch(conn, 2, big, self.cfg)
        with self.db.read() as conn:
            fill = insights.fill_suggestions(conn, self.cfg, bid)
        self.assertEqual(len(fill["pieces"]), 0)  # 3100x2180 leaves no usable space on a 3210x2250 sheet
        with self.db.write() as conn:
            conn.execute("UPDATE cut_batches SET status = 'cancelled' WHERE id = ?", (bid,))
            conn.execute("UPDATE pieces SET cut_batch_id = NULL")
            one = conn.execute("SELECT id FROM pieces WHERE width_mm = 800 LIMIT 1").fetchone()["id"]
            bid = domain.create_batch(conn, 2, [one], self.cfg)
        with self.db.read() as conn:
            fill = insights.fill_suggestions(conn, self.cfg, bid)
        self.assertEqual(len(fill["pieces"]), 2)  # the other two small pieces fit on the same sheet
        self.assertGreater(fill["yield_after"], fill["yield_before"])
        with self.db.write() as conn:
            domain.batch_add_pieces(conn, 2, bid, [p["id"] for p in fill["pieces"]], self.cfg)
        with self.db.read() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pieces WHERE cut_batch_id = ?", (bid,)).fetchone()[0], 3)

    def test_forecast_and_rules(self):
        with self.db.write() as conn:
            conn.execute("UPDATE orders SET due_date = '2000-01-01' WHERE id = ?", (self.oid,))
            made = insights.run_rules(conn, self.cfg)
            again = insights.run_rules(conn, self.cfg)
        self.assertGreaterEqual(made, 1)
        self.assertEqual(again, 0)  # no duplicates
        with self.db.read() as conn:
            ov = insights.overview(conn, self.cfg)
        self.assertEqual(ov["forecast"][0]["order_id"], self.oid)
        self.assertTrue(ov["forecast"][0]["at_risk"])
        self.assertIn("گزارش امروز", ov["brief"])

    def test_leftovers_reported(self):
        est = packing.estimate_sheets([{"id": 1, "code": "a", "w": 1000, "h": 1000}], 3210, 2250)
        self.assertTrue(est["sheets"][0]["leftovers"])


class PackingTests(unittest.TestCase):
    def test_small_pieces_share_a_sheet(self):
        ps = [{"id": i, "code": str(i), "w": 1000, "h": 500} for i in range(10)]
        est = packing.estimate_sheets(ps, 3210, 2250)
        self.assertEqual(est["count"], 1)
        self.assertGreater(est["yield_pct"], 60)

    def test_oversize(self):
        est = packing.estimate_sheets([{"id": 1, "code": "x", "w": 4000, "h": 3000}], 3210, 2250)
        self.assertEqual(len(est["oversize"]), 1)


JPEG = b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"


class FakeNvr(threading.Thread):
    """A Hikvision-like NVR with basic auth: only the main stream (x01) has snapshots."""

    def __init__(self):
        super().__init__(daemon=True)
        import base64
        from http.server import BaseHTTPRequestHandler, HTTPServer
        want = "Basic " + base64.b64encode(b"viewer:pw").decode()
        hits = self.hits = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hits.append(self.path)
                if self.headers.get("Authorization") != want:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="nvr"')
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path.endswith("01/picture"):
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(JPEG)))
                    self.end_headers()
                    self.wfile.write(JPEG)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]

    def run(self):
        self.httpd.serve_forever()


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_settings_validation_and_password_hidden(self):
        with self.db.write() as conn:
            for bad in ("8.8.8.8", "127.0.0.1", "nvr.example.com"):
                with self.assertRaises(cameras.CameraError):
                    cameras.save_settings(conn, {"host": bad})
            s = cameras.save_settings(conn, {"host": "192.168.1.64", "user": "viewer", "password": "pw", "channels": 4,
                                             "names": {"1": "میز برش", "9": "x"}, "hidden": [4, 99]})
            self.assertEqual(s["names"], {"1": "میز برش"})
            self.assertEqual(s["hidden"], [4])
            s = cameras.save_settings(conn, {"user": "viewer2"})  # empty password keeps the old one
            self.assertEqual(s["password"], "pw")
        pub = cameras.public_settings(s)
        self.assertNotIn("password", pub)
        self.assertTrue(pub["has_password"])
        self.assertEqual([c["ch"] for c in cameras.channel_list(s)], [1, 2, 3])

    def test_snapshot_fallback_auth_and_cache(self):
        nvr = FakeNvr()
        nvr.start()
        try:
            s = dict(cameras.DEFAULTS, host="127.0.0.1", port=nvr.port, user="viewer", password="pw", channels=4)
            cameras._cache.clear()
            self.assertEqual(cameras.snapshot(s, 2), JPEG)
            self.assertIn("/ISAPI/Streaming/channels/202/picture", nvr.hits)
            n = len(nvr.hits)
            self.assertEqual(cameras.snapshot(s, 2), JPEG)  # cached
            self.assertEqual(len(nvr.hits), n)
            cameras._cache.clear()
            with self.assertRaises(cameras.CameraError) as e:
                cameras.snapshot(dict(s, password="wrong"), 3)
            self.assertIn("رمز", e.exception.message)
            with self.assertRaises(cameras.CameraError):
                cameras.snapshot(s, 9)
        finally:
            nvr.httpd.shutdown()
            cameras._cache.clear()

    def test_observations(self):
        with self.db.write() as conn:
            n = cameras.add_observations(conn, "vision", [{"ch": 1, "people": 3, "vehicles": 0, "busy": 80},
                                                           {"ch": "x"}, {"ch": 2, "people": -5}])
            self.assertEqual(n, 2)
        with self.db.read() as conn:
            obs = cameras.latest_observations(conn)
            self.assertEqual(obs["1"]["people"], 3)
            self.assertEqual(obs["2"]["people"], 0)
            self.assertEqual(cameras.hourly(conn, 1)[0]["people_max"], 3)



LAMI = {"customer": {"name": "لمینت‌کار"}, "lines": [
    {"kind": "laminated", "qty": 1, "width_mm": 1000, "height_mm": 800, "a_thickness": 5, "a_type": "سوپرکلیر",
     "a_tempered": True, "b_thickness": 5, "b_type": "سوپرکلیر", "b_tempered": True},
    {"kind": "single", "qty": 3, "width_mm": 1200, "height_mm": 600, "a_thickness": 10, "a_type": "سوپرکلیر",
     "a_tempered": True, "edging": True, "holes": 2}]}


class FactoryStationTests(unittest.TestCase):
    """Faraz Jam's real setup: only cutting, furnace, laminate and double glazing are tracked."""

    def setUp(self):
        self.tmp, self.cfg, self.db = make_env(all_stages=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_routes_and_laminate_pair(self):
        with self.db.write() as conn:
            self.assertEqual(domain.enabled_stages(conn), ["cutting", "tempering", "laminating", "assembly"])
            oid = domain.create_order(conn, 1, LAMI, self.cfg)
            rows = {r["code"]: r["route"] for r in conn.execute("SELECT code, route FROM pieces WHERE order_id = ?", (oid,))}
            self.assertEqual(rows["1001-01A"], "cutting,tempering,laminating")
            self.assertEqual(rows["1001-02"], "cutting,tempering")
            a = domain.scan(conn, 1, "1001-01A", "tempering")
            self.assertEqual(a["next_stage"], "laminating")
            with self.assertRaises(domain.DomainError):
                domain.scan(conn, 1, "1001-01A", "laminating")   # pane B is not there yet
            domain.scan(conn, 1, "1001-01B", "tempering")
            r = domain.scan(conn, 1, "1001-01A", "laminating")
            self.assertEqual(r["result"], "ready")
            self.assertEqual(conn.execute("SELECT status FROM pieces WHERE code = '1001-01B'").fetchone()[0], "ready")

    def test_switching_stages_reroutes_active_pieces(self):
        with self.db.write() as conn:
            domain.set_enabled_stages(conn, 1, domain.STAGE_CODES)
            oid = domain.create_order(conn, 1, ORDER, self.cfg)
            domain.scan(conn, 1, "1001-01", "cutting")   # now waiting at edging
            res = domain.set_enabled_stages(conn, 1, ["tempering", "assembly"])
            self.assertEqual(res["stages"], ["cutting", "tempering", "assembly"])
            p = conn.execute("SELECT route, current_stage FROM pieces WHERE code = '1001-01'").fetchone()
            self.assertEqual((p["route"], p["current_stage"]), ("cutting,tempering", "tempering"))

    def test_label_queue_order_and_batch_modes(self):
        with self.db.write() as conn:
            oid = domain.create_order(conn, 1, LAMI, self.cfg)
            jobs = conn.execute("SELECT * FROM print_jobs").fetchall()
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["count"], 5)
            items = domain.print_job_items(conn, self.cfg, jobs[0])
            self.assertEqual([i["code"] for i in items], ["1001-01A", "1001-01B", "1001-02", "1001-03", "1001-04"])
            domain.save_label_settings(conn, 1, {"trigger": "batch"})
            domain.create_order(conn, 1, LAMI, self.cfg)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM print_jobs").fetchone()[0], 1)   # nothing at entry
            ids = [r[0] for r in conn.execute("SELECT id FROM pieces WHERE thickness = 10")]
            bid = domain.create_batch(conn, 1, ids, self.cfg)
            res = domain.queue_batch_labels(conn, self.cfg, 1, bid)
            job = conn.execute("SELECT * FROM print_jobs WHERE id = ?", (res["job_id"],)).fetchone()
            items = domain.print_job_items(conn, self.cfg, job)
            self.assertEqual(items[0]["kind"], "sheet")
            self.assertEqual(items[0]["count"], len(items) - 1)   # 6 pieces fit on one sheet
            self.assertTrue(all(i["sheet_no"] == 1 for i in items[1:]))
            res = domain.queue_batch_labels(conn, self.cfg, 1, bid, sheet_no=1)
            self.assertEqual(res["count"], 7)
            with self.assertRaises(domain.DomainError):
                domain.queue_batch_labels(conn, self.cfg, 1, bid, sheet_no=3)

    def test_wifi_scanner(self):
        with self.db.write() as conn:
            domain.create_order(conn, 1, LAMI, self.cfg)
            sc = scanners.create_scanner(conn, 1, {"name": "کوره ۱", "station": "tempering", "ip": "192.168.1.90"})
        status, out = scanners.device_scan(self.db, "1001-02", key=sc["key"])
        self.assertEqual(status, 200, out)
        self.assertEqual(out["result"], "ready")
        self.assertEqual(scanners.device_scan(self.db, "1001-02", key=sc["key"])[0], 200)   # second scan: harmless
        self.assertEqual(scanners.device_scan(self.db, "nope", key=sc["key"])[0], 404)
        self.assertEqual(scanners.device_scan(self.db, "1001-03", key="wrong")[0], 401)
        self.assertEqual(scanners.device_scan(self.db, "1001-03", ip="192.168.1.90")[0], 200)
        with self.db.read() as conn:
            self.assertEqual(scanners.list_scanners(conn)[0]["scans"], 4)

    def test_estimate_new_order(self):
        with self.db.write() as conn:
            domain.create_order(conn, 1, LAMI, self.cfg)
        with self.db.read() as conn:
            e = insights.estimate_new_order(conn, self.cfg, LAMI["lines"])
        self.assertTrue(e["ok"])
        self.assertEqual([s["stage"] for s in e["stages"]], ["cutting", "tempering", "laminating"])
        self.assertGreater(e["stages"][0]["backlog_m2"], 0)
        self.assertRegex(e["ready_date"], r"^\d{4}-\d\d-\d\d$")


class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.cfg, self.db = make_env()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_jalali(self):
        self.assertEqual(finance.g2j(2026, 12, 17), (1405, 9, 26))
        self.assertEqual(finance.g2j(2025, 3, 21), (1404, 1, 1))

    def test_import_and_summary(self):
        from datetime import date, timedelta
        today = date.today()
        inv = ['"number","date","code","name","net","state"']
        for i in range(40):
            d = today - timedelta(days=i * 9)
            inv.append('"%d","%s","%s","%s","%d","1"' % (i + 1, d.isoformat(), "C%d" % (i % 4), "مشتری %d" % (i % 4), 10000000 * (i % 5 + 1)))
        with self.db.write() as conn:
            r = finance.import_text(conn, "sepidar-invoices-Sepidar01.csv", "\ufeff" + "\n".join(inv))
            self.assertEqual(r["rows"], 40)
            finance.import_text(conn, "sepidar-parties-Sepidar01.csv", '"code","name","remaining"\n"C1","مشتری 1","5000000"\n')
            finance.import_text(conn, "sepidar-items-Sepidar01.csv", '"number","date","item","qty","net"\n"1","%s","شیشه ۱۰ میل","12.5","10000000"\n' % today.isoformat())
            with self.assertRaises(finance.FinanceError):
                finance.import_text(conn, "other.csv", "x")
        with self.db.read() as conn:
            s = finance.summary(conn, self.cfg)
        self.assertFalse(s["empty"])
        self.assertGreater(s["kpi"]["sales_365"], 0)
        self.assertEqual(s["kpi"]["receivables"], 5000000)
        self.assertEqual(len(s["top_customers"]), 4)
        self.assertEqual(s["top_items"][0]["item"], "شیشه ۱۰ میل")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.cfg, cls.db = make_env()
        app = App(cls.cfg, cls.db, os.path.join(ROOT, "web"))
        cls.httpd = make_server(app, "127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, method, path, body=None, cookie=None, csrf=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if csrf:
            headers["X-FJ-Client"] = "1"
        if cookie:
            headers["Cookie"] = cookie
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        ctype = r.getheader("Content-Type") or ""
        return r.status, (json.loads(data) if "json" in ctype else data), r.getheader("Set-Cookie")

    def login(self, user="office"):
        s, body, cookie = self.call("POST", "/api/login", {"username": user, "pin": "۱۲۳۴"})
        self.assertEqual(s, 200, body)
        return cookie.split(";")[0]

    def test_auth_required_and_csrf(self):
        self.assertEqual(self.call("GET", "/api/dashboard")[0], 401)
        self.assertEqual(self.call("POST", "/api/login", {"username": "x", "pin": "1"}, csrf=False)[0], 403)
        self.assertEqual(self.call("POST", "/api/login", {"username": "office", "pin": "9999"})[0], 401)
        self.assertEqual(self.call("GET", "/api/health")[0], 200)

    def test_full_flow_over_http(self):
        office = self.login("office")
        s, order, _ = self.call("POST", "/api/orders", ORDER, office)
        self.assertEqual(s, 200, order)
        floor = self.login("floor")
        self.assertEqual(self.call("POST", "/api/orders", ORDER, floor)[0], 403)
        code = order["lines"][0]["pieces"][0]["code"]
        s, r, _ = self.call("POST", "/api/scan", {"code": code, "stage": "cutting"}, floor)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["station"]["done_today"], 1)
        s, r, _ = self.call("POST", "/api/scan", {"code": "nope", "stage": "cutting"}, floor)
        self.assertEqual(s, 404)
        s, r, _ = self.call("GET", "/api/pieces/" + code, None, floor)
        self.assertEqual(r["steps"][0]["state"], "done")
        for path in ("/api/dashboard", "/api/meta", "/api/orders", "/api/cutting/queue", "/api/furnace/loads",
                     "/api/dispatch/ready", "/api/offcuts", "/api/search?q=1001", "/api/activity",
                     "/api/labels?order=%d" % order["id"]):
            s, body, _ = self.call("GET", path, None, office)
            self.assertEqual(s, 200, (path, body))
        self.assertEqual(self.call("GET", "/api/users", None, office)[0], 403)

    def test_agent_token_and_station_lock(self):
        with self.db.write() as conn:
            token = admin.create_token(conn, 1, {"name": "production", "scope": "suggest"})
            conn.execute("UPDATE users SET station = 'edging' WHERE username = 'floor'")
        auth_h = {"Authorization": "Bearer " + token}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/agent/snapshot", headers=auth_h)
        r = c.getresponse(); body = json.loads(r.read())
        self.assertEqual(r.status, 200)
        self.assertIn("open_orders", body)
        c.request("POST", "/api/suggestions", json.dumps({"title": "تست", "body": "x", "dedupe_key": "t1"}), auth_h)
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 200)
        c.request("POST", "/api/orders", json.dumps(ORDER), auth_h)
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 403)
        c.request("GET", "/api/users", headers=auth_h)
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 403)
        c.close()
        office = self.login("office")
        s, order, _ = self.call("POST", "/api/orders", ORDER, office)
        floor = self.login("floor")
        code = order["lines"][0]["pieces"][0]["code"]
        self.assertEqual(self.call("POST", "/api/scan", {"code": code, "stage": "washing"}, floor)[0], 403)
        self.assertEqual(self.call("POST", "/api/scan", {"code": code, "stage": "edging"}, floor)[0], 200)
        with self.db.write() as conn:
            conn.execute("UPDATE users SET station = NULL")

    def test_cameras_api(self):
        office = self.login("office")
        self.assertEqual(self.call("GET", "/api/cameras", None, office)[0], 403)
        adm = self.login("admin")
        s, body, _ = self.call("GET", "/api/cameras", None, adm)
        self.assertEqual(s, 200, body)
        self.assertEqual(self.call("GET", "/api/cameras/1/snapshot.jpg", None, adm)[0], 409)
        s, body, _ = self.call("POST", "/api/cameras/settings", {"host": "192.168.1.64", "password": "secret"}, adm)
        self.assertEqual(s, 200, body)
        self.assertNotIn("secret", json.dumps(body))
        self.assertEqual(self.call("POST", "/api/cameras/settings", {"host": "1.1.1.1"}, adm)[0], 400)
        with self.db.write() as conn:
            token = admin.create_token(conn, 1, {"name": "vision", "scope": "suggest"})
        auth_h = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/cameras", headers=auth_h)
        r = c.getresponse(); body = json.loads(r.read())
        self.assertEqual(r.status, 200)
        self.assertNotIn("secret", json.dumps(body))
        c.request("POST", "/api/cameras/observations", json.dumps({"items": [{"ch": 1, "people": 2}]}), auth_h)
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 200)
        c.request("POST", "/api/cameras/settings", json.dumps({"host": "192.168.1.65"}), auth_h)
        r = c.getresponse(); r.read()
        self.assertEqual(r.status, 403)
        c.close()
        s, body, _ = self.call("GET", "/api/cameras", None, adm)
        self.assertEqual(body["observations"]["1"]["people"], 2)

    def test_device_scan_and_roles(self):
        with self.db.write() as conn:
            sc = scanners.create_scanner(conn, 1, {"name": "کوره", "station": "tempering"})
        office = self.login("office")
        s, order, _ = self.call("POST", "/api/orders", ORDER, office)
        code = order["lines"][0]["pieces"][0]["code"]
        # A Wi-Fi scanner: plain GET, no cookie, no CSRF header.
        s, body, _ = self.call("GET", "/api/device/scan?key=%s&code=%s" % (sc["key"], code), csrf=False)
        self.assertEqual(s, 200, body)
        s, body, _ = self.call("POST", "/api/device/scan", {"key": sc["key"], "code": "zzz"}, csrf=False)
        self.assertEqual(s, 404, body)
        # The office (accounting) can enter orders and see estimates, not insights or sales.
        s, est, _ = self.call("POST", "/api/orders/estimate", {"lines": ORDER["lines"]}, office)
        self.assertEqual(s, 200, est)
        self.assertTrue(est["ok"])
        for path in ("/api/insights", "/api/finance", "/api/cameras", "/api/scanners"):
            self.assertEqual(self.call("GET", path, None, office)[0], 403, path)
        s, jobs, _ = self.call("GET", "/api/print/jobs", None, office)
        self.assertEqual(s, 200)
        self.assertTrue(jobs["items"])

    def test_static(self):
        s, body, _ = self.call("GET", "/", csrf=False)
        self.assertEqual(s, 200)
        s, body, _ = self.call("GET", "/../app/db.py", csrf=False)
        self.assertIn(s, (200, 404))
        self.assertNotIn(b"sqlite3", body if isinstance(body, bytes) else b"")


if __name__ == "__main__":
    unittest.main()
