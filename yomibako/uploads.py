"""Hochladen von Archiven in den lokalen Ordner."""

import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from .archive import ARCHIVE_TYPES
from .scanner import inspect

# Bleibt immer frei, damit Datenbank und System weiterlaufen.
RESERVE = 300 * 1024 * 1024


class UploadError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def check_name(name: str, label: str) -> str:
    name = name.strip()
    if (
        not name
        or len(name.encode()) > 240
        or not name.isprintable()
        or "/" in name
        or "\\" in name
        # Solche Namen überspringt der Scanner.
        or name.startswith((".", "@", "#recycle"))
        or name == "__MACOSX"
    ):
        raise UploadError(400, f"{label} ist nicht erlaubt.")
    return name


def free_space(directory: Path) -> int:
    return max(shutil.disk_usage(directory).free - RESERVE, 0)


class Upload:
    """Nimmt eine Datei stückweise an und legt sie erst fertig geprüft ab."""

    def __init__(self, directory: Path, name: str, series: str, size: int):
        name = check_name(name, "Der Dateiname")
        if PurePosixPath(name).suffix.lower() not in ARCHIVE_TYPES:
            raise UploadError(400, "Nur CBZ, CBR, ZIP und RAR lassen sich hochladen.")
        self.directory = directory
        self.path = f"{check_name(series, 'Der Serienname')}/{name}" if series.strip() else name
        directory.mkdir(parents=True, exist_ok=True)
        self._check_target()
        if size > free_space(directory):
            raise UploadError(507, "Dafür ist im Container nicht genug Platz frei.")
        handle, temp = tempfile.mkstemp(prefix=".upload-", dir=directory)
        self.temp = Path(temp)
        self.file = os.fdopen(handle, "wb")

    def _check_target(self) -> None:
        if (self.directory / self.path).exists():
            raise UploadError(409, "Diese Datei gibt es schon.")

    def write(self, chunk: bytes) -> None:
        if len(chunk) > free_space(self.directory):
            raise UploadError(507, "Der Platz im Container ist voll.")
        self.file.write(chunk)
        self.file.flush()

    def finish(self) -> None:
        """Prüft das Archiv und verschiebt es an seinen Platz."""
        self.file.close()
        error = inspect(self.temp, "zip")["error"]
        if error:
            raise UploadError(422, error)
        self._check_target()
        target = self.directory / self.path
        try:
            target.parent.mkdir(exist_ok=True)
        except FileExistsError:
            raise UploadError(409, "Eine Datei heißt schon wie diese Serie.") from None
        os.replace(self.temp, target)

    def discard(self) -> None:
        self.file.close()
        self.temp.unlink(missing_ok=True)


def remove_leftovers(directory: Path) -> None:
    """Räumt abgebrochene Uploads nach einem Neustart weg."""
    for file in directory.glob(".upload-*"):
        file.unlink(missing_ok=True)
