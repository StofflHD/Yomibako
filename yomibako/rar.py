"""Lesen von RAR- und 7-Zip-Archiven (CBR, CB7) mit freien Werkzeugen aus Debian.

Kein freies Programm kann alle Varianten: bsdtar scheitert an soliden
RAR4-Archiven, unar an manchen RAR5-Archiven. Deshalb übernimmt bsdtar RAR5
und 7-Zip, unar das ältere Format. Mehrteilige RAR5-Archive liest volumes.py.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from .nas import NasPath, scandir

RAR4 = b"Rar!\x1a\x07\x00"
RAR5 = b"Rar!\x1a\x07\x01\x00"
SEVEN_ZIP = b"7z\xbc\xaf\x27\x1c"
TIMEOUT = 300
# Mehrteilige Archive heißen x.part1.rar, x.part2.rar, … oder x.rar, x.r00, x.r01, …
PART = re.compile(r"(.*)\.part(\d+)\.(?:rar|cbr)", re.I | re.S)
OLD_PART = re.compile(r"(.*)\.r(\d\d)", re.I | re.S)
# Ohne UTF-8-Locale brechen die Werkzeuge bei Umlauten in Dateinamen ab.
ENV = {**os.environ, "LC_ALL": "C.UTF-8"}


class RarError(Exception):
    pass


def archive_kind(path: Path) -> str | None:
    """„rar4“, „rar5“ oder „7z“; None bei allem anderen (Endung egal)."""
    with path.open("rb") as file:
        magic = file.read(8)
    for kind, start in (("rar5", RAR5), ("rar4", RAR4), ("7z", SEVEN_ZIP)):
        if magic.startswith(start):
            return kind
    return None


def is_volume(path: Path) -> bool:
    """Ob die Datei Teil eines mehrteiligen Archivs ist. Der Name allein genügt nicht."""
    with path.open("rb") as file:
        head = file.read(64)
    if head.startswith(RAR4):
        return len(head) > 10 and bool(head[10] & 1)
    if not head.startswith(RAR5):
        return False
    numbers, value, shift = [], 0, 0
    for byte in head[12:]:  # nach Kennung und Prüfsumme: Zahlen mit variabler Länge
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            numbers.append(value)
            value = shift = 0
    # Größe, Art (1 = Hauptkopf), Kopf-Schalter, [Größe der Zusatzdaten], Archiv-Schalter
    if len(numbers) < 5 or numbers[1] != 1:
        return False
    return bool(numbers[4 if numbers[2] & 1 else 3] & 1)


def is_later_name(name: str) -> bool:
    """Ob der Name nach einem zweiten oder späteren Teil aussieht."""
    part = PART.fullmatch(name)
    return bool(OLD_PART.fullmatch(name) or (part and int(part[2]) > 1))


def later_volumes(name: str, others: list[str]) -> list[str]:
    """Sucht zu einem ersten Teil die übrigen heraus, in der richtigen Reihenfolge."""
    part = PART.fullmatch(name)
    pattern, base = (PART, part[1]) if part else (OLD_PART, name.rpartition(".")[0])
    matches = [(m, n) for n in others if is_later_name(n) and (m := pattern.fullmatch(n))]
    found = [(int(m[2]), n) for m, n in matches if m[1].casefold() == base.casefold()]
    return [n for _, n in sorted(found)]


def volumes(path: Path) -> list[Path]:
    """Alle Teile des Archivs; bei normalen Archiven nur die Datei selbst."""
    if not is_volume(path):
        return [path]
    names = later_volumes(path.name, [e.name for e in scandir(path.parent)])
    pattern, first = (PART, 2) if PART.fullmatch(path.name) else (OLD_PART, 0)
    numbers = [int(pattern.fullmatch(n)[2]) for n in names]
    if not numbers or numbers != list(range(first, first + len(numbers))):
        raise RarError("Von diesem mehrteiligen Archiv fehlen Teile.")
    return [path, *(path.with_name(n) for n in names)]


@contextmanager
def local_copy(path, directory: Path):
    """Die Werkzeuge brauchen eine echte Datei: Vom NAS wird das Archiv erst geholt."""
    if not isinstance(path, NasPath):
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="tmp-", dir=directory) as temp:
        for part in volumes(path):
            with part.open("rb") as source, open(Path(temp, part.name), "wb") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
        yield Path(temp, path.name)


def _run(*args) -> bytes:
    try:
        done = subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True, env=ENV, timeout=TIMEOUT
        )
    except FileNotFoundError:
        raise RarError(f"Zum Entpacken fehlt das Programm „{args[0]}“.") from None
    except subprocess.TimeoutExpired:
        raise RarError("Das Entpacken hat zu lange gedauert.") from None
    if done.returncode:
        raise _error(done.stderr + done.stdout[-2000:])
    return done.stdout


def _error(output: bytes) -> RarError:
    text = output.decode(errors="replace").lower()
    if "encrypt" in text or "password" in text or "passphrase" in text:
        return RarError("Das Archiv ist mit einem Passwort geschützt.")
    # Bei RAR5 nennt bsdtar ein fehlendes Passwort nicht immer als Grund.
    return RarError("Das Archiv ist beschädigt oder mit einem Passwort geschützt.")


def _entries(path: Path) -> list[dict]:
    """Inhaltsverzeichnis eines RAR4-Archivs."""
    parts = volumes(path)
    output = _run("lsar", "-j", "--", str(path)).decode(errors="replace")
    try:
        # strict=False: lsar maskiert Steuerzeichen nicht überall, etwa in Kommentaren.
        listing = json.loads(output, strict=False)
        entries = listing["lsarContents"]
    except (ValueError, KeyError):
        raise RarError("Das Inhaltsverzeichnis des RAR-Archivs ist nicht lesbar.") from None
    if len(parts) > 1 and listing.get("lsarProperties", {}).get("XADIsCorrupted"):
        raise RarError("Von diesem mehrteiligen Archiv fehlen Teile oder es ist beschädigt.")
    if any(e.get("XADIsLink") for e in entries):
        raise RarError("Archive mit Verknüpfungen werden nicht unterstützt.")
    if any(e.get("XADIsEncrypted") for e in entries):
        raise RarError("Das Archiv ist mit einem Passwort geschützt.")
    return [e for e in entries if not e.get("XADIsDirectory")]


def list_files(path: Path) -> list[str]:
    if archive_kind(path) == "rar4":
        return [e["XADFileName"] for e in _entries(path)]
    if len(volumes(path)) > 1:
        return [name for name, _, _ in _stream(path)]
    names = _run("bsdtar", "-tf", str(path)).decode(errors="replace").splitlines()
    return [n for n in names if not n.endswith("/")]


def read_file(path: Path, name: str, limit: int) -> bytes:
    """Liest eine einzelne Datei, ohne das ganze Archiv abzulegen."""
    if archive_kind(path) == "rar4":
        entry = next((e for e in _entries(path) if e["XADFileName"] == name), None)
        if entry is None:
            raise RarError("Datei nicht im Archiv.")
        if entry.get("XADFileSize", 0) > limit:
            raise RarError("Datei im Archiv ist zu groß.")
        with tempfile.TemporaryDirectory(prefix="yomibako-") as target:
            _run("unar", "-q", "-D", "-o", target, "-i", "--", str(path), str(entry["XADIndex"]))
            files = _regular_files(Path(target))
            if len(files) != 1:
                raise RarError("Datei nicht lesbar.")
            return files[0].read_bytes()
    position = list_files(path).index(name)
    for number, (_, size, file) in enumerate(_stream(path)):
        if number == position:
            if size > limit:
                raise RarError("Datei im Archiv ist zu groß.")
            return file.read()
    raise RarError("Datei nicht im Archiv.")


def extract(path: Path, target: Path, wanted, sort_key, limit: int) -> int:
    """Entpackt alle Seiten in Lesereihenfolge als target/0, target/1, …

    Namen aus dem Archiv werden nie als Pfad benutzt.
    """
    parts: list[tuple[str, Path]] = []
    with tempfile.TemporaryDirectory(prefix="tmp-", dir=target.parent) as raw_dir:
        raw = Path(raw_dir)
        if archive_kind(path) == "rar4":
            if sum(e.get("XADFileSize", 0) for e in _entries(path)) > limit:
                raise RarError("Das Archiv ist zu groß für den Zwischenspeicher.")
            _run("unar", "-q", "-D", "-r", "-o", str(raw), "--", str(path))
            parts = [(f.relative_to(raw).as_posix(), f) for f in _regular_files(raw)]
        else:
            total = 0
            for number, (name, size, file) in enumerate(_stream(path)):
                total += size
                if total > limit:
                    raise RarError("Das Archiv ist zu groß für den Zwischenspeicher.")
                if wanted(name):
                    with open(raw / str(number), "wb") as out:
                        shutil.copyfileobj(file, out)
                    parts.append((name, raw / str(number)))
        pages = sorted((p for p in parts if wanted(p[0])), key=lambda p: sort_key(p[0]))
        target.mkdir()
        for number, (_, file) in enumerate(pages):
            file.rename(target / str(number))
    return len(pages)


def _regular_files(root: Path) -> list[Path]:
    return [
        Path(folder) / name
        for folder, _, names in os.walk(root)
        for name in names
        if not (Path(folder) / name).is_symlink()
    ]


def _stream(path: Path):
    """Liefert (Name, Größe, Datei) aus einem RAR5- oder 7-Zip-Archiv in einem Durchgang."""
    parts = [str(p) for p in volumes(path)]
    if len(parts) > 1:
        command = [sys.executable, "-I", str(Path(__file__).with_name("volumes.py")), *parts]
    else:
        command = ["bsdtar", "-cf", "-", "--format", "pax", f"@{path}"]
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                env=ENV,
            )
        except FileNotFoundError:
            raise RarError("Zum Entpacken fehlt das Programm „bsdtar“.") from None
        watchdog = threading.Timer(TIMEOUT, process.kill)
        watchdog.start()
        finished = False
        try:
            try:
                with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
                    for member in archive:
                        if member.isfile():
                            yield member.name, member.size, archive.extractfile(member)
                process.stdout.read()
                finished = process.wait() == 0
            except (tarfile.TarError, EOFError):
                pass
            if not finished:
                process.wait()
                errors.seek(0)
                raise _error(errors.read())
        finally:
            # Greift auch, wenn der Aufrufer nach der gesuchten Datei aufhört.
            watchdog.cancel()
            process.kill()
            process.wait()
            process.stdout.close()
