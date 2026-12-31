"""Dateiverwaltung für den lokalen Ordner: Ordner anlegen, verschieben, löschen.

Pfade sind immer relativ zum lokalen Ordner und mit / getrennt; "" ist der
Ordner selbst. Beim Verschieben zieht die Datenbank direkt mit um, damit
Fortschritt, Lesezeichen und Reader-Einstellungen sicher erhalten bleiben.
"""

import json
import os
import shutil
import sqlite3
from pathlib import Path, PurePosixPath

from .archive import ARCHIVE_TYPES, book_title, natural_key
from .rar import PART, is_later_name, is_volume, later_volumes
from .scanner import ensure_series, is_local, refresh_series, series_path
from .shelves import LOCAL, arrange


class FileError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def check_name(name: str, label: str = "Der Name") -> str:
    """Prüft einen neuen Datei- oder Ordnernamen."""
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
        raise FileError(400, f"{label} ist nicht erlaubt.")
    return name


def hidden(name: str) -> bool:
    return name.startswith((".", "@", "#recycle")) or name == "__MACOSX"


def resolve(root: Path, path: str) -> Path:
    """Echter Pfad eines vorhandenen Eintrags; verlässt nie den lokalen Ordner."""
    parts = path.split("/") if path else []
    if any(not p or hidden(p) or "\0" in p for p in parts):
        raise FileError(400, "Dieser Pfad ist nicht erlaubt.")
    full = root.joinpath(*parts)
    # Weicht der aufgelöste Pfad ab, steckt ein symbolischer Link darin.
    if full.resolve() != root.resolve().joinpath(*parts):
        raise FileError(400, "Dieser Pfad ist nicht erlaubt.")
    if not full.exists():
        raise FileError(404, f"„{path}“ gibt es nicht mehr.")
    return full


def join(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def local_books(db: sqlite3.Connection, visible: bool = True) -> dict[str, sqlite3.Row]:
    rows = db.execute("SELECT * FROM books WHERE NOT missing" if visible else "SELECT * FROM books")
    return {r["path"].removeprefix(LOCAL): r for r in rows if is_local(r["path"])}


def later_parts(full: Path) -> list[str]:
    """Namen der übrigen Teile, wenn full der erste Teil eines Archivs ist."""
    if full.suffix.lower() not in (".rar", ".cbr") or is_later_name(full.name):
        return []
    names = later_volumes(full.name, os.listdir(full.parent)) if full.is_file() else []
    return names if names and is_volume(full) else []


def with_parts(root: Path, path: str) -> list[str]:
    folder = path.rpartition("/")[0]
    return [path, *(join(folder, name) for name in later_parts(resolve(root, path)))]


def listing(db: sqlite3.Connection, root: Path, folder: str) -> list[dict]:
    directory = resolve(root, folder)
    if not directory.is_dir():
        raise FileError(400, "Das ist kein Ordner.")
    books = local_books(db)
    items = {i.name: i for i in os.scandir(directory) if not i.is_symlink()}
    # Mehrteilige Archive erscheinen als eine Datei.
    split = any(is_later_name(name) for name in items)
    parts = {n: later_parts(directory / n) if split else [] for n in items}
    later = {part for names in parts.values() for part in names}
    entries = []
    for item in items.values():
        if hidden(item.name) or item.name in later:
            continue
        path = join(folder, item.name)
        entry = {"name": item.name, "path": path}
        if book := books.get(path):
            entry |= {"type": "book", "size": book["size"] if book["kind"] == "zip" else None}
            entry |= {k: book[k] for k in ("title", "page_count", "error")}
            entry |= {"book_id": book["id"], "series_id": book["shelf_id"]}
            entry["parts"] = 1 + len(parts[item.name])
        elif item.is_dir():
            count = sum(inside(p, path) for p in books)
            entry |= {"type": "folder", "count": count, "size": None}
        else:
            entry |= {"type": "other", "size": item.stat().st_size}
        entries.append(entry)
    return sorted(entries, key=lambda e: (e["type"] != "folder", natural_key(e["name"])))


def folders(db: sqlite3.Connection, root: Path) -> list[str]:
    """Alle Ordner, in die sich etwas verschieben lässt."""
    books = local_books(db)
    result = []
    for directory, names, _ in os.walk(root):
        rel = Path(directory).relative_to(root).as_posix()
        rel = "" if rel == "." else rel
        names[:] = [
            n
            for n in names
            if not hidden(n) and join(rel, n) not in books and not Path(directory, n).is_symlink()
        ]
        result += [join(rel, n) for n in names]
    return sorted(result, key=lambda p: [natural_key(part) for part in p.split("/")])


def existing(root: Path, paths: list[str]) -> dict[str, int]:
    """Größe aller genannten Dateien, die es schon gibt."""
    found = {}
    for path in paths:
        try:
            full = resolve(root, path)
        except (FileError, OSError, ValueError):
            continue  # gibt es nicht oder lehnt der Upload mit Begründung ab
        if full.is_file():
            found[path] = full.stat().st_size
    return found


def create_folder(root: Path, parent: str, name: str) -> str:
    directory = resolve(root, parent)
    path = join(parent, check_name(name, "Der Ordnername"))
    try:
        (directory / path.rsplit("/", 1)[-1]).mkdir()
    except FileExistsError:
        raise FileError(409, "Diesen Namen gibt es hier schon.") from None
    except NotADirectoryError:
        raise FileError(400, "Das ist kein Ordner.") from None
    return path


def rename(db: sqlite3.Connection, root: Path, path: str, name: str) -> str:
    if not path:
        raise FileError(400, "Dieser Ordner lässt sich nicht umbenennen.")
    source, name = resolve(root, path), check_name(name)
    folder, suffix = path.rpartition("/")[0], source.suffix
    if len(paths := with_parts(root, path)) > 1:
        # Alle Teile behalten ihre Nummer, nur der gemeinsame Namensanfang ändert sich.
        old = PART.fullmatch(source.name)
        base = old[1] if old else source.stem
        typed = PART.fullmatch(name)
        new = check_name(typed[1] if typed else name.removesuffix(suffix))
        targets = [join(folder, new + p.rpartition("/")[2][len(base) :]) for p in paths]
        if new != base:
            relocate(db, root, list(zip(paths, targets, strict=True)))
        return targets[0]
    if source.is_file() and suffix.lower() in ARCHIVE_TYPES:
        # Eine vergessene Endung würde das Buch unsichtbar machen.
        if PurePosixPath(name).suffix.lower() not in ARCHIVE_TYPES:
            name = check_name(name + suffix)
    target = join(folder, name)
    if target != path:
        relocate(db, root, [(path, target)])
    return target


def move(db: sqlite3.Connection, root: Path, paths: list[str], folder: str) -> None:
    if not resolve(root, folder).is_dir() or folder in local_books(db):
        raise FileError(400, "Das Ziel ist kein Ordner.")
    moves = []
    for path in dict.fromkeys(paths):
        if not path:
            raise FileError(400, "Dieser Ordner lässt sich nicht verschieben.")
        if inside(folder, path):
            raise FileError(400, "Ein Ordner lässt sich nicht in sich selbst verschieben.")
        for part in with_parts(root, path):
            target = join(folder, part.rpartition("/")[2])
            if target != part:
                moves.append((part, target))
    relocate(db, root, moves)


def relocate(db: sqlite3.Connection, root: Path, moves: list[tuple[str, str]]) -> None:
    # Erst alles prüfen, damit nicht nur die Hälfte verschoben wird.
    targets = [target for _, target in moves]
    for target in targets:
        if (root / target).exists() or targets.count(target) > 1:
            name = target.rpartition("/")[2]
            raise FileError(409, f"„{name}“ gibt es am Ziel schon.")
    for source, target in moves:
        # Scheitert danach die Datenbank, findet der nächste Scan die Bücher
        # über Größe und Änderungszeit wieder.
        os.rename(root / source, root / target)
        touched = move_records(db, LOCAL + source, LOCAL + target)
        for series_id in touched:
            refresh_series(db, series_id)
    arrange(db)


def move_records(db: sqlite3.Connection, source: str, target: str) -> set[int]:
    """Zieht Bücher und Serien von einem Pfad auf einen anderen um."""
    touched = set()

    def moved(path: str) -> str:
        return target + path.removeprefix(source)

    with db:
        # Am Ziel liegt keine Datei. Einträge dort gehören zu gelöschten Büchern.
        for row in db.execute("SELECT id, path FROM books").fetchall():
            if inside(row["path"], target):
                db.execute("DELETE FROM books WHERE id = ?", (row["id"],))
        for row in db.execute("SELECT id, path FROM series").fetchall():
            if inside(row["path"], source):
                new = moved(row["path"])
                other = db.execute("SELECT id FROM series WHERE path = ?", (new,)).fetchone()
                # Eine Serie mit Büchern gibt es am Ziel nur, wenn ein einzelnes
                # Buch in einen vorhandenen Ordner wandert; darum kümmert sich
                # ensure_series weiter unten.
                if other and not has_books(db, other["id"]):
                    db.execute("DELETE FROM series WHERE id = ?", (other["id"],))
                    other = None
                if not other:
                    db.execute("UPDATE series SET path = ? WHERE id = ?", (new, row["id"]))
        for row in db.execute("SELECT * FROM books").fetchall():
            if not inside(row["path"], source):
                continue
            path = moved(row["path"])
            series = db.execute(
                "SELECT id, path FROM series WHERE id = ?", (row["series_id"],)
            ).fetchone()
            wanted = series_path(path)
            # Ein Einzelband bringt seine Serie mit, wenn es am Ziel noch keine gibt.
            own = series["path"] == path and count_books(db, series["id"]) == 1
            series_id = (
                series["id"]
                if series["path"] == wanted
                else ensure_series(db, wanted, series["id"] if own else None)
            )
            title = book_title(path, row["kind"], json.loads(row["info"]))
            db.execute(
                "UPDATE books SET path = ?, series_id = ?, title = ? WHERE id = ?",
                (path, series_id, title, row["id"]),
            )
            touched |= {row["series_id"], series_id}
    return touched


def count_books(db: sqlite3.Connection, series_id: int) -> int:
    return db.execute("SELECT count(*) FROM books WHERE series_id = ?", (series_id,)).fetchone()[0]


def has_books(db: sqlite3.Connection, series_id: int) -> bool:
    return count_books(db, series_id) > 0


def delete(root: Path, paths: list[str]) -> None:
    if not all(paths):
        raise FileError(400, "Dieser Ordner lässt sich nicht löschen.")
    for full in [resolve(root, p) for path in dict.fromkeys(paths) for p in with_parts(root, path)]:
        if full.is_dir():
            shutil.rmtree(full)
        else:
            full.unlink(missing_ok=True)
