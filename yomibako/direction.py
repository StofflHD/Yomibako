"""Unterscheidet Mangas und Comics, für Leserichtung und Startseite.

Das Verlässlichste zuerst: von Hand gewählt, ComicInfo.xml, Name des Ordners,
Herkunft laut AniList. Hilft nichts davon, entscheidet die Farbe der Seiten:
Comics sind meist durchgehend farbig, Mangas bis auf wenige Seiten schwarz-weiß.
"""

import io
import json
import re
import sqlite3
from pathlib import PurePosixPath

from PIL import Image

from .archive import Book, BookError

FOLDERS = {"comic": "ltr", "comics": "ltr", "manga": "rtl", "mangas": "rtl"}
COUNTRIES = {"JP": "rtl", "KR": "ltr", "CN": "ltr"}
SAMPLES = 8
COLORFUL = 6  # mittlere Abweichung vom Grauton, auf der Skala bis 128


def by_folder(name: str) -> str | None:
    """Auch „Comic's“ und „Manga’s“ zählen."""
    return FOLDERS.get(re.sub("['’`´]", "", name).casefold())


def from_path(path: str) -> str | None:
    return next(filter(None, map(by_folder, reversed(PurePosixPath(path).parts))), None)


def is_collection(path: str) -> bool:
    """Ein Ordner wie „Comics“, ist keine Serie; lose Bücher darin sind je eine eigene."""
    return bool(by_folder(PurePosixPath(path).name))


def kind(row: sqlite3.Row) -> str | None:
    if row["anilist_id"] or row["comicvine_id"] or row["gcd_id"]:
        return "rtl" if row["anilist_id"] else "ltr"
    return row["reading"]


def comics(db: sqlite3.Connection) -> set[int]:
    """Serien, die als Comic gelten. Was AniList kennt, ist auch aus Korea ein Manga."""
    return {
        r["id"]
        for r in db.execute(
            "SELECT s.id, s.path, coalesce(e.direction, s.direction, s.look) AS reading,"
            " m.anilist_id, m.comicvine_id, m.gcd_id FROM series s"
            " LEFT JOIN edits e ON e.series_id = s.id"
            " LEFT JOIN metadata m ON m.series_id = s.id"
        )
        if (from_path(r["path"]) or kind(r)) == "ltr"
    }


def known(db: sqlite3.Connection, series_id: int) -> str | None:
    """Leserichtung ohne Blick auf die Seiten; None, wenn nichts darauf hinweist."""
    row = db.execute(
        "SELECT s.path, s.direction, e.direction AS own, m.info,"
        " m.comicvine_id, m.gcd_id FROM series s"
        " LEFT JOIN edits e ON e.series_id = s.id LEFT JOIN metadata m ON m.series_id = s.id"
        " WHERE s.id = ?",
        (series_id,),
    ).fetchone()
    country = json.loads(row["info"] or "{}").get("country")
    told = row["own"] or row["direction"] or from_path(row["path"]) or COUNTRIES.get(country)
    return told or ("ltr" if row["comicvine_id"] or row["gcd_id"] else None)


def look(book: Book, pages: list[str]) -> str | None:
    """Urteil nach dem Inhalt eines Buchs; None, wenn es dafür nicht reicht."""
    if told := book.info().get("direction"):
        return told
    # Umschlag, farbige Seiten am Anfang und Werbung am Ende führen in die Irre.
    inner = pages[len(pages) * 15 // 100 + 1 : len(pages) * 9 // 10]
    count = min(SAMPLES, len(inner))
    found = []
    for name in (inner[n * len(inner) // count] for n in range(count)):
        try:
            found.append(colorful(book.preview(name, 60)))
        except BookError:
            continue
    if len(found) < 3:
        return None
    return "ltr" if sum(found) * 3 >= len(found) * 2 else "rtl"


def colorful(raw: bytes) -> bool:
    """Farbig oder nur getönt? Vergilbtes Papier färbt jeden Punkt nach seiner Helligkeit."""
    with Image.open(io.BytesIO(raw)) as image:
        bands = [band.tobytes() for band in image.convert("YCbCr").split()]
    light = bands[0]
    total = sum(y * y for y in light) or 1
    error = 0.0
    for band in bands[1:]:
        tint = sum(y * (c - 128) for y, c in zip(light, band, strict=True)) / total
        error += sum((c - 128 - tint * y) ** 2 for y, c in zip(light, band, strict=True))
    return (error / len(light)) ** 0.5 > COLORFUL
