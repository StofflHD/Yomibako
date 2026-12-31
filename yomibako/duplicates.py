"""Sucht auf Wunsch doppelte Dateien auf dem NAS. Gelöscht wird dort nie etwas.

Gleich große Dateien werden stichprobenweise verglichen: 16 Stellen von Anfang
bis Ende. Ganz zu lesen würde bei großen Sammlungen Stunden dauern.
"""

import logging
import os
import threading
import time
from collections import defaultdict
from hashlib import blake2b
from pathlib import Path

from . import db as database
from .config import Config
from .probe import OPEN_WAIT, Probe
from .shelves import LOCAL

log = logging.getLogger("yomibako.duplicates")
SAMPLES, CHUNK = 16, 64 * 1024


def fingerprint(path: Path) -> bytes:
    digest = blake2b()
    with open(path, "rb") as file:
        size = os.fstat(file.fileno()).st_size
        digest.update(str(size).encode())
        for n in range(SAMPLES):
            file.seek(max(0, size - CHUNK) * n // (SAMPLES - 1))
            digest.update(file.read(CHUNK))
    return digest.digest()


class Finder:
    def __init__(self, config: Config, probe: Probe):
        self.config, self.probe = config, probe
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._known: dict[tuple, bytes] = {}
        self.status = {"running": False, "done": 0, "total": 0, "finished_at": None, "error": None}
        self._groups: dict[str, list[list[tuple[int, str]]]] = {"identical": [], "similar": []}

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self.status = {**self.status, "running": True, "done": 0, "total": 0, "error": None}
            self._thread = threading.Thread(target=self._run, name="duplicates", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        try:
            self._search()
            self.status = {**self.status, "running": False, "finished_at": time.time()}
        except Exception as exc:
            if not isinstance(exc, RuntimeError):
                log.exception("Suche nach doppelten Dateien fehlgeschlagen")
            self.status = {**self.status, "running": False, "error": str(exc)}

    def _search(self) -> None:
        db = database.connect(self.config.db_path)
        try:
            books = db.execute(
                "SELECT id, path, kind, size, mtime, title, series_id FROM books"
                " WHERE NOT missing AND substr(path, 1, ?) != ? ORDER BY path",
                (len(LOCAL), LOCAL),
            ).fetchall()
        finally:
            db.close()
        sizes = defaultdict(list)
        for book in books:
            if book["kind"] == "zip" and book["size"]:
                sizes[book["size"]].append(book)
        candidates = [b for group in sizes.values() if len(group) > 1 for b in group]
        self.status = {**self.status, "total": len(candidates)}

        same, known = defaultdict(list), {}
        for book in candidates:
            key = (book["path"], book["size"], book["mtime"])
            if key not in self._known:
                if not self.probe.online(OPEN_WAIT):
                    raise RuntimeError("Der Medienordner antwortet nicht. Ist das NAS an?")
                try:
                    self._known[key] = fingerprint(self.config.media_dir / book["path"])
                except OSError as exc:
                    log.warning("Datei nicht lesbar: %s (%s)", book["path"], exc)
            if value := self._known.get(key):
                known[key] = value
                same[book["size"], value].append((book["id"], book["path"]))
            self.status = {**self.status, "done": self.status["done"] + 1}
        self._known = known
        identical = [group for group in same.values() if len(group) > 1]

        # Verschiedene Dateien, aber derselbe Band: etwa zwei Fassungen im selben Ordner
        titles = defaultdict(list)
        for book in books:
            titles[book["series_id"], book["title"].casefold()].append((book["id"], book["path"]))
        similar = [
            group
            for group in titles.values()
            if len(group) > 1 and not any(set(group) <= set(other) for other in identical)
        ]
        self._groups = {"identical": identical, "similar": similar}

    def result(self, db) -> dict:
        """Letztes Ergebnis ohne Dateien, die es inzwischen nicht mehr gibt."""
        found = {}
        for kind, groups in self._groups.items():
            found[kind] = []
            for group in groups:
                files = []
                for book_id, path in group:
                    row = db.execute(
                        "SELECT kind, size, EXISTS ("
                        "   SELECT 1 FROM progress WHERE book_id = b.id) AS used"
                        " FROM books b WHERE id = ? AND path = ? AND NOT missing",
                        (book_id, path),
                    ).fetchone()
                    if row:
                        files.append(
                            {
                                "path": str(self.config.media_dir / path),
                                "size": row["size"] if row["kind"] == "zip" else None,
                                "used": bool(row["used"]),
                            }
                        )
                if len(files) > 1:
                    found[kind].append(files)
        return {**self.status, **found}
