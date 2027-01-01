"""Erkennt, ob eine Serie wie ein Manga oder wie ein Comic gelesen wird.

Das Verlässlichste zuerst: von Hand gewählt, ComicInfo.xml, Name des Ordners,
Herkunft laut AniList. Hilft nichts davon, entscheidet die Farbe der Seiten:
Comics sind meist durchgehend farbig, Mangas bis auf wenige Seiten schwarz-weiß.
"""

import io
import json
import sqlite3
from pathlib import PurePosixPath

from PIL import Image

from .archive import Book, BookError

FOLDERS = {"comic": "ltr", "comics": "ltr", "manga": "rtl", "mangas": "rtl"}
COUNTRIES = {"JP": "rtl", "KR": "ltr", "CN": "ltr"}
SAMPLES = 8
COLORFUL = 6  # mittlere Abweichung vom Grauton, auf der Skala bis 128


def known(db: sqlite3.Connection, series_id: int) -> str | None:
    """Leserichtung ohne Blick auf die Seiten; None, wenn nichts darauf hinweist."""
    row = db.execute(
        "SELECT s.path, s.direction, e.direction AS own, m.info FROM series s"
        " LEFT JOIN edits e ON e.series_id = s.id LEFT JOIN metadata m ON m.series_id = s.id"
        " WHERE s.id = ?",
        (series_id,),
    ).fetchone()
    parts = reversed(PurePosixPath(row["path"]).parts)
    folder = next((FOLDERS[p.casefold()] for p in parts if p.casefold() in FOLDERS), None)
    country = json.loads(row["info"] or "{}").get("country")
    return row["own"] or row["direction"] or folder or COUNTRIES.get(country)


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
