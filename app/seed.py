"""Realistic demo data, generated through the real domain functions.

History is written with a moved clock (``domain.CLOCK``) so the dashboard shows
real-looking days of production, breakage and deliveries.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from . import auth, domain
from .db import utcnow

DEMO_USERS = [
    ("admin", "مدیر سیستم", "admin", "1111"),
    ("office", "خانم احمدی (دفتر)", "office", "2222"),
    ("floor", "آقای رضایی (سالن)", "floor", "3333"),
    ("manager", "آقای فرازجام (مدیریت)", "manager", "4444"),
    ("edge", "گوشی ایستگاه سنگ‌زنی", "floor", "5555"),
]

CUSTOMERS = [
    ("آقای آزادفر", "09121234567"), ("شرکت ساختمانی نوین سازه", "02144556677"), ("آلومینیوم پارسیان", "09123334455"),
    ("آقای کریمی", "09351112233"), ("یو‌پی‌وی‌سی آریا پنجره", "02166778899"), ("خانم موسوی", "09194445566"),
    ("دکوراسیون داخلی آرتین", "09125556677"), ("آقای حسینی", "09017778899"), ("نمای شیشه‌ای البرز", "02633445566"),
    ("کابینت سازی رستمی", "09128889900"), ("آقای جعفری", "09372223344"), ("پنجره سازان شرق", "09159990011"),
]

SIZES_10 = [(3100, 2180), (3095, 2180), (3090, 2180), (3015, 2180), (2990, 2180), (1485, 880), (985, 865),
            (2400, 1200), (2100, 900), (1800, 1000), (2200, 1050), (1600, 800)]
SIZES_DG = [(2150, 2310), (1200, 1500), (900, 1400), (1500, 1800), (600, 1200), (1000, 1000)]
SIZES_SMALL = [(800, 600), (1200, 450), (700, 700), (950, 520), (1100, 600), (400, 1600)]


def create_demo_users(conn) -> None:
    for username, name, role, pin in DEMO_USERS:
        if not conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            conn.execute("INSERT INTO users(username, full_name, role, pin_hash, active, created_at) "
                         "VALUES (?, ?, ?, ?, 1, ?)", (username, name, role, auth.hash_pin(pin), utcnow()))
    try:
        conn.execute("UPDATE users SET station = 'edging' WHERE username = 'edge'")
    except Exception:
        pass


def _line(rng):
    r = rng.random()
    if r < 0.3:
        w, h = rng.choice(SIZES_DG)
        t = rng.choice([4, 5, 6])
        return {"kind": "double", "qty": rng.randint(1, 4), "width_mm": w, "height_mm": h, "a_thickness": t,
                "a_type": rng.choice(["سوپرکلیر", "ساده", "لو-ای (Low-E)"]), "a_tempered": rng.random() < 0.7,
                "b_thickness": t, "b_type": "سوپرکلیر", "b_tempered": rng.random() < 0.7,
                "spacer_mm": rng.choice([10, 12, 14, 16]), "edging": True, "holes": 0}
    if r < 0.75:
        w, h = rng.choice(SIZES_10)
        return {"kind": "single", "qty": rng.randint(1, 3), "width_mm": w, "height_mm": h,
                "a_thickness": rng.choice([8, 10, 10, 10, 12]), "a_type": rng.choice(["سوپرکلیر", "ساده", "برنز", "دودی"]),
                "a_tempered": True, "edging": True, "holes": rng.choice([0, 0, 0, 2, 4])}
    w, h = rng.choice(SIZES_SMALL)
    return {"kind": "single", "qty": rng.randint(2, 6), "width_mm": w, "height_mm": h,
            "a_thickness": rng.choice([5, 6, 6, 8]), "a_type": rng.choice(["ساده", "سوپرکلیر", "مات (اسیدکاری)"]),
            "a_tempered": rng.random() < 0.8, "edging": rng.random() < 0.8, "holes": rng.choice([0, 0, 1, 2]),
            "notes": rng.choice([None, None, "لبه پولیش", "شیشه کابینت"])}


def seed_demo(db, cfg, days: int = 9, seed: int = 7) -> None:
    """Fill an empty database with ~days of realistic factory activity."""
    rng = random.Random(seed)
    with db.write() as conn:
        domain.seed_reference_data(conn)
        create_demo_users(conn)
        if conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]:
            return
    with db.read() as conn:
        users = {r["username"]: r["id"] for r in conn.execute("SELECT id, username FROM users")}
    office, floor = users["office"], users["floor"]

    real_now = datetime.now(timezone.utc).replace(microsecond=0)
    clock = {"t": real_now - timedelta(days=days)}

    def set_time(dt):
        clock["t"] = dt
    domain.CLOCK = lambda: clock["t"].strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        # Local working hours (Tehran UTC+3:30): 08:00-17:00 local = 04:30-13:30 UTC
        for day in range(days, -1, -1):
            base = (real_now - timedelta(days=day)).replace(hour=4, minute=30, second=0)
            if base > real_now:
                break
            is_today = day == 0
            span = timedelta(hours=9)
            if is_today:
                # Squeeze "today" into the hours since local midnight so the demo
                # dashboard looks alive whatever time it is opened.
                midnight = datetime.strptime(domain.local_day_start_utc(cfg, 0), "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=timezone.utc)
                base = max(midnight + timedelta(minutes=5), min(base, real_now - timedelta(hours=9)))
                span = max(timedelta(minutes=30), real_now - base - timedelta(minutes=2))
            limit = base + span

            def at(hours):
                frac = min(1.0, (hours + rng.uniform(0, 0.4)) / 9.0)
                return min(base + timedelta(seconds=int(span.total_seconds() * frac)), limit)

            if (base + timedelta(days=0)).weekday() == 4 and not is_today:  # Friday: closed
                continue
            # 1) Office enters new orders in the morning
            for _ in range(rng.randint(2, 4) if not is_today else 3):
                set_time(at(rng.uniform(0, 3)))
                cname, phone = rng.choice(CUSTOMERS)
                due = (base + timedelta(days=rng.randint(2, 7) - (3 if rng.random() < 0.12 else 0))).strftime("%Y-%m-%d")
                data = {"customer": {"name": cname, "phone": phone}, "due_date": due,
                        "priority": rng.random() < 0.15,
                        "notes": rng.choice([None, None, "تحویل درب کارگاه", "تماس قبل از ارسال", "فاکتور رسمی"]),
                        "lines": [_line(rng) for _ in range(rng.randint(1, 4))]}
                with db.write() as conn:
                    domain.create_order(conn, office, data, cfg)
            # 2) Cutting batches for most of the queue
            set_time(at(1))
            with db.write() as conn:
                groups = domain.cutting_queue(conn)
                for g in groups:
                    if is_today and rng.random() < 0.5:
                        continue
                    ids = [p["id"] for p in g["pieces"]][:40]
                    bid = domain.create_batch(conn, office, ids, cfg)
                    set_time(at(rng.uniform(1.5, 4)))
                    broken = [i for i in ids if rng.random() < 0.008]
                    if is_today and rng.random() < 0.4:
                        continue  # leave a planned batch for the demo
                    domain.mark_batch_cut(conn, floor, bid, broken)
            # 3) Move pieces through the middle stages
            for stage, share, hours in (("edging", 0.9, 4), ("drilling", 0.9, 4.5), ("washing", 0.85, 5)):
                with db.read() as conn:
                    rows = conn.execute(domain.PIECE_SELECT + " WHERE p.status = 'active' AND p.current_stage = ?",
                                        (stage,)).fetchall()
                for r in rows:
                    if rng.random() > (share if not is_today else share * 0.6):
                        continue
                    set_time(at(rng.uniform(hours, hours + 2)))
                    with db.write() as conn:
                        row = domain.get_piece_row(conn, r["id"])
                        if rng.random() < 0.006:
                            domain.mark_broken(conn, floor, row, stage, "ترک هنگام %s" % domain.STAGE_NAMES[stage])
                        else:
                            domain.complete_stage(conn, floor, row, stage)
            # 4) Furnace loads
            with db.read() as conn:
                waiting = [r["code"] for r in conn.execute(
                    "SELECT code FROM pieces WHERE status = 'active' AND current_stage = 'tempering' ORDER BY id")]
            chunk = 18
            for i in range(0, len(waiting), chunk):
                codes = waiting[i:i + chunk]
                set_time(at(6 + i / 60.0))
                with db.write() as conn:
                    lid = domain.open_load(conn, floor)
                    for c in codes:
                        domain.load_add(conn, floor, lid, c)
                    if is_today and i + chunk >= len(waiting):
                        break  # keep one load open for the demo
                    domain.fire_load(conn, floor, lid)
                set_time(at(6.5 + i / 60.0))
                with db.write() as conn:
                    for c in codes:
                        if rng.random() < 0.015:
                            continue  # broke in the furnace: never scanned out
                        domain.load_unload(conn, floor, lid, c)
                    domain.close_load(conn, floor, lid, confirm=True)
            # 5) QC and assembly
            for stage in ("qc", "assembly"):
                with db.read() as conn:
                    rows = conn.execute("SELECT id FROM pieces WHERE status = 'active' AND current_stage = ? "
                                        "ORDER BY pane", (stage,)).fetchall()
                for r in rows:
                    if rng.random() > (0.9 if not is_today else 0.5):
                        continue
                    set_time(at(rng.uniform(7, 8.5)))
                    with db.write() as conn:
                        row = domain.get_piece_row(conn, r["id"])
                        if row["status"] != "active" or row["current_stage"] != stage:
                            continue
                        try:
                            domain.complete_stage(conn, floor, row, stage)
                        except domain.DomainError:
                            pass
            # 6) Deliveries
            if not is_today:
                with db.read() as conn:
                    ready = [o for o in domain.ready_for_dispatch(conn, cfg) if o["complete"]]
                rng.shuffle(ready)
                for n in range(0, len(ready), 3):
                    group = ready[n:n + 3]
                    if not group or rng.random() < 0.25:
                        continue
                    set_time(at(8.5))
                    with db.write() as conn:
                        did = domain.create_delivery(conn, office, {
                            "order_ids": [o["order_id"] for o in group],
                            "vehicle": rng.choice(["نیسان ۱۲-ایران ۴۵۶ ب ۲۲", "خاور ۶۸-ایران ۲۱۳ ج ۱۵",
                                                   "وانت مزدا ۴۴-ایران ۷۸۹ د ۱۱"]),
                            "driver": rng.choice(["آقای قاسمی", "آقای نوری", "آقای صالحی"]),
                            "capacity_kg": rng.choice([1500, 3000, 5000])})
                        domain.dispatch_delivery(conn, floor, did)
        # Two orders running late, so the dashboard shows what that looks like.
        with db.write() as conn:
            yesterday = (real_now - timedelta(days=1)).strftime("%Y-%m-%d")
            late = [o["id"] for o in domain.list_orders(conn, cfg, "production")][-2:]
            for oid in late:
                conn.execute("UPDATE orders SET due_date = ? WHERE id = ?", (yesterday, oid))
        # A few offcuts on the racks
        set_time(real_now - timedelta(hours=2))
        with db.write() as conn:
            for t, g, w, h, rack in ((10, "سوپرکلیر", 1450, 820, "A1"), (10, "ساده", 900, 640, "A2"),
                                     (6, "ساده", 1210, 500, "B1"), (8, "برنز", 760, 700, "B2"),
                                     (10, "سوپرکلیر", 2100, 400, "A1"), (6, "سوپرکلیر", 980, 860, "C1"),
                                     (12, "ساده", 1600, 1100, "A3")):
                domain.create_offcut(conn, floor, {"thickness": t, "glass_type": g, "width_mm": w,
                                                   "height_mm": h, "rack": rack})
    finally:
        domain.CLOCK = utcnow
    from . import insights
    with db.write() as conn:
        insights.run_rules(conn, cfg)
        seed_finance(conn, seed)


def seed_finance(conn, seed: int = 7) -> None:
    """Made-up Sepidar export so the demo's finance page has something to show (rial)."""
    from . import finance
    rng = random.Random(seed)
    names = [c[0] if isinstance(c, (tuple, list)) else str(c) for c in CUSTOMERS] + [
        "ساختمانی آرین", "پنجره‌سازی نوین", "شیشه البرز", "آلومینیوم پارس", "دکوراسیون آفتاب", "یو‌پی‌وی‌سی تهران"]
    items = ["سکوریت ۱۰ میل سوپرکلیر", "سکوریت ۸ میل", "دوجداره ۴-۱۲-۴", "لمینت ۵+۵", "سکوریت ۶ میل", "شیشه ساده ۴ میل"]
    today = datetime.now(timezone.utc).date()
    inv, it = ["number,date,code,name,net,state"], ["number,date,item,qty,net"]
    no = 1000
    for days_ago in range(420, -1, -1):
        d = today - timedelta(days=days_ago)
        if d.weekday() == 4:
            continue
        season = 1.0 + 0.25 * ((d.month % 12) in (3, 4, 5, 6))
        for _ in range(rng.randint(0, 4)):
            no += 1
            ci = min(int(rng.expovariate(0.35)), len(names) - 1)
            if ci in (3, 6) and days_ago < 110:  # two customers went quiet
                ci = 0
            net = int(rng.uniform(15, 260) * 1e6 * season) * 10
            inv.append("%d,%s,%d,%s,%d,1" % (no, d.isoformat(), 2000 + ci, names[ci], net))
            it.append("%d,%s,%s,%.1f,%d" % (no, d.isoformat(), rng.choice(items), net / 9e6, net))
    parties = ["code,name,remaining"] + ["%d,%s,%d" % (2000 + i, n, int(rng.uniform(0, 900) * 1e6) * 10 if rng.random() < .6 else 0)
                                        for i, n in enumerate(names)]
    finance.import_text(conn, "sepidar-invoices-Demo.csv", "\n".join(inv))
    finance.import_text(conn, "sepidar-items-Demo.csv", "\n".join(it))
    finance.import_text(conn, "sepidar-parties-Demo.csv", "\n".join(parties))
