"""Liest von einer SMB-Freigabe (Windows-Freigabe, Samba)."""

import io
import logging
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import smbclient

from .nas import CONNECT_TIMEOUT, Link, RawFile, Settings

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
ANSWER_TIMEOUT = 15  # Sekunden ohne Antwort, nach denen die Verbindung geprüft wird
# Sitzung oder Freigabe wurde vom NAS beendet, etwa nach langer Pause
SESSION_GONE = {0xC00000C9, 0xC0000203, 0xC000020C, 0xC000035C}
KNOWN = {
    0xC000006D: "Benutzername oder Passwort stimmt nicht.",
    0xC000006E: "Dieses Konto darf sich am NAS nicht anmelden.",
    0xC0000022: "Dieses Konto darf den Ordner auf dem NAS nicht lesen.",
    0xC00000CC: "Diese Freigabe gibt es auf dem NAS nicht.",
    0xC0000225: "Diese Freigabe gibt es auf dem NAS nicht.",
    0xC0000034: "Diesen Ordner gibt es in der Freigabe nicht.",
    0xC000003A: "Diesen Ordner gibt es in der Freigabe nicht.",
    0xC0000103: "Das ist kein Ordner.",
}

for noisy in ("smbprotocol", "smbclient", "spnego"):
    # Sonst stünden im Protokoll Dutzende Zeilen je Seite. Fehler kommen als Ausnahme an.
    logging.getLogger(noisy).setLevel(logging.CRITICAL)


class SmbShare(Link):
    def __init__(self, settings: Settings):
        super().__init__(settings)
        self._key = f"{self.host.lower()}:{self.port or 445}"
        self._cache: dict = {}
        self._lock = threading.Lock()
        self._options = {
            "username": settings.username or "guest",
            "password": settings.password,
            "port": self.port or 445,
            "connection_cache": self._cache,
            "connection_timeout": CONNECT_TIMEOUT,
            "auth_protocol": "ntlm",
            # Gäste haben keinen Schlüssel, mit dem sich etwas unterschreiben ließe.
            "require_signing": bool(settings.username),
        }

    def _connect(self) -> None:
        with self._lock:
            connection = self._cache.get(self._key)
            if connection and connection.transport.connected:
                return
            smbclient.ClientConfig(
                skip_dfs=True, require_secure_negotiate=bool(self.settings.username)
            )
            try:
                smbclient.register_session(self.host, **self._options)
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

            self.when_idle(lambda: self._rest(connection))

    def _rest(self, connection) -> None:
        with self._lock:
            self._drop(connection)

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

    def scandir(self, rel: str) -> list:
        def entries(path, **options):
            return [Entry(e) for e in smbclient.scandir(path, **options)]

        return self.call(entries, rel)

    def stat(self, rel: str):
        return self.call(smbclient.stat, rel)

    def open(self, rel: str) -> io.RawIOBase:
        # share_access: andere dürfen die Datei gleichzeitig benutzen
        options = {"mode": "rb", "buffering": 0, "share_access": "rwd"}
        return Reader(self.call(smbclient.open_file, rel, **options), self)

    def explain(self, exc: OSError) -> str | None:
        cause = exc.__cause__ or exc
        status = getattr(cause, "ntstatus", getattr(cause, "status", None))
        if "guest" in str(cause).lower() and status not in KNOWN:
            return "Das NAS kennt diesen Benutzer nicht."
        return KNOWN.get(status)


def as_os_error(exc: Exception) -> OSError:
    return exc if isinstance(exc, OSError) else OSError(str(exc))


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


class Reader(RawFile):
    """Übersetzt Verbindungsfehler beim Lesen in OSError."""

    def __init__(self, raw, share: SmbShare):
        self._raw, self._share = raw, share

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
