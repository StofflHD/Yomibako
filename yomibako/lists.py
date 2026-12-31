"""Favoriten und Leselisten, je Konto oder Browser."""

import sqlite3

from .access import allowed
from .shelves import VISIBLE


def overview(db: sqlite3.Connection, user: dict) -> list[dict]:
    rows = db.execute(
        "SELECT l.id, l.name, count(b.id) AS book_count,"
        " coalesce(sum(p.completed), 0) AS read_count"
        " FROM lists l LEFT JOIN list_books i ON i.list_id = l.id"
        f" LEFT JOIN books b ON b.id = i.book_id AND {VISIBLE} AND {allowed(user)}"
        " LEFT JOIN progress p ON p.book_id = b.id AND p.user_id = l.user_id"
        " WHERE l.user_id = ? GROUP BY l.id ORDER BY l.name COLLATE NOCASE, l.id",
        (user["id"],),
    )
    return [dict(r) for r in rows]


def find(db: sqlite3.Connection, user: dict, list_id: int) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id, name FROM lists WHERE id = ? AND user_id = ?", (list_id, user["id"])
    ).fetchone()


def add(db: sqlite3.Connection, list_id: int, book_ids: list[int]) -> int:
    """Hängt Bücher hinten an und liefert, wie viele noch nicht dabei waren."""
    with db:
        last = db.execute(
            "SELECT coalesce(max(position), 0) FROM list_books WHERE list_id = ?", (list_id,)
        ).fetchone()[0]
        return sum(
            db.execute(
                "INSERT OR IGNORE INTO list_books VALUES (?, ?, ?)", (list_id, book_id, last + n)
            ).rowcount
            for n, book_id in enumerate(book_ids, 1)
        )


def reorder(db: sqlite3.Connection, list_id: int, book_ids: list[int]) -> None:
    """Nicht genannte Bücher, etwa gerade verschwundene, rutschen ans Ende."""
    known = [
        r["book_id"]
        for r in db.execute(
            "SELECT book_id FROM list_books WHERE list_id = ? ORDER BY position", (list_id,)
        )
    ]
    wanted = [b for b in dict.fromkeys(book_ids) if b in known]
    order = wanted + [b for b in known if b not in wanted]
    with db:
        db.executemany(
            "UPDATE list_books SET position = ? WHERE list_id = ? AND book_id = ?",
            [(n, list_id, b) for n, b in enumerate(order, 1)],
        )


def neighbours(db: sqlite3.Connection, user: dict, list_id: int, book_id: int) -> list | None:
    """Voriges und nächstes lesbares Buch der Liste; None, wenn das Buch nicht darin ist."""
    rows = db.execute(
        "SELECT b.id, b.title FROM list_books i JOIN lists l ON l.id = i.list_id"
        " JOIN books b ON b.id = i.book_id"
        f" WHERE l.id = ? AND l.user_id = ? AND b.error IS NULL AND {VISIBLE} AND {allowed(user)}"
        " ORDER BY i.position",
        (list_id, user["id"]),
    ).fetchall()
    books = [None, *(dict(r) for r in rows), None]
    for before, book, after in zip(books, books[1:], books[2:], strict=False):
        if book and book["id"] == book_id:
            return [before, after]
    return None
