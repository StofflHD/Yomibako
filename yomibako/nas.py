"""Liest Mangas direkt von einer SMB-Freigabe, ohne sie einzuhängen.

Einhängen darf ein unprivilegierter Container nicht. SmbPath verhält sich wie der
Teil von pathlib.Path, den Yomibako für den Medienordner braucht, und öffnet
alles nur lesend. Fehler kommen immer als OSError an.
"""

import io
import json
import logging
import os
import re
import socket
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
CONNECT_TIMEOUT = 10
IDLE = 300  # Sekunden ohne Zugriff, nach denen getrennt wird, damit das NAS schlafen kann
ANSWER_TIMEOUT = 15  # Sekunden ohne Antwort, nach denen die Verbindung geprüft wird
SERVER = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?(:\d{1,5})?")
# Sitzung oder Freigabe wurde vom NAS beendet, etwa nach langer Pause
SESSION_GONE = {0xC00000C9, 0xC0000203, 0xC000020C, 0xC000035C}

for noisy in ("smbprotocol", "smbclient", "spnego"):
    # Sonst stünden im Protokoll Dutzende Zeilen je Seite. Fehler kommen als Ausnahme an.
    logging.getLogger(noisy).setLevel(logging.CRITICAL)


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
    password: str = ""

    def checked(self) -> "Settings":
        server, share = self.server.strip(), self.share.strip().strip("\\/")
        folder = "/".join(p for p in re.split(r"[\\/]+", self.folder.strip()) if p)
        if not SERVER.fullmatch(server):
            raise NasError("Bitte gib die Adresse des NAS an, etwa 192.168.1.20.")
        if not share or re.search(r'[\\/:*?"<>|\x00-\x1f]', share):
            raise NasError("Bitte gib den Namen der Freigabe an, ohne Schrägstriche.")
        if {".", ".."} & set(folder.split("/")) or re.search(r'[:*?"<>|\x00-\x1f]', folder):
            raise NasError("Dieser Ordnername ist nicht möglich.")
        return Settings(self.enabled, server, share, folder, self.username.strip(), self.password)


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


class Share:
    """Eine Verbindung, die sich alle Threads teilen und die sich selbst erneuert."""

    def __init__(self, settings: Settings):
        import smbclient  # erst bei Bedarf, das spart sonst Arbeitsspeicher

        self._smb = smbclient
        self.settings = settings
        host, _, port = settings.server.partition(":")
        self.host = host
        self._key = f"{host.lower()}:{port or 445}"
        self._cache: dict = {}
        self._lock = threading.Lock()
        self.used = time.monotonic()
        self._options = {
            "username": settings.username or "guest",
            "password": settings.password,
            "port": int(port or 445),
            "connection_cache": self._cache,
            "connection_timeout": CONNECT_TIMEOUT,
            "auth_protocol": "ntlm",
            # Gäste haben keinen Schlüssel, mit dem sich etwas unterschreiben ließe.
            "require_signing": bool(settings.username),
        }

    @property
    def root(self) -> "SmbPath":
        return SmbPath(self, self.settings.folder)

    def _connect(self) -> None:
        with self._lock:
            connection = self._cache.get(self._key)
            if connection and connection.transport.connected:
                return
            self._smb.ClientConfig(
                skip_dfs=True, require_secure_negotiate=bool(self.settings.username)
            )
            try:
                self._smb.register_session(self.host, **self._options)
            except Exception:
                self._drop()
                raise
            connection = self._cache[self._key]
            # Ein ausgeschaltetes NAS soll niemanden minutenlang warten lassen.
            connection._receive_timeout = ANSWER_TIMEOUT
            link = getattr(connection.transport, "_sock", None)
            if link:
                link.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if hasattr(socket, "TCP_USER_TIMEOUT"):
                    limit = ANSWER_TIMEOUT * 1000
                    link.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, limit)

            self._rest_later(connection)

    def _rest_later(self, connection) -> None:
        def look() -> None:
            with self._lock:
                if self._cache.get(self._key) is not connection:
                    return
                if time.monotonic() - self.used >= IDLE:
                    self._drop(connection)
                else:
                    self._rest_later(connection)

        timer = threading.Timer(max(0.05, self.used + IDLE - time.monotonic()), look)
        timer.daemon = True
        timer.start()

    def _drop(self, connection=None) -> None:
        current = self._cache.get(self._key)
        if current and (connection is None or connection is current):
            self._cache.pop(self._key, None)
            try:
                current.transport.close()
            except Exception:
                pass  # war schon getrennt

    def close(self) -> None:
        with self._lock:
            self._drop()

    def call(self, action, rel: str, **options):
        path = "\\".join(["", "", self.host, self.settings.share, *filter(None, rel.split("/"))])
        for attempt in (1, 2):
            self.used = time.monotonic()
            connection = None
            try:
                self._connect()
                connection = self._cache.get(self._key)
                return action(path, **self._options, **options)
            except Exception as exc:
                status = getattr(exc, "ntstatus", getattr(exc, "status", None))
                if status is not None and status not in SESSION_GONE:
                    raise as_os_error(exc) from exc
                with self._lock:
                    self._drop(connection)
                # Nach langer Pause hat das NAS die Verbindung oft schon getrennt.
                if attempt == 2 or connection is None:
                    raise as_os_error(exc) from exc


def as_os_error(exc: Exception) -> OSError:
    return exc if isinstance(exc, OSError) else OSError(str(exc))


class SmbPath:
    def __init__(self, share: Share, rel: str):
        self.share, self.rel = share, rel

    def __truediv__(self, name: str) -> "SmbPath":
        return SmbPath(self.share, "/".join(filter(None, (self.rel, str(name)))))

    def __str__(self) -> str:
        settings = self.share.settings
        return "/".join(filter(None, ("/", settings.server, settings.share, self.rel)))

    def __eq__(self, other) -> bool:
        return isinstance(other, SmbPath) and (self.share, self.rel) == (other.share, other.rel)

    def __hash__(self) -> int:
        return hash((id(self.share), self.rel))

    @property
    def name(self) -> str:
        return PurePosixPath(self.rel).name

    @property
    def parent(self) -> "SmbPath":
        return SmbPath(self.share, self.rel.rpartition("/")[0])

    def with_name(self, name: str) -> "SmbPath":
        return self.parent / name

    def scandir(self) -> list:
        def entries(path, **options):
            return [Entry(e) for e in self.share._smb.scandir(path, **options)]

        return self.share.call(entries, self.rel)

    def stat(self):
        return self.share.call(self.share._smb.stat, self.rel)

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
        raw = self.share.call(
            self.share._smb.open_file,
            self.rel,
            mode="rb",
            buffering=0,
            share_access="rwd",  # andere dürfen die Datei gleichzeitig benutzen
        )
        return io.BufferedReader(_Reader(raw, self.share), 64 * 1024)

    def read_bytes(self) -> bytes:
        with self.open() as file:
            return file.read()


class Entry:
    """Wie os.DirEntry. Nutzt, was die Auflistung schon enthält, statt je Datei nachzufragen."""

    def __init__(self, entry):
        self.name = entry.name
        self._link, self._directory = entry.is_symlink(), entry.is_dir(follow_symlinks=False)
        info = entry.smb_info
        modified = (info.last_write_time - EPOCH) // timedelta(microseconds=1) * 1000
        self._stat = SimpleNamespace(st_size=info.end_of_file, st_mtime_ns=modified)

    def is_dir(self, follow_symlinks: bool = False) -> bool:
        return self._directory

    def is_file(self, follow_symlinks: bool = False) -> bool:
        return not self._link and not self._directory

    def stat(self) -> SimpleNamespace:
        return self._stat


class _Reader(io.RawIOBase):
    """Übersetzt Verbindungsfehler beim Lesen in OSError."""

    def __init__(self, raw, share: Share):
        self._raw, self._share = raw, share

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def _try(self, action, *args):
        self._share.used = time.monotonic()
        try:
            return action(*args)
        except Exception as exc:
            raise as_os_error(exc) from exc

    def readinto(self, buffer) -> int:
        return self._try(self._raw.readinto, buffer)

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._try(self._raw.seek, offset, whence)

    def tell(self) -> int:
        return self._raw.tell()

    def close(self) -> None:
        if not self.closed:
            try:
                self._raw.close()
            except Exception:
                pass  # Verbindung weg, damit ist die Datei auch zu
        super().close()


def scandir(path) -> list:
    """Inhalt eines Ordners, egal ob auf der Platte oder auf dem NAS."""
    if isinstance(path, SmbPath):
        return path.scandir()
    with os.scandir(path) as entries:
        return list(entries)


def skipped(name: str) -> bool:
    """„@eaDir“ und ähnliche Verwaltungsordner von NAS-Systemen"""
    return name.startswith((".", "@", "#recycle")) or name == "__MACOSX"


def folders(settings: Settings) -> list[str]:
    """Unterordner des angegebenen Ordners, zum Aussuchen."""
    share = Share(settings)
    try:
        entries = attempt(share)
        return sorted(
            (e.name for e in entries if e.is_dir() and not skipped(e.name)), key=str.casefold
        )
    finally:
        share.close()


def connect(settings: Settings) -> Share:
    """Verbindet und prüft, dass dort wirklich etwas liegt."""
    share = Share(settings)
    try:
        if not attempt(share):
            raise NasError("Dieser Ordner ist leer.")
    except NasError:
        share.close()
        raise
    return share


def attempt(share: Share) -> list:
    try:
        return share.root.scandir()
    except OSError as exc:
        cause = exc.__cause__ if exc.__cause__ is not None else exc
        status = getattr(cause, "ntstatus", getattr(cause, "status", None))
        known = {
            0xC000006D: "Benutzername oder Passwort stimmt nicht.",
            0xC000006E: "Dieses Konto darf sich am NAS nicht anmelden.",
            0xC0000022: "Dieses Konto darf den Ordner auf dem NAS nicht lesen.",
            0xC00000CC: "Diese Freigabe gibt es auf dem NAS nicht.",
            0xC0000225: "Diese Freigabe gibt es auf dem NAS nicht.",
            0xC0000034: "Diesen Ordner gibt es in der Freigabe nicht.",
            0xC000003A: "Diesen Ordner gibt es in der Freigabe nicht.",
            0xC0000103: "Das ist kein Ordner.",
        }
        if status in known:
            raise NasError(known[status]) from exc
        if "guest" in str(cause).lower():
            raise NasError("Das NAS kennt diesen Benutzer nicht.") from exc
        raise NasError(f"Das NAS ist nicht erreichbar. {cause}") from exc
