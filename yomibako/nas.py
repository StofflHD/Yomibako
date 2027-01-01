"""Liest Mangas direkt von einer Freigabe im Netzwerk (SMB oder NFS), ohne sie einzuhängen.

Einhängen darf ein unprivilegierter Container nicht. NasPath verhält sich wie der
Teil von pathlib.Path, den Yomibako für den Medienordner braucht, und öffnet
alles nur lesend. Fehler kommen immer als OSError an.
"""

import io
import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PurePosixPath

CONNECT_TIMEOUT = 10
IDLE = 300  # Sekunden ohne Zugriff, nach denen getrennt wird, damit das NAS schlafen kann
SERVER = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?(:\d{1,5})?")


class NasError(Exception):
    """Die Angaben passen nicht oder das NAS antwortet nicht."""

    status = 400


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    server: str = ""
    share: str = ""
    folder: str = ""
    username: str = ""
    password: str = ""  # nur SMB
    kind: str = "smb"

    def checked(self) -> "Settings":
        server, username = self.server.strip(), self.username.strip()
        if not SERVER.fullmatch(server):
            raise NasError("Bitte gib die Adresse des NAS an, etwa 192.168.1.20.")
        folder = parts(self.folder)
        if self.kind == "nfs":
            share, password = "/" + "/".join(parts(self.share, "/")), ""
            if share == "/":
                raise NasError("Bitte gib den Pfad der Freigabe an, etwa /volume1/manga.")
            if not re.fullmatch(r"(\d{1,9}(:\d{1,9})?)?", username):
                raise NasError("Die Benutzer-ID ist eine Zahl, etwa 1000 oder 1000:100.")
        else:
            share, password = self.share.strip().strip("\\/"), self.password
            if not share or re.search(r'[\\/:*?"<>|\x00-\x1f]', share):
                raise NasError("Bitte gib den Namen der Freigabe an, ohne Schrägstriche.")
            if re.search(r'[:*?"<>|]', "".join(folder)):
                raise NasError("Dieser Ordnername ist nicht möglich.")
        names = {*folder, *parts(share)}
        if {".", ".."} & names or re.search(r"[\x00-\x1f]", "".join(names)):
            raise NasError("Dieser Ordnername ist nicht möglich.")
        return replace(
            self,
            server=server,
            share=share,
            folder="/".join(folder),
            username=username,
            password=password,
        )


def parts(path: str, separators: str = r"\/") -> list[str]:
    return [p for p in re.split(f"[{re.escape(separators)}]+", path.strip()) if p]


def load(file: Path) -> Settings:
    try:
        return Settings(**json.loads(file.read_text()))
    except (OSError, ValueError, TypeError):
        return Settings()


def save(file: Path, settings: Settings) -> None:
    """Nicht in der Datenbank: Sonst stünde das Passwort in jeder Sicherung."""
    partial = file.with_suffix(".neu")
    partial.unlink(missing_ok=True)
    handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(handle, "w") as out:
        json.dump(asdict(settings), out, ensure_ascii=False)
    os.replace(partial, file)


class Link:
    """Gemeinsames der Verbindungen. Alle Threads teilen sich eine, sie erneuert sich selbst.

    Unterklassen können stat, scandir und open (nur lesend) und erklären mit explain,
    was bei der Einrichtung schiefging.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.host, _, port = settings.server.partition(":")
        self.port = int(port) if port else None
        self.used = time.monotonic()

    @property
    def root(self) -> "NasPath":
        return NasPath(self, self.settings.folder)

    def when_idle(self, action) -> None:
        """Ruft action auf, sobald länger niemand mehr etwas wollte."""

        def look() -> None:
            if time.monotonic() - self.used >= IDLE:
                action()
            else:
                self.when_idle(action)

        timer = threading.Timer(max(0.05, self.used + IDLE - time.monotonic()), look)
        timer.daemon = True
        timer.start()


class RawFile(io.RawIOBase):
    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def readall(self) -> bytes:
        # Von sich aus fragt Python in winzigen Stücken nach.
        return b"".join(iter(lambda: self.read(1024 * 1024), b""))


def link(settings: Settings) -> Link:
    # Erst bei Bedarf laden, das spart sonst Arbeitsspeicher.
    if settings.kind == "nfs":
        from .nfs import NfsShare as share
    else:
        from .smb import SmbShare as share
    return share(settings)


class NasPath:
    def __init__(self, share: Link, rel: str):
        self.share, self.rel = share, rel

    def __truediv__(self, name: str) -> "NasPath":
        return NasPath(self.share, "/".join(filter(None, (self.rel, str(name)))))

    def __str__(self) -> str:
        settings = self.share.settings
        return "/".join(filter(None, ("/", settings.server, settings.share.strip("/"), self.rel)))

    def __eq__(self, other) -> bool:
        return isinstance(other, NasPath) and (self.share, self.rel) == (other.share, other.rel)

    def __hash__(self) -> int:
        return hash((id(self.share), self.rel))

    @property
    def name(self) -> str:
        return PurePosixPath(self.rel).name

    @property
    def parent(self) -> "NasPath":
        return NasPath(self.share, self.rel.rpartition("/")[0])

    def with_name(self, name: str) -> "NasPath":
        return self.parent / name

    def scandir(self) -> list:
        return self.share.scandir(self.rel)

    def stat(self):
        return self.share.stat(self.rel)

    def _is(self, test) -> bool:
        try:
            return test(self.stat().st_mode)
        except OSError:
            return False

    def exists(self) -> bool:
        return self._is(lambda mode: True)

    def is_dir(self) -> bool:
        return self._is(lambda mode: (mode & 0o170000) == 0o040000)

    def is_file(self) -> bool:
        return self._is(lambda mode: (mode & 0o170000) == 0o100000)

    def open(self, mode: str = "rb") -> io.BufferedReader:
        if mode != "rb":
            raise PermissionError("Das NAS wird nur gelesen.")
        return io.BufferedReader(self.share.open(self.rel), 64 * 1024)

    def read_bytes(self) -> bytes:
        with self.open() as file:
            return file.read()


def scandir(path) -> list:
    """Inhalt eines Ordners, egal ob auf der Platte oder auf dem NAS."""
    if isinstance(path, NasPath):
        return path.scandir()
    with os.scandir(path) as entries:
        return list(entries)


def skipped(name: str) -> bool:
    """„@eaDir“ und ähnliche Verwaltungsordner von NAS-Systemen"""
    return name.startswith((".", "@", "#recycle")) or name == "__MACOSX"


def folders(settings: Settings) -> list[str]:
    """Unterordner des angegebenen Ordners, zum Aussuchen."""
    share = link(settings)
    try:
        entries = attempt(share)
        return sorted(
            (e.name for e in entries if e.is_dir() and not skipped(e.name)), key=str.casefold
        )
    finally:
        share.close()


def connect(settings: Settings) -> Link:
    """Verbindet und prüft, dass dort wirklich etwas liegt."""
    share = link(settings)
    try:
        if not attempt(share):
            raise NasError("Dieser Ordner ist leer.")
    except NasError:
        share.close()
        raise
    return share


def attempt(share: Link) -> list:
    try:
        return share.root.scandir()
    except OSError as exc:
        if message := share.explain(exc):
            raise NasError(message) from exc
        raise NasError(f"Das NAS ist nicht erreichbar. {exc}") from exc
