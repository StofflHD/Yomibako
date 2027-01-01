"""Papierkorb für gelöschte lokale Dateien.

Jeder Eintrag ist ein Ordner unter .papierkorb im lokalen Ordner, also auf
derselben Platte: Löschen und Wiederherstellen verschieben nur. Der Scanner
überspringt ihn. Die Bücher bleiben in der Datenbank als fehlend stehen und
finden beim Wiederherstellen über ihren Pfad zu Lesestand und Lesezeichen zurück.
"""

import json
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

from .access import inside
from .files import FileError, join, local_books, with_parts

FOLDER = ".papierkorb"
INFO, CONTENT = "info.json", "inhalt"
DAYS = 30
ID = re.compile(r"\d{1,20}")


def size_of(path: Path) -> int:
    if not path.is_dir():
        return path.lstat().st_size
    return sum(Path(d, n).lstat().st_size for d, _, names in os.walk(path) for n in names)


def write_info(entry: Path, info: dict) -> None:
    partial = entry / f"{INFO}.neu"
    partial.write_text(json.dumps(info, ensure_ascii=False))
    os.replace(partial, entry / INFO)


def read(entry: Path) -> dict | None:
    """Angaben zu einem Eintrag; None, wenn nichts mehr darin liegt."""
    try:
        names = sorted(os.listdir(entry / CONTENT))
    except OSError:
        return None
    if not names:
        return None
    try:
        info = json.loads((entry / INFO).read_text())
        path, deleted_at, count = str(info["path"]), float(info["deleted_at"]), info["count"]
    except (OSError, ValueError, KeyError, TypeError):
        # Lieber ohne Angaben zeigen als verschweigen, dass hier etwas liegt.
        path, deleted_at, count = names[0], entry.stat().st_mtime, 0
    return {"id": entry.name, "path": path, "deleted_at": deleted_at, "count": count}


def entries(root: Path) -> list[dict]:
    """Zuletzt Gelöschtes zuerst."""
    try:
        found = [e for e in (root / FOLDER).iterdir() if ID.fullmatch(e.name)]
    except OSError:
        return []
    infos = filter(None, map(read, found))
    return sorted(infos, key=lambda e: (e["deleted_at"], int(e["id"])), reverse=True)


def listing(root: Path) -> list[dict]:
    result = []
    for info in entries(root):
        content = root / FOLDER / info["id"] / CONTENT
        name = info["path"].rpartition("/")[2]
        result.append(
            {
                **info,
                "name": name,
                "folder": (content / name).is_dir(),
                "size": size_of(content),
                "expires_at": info["deleted_at"] + DAYS * 86400,
            }
        )
    return result


def put(db: sqlite3.Connection, root: Path, paths: list[str]) -> None:
    if not all(paths):
        raise FileError(400, "Dieser Ordner lässt sich nicht löschen.")
    # Erst alles prüfen. Was in einem ebenfalls gewählten Ordner liegt, geht mit ihm.
    chosen = [p for p in dict.fromkeys(paths) if not any(p != q and inside(p, q) for q in paths)]
    groups = {path: with_parts(root, path) for path in chosen}
    books = local_books(db)
    for path, parts in groups.items():
        number = time.time_ns()
        while (entry := root / FOLDER / str(number)).exists():
            number += 1
        (entry / CONTENT).mkdir(parents=True)
        count = sum(inside(book, path) for book in books)
        write_info(entry, {"path": path, "deleted_at": time.time(), "count": count})
        for part in parts:
            os.rename(root / part, entry / CONTENT / part.rpartition("/")[2])


def find(root: Path, number: str) -> tuple[Path, dict]:
    entry = root / FOLDER / number
    info = read(entry) if ID.fullmatch(number) else None
    if not info:
        raise FileError(404, "Das liegt nicht mehr im Papierkorb.")
    return entry, info


def restore(db: sqlite3.Connection, root: Path, numbers: list[str]) -> None:
    found = [find(root, number) for number in dict.fromkeys(numbers)]
    # Äußere Ordner zuerst, damit ihr einst einzeln gelöschter Inhalt hineinpasst.
    for entry, info in sorted(found, key=lambda f: f[1]["path"].count("/")):
        folder = info["path"].rpartition("/")[0]
        target = root / folder
        if target.resolve() != root.resolve() / folder:
            raise FileError(400, "Dieser Ordner ist nicht erlaubt.")
        books, moves = local_books(db), []
        for source in sorted((entry / CONTENT).iterdir()):
            moves += fit(root, books, source, join(folder, source.name))
        try:
            target.mkdir(parents=True, exist_ok=True)
        except (FileExistsError, NotADirectoryError):
            raise FileError(409, "Eine Datei heißt schon wie dieser Ordner.") from None
        for source, path in moves:
            os.rename(source, root / path)
        shutil.rmtree(entry)


def fit(root: Path, books: dict, source: Path, path: str) -> list[tuple[Path, str]]:
    """Was wohin muss. Gibt es einen Ordner inzwischen wieder, kommt der Inhalt dazu."""
    target = root / path
    if not os.path.lexists(target):
        return [(source, path)]
    both = source.is_dir() and target.is_dir() and not target.is_symlink()
    if not both or path in books:
        name = path.rpartition("/")[2]
        raise FileError(409, f"„{name}“ gibt es am Ziel schon.")
    return [m for s in sorted(source.iterdir()) for m in fit(root, books, s, f"{path}/{s.name}")]


def remove(root: Path, numbers: list[str]) -> None:
    for entry in [find(root, number)[0] for number in dict.fromkeys(numbers)]:
        shutil.rmtree(entry)


def expire(root: Path) -> None:
    """Löscht, was lange genug lag, und leere Reste."""
    keep = {e["id"] for e in entries(root) if time.time() - e["deleted_at"] < DAYS * 86400}
    try:
        found = list((root / FOLDER).iterdir())
    except OSError:
        return
    for entry in found:
        if ID.fullmatch(entry.name) and entry.name not in keep:
            shutil.rmtree(entry, ignore_errors=True)


def follow(root: Path, source: str, target: str) -> None:
    """Wurde der Ordner umbenannt, aus dem etwas stammt, gehört es in den neuen."""
    for info in entries(root):
        if info["path"] != source and inside(info["path"], source):
            path = target + info["path"].removeprefix(source)
            number = info.pop("id")
            write_info(root / FOLDER / number, {**info, "path": path})
