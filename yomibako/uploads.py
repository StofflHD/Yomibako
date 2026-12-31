"""Hochladen von Archiven in den lokalen Ordner."""

import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from .archive import ARCHIVE_TYPES, is_image
from .files import FileError, check_name, join
from .rar import OLD_PART, is_volume
from .scanner import inspect

# Bleibt immer frei, damit Datenbank und System weiterlaufen.
RESERVE = 300 * 1024 * 1024


def free_space(directory: Path) -> int:
    return max(shutil.disk_usage(directory).free - RESERVE, 0)


class Upload:
    """Nimmt eine Datei stückweise an und legt sie erst fertig geprüft ab."""

    def __init__(self, directory: Path, name: str, folder: str, size: int):
        name = check_name(name, "Der Dateiname")
        self.old_part = bool(OLD_PART.fullmatch(name))
        # Seite eines Bildordners; in keinem Ordner wäre sie kein Buch.
        self.page = bool(folder) and (is_image(name) or name == "ComicInfo.xml")
        archive = PurePosixPath(name).suffix.lower() in ARCHIVE_TYPES or self.old_part
        if not archive and not self.page:
            raise FileError(
                400, "Möglich sind CBZ, CBR, CB7, ZIP, RAR, 7Z, PDF und Ordner mit Bildern."
            )
        self.directory = directory
        parts = folder.split("/") if folder else []
        self.path = join("/".join(check_name(p, "Der Ordnername") for p in parts), name)
        directory.mkdir(parents=True, exist_ok=True)
        self._check_target()
        if size > free_space(directory):
            raise FileError(507, "Dafür ist im Container nicht genug Platz frei.")
        handle, temp = tempfile.mkstemp(prefix=".upload-", dir=directory)
        self.temp = Path(temp)
        self.file = os.fdopen(handle, "wb")

    def _check_target(self) -> None:
        target = self.directory / self.path
        # Symbolische Links dürfen nicht aus dem lokalen Ordner herausführen.
        if target.parent.resolve() != self.directory.resolve() / Path(self.path).parent:
            raise FileError(400, "Dieser Ordner ist nicht erlaubt.")
        if target.exists():
            raise FileError(409, "Diese Datei gibt es schon.")

    def write(self, chunk: bytes) -> None:
        if len(chunk) > free_space(self.directory):
            raise FileError(507, "Der Platz im Container ist voll.")
        self.file.write(chunk)
        self.file.flush()

    def finish(self) -> None:
        """Prüft das Archiv und verschiebt es an seinen Platz."""
        self.file.close()
        # Einzelne Teile lassen sich erst prüfen, wenn alle da sind. Das macht der Scan.
        if not self.page and not is_volume(self.temp):
            error = inspect(self.temp, "zip")["error"]
            if self.old_part:
                error = "Das ist kein Teil eines RAR-Archivs."
            if error:
                raise FileError(422, error)
        self._check_target()
        target = self.directory / self.path
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except (FileExistsError, NotADirectoryError):
            raise FileError(409, "Eine Datei heißt schon wie dieser Ordner.") from None
        os.replace(self.temp, target)

    def discard(self) -> None:
        self.file.close()
        self.temp.unlink(missing_ok=True)


def remove_leftovers(directory: Path) -> None:
    """Räumt abgebrochene Uploads nach einem Neustart weg."""
    for file in directory.glob(".upload-*"):
        file.unlink(missing_ok=True)
