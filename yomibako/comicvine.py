"""Comicdaten von Comic Vine: Reihen suchen, Hefte über Nummer und Cover zuordnen.

Braucht einen kostenlosen Schlüssel des Admins und fragt nur auf dessen Klick.
Übertragen werden Suchbegriff, Nummern der Reihe und der Schlüssel, sonst nichts.
Das Vorgehen folgt dem von ComicTagger: Titel vergleichen, Heftnummer suchen und
mit einem Fingerabdruck der Cover entscheiden.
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
from .anilist import plain
from .archive import dumps, is_year
from .shelves import VISIBLE

MAX_ANSWER = 20 * 1024 * 1024
PICTURE_HOSTS = ("comicvine.gamespot.com", ".cbsistatic.com")
VOLUME_FIELDS = (
    "id,name,aliases,start_year,publisher,image,description,count_of_issues,site_detail_url"
)
ISSUE_FIELDS = "id,volume,issue_number,name,image,cover_date"
ROLES = {
    "writer": {"writer", "plotter", "scripter", "script"},
    "penciller": {"artist", "penciller", "penciler", "breakdowns", "pencils", "painter"},
    "inker": {"inker", "artist", "finishes", "inks", "painter"},
    "colorist": {"colorist", "colourist", "colorer", "colors", "painter"},
    "letterer": {"letterer", "letters"},
    "cover_artist": {"cover", "covers", "cover artist"},
    "editor": {"editor", "editor in chief"},
    "translator": {"translator", "translation"},
}
# Abstand zweier Cover-Fingerabdrücke aus 64 Bit
SIMILAR = 16
CLEARLY_BETTER = 4
MAX_CANDIDATES = 10


class ComicVineError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class ComicVine:
    def __init__(self, url: str, spacing: float = 1.0):
        self.url = url.rstrip("/")
        self.spacing = spacing  # Comic Vine bittet um höchstens eine Abfrage je Sekunde
        self._answers: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._pictures: OrderedDict[str, str] = OrderedDict()
        self._lock, self._turn = threading.Lock(), threading.Lock()
        self._next = 0.0

    def search(self, key: str, text: str) -> list[dict]:
        query = " ".join(plain_words(text).split())[:200]
        if not query:
            return []
        found = self._ask(
            key, "search/", resources="volume", query=query, field_list=VOLUME_FIELDS, limit="50"
        )
        return [self._volume(v) for v in found.get("results") or []]

    def volume(self, key: str, volume_id: int) -> dict:
        found = self._ask(key, f"volume/4050-{volume_id}/", field_list=VOLUME_FIELDS)
        return self._volume(self._single(found))

    def issues(self, key: str, volumes: list[int], number: str | None = None) -> list[dict]:
        """Alle Hefte einer Reihe oder ein bestimmtes Heft mehrerer Reihen."""
        wanted = "volume:" + "|".join(map(str, volumes))
        if number is not None:
            wanted += f",issue_number:{number}"
        result = []
        while len(result) < 3000:
            page = self._ask(
                key,
                "issues/",
                filter=wanted,
                field_list=ISSUE_FIELDS,
                sort="cover_date:asc",
                limit="100",
                offset=str(len(result)),
            )
            entries = page.get("results") or []
            result += entries
            if not entries or len(result) >= int(page.get("number_of_total_results") or 0):
                break
        return [self._issue(i) for i in result]

    def tags(self, key: str, issue_id: int) -> dict[str, str]:
        """Alle Angaben zu einem Heft, in den Feldern von ComicInfo.xml."""
        issue = self._single(self._ask(key, f"issue/4000-{issue_id}/"))
        volume = self.volume(key, int(issue["volume"]["id"]))
        tags = {
            "series": volume["title"],
            "number": str(issue.get("issue_number") or ""),
            "title": issue.get("name") or "",
            "volume": str(volume["year"] or ""),
            "count": str(volume["count"] or ""),
            "publisher": volume["publisher"],
            "summary": describe(issue.get("description")),
            "web": issue.get("site_detail_url") or "",
        }
        date = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", issue.get("cover_date") or "")
        if date:
            parts = zip(("year", "month", "day"), date.groups(), strict=True)
            tags |= {k: str(int(v)) for k, v in parts if int(v)}
        for field, source in (
            ("characters", "character_credits"),
            ("teams", "team_credits"),
            ("locations", "location_credits"),
            ("story_arc", "story_arc_credits"),
        ):
            tags[field] = names(c.get("name") for c in issue.get(source) or [])
        for field, known in ROLES.items():
            tags[field] = names(
                person.get("name")
                for person in issue.get("person_credits") or []
                if known & {r.strip().casefold() for r in (person.get("role") or "").split(",")}
            )
        return {k: v[:5000] for k, v in tags.items() if v}

    def check_key(self, key: str) -> None:
        with self._lock:
            self._answers.clear()
        self._ask(key, "search/", resources="volume", query="Asterix", field_list="id", limit="1")

    def picture(self, name: str) -> bytes:
        """Ein Cover aus der letzten Suche, etwa „v123“ oder „i456“."""
        url = self._pictures.get(name)
        if not url:
            raise ComicVineError("Kein Cover vorhanden.", 404)
        parts, own = urllib.parse.urlsplit(url), urllib.parse.urlsplit(self.url)
        host = parts.hostname or ""
        official = parts.scheme == "https" and (
            host == PICTURE_HOSTS[0] or host.endswith(PICTURE_HOSTS[1])
        )
        if not official and (parts.scheme, parts.netloc) != (own.scheme, own.netloc):
            raise ComicVineError("Unbekannte Adresse für das Cover.")
        return self._fetch(url)

    def _volume(self, volume: dict) -> dict:
        number = int(volume["id"])
        year = str(volume.get("start_year") or "")
        return {
            "id": number,
            "title": volume.get("name") or "Ohne Titel",
            "aliases": (volume.get("aliases") or "").splitlines(),
            "year": int(year) if is_year(year) else None,
            "publisher": (volume.get("publisher") or {}).get("name") or "",
            "count": volume.get("count_of_issues"),
            "summary": describe(volume.get("description")),
            "url": volume.get("site_detail_url") or "",
            "cover": self._remember(f"v{number}", volume.get("image")),
        }

    def _issue(self, issue: dict) -> dict:
        number = int(issue["id"])
        return {
            "id": number,
            "volume_id": int(issue["volume"]["id"]),
            "number": str(issue.get("issue_number") or ""),
            "title": issue.get("name") or "",
            "date": issue.get("cover_date") or "",
            "cover": self._remember(f"i{number}", issue.get("image")),
        }

    def _remember(self, name: str, image: dict | None) -> bool:
        image = image or {}
        url = image.get("small_url") or image.get("medium_url") or image.get("super_url")
        if not url or "blank" in url.rpartition("/")[2]:
            return False
        with self._lock:
            self._pictures[name] = url
            self._pictures.move_to_end(name)
            while len(self._pictures) > 5000:
                self._pictures.popitem(last=False)
        return True

    @staticmethod
    def _single(answer: dict) -> dict:
        result = answer.get("results")
        if not isinstance(result, dict) or not result.get("id"):
            raise ComicVineError("Das gibt es bei Comic Vine nicht.", 404)
        return result

    def _ask(self, key: str, path: str, **params: str) -> dict:
        """Gleiche Abfragen beantwortet eine Stunde lang der Speicher, das schont das Kontingent."""
        query = urllib.parse.urlencode(params)
        known = f"{path}?{query}"
        with self._lock:
            when, answer = self._answers.get(known, (0.0, None))
        if answer and time.monotonic() - when < 3600:
            return answer
        with self._turn:
            wait = self._next - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                secret = urllib.parse.urlencode({"api_key": key, "format": "json"})
                raw = self._fetch(f"{self.url}/api/{path}?{secret}&{query}")
            finally:
                self._next = time.monotonic() + self.spacing
        try:
            answer = json.loads(raw)
            status = int(answer["status_code"])
        except (ValueError, KeyError, TypeError) as exc:
            raise ComicVineError("Comic Vine hat unverständlich geantwortet.") from exc
        if status == 100:
            raise ComicVineError("Comic Vine kennt diesen Schlüssel nicht.", 400)
        if status == 101:
            raise ComicVineError("Das gibt es bei Comic Vine nicht.", 404)
        if status == 107:
            raise ComicVineError(
                "Comic Vine bremst gerade. Versuch es in einer Stunde erneut.", 429
            )
        if status != 1:
            raise ComicVineError(f"Comic Vine meldet einen Fehler ({status}).")
        with self._lock:
            self._answers[known] = (time.monotonic(), answer)
            while len(self._answers) > 100:
                self._answers.popitem(last=False)
        return answer

    def _fetch(self, url: str) -> bytes:
        # Die Adresse enthält den Schlüssel und darf in keiner Meldung stehen.
        request = urllib.request.Request(url, headers={"User-Agent": "Yomibako"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read(MAX_ANSWER + 1)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise ComicVineError("Comic Vine kennt diesen Schlüssel nicht.", 400) from None
            if exc.code in (420, 429):
                raise ComicVineError(
                    "Comic Vine bremst gerade. Versuch es in einer Stunde erneut.", 429
                ) from None
            if exc.code == 404:
                raise ComicVineError("Das gibt es bei Comic Vine nicht.", 404) from None
            raise ComicVineError(f"Comic Vine meldet einen Fehler ({exc.code}).") from None
        except OSError:
            raise ComicVineError("Comic Vine ist nicht erreichbar.") from None
        if len(raw) > MAX_ANSWER:
            raise ComicVineError("Die Antwort von Comic Vine ist zu groß.")
        return raw


def names(values) -> str:
    # Das Komma trennt in ComicInfo.xml die Namen.
    return ", ".join(dict.fromkeys(v.replace(",", "") for v in values if v))


def describe(text: str | None) -> str:
    """Beschreibung ohne HTML und ohne die Tabelle der Cover-Varianten."""
    text = re.sub(r"<table.*?</table>|<figure.*?</figure>", "", text or "", flags=re.S | re.I)
    text = re.sub(r"<h[1-6][^>]*>\s*List of covers.*?</h[1-6]>", "", text, flags=re.S | re.I)
    text = re.sub(r"</(p|h[1-6]|ul|ol|div|blockquote)>", "<br><br>", text, flags=re.I)
    text = re.sub(r"</li>", "<br>", text, flags=re.I)
    return plain(text)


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
    """Zu jedem Buch das Heft mit derselben Nummer."""
    by_number = {}
    for issue in issues:
        by_number.setdefault(normal(issue["number"]), issue["id"])
    alone = len(books) == 1
    return [
        {"book_id": b["id"], "issue_id": by_number.get(number_of(b, alone) or "")} for b in books
    ]


def candidates(title: str, year: int | None, volumes: list[dict]) -> list[dict]:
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
    return [f[2] for f in fitting[:MAX_CANDIDATES]]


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


def api_key(db: sqlite3.Connection) -> str:
    row = db.execute("SELECT value FROM settings WHERE key = 'comicvine'").fetchone()
    return row["value"] if row else ""


def save_key(db: sqlite3.Connection, key: str) -> None:
    with db:
        db.execute("DELETE FROM settings WHERE key = 'comicvine'")
        if key:
            db.execute("INSERT INTO settings VALUES ('comicvine', ?)", (key,))


def store(db: sqlite3.Connection, series_id: int, volume: dict) -> None:
    """Angaben zur ganzen Reihe; das Cover bleibt das aus dem Buch."""
    info = {k: volume[k] for k in ("url", "title", "publisher", "year", "count")}
    search = "\n".join([volume["title"], *volume["aliases"], volume["publisher"]]).casefold()
    with db:
        db.execute(
            "INSERT OR REPLACE INTO metadata (series_id, comicvine_id, summary, info, search)"
            " VALUES (?, ?, ?, ?, ?)",
            (series_id, volume["id"], volume["summary"], dumps(info), search),
        )


def skip(db: sqlite3.Connection, series_id: int) -> None:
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
        "   AND (m.comicvine_id IS NOT NULL OR m.anilist_id IS NOT NULL))"
        f" AND NOT EXISTS (SELECT 1 FROM books b WHERE b.shelf_id = s.id AND {locked()})"
        " ORDER BY s.sort_key"
    )
    return [dict(r) for r in rows if r["id"] in comics]
