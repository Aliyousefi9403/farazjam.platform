"""Business rules for the factory floor.

Everything that changes data lives here, as plain functions that take an open
connection (inside ``Database.write()``) and the acting user. The HTTP layer
only parses requests and calls these. Tests call them directly.

Core idea: an order line becomes physical *pieces*. Each piece has a *route*
(the stages it must pass, e.g. cutting → edging → washing → tempering → qc) and
a ``current_stage`` (the next stage it is waiting for). Scanning a piece at a
station completes that stage. Every change is written to ``piece_events`` so the
full history of each piece can be shown and undone.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from . import packing
from .db import utcnow

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

STAGES = [
    ("cutting", "برش"),
    ("edging", "ابزار و سنگ‌زنی"),
    ("drilling", "سوراخ‌کاری"),
    ("washing", "شستشو"),
    ("tempering", "کوره"),
    ("qc", "کنترل کیفیت"),
    ("laminating", "لمینت"),
    ("assembly", "دوجداره"),
]
STAGE_CODES = [code for code, _ in STAGES]
STAGE_NAMES = dict(STAGES)
# What Faraz Jam actually tracks. The others can be switched on in Settings.
DEFAULT_ENABLED_STAGES = ["cutting", "tempering", "laminating", "assembly"]
ALWAYS_ON = ("cutting",)
PAIR_STAGES = ("assembly", "laminating")   # two panes become one unit here


def enabled_stages(conn) -> list:
    row = conn.execute("SELECT value FROM meta WHERE key = 'stages'").fetchone()
    chosen = DEFAULT_ENABLED_STAGES
    if row:
        try:
            chosen = [c for c in json.loads(row["value"]) if c in STAGE_NAMES]
        except (ValueError, TypeError):
            pass
    on = set(chosen) | set(ALWAYS_ON)
    return [c for c in STAGE_CODES if c in on]


def set_enabled_stages(conn, user_id, codes) -> dict:
    if not isinstance(codes, list):
        raise DomainError("فهرست ایستگاه‌ها نامعتبر است")
    on = [c for c in STAGE_CODES if c in set(codes) | set(ALWAYS_ON)]
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('stages', ?)", (json.dumps(on),))
    moved = reroute_active(conn, user_id, on)
    log_activity(conn, user_id, "admin", "ایستگاه‌های فعال: %s" % "، ".join(STAGE_NAMES[c] for c in on))
    return {"stages": on, "rerouted": moved}


def reroute_active(conn, user_id, on=None) -> int:
    """Drop switched-off stages from the routes of pieces still in production.

    A piece waiting at a removed stage moves on to the next stage that is still on
    (or becomes ready). Finished history is untouched."""
    on = set(on if on is not None else enabled_stages(conn))
    rows = conn.execute("SELECT id, route, current_stage FROM pieces WHERE status = 'active'").fetchall()
    moved = 0
    ts = now()
    for r in rows:
        route = r["route"].split(",")
        new_route = [st for st in route if st in on]
        if new_route == route:
            continue
        cur = r["current_stage"]
        if cur not in on:
            later = route[route.index(cur):] if cur in route else []
            nxt = next((st for st in later if st in on), None)
        else:
            nxt = cur
        conn.execute("UPDATE pieces SET route = ?, current_stage = ?, status = ?, updated_at = ? WHERE id = ?",
                     (",".join(new_route), nxt, "active" if nxt else "ready", ts, r["id"]))
        moved += 1
    return moved

PIECE_STATUS = {
    "active": "در حال تولید",
    "ready": "آماده تحویل",
    "dispatched": "ارسال شده",
    "broken": "شکسته",
    "cancelled": "لغو شده",
}

DEFAULT_GLASS_TYPES = [
    "ساده", "سوپرکلیر", "برنز", "دودی", "سبز", "آبی", "رفلکس", "لو-ای (Low-E)", "مات (اسیدکاری)",
]

# Clock hook so the demo seeder can write history in the past.
CLOCK = utcnow


def now() -> str:
    return CLOCK()


# --------------------------------------------------------------------------- #
# Errors and input helpers
# --------------------------------------------------------------------------- #


class DomainError(Exception):
    """A problem the user can fix. ``message`` is shown to them as-is (Persian)."""

    status = 400

    def __init__(self, message: str, data: dict | None = None):
        super().__init__(message)
        self.message = message
        self.data = data or {}


class NotFound(DomainError):
    status = 404


class Forbidden(DomainError):
    status = 403


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# Letters a barcode scanner types when the PC/phone keyboard is set to Persian.
_PERSIAN_KEYS = str.maketrans({"ش": "A", "ذ": "B", "ز": "C", "ق": "R", "خ": "O", "ـ": "-", "_": "-",
                               "–": "-", "—": "-", "/": "/"})


def norm_digits(value):
    return value.translate(_DIGITS) if isinstance(value, str) else value


def normalize_code(raw) -> str:
    s = norm_digits(str(raw or "")).strip().translate(_PERSIAN_KEYS)
    s = re.sub(r"\s+", "", s).upper()
    if "/" in s:  # a URL from a QR code: keep what follows the last slash
        s = s.rsplit("/", 1)[-1]
    return s


def _clean_text(value, field: str, max_len: int, required: bool = False) -> str | None:
    if value is None:
        value = ""
    if not isinstance(value, str):
        value = str(value)
    value = norm_digits(value).strip()
    if not value:
        if required:
            raise DomainError("%s را وارد کنید" % field)
        return None
    if len(value) > max_len:
        raise DomainError("%s حداکثر %d کاراکتر است" % (field, max_len))
    return value


def _int(value, field: str, lo: int, hi: int, default=None) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise DomainError("%s را وارد کنید" % field)
    if isinstance(value, bool):
        value = int(value)
    try:
        number = float(norm_digits(str(value)).replace("٫", ".").replace(",", "."))
    except ValueError:
        raise DomainError("%s باید عدد باشد" % field)
    number = int(round(number))
    if not lo <= number <= hi:
        raise DomainError("%s باید بین %d و %d باشد" % (field, lo, hi))
    return number


def _bool(value) -> int:
    if isinstance(value, str):
        return 1 if value.strip().lower() in ("1", "true", "yes", "on") else 0
    return 1 if value else 0


def _date(value, field: str = "تاریخ تحویل") -> str | None:
    if not value:
        return None
    value = norm_digits(str(value)).strip()
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise DomainError("%s نامعتبر است" % field)


def new_grp() -> str:
    return uuid.uuid4().hex[:16]


def log_activity(conn, user_id, kind: str, text: str, ref_type=None, ref_id=None) -> None:
    conn.execute(
        "INSERT INTO activity(at, user_id, kind, ref_type, ref_id, text) VALUES (?, ?, ?, ?, ?, ?)",
        (now(), user_id, kind, ref_type, ref_id, text),
    )


def area_m2(w: int, h: int) -> float:
    return (w * h) / 1e6


# --------------------------------------------------------------------------- #
# Time helpers (factory local time)
# --------------------------------------------------------------------------- #


def local_now(cfg) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=cfg.tz_offset_minutes)


def local_today(cfg) -> str:
    return local_now(cfg).strftime("%Y-%m-%d")


def local_day_start_utc(cfg, days_ago: int = 0) -> str:
    local = local_now(cfg)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
    utc = midnight - timedelta(minutes=cfg.tz_offset_minutes)
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- #
# Routes and piece views
# --------------------------------------------------------------------------- #


def build_route(edging: bool, holes: int, tempered: bool, double: bool, laminated: bool = False,
                enabled=None) -> list:
    on = set(enabled if enabled is not None else STAGE_CODES)
    want = {
        "cutting": True,
        "edging": bool(edging),
        "drilling": bool(holes),
        "washing": True,
        "tempering": bool(tempered),
        "qc": True,
        "laminating": bool(double and laminated),
        "assembly": bool(double and not laminated),
    }
    return [c for c in STAGE_CODES if want[c] and (c in on or c in ALWAYS_ON)]


PIECE_SELECT = """
SELECT p.*, o.order_no, o.due_date, o.priority, o.cancelled AS order_cancelled,
       c.id AS customer_id, c.name AS customer_name, c.phone AS customer_phone,
       l.kind, l.laminated, l.spacer_mm, l.holes, l.edging, l.notes AS line_notes, l.line_no, l.qty AS line_qty
FROM pieces p
JOIN orders o ON o.id = p.order_id
JOIN customers c ON c.id = o.customer_id
JOIN order_lines l ON l.id = p.line_id
"""


def piece_dict(row) -> dict:
    keys = row.keys()
    d = {k: row[k] for k in keys}
    d["route"] = row["route"].split(",") if row["route"] else []
    d["area_m2"] = round(area_m2(row["width_mm"], row["height_mm"]), 3)
    d["stage_name"] = STAGE_NAMES.get(row["current_stage"]) if row["current_stage"] else None
    d["status_name"] = PIECE_STATUS.get(row["status"])
    return d


def get_piece_row(conn, piece_id: int):
    row = conn.execute(PIECE_SELECT + " WHERE p.id = ?", (piece_id,)).fetchone()
    if row is None:
        raise NotFound("قطعه پیدا نشد")
    return row


def parse_scan(raw):
    """Return ('piece'|'offcut', id) for QR payloads, or ('code', code) for typed codes."""
    s = normalize_code(raw)
    if not s:
        raise DomainError("کد را اسکن یا وارد کنید")
    m = re.fullmatch(r"([12])-(\d{1,9})", s)
    if m:
        return ("piece" if m.group(1) == "1" else "offcut", int(m.group(2)))
    return ("code", s)


def resolve_piece(conn, raw):
    kind, value = parse_scan(raw)
    if kind == "offcut":
        raise DomainError("این برچسب مربوط به ته‌برش است، نه قطعه سفارش")
    if kind == "piece":
        row = conn.execute(PIECE_SELECT + " WHERE p.id = ?", (value,)).fetchone()
    else:
        row = conn.execute(PIECE_SELECT + " WHERE p.code = ?", (value,)).fetchone()
    if row is None:
        raise NotFound("قطعه‌ای با کد «%s» پیدا نشد" % (value if kind == "code" else raw))
    return row


def piece_view(conn, piece_id: int) -> dict:
    row = get_piece_row(conn, piece_id)
    d = piece_dict(row)
    events = conn.execute(
        "SELECT e.*, u.full_name AS user_name FROM piece_events e LEFT JOIN users u ON u.id = e.user_id "
        "WHERE e.piece_id = ? ORDER BY e.id",
        (piece_id,),
    ).fetchall()
    done_at = {}
    for e in events:
        if e["action"] in ("done", "auto") and not e["undone"]:
            done_at[e["stage"]] = {"at": e["at"], "auto": e["action"] == "auto", "user": e["user_name"]}
    steps = []
    reached_current = False
    for code in d["route"]:
        if code in done_at and (d["status"] in ("ready", "dispatched") or not reached_current) \
                and code != d["current_stage"]:
            state = "auto" if done_at[code]["auto"] else "done"
            info = done_at[code]
        elif code == d["current_stage"]:
            state, info, reached_current = "current", {}, True
        else:
            state, info = "pending", {}
        steps.append({"stage": code, "name": STAGE_NAMES[code], "state": state,
                      "at": info.get("at"), "user": info.get("user")})
    d["steps"] = steps
    d["events"] = [
        {"id": e["id"], "stage": e["stage"], "stage_name": STAGE_NAMES.get(e["stage"]),
         "action": e["action"], "at": e["at"], "note": e["note"], "user": e["user_name"],
         "undone": bool(e["undone"])}
        for e in events
    ]
    partner = _partner(conn, row) if row["pane"] else None
    d["partner"] = {"id": partner["id"], "code": partner["code"], "status": partner["status"],
                    "current_stage": partner["current_stage"],
                    "stage_name": STAGE_NAMES.get(partner["current_stage"])} if partner else None
    remake = conn.execute("SELECT id, code FROM pieces WHERE remake_of = ? ORDER BY id DESC LIMIT 1",
                          (piece_id,)).fetchone()
    d["replaced_by"] = {"id": remake["id"], "code": remake["code"]} if remake else None
    if row["remake_of"]:
        orig = conn.execute("SELECT id, code FROM pieces WHERE id = ?", (row["remake_of"],)).fetchone()
        d["remake_of_code"] = orig["code"] if orig else None
    return d


def _partner(conn, row):
    """The other pane of a double-glazed unit (the live one, if it was remade)."""
    if not row["pane"]:
        return None
    other = "B" if row["pane"] == "A" else "A"
    return conn.execute(
        "SELECT * FROM pieces WHERE line_id = ? AND unit_no = ? AND pane = ? "
        "ORDER BY CASE WHEN status IN ('broken','cancelled') THEN 1 ELSE 0 END, id DESC LIMIT 1",
        (row["line_id"], row["unit_no"], other),
    ).fetchone()


# --------------------------------------------------------------------------- #
# Customers and orders
# --------------------------------------------------------------------------- #


def _resolve_customer(conn, data) -> int:
    cid = data.get("customer_id")
    if cid:
        row = conn.execute("SELECT id FROM customers WHERE id = ?", (int(cid),)).fetchone()
        if row is None:
            raise DomainError("مشتری انتخاب‌شده پیدا نشد")
        cust = data.get("customer") or {}
        phone = _clean_text(cust.get("phone"), "تلفن", 40)
        if phone:
            conn.execute("UPDATE customers SET phone = ? WHERE id = ?", (phone, row["id"]))
        return row["id"]
    cust = data.get("customer") or {}
    name = _clean_text(cust.get("name"), "نام مشتری", 120, required=True)
    phone = _clean_text(cust.get("phone"), "تلفن", 40)
    existing = conn.execute("SELECT id FROM customers WHERE name = ?", (name,)).fetchone()
    if existing:
        if phone:
            conn.execute("UPDATE customers SET phone = COALESCE(NULLIF(phone, ''), ?) WHERE id = ?",
                         (phone, existing["id"]))
        return existing["id"]
    cur = conn.execute(
        "INSERT INTO customers(name, phone, address, notes, created_at) VALUES (?, ?, ?, ?, ?)",
        (name, phone, _clean_text(cust.get("address"), "آدرس", 300),
         _clean_text(cust.get("notes"), "توضیحات", 500), now()),
    )
    return cur.lastrowid


def validate_line(data: dict) -> dict:
    kind = data.get("kind") or "single"
    laminated = 1 if kind == "laminated" or (kind == "double" and _bool(data.get("laminated"))) else 0
    if kind == "laminated":
        kind = "double"   # stored as two panes (A/B) that are joined at the laminating stage
    if kind not in ("single", "double"):
        raise DomainError("نوع ردیف نامعتبر است")
    line = {
        "kind": kind,
        "laminated": laminated,
        "qty": _int(data.get("qty"), "تعداد", 1, 500),
        "width_mm": _int(data.get("width_mm"), "عرض", 30, 6000),
        "height_mm": _int(data.get("height_mm"), "ارتفاع", 30, 6000),
        "a_thickness": _int(data.get("a_thickness"), "ضخامت شیشه", 2, 25),
        "a_type": _clean_text(data.get("a_type"), "نوع شیشه", 40, required=True),
        "a_tempered": _bool(data.get("a_tempered", True)),
        "edging": _bool(data.get("edging", True)),
        "holes": _int(data.get("holes"), "تعداد سوراخ", 0, 60, default=0),
        "notes": _clean_text(data.get("notes"), "توضیحات ردیف", 200),
        "b_thickness": None, "b_type": None, "b_tempered": None, "spacer_mm": None,
    }
    if kind == "double":
        line["b_thickness"] = _int(data.get("b_thickness"), "ضخامت شیشه دوم", 2, 25)
        line["b_type"] = _clean_text(data.get("b_type"), "نوع شیشه دوم", 40, required=True)
        line["b_tempered"] = _bool(data.get("b_tempered", True))
        line["spacer_mm"] = None if laminated else _int(data.get("spacer_mm"), "اسپیسر", 4, 32)
    return line


def _validate_lines(lines) -> list:
    if not isinstance(lines, list) or not lines:
        raise DomainError("حداقل یک ردیف شیشه وارد کنید")
    if len(lines) > 200:
        raise DomainError("حداکثر ۲۰۰ ردیف در یک سفارش")
    out = []
    for i, raw in enumerate(lines, 1):
        if not isinstance(raw, dict):
            raise DomainError("ردیف %d نامعتبر است" % i)
        try:
            out.append(validate_line(raw))
        except DomainError as exc:
            raise DomainError("ردیف %d: %s" % (i, exc.message))
    return out


def _insert_line(conn, order_id: int, order_no: int, line_no: int, line: dict, user_id, new_ids=None) -> int:
    cur = conn.execute(
        "INSERT INTO order_lines(order_id, line_no, kind, qty, width_mm, height_mm, a_thickness, a_type, "
        "a_tempered, b_thickness, b_type, b_tempered, spacer_mm, edging, holes, notes, laminated) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (order_id, line_no, line["kind"], line["qty"], line["width_mm"], line["height_mm"],
         line["a_thickness"], line["a_type"], line["a_tempered"], line["b_thickness"], line["b_type"],
         line["b_tempered"], line["spacer_mm"], line["edging"], line["holes"], line["notes"],
         line.get("laminated", 0)),
    )
    line_id = cur.lastrowid
    start = conn.execute("SELECT COALESCE(MAX(unit_no), 0) FROM pieces WHERE order_id = ?",
                         (order_id,)).fetchone()[0]
    double = line["kind"] == "double"
    panes = [("A", line["a_thickness"], line["a_type"], line["a_tempered"]),
             ("B", line["b_thickness"], line["b_type"], line["b_tempered"])] if double else \
        [(None, line["a_thickness"], line["a_type"], line["a_tempered"])]
    ts = now()
    grp = new_grp()
    on = enabled_stages(conn)
    new_ids = new_ids if new_ids is not None else []
    for q in range(line["qty"]):
        unit = start + q + 1
        for pane, thickness, gtype, tempered in panes:
            route = build_route(line["edging"], line["holes"], tempered, double, line.get("laminated"), on)
            code = "%d-%02d%s" % (order_no, unit, pane or "")
            pcur = conn.execute(
                "INSERT INTO pieces(code, order_id, line_id, unit_no, pane, thickness, glass_type, tempered, "
                "width_mm, height_mm, route, current_stage, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (code, order_id, line_id, unit, pane, thickness, gtype, tempered, line["width_mm"],
                 line["height_mm"], ",".join(route), route[0], ts, ts),
            )
            conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at) "
                         "VALUES (?, ?, NULL, 'created', ?, ?)", (pcur.lastrowid, grp, user_id, ts))
            new_ids.append(pcur.lastrowid)
    return line_id


def create_order(conn, user_id, data: dict, cfg) -> int:
    customer_id = _resolve_customer(conn, data)
    due = _date(data.get("due_date"))
    priority = _bool(data.get("priority"))
    notes = _clean_text(data.get("notes"), "توضیحات", 1000)
    lines = _validate_lines(data.get("lines"))
    last = conn.execute("SELECT MAX(order_no) FROM orders").fetchone()[0]
    order_no = max(int(cfg.order_no_start), (last or 0) + 1)
    ts = now()
    cur = conn.execute(
        "INSERT INTO orders(order_no, customer_id, due_date, priority, notes, created_by, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (order_no, customer_id, due, priority, notes, user_id, ts, ts),
    )
    order_id = cur.lastrowid
    new_ids = []
    for i, line in enumerate(lines, 1):
        _insert_line(conn, order_id, order_no, i, line, user_id, new_ids)
    cname = conn.execute("SELECT name FROM customers WHERE id = ?", (customer_id,)).fetchone()[0]
    queue_new_piece_labels(conn, user_id, new_ids, "سفارش %d — %s" % (order_no, cname), "order", order_id)
    units = sum(l["qty"] for l in lines)
    log_activity(conn, user_id, "order", "سفارش %d برای %s ثبت شد (%d عدد)" % (order_no, cname, units),
                 "order", order_id)
    return order_id


def _order_row(conn, order_id: int):
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise NotFound("سفارش پیدا نشد")
    return row


def update_order(conn, user_id, order_id: int, data: dict) -> None:
    order = _order_row(conn, order_id)
    if order["cancelled"]:
        raise DomainError("این سفارش لغو شده است")
    fields, params = [], []
    if "customer_id" in data or "customer" in data:
        fields.append("customer_id = ?")
        params.append(_resolve_customer(conn, data))
    if "due_date" in data:
        fields.append("due_date = ?")
        params.append(_date(data.get("due_date")))
    if "priority" in data:
        fields.append("priority = ?")
        params.append(_bool(data.get("priority")))
    if "notes" in data:
        fields.append("notes = ?")
        params.append(_clean_text(data.get("notes"), "توضیحات", 1000))
    if not fields:
        return
    fields.append("updated_at = ?")
    params.extend([now(), order_id])
    conn.execute("UPDATE orders SET %s WHERE id = ?" % ", ".join(fields), params)
    log_activity(conn, user_id, "order", "سفارش %d ویرایش شد" % order["order_no"], "order", order_id)


def add_lines(conn, user_id, order_id: int, lines) -> None:
    order = _order_row(conn, order_id)
    if order["cancelled"]:
        raise DomainError("این سفارش لغو شده است")
    lines = _validate_lines(lines)
    start = conn.execute("SELECT COALESCE(MAX(line_no), 0) FROM order_lines WHERE order_id = ?",
                         (order_id,)).fetchone()[0]
    new_ids = []
    for i, line in enumerate(lines, 1):
        _insert_line(conn, order_id, order["order_no"], start + i, line, user_id, new_ids)
    conn.execute("UPDATE orders SET updated_at = ? WHERE id = ?", (now(), order_id))
    queue_new_piece_labels(conn, user_id, new_ids, "سفارش %d — ردیف‌های جدید" % order["order_no"], "order", order_id)
    log_activity(conn, user_id, "order", "%d ردیف به سفارش %d اضافه شد" % (len(lines), order["order_no"]),
                 "order", order_id)


def delete_line(conn, user_id, order_id: int, line_id: int) -> None:
    order = _order_row(conn, order_id)
    line = conn.execute("SELECT * FROM order_lines WHERE id = ? AND order_id = ?", (line_id, order_id)).fetchone()
    if line is None:
        raise NotFound("ردیف پیدا نشد")
    started = conn.execute(
        "SELECT COUNT(*) FROM pieces WHERE line_id = ? AND (status <> 'active' OR current_stage <> 'cutting' "
        "OR cut_batch_id IS NOT NULL)", (line_id,)).fetchone()[0]
    if started:
        raise DomainError("این ردیف وارد تولید شده و قابل حذف نیست؛ می‌توانید کل سفارش را لغو کنید")
    conn.execute("DELETE FROM pieces WHERE line_id = ?", (line_id,))
    conn.execute("DELETE FROM order_lines WHERE id = ?", (line_id,))
    remaining = conn.execute("SELECT COUNT(*) FROM order_lines WHERE order_id = ?", (order_id,)).fetchone()[0]
    if not remaining:
        raise DomainError("سفارش باید حداقل یک ردیف داشته باشد؛ برای حذف کامل، سفارش را لغو کنید")
    log_activity(conn, user_id, "order", "ردیف %d از سفارش %d حذف شد" % (line["line_no"], order["order_no"]),
                 "order", order_id)


def cancel_order(conn, user_id, order_id: int) -> None:
    order = _order_row(conn, order_id)
    if order["cancelled"]:
        return
    if conn.execute("SELECT COUNT(*) FROM pieces WHERE order_id = ? AND status = 'dispatched'",
                    (order_id,)).fetchone()[0]:
        raise DomainError("بخشی از این سفارش ارسال شده و قابل لغو نیست")
    ts = now()
    conn.execute(
        "UPDATE pieces SET status = 'cancelled', current_stage = NULL, updated_at = ?, "
        "cut_batch_id = CASE WHEN cut_batch_id IN (SELECT id FROM cut_batches WHERE status = 'planned') "
        "THEN NULL ELSE cut_batch_id END, "
        "delivery_id = CASE WHEN delivery_id IN (SELECT id FROM deliveries WHERE status = 'planned') "
        "THEN NULL ELSE delivery_id END "
        "WHERE order_id = ? AND status IN ('active', 'ready')", (ts, order_id))
    conn.execute("UPDATE orders SET cancelled = 1, updated_at = ? WHERE id = ?", (ts, order_id))
    log_activity(conn, user_id, "order", "سفارش %d لغو شد" % order["order_no"], "order", order_id)


def _piece_progress(route: str, current: str | None, status: str) -> float:
    if status in ("ready", "dispatched"):
        return 1.0
    steps = route.split(",")
    if current not in steps:
        return 0.0
    return steps.index(current) / float(len(steps))


def _order_rollup(pieces) -> dict:
    """Summary numbers for an order from its pieces (broken ones are replaced, so skipped)."""
    live = [p for p in pieces if p["status"] not in ("broken", "cancelled")]
    total = len(live)
    units = {(p["line_id"], p["unit_no"]) for p in live}
    by_status = {"active": 0, "ready": 0, "dispatched": 0}
    by_stage = {}
    progress = 0.0
    m2 = 0.0
    for p in live:
        by_status[p["status"]] = by_status.get(p["status"], 0) + 1
        if p["status"] == "active":
            by_stage[p["current_stage"]] = by_stage.get(p["current_stage"], 0) + 1
        progress += _piece_progress(p["route"], p["current_stage"], p["status"])
        m2 += area_m2(p["width_mm"], p["height_mm"])
    broken = sum(1 for p in pieces if p["status"] == "broken")
    started = any(p["status"] != "active" or p["current_stage"] != "cutting" for p in live)
    if total == 0:
        state = "cancelled"
    elif by_status["dispatched"] == total:
        state = "dispatched"
    elif by_status["ready"] + by_status["dispatched"] == total:
        state = "ready"
    elif started:
        state = "production"
    else:
        state = "new"
    return {
        "pieces": total,
        "units": len(units),
        "m2": round(m2, 2),
        "active": by_status["active"],
        "ready": by_status["ready"],
        "dispatched": by_status["dispatched"],
        "broken": broken,
        "by_stage": by_stage,
        "progress": round(100.0 * progress / total, 1) if total else 0.0,
        "state": state,
    }


ORDER_STATE_NAMES = {
    "new": "در انتظار برش",
    "production": "در حال تولید",
    "ready": "آماده تحویل",
    "dispatched": "تحویل شده",
    "cancelled": "لغو شده",
}


def list_orders(conn, cfg, status: str = "open", q: str = "", limit: int = 300) -> list:
    where, params = [], []
    q = norm_digits((q or "").strip())
    if q:
        if q.isdigit():
            where.append("(o.order_no = ? OR c.phone LIKE ?)")
            params.extend([int(q), "%" + q + "%"])
        else:
            where.append("c.name LIKE ?")
            params.append("%" + q + "%")
    if status == "cancelled":
        where.append("o.cancelled = 1")
    elif status != "all":
        where.append("o.cancelled = 0")
    sql = ("SELECT o.*, c.name AS customer_name, c.phone AS customer_phone FROM orders o "
           "JOIN customers c ON c.id = o.customer_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY o.order_no DESC LIMIT ?"
    params.append(min(int(limit), 1000) if status in ("all", "dispatched", "cancelled") else 2000)
    orders = conn.execute(sql, params).fetchall()
    if not orders:
        return []
    ids = [o["id"] for o in orders]
    pieces_by_order = {i: [] for i in ids}
    for chunk_start in range(0, len(ids), 500):
        chunk = ids[chunk_start:chunk_start + 500]
        rows = conn.execute(
            "SELECT order_id, line_id, unit_no, status, route, current_stage, width_mm, height_mm "
            "FROM pieces WHERE order_id IN (%s)" % ",".join("?" * len(chunk)), chunk).fetchall()
        for r in rows:
            pieces_by_order[r["order_id"]].append(r)
    today = local_today(cfg)
    out = []
    for o in orders:
        roll = _order_rollup(pieces_by_order[o["id"]])
        if o["cancelled"]:
            roll["state"] = "cancelled"
        late = bool(o["due_date"] and o["due_date"] < today and roll["state"] in ("new", "production"))
        item = {
            "id": o["id"], "order_no": o["order_no"], "customer_id": o["customer_id"],
            "customer_name": o["customer_name"], "customer_phone": o["customer_phone"],
            "due_date": o["due_date"], "priority": o["priority"], "notes": o["notes"],
            "created_at": o["created_at"], "late": late,
            "state_name": ORDER_STATE_NAMES[roll["state"]], **roll,
        }
        out.append(item)
    if status == "open":
        out = [o for o in out if o["state"] in ("new", "production", "ready")]
    elif status in ("new", "production", "ready", "dispatched"):
        out = [o for o in out if o["state"] == status]
    elif status == "late":
        out = [o for o in out if o["late"]]
    if status in ("open", "new", "production", "ready", "late"):
        out.sort(key=lambda o: (-o["priority"], not o["late"], o["due_date"] or "9999", o["order_no"]))
    return out[:limit]


def order_detail(conn, cfg, order_id: int) -> dict:
    o = conn.execute(
        "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone, c.address AS customer_address, "
        "u.full_name AS created_by_name FROM orders o JOIN customers c ON c.id = o.customer_id "
        "LEFT JOIN users u ON u.id = o.created_by WHERE o.id = ?", (order_id,)).fetchone()
    if o is None:
        raise NotFound("سفارش پیدا نشد")
    lines = conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY line_no", (order_id,)).fetchall()
    pieces = conn.execute("SELECT * FROM pieces WHERE order_id = ? ORDER BY unit_no, pane, id",
                          (order_id,)).fetchall()
    roll = _order_rollup(pieces)
    if o["cancelled"]:
        roll["state"] = "cancelled"
    today = local_today(cfg)
    by_line = {}
    for p in pieces:
        d = piece_dict(p)
        d["progress"] = round(100 * _piece_progress(p["route"], p["current_stage"], p["status"]))
        by_line.setdefault(p["line_id"], []).append(d)
    line_out = []
    for l in lines:
        ld = {k: l[k] for k in l.keys()}
        ld["pieces"] = by_line.get(l["id"], [])
        ld["route"] = build_route(l["edging"], l["holes"], l["a_tempered"], l["kind"] == "double",
                                  l["laminated"], enabled_stages(conn))
        line_out.append(ld)
    events = conn.execute(
        "SELECT e.at, e.action, e.stage, e.note, p.code, u.full_name AS user_name FROM piece_events e "
        "JOIN pieces p ON p.id = e.piece_id LEFT JOIN users u ON u.id = e.user_id "
        "WHERE p.order_id = ? AND e.action <> 'created' AND e.undone = 0 ORDER BY e.id DESC LIMIT 80",
        (order_id,)).fetchall()
    deliveries = conn.execute(
        "SELECT DISTINCT d.id, d.delivery_no, d.status, d.vehicle, d.dispatched_at FROM deliveries d "
        "JOIN pieces p ON p.delivery_id = d.id WHERE p.order_id = ? ORDER BY d.id DESC", (order_id,)).fetchall()
    return {
        "id": o["id"], "order_no": o["order_no"], "customer_id": o["customer_id"],
        "customer_name": o["customer_name"], "customer_phone": o["customer_phone"],
        "customer_address": o["customer_address"], "due_date": o["due_date"], "priority": o["priority"],
        "notes": o["notes"], "cancelled": o["cancelled"], "created_at": o["created_at"],
        "created_by_name": o["created_by_name"],
        "late": bool(o["due_date"] and o["due_date"] < today and roll["state"] in ("new", "production")),
        "state_name": ORDER_STATE_NAMES[roll["state"]],
        "lines": line_out,
        "events": [{"at": e["at"], "action": e["action"], "stage": e["stage"],
                    "stage_name": STAGE_NAMES.get(e["stage"]), "note": e["note"], "code": e["code"],
                    "user": e["user_name"]} for e in events],
        "deliveries": [dict(d) for d in deliveries],
        **roll,
    }


# --------------------------------------------------------------------------- #
# Scanning: completing stages, breakage, undo
# --------------------------------------------------------------------------- #


def complete_stage(conn, user_id, piece_row, stage: str, note: str | None = None, grp: str | None = None) -> dict:
    if stage not in STAGE_NAMES:
        raise DomainError("ایستگاه نامعتبر است")
    p = piece_row
    code = p["code"]
    if p["status"] == "cancelled" or p["order_cancelled"]:
        raise DomainError("قطعه %s مربوط به سفارش لغوشده است — آن را کنار بگذارید" % code)
    if p["status"] == "broken":
        repl = conn.execute("SELECT code FROM pieces WHERE remake_of = ? ORDER BY id DESC LIMIT 1",
                            (p["id"],)).fetchone()
        raise DomainError("قطعه %s شکسته ثبت شده است%s" % (
            code, (" — قطعه جایگزین: %s" % repl["code"]) if repl else ""))
    route = p["route"].split(",")
    if stage not in route:
        raise DomainError("مرحله «%s» در مسیر قطعه %s نیست. مسیر: %s" % (
            STAGE_NAMES[stage], code, " ← ".join(STAGE_NAMES[s] for s in route)))
    if p["status"] in ("ready", "dispatched"):
        return {"result": "already", "message": "قطعه %s قبلاً %s" % (
            code, "آماده تحویل شده" if p["status"] == "ready" else "ارسال شده"), "auto": []}
    cur_idx = route.index(p["current_stage"])
    idx = route.index(stage)
    if idx < cur_idx:
        return {"result": "already", "message": "مرحله «%s» برای %s قبلاً ثبت شده؛ مرحله فعلی: %s" % (
            STAGE_NAMES[stage], code, STAGE_NAMES[route[cur_idx]]), "auto": []}

    # Double glazing / laminate: both panes must reach that stage together.
    partner = None
    if stage in PAIR_STAGES and p["pane"]:
        partner = _partner(conn, p)
        if partner is None or partner["status"] in ("broken", "cancelled"):
            raise DomainError("شیشه جفت این %s موجود نیست (شکسته یا لغو) — منتظر قطعه جایگزین بمانید" % STAGE_NAMES[stage])
        if partner["status"] == "active" and partner["current_stage"] != stage:
            raise DomainError("شیشه جفت (%s) هنوز به %s نرسیده — مرحله فعلی آن: %s" % (
                partner["code"], STAGE_NAMES[stage], STAGE_NAMES.get(partner["current_stage"], "-")))

    grp = grp or new_grp()
    ts = now()
    skipped = route[cur_idx:idx]
    for s in skipped:
        conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                     "VALUES (?, ?, ?, 'auto', ?, ?, ?)",
                     (p["id"], grp, s, user_id, ts, "ثبت خودکار هنگام اسکن در %s" % STAGE_NAMES[stage]))
    conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                 "VALUES (?, ?, ?, 'done', ?, ?, ?)", (p["id"], grp, stage, user_id, ts, note))
    next_stage = route[idx + 1] if idx + 1 < len(route) else None
    status = "active" if next_stage else "ready"
    conn.execute("UPDATE pieces SET current_stage = ?, status = ?, updated_at = ? WHERE id = ?",
                 (next_stage, status, ts, p["id"]))
    if partner is not None and partner["status"] == "active":
        conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                     "VALUES (?, ?, ?, 'done', ?, ?, ?)",
                     (partner["id"], grp, stage, user_id, ts, "%s همراه %s" % (STAGE_NAMES[stage], code)))
        conn.execute("UPDATE pieces SET current_stage = NULL, status = 'ready', updated_at = ? WHERE id = ?",
                     (ts, partner["id"]))
    return {
        "result": "ready" if status == "ready" else "done",
        "message": ("قطعه %s آماده تحویل شد" % code) if status == "ready" else
                   ("%s ثبت شد — مرحله بعد: %s" % (STAGE_NAMES[stage], STAGE_NAMES[next_stage])),
        "auto": [{"stage": s, "name": STAGE_NAMES[s]} for s in skipped],
        "next_stage": next_stage,
    }


def scan(conn, user_id, raw_code: str, stage: str) -> dict:
    row = resolve_piece(conn, raw_code)
    result = complete_stage(conn, user_id, row, stage)
    result["piece"] = piece_view(conn, row["id"])
    return result


def _remake_code(conn, piece_row) -> str:
    base = re.sub(r"R\d+$", "", piece_row["code"])
    n = 1
    while conn.execute("SELECT 1 FROM pieces WHERE code = ?", ("%sR%d" % (base, n),)).fetchone():
        n += 1
    return "%sR%d" % (base, n)


def mark_broken(conn, user_id, piece_row, stage: str | None, reason: str | None, remake: bool = True,
                grp: str | None = None) -> dict:
    p = piece_row
    if p["status"] not in ("active", "ready"):
        raise DomainError("قطعه %s در وضعیت «%s» است و نمی‌توان شکستگی ثبت کرد" % (
            p["code"], PIECE_STATUS[p["status"]]))
    route = p["route"].split(",")
    stage = stage if stage in STAGE_NAMES else (p["current_stage"] or route[-1])
    reason = _clean_text(reason, "علت", 200) or "شکستگی"
    grp = grp or new_grp()
    ts = now()
    conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                 "VALUES (?, ?, ?, 'broken', ?, ?, ?)", (p["id"], grp, stage, user_id, ts, reason))
    conn.execute("UPDATE pieces SET status = 'broken', current_stage = NULL, updated_at = ?, "
                 "delivery_id = CASE WHEN delivery_id IN (SELECT id FROM deliveries WHERE status = 'planned') "
                 "THEN NULL ELSE delivery_id END WHERE id = ?", (ts, p["id"]))
    conn.execute("UPDATE furnace_load_items SET state = 'broken' WHERE piece_id = ? AND state = 'in'", (p["id"],))
    new_id = None
    if remake and not p["order_cancelled"]:
        code = _remake_code(conn, p)
        cur = conn.execute(
            "INSERT INTO pieces(code, order_id, line_id, unit_no, pane, thickness, glass_type, tempered, width_mm, "
            "height_mm, route, current_stage, status, remake_of, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (code, p["order_id"], p["line_id"], p["unit_no"], p["pane"], p["thickness"], p["glass_type"],
             p["tempered"], p["width_mm"], p["height_mm"], p["route"], route[0], p["id"], ts, ts))
        new_id = cur.lastrowid
        conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                     "VALUES (?, ?, NULL, 'created', ?, ?, ?)",
                     (new_id, grp, user_id, ts, "جایگزین قطعه شکسته %s" % p["code"]))
        queue_new_piece_labels(conn, user_id, [new_id], "جایگزین قطعه شکسته %s" % p["code"], "remake", new_id)
    log_activity(conn, user_id, "broken", "شکستگی %s در %s (سفارش %d، %s)%s" % (
        p["code"], STAGE_NAMES.get(stage, stage), p["order_no"], reason,
        " — جایگزین در صف برش" if new_id else ""), "order", p["order_id"])
    return {"piece": piece_view(conn, p["id"]), "remake": piece_view(conn, new_id) if new_id else None}


def undo_last(conn, user, piece_row) -> dict:
    """Undo the latest stage completion of a piece (and of its double-glazing partner if done together)."""
    p = piece_row
    if p["status"] in ("dispatched", "broken", "cancelled"):
        raise DomainError("برای قطعه در وضعیت «%s» بازگردانی ممکن نیست" % PIECE_STATUS[p["status"]])
    last = conn.execute(
        "SELECT grp, user_id, at FROM piece_events WHERE piece_id = ? AND action IN ('done', 'auto') "
        "AND undone = 0 ORDER BY id DESC LIMIT 1", (p["id"],)).fetchone()
    if last is None:
        raise DomainError("مرحله‌ای برای بازگردانی وجود ندارد")
    if user["role"] == "floor":
        age = datetime.now(timezone.utc) - datetime.strptime(last["at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
        if last["user_id"] != user["id"] or age > timedelta(minutes=30):
            raise Forbidden("فقط ثبت‌های خودتان در ۳۰ دقیقه اخیر را می‌توانید بازگردانید؛ به دفتر اطلاع دهید")
    rows = conn.execute("SELECT * FROM piece_events WHERE grp = ? AND action IN ('done', 'auto') AND undone = 0",
                        (last["grp"],)).fetchall()
    ts = now()
    touched = {}
    for e in rows:
        touched.setdefault(e["piece_id"], []).append(e["stage"])
    for pid, stages in touched.items():
        pr = conn.execute("SELECT * FROM pieces WHERE id = ?", (pid,)).fetchone()
        if pr["status"] not in ("active", "ready"):
            raise DomainError("قطعه %s تغییر کرده و قابل بازگردانی نیست" % pr["code"])
        route = pr["route"].split(",")
        first = min(stages, key=route.index)
        conn.execute("UPDATE pieces SET current_stage = ?, status = 'active', updated_at = ? WHERE id = ?",
                     (first, ts, pid))
        if first == "tempering":
            conn.execute("UPDATE furnace_load_items SET state = 'in' WHERE piece_id = ? AND state = 'out' AND "
                         "load_id IN (SELECT id FROM furnace_loads WHERE status <> 'closed')", (pid,))
        if first == "cutting" and pr["cut_batch_id"]:
            conn.execute("UPDATE cut_batches SET status = 'planned' WHERE id = ? AND status = 'cut'",
                         (pr["cut_batch_id"],))
        conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                     "VALUES (?, ?, ?, 'undo', ?, ?, ?)",
                     (pid, new_grp(), first, user["id"], ts, "بازگردانی به %s" % STAGE_NAMES[first]))
    conn.execute("UPDATE piece_events SET undone = 1 WHERE grp = ? AND action IN ('done', 'auto')", (last["grp"],))
    return {"piece": piece_view(conn, p["id"])}


# --------------------------------------------------------------------------- #
# Cutting batches
# --------------------------------------------------------------------------- #


def cutting_queue(conn) -> list:
    rows = conn.execute(
        PIECE_SELECT + " WHERE p.status = 'active' AND p.current_stage = 'cutting' AND p.cut_batch_id IS NULL "
        "AND o.cancelled = 0 ORDER BY o.priority DESC, (o.due_date IS NULL), o.due_date, o.order_no, p.id"
    ).fetchall()
    groups = {}
    for r in rows:
        key = (r["thickness"], r["glass_type"])
        g = groups.setdefault(key, {"thickness": r["thickness"], "glass_type": r["glass_type"], "pieces": [],
                                    "m2": 0.0, "earliest_due": None, "urgent": 0, "remakes": 0})
        d = piece_dict(r)
        g["pieces"].append(d)
        g["m2"] += d["area_m2"]
        if r["due_date"] and (g["earliest_due"] is None or r["due_date"] < g["earliest_due"]):
            g["earliest_due"] = r["due_date"]
        g["urgent"] += 1 if r["priority"] else 0
        g["remakes"] += 1 if r["remake_of"] else 0
    out = list(groups.values())
    for g in out:
        g["m2"] = round(g["m2"], 2)
        g["count"] = len(g["pieces"])
    out.sort(key=lambda g: (-g["urgent"], g["earliest_due"] or "9999", -g["m2"]))
    return out


def create_batch(conn, user_id, piece_ids, cfg, notes=None) -> int:
    if not isinstance(piece_ids, list) or not piece_ids:
        raise DomainError("قطعه‌ای انتخاب نشده است")
    ids = [int(i) for i in piece_ids]
    rows = conn.execute(
        PIECE_SELECT + " WHERE p.id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    if len(rows) != len(set(ids)):
        raise DomainError("برخی قطعه‌ها پیدا نشدند؛ صفحه را تازه کنید")
    materials = {(r["thickness"], r["glass_type"]) for r in rows}
    if len(materials) != 1:
        raise DomainError("همه قطعه‌های یک برنامه برش باید هم‌ضخامت و هم‌نوع باشند")
    for r in rows:
        if r["status"] != "active" or r["current_stage"] != "cutting" or r["cut_batch_id"]:
            raise DomainError("قطعه %s دیگر در صف برش نیست؛ صفحه را تازه کنید" % r["code"])
    thickness, gtype = materials.pop()
    est = packing.estimate_sheets(
        [{"id": r["id"], "code": r["code"], "w": r["width_mm"], "h": r["height_mm"]} for r in rows],
        cfg.sheet_width_mm, cfg.sheet_height_mm, cfg.sheet_trim_mm, cfg.kerf_mm)
    last = conn.execute("SELECT MAX(batch_no) FROM cut_batches").fetchone()[0]
    batch_no = (last or 0) + 1
    cur = conn.execute(
        "INSERT INTO cut_batches(batch_no, thickness, glass_type, status, est_sheets, est_yield, notes, "
        "created_by, created_at) VALUES (?, ?, ?, 'planned', ?, ?, ?, ?, ?)",
        (batch_no, thickness, gtype, est["count"], est["yield_pct"], _clean_text(notes, "توضیحات", 300),
         user_id, now()))
    batch_id = cur.lastrowid
    conn.execute("UPDATE pieces SET cut_batch_id = ?, updated_at = ? WHERE id IN (%s)" % ",".join("?" * len(ids)),
                 [batch_id, now()] + ids)
    log_activity(conn, user_id, "cutting", "برنامه برش %d: %d قطعه %d میل %s (حدود %d شیت)" % (
        batch_no, len(ids), thickness, gtype, est["count"]), "batch", batch_id)
    return batch_id


def list_batches(conn, status: str = "planned", limit: int = 100) -> list:
    where = "" if status == "all" else "WHERE b.status = ?"
    params = [] if status == "all" else [status]
    rows = conn.execute(
        "SELECT b.*, u.full_name AS created_by_name, "
        "(SELECT COUNT(*) FROM pieces p WHERE p.cut_batch_id = b.id) AS piece_count, "
        "(SELECT COALESCE(SUM(p.width_mm * p.height_mm), 0) FROM pieces p WHERE p.cut_batch_id = b.id) AS area "
        "FROM cut_batches b LEFT JOIN users u ON u.id = b.created_by %s ORDER BY b.id DESC LIMIT ?" % where,
        params + [limit]).fetchall()
    return [dict(r, m2=round(r["area"] / 1e6, 2)) for r in rows]


def batch_detail(conn, cfg, batch_id: int) -> dict:
    b = conn.execute("SELECT b.*, u.full_name AS created_by_name FROM cut_batches b "
                     "LEFT JOIN users u ON u.id = b.created_by WHERE b.id = ?", (batch_id,)).fetchone()
    if b is None:
        raise NotFound("برنامه برش پیدا نشد")
    rows = conn.execute(PIECE_SELECT + " WHERE p.cut_batch_id = ? ORDER BY p.width_mm * p.height_mm DESC, p.id",
                        (batch_id,)).fetchall()
    pieces = [piece_dict(r) for r in rows]
    est = packing.estimate_sheets(
        [{"id": p["id"], "code": p["code"], "w": p["width_mm"], "h": p["height_mm"]}
         for p in pieces if p["status"] not in ("cancelled", "broken")],
        cfg.sheet_width_mm, cfg.sheet_height_mm, cfg.sheet_trim_mm, cfg.kerf_mm)
    # Same sizes grouped: this is what the operator types into the cutting machine.
    sizes = {}
    for p in pieces:
        if p["status"] == "cancelled":
            continue
        w, h = sorted((p["width_mm"], p["height_mm"]), reverse=True)
        s = sizes.setdefault((w, h), {"w": w, "h": h, "qty": 0, "codes": [], "customers": set()})
        s["qty"] += 1
        s["codes"].append(p["code"])
        s["customers"].add(p["customer_name"])
    size_rows = sorted(sizes.values(), key=lambda s: (-s["w"], -s["h"]))
    for s in size_rows:
        s["customers"] = sorted(s["customers"])
    offcuts = conn.execute(
        "SELECT * FROM offcuts WHERE status = 'available' AND thickness = ? AND glass_type = ? "
        "ORDER BY width_mm * height_mm", (b["thickness"], b["glass_type"])).fetchall()
    suggestions = []
    taken = set()
    for oc in offcuts:
        best = None
        for p in pieces:
            if p["id"] in taken or p["status"] != "active" or p["current_stage"] != "cutting":
                continue
            if packing.fits(p["width_mm"], p["height_mm"], oc["width_mm"], oc["height_mm"]):
                use = (p["width_mm"] * p["height_mm"]) / float(oc["width_mm"] * oc["height_mm"])
                if best is None or use > best[0]:
                    best = (use, p)
        if best:
            taken.add(best[1]["id"])
            suggestions.append({"offcut": dict(oc), "piece_code": best[1]["code"], "piece_id": best[1]["id"],
                                "use_pct": round(best[0] * 100)})
    return {**dict(b), "pieces": pieces, "estimate": est, "sizes": size_rows,
            "offcut_suggestions": suggestions,
            "m2": round(sum(p["area_m2"] for p in pieces if p["status"] != "cancelled"), 2)}


def batch_add_pieces(conn, user_id, batch_id: int, piece_ids, cfg) -> int:
    b = conn.execute("SELECT * FROM cut_batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None:
        raise NotFound("برنامه برش پیدا نشد")
    if b["status"] != "planned":
        raise DomainError("فقط به برنامه‌های برش‌نخورده می‌توان قطعه اضافه کرد")
    ids = [int(i) for i in (piece_ids or [])]
    if not ids:
        raise DomainError("قطعه‌ای انتخاب نشده است")
    rows = conn.execute("SELECT * FROM pieces WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    for r in rows:
        if r["status"] != "active" or r["current_stage"] != "cutting" or r["cut_batch_id"]:
            raise DomainError("قطعه %s دیگر در صف برش نیست" % r["code"])
        if r["thickness"] != b["thickness"] or r["glass_type"] != b["glass_type"]:
            raise DomainError("قطعه %s شیشه متفاوتی دارد" % r["code"])
    conn.execute("UPDATE pieces SET cut_batch_id = ?, updated_at = ? WHERE id IN (%s)" % ",".join("?" * len(ids)),
                 [batch_id, now()] + ids)
    allp = conn.execute("SELECT id, code, width_mm AS w, height_mm AS h FROM pieces WHERE cut_batch_id = ? AND status = 'active'",
                        (batch_id,)).fetchall()
    est = packing.estimate_sheets([dict(r) for r in allp], cfg.sheet_width_mm, cfg.sheet_height_mm, cfg.sheet_trim_mm, cfg.kerf_mm)
    conn.execute("UPDATE cut_batches SET est_sheets = ?, est_yield = ? WHERE id = ?", (est["count"], est["yield_pct"], batch_id))
    log_activity(conn, user_id, "cutting", "%d قطعه برای پر کردن شیت به برنامه برش %d اضافه شد (بازده %s٪)" % (
        len(ids), b["batch_no"], est["yield_pct"]), "batch", batch_id)
    return len(ids)


def mark_batch_cut(conn, user_id, batch_id: int, broken_ids=None) -> dict:
    b = conn.execute("SELECT * FROM cut_batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None:
        raise NotFound("برنامه برش پیدا نشد")
    if b["status"] != "planned":
        raise DomainError("این برنامه برش قبلاً «%s» شده است" % ("برش‌خورده" if b["status"] == "cut" else "لغو"))
    broken = {int(i) for i in (broken_ids or [])}
    rows = conn.execute(PIECE_SELECT + " WHERE p.cut_batch_id = ?", (batch_id,)).fetchall()
    grp = new_grp()
    done = br = 0
    for r in rows:
        if r["status"] != "active" or r["current_stage"] != "cutting":
            continue
        if r["id"] in broken:
            mark_broken(conn, user_id, r, "cutting", "شکست هنگام برش", True, grp)
            br += 1
        else:
            complete_stage(conn, user_id, r, "cutting", "برنامه برش %d" % b["batch_no"], grp)
            done += 1
    conn.execute("UPDATE cut_batches SET status = 'cut', cut_at = ? WHERE id = ?", (now(), batch_id))
    log_activity(conn, user_id, "cutting", "برنامه برش %d انجام شد: %d قطعه%s" % (
        b["batch_no"], done, (" (%d شکسته)" % br) if br else ""), "batch", batch_id)
    return {"done": done, "broken": br}


def cancel_batch(conn, user_id, batch_id: int) -> None:
    b = conn.execute("SELECT * FROM cut_batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None:
        raise NotFound("برنامه برش پیدا نشد")
    if b["status"] != "planned":
        raise DomainError("فقط برنامه‌های برش‌نخورده قابل لغو هستند")
    conn.execute("UPDATE pieces SET cut_batch_id = NULL, updated_at = ? WHERE cut_batch_id = ? AND "
                 "status = 'active' AND current_stage = 'cutting'", (now(), batch_id))
    conn.execute("UPDATE cut_batches SET status = 'cancelled' WHERE id = ?", (batch_id,))
    log_activity(conn, user_id, "cutting", "برنامه برش %d لغو شد" % b["batch_no"], "batch", batch_id)


# --------------------------------------------------------------------------- #
# Tempering furnace
# --------------------------------------------------------------------------- #


def _load_row(conn, load_id: int):
    row = conn.execute("SELECT * FROM furnace_loads WHERE id = ?", (load_id,)).fetchone()
    if row is None:
        raise NotFound("بار کوره پیدا نشد")
    return row


def open_load(conn, user_id, notes=None) -> int:
    last = conn.execute("SELECT MAX(load_no) FROM furnace_loads").fetchone()[0]
    cur = conn.execute("INSERT INTO furnace_loads(load_no, status, notes, created_by, started_at) "
                       "VALUES (?, 'loading', ?, ?, ?)",
                       ((last or 0) + 1, _clean_text(notes, "توضیحات", 300), user_id, now()))
    return cur.lastrowid


def load_add(conn, user_id, load_id: int, raw_code: str) -> dict:
    load = _load_row(conn, load_id)
    if load["status"] == "closed":
        raise DomainError("این بار کوره بسته شده است")
    p = resolve_piece(conn, raw_code)
    if p["status"] != "active":
        raise DomainError("قطعه %s در وضعیت «%s» است" % (p["code"], PIECE_STATUS[p["status"]]))
    route = p["route"].split(",")
    if "tempering" not in route:
        raise DomainError("قطعه %s سکوریت نمی‌شود و نباید وارد کوره شود" % p["code"])
    if route.index(p["current_stage"]) > route.index("tempering"):
        raise DomainError("قطعه %s قبلاً از کوره خارج شده است" % p["code"])
    existing = conn.execute("SELECT load_id FROM furnace_load_items i JOIN furnace_loads l ON l.id = i.load_id "
                            "WHERE i.piece_id = ? AND i.state = 'in' AND l.status <> 'closed'",
                            (p["id"],)).fetchone()
    if existing:
        if existing["load_id"] == load_id:
            return {"result": "already", "message": "قطعه %s قبلاً در این بار ثبت شده" % p["code"],
                    "piece": piece_view(conn, p["id"])}
        raise DomainError("قطعه %s در بار دیگری از کوره ثبت شده است" % p["code"])
    auto = []
    if p["current_stage"] != "tempering":
        grp = new_grp()
        ts = now()
        for s in route[route.index(p["current_stage"]):route.index("tempering")]:
            conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                         "VALUES (?, ?, ?, 'auto', ?, ?, 'ثبت خودکار هنگام ورود به کوره')",
                         (p["id"], grp, s, user_id, ts))
            auto.append({"stage": s, "name": STAGE_NAMES[s]})
        conn.execute("UPDATE pieces SET current_stage = 'tempering', updated_at = ? WHERE id = ?", (ts, p["id"]))
    conn.execute("INSERT OR REPLACE INTO furnace_load_items(load_id, piece_id, state, added_at) "
                 "VALUES (?, ?, 'in', ?)", (load_id, p["id"], now()))
    conn.execute("UPDATE pieces SET furnace_load_id = ? WHERE id = ?", (load_id, p["id"]))
    return {"result": "done", "message": "قطعه %s وارد بار %d شد" % (p["code"], load["load_no"]), "auto": auto,
            "piece": piece_view(conn, p["id"])}


def load_remove(conn, user_id, load_id: int, piece_id: int) -> None:
    load = _load_row(conn, load_id)
    if load["status"] != "loading":
        raise DomainError("فقط در مرحله بارگذاری می‌توان قطعه را از بار خارج کرد")
    conn.execute("DELETE FROM furnace_load_items WHERE load_id = ? AND piece_id = ? AND state = 'in'",
                 (load_id, piece_id))
    conn.execute("UPDATE pieces SET furnace_load_id = NULL WHERE id = ? AND furnace_load_id = ?",
                 (piece_id, load_id))


def fire_load(conn, user_id, load_id: int) -> None:
    load = _load_row(conn, load_id)
    if load["status"] != "loading":
        raise DomainError("این بار در حال پخت یا بسته است")
    n = conn.execute("SELECT COUNT(*) FROM furnace_load_items WHERE load_id = ?", (load_id,)).fetchone()[0]
    if not n:
        raise DomainError("بار خالی است؛ ابتدا قطعه‌ها را اسکن کنید")
    conn.execute("UPDATE furnace_loads SET status = 'firing', fired_at = ? WHERE id = ?", (now(), load_id))


def load_unload(conn, user_id, load_id: int, raw_code: str) -> dict:
    load = _load_row(conn, load_id)
    if load["status"] == "closed":
        raise DomainError("این بار کوره بسته شده است")
    p = resolve_piece(conn, raw_code)
    item = conn.execute("SELECT * FROM furnace_load_items WHERE load_id = ? AND piece_id = ?",
                        (load_id, p["id"])).fetchone()
    if item and item["state"] == "out":
        return {"result": "already", "message": "خروج قطعه %s قبلاً ثبت شده" % p["code"],
                "piece": piece_view(conn, p["id"])}
    note = None
    if item is None:
        # Worker forgot to scan it in: accept it, but record it.
        load_add(conn, user_id, load_id, raw_code)
        p = resolve_piece(conn, raw_code)
        note = "ورود به کوره اسکن نشده بود"
    if load["status"] == "loading":
        conn.execute("UPDATE furnace_loads SET status = 'firing', fired_at = ? WHERE id = ?", (now(), load_id))
    res = complete_stage(conn, user_id, p, "tempering", note or ("بار کوره %d" % load["load_no"]))
    conn.execute("UPDATE furnace_load_items SET state = 'out' WHERE load_id = ? AND piece_id = ?", (load_id, p["id"]))
    res["piece"] = piece_view(conn, p["id"])
    if note:
        res["message"] += " (%s)" % note
    return res


def close_load(conn, user_id, load_id: int, confirm: bool = False) -> dict:
    load = _load_row(conn, load_id)
    if load["status"] == "closed":
        raise DomainError("این بار قبلاً بسته شده است")
    missing = conn.execute(
        PIECE_SELECT + " JOIN furnace_load_items i ON i.piece_id = p.id WHERE i.load_id = ? AND i.state = 'in'",
        (load_id,)).fetchall()
    if missing and not confirm:
        return {"closed": False, "missing": [piece_dict(r) for r in missing]}
    grp = new_grp()
    for r in missing:
        mark_broken(conn, user_id, r, "tempering", "شکست در کوره (خروج ثبت نشد)", True, grp)
    conn.execute("UPDATE furnace_loads SET status = 'closed', closed_at = ? WHERE id = ?", (now(), load_id))
    total = conn.execute("SELECT COUNT(*) FROM furnace_load_items WHERE load_id = ?", (load_id,)).fetchone()[0]
    log_activity(conn, user_id, "furnace", "بار کوره %d بسته شد: %d قطعه، %d شکسته" % (
        load["load_no"], total, len(missing)), "load", load_id)
    return {"closed": True, "broken": len(missing)}


def list_loads(conn, limit: int = 30) -> list:
    rows = conn.execute(
        "SELECT l.*, "
        "(SELECT COUNT(*) FROM furnace_load_items i WHERE i.load_id = l.id) AS total, "
        "(SELECT COUNT(*) FROM furnace_load_items i WHERE i.load_id = l.id AND i.state = 'out') AS out_count, "
        "(SELECT COUNT(*) FROM furnace_load_items i WHERE i.load_id = l.id AND i.state = 'broken') AS broken, "
        "(SELECT COALESCE(SUM(p.width_mm * p.height_mm), 0) FROM furnace_load_items i JOIN pieces p "
        " ON p.id = i.piece_id WHERE i.load_id = l.id) AS area "
        "FROM furnace_loads l ORDER BY CASE WHEN l.status = 'closed' THEN 1 ELSE 0 END, l.id DESC LIMIT ?",
        (limit,)).fetchall()
    return [dict(r, m2=round(r["area"] / 1e6, 2)) for r in rows]


def load_detail(conn, load_id: int) -> dict:
    load = _load_row(conn, load_id)
    items = conn.execute(
        PIECE_SELECT + ", furnace_load_items i WHERE i.piece_id = p.id AND i.load_id = ? ORDER BY i.added_at",
        (load_id,)).fetchall()
    states = {r["piece_id"]: r["state"] for r in conn.execute(
        "SELECT piece_id, state FROM furnace_load_items WHERE load_id = ?", (load_id,))}
    pieces = []
    for r in items:
        d = piece_dict(r)
        d["load_state"] = states.get(r["id"])
        pieces.append(d)
    waiting = conn.execute(
        PIECE_SELECT + " WHERE p.status = 'active' AND p.current_stage IN ('tempering', 'washing') AND o.cancelled = 0 "
        "AND p.id NOT IN (SELECT piece_id FROM furnace_load_items i JOIN furnace_loads l ON l.id = i.load_id "
        "WHERE l.status <> 'closed') ORDER BY o.priority DESC, (o.due_date IS NULL), o.due_date LIMIT 200").fetchall()
    return {**dict(load), "pieces": pieces,
            "m2": round(sum(p["area_m2"] for p in pieces), 2),
            "waiting": [piece_dict(r) for r in waiting]}


# --------------------------------------------------------------------------- #
# Dispatch and truck loading
# --------------------------------------------------------------------------- #


def ready_for_dispatch(conn, cfg) -> list:
    rows = conn.execute(
        PIECE_SELECT + " WHERE p.status = 'ready' AND p.delivery_id IS NULL AND o.cancelled = 0 "
        "ORDER BY (o.due_date IS NULL), o.due_date, o.order_no").fetchall()
    orders = {}
    for r in rows:
        o = orders.setdefault(r["order_id"], {
            "order_id": r["order_id"], "order_no": r["order_no"], "customer_name": r["customer_name"],
            "customer_phone": r["customer_phone"], "due_date": r["due_date"], "pieces": 0, "units": set(),
            "m2": 0.0, "kg": 0.0})
        o["pieces"] += 1
        o["units"].add((r["line_id"], r["unit_no"]))
        o["m2"] += area_m2(r["width_mm"], r["height_mm"])
        o["kg"] += area_m2(r["width_mm"], r["height_mm"]) * r["thickness"] * cfg.glass_kg_per_m2_mm
    out = []
    for o in orders.values():
        total = conn.execute("SELECT COUNT(*) FROM pieces WHERE order_id = ? AND status IN "
                             "('active', 'ready', 'dispatched')", (o["order_id"],)).fetchone()[0]
        o.update(units=len(o["units"]), m2=round(o["m2"], 2), kg=round(o["kg"]), order_pieces=total,
                 complete=(o["pieces"] == total - conn.execute(
                     "SELECT COUNT(*) FROM pieces WHERE order_id = ? AND status = 'dispatched'",
                     (o["order_id"],)).fetchone()[0]))
        out.append(o)
    return out


def create_delivery(conn, user_id, data: dict) -> int:
    order_ids = data.get("order_ids") or []
    if not isinstance(order_ids, list) or not order_ids:
        raise DomainError("حداقل یک سفارش برای بارگیری انتخاب کنید")
    order_ids = [int(i) for i in order_ids]
    if len(set(order_ids)) != len(order_ids):
        raise DomainError("سفارش تکراری در لیست است")
    last = conn.execute("SELECT MAX(delivery_no) FROM deliveries").fetchone()[0]
    cap = data.get("capacity_kg")
    cur = conn.execute(
        "INSERT INTO deliveries(delivery_no, vehicle, driver, capacity_kg, notes, status, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'planned', ?, ?)",
        ((last or 0) + 1, _clean_text(data.get("vehicle"), "خودرو", 80), _clean_text(data.get("driver"), "راننده", 80),
         _int(cap, "ظرفیت", 0, 100000) if cap not in (None, "") else None,
         _clean_text(data.get("notes"), "توضیحات", 300), user_id, now()))
    delivery_id = cur.lastrowid
    total = 0
    for stop, oid in enumerate(order_ids, 1):
        n = conn.execute("UPDATE pieces SET delivery_id = ?, updated_at = ? WHERE order_id = ? AND status = 'ready' "
                         "AND delivery_id IS NULL", (delivery_id, now(), oid)).rowcount
        if not n:
            raise DomainError("سفارش انتخاب‌شده قطعه آماده ندارد؛ صفحه را تازه کنید")
        total += n
        conn.execute("INSERT INTO delivery_stops(delivery_id, order_id, stop_no) VALUES (?, ?, ?)",
                     (delivery_id, oid, stop))
    log_activity(conn, user_id, "dispatch", "بارگیری %d برنامه‌ریزی شد: %d قطعه از %d سفارش" % (
        (last or 0) + 1, total, len(order_ids)), "delivery", delivery_id)
    return delivery_id


def delivery_detail(conn, cfg, delivery_id: int) -> dict:
    d = conn.execute("SELECT d.*, u.full_name AS created_by_name FROM deliveries d LEFT JOIN users u "
                     "ON u.id = d.created_by WHERE d.id = ?", (delivery_id,)).fetchone()
    if d is None:
        raise NotFound("بارگیری پیدا نشد")
    stops = conn.execute("SELECT s.stop_no, o.id AS order_id, o.order_no, c.name AS customer_name, "
                         "c.phone AS customer_phone, c.address FROM delivery_stops s JOIN orders o ON o.id = s.order_id "
                         "JOIN customers c ON c.id = o.customer_id WHERE s.delivery_id = ? ORDER BY s.stop_no",
                         (delivery_id,)).fetchall()
    stop_of = {s["order_id"]: s["stop_no"] for s in stops}
    rows = conn.execute(PIECE_SELECT + " WHERE p.delivery_id = ?", (delivery_id,)).fetchall()
    units = {}
    for r in rows:
        key = (r["line_id"], r["unit_no"])
        u = units.setdefault(key, {"codes": [], "order_no": r["order_no"], "order_id": r["order_id"],
                                   "customer_name": r["customer_name"], "width_mm": r["width_mm"],
                                   "height_mm": r["height_mm"], "kind": r["kind"], "kg": 0.0, "status": r["status"],
                                   "spec": [], "stop_no": stop_of.get(r["order_id"], 0)})
        u["codes"].append(r["code"])
        u["spec"].append("%d %s%s" % (r["thickness"], r["glass_type"], " سکوریت" if r["tempered"] else ""))
        u["kg"] += area_m2(r["width_mm"], r["height_mm"]) * r["thickness"] * cfg.glass_kg_per_m2_mm
    # Load the last stop first; within a stop, the biggest glass goes against the frame first.
    plan = sorted(units.values(), key=lambda u: (-u["stop_no"], -max(u["width_mm"], u["height_mm"]),
                                                 -u["width_mm"] * u["height_mm"]))
    for i, u in enumerate(plan, 1):
        u["seq"] = i
        u["kg"] = round(u["kg"], 1)
        u["m2"] = round(area_m2(u["width_mm"], u["height_mm"]), 2)
    total_kg = round(sum(u["kg"] for u in plan))
    return {**dict(d), "stops": [dict(s) for s in stops], "plan": plan, "total_kg": total_kg,
            "units": len(plan), "pieces": len(rows),
            "m2": round(sum(area_m2(r["width_mm"], r["height_mm"]) for r in rows), 2),
            "over_capacity": bool(d["capacity_kg"] and total_kg > d["capacity_kg"])}


def list_deliveries(conn, limit: int = 50) -> list:
    rows = conn.execute(
        "SELECT d.*, (SELECT COUNT(*) FROM pieces p WHERE p.delivery_id = d.id) AS piece_count, "
        "(SELECT GROUP_CONCAT(c.name, '، ') FROM delivery_stops s JOIN orders o ON o.id = s.order_id "
        " JOIN customers c ON c.id = o.customer_id WHERE s.delivery_id = d.id) AS customers "
        "FROM deliveries d ORDER BY CASE d.status WHEN 'planned' THEN 0 ELSE 1 END, d.id DESC LIMIT ?",
        (limit,)).fetchall()
    return [dict(r) for r in rows]


def dispatch_delivery(conn, user_id, delivery_id: int) -> dict:
    d = conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
    if d is None:
        raise NotFound("بارگیری پیدا نشد")
    if d["status"] != "planned":
        raise DomainError("این بارگیری قبلاً ثبت نهایی یا لغو شده است")
    rows = conn.execute("SELECT id FROM pieces WHERE delivery_id = ? AND status = 'ready'", (delivery_id,)).fetchall()
    if not rows:
        raise DomainError("قطعه آماده‌ای در این بارگیری نیست")
    ts = now()
    grp = new_grp()
    for r in rows:
        conn.execute("INSERT INTO piece_events(piece_id, grp, stage, action, user_id, at, note) "
                     "VALUES (?, ?, NULL, 'dispatched', ?, ?, ?)",
                     (r["id"], grp, user_id, ts, "بارگیری %d" % d["delivery_no"]))
    conn.execute("UPDATE pieces SET status = 'dispatched', updated_at = ? WHERE delivery_id = ? AND status = 'ready'",
                 (ts, delivery_id))
    conn.execute("UPDATE deliveries SET status = 'dispatched', dispatched_at = ? WHERE id = ?", (ts, delivery_id))
    log_activity(conn, user_id, "dispatch", "بارگیری %d ارسال شد (%d قطعه)" % (d["delivery_no"], len(rows)),
                 "delivery", delivery_id)
    return {"pieces": len(rows)}


def cancel_delivery(conn, user_id, delivery_id: int) -> None:
    d = conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
    if d is None:
        raise NotFound("بارگیری پیدا نشد")
    if d["status"] != "planned":
        raise DomainError("فقط بارگیری‌های ارسال‌نشده قابل لغو هستند")
    conn.execute("UPDATE pieces SET delivery_id = NULL WHERE delivery_id = ? AND status = 'ready'", (delivery_id,))
    conn.execute("UPDATE deliveries SET status = 'cancelled' WHERE id = ?", (delivery_id,))
    log_activity(conn, user_id, "dispatch", "بارگیری %d لغو شد" % d["delivery_no"], "delivery", delivery_id)


# --------------------------------------------------------------------------- #
# Offcuts (usable leftover glass)
# --------------------------------------------------------------------------- #


def create_offcut(conn, user_id, data: dict) -> int:
    thickness = _int(data.get("thickness"), "ضخامت", 2, 25)
    gtype = _clean_text(data.get("glass_type"), "نوع شیشه", 40, required=True)
    w = _int(data.get("width_mm"), "عرض", 100, 6000)
    h = _int(data.get("height_mm"), "ارتفاع", 100, 6000)
    last = conn.execute("SELECT MAX(id) FROM offcuts").fetchone()[0]
    code = "OC-%04d" % ((last or 0) + 1)
    cur = conn.execute(
        "INSERT INTO offcuts(code, thickness, glass_type, width_mm, height_mm, rack, status, note, created_by, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, 'available', ?, ?, ?)",
        (code, thickness, gtype, max(w, h), min(w, h), _clean_text(data.get("rack"), "قفسه", 40),
         _clean_text(data.get("note"), "توضیحات", 200), user_id, now()))
    log_activity(conn, user_id, "offcut", "ته‌برش %s ثبت شد: %d×%d، %d میل %s" % (
        code, max(w, h), min(w, h), thickness, gtype), "offcut", cur.lastrowid)
    return cur.lastrowid


def list_offcuts(conn, status: str = "available", thickness=None, glass_type=None) -> list:
    where, params = [], []
    if status != "all":
        where.append("status = ?")
        params.append(status)
    if thickness:
        where.append("thickness = ?")
        params.append(int(thickness))
    if glass_type:
        where.append("glass_type = ?")
        params.append(glass_type)
    sql = "SELECT * FROM offcuts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY thickness, glass_type, width_mm * height_mm DESC LIMIT 1000"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r, m2=round(area_m2(r["width_mm"], r["height_mm"]), 2)) for r in rows]


def set_offcut_status(conn, user_id, offcut_id: int, status: str, used_for=None) -> None:
    if status not in ("available", "used", "scrapped"):
        raise DomainError("وضعیت نامعتبر است")
    oc = conn.execute("SELECT * FROM offcuts WHERE id = ?", (offcut_id,)).fetchone()
    if oc is None:
        raise NotFound("ته‌برش پیدا نشد")
    conn.execute("UPDATE offcuts SET status = ?, used_at = ?, used_for = ? WHERE id = ?",
                 (status, now() if status != "available" else None,
                  _clean_text(used_for, "مصرف برای", 60), offcut_id))
    label = {"available": "موجود", "used": "مصرف‌شده", "scrapped": "دورریز"}[status]
    log_activity(conn, user_id, "offcut", "ته‌برش %s: %s" % (oc["code"], label), "offcut", offcut_id)


# --------------------------------------------------------------------------- #
# Labels
# --------------------------------------------------------------------------- #


def _payload(cfg, kind: int, ident: int) -> str:
    code = "%d-%d" % (kind, ident)
    if cfg.qr_mode == "url" and cfg.public_base_url:
        return cfg.public_base_url.rstrip("/") + "/#/s/" + code
    return code


def labels(conn, cfg, piece_ids=None, batch_id=None, order_id=None, offcut_ids=None) -> list:
    out = []
    rows = []
    if batch_id:
        rows = conn.execute(PIECE_SELECT + " WHERE p.cut_batch_id = ? AND p.status IN ('active', 'ready') "
                            "ORDER BY p.width_mm * p.height_mm DESC, p.id", (batch_id,)).fetchall()
    elif order_id:
        rows = conn.execute(PIECE_SELECT + " WHERE p.order_id = ? AND p.status IN ('active', 'ready') "
                            "ORDER BY p.unit_no, p.pane, p.id", (order_id,)).fetchall()
    elif piece_ids:
        ids = [int(i) for i in piece_ids][:1000]
        rows = conn.execute(PIECE_SELECT + " WHERE p.id IN (%s) ORDER BY p.id" % ",".join("?" * len(ids)),
                            ids).fetchall()
    for r in rows:
        total_units = conn.execute("SELECT MAX(unit_no) FROM pieces WHERE order_id = ?", (r["order_id"],)).fetchone()[0]
        out.append({
            "kind": "piece", "id": r["id"], "code": r["code"], "payload": _payload(cfg, 1, r["id"]),
            "order_no": r["order_no"], "customer_name": r["customer_name"], "due_date": r["due_date"],
            "width_mm": r["width_mm"], "height_mm": r["height_mm"], "thickness": r["thickness"],
            "glass_type": r["glass_type"], "tempered": r["tempered"], "pane": r["pane"],
            "spacer_mm": r["spacer_mm"], "holes": r["holes"], "edging": r["edging"], "unit_no": r["unit_no"],
            "total_units": total_units, "priority": r["priority"], "remake": bool(r["remake_of"]),
            "notes": r["line_notes"], "status": r["status"], "laminated": r["laminated"],
        })
    if offcut_ids:
        ids = [int(i) for i in offcut_ids][:1000]
        for oc in conn.execute("SELECT * FROM offcuts WHERE id IN (%s)" % ",".join("?" * len(ids)), ids):
            out.append({"kind": "offcut", "id": oc["id"], "code": oc["code"], "payload": _payload(cfg, 2, oc["id"]),
                        "width_mm": oc["width_mm"], "height_mm": oc["height_mm"], "thickness": oc["thickness"],
                        "glass_type": oc["glass_type"], "rack": oc["rack"], "created_at": oc["created_at"]})
    return out


# --------------------------------------------------------------------------- #
# Label print queue
#
# The platform decides WHAT prints and in WHICH ORDER; printing/print_office.py
# turns each queued job into bitmaps for the label printer, in job order.
# Trigger (Settings): "order" = labels of a new order print right away;
# "batch" = nothing prints at order entry, labels print per cutting batch,
# grouped sheet by sheet (a header label before each sheet), in cut order.
# --------------------------------------------------------------------------- #

LABEL_DEFAULTS = {"trigger": "order", "sheet_headers": True}


def label_settings(conn) -> dict:
    row = conn.execute("SELECT value FROM meta WHERE key = 'labels'").fetchone()
    s = dict(LABEL_DEFAULTS)
    if row:
        try:
            s.update({k: v for k, v in json.loads(row["value"]).items() if k in LABEL_DEFAULTS})
        except (ValueError, AttributeError):
            pass
    return s


def save_label_settings(conn, user_id, data: dict) -> dict:
    s = label_settings(conn)
    if data.get("trigger") in ("order", "batch"):
        s["trigger"] = data["trigger"]
    if "sheet_headers" in data:
        s["sheet_headers"] = bool(data["sheet_headers"])
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('labels', ?)", (json.dumps(s),))
    log_activity(conn, user_id, "admin", "چاپ برچسب: %s" % (
        "هنگام ثبت سفارش" if s["trigger"] == "order" else "برای هر برنامه برش، ورق به ورق"))
    return s


def queue_print(conn, user_id, kind: str, ref_id, title: str, entries: list) -> int | None:
    """entries: [{"piece": id, ...extra label fields}] or [{"kind": "sheet", ...header fields}]."""
    if not entries:
        return None
    cur = conn.execute(
        "INSERT INTO print_jobs(kind, ref_id, title, items, count, status, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)",
        (kind, ref_id, title[:200], json.dumps(entries, ensure_ascii=False), len(entries), user_id, now()))
    return cur.lastrowid


def queue_new_piece_labels(conn, user_id, piece_ids, title: str, kind: str, ref_id) -> int | None:
    """New pieces (order entry, extra lines, remakes) print right away only in 'order' mode."""
    if not piece_ids or label_settings(conn)["trigger"] != "order":
        return None
    return queue_print(conn, user_id, kind, ref_id, title, [{"piece": i} for i in piece_ids])


def queue_order_labels(conn, user_id, order_id: int) -> int:
    o = _order_row(conn, order_id)
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM pieces WHERE order_id = ? AND status IN ('active', 'ready') ORDER BY unit_no, pane, id",
        (order_id,))]
    if not ids:
        raise DomainError("این سفارش قطعه فعالی برای چاپ ندارد")
    queue_print(conn, user_id, "order", order_id, "چاپ دوباره سفارش %d" % o["order_no"], [{"piece": i} for i in ids])
    return len(ids)


def batch_label_plan(conn, cfg, batch_id: int) -> dict:
    """Sheet-by-sheet print plan of a cutting batch (same sheet layout as the batch screen)."""
    b = conn.execute("SELECT * FROM cut_batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None:
        raise NotFound("برنامه برش پیدا نشد")
    rows = conn.execute("SELECT p.id, p.code, p.width_mm, p.height_mm FROM pieces p WHERE p.cut_batch_id = ? "
                        "AND p.status NOT IN ('cancelled', 'broken') ORDER BY p.width_mm * p.height_mm DESC, p.id",
                        (batch_id,)).fetchall()
    est = packing.estimate_sheets([{"id": r["id"], "code": r["code"], "w": r["width_mm"], "h": r["height_mm"]}
                                   for r in rows], cfg.sheet_width_mm, cfg.sheet_height_mm, cfg.sheet_trim_mm, cfg.kerf_mm)
    sheets = []
    for i, sh in enumerate(est["sheets"], 1):
        # Cut order on the table: top strip first, left to right.
        pl = sorted(sh["placements"], key=lambda q: (q["y"], q["x"]))
        sheets.append({"sheet_no": i, "pieces": [q["id"] for q in pl], "yield_pct": sh["yield_pct"]})
    if est["oversize"]:
        sheets.append({"sheet_no": 0, "pieces": [q["id"] for q in est["oversize"]], "yield_pct": 0})
    return {"batch": dict(b), "sheets": sheets, "sheet_count": est["count"]}


def queue_batch_labels(conn, cfg, user_id, batch_id: int, sheet_no=None) -> dict:
    plan = batch_label_plan(conn, cfg, batch_id)
    b = plan["batch"]
    if b["status"] == "cancelled":
        raise DomainError("این برنامه برش لغو شده است")
    headers = label_settings(conn)["sheet_headers"]
    sizes = {r["id"]: (r["width_mm"], r["height_mm"]) for r in conn.execute(
        "SELECT id, width_mm, height_mm FROM pieces WHERE cut_batch_id = ?", (batch_id,))}
    entries = []
    for sh in plan["sheets"]:
        if sheet_no is not None and sh["sheet_no"] != int(sheet_no):
            continue
        if headers:
            entries.append({"kind": "sheet", "id": 0, "code": "B%d-S%d" % (b["batch_no"], sh["sheet_no"]),
                            "payload": "FJB-%d-%d" % (b["id"], sh["sheet_no"]), "batch_no": b["batch_no"],
                            "sheet_no": sh["sheet_no"], "sheet_count": plan["sheet_count"],
                            "count": len(sh["pieces"]), "thickness": b["thickness"], "glass_type": b["glass_type"],
                            "sizes": [list(sizes[i]) for i in sh["pieces"][:8]]})
        for pid in sh["pieces"]:
            entries.append({"piece": pid, "batch_no": b["batch_no"], "sheet_no": sh["sheet_no"],
                            "sheet_count": plan["sheet_count"]})
    if not entries:
        raise DomainError("برای این ورق قطعه‌ای نیست")
    title = "برنامه برش %d%s" % (b["batch_no"], (" — ورق %s" % sheet_no) if sheet_no is not None else " — همه ورق‌ها")
    job = queue_print(conn, user_id, "batch", batch_id, title, entries)
    log_activity(conn, user_id, "cutting", "چاپ برچسب %s (%d برچسب)" % (title, len(entries)), "batch", batch_id)
    return {"job_id": job, "count": len(entries)}


def list_print_jobs(conn, limit: int = 30) -> list:
    rows = conn.execute("SELECT j.id, j.kind, j.ref_id, j.title, j.count, j.status, j.error, j.created_at, j.done_at, "
                        "u.full_name AS created_by_name FROM print_jobs j LEFT JOIN users u ON u.id = j.created_by "
                        "ORDER BY j.id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def cancel_print_job(conn, user_id, job_id: int) -> None:
    n = conn.execute("UPDATE print_jobs SET status = 'cancelled', done_at = ? WHERE id = ? AND status IN ('queued', 'failed')",
                     (now(), job_id)).rowcount
    if not n:
        raise DomainError("این چاپ دیگر در صف نیست")


def retry_print_job(conn, user_id, job_id: int) -> None:
    n = conn.execute("UPDATE print_jobs SET status = 'queued', error = NULL WHERE id = ? AND status IN ('failed', 'cancelled', 'done')",
                     (job_id,)).rowcount
    if not n:
        raise DomainError("این چاپ هنوز در صف است")


def print_job_items(conn, cfg, job_row) -> list:
    """Expand a job into label dicts, in print order (used by printing/print_office.py)."""
    entries = json.loads(job_row["items"])
    ids = [e["piece"] for e in entries if "piece" in e]
    by_id = {it["id"]: it for it in labels(conn, cfg, piece_ids=ids)} if ids else {}
    out = []
    for e in entries:
        if "piece" in e:
            it = by_id.get(e["piece"])
            if it is None or it["status"] not in ("active", "ready"):
                continue  # cancelled / broken since: skip
            it = dict(it)
            it.update({k: v for k, v in e.items() if k != "piece"})
            out.append(it)
        else:
            out.append(e)
    return out


def mark_labels_printed(conn, piece_ids) -> None:
    ids = [int(i) for i in (piece_ids or [])][:2000]
    if ids:
        conn.execute("UPDATE pieces SET labels_printed = labels_printed + 1 WHERE id IN (%s)" %
                     ",".join("?" * len(ids)), ids)


# --------------------------------------------------------------------------- #
# Search, customers, dashboard
# --------------------------------------------------------------------------- #


def search(conn, cfg, q: str) -> dict:
    q = norm_digits((q or "").strip())
    if not q:
        return {"orders": [], "pieces": [], "customers": [], "offcuts": []}
    pieces = []
    try:
        kind, value = parse_scan(q)
        if kind == "piece":
            pieces = conn.execute(PIECE_SELECT + " WHERE p.id = ?", (value,)).fetchall()
        elif kind == "code" and "-" in value:
            pieces = conn.execute(PIECE_SELECT + " WHERE p.code LIKE ? ORDER BY p.id LIMIT 30",
                                  (value + "%",)).fetchall()
    except DomainError:
        pass
    orders = list_orders(conn, cfg, "all", q, limit=30)
    customers = conn.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) AS order_count FROM customers c "
        "WHERE c.name LIKE ? OR c.phone LIKE ? ORDER BY c.name LIMIT 20", ("%" + q + "%", "%" + q + "%")).fetchall()
    offcuts = conn.execute("SELECT * FROM offcuts WHERE code LIKE ? LIMIT 10", ("%" + q.upper() + "%",)).fetchall()
    return {"orders": orders, "pieces": [piece_dict(p) for p in pieces], "customers": [dict(c) for c in customers],
            "offcuts": [dict(o) for o in offcuts]}


def customer_detail(conn, cfg, customer_id: int) -> dict:
    c = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if c is None:
        raise NotFound("مشتری پیدا نشد")
    orders = [o for o in list_orders(conn, cfg, "all", "", limit=1000) if o["customer_id"] == customer_id]
    return {**dict(c), "orders": orders,
            "total_m2": round(sum(o["m2"] for o in orders if o["state"] != "cancelled"), 2)}


def list_customers(conn, q: str = "", limit: int = 50) -> list:
    q = norm_digits((q or "").strip())
    rows = conn.execute(
        "SELECT c.id, c.name, c.phone, (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) AS order_count, "
        "(SELECT MAX(o.created_at) FROM orders o WHERE o.customer_id = c.id) AS last_order "
        "FROM customers c WHERE c.name LIKE ? OR c.phone LIKE ? ORDER BY last_order DESC, c.name LIMIT ?",
        ("%" + q + "%", "%" + q + "%", limit)).fetchall()
    return [dict(r) for r in rows]


def dashboard(conn, cfg) -> dict:
    today_start = local_day_start_utc(cfg, 0)
    week_start = local_day_start_utc(cfg, 6)
    today = local_today(cfg)
    soon = (local_now(cfg) + timedelta(days=2)).strftime("%Y-%m-%d")

    def stage_totals(since):
        rows = conn.execute(
            "SELECT e.stage, COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM piece_events e "
            "JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'done' AND e.undone = 0 AND e.at >= ? "
            "GROUP BY e.stage", (since,)).fetchall()
        return {r["stage"]: {"count": r["n"], "m2": round(r["area"] / 1e6, 1)} for r in rows}

    done_today = stage_totals(today_start)
    broken_today = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM piece_events e "
        "JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'broken' AND e.at >= ?", (today_start,)).fetchone()
    dispatched_today = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM piece_events e "
        "JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'dispatched' AND e.at >= ?", (today_start,)).fetchone()
    wip = conn.execute(
        "SELECT p.current_stage AS stage, COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area "
        "FROM pieces p JOIN orders o ON o.id = p.order_id WHERE p.status = 'active' AND o.cancelled = 0 "
        "GROUP BY p.current_stage").fetchall()
    wip_map = {r["stage"]: {"count": r["n"], "m2": round(r["area"] / 1e6, 1)} for r in wip}
    ready = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(width_mm * height_mm), 0) AS area FROM pieces "
                         "WHERE status = 'ready'").fetchone()
    open_orders = list_orders(conn, cfg, "open")
    late = [o for o in open_orders if o["late"]]
    due_soon = [o for o in open_orders if not o["late"] and o["due_date"] and today <= o["due_date"] <= soon
                and o["state"] in ("new", "production")]
    breakage_week = conn.execute(
        "SELECT e.stage, COUNT(*) AS n FROM piece_events e WHERE e.action = 'broken' AND e.at >= ? GROUP BY e.stage",
        (week_start,)).fetchall()
    produced_week = conn.execute(
        "SELECT COUNT(*) FROM piece_events WHERE action = 'done' AND stage = 'cutting' AND undone = 0 AND at >= ?",
        (week_start,)).fetchone()[0]
    broken_week_total = sum(r["n"] for r in breakage_week)
    # Pieces finished per day for the last 7 days (tempering done = the core output of the factory).
    daily = []
    for days_ago in range(6, -1, -1):
        start = local_day_start_utc(cfg, days_ago)
        end = local_day_start_utc(cfg, days_ago - 1) if days_ago else "9999"
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM piece_events e "
            "JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'done' AND e.undone = 0 AND e.stage = 'cutting' "
            "AND e.at >= ? AND e.at < ?", (start, end)).fetchone()
        daily.append({"day": (local_now(cfg) - timedelta(days=days_ago)).strftime("%Y-%m-%d"),
                      "count": row["n"], "m2": round(row["area"] / 1e6, 1)})
    loads = conn.execute("SELECT l.id, l.load_no, l.status, l.started_at, "
                         "(SELECT COUNT(*) FROM furnace_load_items i WHERE i.load_id = l.id) AS total "
                         "FROM furnace_loads l WHERE l.status <> 'closed' ORDER BY l.id").fetchall()
    planned_batches = conn.execute("SELECT COUNT(*) FROM cut_batches WHERE status = 'planned'").fetchone()[0]
    activity = recent_activity(conn, 15)
    return {
        "today": {
            "done": done_today,
            "broken": {"count": broken_today["n"], "m2": round(broken_today["area"] / 1e6, 1)},
            "dispatched": {"count": dispatched_today["n"], "m2": round(dispatched_today["area"] / 1e6, 1)},
        },
        "wip": [{"stage": code, "name": STAGE_NAMES[code], **wip_map.get(code, {"count": 0, "m2": 0})}
                for code in enabled_stages(conn)],
        "ready": {"count": ready["n"], "m2": round(ready["area"] / 1e6, 1)},
        "orders": {"open": len(open_orders), "late": len(late), "due_soon": len(due_soon),
                   "ready": sum(1 for o in open_orders if o["state"] == "ready")},
        "late_orders": late[:12],
        "due_soon_orders": due_soon[:12],
        "breakage_week": {"by_stage": [{"stage": r["stage"], "name": STAGE_NAMES.get(r["stage"], r["stage"]),
                                        "count": r["n"]} for r in breakage_week],
                          "total": broken_week_total, "produced": produced_week,
                          "rate_pct": round(100.0 * broken_week_total / produced_week, 1) if produced_week else 0},
        "daily": daily,
        "open_loads": [dict(r) for r in loads],
        "planned_batches": planned_batches,
        "activity": activity,
    }


def recent_activity(conn, limit: int = 30) -> list:
    rows = conn.execute("SELECT a.*, u.full_name AS user_name FROM activity a LEFT JOIN users u ON u.id = a.user_id "
                        "ORDER BY a.id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def station_stats(conn, cfg, stage: str) -> dict:
    today_start = local_day_start_utc(cfg, 0)
    done = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM piece_events e "
        "JOIN pieces p ON p.id = e.piece_id WHERE e.action = 'done' AND e.undone = 0 AND e.stage = ? AND e.at >= ?",
        (stage, today_start)).fetchone()
    waiting = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(p.width_mm * p.height_mm), 0) AS area FROM pieces p "
        "JOIN orders o ON o.id = p.order_id WHERE p.status = 'active' AND p.current_stage = ? AND o.cancelled = 0",
        (stage,)).fetchone()
    return {"stage": stage, "done_today": done["n"], "done_m2": round(done["area"] / 1e6, 1),
            "waiting": waiting["n"], "waiting_m2": round(waiting["area"] / 1e6, 1)}


def seed_reference_data(conn) -> None:
    if conn.execute("SELECT COUNT(*) FROM glass_types").fetchone()[0] == 0:
        for i, name in enumerate(DEFAULT_GLASS_TYPES):
            conn.execute("INSERT INTO glass_types(name, sort) VALUES (?, ?)", (name, i))
