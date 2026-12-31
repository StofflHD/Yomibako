"""Lesen von RAR-Archiven (CBR) mit freien Werkzeugen aus Debian.

Kein freies Programm kann alle Varianten: bsdtar scheitert an soliden
RAR4-Archiven, unar an manchen RAR5-Archiven. Deshalb übernimmt bsdtar RAR5
und unar das ältere Format.
"""

import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
from pathlib import Path

RAR4 = b"Rar!\x1a\x07\x00"
RAR5 = b"Rar!\x1a\x07\x01\x00"
TIMEOUT = 300
# Ohne UTF-8-Locale brechen die Werkzeuge bei Umlauten in Dateinamen ab.
ENV = {**os.environ, "LC_ALL": "C.UTF-8"}


class RarError(Exception):
    pass


def rar_version(path: Path) -> int | None:
    """4 oder 5; None, wenn die Datei kein RAR-Archiv ist (Endung egal)."""
    with open(path, "rb") as file:
        magic = file.read(8)
    if magic.startswith(RAR5):
        return 5
    return 4 if magic.startswith(RAR4) else None


def _run(*args) -> bytes:
    try:
        done = subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True, env=ENV, timeout=TIMEOUT
        )
    except FileNotFoundError:
        raise RarError(f"Für CBR fehlt das Programm „{args[0]}“.") from None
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
    return RarError("Das RAR-Archiv ist beschädigt oder mit einem Passwort geschützt.")


def _entries(path: Path) -> list[dict]:
    """Inhaltsverzeichnis eines RAR4-Archivs."""
    output = _run("lsar", "-j", "--", str(path)).decode(errors="replace")
    try:
        # strict=False: lsar maskiert Steuerzeichen nicht überall, etwa in Kommentaren.
        entries = json.loads(output, strict=False)["lsarContents"]
    except (ValueError, KeyError):
        raise RarError("Das Inhaltsverzeichnis des RAR-Archivs ist nicht lesbar.") from None
    if any(e.get("XADIsLink") for e in entries):
        raise RarError("Archive mit Verknüpfungen werden nicht unterstützt.")
    if any(e.get("XADIsEncrypted") for e in entries):
        raise RarError("Das Archiv ist mit einem Passwort geschützt.")
    return [e for e in entries if not e.get("XADIsDirectory")]


def list_files(path: Path) -> list[str]:
    if rar_version(path) == 4:
        return [e["XADFileName"] for e in _entries(path)]
    names = _run("bsdtar", "-tf", str(path)).decode(errors="replace").splitlines()
    return [n for n in names if not n.endswith("/")]


def read_file(path: Path, name: str, limit: int) -> bytes:
    """Liest eine einzelne Datei, ohne das ganze Archiv abzulegen."""
    if rar_version(path) == 4:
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
        if rar_version(path) == 4:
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
    """Liefert (Name, Größe, Datei) aus einem RAR5-Archiv in einem Durchgang."""
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(
                ["bsdtar", "-cf", "-", "--format", "pax", f"@{path}"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                env=ENV,
            )
        except FileNotFoundError:
            raise RarError("Für CBR fehlt das Programm „bsdtar“.") from None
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
