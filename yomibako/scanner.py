"""Gleicht die Medienordner mit der Datenbank ab.

Regeln:
- Eine Datei (CBZ, CBR, CB7, ZIP, RAR, 7Z, PDF) oder ein Ordner mit Bildern ist ein Buch.
- Der übergeordnete Ordner ist die Serie; Bücher direkt im Medienordner
  bilden je eine eigene Serie.
- Verschwundene Bücher werden nur ausgeblendet. Fortschritt und Lesezeichen
  bleiben erhalten und sind wieder da, sobald die Datei zurückkommt oder
  unter neuem Namen auftaucht.
"""

import json
import logging
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from . import db as database
from . import direction, edits, rar, tags
from .access import follow_renames
from .archive import (
    ARCHIVE_TYPES,
    Book,
    BookError,
    book_title,
    clean_name,
    dumps,
    file_stem,
    is_image,
    is_year,
    natural_key,
)
from .config import Config
from .nas import NasPath, scandir, skipped
from .probe import Probe
from .shelves import LOCAL, arrange

log = logging.getLogger("yomibako.scanner")
CONVERTIBLE = {".cbr", ".rar", ".cb7", ".7z", ".zip"}


@dataclass(frozen=True)
class Found:
    path: str
    kind: str
    size: int
    mtime: int

    @property
    def fingerprint(self):
        return stamp(self.kind, self.size, self.mtime)


def stamp(kind: str, size: int, mtime: int) -> tuple:
    """Woran eine unveränderte Datei zu erkennen ist, auch nach einem Wechsel des Zugangs.

    Über SMB kommen Zeiten nur auf Mikrosekunden genau an.
    """
    return kind, size, mtime // 1000


def walk(root: Path) -> tuple[dict[str, Found], list[str]]:
    """Liefert gefundene Bücher und Ordner, die nicht gelesen werden konnten."""
    found: dict[str, Found] = {}
    failed: list[str] = []

    def visit(directory: Path, rel: str) -> bool:
        images, has_books, subdirs = 0, False, []
        try:
            entries = scandir(directory)
        except OSError as exc:
            log.warning("Ordner nicht lesbar: %s (%s)", directory, exc)
            failed.append(rel)
            return False
        parts = [e.name for e in entries if rar.is_later_name(e.name)]
        for entry in entries:
            if skipped(entry.name):
                continue
            child = f"{rel}/{entry.name}" if rel else entry.name
            try:
                child.encode()  # nicht als UTF-8 darstellbare Namen
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append((directory / entry.name, child))
                elif not entry.is_file(follow_symlinks=False):
                    continue
                elif PurePosixPath(entry.name).suffix.lower() in ARCHIVE_TYPES:
                    path = directory / entry.name
                    if rar.is_later_name(entry.name) and rar.is_volume(path):
                        continue  # gehört zum ersten Teil
                    stats = [entry.stat()]
                    if parts and rar.later_volumes(entry.name, parts) and rar.is_volume(path):
                        names = rar.later_volumes(entry.name, parts)
                        stats += [path.with_name(n).stat() for n in names]
                    size, mtime = sum(s.st_size for s in stats), max(s.st_mtime_ns for s in stats)
                    found[child] = Found(child, "zip", size, mtime)
                    has_books = True
                elif is_image(entry.name):
                    images += 1
            except UnicodeEncodeError:
                log.warning("Dateiname ist kein gültiges UTF-8: %r", entry.path)
            except OSError as exc:
                log.warning("Datei nicht lesbar: %s (%s)", entry.path, exc)
                failed.append(child)
        for path, child in subdirs:
            has_books = visit(path, child) or has_books
        # Einzelne Bilder neben Büchern (cover.jpg) sind kein eigenes Buch.
        if images and not has_books and rel:
            try:
                found[rel] = Found(rel, "dir", images, directory.stat().st_mtime_ns)
                return True
            except OSError:
                failed.append(rel)
        return has_books

    visit(root, "")
    return found, failed


def series_path(book_path: str) -> str:
    parent = str(PurePosixPath(book_path).parent)
    loose = parent in (".", LOCAL.rstrip("/")) or direction.is_collection(parent)
    return book_path if loose else parent


def split_collections(db: sqlite3.Connection) -> None:
    """Bis 0.26 waren lose Bücher in Ordnern wie „Comics“ zusammen eine Serie.

    Braucht die Dateien nicht, klappt also auch bei ausgeschaltetem NAS.
    """
    with db:
        db.execute("BEGIN IMMEDIATE")  # lokaler und NAS-Scan laufen nebeneinander
        rows = db.execute(
            "SELECT b.id, b.path, b.shelf_id, s.path AS series FROM books b"
            " JOIN series s ON s.id = b.series_id WHERE b.path != s.path"
        ).fetchall()
        split = []
        for book in rows:
            if series_path(book["path"]) != book["path"]:
                continue
            series_id = ensure_series(db, book["path"], None)
            db.execute(
                "UPDATE books SET series_id = ?, shelf_id = ? WHERE id = ?",
                (series_id, series_id, book["id"]),
            )
            db.execute(
                "INSERT OR IGNORE INTO series_settings"
                " (user_id, series_id, mode, direction, fit, crop)"
                " SELECT user_id, ?, mode, direction, fit, crop FROM series_settings"
                " WHERE series_id = ?",
                (series_id, book["shelf_id"]),
            )
            for table in ("favorites", "hidden_series"):
                db.execute(
                    f"INSERT OR IGNORE INTO {table} SELECT user_id, ? FROM {table}"
                    " WHERE series_id = ?",
                    (series_id, book["shelf_id"]),
                )
            split.append(series_id)
    for series_id in split:
        refresh_series(db, series_id)


def is_local(path: str) -> bool:
    return path.startswith(LOCAL)


def real_path(config: Config, path: str) -> Path:
    if is_local(path):
        return config.upload_dir / path.removeprefix(LOCAL)
    return config.media / path


def scan(
    db: sqlite3.Connection, root: Path, retry_broken: bool = False, local: bool = False
) -> dict:
    """Gleicht einen Medienordner ab; Bücher aus dem jeweils anderen bleiben unberührt.

    Mit retry_broken werden auch unveränderte, bisher unlesbare Bücher neu geprüft.
    """
    prefix = LOCAL if local else ""
    started = time.time()
    if not root.is_dir():
        raise RuntimeError(f"Der Medienordner {root} ist nicht erreichbar.")
    split_collections(db)
    found, failed = walk(root)
    found = {prefix + p: replace(f, path=prefix + p) for p, f in found.items()}
    known = {
        r["path"]: r for r in db.execute("SELECT * FROM books") if is_local(r["path"]) == local
    }
    visible = {path for path, row in known.items() if not row["missing"]}

    # Ein leerer Mountpoint bedeutet fast immer: NAS nicht verbunden.
    # Der lokale Ordner darf leer werden, wenn alle Uploads gelöscht sind.
    if not found and visible and not local:
        raise RuntimeError(
            "Der Medienordner ist leer oder nicht lesbar. Die Bibliothek bleibt unverändert."
        )

    def unreadable(path: str) -> bool:
        return any(not f or path == prefix + f or path.startswith(f"{prefix}{f}/") for f in failed)

    gone = {p: r for p, r in known.items() if p not in found and not unreadable(p)}
    new = [f for p, f in found.items() if p not in known]
    renamed = match_renames(new, gone)
    moved_away = {row["path"] for row in renamed.values()}
    present_series = {known[p]["series_id"] for p in found if p in known}

    # Vor den Büchern, damit keins auch nur kurz ohne Schutz erscheint.
    follow_renames(db, {p for p in found if p in known}, {p: r["path"] for p, r in renamed.items()})

    touched: set[int] = set()
    stats = {"added": 0, "changed": 0, "removed": 0, "errors": 0}

    for path in sorted(gone, key=natural_key):
        row = gone[path]
        if path not in moved_away and not row["missing"]:
            with db:
                db.execute("UPDATE books SET missing = 1 WHERE id = ?", (row["id"],))
            touched.add(row["series_id"])
            stats["removed"] += 1

    for path in sorted(found, key=natural_key):
        item, row = found[path], known.get(path)
        unchanged = row and stamp(row["kind"], row["size"], row["mtime"]) == item.fingerprint
        if unchanged and not row["reread"] and not (retry_broken and row["error"]):
            if row["missing"]:
                with db:
                    db.execute("UPDATE books SET missing = 0 WHERE id = ?", (row["id"],))
                touched.add(row["series_id"])
                stats["added"] += 1
            continue
        old = row or renamed.get(path)
        content = inspect(root / path.removeprefix(prefix), item.kind)
        if content["error"] and not root.is_dir():
            # Verbindung weg: Das Buch ist nicht kaputt, es kommt beim nächsten Scan dran.
            raise RuntimeError(f"Der Medienordner {root} ist nicht erreichbar.")
        own = json.loads(old["edits"]) if old else {}
        info = tags.effective(content["info"], own)
        with db:
            # Wurde der ganze Serienordner umbenannt, behält die Serie ihre
            # Identität und damit die Reader-Einstellungen.
            reuse = old["series_id"] if old and old["series_id"] not in present_series else None
            series_id = ensure_series(db, series_path(path), reuse)
            values = {
                "series_id": series_id,
                "path": path,
                "kind": item.kind,
                "size": item.size,
                "mtime": item.mtime,
                "title": book_title(path, item.kind, info),
                "info": dumps(info),
                "file_info": dumps(content["info"]),
                "reread": 0,
                "pages": dumps(content["pages"]),
                "page_count": len(content["pages"]),
                "dimensions": None,
                "error": content["error"],
                "missing": 0,
            }
            if old:
                assignments = ", ".join(f"{k} = :{k}" for k in values)
                db.execute(
                    f"UPDATE books SET {assignments} WHERE id = :id", {**values, "id": old["id"]}
                )
                touched.add(old["series_id"])
                stats["changed"] += 1
            else:
                values |= {"added_at": time.time(), "shelf_id": series_id}
                db.execute(
                    f"INSERT INTO books ({', '.join(values)})"
                    f" VALUES ({', '.join(':' + k for k in values)})",
                    values,
                )
                stats["added"] += 1
        # Nach jedem Buch aktualisieren, damit neue Serien schon während
        # eines langen ersten Scans richtig erscheinen.
        refresh_series(db, series_id)
        touched.discard(series_id)

    for series_id in touched:
        refresh_series(db, series_id)
    arrange(db)

    stats["errors"] = db.execute(
        "SELECT count(*) FROM books WHERE error IS NOT NULL AND NOT missing"
    ).fetchone()[0]
    stats |= {
        "total": len(found),
        "unreadable": [str(root / f) for f in failed],
        "seconds": round(time.time() - started, 1),
    }
    return stats


def match_renames(new: list[Found], gone: dict[str, sqlite3.Row]) -> dict[str, sqlite3.Row]:
    """Ordnet neue Pfade verschwundenen Büchern zu, wenn das eindeutig ist."""
    by_print = defaultdict(list)
    for row in gone.values():
        by_print[stamp(row["kind"], row["size"], row["mtime"])].append(row)
    counts = Counter(f.fingerprint for f in new)
    matches = {
        f.path: by_print[f.fingerprint][0]
        for f in new
        if counts[f.fingerprint] == 1 and len(by_print.get(f.fingerprint, [])) == 1
    }
    # In CBZ umgewandelt, etwa mit dem Konverter: gleicher Ordner, gleicher Name, andere Endung
    taken = {row["path"] for row in matches.values()}
    by_name = defaultdict(list)
    for path, row in gone.items():
        if path not in taken and PurePosixPath(path).suffix.lower() in CONVERTIBLE:
            by_name[without_suffix(path)].append(row)
    for f in new:
        if f.path not in matches and f.path.lower().endswith(".cbz"):
            rows = by_name.get(f.path[: -len(".cbz")], [])
            if len(rows) == 1:
                matches[f.path] = rows[0]
    return matches


def without_suffix(path: str) -> str:
    """„Serie/Band 1.part1.rar“ → „Serie/Band 1“"""
    name = PurePosixPath(path).name
    part = rar.PART.fullmatch(name)
    stem = part[1] if part else PurePosixPath(name).stem
    return path[: -len(name)] + stem


def inspect(path: Path, kind: str) -> dict:
    info = {}
    try:
        if kind == "zip" and rar.is_volume(path):
            info["split"] = True
        with Book(path, kind) as book:
            pages = book.pages()
            if not pages:
                raise BookError("Keine Bilder gefunden.")
            return {"pages": pages, "info": book.info() | info, "error": None}
    except (BookError, OSError) as exc:
        return {"pages": [], "info": info, "error": str(exc)}


def ensure_series(db: sqlite3.Connection, path: str, reuse: int | None) -> int:
    row = db.execute("SELECT id FROM series WHERE path = ?", (path,)).fetchone()
    if row:
        return row["id"]
    if reuse is not None:
        db.execute("UPDATE series SET path = ? WHERE id = ?", (path, reuse))
        return reuse
    return db.execute(
        "INSERT INTO series (path, title, sort_key, search, updated_at) VALUES (?, '', '', '', ?)",
        (path, time.time()),
    ).lastrowid


def refresh_series(db: sqlite3.Connection, series_id: int) -> None:
    """Berechnet Titel, Metadaten und Reihenfolge der Bücher neu."""
    series = db.execute("SELECT path FROM series WHERE id = ?", (series_id,)).fetchone()
    books = db.execute(
        "SELECT id, path, kind, info, added_at FROM books WHERE series_id = ? AND NOT missing",
        (series_id,),
    ).fetchall()
    if not books:
        return
    books.sort(key=lambda b: natural_key(b["path"]))
    infos = [json.loads(b["info"]) for b in books]

    names = {i["series"] for i in infos if "series" in i}
    path = PurePosixPath(series["path"])
    is_file = books[0]["path"] == series["path"] and books[0]["kind"] == "zip"
    volumes = {i.get("volume", "") for i in infos}
    # „Batman“ gab es oft: Das Jahr hält die Reihen auseinander.
    year = volumes.pop() if len(volumes) == 1 else ""
    suffix = f" ({year})" if is_year(year) else ""
    title = (
        names.pop().removesuffix(suffix) + suffix
        if len(names) == 1
        else clean_name(file_stem(path, infos[0]) if is_file else path.name)
    )

    def first(key):
        return next((i[key] for i in infos if key in i), None)

    with db:
        db.executemany(
            "UPDATE books SET position = ? WHERE id = ?",
            [(n, b["id"]) for n, b in enumerate(books)],
        )
        db.execute(
            "UPDATE series SET folder_title = ?, writer = ?, summary = ?,"
            " direction = ?, updated_at = ? WHERE id = ?",
            (
                title,
                first("writer") or "",
                first("summary") or "",
                first("direction"),
                max(b["added_at"] for b in books),
                series_id,
            ),
        )
        edits.apply(db, series_id)


def combine(results: list[dict]) -> dict:
    total = {k: sum(r[k] for r in results) for k in ("added", "changed", "removed", "total")}
    return {**total, "unreadable": [path for r in results for path in r["unreadable"]]}


class ScanWorker:
    """Ein Hintergrund-Thread, der regelmäßig oder auf Zuruf scannt.

    Bewusst Abfrage statt inotify: Über NFS- und SMB-Freigaben kommen keine
    Änderungsmeldungen an.
    """

    def __init__(self, config: Config):
        self.config = config
        self.status = {"running": False, "finished_at": None, "result": None, "error": None}
        self.local_lock = threading.RLock()
        self.media_lock = threading.Lock()
        # Meldet sich das NAS zurück, gleich nachsehen, was sich geändert hat.
        self.probe = Probe(config.media, on_return=self.trigger)
        self._media_scan: threading.Thread | None = None
        self._media_result: dict | Exception | None = None
        self._media_root = None
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, name="scanner", daemon=True)
        self._judge = threading.Event()

    def start(self) -> None:
        self._wake.set()  # erster Scan direkt beim Start
        self._thread.start()
        threading.Thread(target=self._judge_run, name="comics", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._judge.set()
        self._wake.set()
        self._thread.join(timeout=5)

    def trigger(self) -> None:
        self.status = {**self.status, "running": True}
        self._wake.set()

    def move(self) -> None:
        """Der Medienordner liegt jetzt woanders."""
        self.probe.move(self.config.media)
        self.trigger()

    def scan_local(self, retry_broken: bool = False) -> dict:
        """Liest nur den lokalen Ordner ein, ohne auf das NAS zu warten."""
        from . import trash  # baut über files selbst auf diesem Modul auf

        with self.local_lock:
            trash.expire(self.config.upload_dir)
            db = database.connect(self.config.db_path)
            try:
                return scan(db, self.config.upload_dir, retry_broken, local=True)
            finally:
                db.close()
                self._judge.set()

    def judge_series(self) -> None:
        """Sieht sich neue Serien an, bei denen sonst nichts Manga oder Comic verrät."""
        db = database.connect(self.config.db_path)
        try:
            waiting = [
                row
                for row in db.execute("SELECT id, path FROM series WHERE look IS NULL").fetchall()
                if not direction.known(db, row["id"])
            ]
        finally:
            db.close()
        for series in waiting:
            if self._stop.is_set():
                return
            db = database.connect(self.config.db_path)
            try:
                # Am liebsten ein Buch mit genug Seiten für ein Urteil
                book = db.execute(
                    "SELECT path, kind, pages FROM books WHERE shelf_id = ? AND NOT missing"
                    " AND error IS NULL ORDER BY page_count < 12, position LIMIT 1",
                    (series["id"],),
                ).fetchone()
            finally:
                db.close()
            if not book or not (is_local(book["path"]) or self.probe.online()):
                continue
            try:
                with Book(real_path(self.config, book["path"]), book["kind"]) as archive:
                    found = direction.look(archive, json.loads(book["pages"]))
            except (BookError, OSError):
                continue
            with self.local_lock:
                db = database.connect(self.config.db_path)
                try:
                    with db:  # leer: angesehen, aber unklar
                        db.execute(
                            "UPDATE series SET look = ? WHERE id = ? AND path = ?",
                            (found or "", series["id"], series["path"]),
                        )
                finally:
                    db.close()

    def _judge_run(self) -> None:
        """Eigener Thread, damit Scans und Uploads nicht darauf warten."""
        while True:
            self._judge.wait()
            self._judge.clear()
            if self._stop.is_set():
                return
            try:
                self.judge_series()
            except Exception:
                log.exception("Manga oder Comic ließ sich nicht erkennen")

    def _scan_media(self, retry_broken: bool) -> dict:
        """Scannt das NAS in einem eigenen Thread und gibt auf, wenn es hängt."""
        silent = RuntimeError("Der Medienordner antwortet nicht. Ist das NAS an?")

        def wait() -> None:
            while self._media_scan and self._media_scan.is_alive():
                self._media_scan.join(1)
                if self._media_scan.is_alive() and (self._stop.is_set() or self.probe.hanging()):
                    raise silent

        root = self.config.media
        if self._media_root != root:
            wait()  # Der laufende Scan gilt noch dem vorigen Ordner.
        if not (self._media_scan and self._media_scan.is_alive()):
            if self.probe.hanging():
                raise silent
            self._media_root = root
            self._media_scan = threading.Thread(
                target=self._media_run, args=(root, retry_broken), name="nas-scan", daemon=True
            )
            self._media_scan.start()
        wait()
        if isinstance(self._media_result, Exception):
            raise self._media_result
        return self._media_result

    def _media_run(self, root, retry_broken: bool) -> None:
        with self.media_lock:
            db = database.connect(self.config.db_path)
            try:
                self._media_result = scan(db, root, retry_broken)
                self.probe.forget()
                self._judge.set()
            except Exception as exc:
                self._media_result = exc
            finally:
                db.close()
                if isinstance(root, NasPath) and root.share is not self.config.share:
                    root.share.close()  # inzwischen umgestellt

    @contextmanager
    def paused(self):
        """Solange läuft kein Scan. Nötig, wenn die ganze Datenbank ersetzt wird."""
        if not self.media_lock.acquire(timeout=10):
            raise RuntimeError("Gerade läuft ein Scan. Bitte versuch es danach noch einmal.")
        try:
            with self.local_lock:
                yield
        finally:
            self.media_lock.release()

    def _run(self) -> None:
        while True:
            # Beim Start und auf Zuruf auch defekte Bücher neu prüfen: Nach einem
            # Update sind sie vielleicht lesbar.
            requested = self._wake.wait(self.config.scan_interval * 60 or None)
            self._wake.clear()
            if self._stop.is_set():
                return
            self.status = {**self.status, "running": True}
            results, errors = [], []
            # Erst lokal: Ein hängendes NAS soll Uploads nicht aufhalten.
            for run in (self.scan_local, self._scan_media):
                try:
                    results.append(run(requested))
                except RuntimeError as exc:
                    log.warning("%s", exc)
                    errors.append(str(exc))
                except Exception as exc:
                    log.exception("Scan fehlgeschlagen")
                    errors.append(str(exc))
            self.status = {
                "running": self._wake.is_set(),
                "finished_at": time.time(),
                "result": combine(results) if results else self.status["result"],
                "error": "\n".join(errors) or None,
            }
