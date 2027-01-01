"""Wer was lesen darf: geschützte Ordner, Anmeldepflicht, Browser-Profile.

Ein geschützter Ordner gilt mit allem darin nur für die eingetragenen Konten.
Geprüft wird bei jeder Abfrage direkt am Pfad des Buchs. So ist auch ein
gerade erst gefundenes Buch sofort geschützt.
"""

import sqlite3
from collections import defaultdict


def _covers(table: str) -> str:
    return f"({table}.path = l.path OR substr({table}.path, 1, length(l.path) + 1) = l.path || '/')"


def locked(table: str = "b") -> str:
    """SQL-Bedingung: Das Buch liegt in einem geschützten Ordner."""
    return f"EXISTS (SELECT 1 FROM locks l WHERE {_covers(table)})"


def allowed(user: dict, table: str = "b") -> str:
    """SQL-Bedingung: Dieser Benutzer darf das Buch sehen."""
    if user["role"] == "admin":
        return "1"
    return (
        f"NOT EXISTS (SELECT 1 FROM locks l WHERE {_covers(table)}"
        " AND NOT EXISTS (SELECT 1 FROM lock_users lu"
        f" WHERE lu.lock_id = l.id AND lu.user_id = {int(user['id'])}))"
    )


def inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def folders(db: sqlite3.Connection) -> list[str]:
    """Alle Ordner, in denen Bücher liegen, auch wenn das NAS gerade aus ist."""
    result = set()
    for row in db.execute("SELECT path FROM books WHERE NOT missing"):
        parts = row["path"].split("/")
        result |= {"/".join(parts[:n]) for n in range(1, len(parts))}
    return sorted(result)


def set_users(db: sqlite3.Connection, lock_id: int, users: list[int]) -> None:
    db.execute("DELETE FROM lock_users WHERE lock_id = ?", (lock_id,))
    db.executemany(
        "INSERT INTO lock_users SELECT ?, id FROM users WHERE id = ? AND NOT guest",
        [(lock_id, user) for user in set(users)],
    )


def add_lock(db: sqlite3.Connection, path: str, users: list[int]) -> None:
    lock_id = db.execute("INSERT INTO locks (path) VALUES (?)", (path,)).lastrowid
    set_users(db, lock_id, users)


def move_locks(db: sqlite3.Connection, source: str, target: str) -> None:
    """Beim Umzug im Dateimanager zieht der Schutz mit um."""
    for lock in db.execute("SELECT id, path FROM locks").fetchall():
        if inside(lock["path"], source):
            path = target + lock["path"].removeprefix(source)
            db.execute("UPDATE locks SET path = ? WHERE id = ?", (path, lock["id"]))


def follow_renames(db: sqlite3.Connection, present: set[str], renamed: dict[str, str]) -> None:
    """Erkennt, dass ein geschützter Ordner auf dem NAS umbenannt wurde.

    present sind unveränderte Bücher, renamed ordnet neuen Pfaden die alten zu.
    Nur wenn der alte Ordner ganz verschwunden ist und der neue vorher keine
    Bücher hatte, war es ein Umbenennen und kein Herausnehmen einzelner Bücher.
    """
    for lock in db.execute("SELECT id, path FROM locks").fetchall():
        old = lock["path"]
        if any(inside(path, old) for path in [*present, *renamed]):
            continue
        targets = set()
        for new, before in renamed.items():
            if inside(before, old):
                depth = before.removeprefix(old).count("/")
                targets.add(new.rsplit("/", depth)[0] if new.count("/") >= depth else "")
        targets = [
            t for t in sorted(targets - {""}) if not any(inside(path, t) for path in present)
        ]
        users = [
            r["user_id"]
            for r in db.execute("SELECT user_id FROM lock_users WHERE lock_id = ?", (lock["id"],))
        ]
        with db:
            for number, target in enumerate(targets):
                if number == 0:
                    db.execute("UPDATE locks SET path = ? WHERE id = ?", (target, lock["id"]))
                else:
                    add_lock(db, target, users)


def overview(db: sqlite3.Connection) -> list[dict]:
    users = defaultdict(list)
    for row in db.execute("SELECT * FROM lock_users ORDER BY user_id"):
        users[row["lock_id"]].append(row["user_id"])
    paths = [r["path"] for r in db.execute("SELECT path FROM books WHERE NOT missing")]
    return [
        {
            **dict(lock),
            "users": users[lock["id"]],
            "count": sum(inside(path, lock["path"]) for path in paths),
        }
        for lock in db.execute("SELECT id, path FROM locks ORDER BY path").fetchall()
    ]


def login_required(db: sqlite3.Connection) -> bool:
    row = db.execute("SELECT value FROM settings WHERE key = 'login_required'").fetchone()
    return bool(row and row["value"] == "1")


def require_login(db: sqlite3.Connection, required: bool) -> None:
    with db:
        db.execute(
            "INSERT OR REPLACE INTO settings VALUES ('login_required', ?)", (str(int(required)),)
        )


def reading_state(db: sqlite3.Connection, user_id: int) -> dict:
    """Wie viel sich ein Browser ohne Anmeldung gemerkt hat."""
    row = db.execute(
        "SELECT (SELECT count(*) FROM progress WHERE user_id = :id) AS books,"
        " (SELECT count(*) FROM bookmarks WHERE user_id = :id) AS bookmarks,"
        " (SELECT count(*) FROM favorites WHERE user_id = :id) AS favorites,"
        " (SELECT count(*) FROM hidden_series WHERE user_id = :id) AS hidden_series,"
        " (SELECT count(*) FROM lists WHERE user_id = :id) AS lists",
        {"id": user_id},
    ).fetchone()
    return dict(row)


def take_over(db: sqlite3.Connection, guest_id: int, user_id: int) -> None:
    """Zieht den Lesestand eines Browsers in ein Konto um; der neuere Stand gewinnt."""
    both = (user_id, guest_id)
    with db:
        db.execute(
            "INSERT INTO progress"
            " (user_id, book_id, page, completed, updated_at, hidden, started_at)"
            " SELECT ?, book_id, page, completed, updated_at, hidden, started_at"
            " FROM progress"
            " WHERE user_id = ? ON CONFLICT DO UPDATE SET"
            " page = CASE WHEN excluded.updated_at > updated_at THEN excluded.page ELSE page END,"
            " hidden = CASE WHEN excluded.updated_at > updated_at THEN excluded.hidden"
            " ELSE hidden END,"
            " completed = max(completed, excluded.completed),"
            " updated_at = max(updated_at, excluded.updated_at),"
            " started_at = min(started_at, excluded.started_at)",
            both,
        )
        for table in (
            "bookmarks",
            "series_settings",
            "book_settings",
            "favorites",
            "hidden_series",
            "lists",
        ):
            db.execute(f"UPDATE OR IGNORE {table} SET user_id = ? WHERE user_id = ?", both)
        db.execute("DELETE FROM users WHERE id = ? AND guest", (guest_id,))
