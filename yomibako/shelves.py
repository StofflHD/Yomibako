"""Fasst dieselbe Serie aus dem NAS und dem lokalen Ordner zusammen.

Jedes Buch behält seine eigentliche Serie (series_id, der Ordner). Angezeigt
wird es unter shelf_id: normalerweise dieselbe Serie, bei gleichem Titel auf
beiden Seiten die vom NAS. Gibt es ein Buch doppelt, wird die Kopie auf dem
NAS ausgeblendet (hidden_by), denn die lokale ist immer erreichbar.
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import PurePosixPath

from . import edits
from .archive import book_title, natural_key

# So beginnen in der Datenbank Pfade aus dem lokalen Ordner (Uploads).
# Im normalen Medienordner werden Namen mit @ übersprungen, es gibt also keine
# Verwechslung.
LOCAL = "@lokal/"

# Bedingung für Bücher, die in der Bibliothek erscheinen.
VISIBLE = "NOT b.missing AND b.hidden_by IS NULL"


def fresh(table: str = "b") -> str:
    """SQL-Bedingung: Band kam dazu, nachdem :user die Serie begonnen hat, und ist noch zu.

    Nach 30 Tagen ist auch ein ungeöffneter Band nicht mehr neu.
    """
    return (
        f"({table}.error IS NULL AND {table}.added_at > strftime('%s', 'now') - 30 * 86400"
        f" AND NOT EXISTS (SELECT 1 FROM progress o WHERE o.book_id = {table}.id"
        " AND o.user_id = :user)"
        " AND EXISTS (SELECT 1 FROM progress q JOIN books r ON r.id = q.book_id"
        f" WHERE q.user_id = :user AND r.shelf_id = {table}.shelf_id"
        f" AND q.started_at < {table}.added_at))"
    )


def arrange(db: sqlite3.Connection) -> None:
    with db:
        # Lokaler und NAS-Scan können gleichzeitig hier ankommen.
        db.execute("BEGIN IMMEDIATE")
        books = db.execute(
            "SELECT b.id, b.series_id, b.shelf_id, b.hidden_by, b.path, b.title, b.position,"
            " b.page_count, b.error, b.added_at, b.kind, b.file_info, b.edits,"
            " s.folder_title AS series"
            " FROM books b JOIN series s ON s.id = b.series_id WHERE NOT b.missing"
        ).fetchall()
        remote = defaultdict(set)
        for book in books:
            if not book["path"].startswith(LOCAL):
                remote[book["series"].casefold()].add(book["series_id"])

        shelves = defaultdict(list)
        for book in books:
            shelf = book["series_id"]
            matches = remote.get(book["series"].casefold(), ())
            # Bei mehreren gleichnamigen Serien auf dem NAS nicht raten.
            if book["path"].startswith(LOCAL) and len(matches) == 1:
                (shelf,) = matches
            shelves[shelf].append(book)
            if shelf != book["shelf_id"]:
                db.execute("UPDATE books SET shelf_id = ? WHERE id = ?", (shelf, book["id"]))
                db.execute(
                    "INSERT OR IGNORE INTO series_settings"
                    " (user_id, series_id, mode, direction, fit, crop)"
                    " SELECT user_id, ?, mode, direction, fit, crop FROM series_settings"
                    " WHERE series_id = ?",
                    (shelf, book["shelf_id"]),
                )
                db.execute(
                    "INSERT OR IGNORE INTO metadata"
                    " (series_id, anilist_id, summary, writer, info, search, cover_url, summary_de,"
                    " comicvine_id, gcd_id)"
                    " SELECT ?, anilist_id, summary, writer, info, search, cover_url, summary_de,"
                    " comicvine_id, gcd_id"
                    " FROM metadata WHERE series_id = ?",
                    (shelf, book["shelf_id"]),
                )
                db.execute(
                    "INSERT OR IGNORE INTO edits"
                    " SELECT ?, title, writer, summary, summary_de, cover, cover_version, direction"
                    " FROM edits WHERE series_id = ?",
                    (shelf, book["shelf_id"]),
                )
                for table in ("favorites", "hidden_series"):
                    db.execute(
                        f"INSERT OR IGNORE INTO {table}"
                        f" SELECT user_id, ? FROM {table} WHERE series_id = ?",
                        (shelf, book["shelf_id"]),
                    )
                edits.apply(db, shelf)
        for group in shelves.values():
            arrange_shelf(db, group)


def file_title(book: sqlite3.Row) -> str:
    """Der Titel ohne eigene Änderungen; daran sind zwei Kopien zu erkennen."""
    if book["edits"] == "{}":
        return book["title"].casefold()
    return book_title(book["path"], book["kind"], json.loads(book["file_info"])).casefold()


def arrange_shelf(db: sqlite3.Connection, books: list[sqlite3.Row]) -> None:
    local = {
        (file_title(b), b["page_count"]): b["id"]
        for b in books
        if b["path"].startswith(LOCAL) and not b["error"]
    }
    mixed = len({b["series_id"] for b in books}) > 1
    order = sorted(books, key=lambda b: natural_key(PurePosixPath(b["path"]).name))
    for position, book in enumerate(order):
        twin = None
        if mixed and not book["path"].startswith(LOCAL) and not book["error"]:
            twin = local.get((file_title(book), book["page_count"]))
        if twin != book["hidden_by"]:
            db.execute("UPDATE books SET hidden_by = ? WHERE id = ?", (twin, book["id"]))
        if twin:
            # Dasselbe Buch noch einmal ist kein neues.
            db.execute(
                "UPDATE books SET added_at = min(added_at, ?) WHERE id = ?",
                (book["added_at"], twin),
            )
            hand_over(db, book["id"], twin)
        elif book["hidden_by"]:
            # Die lokale Kopie wurde gelöscht: Der Fortschritt geht zurück.
            gone = db.execute(
                "SELECT 1 FROM books WHERE id = ? AND missing", (book["hidden_by"],)
            ).fetchone()
            if gone:
                hand_over(db, book["hidden_by"], book["id"])
        if mixed and position != book["position"]:
            db.execute("UPDATE books SET position = ? WHERE id = ?", (position, book["id"]))


def hand_over(db: sqlite3.Connection, source: int, target: int) -> None:
    """Gibt Fortschritt, Lesezeichen, Seitenpaare und Listenplätze an die andere Kopie weiter."""
    db.execute(
        "INSERT INTO progress"
        " (user_id, book_id, page, completed, updated_at, hidden, started_at)"
        " SELECT user_id, ?, page, completed, updated_at, hidden, started_at"
        " FROM progress"
        " WHERE book_id = ? ON CONFLICT DO UPDATE SET"
        " page = CASE WHEN excluded.updated_at > updated_at THEN excluded.page ELSE page END,"
        " hidden = CASE WHEN excluded.updated_at > updated_at THEN excluded.hidden"
        " ELSE hidden END,"
        " completed = max(completed, excluded.completed),"
        " updated_at = max(updated_at, excluded.updated_at),"
        " started_at = min(started_at, excluded.started_at)",
        (target, source),
    )
    db.execute("UPDATE OR IGNORE bookmarks SET book_id = ? WHERE book_id = ?", (target, source))
    db.execute(
        "INSERT OR IGNORE INTO book_settings SELECT user_id, ?, solo FROM book_settings"
        " WHERE book_id = ?",
        (target, source),
    )
    db.execute("UPDATE OR IGNORE list_books SET book_id = ? WHERE book_id = ?", (target, source))
    for table in ("progress", "bookmarks", "book_settings", "list_books"):
        db.execute(f"DELETE FROM {table} WHERE book_id = ?", (source,))


def purge(db: sqlite3.Connection, book_ids: list[int], offline: bool = False) -> list[int]:
    """Entfernt verschwundene Bücher samt Fortschritt, mit offline auch alle auf dem NAS."""
    removed = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        for book_id in book_ids:
            deleted = db.execute(
                "DELETE FROM books WHERE id = ? AND (missing OR (? AND substr(path, 1, ?) != ?))",
                (book_id, offline, len(LOCAL), LOCAL),
            )
            if deleted.rowcount:
                db.execute("UPDATE books SET hidden_by = NULL WHERE hidden_by = ?", (book_id,))
                removed.append(book_id)
        db.execute("DELETE FROM series WHERE id NOT IN (SELECT series_id FROM books)")
        db.execute(
            "UPDATE books SET shelf_id = series_id WHERE shelf_id NOT IN (SELECT id FROM series)"
        )
    return removed
