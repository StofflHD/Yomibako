"""Mangadaten von AniList: Beschreibung, Autor, Genres, Cover.

Nur wenn der Admin es einschaltet, und nur auf seinen Klick. Übertragen wird
allein der Suchbegriff. Serien aus geschützten Ordnern sind ausgenommen.
"""

import html
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from urllib.parse import urlsplit

from .access import locked
from .archive import dumps
from .shelves import VISIBLE

FIELDS = """
    id format status volumes countryOfOrigin startDate { year }
    title { romaji english native } description(asHtml: false) genres
    isAdult coverImage { extraLarge }
    staff(sort: RELEVANCE, perPage: 8) { edges { role node { name { full } } } }
"""
SEARCH = f"""query ($search: String) {{
    Page(perPage: 6) {{ media(search: $search, type: MANGA, format_not: NOVEL) {{ {FIELDS} }} }}
}}"""
BY_ID = f"query ($id: Int) {{ Media(id: $id, type: MANGA) {{ {FIELDS} }} }}"
KEPT = ("url", "title", "genres", "status", "volumes", "country")
MAX_ANSWER = 10 * 1024 * 1024
STATUS = {
    "FINISHED": "Abgeschlossen",
    "RELEASING": "Laufend",
    "NOT_YET_RELEASED": "Angekündigt",
    "CANCELLED": "Abgebrochen",
    "HIATUS": "Pausiert",
}
GENRES = {
    "Adventure": "Abenteuer",
    "Comedy": "Komödie",
    "Mahou Shoujo": "Magical Girl",
    "Music": "Musik",
    "Psychological": "Psychologisch",
    "Romance": "Romantik",
    "Sci-Fi": "Science-Fiction",
    "Slice of Life": "Alltag",
    "Sports": "Sport",
    "Supernatural": "Übernatürlich",
}


class AniListError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class AniList:
    def __init__(self, url: str):
        self.url = url
        self._recent: OrderedDict[int, dict] = OrderedDict()
        self._lock = threading.Lock()
        self._pause = 0.0

    def search(self, text: str) -> list[dict]:
        text = " ".join(text.split())[:200]
        if not text:
            return []
        page = self._ask(SEARCH, {"search": text}).get("Page") or {}
        return [self._remember(convert(media)) for media in page.get("media") or []]

    def get(self, anilist_id: int) -> dict:
        """Meist noch aus der Suche bekannt; das spart eine Abfrage."""
        if known := self._recent.get(anilist_id):
            return known
        media = self._ask(BY_ID, {"id": anilist_id}).get("Media")
        if not media:
            raise AniListError("Diesen Manga gibt es bei AniList nicht.", 404)
        return self._remember(convert(media))

    def picture(self, url: str) -> bytes:
        """Lädt ein Cover, aber nur von AniList selbst."""
        parts, own = urlsplit(url), urlsplit(self.url)
        official = parts.scheme == "https" and (parts.hostname or "").endswith(".anilist.co")
        if not official and (parts.scheme, parts.netloc) != (own.scheme, own.netloc):
            raise AniListError("Unbekannte Adresse für das Cover.")
        return self._fetch(urllib.request.Request(url, headers={"User-Agent": "Yomibako"}))

    def _remember(self, media: dict) -> dict:
        with self._lock:
            self._recent[media["id"]] = media
            while len(self._recent) > 200:
                self._recent.popitem(last=False)
        return media

    def _ask(self, query: str, variables: dict) -> dict:
        request = urllib.request.Request(
            self.url,
            json.dumps({"query": query, "variables": variables}).encode(),
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Yomibako",
            },
        )
        try:
            data = json.loads(self._fetch(request)).get("data")
        except (ValueError, AttributeError) as exc:
            raise AniListError("AniList hat unverständlich geantwortet.") from exc
        return data or {}

    def _fetch(self, request: urllib.request.Request) -> bytes:
        wait = self._pause - time.monotonic()
        if wait > 0:
            raise AniListError(f"AniList bremst gerade. Versuch es in {wait:.0f} s erneut.", 429)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read(MAX_ANSWER + 1)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                after = exc.headers.get("Retry-After", "")
                seconds = min(int(after), 600) if after.isdecimal() else 60
                self._pause = time.monotonic() + seconds
                raise AniListError(
                    f"AniList bremst gerade. Versuch es in {seconds} s erneut.", 429
                ) from exc
            if exc.code == 404:
                raise AniListError("Das gibt es bei AniList nicht.", 404) from exc
            raise AniListError(f"AniList meldet einen Fehler ({exc.code}).") from exc
        except OSError as exc:
            raise AniListError("AniList ist nicht erreichbar.") from exc
        if len(raw) > MAX_ANSWER:
            raise AniListError("Die Antwort von AniList ist zu groß.")
        return raw


def convert(media: dict) -> dict:
    title = media.get("title") or {}
    names = [title.get(key) for key in ("english", "romaji", "native")]
    names = list(dict.fromkeys(n for n in names if n))
    # „Story & Art“, „Original Creator“, aber nicht „Art Assistant“ oder „Touch-up Art“
    writers = [
        edge["node"]["name"]["full"]
        for edge in (media.get("staff") or {}).get("edges") or []
        if re.fullmatch(r"(Story|Art|Story & Art|Original (Story|Creator))( \(.*\))?", edge["role"])
        and edge["node"]["name"]["full"]
    ]
    return {
        "id": int(media["id"]),
        "url": f"https://anilist.co/manga/{int(media['id'])}",
        "title": names[0] if names else "Ohne Titel",
        "other_titles": names[1:],
        "summary": plain(media.get("description") or ""),
        "writer": ", ".join(dict.fromkeys(writers)),
        "genres": [GENRES.get(g, g) for g in media.get("genres") or []],
        "status": STATUS.get(media.get("status"), ""),
        "volumes": media.get("volumes"),
        "country": media.get("countryOfOrigin"),
        "year": (media.get("startDate") or {}).get("year"),
        "adult": bool(media.get("isAdult")),
        "cover_url": (media.get("coverImage") or {}).get("extraLarge") or "",
    }


def plain(text: str) -> str:
    """Beschreibung ohne HTML und ohne verdeckte Spoiler."""
    text = re.sub(r"~!.*?!~", "", text, flags=re.S)
    text = re.sub(r"\s*<br\s*/?>\s*", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:5000]


# --- Gespeicherte Daten ------------------------------------------------------


def enabled(db: sqlite3.Connection) -> bool:
    row = db.execute("SELECT value FROM settings WHERE key = 'anilist'").fetchone()
    return bool(row and row["value"] == "1")


def enable(db: sqlite3.Connection, on: bool) -> None:
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('anilist', ?)", (str(int(on)),))


def book_covers(db: sqlite3.Connection) -> bool:
    """Ob Serien trotz Zuordnung das Cover aus dem Buch zeigen."""
    return bool(
        db.execute("SELECT 1 FROM settings WHERE key = 'covers' AND value = 'book'").fetchone()
    )


def choose_covers(db: sqlite3.Connection, source: str) -> None:
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('covers', ?)", (source,))


def store(db: sqlite3.Connection, series_id: int, media: dict, cover: bool) -> None:
    search = "\n".join([media["title"], *media["other_titles"], media["writer"]]).casefold()
    with db:
        db.execute(
            "INSERT OR REPLACE INTO metadata"
            " (series_id, anilist_id, summary, writer, info, search, cover_url)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                series_id,
                media["id"],
                media["summary"],
                media["writer"],
                dumps({k: media[k] for k in KEPT}),
                search,
                media["cover_url"] if cover else "",
            ),
        )


def skip(db: sqlite3.Connection, series_id: int) -> None:
    """Merkt sich „keiner passt“, damit die Serie nicht wieder vorgeschlagen wird."""
    with db:
        db.execute(
            "INSERT OR REPLACE INTO metadata (series_id, anilist_id) VALUES (?, NULL)", (series_id,)
        )


def remove(db: sqlite3.Connection, series_id: int) -> None:
    with db:
        db.execute("DELETE FROM metadata WHERE series_id = ?", (series_id,))


def open_series(db: sqlite3.Connection) -> list[dict]:
    """Serien ohne Zuordnung, geschützte ausgenommen."""
    rows = db.execute(
        f"SELECT s.id, s.title FROM series s WHERE EXISTS ("
        f"   SELECT 1 FROM books b WHERE b.shelf_id = s.id AND {VISIBLE})"
        " AND NOT EXISTS (SELECT 1 FROM metadata m WHERE m.series_id = s.id)"
        f" AND NOT EXISTS (SELECT 1 FROM books b WHERE b.shelf_id = s.id AND {locked()})"
        " ORDER BY s.sort_key"
    )
    return [dict(r) for r in rows]


def untranslated(db: sqlite3.Connection) -> list[dict]:
    """Auch von Comic Vine; dessen Nummern stehen in source mit einem Minus."""
    rows = db.execute(
        "SELECT series_id, coalesce(anilist_id, -comicvine_id) AS source, summary FROM metadata"
        " WHERE summary != '' AND summary_de = '' AND series_id NOT IN ("
        "   SELECT series_id FROM edits WHERE summary_de IS NOT NULL) ORDER BY series_id"
    )
    return [dict(r) for r in rows]


def store_translation(db: sqlite3.Connection, series_id: int, source: int, text: str) -> None:
    """Gilt nur, wenn die Serie inzwischen nicht anders zugeordnet wurde."""
    with db:
        db.execute(
            "UPDATE metadata SET summary_de = ? WHERE series_id = ?"
            " AND coalesce(anilist_id, -comicvine_id) = ?",
            (text, series_id, source),
        )


def searchable(db: sqlite3.Connection, series_id: int) -> bool:
    return not db.execute(
        f"SELECT 1 FROM books b WHERE b.shelf_id = ? AND {locked()}", (series_id,)
    ).fetchone()
