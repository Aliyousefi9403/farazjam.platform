"""The "smart" layer: analysis computed from the factory's own data.

Everything here is deterministic and runs on the factory PC with no internet and
no AI model. AI agents (see ``agents/``) build on top of these numbers through the
agent API, and every action they propose lands in the ``suggestions`` inbox for a
person to approve. Nothing here changes orders or money.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from . import domain, packing
from .db import utcnow

TS = "%Y-%m-%dT%H:%M:%SZ"
# Used until the factory has enough history of its own (hours a piece waits + is worked at a stage)
DEFAULT_STAGE_HOURS = {"cutting": 6, "edging": 5, "drilling": 4, "washing": 2, "tempering": 6, "qc": 2,
                       "laminating": 8, "assembly": 6}


def _parse(ts: str) -> datetime:
    return datetime.strptime(ts, TS).replace(tzinfo=timezone.utc)


def _median(values):
    vals = sorted(values)
    if not vals:
        return None
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


# --------------------------------------------------------------------------- #
# How long each stage really takes
# --------------------------------------------------------------------------- #


def stage_hours(conn, days: int = 30) -> dict:
    """Median hours from 'ready for this stage' to 'done at this stage', per stage."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(TS)
    rows = conn.execute(
        "SELECT piece_id, stage, action, at FROM piece_events WHERE undone = 0 AND at >= ? "
        "AND action IN ('created', 'done', 'auto') ORDER BY piece_id, id", (since,)).fetchall()
    samples = {}
    prev = {}
    for r in rows:
        if r["action"] == "done" and r["piece_id"] in prev:
            hours = (_parse(r["at"]) - _parse(prev[r["piece_id"]])).total_seconds() / 3600.0
            if 0 <= hours <= 24 * 14:
                samples.setdefault(r["stage"], []).append(hours)
        prev[r["piece_id"]] = r["at"]
    out = {}
    for stage in domain.STAGE_CODES:
        vals = samples.get(stage, [])
        med = _median(vals)
        out[stage] = {
            "hours": round(med, 1) if med is not None and len(vals) >= 5 else DEFAULT_STAGE_HOURS[stage],
            "samples": len(vals),
            "measured": med is not None and len(vals) >= 5,
        }
    return out


def order_forecast(conn, cfg) -> list:
    """Predicted finish time for every open order, and whether it will miss its due date."""
    hours = stage_hours(conn)
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        "SELECT p.order_id, p.route, p.current_stage, o.order_no, o.due_date, o.priority, c.name AS customer_name, "
        "c.phone AS customer_phone FROM pieces p JOIN orders o ON o.id = p.order_id JOIN customers c ON c.id = o.customer_id "
        "WHERE p.status = 'active' AND o.cancelled = 0").fetchall()
    # Queue pressure: pieces waiting at each stage slow everything behind them.
    waiting = {}
    for r in rows:
        waiting[r["current_stage"]] = waiting.get(r["current_stage"], 0) + 1
    orders = {}
    for r in rows:
        route = r["route"].split(",")
        remaining = route[route.index(r["current_stage"]):]
        left = sum(hours[s]["hours"] for s in remaining)
        o = orders.setdefault(r["order_id"], {"order_id": r["order_id"], "order_no": r["order_no"], "due_date": r["due_date"],
                                              "priority": r["priority"], "customer_name": r["customer_name"],
                                              "customer_phone": r["customer_phone"], "hours_left": 0.0, "bottleneck": None})
        if left > o["hours_left"]:
            o["hours_left"] = left
            o["bottleneck"] = r["current_stage"]
    out = []
    for o in orders.values():
        eta = now + timedelta(hours=o["hours_left"])
        local_eta = eta + timedelta(minutes=cfg.tz_offset_minutes)
        o["eta"] = eta.strftime(TS)
        o["eta_date"] = local_eta.strftime("%Y-%m-%d")
        o["hours_left"] = round(o["hours_left"], 1)
        o["bottleneck_name"] = domain.STAGE_NAMES.get(o["bottleneck"])
        o["at_risk"] = bool(o["due_date"] and o["eta_date"] > o["due_date"])
        o["days_late"] = (datetime.strptime(o["eta_date"], "%Y-%m-%d") - datetime.strptime(o["due_date"], "%Y-%m-%d")).days \
            if o["at_risk"] else 0
        out.append(o)
    out.sort(key=lambda o: (not o["at_risk"], -o["days_late"], o["due_date"] or "9999"))
    return out


# --------------------------------------------------------------------------- #
# Less waste at cutting
# --------------------------------------------------------------------------- #


def fill_suggestions(conn, cfg, batch_id: int, limit: int = 15) -> dict:
    """Queued pieces of the same glass that fit on the batch's sheets without needing another sheet."""
    b = conn.execute("SELECT * FROM cut_batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None or b["status"] != "planned":
        return {"pieces": [], "yield_before": None, "yield_after": None}
    current = conn.execute("SELECT id, code, width_mm, height_mm FROM pieces WHERE cut_batch_id = ? AND status = 'active'",
                           (batch_id,)).fetchall()
    items = [{"id": r["id"], "code": r["code"], "w": r["width_mm"], "h": r["height_mm"]} for r in current]
    args = (cfg.sheet_width_mm, cfg.sheet_height_mm, cfg.sheet_trim_mm, cfg.kerf_mm)
    base = packing.estimate_sheets(items, *args)
    candidates = conn.execute(
        domain.PIECE_SELECT + " WHERE p.status = 'active' AND p.current_stage = 'cutting' AND p.cut_batch_id IS NULL "
        "AND o.cancelled = 0 AND p.thickness = ? AND p.glass_type = ? "
        "ORDER BY o.priority DESC, (o.due_date IS NULL), o.due_date, p.width_mm * p.height_mm DESC",
        (b["thickness"], b["glass_type"])).fetchall()
    chosen = []
    trial = list(items)
    est = base
    for c in candidates:
        if len(chosen) >= limit:
            break
        attempt = trial + [{"id": c["id"], "code": c["code"], "w": c["width_mm"], "h": c["height_mm"]}]
        e = packing.estimate_sheets(attempt, *args)
        if e["count"] <= base["count"] and not e["oversize"]:
            trial, est = attempt, e
            d = domain.piece_dict(c)
            chosen.append(d)
    return {"pieces": chosen, "sheets": base["count"], "yield_before": base["yield_pct"], "yield_after": est["yield_pct"]}


def queue_yield(conn, cfg) -> list:
    """Estimated sheet yield if each material group in the cutting queue were cut now."""
    out = []
    for g in domain.cutting_queue(conn):
        est = packing.estimate_sheets([{"id": p["id"], "code": p["code"], "w": p["width_mm"], "h": p["height_mm"]}
                                       for p in g["pieces"]], cfg.sheet_width_mm, cfg.sheet_height_mm,
                                      cfg.sheet_trim_mm, cfg.kerf_mm)
        out.append({"thickness": g["thickness"], "glass_type": g["glass_type"], "count": g["count"], "m2": g["m2"],
                    "sheets": est["count"], "yield_pct": est["yield_pct"], "earliest_due": g["earliest_due"],
                    "urgent": g["urgent"]})
    return out


# --------------------------------------------------------------------------- #
# Customers and breakage
# --------------------------------------------------------------------------- #


def customer_insights(conn, cfg, days: int = 90) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(TS)
    rows = conn.execute(
        "SELECT c.id, c.name, c.phone, COUNT(DISTINCT o.id) AS orders, MAX(o.created_at) AS last_order, "
        "MIN(o.created_at) AS first_order, COALESCE(SUM(p.width_mm * p.height_mm), 0) / 1e6 AS m2 "
        "FROM customers c JOIN orders o ON o.customer_id = c.id AND o.cancelled = 0 "
        "LEFT JOIN pieces p ON p.order_id = o.id AND p.status IN ('active', 'ready', 'dispatched') "
        "GROUP BY c.id").fetchall()
    now = datetime.now(timezone.utc)
    all_c = []
    for r in rows:
        d = dict(r)
        d["m2"] = round(d["m2"], 1)
        d["days_since"] = (now - _parse(r["last_order"])).days
        all_c.append(d)
    recent = [c for c in all_c if c["last_order"] >= since]
    top = sorted(recent, key=lambda c: -c["m2"])[:10]
    dormant = sorted([c for c in all_c if c["orders"] >= 2 and c["days_since"] >= 45], key=lambda c: -c["m2"])[:10]
    new = sorted([c for c in all_c if c["first_order"] >= (now - timedelta(days=30)).strftime(TS)], key=lambda c: c["first_order"])
    total_m2 = sum(c["m2"] for c in recent) or 1
    return {"top": top, "dormant": dormant, "new": new, "customers": len(all_c),
            "top_share_pct": round(100.0 * sum(c["m2"] for c in top[:3]) / total_m2, 1) if recent else 0}


def breakage_analysis(conn, days: int = 30) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(TS)
    cut = conn.execute("SELECT p.thickness, p.glass_type, COUNT(*) AS n FROM piece_events e JOIN pieces p ON p.id = e.piece_id "
                       "WHERE e.action = 'done' AND e.stage = 'cutting' AND e.undone = 0 AND e.at >= ? "
                       "GROUP BY p.thickness, p.glass_type", (since,)).fetchall()
    broke = conn.execute("SELECT e.stage, p.thickness, p.glass_type, e.note, p.width_mm * p.height_mm AS area "
                         "FROM piece_events e JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'broken' AND e.at >= ?",
                         (since,)).fetchall()
    produced = sum(r["n"] for r in cut)
    by_stage, by_material, by_reason = {}, {}, {}
    lost_m2 = 0.0
    for b in broke:
        by_stage[b["stage"]] = by_stage.get(b["stage"], 0) + 1
        key = "%d میل %s" % (b["thickness"], b["glass_type"])
        by_material[key] = by_material.get(key, 0) + 1
        reason = (b["note"] or "نامشخص").split("(")[0].strip()
        by_reason[reason] = by_reason.get(reason, 0) + 1
        lost_m2 += b["area"] / 1e6
    made = {"%d میل %s" % (r["thickness"], r["glass_type"]): r["n"] for r in cut}
    materials = [{"material": k, "broken": v, "cut": made.get(k, 0),
                  "rate_pct": round(100.0 * v / made[k], 1) if made.get(k) else None}
                 for k, v in sorted(by_material.items(), key=lambda kv: -kv[1])]
    return {
        "days": days, "produced": produced, "broken": len(broke), "lost_m2": round(lost_m2, 1),
        "rate_pct": round(100.0 * len(broke) / produced, 1) if produced else 0,
        "by_stage": [{"stage": k, "name": domain.STAGE_NAMES.get(k, k), "count": v}
                     for k, v in sorted(by_stage.items(), key=lambda kv: -kv[1])],
        "by_material": materials,
        "by_reason": [{"reason": k, "count": v} for k, v in sorted(by_reason.items(), key=lambda kv: -kv[1])],
    }


# --------------------------------------------------------------------------- #
# Daily brief and the built-in rule agent
# --------------------------------------------------------------------------- #


def daily_brief(conn, cfg) -> str:
    """Short Persian summary for the owners (to read in the app, or later to send by message)."""
    d = domain.dashboard(conn, cfg)
    risk = [o for o in order_forecast(conn, cfg) if o["at_risk"]]
    cut = d["today"]["done"].get("cutting", {"count": 0, "m2": 0})
    temp = d["today"]["done"].get("tempering", {"count": 0, "m2": 0})
    busiest = max(d["wip"], key=lambda s: s["count"])
    lines = [
        "گزارش امروز فرازجام:",
        "• برش: %d قطعه (%s متر مربع) · سکوریت: %d قطعه (%s متر مربع)" % (cut["count"], cut["m2"], temp["count"], temp["m2"]),
        "• %d سفارش باز، %d آماده تحویل (%s متر مربع)" % (d["orders"]["open"], d["orders"]["ready"], d["ready"]["m2"]),
        "• بیشترین صف: %s با %d قطعه" % (busiest["name"], busiest["count"]) if busiest["count"] else "• صف تولید خالی است",
        "• شکستگی امروز: %d · نرخ هفته: %s٪" % (d["today"]["broken"]["count"], d["breakage_week"]["rate_pct"]),
    ]
    if risk:
        lines.append("• در خطر دیرکرد: " + "، ".join("سفارش %d (%s)" % (o["order_no"], o["customer_name"]) for o in risk[:5]))
    else:
        lines.append("• همه سفارش‌ها طبق پیش‌بینی به موقع آماده می‌شوند")
    return "\n".join(lines)


def add_suggestion(conn, source: str, kind: str, title: str, body: str = "", payload=None, priority: int = 0,
                   dedupe_key: str | None = None) -> int | None:
    """Insert a suggestion unless an identical pending one exists. Returns its id (or None if duplicate)."""
    if dedupe_key and conn.execute("SELECT 1 FROM suggestions WHERE dedupe_key = ? AND status IN ('pending', 'dismissed') "
                                   "AND created_at >= ?", (dedupe_key, (datetime.now(timezone.utc) - timedelta(days=3)).strftime(TS))).fetchone():
        return None
    cur = conn.execute(
        "INSERT INTO suggestions(source, kind, title, body, payload, priority, status, dedupe_key, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (source[:60], kind[:40], title[:200], (body or "")[:4000], json.dumps(payload, ensure_ascii=False) if payload else None,
         int(priority), dedupe_key, utcnow()))
    return cur.lastrowid


def run_rules(conn, cfg) -> int:
    """The built-in agent: simple, explainable rules that fill the suggestions inbox."""
    made = 0
    for o in order_forecast(conn, cfg):
        if not o["at_risk"]:
            continue
        if add_suggestion(conn, "rules", "late_risk",
                          "سفارش %d (%s) احتمالاً %d روز دیر آماده می‌شود" % (o["order_no"], o["customer_name"], o["days_late"]),
                          "گلوگاه: %s. پیشنهاد: اولویت را «فوری» کنید یا با مشتری برای تاریخ جدید تماس بگیرید%s." % (
                              o["bottleneck_name"], (" (" + o["customer_phone"] + ")") if o["customer_phone"] else ""),
                          {"order_id": o["order_id"]}, 2, "late:%d:%s" % (o["order_id"], o["eta_date"])):
            made += 1
    for g in queue_yield(conn, cfg):
        if g["sheets"] and g["yield_pct"] < 55 and not g["urgent"]:
            if add_suggestion(conn, "rules", "low_yield",
                              "صف %d میل %s فقط %s٪ بازده دارد" % (g["thickness"], g["glass_type"], g["yield_pct"]),
                              "%d قطعه روی %d شیت. اگر تحویل اجازه می‌دهد، صبر کنید تا سفارش‌های بیشتری از همین شیشه برسد، "
                              "یا ته‌برش‌های موجود را استفاده کنید." % (g["count"], g["sheets"]),
                              {"thickness": g["thickness"], "glass_type": g["glass_type"]}, 1,
                              "yield:%d:%s:%d" % (g["thickness"], g["glass_type"], g["count"])):
                made += 1
    stale = conn.execute(
        "SELECT o.id, o.order_no, c.name, c.phone, MIN(p.updated_at) AS since FROM pieces p JOIN orders o ON o.id = p.order_id "
        "JOIN customers c ON c.id = o.customer_id WHERE p.status = 'ready' AND p.delivery_id IS NULL AND o.cancelled = 0 "
        "GROUP BY o.id HAVING since < ?", ((datetime.now(timezone.utc) - timedelta(days=2)).strftime(TS),)).fetchall()
    for s in stale:
        if add_suggestion(conn, "rules", "pickup", "سفارش %d (%s) بیش از ۲ روز آماده مانده" % (s["order_no"], s["name"]),
                          "با مشتری برای تحویل یا ارسال هماهنگ کنید%s. شیشه آماده جای سالن را می‌گیرد و پول دیرتر وصول می‌شود." % (
                              (" (" + s["phone"] + ")") if s["phone"] else ""),
                          {"order_id": s["id"]}, 1, "pickup:%d" % s["id"]):
            made += 1
    for c in customer_insights(conn, cfg)["dormant"][:5]:
        if add_suggestion(conn, "rules", "dormant_customer", "%s %d روز است سفارش نداده" % (c["name"], c["days_since"]),
                          "مشتری قدیمی با %d سفارش و %s متر مربع. پیشنهاد: تماس پیگیری یا پیشنهاد قیمت." % (c["orders"], c["m2"]),
                          {"customer_id": c["id"]}, 0, "dormant:%d" % c["id"]):
            made += 1
    br = breakage_analysis(conn, 7)
    if br["produced"] >= 30 and br["rate_pct"] > 3 and br["by_stage"]:
        worst = br["by_stage"][0]
        if add_suggestion(conn, "rules", "breakage", "نرخ شکستگی هفته %s٪ — بیشترین در %s" % (br["rate_pct"], worst["name"]),
                          "%d قطعه شکسته (%s متر مربع) در ۷ روز. ایستگاه %s را بررسی کنید." % (br["broken"], br["lost_m2"], worst["name"]),
                          {"stage": worst["stage"]}, 1, "breakage:%s:%s" % (worst["stage"], datetime.now(timezone.utc).strftime("%Y-%W"))):
            made += 1
    return made


def list_suggestions(conn, status: str = "pending", limit: int = 100) -> list:
    sql = "SELECT s.*, u.full_name AS decided_by_name FROM suggestions s LEFT JOIN users u ON u.id = s.decided_by"
    params = []
    if status != "all":
        sql += " WHERE s.status = ?"
        params.append(status)
    sql += " ORDER BY s.priority DESC, s.id DESC LIMIT ?"
    params.append(limit)
    out = []
    for r in conn.execute(sql, params):
        d = dict(r)
        d["payload"] = json.loads(r["payload"]) if r["payload"] else None
        out.append(d)
    return out


def decide_suggestion(conn, user_id, sid: int, status: str) -> None:
    if status not in ("approved", "dismissed", "done"):
        raise domain.DomainError("وضعیت نامعتبر است")
    row = conn.execute("SELECT * FROM suggestions WHERE id = ?", (sid,)).fetchone()
    if row is None:
        raise domain.NotFound("پیشنهاد پیدا نشد")
    conn.execute("UPDATE suggestions SET status = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                 (status, user_id, utcnow(), sid))


def overview(conn, cfg) -> dict:
    """Everything the Insights page (and an agent) needs in one call."""
    forecast = order_forecast(conn, cfg)
    return {
        "brief": daily_brief(conn, cfg),
        "stage_hours": [{"stage": k, "name": domain.STAGE_NAMES[k], **v} for k, v in stage_hours(conn).items()],
        "forecast": forecast[:40],
        "at_risk": sum(1 for o in forecast if o["at_risk"]),
        "queue_yield": queue_yield(conn, cfg),
        "customers": customer_insights(conn, cfg),
        "breakage": breakage_analysis(conn),
        "suggestions": list_suggestions(conn, "pending", 50),
    }


def agent_snapshot(conn, cfg) -> dict:
    """A compact, read-only picture of the factory for AI agents."""
    return {
        "generated_at": utcnow(),
        "company": cfg.company_name,
        "units": {"size": "mm", "area": "m2", "weight": "kg"},
        "stages": [{"code": c, "name": n} for c, n in domain.STAGES],
        "dashboard": domain.dashboard(conn, cfg),
        "open_orders": domain.list_orders(conn, cfg, "open"),
        "insights": overview(conn, cfg),
        "offcuts": domain.list_offcuts(conn),
    }


# --------------------------------------------------------------------------- #
# Delivery date for a NEW order, before it is saved (order entry screen)
# --------------------------------------------------------------------------- #

# m² a station finishes per working day until the factory has its own history.
DEFAULT_THROUGHPUT_M2 = {"cutting": 150, "edging": 80, "drilling": 40, "washing": 150, "tempering": 120,
                         "qc": 200, "laminating": 50, "assembly": 60}
HANDOFF_DAYS = 0.15   # moving racks between stations, furnace cooling, etc.


def stage_throughput(conn, cfg, days: int = 30) -> dict:
    """Measured m²/working day per stage (days with at least one scan count as working days)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(TS)
    rows = conn.execute(
        "SELECT e.stage, e.at, p.width_mm * p.height_mm AS area FROM piece_events e JOIN pieces p ON p.id = e.piece_id "
        "WHERE e.action = 'done' AND e.undone = 0 AND e.at >= ?", (since,)).fetchall()
    area, days_seen = {}, {}
    for r in rows:
        day = (_parse(r["at"]) + timedelta(minutes=cfg.tz_offset_minutes)).strftime("%Y-%m-%d")
        area[r["stage"]] = area.get(r["stage"], 0) + r["area"] / 1e6
        days_seen.setdefault(r["stage"], set()).add(day)
    out = {}
    for st in domain.STAGE_CODES:
        n = len(days_seen.get(st, ()))
        if n >= 3:
            out[st] = {"m2_per_day": round(max(area[st] / n, 5.0), 1), "measured": True, "days": n}
        else:
            out[st] = {"m2_per_day": float(DEFAULT_THROUGHPUT_M2[st]), "measured": False, "days": n}
    return out


def _add_working_days(start_local: datetime, work_days: float) -> datetime:
    """Fridays are off. Whole days are counted from the next morning."""
    d = start_local
    left = work_days
    while left > 0:
        d = d + timedelta(days=1)
        if d.weekday() == 4:  # Friday
            continue
        left -= 1
    return d


def estimate_new_order(conn, cfg, lines, priority: bool = False) -> dict:
    on = domain.enabled_stages(conn)
    need = {}
    total = 0.0
    for raw in lines or []:
        try:
            ln = domain.validate_line(raw)
        except domain.DomainError:
            continue
        double = ln["kind"] == "double"
        panes = [ln["a_tempered"], ln["b_tempered"]] if double else [ln["a_tempered"]]
        a = domain.area_m2(ln["width_mm"], ln["height_mm"]) * ln["qty"]
        for tempered in panes:
            for st in domain.build_route(ln["edging"], ln["holes"], tempered, double, ln["laminated"], on):
                need[st] = need.get(st, 0.0) + a
            total += a
    if not need:
        return {"ok": False}
    tp = stage_throughput(conn, cfg)
    # Work already waiting for each stage (pieces that still have to pass it).
    backlog = {}
    q = ("SELECT p.route, p.current_stage, p.width_mm * p.height_mm AS area FROM pieces p JOIN orders o ON o.id = p.order_id "
         "WHERE p.status = 'active' AND o.cancelled = 0" + (" AND o.priority = 1" if priority else ""))
    for r in conn.execute(q):
        route = r["route"].split(",")
        if r["current_stage"] not in route:
            continue
        for st in route[route.index(r["current_stage"]):]:
            backlog[st] = backlog.get(st, 0.0) + r["area"] / 1e6
    t = 0.0
    stages = []
    for st in [c for c in domain.STAGE_CODES if c in need]:
        rate = tp[st]["m2_per_day"]
        start = max(t, backlog.get(st, 0.0) / rate)
        end = start + need[st] / rate
        stages.append({"stage": st, "name": domain.STAGE_NAMES[st], "m2": round(need[st], 1),
                       "backlog_m2": round(backlog.get(st, 0.0), 1), "m2_per_day": rate, "measured": tp[st]["measured"],
                       "start_day": round(start, 1), "end_day": round(end, 1)})
        t = end + HANDOFF_DAYS
    work_days = max(0.5, t)
    local = datetime.now(timezone.utc) + timedelta(minutes=cfg.tz_offset_minutes)
    ready = _add_working_days(local, -(-work_days // 1))
    bottleneck = max(stages, key=lambda s: s["backlog_m2"] / s["m2_per_day"])
    measured = all(s["measured"] for s in stages)
    return {"ok": True, "m2": round(total, 1), "working_days": round(work_days, 1), "ready_date": ready.strftime("%Y-%m-%d"),
            "stages": stages, "measured": measured,
            "bottleneck": bottleneck["name"] if bottleneck["backlog_m2"] / bottleneck["m2_per_day"] >= 0.5 else None,
            "basis": "از سرعت واقعی ایستگاه‌ها در ۳۰ روز گذشته" if measured else
                     "تخمین اولیه؛ با اسکن‌های روزانه هر هفته دقیق‌تر می‌شود"}
