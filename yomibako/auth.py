"""Passwörter, Sitzungen und Login-Bremse."""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time

MIN_PASSWORD = 8
MAX_PASSWORD = 256
_N, _R, _P = 2**14, 8, 5
# Ein Browser-Profil verfällt nach so langer Pause; länger behalten Browser Cookies nicht.
GUEST_AGE = 400 * 86400


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    b64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(digest))


# Wird bei unbekannten Namen geprüft, damit die Antwortzeit nicht verrät,
# welche Konten es gibt.
DUMMY_HASH = hash_password(secrets.token_hex(16))


def check_username(name: str) -> str:
    name = name.strip()
    if not 1 <= len(name) <= 32 or not name.isprintable():
        raise ValueError("Der Benutzername muss 1 bis 32 Zeichen lang sein.")
    return name


def check_password(password: str) -> str:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"Das Passwort muss mindestens {MIN_PASSWORD} Zeichen lang sein.")
    return password


def create_user(db: sqlite3.Connection, username: str, password: str, role: str) -> int:
    username, password = check_username(username), check_password(password)
    try:
        with db:
            return db.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (username, hash_password(password), role, time.time()),
            ).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("Diesen Benutzernamen gibt es schon.") from None


def set_password(
    db: sqlite3.Connection, user_id: int, password: str, keep_session: int | None = None
) -> None:
    """Setzt das Passwort und meldet alle anderen Geräte ab."""
    hashed = hash_password(check_password(password))
    with db:
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed, user_id))
        db.execute(
            "DELETE FROM sessions WHERE user_id = ? AND id IS NOT ?", (user_id, keep_session)
        )


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: sqlite3.Connection, user_id: int, user_agent: str, max_age: float) -> str:
    token, now = secrets.token_urlsafe(32), time.time()
    with db:
        db.execute(
            "DELETE FROM sessions WHERE last_seen < ?"
            " AND user_id IN (SELECT id FROM users WHERE guest ="
            " (SELECT guest FROM users WHERE id = ?))",
            (now - max_age, user_id),
        )
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, user_agent, created_at, last_seen)"
            " VALUES (?, ?, ?, ?, ?)",
            (_hash_token(token), user_id, user_agent[:300], now, now),
        )
    return token


def create_guest(db: sqlite3.Connection, user_agent: str) -> str:
    """Legt ein Profil für einen Browser ohne Anmeldung an und liefert sein Token."""
    now = time.time()
    with db:
        db.execute(
            "DELETE FROM users WHERE guest AND created_at < ?"
            " AND id NOT IN (SELECT user_id FROM sessions WHERE last_seen >= ?)",
            (now - GUEST_AGE, now - GUEST_AGE),
        )
        user_id = db.execute(
            "INSERT INTO users (username, password_hash, role, created_at, guest)"
            " VALUES (?, '', 'reader', ?, 1)",
            (f"gast:{secrets.token_hex(16)}", now),
        ).lastrowid
    return create_session(db, user_id, user_agent, GUEST_AGE)


def find_session(db: sqlite3.Connection, token: str, max_age: float) -> sqlite3.Row | None:
    now = time.time()
    row = db.execute(
        "SELECT s.id AS session_id, s.last_seen, u.id, u.username,"
        " CASE WHEN u.guest THEN 'guest' ELSE u.role END AS role"
        " FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = ? AND s.last_seen >= ?",
        (_hash_token(token), now - max_age),
    ).fetchone()
    # Nicht bei jedem Seitenbild schreiben: einmal pro Stunde genügt.
    if row and now - row["last_seen"] > 3600:
        with db:
            db.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (now, row["session_id"]))
    return row


class LoginLimiter:
    """Bremst Rateversuche: höchstens `limit` Fehlversuche je Schlüssel im Zeitfenster."""

    def __init__(self, limit: int = 10, window: float = 300):
        self.limit, self.window = limit, window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.limit

    def fail(self, key: str) -> None:
        with self._lock:
            if len(self._failures) > 5000:
                for old in list(self._failures):
                    self._recent(old)
            self._failures[key] = [*self._recent(key), time.monotonic()]

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def _recent(self, key: str) -> list[float]:
        cutoff = time.monotonic() - self.window
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent
