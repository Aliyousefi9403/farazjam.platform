"""Users and reference data (glass types). Admin-only operations."""
from __future__ import annotations

from . import auth
from .db import utcnow
from .domain import DomainError, NotFound, log_activity, _clean_text


def list_users(conn) -> list:
    rows = conn.execute(
        "SELECT u.id, u.username, u.full_name, u.role, u.active, u.station, u.created_at, "
        "(SELECT MAX(last_seen) FROM sessions s WHERE s.user_id = u.id) AS last_seen "
        "FROM users u ORDER BY u.active DESC, u.role, u.full_name").fetchall()
    return [dict(r, role_name=auth.ROLE_NAMES.get(r["role"], r["role"])) for r in rows]


def create_user(conn, actor_id, data: dict) -> int:
    username = auth.validate_username(data.get("username"))
    full_name = _clean_text(data.get("full_name"), "نام", 80, required=True)
    role = data.get("role")
    if role not in auth.ROLES:
        raise DomainError("نقش نامعتبر است")
    pin = auth.validate_pin(data.get("pin"))
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise DomainError("این نام کاربری قبلاً ثبت شده است")
    station = _station(data.get("station"))
    cur = conn.execute("INSERT INTO users(username, full_name, role, pin_hash, active, created_at, station) "
                       "VALUES (?, ?, ?, ?, 1, ?, ?)", (username, full_name, role, auth.hash_pin(pin), utcnow(), station))
    log_activity(conn, actor_id, "admin", "کاربر %s (%s) ساخته شد" % (full_name, auth.ROLE_NAMES[role]),
                 "user", cur.lastrowid)
    return cur.lastrowid


def update_user(conn, actor_id, user_id: int, data: dict) -> None:
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        raise NotFound("کاربر پیدا نشد")
    fields, params = [], []
    if "full_name" in data:
        fields.append("full_name = ?")
        params.append(_clean_text(data.get("full_name"), "نام", 80, required=True))
    if "role" in data:
        if data["role"] not in auth.ROLES:
            raise DomainError("نقش نامعتبر است")
        fields.append("role = ?")
        params.append(data["role"])
    if "active" in data:
        fields.append("active = ?")
        params.append(1 if data["active"] else 0)
    if "station" in data:
        fields.append("station = ?")
        params.append(_station(data.get("station")))
    if data.get("pin"):
        fields.append("pin_hash = ?")
        params.append(auth.hash_pin(auth.validate_pin(data["pin"])))
    if not fields:
        return
    # Never lock everyone out: keep at least one active admin.
    becomes_non_admin = ("role" in data and data["role"] != "admin") or ("active" in data and not data["active"])
    if user["role"] == "admin" and becomes_non_admin:
        others = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id <> ?",
                              (user_id,)).fetchone()[0]
        if not others:
            raise DomainError("حداقل یک مدیر سیستم فعال باید وجود داشته باشد")
    params.append(user_id)
    conn.execute("UPDATE users SET %s WHERE id = ?" % ", ".join(fields), params)
    if "active" in data and not data["active"] or data.get("pin"):
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    log_activity(conn, actor_id, "admin", "کاربر %s ویرایش شد" % user["full_name"], "user", user_id)


def _station(value):
    """A floor device locked to one station ('' = not locked)."""
    if not value:
        return None
    from .domain import STAGE_NAMES
    if value not in STAGE_NAMES:
        raise DomainError("ایستگاه نامعتبر است")
    return value


def list_tokens(conn) -> list:
    return [dict(r) for r in conn.execute(
        "SELECT id, name, scope, active, created_at, last_used FROM api_tokens ORDER BY active DESC, id DESC")]


def create_token(conn, actor_id, data: dict) -> str:
    name = _clean_text(data.get("name"), "نام", 60, required=True)
    scope = data.get("scope") or "suggest"
    if scope not in ("read", "suggest"):
        raise DomainError("دسترسی نامعتبر است")
    token = auth.create_api_token(conn, name, scope, actor_id)
    log_activity(conn, actor_id, "admin", "کلید دسترسی عامل «%s» ساخته شد" % name)
    return token


def revoke_token(conn, actor_id, token_id: int) -> None:
    conn.execute("UPDATE api_tokens SET active = 0 WHERE id = ?", (token_id,))
    log_activity(conn, actor_id, "admin", "کلید دسترسی %d باطل شد" % token_id)


def list_glass_types(conn, include_inactive: bool = False) -> list:
    sql = "SELECT * FROM glass_types"
    if not include_inactive:
        sql += " WHERE active = 1"
    return [dict(r) for r in conn.execute(sql + " ORDER BY sort, name")]


def add_glass_type(conn, actor_id, name) -> int:
    name = _clean_text(name, "نام نوع شیشه", 40, required=True)
    row = conn.execute("SELECT id FROM glass_types WHERE name = ?", (name,)).fetchone()
    if row:
        conn.execute("UPDATE glass_types SET active = 1 WHERE id = ?", (row["id"],))
        return row["id"]
    sort = conn.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM glass_types").fetchone()[0]
    cur = conn.execute("INSERT INTO glass_types(name, sort, active) VALUES (?, ?, 1)", (name, sort))
    log_activity(conn, actor_id, "admin", "نوع شیشه «%s» اضافه شد" % name)
    return cur.lastrowid


def set_glass_type_active(conn, actor_id, type_id: int, active: bool) -> None:
    if not conn.execute("SELECT 1 FROM glass_types WHERE id = ?", (type_id,)).fetchone():
        raise NotFound("نوع شیشه پیدا نشد")
    conn.execute("UPDATE glass_types SET active = ? WHERE id = ?", (1 if active else 0, type_id))
