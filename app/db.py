"""SQLite storage: connections, schema migrations and backups.

Design choices (keep these when changing the code):
* One short-lived connection per request. SQLite opens in microseconds and this
  avoids sharing connections between threads.
* All writes go through ``Database.write()``, which holds a process-wide lock
  and a ``BEGIN IMMEDIATE`` transaction. Writes never interleave, so there are
  no "database is locked" errors under load.
* Every committed write bumps ``meta.data_version``. Browsers poll that number
  to know when to refresh (cheap live updates without websockets).
* WAL journal mode: readers never block the writer and a crash cannot corrupt
  committed data.
* Schema changes are append-only migrations in ``MIGRATIONS``. Never edit an
  old migration that has shipped; add a new one.
"""
from __future__ import annotations

import glob
import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

log = logging.getLogger("fj.db")

WRITE_LOCK = threading.RLock()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO meta(key, value) VALUES ('data_version', '0');

CREATE TABLE users (
    id          INTEGER PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name   TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('admin', 'manager', 'office', 'floor')),
    pin_hash    TEXT NOT NULL,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);

CREATE TABLE sessions (
    token_hash  TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    last_seen   TEXT,
    user_agent  TEXT
);
CREATE INDEX ix_sessions_user ON sessions(user_id);

CREATE TABLE customers (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    phone       TEXT,
    address     TEXT,
    notes       TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX ix_customers_name ON customers(name);

CREATE TABLE glass_types (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE,
    sort    INTEGER NOT NULL DEFAULT 0,
    active  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE orders (
    id          INTEGER PRIMARY KEY,
    order_no    INTEGER NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    due_date    TEXT,
    priority    INTEGER NOT NULL DEFAULT 0,
    notes       TEXT,
    cancelled   INTEGER NOT NULL DEFAULT 0,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX ix_orders_customer ON orders(customer_id);

CREATE TABLE order_lines (
    id          INTEGER PRIMARY KEY,
    order_id    INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    line_no     INTEGER NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('single', 'double')),
    qty         INTEGER NOT NULL CHECK (qty > 0),
    width_mm    INTEGER NOT NULL,
    height_mm   INTEGER NOT NULL,
    a_thickness INTEGER NOT NULL,
    a_type      TEXT NOT NULL,
    a_tempered  INTEGER NOT NULL,
    b_thickness INTEGER,
    b_type      TEXT,
    b_tempered  INTEGER,
    spacer_mm   INTEGER,
    edging      INTEGER NOT NULL DEFAULT 1,
    holes       INTEGER NOT NULL DEFAULT 0,
    notes       TEXT
);
CREATE INDEX ix_lines_order ON order_lines(order_id);

CREATE TABLE cut_batches (
    id          INTEGER PRIMARY KEY,
    batch_no    INTEGER NOT NULL UNIQUE,
    thickness   INTEGER NOT NULL,
    glass_type  TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('planned', 'cut', 'cancelled')),
    est_sheets  INTEGER,
    est_yield   REAL,
    notes       TEXT,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    cut_at      TEXT
);

CREATE TABLE furnace_loads (
    id          INTEGER PRIMARY KEY,
    load_no     INTEGER NOT NULL UNIQUE,
    status      TEXT NOT NULL CHECK (status IN ('loading', 'firing', 'closed')),
    notes       TEXT,
    created_by  INTEGER REFERENCES users(id),
    started_at  TEXT NOT NULL,
    fired_at    TEXT,
    closed_at   TEXT
);

CREATE TABLE deliveries (
    id            INTEGER PRIMARY KEY,
    delivery_no   INTEGER NOT NULL UNIQUE,
    vehicle       TEXT,
    driver        TEXT,
    capacity_kg   INTEGER,
    notes         TEXT,
    status        TEXT NOT NULL CHECK (status IN ('planned', 'dispatched', 'cancelled')),
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL,
    dispatched_at TEXT
);

CREATE TABLE delivery_stops (
    delivery_id INTEGER NOT NULL REFERENCES deliveries(id) ON DELETE CASCADE,
    order_id    INTEGER NOT NULL REFERENCES orders(id),
    stop_no     INTEGER NOT NULL,
    PRIMARY KEY (delivery_id, order_id)
);

CREATE TABLE pieces (
    id              INTEGER PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE,
    order_id        INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    line_id         INTEGER NOT NULL REFERENCES order_lines(id) ON DELETE CASCADE,
    unit_no         INTEGER NOT NULL,
    pane            TEXT CHECK (pane IN ('A', 'B')),
    thickness       INTEGER NOT NULL,
    glass_type      TEXT NOT NULL,
    tempered        INTEGER NOT NULL,
    width_mm        INTEGER NOT NULL,
    height_mm       INTEGER NOT NULL,
    route           TEXT NOT NULL,
    current_stage   TEXT,
    status          TEXT NOT NULL CHECK (status IN ('active', 'ready', 'dispatched', 'broken', 'cancelled')),
    remake_of       INTEGER REFERENCES pieces(id),
    cut_batch_id    INTEGER REFERENCES cut_batches(id),
    furnace_load_id INTEGER REFERENCES furnace_loads(id),
    delivery_id     INTEGER REFERENCES deliveries(id),
    labels_printed  INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX ix_pieces_order ON pieces(order_id);
CREATE INDEX ix_pieces_stage ON pieces(status, current_stage);
CREATE INDEX ix_pieces_batch ON pieces(cut_batch_id);
CREATE INDEX ix_pieces_delivery ON pieces(delivery_id);
CREATE INDEX ix_pieces_unit ON pieces(line_id, unit_no);

CREATE TABLE piece_events (
    id        INTEGER PRIMARY KEY,
    piece_id  INTEGER NOT NULL REFERENCES pieces(id) ON DELETE CASCADE,
    grp       TEXT NOT NULL,
    stage     TEXT,
    action    TEXT NOT NULL CHECK (action IN ('created', 'done', 'auto', 'broken', 'dispatched', 'undo')),
    user_id   INTEGER REFERENCES users(id),
    at        TEXT NOT NULL,
    note      TEXT,
    undone    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_events_piece ON piece_events(piece_id);
CREATE INDEX ix_events_at ON piece_events(at);
CREATE INDEX ix_events_grp ON piece_events(grp);

CREATE TABLE furnace_load_items (
    load_id   INTEGER NOT NULL REFERENCES furnace_loads(id) ON DELETE CASCADE,
    piece_id  INTEGER NOT NULL REFERENCES pieces(id),
    state     TEXT NOT NULL CHECK (state IN ('in', 'out', 'broken')),
    added_at  TEXT NOT NULL,
    PRIMARY KEY (load_id, piece_id)
);

CREATE TABLE offcuts (
    id             INTEGER PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE,
    thickness      INTEGER NOT NULL,
    glass_type     TEXT NOT NULL,
    width_mm       INTEGER NOT NULL,
    height_mm      INTEGER NOT NULL,
    rack           TEXT,
    status         TEXT NOT NULL CHECK (status IN ('available', 'used', 'scrapped')),
    note           TEXT,
    created_by     INTEGER REFERENCES users(id),
    created_at     TEXT NOT NULL,
    used_at        TEXT,
    used_for       TEXT
);
CREATE INDEX ix_offcuts_material ON offcuts(status, thickness, glass_type);

CREATE TABLE activity (
    id        INTEGER PRIMARY KEY,
    at        TEXT NOT NULL,
    user_id   INTEGER REFERENCES users(id),
    kind      TEXT NOT NULL,
    ref_type  TEXT,
    ref_id    INTEGER,
    text      TEXT NOT NULL
);
CREATE INDEX ix_activity_at ON activity(at);
"""

# Append new migrations to this list. Index + 1 == schema version.
# v2: station-locked floor users, API tokens for agents, and the suggestions inbox
# (agents only ever *propose*; a person approves or dismisses in the app).
SCHEMA_V2 = """
ALTER TABLE users ADD COLUMN station TEXT;

CREATE TABLE api_tokens (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    token_hash  TEXT NOT NULL UNIQUE,
    scope       TEXT NOT NULL CHECK (scope IN ('read', 'suggest')),
    active      INTEGER NOT NULL DEFAULT 1,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    last_used   TEXT
);

CREATE TABLE suggestions (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT,
    payload     TEXT,
    priority    INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'dismissed', 'done')),
    dedupe_key  TEXT,
    created_at  TEXT NOT NULL,
    decided_by  INTEGER REFERENCES users(id),
    decided_at  TEXT
);
CREATE INDEX ix_suggestions_status ON suggestions(status, created_at);
CREATE UNIQUE INDEX ux_suggestions_dedupe ON suggestions(dedupe_key) WHERE dedupe_key IS NOT NULL AND status = 'pending'
"""

# v3: what the vision agent (London GPU) sees on each camera: people, vehicles, how busy.
SCHEMA_V3 = """
CREATE TABLE camera_obs (
    id        INTEGER PRIMARY KEY,
    ch        INTEGER NOT NULL,
    ts        TEXT NOT NULL,
    people    INTEGER,
    vehicles  INTEGER,
    busy      INTEGER,
    data      TEXT,
    source    TEXT
);
CREATE INDEX ix_camera_obs_ch ON camera_obs(ch, ts);
CREATE INDEX ix_camera_obs_ts ON camera_obs(ts)
"""

# v4: laminated lines, the label print queue, Wi-Fi scanners, and sales figures read from Sepidar.
SCHEMA_V4 = """
ALTER TABLE order_lines ADD COLUMN laminated INTEGER NOT NULL DEFAULT 0;

CREATE TABLE print_jobs (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    ref_id      INTEGER,
    title       TEXT NOT NULL,
    items       TEXT NOT NULL,
    count       INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'done', 'failed', 'cancelled')),
    error       TEXT,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    done_at     TEXT
);
CREATE INDEX ix_print_jobs_status ON print_jobs(status, id);

CREATE TABLE scanners (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    station     TEXT NOT NULL,
    key_hash    TEXT NOT NULL UNIQUE,
    ip          TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    last_seen   TEXT,
    last_code   TEXT,
    last_result TEXT,
    scans       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE fin_invoices (
    id          INTEGER PRIMARY KEY,
    src         TEXT NOT NULL,
    number      INTEGER NOT NULL,
    date        TEXT NOT NULL,
    party_code  TEXT,
    party_name  TEXT,
    net         REAL NOT NULL,
    state       INTEGER,
    UNIQUE (src, number, date)
);
CREATE INDEX ix_fin_inv_date ON fin_invoices(date);

CREATE TABLE fin_items (
    id          INTEGER PRIMARY KEY,
    src         TEXT NOT NULL,
    number      INTEGER NOT NULL,
    date        TEXT NOT NULL,
    item        TEXT NOT NULL,
    qty         REAL,
    net         REAL NOT NULL
);
CREATE INDEX ix_fin_items_date ON fin_items(date);

CREATE TABLE fin_parties (
    id          INTEGER PRIMARY KEY,
    src         TEXT NOT NULL,
    code        TEXT,
    name        TEXT NOT NULL,
    remaining   REAL NOT NULL DEFAULT 0,
    UNIQUE (src, code, name)
)
"""

MIGRATIONS = [SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4]


def _migrate(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    current = int(row[0]) if row else 0
    for version, script in enumerate(MIGRATIONS, start=1):
        if version <= current:
            continue
        log.info("Applying database migration %d", version)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for statement in _split_sql(script):
                conn.execute(statement)
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(version),),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


def _split_sql(script: str):
    """Split a migration into statements (our migrations contain no ';' in strings)."""
    for part in script.split(";"):
        statement = part.strip()
        if statement:
            yield statement


class Database:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def init(self) -> None:
        with WRITE_LOCK:
            conn = self.connect()
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                _migrate(conn)
            finally:
                conn.close()

    @contextmanager
    def read(self):
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write(self):
        """A serialized write transaction. Rolls back on any exception."""
        with WRITE_LOCK:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    yield conn
                    conn.execute(
                        "UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'data_version'"
                    )
                    conn.execute("COMMIT")
                except BaseException:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()

    def data_version(self) -> int:
        with self.read() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'data_version'").fetchone()
            return int(row[0]) if row else 0

    def backup(self, dest_dir: str, keep: int = 60, label: str = "auto") -> str:
        """Copy the live database safely (SQLite online backup API) and prune old copies."""
        os.makedirs(dest_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(dest_dir, "farazjam-%s-%s.db" % (stamp, label))
        tmp = dest + ".part"
        src = self.connect()
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        os.replace(tmp, dest)
        files = sorted(glob.glob(os.path.join(dest_dir, "farazjam-*.db")))
        for old in files[:-keep] if keep > 0 else []:
            try:
                os.remove(old)
            except OSError:
                log.warning("Could not remove old backup %s", old)
        log.info("Backup written: %s", dest)
        return dest

    def list_backups(self, dest_dir: str):
        files = sorted(glob.glob(os.path.join(dest_dir, "farazjam-*.db")), reverse=True)
        out = []
        for path in files:
            try:
                stat = os.stat(path)
            except OSError:
                continue
            out.append({
                "name": os.path.basename(path),
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            })
        return out
