"""Gemeinsames für Quellen mit Comicdaten: Abfragen, Hefte zuordnen, Ergebnis speichern.

Gefragt wird nur auf Klick des Admins. Übertragen werden Suchbegriff und Nummern der
Reihe, sonst nichts. Das Vorgehen folgt dem von ComicTagger: Titel vergleichen,
Heftnummer suchen und mit einem Fingerabdruck der Cover entscheiden.
"""

import difflib
import io
import json
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import PurePosixPath

from PIL import Image, ImageChops

from . import direction, gaps
from .access import locked
from .archive import dumps
from .shelves import VISIBLE

MAX_ANSWER = 20 * 1024 * 1024
# Abstand zweier Cover-Fingerabdrücke aus 64 Bit
SIMILAR = 16
CLEARLY_BETTER = 4


class ComicError(Exception):
    def __init__(self, message: str, status: int = 502, code: int | None = None):
        super().__init__(message)
        self.status = status
        self.code = code  # was die Quelle geantwortet hat


class Source:
    """Eine Quelle. Der Zugang (key) kommt bei jeder Abfrage mit und steht in keiner Meldung."""

    id = name = ""
    picture_hosts: tuple[str, ...] = ()  # samt ihren Unteradressen
    column = ""  # Spalte in metadata
    max_candidates = 10

    def __init__(self, url: str, spacing: float = 1.0):
        self.url = url.rstrip("/")
        self.spacing = spacing  # Pause zwischen zwei Abfragen, um niemanden zu überlasten
        self._answers: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._pictures: OrderedDict[str, str] = OrderedDict()
        self._lock, self._turn = threading.Lock(), threading.Lock()
        self._next = 0.0

    # Was jede Quelle selbst mitbringt
    def search(self, key: str, text: str, language: str = "") -> list[dict]:
        raise NotImplementedError

    def volume(self, key: str, volume_id: int) -> dict:
        raise NotImplementedError

    def issues(self, key: str, volumes: list[int], number: str | None = None) -> list[dict]:
        """Alle Hefte einer Reihe oder ein bestimmtes Heft mehrerer Reihen."""
        raise NotImplementedError

    def tags(self, key: str, issue_id: int) -> dict[str, str]:
        """Alle Angaben zu einem Heft, in den Feldern von ComicInfo.xml."""
        raise NotImplementedError

    def picture(self, name: str) -> bytes:
        """Ein Cover aus der letzten Suche, etwa „v123“ oder „i456“."""
        url = self._pictures.get(name)
        if not url:
            raise ComicError("Kein Cover vorhanden.", 404)
        parts, own = urllib.parse.urlsplit(url), urllib.parse.urlsplit(self.url)
        host = parts.hostname or ""
        official = parts.scheme == "https" and f".{host}".endswith(
            tuple(f".{h}" for h in self.picture_hosts)
        )
        if not official and (parts.scheme, parts.netloc) != (own.scheme, own.netloc):
            raise ComicError("Unbekannte Adresse für das Cover.")
        return self._fetch(url)

    def _remember(self, name: str, url: str | None) -> bool:
        if not url:
            return False
        with self._lock:
            self._pictures[name] = url
            self._pictures.move_to_end(name)
            while len(self._pictures) > 5000:
                self._pictures.popitem(last=False)
        return True

    def _cached(self, known: str, ask) -> dict:
        """Gleiche Abfragen beantwortet eine Stunde lang der Speicher, das schont das Kontingent."""
        with self._lock:
            when, answer = self._answers.get(known, (0.0, None))
        if answer and time.monotonic() - when < 3600:
            return answer
        with self._turn:
            wait = self._next - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                answer = ask()
            finally:
                self._next = time.monotonic() + self.spacing
        with self._lock:
            self._answers[known] = (time.monotonic(), answer)
            while len(self._answers) > 100:
                self._answers.popitem(last=False)
        return answer

    def forget(self) -> None:
        with self._lock:
            self._answers.clear()

    def _json(self, *args, **kwargs) -> dict:
        try:
            answer = json.loads(self._fetch(*args, **kwargs))
        except ValueError as exc:
            raise ComicError(f"{self.name} hat unverständlich geantwortet.") from exc
        if not isinstance(answer, dict):
            raise ComicError(f"{self.name} hat unverständlich geantwortet.")
        return answer

    def _fetch(self, url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
        # Adresse und Kopfzeilen enthalten den Zugang und dürfen in keiner Meldung stehen.
        headers = {"User-Agent": "Yomibako"} | (headers or {})
        request = urllib.request.Request(url, headers=headers, data=data)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read(MAX_ANSWER + 1)
        except urllib.error.HTTPError as exc:
            raise self._problem(exc.code) from None
        except OSError:
            raise ComicError(f"{self.name} ist nicht erreichbar.") from None
        if len(raw) > MAX_ANSWER:
            raise ComicError(f"Die Antwort ist zu groß: {self.name}")
        return raw

    def _problem(self, code: int) -> ComicError:
        if code in (420, 429):
            return ComicError(
                f"Die erlaubten Abfragen sind aufgebraucht, versuch es später erneut: {self.name}",
                429,
                code,
            )
        if code == 401:
            return ComicError(f"{self.name} lehnt den Zugang ab.", 400, code)
        if code == 404:
            return ComicError(f"Nicht gefunden: {self.name}", 404, code)
        where = f"{self.name}, {code}"
        return ComicError(f"Die Abfrage ist fehlgeschlagen: {where}", code=code)


def names(values) -> str:
    # Das Komma trennt in ComicInfo.xml die Namen.
    return ", ".join(dict.fromkeys(v.replace(",", "") for v in values if v))


# --- Vergleichen -------------------------------------------------------------


def plain_words(title: str) -> str:
    """Kleinbuchstaben ohne Akzente, Satzzeichen und Klammerzusätze."""
    title = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title) or title
    title = unicodedata.normalize("NFKD", title.casefold()).replace("'", "").replace("’", "")
    title = "".join(c if c.isalnum() else " " for c in title if unicodedata.category(c) != "Mn")
    return re.sub(r"\b(the|a|an|and|der|die|das|und)\b", " ", title) if title.strip() else title


def similar(a: str, b: str) -> float:
    a, b = (" ".join(plain_words(t).split()) for t in (a, b))
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def year_of(path: str, info: dict) -> int | None:
    """Jahr des Hefts, notfalls aus „Batman 012 (2016).cbz“."""
    if (info.get("year") or "").isdecimal():
        return int(info["year"])
    found = re.findall(r"\(((?:19|20)\d\d)\)", PurePosixPath(path).name)
    return int(found[-1]) if found else None


def number_of(book: sqlite3.Row, alone: bool) -> str | None:
    info = json.loads(book["info"])
    if "number" in info:
        return normal(info["number"])
    found = gaps.numbers(book["path"], book["kind"], info)
    if found and len(found[2]) == 1:
        return str(*found[2])
    return "1" if alone else None  # ein Einzelband


def normal(number: str) -> str:
    """„007“ und „7“ sind dasselbe Heft."""
    return re.sub(r"^0+(?=\d)", "", number.strip()).casefold()


def pair(books: list[sqlite3.Row], issues: list[dict]) -> list[dict]:
    """Zu jedem Buch das Heft mit derselben Nummer; done heißt schon übernommen."""
    by_number, urls = {}, {i["id"]: i["url"] for i in issues}
    for issue in issues:
        by_number.setdefault(normal(issue["number"]), issue["id"])
    alone = len(books) == 1
    result = []
    for book in books:
        issue_id = by_number.get(number_of(book, alone) or "")
        if alone and len(issues) == 1:
            issue_id = issues[0]["id"]  # Einzelbände haben oft keine Nummer
        done = bool(issue_id) and json.loads(book["info"]).get("web") == urls[issue_id]
        result.append({"book_id": book["id"], "issue_id": issue_id, "done": done})
    return result


def candidates(title: str, year: int | None, volumes: list[dict], most: int = 10) -> list[dict]:
    """Reihen, deren Name und Beginn passen; die wahrscheinlichsten zuerst."""
    told = re.search(r"\(((?:19|20)\d\d)\)", title)
    begun = int(told[1]) if told else None
    fitting = []
    for volume in volumes:
        likeness = max(similar(title, name) for name in [volume["title"], *volume["aliases"]])
        if likeness < 0.9 or (year and volume["year"] and volume["year"] > year + 1):
            continue
        fitting.append((volume["year"] == begun if begun else False, likeness, volume))
    fitting.sort(key=lambda f: (f[0], f[1]), reverse=True)
    if fitting and fitting[0][0]:
        fitting = [f for f in fitting if f[0]]
    return [f[2] for f in fitting[:most]]


def fingerprints(raw: bytes) -> list[int]:
    """Ein Cover als 64 Bit; bei Doppelseiten und schwarzen Rändern auch ohne diese."""
    with Image.open(io.BytesIO(raw)) as image:
        image = image.convert("RGB")
    views = [image]
    if image.width > image.height:
        views.append(image.crop((image.width // 2, 0, image.width, image.height)))
    bright = ImageChops.add(image, image, 2.0, -50).getbbox()
    if bright and (bright[2] - bright[0]) * (bright[3] - bright[1]) < 0.8 * (
        image.width * image.height
    ):
        views.append(image.crop(bright))
    return [average_hash(view) for view in views]


def average_hash(image: Image.Image) -> int:
    pixels = image.resize((8, 8), Image.Resampling.LANCZOS).convert("L").tobytes()
    mean = sum(pixels) / len(pixels)
    return sum((value > mean) << n for n, value in enumerate(pixels))


def distance(own: bytes, other: bytes) -> int:
    """0 heißt gleich, ab etwa 16 sind es verschiedene Cover."""
    try:
        return min((a ^ b).bit_count() for a in fingerprints(own) for b in fingerprints(other))
    except (OSError, ValueError, Image.DecompressionBombError):
        return 64


def clear_winner(distances: list[tuple[int, int]]) -> int | None:
    """Kennung mit dem besten Cover, sofern der Abstand zu den übrigen reicht."""
    ranked = sorted((score, number) for number, score in distances)
    if not ranked or ranked[0][0] > SIMILAR:
        return None
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < CLEARLY_BETTER:
        return None
    return ranked[0][1]


# --- Gespeicherte Daten ------------------------------------------------------


def store(db: sqlite3.Connection, series_id: int, source: Source, volume: dict) -> None:
    """Angaben zur ganzen Reihe; das Cover bleibt das aus dem Buch."""
    info = {k: volume[k] for k in ("url", "title", "publisher", "year", "count")}
    info["source"] = source.name
    search = "\n".join([volume["title"], *volume["aliases"], volume["publisher"]]).casefold()
    with db:
        db.execute(
            f"INSERT OR REPLACE INTO metadata (series_id, {source.column}, summary, info, search)"
            " VALUES (?, ?, ?, ?, ?)",
            (series_id, volume["id"], volume["summary"], dumps(info), search),
        )


def skip(db: sqlite3.Connection, series_id: int) -> None:
    """Keine Reihe passt: Die Serie steht nicht mehr an."""
    with db:
        db.execute(
            "INSERT INTO metadata (series_id, comicvine_id) VALUES (?, 0)"
            " ON CONFLICT DO UPDATE SET comicvine_id = 0",
            (series_id,),
        )


def remove(db: sqlite3.Connection, series_id: int) -> None:
    with db:
        db.execute("DELETE FROM metadata WHERE series_id = ? AND anilist_id IS NULL", (series_id,))


def open_series(db: sqlite3.Connection) -> list[dict]:
    """Comics ohne Zuordnung, geschützte ausgenommen."""
    comics = direction.comics(db)
    rows = db.execute(
        f"SELECT s.id, s.title FROM series s WHERE EXISTS ("
        f"   SELECT 1 FROM books b WHERE b.shelf_id = s.id AND {VISIBLE})"
        " AND NOT EXISTS (SELECT 1 FROM metadata m WHERE m.series_id = s.id"
        "   AND coalesce(m.gcd_id, m.comicvine_id, m.anilist_id) IS NOT NULL)"
        f" AND NOT EXISTS (SELECT 1 FROM books b WHERE b.shelf_id = s.id AND {locked()})"
        " ORDER BY s.sort_key"
    )
    return [dict(r) for r in rows if r["id"] in comics]


# --- Zugänge in den Einstellungen --------------------------------------------


def access(db: sqlite3.Connection, source: str) -> str | None:
    """Schlüssel oder Token; leer heißt ohne Konto, None heißt ausgeschaltet."""
    row = db.execute("SELECT value FROM settings WHERE key = ?", (source,)).fetchone()
    return row["value"] if row else None


def save_access(db: sqlite3.Connection, source: str, key: str | None) -> None:
    with db:
        db.execute("DELETE FROM settings WHERE key = ?", (source,))
        if key is not None:
            db.execute("INSERT INTO settings VALUES (?, ?)", (source, key))
