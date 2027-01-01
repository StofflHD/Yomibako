"""Angaben zu einzelnen Büchern: ComicInfo.xml lesen, in Yomibako ändern, in Dateien schreiben.

Was in der Datei steht, bleibt in books.file_info. Eigene Änderungen liegen in
books.edits und gehen vor; books.info ist das Ergebnis, mit dem alles andere arbeitet.
Geschrieben wird nur in CBZ aus dem lokalen Ordner, nie auf das NAS.
"""

import json
import os
import re
import sqlite3
import zipfile
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from defusedxml.ElementTree import fromstring

from . import rar
from .archive import FIELDS, NUMBERS, book_title, dumps, info_name, is_year, natural_key

LABELS = {
    "count": "Anzahl",
    "volume": "Band",
    "year": "Jahr",
    "month": "Monat",
    "day": "Tag",
}


class TagError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def check(values: dict[str, str]) -> dict[str, str]:
    """Räumt Eingaben auf; unbekannte Felder und unsinnige Zahlen fallen auf."""
    result = {}
    for key, value in values.items():
        if key not in FIELDS:
            raise TagError("Dieses Feld gibt es nicht.")
        # Steuerzeichen sind in XML nicht erlaubt.
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", value)
        value = value.replace("\r\n", "\n").strip()[:5000]
        if key not in ("summary", "notes"):
            value = " ".join(value.split())
        if value and key in NUMBERS:
            low, high = NUMBERS[key]
            if not re.fullmatch(r"[0-9]{1,5}", value) or not low <= int(value) <= high:
                raise TagError(f"{LABELS[key]}: Bitte eine passende Zahl eingeben.")
            value = str(int(value))
        result[key] = value
    return result


def effective(file_info: dict, edits: dict) -> dict:
    """Ein leerer eigener Wert blendet die Angabe aus der Datei aus."""
    return {key: value for key, value in (file_info | edits).items() if value != ""}


def with_twins(db: sqlite3.Connection, ids: list[int]) -> list[sqlite3.Row]:
    """Die Bücher und ihre ausgeblendeten Kopien vom NAS."""
    marks = ",".join("?" * len(ids))
    return db.execute(
        f"SELECT * FROM books WHERE NOT missing AND (id IN ({marks}) OR hidden_by IN ({marks}))",
        [*ids, *ids],
    ).fetchall()


def save(db: sqlite3.Connection, ids: list[int], values: dict[str, str] | None) -> set[int]:
    """Merkt sich eigene Angaben; None stellt alles aus der Datei wieder her.

    Liefert die Serien, deren Titel und Reihenfolge danach neu zu berechnen sind.
    """
    checked = check(values) if values is not None else None
    touched = set()
    with db:
        for book in with_twins(db, ids):
            original = json.loads(book["file_info"])
            edits = {}
            if checked is not None:
                edits = json.loads(book["edits"]) | checked
                edits = {k: v for k, v in edits.items() if v != original.get(k, "")}
            store(db, book, original, edits)
            touched.add(book["series_id"])
    return touched


def store(db: sqlite3.Connection, book: sqlite3.Row, file_info: dict, edits: dict) -> None:
    info = effective(file_info, edits)
    db.execute(
        "UPDATE books SET file_info = ?, edits = ?, info = ?, title = ? WHERE id = ?",
        (
            dumps(file_info),
            dumps(edits),
            dumps(info),
            book_title(book["path"], book["kind"], info),
            book["id"],
        ),
    )


# --- Dateien -----------------------------------------------------------------


def writable(path: Path) -> bool:
    """CBZ und ZIP; RAR, 7-Zip und PDF lassen sich nicht ergänzen."""
    try:
        return path.is_file() and rar.archive_kind(path) is None and zipfile.is_zipfile(path)
    except (OSError, rar.RarError):
        return False


def to_xml(info: dict, old: bytes | None) -> bytes:
    """Ergänzt eine vorhandene ComicInfo.xml, damit Unbekanntes darin erhalten bleibt."""
    root = None
    if old:
        try:
            root = fromstring(old)
        except Exception:
            root = None  # kaputt; dann lieber neu
    if root is None:
        root = ElementTree.Element("ComicInfo")
    space = root.tag.rpartition("}")[0]
    prefix = space + "}" if space else ""
    for key, tag in FIELDS.items():
        found = root.findall(prefix + tag)
        for extra in found[1:] if key in info else found:
            root.remove(extra)
        if key in info:
            element = found[0] if found else ElementTree.SubElement(root, prefix + tag)
            element.text = info[key]
    if space:
        ElementTree.register_namespace("", space[1:])
    ElementTree.indent(root)
    return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)


def write(path: Path, info: dict) -> None:
    """Schreibt ComicInfo.xml in ein CBZ. Die Seiten darin bleiben Byte für Byte gleich.

    Erst entsteht eine Kopie daneben; sie ersetzt das Original nur, wenn darin
    jede Datei mit derselben Prüfsumme steht.
    """
    partial = path.with_name(f".{path.name[:60]}.teil")
    try:
        with zipfile.ZipFile(path) as source:
            entries = source.infolist()
            name = info_name(source.namelist())
            if len({e.filename for e in entries}) != len(entries):
                raise TagError("Im Archiv kommt ein Dateiname doppelt vor.", 422)
            if any(e.flag_bits & 1 for e in entries):
                raise TagError("Archive mit Passwort gehen nicht.", 422)
            expected = {e.filename: (e.CRC, e.file_size) for e in entries if e.filename != name}
            xml = to_xml(info, source.read(name) if name else None)
            with zipfile.ZipFile(partial, "w") as target:
                target.comment = source.comment
                for entry in entries:
                    if entry.filename != name:
                        copy_entry(source, target, entry)
                target.writestr(name or "ComicInfo.xml", xml, zipfile.ZIP_DEFLATED)
            with zipfile.ZipFile(partial) as written:
                found = {e.filename: (e.CRC, e.file_size) for e in written.infolist()}
                found.pop(name or "ComicInfo.xml")
                if found != expected or written.testzip():
                    raise TagError("Die Prüfung der neuen Datei ist fehlgeschlagen.", 500)
        with open(partial, "rb") as file:
            os.fsync(file.fileno())
        os.chmod(partial, path.stat().st_mode & 0o777)
        os.replace(partial, path)
    except (zipfile.BadZipFile, NotImplementedError, EOFError) as exc:
        raise TagError("Die Datei ist beschädigt oder kein CBZ.", 422) from exc
    except OSError as exc:
        raise TagError(f"Die Datei lässt sich nicht schreiben: {exc.strerror or exc}", 507) from exc
    finally:
        partial.unlink(missing_ok=True)


def copy_entry(source: zipfile.ZipFile, target: zipfile.ZipFile, entry: zipfile.ZipInfo) -> None:
    fresh = zipfile.ZipInfo(entry.filename, entry.date_time)
    fresh.external_attr = entry.external_attr
    known = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    fresh.compress_type = (
        entry.compress_type if entry.compress_type in known else zipfile.ZIP_STORED
    )
    fresh.file_size = entry.file_size
    if entry.is_dir():
        target.writestr(fresh, b"")
        return
    with source.open(entry) as data, target.open(fresh, "w") as out:
        while chunk := data.read(1024 * 1024):
            out.write(chunk)


def file_name(info: dict, suffix: str) -> str | None:
    """„Batman (2016) 012.cbz“ oder „Blume Band 03.cbz“; None, wenn Angaben fehlen."""
    if "series" not in info:
        return None
    parts = [info["series"]]
    volume, number = info.get("volume"), info.get("number")
    if volume and is_year(volume):
        parts.append(f"({volume})")
    elif volume:
        parts.append(f"Band {volume.zfill(2)}")
    if number:
        if volume and not is_year(volume):
            parts.append("Kapitel")
        # Nur der ganze Teil bekommt Nullen: „7.5“ wird zu „007.5“
        parts.append(re.sub(r"^\d+", lambda m: m[0].zfill(3), number))
    elif not volume and "title" in info:
        parts.append(f"- {info['title']}")
    name = re.sub(r'[\\/:*?"<>|]+', " - ", " ".join(parts))
    name = " ".join("".join(c for c in name if c.isprintable()).split()).strip(" .-@#")
    while len(name.encode()) > 200:
        name = name[:-1]
    return name.rstrip() + suffix.lower() if name else None


def overview(books: list[sqlite3.Row], real) -> list[dict]:
    """Alles, was der Editor über Bücher wissen muss."""
    result = []
    for book in sorted(books, key=lambda b: (b["position"], natural_key(b["path"]))):
        info, path = json.loads(book["info"]), PurePosixPath(book["path"])
        local = real(book) is not None
        can_write = local and book["kind"] == "zip" and writable(real(book))
        name = file_name(info, path.suffix) if local and book["kind"] == "zip" else None
        result.append(
            {
                "id": book["id"],
                "title": book["title"],
                "file": path.name,
                "info": {k: v for k, v in info.items() if k in FIELDS},
                "edited": book["edits"] != "{}",
                "local": local,
                "writable": can_write,
                "new_name": name if name and name != path.name else None,
            }
        )
    return result
