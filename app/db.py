"""SQLite-lagring för Underhåll."""
import os
import sqlite3
import threading
from contextlib import contextmanager

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
DB_PATH = os.path.join(DATA_DIR, "underhall.db")
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY,
    parent_id INTEGER REFERENCES assets(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    code TEXT UNIQUE,
    category TEXT DEFAULT '',
    location TEXT DEFAULT '',
    manufacturer TEXT DEFAULT '',
    model TEXT DEFAULT '',
    serial TEXT DEFAULT '',
    installed TEXT,
    warranty_until TEXT,
    purchase_price REAL,
    expected_life_years INTEGER,
    meter_entity TEXT DEFAULT '',
    meter_unit TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    instructions TEXT DEFAULT '',
    checklist TEXT DEFAULT '',
    trigger_type TEXT NOT NULL DEFAULT 'time',      -- time | meter
    interval_value INTEGER DEFAULT 12,
    interval_unit TEXT DEFAULT 'month',             -- day | week | month | year
    season_months TEXT DEFAULT '',                  -- t.ex. "4,5,9"
    meter_interval REAL,
    lead_days INTEGER DEFAULT 14,
    est_minutes INTEGER DEFAULT 30,
    priority INTEGER DEFAULT 2,                     -- 1 hög, 2 normal, 3 låg
    performer TEXT DEFAULT '',                      -- själv / hantverkare
    active INTEGER DEFAULT 1,
    start_date TEXT,
    last_done TEXT,
    last_meter REAL,
    next_due TEXT,
    next_meter REAL,
    created TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS workorders (
    id INTEGER PRIMARY KEY,
    number TEXT UNIQUE,
    asset_id INTEGER REFERENCES assets(id) ON DELETE SET NULL,
    plan_id INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    type TEXT DEFAULT 'FU',                         -- FU förebyggande | AU avhjälpande | PR projekt
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    priority INTEGER DEFAULT 2,
    status TEXT DEFAULT 'ny',                       -- ny | planerad | pagaende | vantar | klar | makulerad
    due_date TEXT,
    planned_date TEXT,
    created TEXT DEFAULT (datetime('now','localtime')),
    completed TEXT,
    source TEXT DEFAULT 'manuell',                  -- plan | felanmalan | ha | manuell
    reported_by TEXT DEFAULT '',
    assigned_to TEXT DEFAULT '',
    checklist TEXT DEFAULT '[]',                    -- JSON [{text, done}]
    time_minutes INTEGER,
    cost REAL,
    completion_note TEXT DEFAULT '',
    meter_reading REAL,
    notified_overdue INTEGER DEFAULT 0,
    ha_todo_uid TEXT
);

CREATE TABLE IF NOT EXISTS parts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    article_no TEXT DEFAULT '',
    supplier TEXT DEFAULT '',
    location TEXT DEFAULT '',
    qty REAL DEFAULT 0,
    min_qty REAL DEFAULT 0,
    unit TEXT DEFAULT 'st',
    price REAL,
    notes TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS asset_parts (
    asset_id INTEGER REFERENCES assets(id) ON DELETE CASCADE,
    part_id INTEGER REFERENCES parts(id) ON DELETE CASCADE,
    PRIMARY KEY (asset_id, part_id)
);

CREATE TABLE IF NOT EXISTS wo_parts (
    id INTEGER PRIMARY KEY,
    wo_id INTEGER REFERENCES workorders(id) ON DELETE CASCADE,
    part_id INTEGER REFERENCES parts(id) ON DELETE SET NULL,
    qty REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    asset_id INTEGER REFERENCES assets(id) ON DELETE CASCADE,
    wo_id INTEGER REFERENCES workorders(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    content_type TEXT DEFAULT '',
    size INTEGER,
    uploaded TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS meter_readings (
    id INTEGER PRIMARY KEY,
    asset_id INTEGER REFERENCES assets(id) ON DELETE CASCADE,
    value REAL NOT NULL,
    source TEXT DEFAULT 'ha',
    ts TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS log (
    id INTEGER PRIMARY KEY,
    ts TEXT DEFAULT (datetime('now','localtime')),
    level TEXT DEFAULT 'info',
    message TEXT
);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

CREATE INDEX IF NOT EXISTS ix_wo_status ON workorders(status);
CREATE INDEX IF NOT EXISTS ix_plans_asset ON plans(asset_id);
CREATE INDEX IF NOT EXISTS ix_meter_asset ON meter_readings(asset_id, ts);
"""

# Kolumner som lagts till efter första versionen: (tabell, kolumn, definition)
MIGRATIONS = [
    ("documents", "wo_id", "INTEGER REFERENCES workorders(id) ON DELETE CASCADE"),
    ("documents", "content_type", "TEXT DEFAULT ''"),
    ("documents", "size", "INTEGER"),
]


def migrate(conn):
    for table, col, definition in MIGRATIONS:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        if col not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_docs_wo ON documents(wo_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_docs_asset ON documents(asset_id)")
    conn.commit()


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


_conn = None


def get_conn():
    global _conn
    if _conn is None:
        _conn = connect()
        _conn.executescript(SCHEMA)
        migrate(_conn)
    return _conn


def close():
    """Stäng anslutningen (används vid återställning av säkerhetskopia)."""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def backup_to(path):
    """Konsistent kopia av databasen till en fil, även medan programmet används."""
    with _lock:
        dst = sqlite3.connect(path)
        get_conn().backup(dst)
        dst.close()


@contextmanager
def tx():
    conn = get_conn()
    with _lock:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def q(sql, params=()):
    with _lock:
        return [dict(r) for r in get_conn().execute(sql, params).fetchall()]


def q1(sql, params=()):
    rows = q(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    with tx() as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def get_setting(key, default=None):
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def set_setting(key, value):
    execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, None if value is None else str(value)))


def log(message, level="info"):
    execute("INSERT INTO log(level, message) VALUES(?,?)", (level, message))
    execute("DELETE FROM log WHERE id NOT IN (SELECT id FROM log ORDER BY id DESC LIMIT 500)")
