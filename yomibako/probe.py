"""Prüft, ob der Medienordner gerade erreichbar ist, ohne selbst zu hängen.

Ist eine NFS-Freigabe weg, kann jeder Zugriff darauf beliebig lange warten.
Deshalb schaut ein eigener Thread nach. Geprüft wird nur bei Bedarf, damit
ein NAS schlafen kann, solange niemand liest.
"""

import threading
import time
from pathlib import Path

from .nas import scandir

MAX_AGE = 15  # Sekunden, die ein Ergebnis gilt
LIST_WAIT = 2  # so lange wartet eine Übersicht höchstens
OPEN_WAIT = 15  # beim Öffnen länger: Die Platten müssen vielleicht erst anlaufen
HANGING = 30  # ab hier gilt das NAS als hängend


class Probe:
    def __init__(self, root: Path, on_return=lambda: None):
        self.root, self.on_return = root, on_return
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._started = self._checked = float("-inf")
        self._online: bool | None = None

    def online(self, wait: float = LIST_WAIT) -> bool:
        with self._lock:
            thread = self._thread
            if not thread or not thread.is_alive():
                if time.monotonic() - self._checked < MAX_AGE:
                    return bool(self._online)
                self._started = time.monotonic()
                thread = threading.Thread(target=self._check, name="nas-probe", daemon=True)
                self._thread = thread
                thread.start()
        thread.join(max(0, self._started + wait - time.monotonic()))
        if thread.is_alive():
            self._online = False
        return bool(self._online)

    def move(self, root) -> None:
        """Ab jetzt einen anderen Ordner prüfen."""
        with self._lock:
            self.root, self._thread = root, None
            self._online = None
        self.forget()

    def forget(self) -> None:
        """Beim nächsten Mal neu nachsehen, statt das letzte Ergebnis zu nehmen."""
        self._checked = float("-inf")

    def hanging(self) -> bool:
        self.online()
        return self._thread.is_alive() and time.monotonic() - self._started > HANGING

    def _check(self) -> None:
        online = self._look()
        returned = online and self._online is False
        self._online, self._checked = online, time.monotonic()
        if returned:
            self.on_return()

    def _look(self) -> bool:
        try:
            # Ein leerer Ordner heißt fast immer: Freigabe nicht eingehängt.
            return bool(scandir(self.root))
        except OSError:
            return False
