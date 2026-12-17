"""Users, PIN hashing, sessions and login throttling (standard library only)."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from .db import utcnow

PBKDF2_ITERATIONS = 120000
ROLES = ("admin", "manager", "office", "floor")
ROLE_NAMES = {
    "admin": "مدیر سیستم",
    "manager": "مدیریت",
    "office": "دفتر و حسابداری",
    "floor": "سالن تولید",
}
SESSION_COOKIE = "fj_session"


def hash_pin(pin: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ITERATIONS, salt.hex(), digest.hex())


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def validate_pin(pin: str) -> str:
    """PINs are 4-12 characters. Digits are enough on a phone keypad."""
    pin = (pin or "").strip()
    if not 4 <= len(pin) <= 12:
        raise ValueError("رمز باید بین ۴ تا ۱۲ کاراکتر باشد")
    return pin


USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise ValueError("نام کاربری فقط حروف انگلیسی، عدد و . _ - (۲ تا ۳۲ کاراکتر)")
    return username


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn, user_id: int, days: int, user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, expires_at, last_seen, user_agent) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (_token_hash(token), user_id, utcnow(), expires, utcnow(), (user_agent or "")[:200]),
    )
    return token


def user_for_token(conn, token: str):
    if not token or len(token) > 200:
        return None
    row = conn.execute(
        "SELECT u.id, u.username, u.full_name, u.role, u.active, u.station, s.expires_at, s.last_seen "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (_token_hash(token),),
    ).fetchone()
    if row is None or not row["active"] or row["expires_at"] < utcnow():
        return None
    return row


def delete_session(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def purge_expired_sessions(conn) -> None:
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (utcnow(),))


class LoginThrottle:
    """At most ``limit`` failed logins per key (IP + username) in ``window`` seconds."""

    def __init__(self, limit: int = 8, window: int = 600):
        self.limit = limit
        self.window = window
        self._failures = {}
        self._lock = threading.Lock()

    def _prune(self, key, now):
        attempts = [t for t in self._failures.get(key, []) if now - t < self.window]
        if attempts:
            self._failures[key] = attempts
        else:
            self._failures.pop(key, None)
        return attempts

    def blocked(self, key) -> bool:
        with self._lock:
            return len(self._prune(key, time.time())) >= self.limit

    def fail(self, key) -> None:
        with self._lock:
            now = time.time()
            self._prune(key, now)
            self._failures.setdefault(key, []).append(now)

    def reset(self, key) -> None:
        with self._lock:
            self._failures.pop(key, None)


class TokenUser(dict):
    """An API token acting like a read-only user (role 'office' for reads)."""


def user_for_api_token(conn, token: str):
    if not token or len(token) > 200:
        return None
    row = conn.execute("SELECT * FROM api_tokens WHERE token_hash = ? AND active = 1", (_token_hash(token),)).fetchone()
    if row is None:
        return None
    if not row["last_used"] or row["last_used"][:13] != utcnow()[:13]:
        try:
            conn.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (utcnow(), row["id"]))
        except Exception:
            pass
    return TokenUser(id=None, username="agent:" + row["name"], full_name="عامل " + row["name"], role="office",
                     station=None, token_id=row["id"], scope=row["scope"], agent=row["name"])


def create_api_token(conn, name: str, scope: str, user_id) -> str:
    token = "fjk_" + secrets.token_urlsafe(32)
    conn.execute("INSERT INTO api_tokens(name, token_hash, scope, active, created_by, created_at) VALUES (?, ?, ?, 1, ?, ?)",
                 (name, _token_hash(token), scope, user_id, utcnow()))
    return token
