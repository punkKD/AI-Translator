"""Accounts: people, their roles, login sessions and invite codes.

Logging in is optional. Without an account the app works as before and
history belongs to the phone (its device id). With one, history, saved
words and phrases belong to the account and follow the person to any phone.
The glossary and translation memory stay shared by everyone either way.

Roles:
  user    translates, keeps history and saved words.
  editor  can also edit the shared glossary.
  admin   can also invite people and change their roles.

New accounts need an invite code an admin made. The very first admin is
created in the app with ADMIN_PIN from .env, while no accounts exist yet.

Storage is one SQLite file (ACCOUNTS_DB, default /app/data/accounts.db).
Passwords are hashed with scrypt; login tokens and invite codes are only
stored as SHA-256 hashes, so a copy of the file can't be used to log in.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

DB_PATH = Path(os.getenv("ACCOUNTS_DB", "/app/data/accounts.db"))

ROLES = ("user", "editor", "admin")
GLOSSARY_ROLES = ("editor", "admin")
COOKIE = "kd_session"
SESSION_DAYS = 90
INVITE_DAYS = 7
MIN_PASSWORD = 8
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
SYNC_KINDS = ("words", "phrases")
MAX_SYNC_BYTES = 2_000_000

# Wrong passwords: after MAX_FAILURES for one username, that username is
# locked for LOCKOUT_SECONDS (the rate limits cover guessing many names).
MAX_FAILURES = 5
LOCKOUT_SECONDS = 600

DAY = 24 * 60 * 60


class AccountError(Exception):
    """A problem to show the person, e.g. "That username is taken."."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None
_failures: dict[str, tuple[int, float]] = {}


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA foreign_keys = ON")
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                disabled INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS invites (
                code_hash TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                used_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                used_at REAL,
                label TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS user_data (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                data TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (user_id, kind)
            );
            """
        )
        _conn.commit()
    return _conn


def reset_for_tests(path: Path) -> None:
    global _conn, DB_PATH
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        DB_PATH = path
        _failures.clear()


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ------------------------------------------------------------- passwords --

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(test.hex(), digest)
    except (ValueError, TypeError):
        return False


# A real hash to check against when the username doesn't exist, so a
# wrong username takes as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def _valid_new_login(username: str, password: str) -> str:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise AccountError("Usernames are 3-32 letters, numbers, dots, dashes or underscores.")
    if len(password or "") < MIN_PASSWORD:
        raise AccountError(f"Passwords need at least {MIN_PASSWORD} characters.")
    return username


# ----------------------------------------------------------------- users --

def public_user(row) -> dict:
    return {"id": row["id"], "username": row["username"], "role": row["role"], "disabled": bool(row["disabled"])}


def user_count() -> int:
    with _lock:
        return _db().execute("SELECT COUNT(*) FROM users").fetchone()[0]


def setup_needed() -> bool:
    return user_count() == 0


def _insert_user(username: str, password: str, role: str) -> dict:
    db = _db()
    try:
        cur = db.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (username, hash_password(password), role, time.time()),
        )
    except sqlite3.IntegrityError:
        raise AccountError("That username is taken.")
    return public_user(db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone())


def create_first_admin(pin: str, admin_pin: str, username: str, password: str) -> dict:
    """The first account, made with ADMIN_PIN while there are no accounts."""
    username = _valid_new_login(username, password)
    if not admin_pin:
        raise AccountError("Set ADMIN_PIN in the server's .env first.", 503)
    if not hmac.compare_digest((pin or "").strip().encode(), admin_pin.encode()):
        raise AccountError("Wrong PIN.", 401)
    with _lock:
        if user_count():
            raise AccountError("The first admin already exists. Log in instead.", 409)
        user = _insert_user(username, password, "admin")
        _db().commit()
        return user


def sign_up(code: str, username: str, password: str) -> dict:
    username = _valid_new_login(username, password)
    with _lock:
        db = _db()
        invite = db.execute("SELECT * FROM invites WHERE code_hash = ?", (_sha((code or "").strip()),)).fetchone()
        if invite is None or invite["used_by"] is not None or invite["expires_at"] < time.time():
            raise AccountError("That invite code doesn't work. It may be used or expired; ask for a new one.")
        user = _insert_user(username, password, invite["role"])
        db.execute("UPDATE invites SET used_by = ?, used_at = ? WHERE code_hash = ?", (user["id"], time.time(), invite["code_hash"]))
        db.commit()
        return user


def log_in(username: str, password: str) -> dict:
    key = (username or "").strip().lower()
    now = time.time()
    with _lock:
        count, until = _failures.get(key, (0, 0.0))
        if until > now:
            minutes = int((until - now) // 60) + 1
            raise AccountError(f"Too many wrong passwords. Try again in {minutes} min.", 429)
        row = _db().execute("SELECT * FROM users WHERE username = ?", (key,)).fetchone()
    ok = check_password(password or "", row["password_hash"] if row else _DUMMY_HASH) and row is not None
    with _lock:
        if not ok:
            count += 1
            _failures[key] = (0, now + LOCKOUT_SECONDS) if count >= MAX_FAILURES else (count, 0.0)
            raise AccountError("Wrong username or password.", 401)
        _failures.pop(key, None)
        if row["disabled"]:
            raise AccountError("This account is switched off. Ask an admin.", 403)
        return public_user(row)


def get_user(user_id: int) -> Optional[dict]:
    with _lock:
        row = _db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return public_user(row) if row else None


def list_users() -> list[dict]:
    with _lock:
        rows = _db().execute("SELECT * FROM users ORDER BY username COLLATE NOCASE").fetchall()
    return [public_user(r) for r in rows]


def _admins_left(excluding: int) -> int:
    return _db().execute(
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0 AND id != ?", (excluding,)
    ).fetchone()[0]


def update_user(user_id: int, role: Optional[str] = None, disabled: Optional[bool] = None) -> dict:
    with _lock:
        db = _db()
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise AccountError("No such account.", 404)
        losing_admin = row["role"] == "admin" and ((role and role != "admin") or disabled)
        if losing_admin and _admins_left(user_id) == 0:
            raise AccountError("There has to be at least one admin.")
        if role is not None:
            if role not in ROLES:
                raise AccountError("Unknown role.")
            db.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if disabled is not None:
            db.execute("UPDATE users SET disabled = ? WHERE id = ?", (int(disabled), user_id))
            if disabled:
                db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        db.commit()
        return public_user(db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def change_password(user_id: int, current: str, new: str, keep_token: Optional[str] = None) -> None:
    if len(new or "") < MIN_PASSWORD:
        raise AccountError(f"Passwords need at least {MIN_PASSWORD} characters.")
    with _lock:
        db = _db()
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not check_password(current or "", row["password_hash"]):
            raise AccountError("Your current password is wrong.", 401)
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new), user_id))
        # Log out every other phone; keep this one.
        db.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user_id, _sha(keep_token) if keep_token else ""),
        )
        db.commit()


def reset_password(user_id: int) -> str:
    """An admin resetting a forgotten password: returns a temporary one to
    pass on, and logs the account out everywhere."""
    temporary = secrets.token_urlsafe(8)
    with _lock:
        db = _db()
        cur = db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(temporary), user_id))
        if cur.rowcount == 0:
            raise AccountError("No such account.", 404)
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        db.commit()
    return temporary


def delete_user(user_id: int) -> None:
    with _lock:
        db = _db()
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return
        if row["role"] == "admin" and _admins_left(user_id) == 0:
            raise AccountError("You're the only admin. Make someone else an admin first.")
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()


# -------------------------------------------------------------- sessions --

def start_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _lock:
        db = _db()
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_sha(token), user_id, now, now + SESSION_DAYS * DAY),
        )
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        db.commit()
    return token


def user_for_token(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    with _lock:
        row = _db().execute(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ? AND users.disabled = 0",
            (_sha(token), time.time()),
        ).fetchone()
    return public_user(row) if row else None


def end_session(token: Optional[str]) -> None:
    if not token:
        return
    with _lock:
        _db().execute("DELETE FROM sessions WHERE token_hash = ?", (_sha(token),))
        _db().commit()


# --------------------------------------------------------------- invites --

def create_invite(created_by: int, role: str = "user", label: str = "") -> dict:
    if role not in ROLES:
        raise AccountError("Unknown role.")
    code = secrets.token_urlsafe(9)
    now = time.time()
    with _lock:
        _db().execute(
            "INSERT INTO invites (code_hash, role, created_by, created_at, expires_at, label) VALUES (?, ?, ?, ?, ?, ?)",
            (_sha(code), role, created_by, now, now + INVITE_DAYS * DAY, (label or "").strip()[:60]),
        )
        _db().commit()
    return {"code": code, "role": role, "expires_at": now + INVITE_DAYS * DAY, "label": (label or "").strip()[:60]}


def list_invites() -> list[dict]:
    """Open invites (not used, not expired). The codes themselves aren't
    kept, so only their first characters' hash id identifies them."""
    with _lock:
        rows = _db().execute(
            "SELECT * FROM invites WHERE used_by IS NULL AND expires_at > ? ORDER BY created_at DESC",
            (time.time(),),
        ).fetchall()
    return [
        {"id": r["code_hash"][:16], "role": r["role"], "label": r["label"], "expires_at": r["expires_at"]}
        for r in rows
    ]


def revoke_invite(invite_id: str) -> bool:
    if not re.fullmatch(r"[0-9a-f]{16}", invite_id or ""):
        return False
    with _lock:
        cur = _db().execute("DELETE FROM invites WHERE substr(code_hash, 1, 16) = ? AND used_by IS NULL", (invite_id,))
        _db().commit()
        return cur.rowcount > 0


# ---------------------------------------------------- saved words/phrases --

def get_user_data(user_id: int, kind: str) -> Optional[list]:
    with _lock:
        row = _db().execute("SELECT data FROM user_data WHERE user_id = ? AND kind = ?", (user_id, kind)).fetchone()
    return json.loads(row["data"]) if row else None


def put_user_data(user_id: int, kind: str, items: list) -> None:
    if kind not in SYNC_KINDS:
        raise AccountError("Unknown list.", 404)
    data = json.dumps(items, ensure_ascii=False)
    if len(data.encode()) > MAX_SYNC_BYTES:
        raise AccountError("That list is too big to save.", 413)
    with _lock:
        _db().execute(
            "INSERT INTO user_data (user_id, kind, data, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id, kind) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
            (user_id, kind, data, time.time()),
        )
        _db().commit()


def clear_user_data(user_id: int) -> None:
    with _lock:
        _db().execute("DELETE FROM user_data WHERE user_id = ?", (user_id,))
        _db().commit()


# ------------------------------------------------- who owns this request --

def owner_key(user: dict) -> str:
    """The id history records are stored under for an account. Records made
    without an account carry the phone's device id instead."""
    return f"u:{user['id']}"


def cookie_token(scope_or_headers) -> Optional[str]:
    """The session token from a raw ASGI scope's Cookie header."""
    headers = scope_or_headers.get("headers") or []
    for name, value in headers:
        if name.lower() == b"cookie":
            for part in value.decode("latin-1").split(";"):
                key, _, val = part.strip().partition("=")
                if key == COOKIE and val:
                    return val
    return None


def owner_for(token: Optional[str], device_id: Optional[str]) -> Optional[str]:
    """Whose data a request reads and writes: the account when logged in,
    otherwise the phone. A guest can't claim an account's id ("u:...")."""
    user = user_for_token(token)
    if user:
        return owner_key(user)
    device_id = (device_id or "").strip()
    if not device_id or device_id.startswith("u:"):
        return None
    return device_id
