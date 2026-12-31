"""Sicherungen der Datenbank: Lesestände, Lesezeichen, Konten.

Einmal am Tag entsteht automatisch eine Sicherung neben der Datenbank. Eine
zweite Kopie landet auf Wunsch in YOMIBAKO_BACKUP_COPY_DIR, etwa auf dem NAS.
Mangas sind nicht enthalten.
"""

import gzip
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from . import db as database
from .config import Config

log = logging.getLogger("yomibako.backup")

NAME = re.compile(r"yomibako-\d{4}-\d\d-\d\d-\d{6}-(auto|manuell|vorher)\.db\.gz")
# So viele Sicherungen bleiben je Art liegen; „vorher“ entsteht vor jedem Wiederherstellen.
KEEP = {"auto": 14, "manuell": 10, "vorher": 3}
DAY = 86400
MAX_SIZE = 4 * 1024**3  # entpackt; Schutz vor manipulierten Dateien


class BackupError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def listing(directory: Path) -> list[dict]:
    """Neueste zuerst."""
    if not directory.is_dir():
        return []
    result = []
    for file in directory.iterdir():
        if match := NAME.fullmatch(file.name):
            stat = file.stat()
            result.append(
                {
                    "name": file.name,
                    "kind": match[1],
                    "size": stat.st_size,
                    "created_at": stat.st_mtime,
                }
            )
    return sorted(result, key=lambda b: (b["created_at"], b["name"]), reverse=True)


def find(config: Config, name: str) -> Path:
    path = config.backup_dir / name
    if not NAME.fullmatch(name) or not path.is_file():
        raise BackupError("Diese Sicherung gibt es nicht (mehr).", 404)
    return path


def prune(directory: Path) -> None:
    for kind, keep in KEEP.items():
        for old in [b for b in listing(directory) if b["kind"] == kind][keep:]:
            (directory / old["name"]).unlink(missing_ok=True)


def create(config: Config, kind: str) -> str:
    directory = config.backup_dir
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".neu-", dir=directory) as temp:
        plain, packed = Path(temp, "db"), Path(temp, "gz")
        db = database.connect(config.db_path)
        try:
            # Ein in sich stimmiger Stand, auch wenn gerade jemand liest.
            db.execute("VACUUM INTO ?", (str(plain),))
        finally:
            db.close()
        with open(plain, "rb") as source, gzip.open(packed, "wb", compresslevel=6) as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
        packed.chmod(0o600)  # enthält Passwort-Hashes
        stamp = time.time()
        while True:
            name = time.strftime(f"yomibako-%Y-%m-%d-%H%M%S-{kind}.db.gz", time.localtime(stamp))
            if not (directory / name).exists():
                break
            stamp += 1
        os.replace(packed, directory / name)
    prune(directory)
    return name


def copy_out(config: Config) -> None:
    """Bringt den zweiten Ablageort auf denselben Stand."""
    target = config.backup_copy_dir
    if not target:
        return
    if not target.is_dir():
        raise BackupError(f"Der Ordner {target} ist nicht erreichbar.")
    present = {b["name"] for b in listing(target)}
    for backup in listing(config.backup_dir):
        if backup["name"] not in present:
            partial = target / f".{backup['name']}.teil"
            shutil.copyfile(config.backup_dir / backup["name"], partial)
            os.utime(partial, (backup["created_at"], backup["created_at"]))
            os.replace(partial, target / backup["name"])
    prune(target)


def unpack(source: Path, target: Path) -> None:
    with open(source, "rb") as file:
        packed = file.read(2) == b"\x1f\x8b"
    try:
        with (gzip.open if packed else open)(source, "rb") as data, open(target, "wb") as out:
            while chunk := data.read(1024 * 1024):
                if out.tell() > MAX_SIZE:
                    raise BackupError("Diese Datei ist zu groß.")
                out.write(chunk)
    except (EOFError, gzip.BadGzipFile, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno:
            raise
        raise BackupError("Die Sicherung ist beschädigt.") from exc
    except Exception as exc:
        if isinstance(exc, BackupError):
            raise
        raise BackupError("Die Sicherung ist beschädigt.") from exc


def schema(db: sqlite3.Connection) -> set[tuple]:
    return {tuple(r) for r in db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master")}


def check(path: Path, reference: Path) -> None:
    """Nimmt nur eine heile Yomibako-Datenbank an und hebt sie auf den neuesten Stand."""
    foreign = BackupError("Das ist keine Sicherung von Yomibako.")
    try:
        db = sqlite3.connect(path)
        try:
            db.execute("PRAGMA trusted_schema = OFF")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            types = {r[0] for r in db.execute("SELECT type FROM sqlite_master")}
            if not version or not types <= {"table", "index"}:
                raise foreign
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("Die Sicherung ist beschädigt.")
        finally:
            db.close()
        database.migrate(path)
        database.migrate(reference)
        db, fresh = database.connect(path), database.connect(reference)
        try:
            if schema(db) != schema(fresh):
                raise foreign
            if not db.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
                raise BackupError("In dieser Sicherung gibt es kein Admin-Konto.")
            with db:
                # Alte Anmeldungen sollen nicht wieder aufleben. Browser ohne Konto
                # behalten ihre, sonst wäre ihr Lesestand unerreichbar.
                db.execute(
                    "DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE NOT guest)"
                )
        finally:
            db.close()
            fresh.close()
    except RuntimeError as exc:
        raise BackupError("Diese Sicherung stammt von einer neueren Yomibako-Version.") from exc
    except sqlite3.DatabaseError as exc:
        raise foreign from exc


def restore(config: Config, source: Path) -> None:
    """Ersetzt den Inhalt der Datenbank. Der bisherige Stand wird vorher gesichert."""
    with tempfile.TemporaryDirectory(prefix=".alt-", dir=config.backup_dir) as temp:
        candidate = Path(temp, "db")
        unpack(source, candidate)
        check(candidate, Path(temp, "neu"))
        create(config, "vorher")
        old, live = database.connect(candidate), database.connect(config.db_path)
        try:
            old.backup(live)
        finally:
            old.close()
            live.close()


class BackupWorker:
    """Sichert täglich und kopiert nach außen, ohne je eine Anfrage aufzuhalten."""

    def __init__(self, config: Config):
        self.config = config
        self.lock = threading.Lock()
        self.error: str | None = None
        self.copied_at: float | None = None
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, name="backup", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=5)

    def create(self, kind: str) -> str:
        with self.lock:
            name = create(self.config, kind)
        self._wake.set()  # die Kopie nach außen darf dauern
        return name

    def due(self) -> bool:
        newest = next((b for b in listing(self.config.backup_dir) if b["kind"] == "auto"), None)
        return not newest or not 0 <= time.time() - newest["created_at"] < DAY

    def tick(self) -> None:
        try:
            if self.due():
                with self.lock:
                    create(self.config, "auto")
            copy_out(self.config)
            self.copied_at = time.time() if self.config.backup_copy_dir else None
            self.error = None
        except Exception as exc:
            log.warning("Sicherung: %s", exc)
            self.error = str(exc)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            self.tick()
            self._wake.wait(3600)
