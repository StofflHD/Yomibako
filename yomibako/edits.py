"""Von Hand geänderte Angaben zu einer Serie: Titel, Autor, Beschreibung, Leserichtung, Cover.

Sie gehen allem anderen vor, auch AniList. Die Dateien bleiben unverändert.
Alles liegt in der Datenbank und ist damit in jeder Sicherung enthalten.
"""

import sqlite3
import time
from pathlib import PurePosixPath

from .archive import sort_key

TEXTS = ("title", "writer", "summary", "summary_de", "direction")


def save(db: sqlite3.Connection, series_id: int, values: dict[str, str | None]) -> None:
    """Leere Werte stellen die automatische Angabe wieder her."""
    with db:
        db.execute("INSERT OR IGNORE INTO edits (series_id) VALUES (?)", (series_id,))
        for key in TEXTS:
            if key in values:
                text = (values[key] or "").strip() or None
                db.execute(f"UPDATE edits SET {key} = ? WHERE series_id = ?", (text, series_id))
        apply(db, series_id)


def save_cover(db: sqlite3.Connection, series_id: int, cover: bytes | None) -> None:
    with db:
        db.execute("INSERT OR IGNORE INTO edits (series_id) VALUES (?)", (series_id,))
        db.execute(
            "UPDATE edits SET cover = ?, cover_version = ? WHERE series_id = ?",
            (cover, time.time_ns() // 1_000_000, series_id),
        )


def apply(db: sqlite3.Connection, series_id: int) -> None:
    """Trägt Titel, Sortierung und Suchtext der Serie ein; ohne eigene Transaktion."""
    row = db.execute(
        "SELECT s.path, s.folder_title, s.writer, e.title, e.writer AS own_writer"
        " FROM series s LEFT JOIN edits e ON e.series_id = s.id WHERE s.id = ?",
        (series_id,),
    ).fetchone()
    title = row["title"] or row["folder_title"]
    words = [title, row["folder_title"], PurePosixPath(row["path"]).name]
    words += [row["writer"], row["own_writer"] or ""]
    db.execute(
        "UPDATE series SET title = ?, sort_key = ?, search = ? WHERE id = ?",
        (title, sort_key(title), "\n".join(words).casefold(), series_id),
    )


def summaries(row: sqlite3.Row) -> dict:
    """Beschreibung je Sprache aus eigener Fassung, Übersetzung und Original."""
    own, own_de, original = row["own_summary"], row["own_summary_de"], row["original"]
    return {
        "summary": own or original or own_de or "",
        "summary_de": own_de or row["machine_de"] or original or own or "",
        "translated": bool(row["machine_de"] and not own_de),
    }
