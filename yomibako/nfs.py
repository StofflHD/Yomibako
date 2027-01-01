"""Liest von einer NFS-Freigabe (Version 3), nur mit den Abfragen, die Lesen braucht.

Beschrieben in RFC 1813 (NFS und MOUNT), RFC 5531 (RPC) und RFC 4506 (XDR).
"""

import errno
import io
import itertools
import os
import random
import socket
import struct
import threading
import time
from types import SimpleNamespace

from .nas import CONNECT_TIMEOUT, Link, RawFile, Settings

ANSWER_TIMEOUT = 30  # Schlafende Platten brauchen eine Weile, bis sie antworten.
HANDLE_AGE = 60
MAX_READ = 1024 * 1024
MAX_ANSWER = 8 * 1024 * 1024
PORTMAP, NFS, MOUNT = (100000, 2), (100003, 3), (100005, 3)
GETATTR, LOOKUP, READ, READDIRPLUS, FSINFO = 1, 3, 6, 17, 19
PERM, NOENT, ACCES, NOTDIR, STALE, BADHANDLE, LATER = 1, 2, 13, 20, 70, 10001, 10008
KINDS = {1: 0o100000, 2: 0o040000, 5: 0o120000}

_xids = itertools.count(random.getrandbits(30))


class NfsError(OSError):
    """Das NAS hat die Anfrage beantwortet, aber abgelehnt."""

    def __init__(self, status: int, mounting: bool = False):
        super().__init__(f"{os.strerror(status) if status < 1000 else 'NFS-Fehler'} ({status})")
        self.status, self.mounting = status, mounting


class NoNfs(OSError):
    """Portmapper, NFS oder MOUNT fehlt in der nötigen Version."""


def opaque(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data + bytes(-len(data) % 4)


class Answer:
    """Liest XDR der Reihe nach."""

    def __init__(self, data: bytes):
        self.data, self.at = data, 0

    def take(self, size: int) -> bytes:
        part = self.data[self.at : self.at + size]
        if len(part) != size:
            raise OSError("Unvollständige Antwort vom NAS.")
        self.at += size
        return part

    def number(self) -> int:
        return int.from_bytes(self.take(4))

    def long(self) -> int:
        return int.from_bytes(self.take(8))

    def opaque(self) -> bytes:
        size = self.number()
        data = self.take(size)
        self.take(-size % 4)
        return data

    def attributes(self) -> SimpleNamespace:
        kind, mode, _links, _uid, _gid = (self.number() for _ in range(5))
        size = self.long()
        self.take(8 + 8 + 8 + 8 + 8)  # belegt, Gerät, Dateisystem, Nummer, Zugriff
        seconds, nanos = self.number(), self.number()
        self.take(8)
        return SimpleNamespace(
            st_mode=KINDS.get(kind, 0) | (mode & 0o7777),
            st_size=size,
            st_mtime_ns=seconds * 10**9 + nanos,
        )

    def maybe_attributes(self) -> SimpleNamespace | None:
        return self.attributes() if self.number() else None


def connect(host: str, port: int) -> socket.socket:
    """Viele Server nehmen nur Absender unter 1024 an. Das darf der Dienst, sonst root."""
    ports = list(range(600, 1024))
    random.shuffle(ports)
    for source in ports:
        try:
            link = socket.create_connection((host, port), CONNECT_TIMEOUT, ("", source))
            break
        except PermissionError:
            link = socket.create_connection((host, port), CONNECT_TIMEOUT)
            break
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, errno.EADDRNOTAVAIL):
                raise
    else:
        raise OSError("Kein freier Port für die Verbindung zum NAS.")
    link.settimeout(ANSWER_TIMEOUT)
    link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return link


def receive(link: socket.socket, size: int) -> bytearray:
    data = bytearray(size)
    view, done = memoryview(data), 0
    while done < size:
        count = link.recv_into(view[done:])
        if not count:
            raise ConnectionResetError("Das NAS hat die Verbindung getrennt.")
        done += count
    return data


def ask(link: socket.socket, program: tuple, procedure: int, args: bytes, who: bytes) -> Answer:
    xid = next(_xids) & 0xFFFFFFFF
    call = struct.pack(">6I", xid, 0, 2, *program, procedure) + who + struct.pack(">2I", 0, 0)
    link.sendall(struct.pack(">I", 0x80000000 | len(call + args)) + call + args)
    while True:
        data, last = bytearray(), False
        while not last:
            head = int.from_bytes(receive(link, 4))
            last, size = bool(head & 0x80000000), head & 0x7FFFFFFF
            if len(data) + size > MAX_ANSWER:
                raise OSError("Unerwartet große Antwort vom NAS.")
            data += receive(link, size)
        answer = Answer(bytes(data))
        if answer.number() == xid:
            break
    answer.number()
    if answer.number():  # abgelehnt: falsche Version oder Anmeldung
        raise NfsError(ACCES, mounting=True)
    answer.number()
    answer.opaque()
    if answer.number():
        raise NoNfs
    return answer


class NfsShare(Link):
    """NFS 3 kennt keine Sitzung: Jede Anfrage steht für sich, Verbindungen sind austauschbar."""

    def __init__(self, settings: Settings):
        super().__init__(settings)
        uid, _, gid = (settings.username or "0").partition(":")
        # Nur eine Angabe, kein Nachweis: So funktioniert die Anmeldung bei NFS.
        name = opaque(b"yomibako")
        who = struct.pack(">I", 0) + name + struct.pack(">3I", int(uid), int(gid or uid), 0)
        self._who = struct.pack(">I", 1) + opaque(who)
        self._lock = threading.Lock()
        self._idle: list[socket.socket] = []
        self._port = self._root = None
        self._read_size = 32 * 1024
        self._handles: dict[str, bytes] = {}
        self._handles_from = 0.0
        self._resting = False

    # --- Verbindung ---

    def _once(self, port: int, program: tuple, procedure: int, args: bytes) -> Answer:
        link = connect(self.host, port)
        try:
            return ask(link, program, procedure, args, self._who)
        finally:
            link.close()

    def _find(self, program: tuple) -> int:
        args = struct.pack(">4I", *program, socket.IPPROTO_TCP, 0)
        try:
            port = self._once(self.port or 111, PORTMAP, 3, args).number()
        except ConnectionRefusedError as exc:
            raise NoNfs from exc
        if not port:
            raise NoNfs
        return port

    def _mount(self) -> bytes:
        mount, port = self._find(MOUNT), self._find(NFS)
        path = self.settings.share.encode(errors="surrogateescape")
        answer = self._once(mount, MOUNT, 1, opaque(path))
        if status := answer.number():
            raise NfsError(status, mounting=True)
        root = answer.opaque()
        answer = self._once(port, NFS, FSINFO, opaque(root))
        if not answer.number():
            answer.maybe_attributes()
            self._read_size = min(answer.number() or self._read_size, MAX_READ)
        with self._lock:
            self._handles = {}
            self._root, self._port = root, port
        return root

    def exports(self) -> list[str]:
        answer, names = self._once(self._find(MOUNT), MOUNT, 5, b""), []
        while answer.number():
            names.append(answer.opaque().decode(errors="replace"))
            while answer.number():  # wer darf
                answer.opaque()
        return names

    def _ask(self, procedure: int, args: bytes) -> Answer:
        for wait in (1, 2, 4, 8, None):
            answer = self._send(procedure, args)
            status = answer.number()
            if not status:
                return answer
            if status != LATER or wait is None:
                raise NfsError(status)
            time.sleep(wait)  # Das NAS holt die Datei gerade erst hervor.

    def _send(self, procedure: int, args: bytes) -> Answer:
        self.used = time.monotonic()
        with self._lock:
            link, port = self._idle.pop() if self._idle else None, self._port
        if link:
            try:
                return self._through(link, procedure, args)
            except TimeoutError:
                raise
            except (ConnectionError, BrokenPipeError):
                self.close()  # Nach langer Pause hat das NAS getrennt, die übrigen auch.
        return self._through(connect(self.host, port), procedure, args)

    def _through(self, link: socket.socket, procedure: int, args: bytes) -> Answer:
        try:
            answer = ask(link, NFS, procedure, args, self._who)
        except BaseException:
            link.close()
            raise
        with self._lock:
            self._idle.append(link)
            if not self._resting:
                self._resting = True
                self.when_idle(self._rest)
        return answer

    def _rest(self) -> None:
        with self._lock:
            self._resting = False
        self.close()

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for link in idle:
            link.close()

    # --- Dateien ---

    def _handle(self, rel: str) -> bytes:
        # Andere Threads können root und handles jederzeit verwerfen.
        root = self._root or self._mount()
        if not rel:
            return root
        if time.monotonic() - self._handles_from > HANDLE_AGE:
            self._handles, self._handles_from = {}, time.monotonic()
        handles = self._handles
        if rel not in handles:
            handles[rel] = self._lookup(rel)[0]
        return handles[rel]

    def _lookup(self, rel: str) -> tuple[bytes, SimpleNamespace]:
        parent, _, name = rel.rpartition("/")
        folder = self._handle(parent)
        answer = self._ask(LOOKUP, opaque(folder) + opaque(name.encode(errors="surrogateescape")))
        handle = answer.opaque()
        return handle, answer.maybe_attributes() or self._attributes(handle)

    def _attributes(self, handle: bytes) -> SimpleNamespace:
        return self._ask(GETATTR, opaque(handle)).attributes()

    def _fresh(self, action):
        """Nach einem Neustart des NAS können die gemerkten Nummern ungültig sein."""
        for attempt in (1, 2):
            try:
                return action()
            except NfsError as exc:
                if attempt == 2 or exc.mounting or exc.status not in (STALE, BADHANDLE):
                    raise
            except ConnectionRefusedError:
                if attempt == 2 or self._root is None:
                    raise
            self._root = None

    def stat(self, rel: str) -> SimpleNamespace:
        return self._fresh(
            lambda: self._lookup(rel)[1] if rel else self._attributes(self._handle(""))
        )

    def scandir(self, rel: str) -> list:
        return self._fresh(lambda: self._list(rel))

    def _list(self, rel: str) -> list:
        folder, entries = self._handle(rel), []
        cookie, check, end = bytes(8), bytes(8), False
        while not end:
            limits = struct.pack(">2I", 32 * 1024, min(self._read_size, 128 * 1024))
            answer = self._ask(READDIRPLUS, opaque(folder) + cookie + check + limits)
            answer.maybe_attributes()
            check, before = answer.take(8), cookie
            while answer.number():
                answer.take(8)
                name = answer.opaque().decode(errors="surrogateescape")
                cookie, info = answer.take(8), answer.maybe_attributes()
                handle = answer.opaque() if answer.number() else None
                if name in (".", ".."):
                    continue
                path = f"{rel}/{name}" if rel else name
                if not info or not handle:
                    handle, info = self._lookup(path)
                entry = Entry(name, info)
                if entry.is_dir():
                    self._handles[path] = handle
                entries.append(entry)
            end = bool(answer.number())
            if not end and cookie == before:
                raise OSError("Der Ordner lässt sich nicht vollständig auflisten.")
        return entries

    def open(self, rel: str) -> io.RawIOBase:
        handle, info = self._fresh(lambda: self._lookup(rel))
        if (info.st_mode & 0o170000) != 0o100000:
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), rel)
        return Reader(self, handle, info.st_size)

    def read(self, handle: bytes, offset: int, size: int) -> bytes:
        size = min(size, self._read_size)
        answer = self._ask(READ, opaque(handle) + struct.pack(">QI", offset, size))
        answer.maybe_attributes()
        answer.take(8)  # Anzahl und „Ende erreicht“, steckt beides in den Daten
        return answer.opaque()

    def explain(self, exc: OSError) -> str | None:
        if isinstance(exc, NoNfs):
            return "Auf dem NAS ist NFS in Version 3 nicht eingeschaltet."
        if not isinstance(exc, NfsError):
            return None
        if exc.mounting and exc.status in (NOENT, NOTDIR, ACCES, PERM):
            try:
                names = self.exports()
            except OSError:
                names = []
            if names and self.settings.share not in names:
                return f"Diese Freigabe gibt es auf dem NAS nicht. Vorhanden: {', '.join(names)}"
            if exc.status == NOENT:
                return "Diese Freigabe gibt es auf dem NAS nicht."
            return (
                "Das NAS lässt Yomibako nicht zu. Trage dort die IP-Adresse des Containers"
                " in den NFS-Regeln der Freigabe ein."
            )
        return {
            NOENT: "Diesen Ordner gibt es in der Freigabe nicht.",
            NOTDIR: "Das ist kein Ordner.",
            ACCES: "Diese Benutzer-ID darf den Ordner auf dem NAS nicht lesen.",
            PERM: "Diese Benutzer-ID darf den Ordner auf dem NAS nicht lesen.",
        }.get(exc.status)


class Entry:
    def __init__(self, name: str, info: SimpleNamespace):
        self.name, self._info = name, info

    def is_dir(self, follow_symlinks: bool = False) -> bool:
        return (self._info.st_mode & 0o170000) == 0o040000

    def is_file(self, follow_symlinks: bool = False) -> bool:
        return (self._info.st_mode & 0o170000) == 0o100000

    def stat(self) -> SimpleNamespace:
        return self._info


class Reader(RawFile):
    def __init__(self, share: NfsShare, handle: bytes, size: int):
        self._share, self._handle, self._size, self._at = share, handle, size, 0

    def readinto(self, buffer) -> int:
        if self._at >= self._size or not len(buffer):
            return 0
        data = self._share.read(self._handle, self._at, len(buffer))
        buffer[: len(data)] = data
        self._at += len(data)
        return len(data)

    def seek(self, offset: int, whence: int = 0) -> int:
        self._at = max(0, offset + (0, self._at, self._size)[whence])
        return self._at

    def tell(self) -> int:
        return self._at
