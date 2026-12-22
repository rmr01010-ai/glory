import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import config as C

log = logging.getLogger("store")
TZ = timezone(timedelta(hours=6))
_lock = threading.Lock()
_conn = None


def _db():
    global _conn
    if _conn is None:
        parent = os.path.dirname(C.DB_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        _conn = sqlite3.connect(C.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
    return _conn


def init():
    with _lock:
        db = _db()
        db.execute(
            """CREATE TABLE IF NOT EXISTS settings (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL)"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS accounts (
                   uid TEXT PRIMARY KEY,
                   password TEXT NOT NULL,
                   failed_until TEXT,
                   last_err TEXT)"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS glory (
                   uid TEXT, day TEXT, points INTEGER DEFAULT 0,
                   PRIMARY KEY (uid, day))"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS events (
                   ts TEXT, uid TEXT, event TEXT, detail TEXT)"""
        )
        db.commit()
    seed_from_env()


def get_setting(key: str, default: str = "") -> str:
    with _lock:
        row = _db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str):
    with _lock:
        _db().execute(
            """INSERT INTO settings (key, value) VALUES (?,?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, str(value)),
        )
        _db().commit()


def guild_id() -> int:
    raw = get_setting("guild_id", str(C.GUILD_ID or 0)).strip()
    try:
        return int(raw) if raw else 0
    except ValueError:
        return 0


def region() -> str:
    return get_setting("region", C.REGION).strip() or C.REGION


def jwt_api() -> str:
    return get_setting("jwt_api", C.JWT_API).strip() or C.JWT_API


def daily_cap() -> int:
    raw = get_setting("daily_cap", str(C.DAILY_CAP)).strip()
    try:
        return int(raw) if raw else C.DAILY_CAP
    except ValueError:
        return C.DAILY_CAP


def seed_from_env():
    raw = os.environ.get("ACCOUNTS", "").strip()
    if not raw:
        return
    try:
        items = json.loads(raw)
    except Exception as e:
        log.error("invalid ACCOUNTS JSON: %s", e)
        return
    for acc in items:
        if "uid" in acc and "password" in acc:
            add_account(str(acc["uid"]), str(acc["password"]))


def add_account(uid: str, password: str):
    with _lock:
        _db().execute(
            "INSERT OR REPLACE INTO accounts (uid, password, failed_until, last_err) VALUES (?,?,NULL,NULL)",
            (str(uid).strip(), str(password).strip()),
        )
        _db().commit()


def delete_account(uid: str):
    with _lock:
        _db().execute("DELETE FROM accounts WHERE uid=?", (str(uid).strip(),))
        _db().commit()


def accounts():
    with _lock:
        return [dict(r) for r in _db().execute("SELECT * FROM accounts")]


def password(uid: str) -> str:
    with _lock:
        row = _db().execute("SELECT password FROM accounts WHERE uid=?", (uid,)).fetchone()
        return row["password"] if row else ""


def mark_failed(uid: str, minutes: int, err: str):
    until = (datetime.now(TZ) + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with _lock:
        _db().execute("UPDATE accounts SET failed_until=?, last_err=? WHERE uid=?",
                      (until, err[:200], uid))
        _db().commit()


def is_failed(uid: str) -> bool:
    with _lock:
        row = _db().execute("SELECT failed_until FROM accounts WHERE uid=?", (uid,)).fetchone()
    if not row or not row["failed_until"]:
        return False
    return row["failed_until"] > datetime.now(TZ).isoformat(timespec="seconds")


def day_key() -> str:
    now = datetime.now(TZ)
    if now.hour < C.RESET_HOUR:
        now -= timedelta(days=1)
    return now.strftime("%Y-%m-%d")


def glory(uid: str) -> int:
    with _lock:
        row = _db().execute("SELECT points FROM glory WHERE uid=? AND day=?",
                            (uid, day_key())).fetchone()
    return row["points"] if row else 0


def add_glory(uid: str, n: int):
    with _lock:
        _db().execute(
            """INSERT INTO glory (uid, day, points) VALUES (?,?,?)
               ON CONFLICT(uid, day) DO UPDATE SET points = points + ?""",
            (uid, day_key(), n, n),
        )
        _db().commit()


def event(uid: str, name: str, detail: str = ""):
    with _lock:
        _db().execute("INSERT INTO events (ts, uid, event, detail) VALUES (?,?,?,?)",
                      (datetime.now(TZ).isoformat(timespec="seconds"), uid, name, detail[:300]))
        _db().commit()


def snapshot():
    day = day_key()
    with _lock:
        rows = _db().execute(
            """SELECT a.uid, a.failed_until, a.last_err,
                      COALESCE(g.points, 0) AS points
               FROM accounts a
               LEFT JOIN glory g ON g.uid = a.uid AND g.day = ?""",
            (day,),
        ).fetchall()
        ev = _db().execute(
            "SELECT * FROM events ORDER BY ts DESC LIMIT 20").fetchall()
    return {
        "day": day,
        "guild_id": guild_id(),
        "region": region(),
        "jwt_api": jwt_api(),
        "cap": daily_cap(),
        "accounts": [dict(r) for r in rows],
        "recent": [dict(r) for r in ev],
        "total_today": sum(r["points"] for r in rows),
    }
