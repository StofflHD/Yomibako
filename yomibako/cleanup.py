"""Bereinigen: Einträge von Büchern entfernen, die es nicht mehr gibt.

Dateien fasst das nicht an. Zwei Fälle:
- „gone“: Ein Scan hat die Datei nicht mehr gefunden.
- „offline“: Der ganze Medienordner fehlt. Ob es die Bücher noch gibt, weiß Yomibako dann nicht.
"""

import sqlite3

from . import files, trash
from .config import Config
from .scanner import LOCAL, natural_key, real_path


def unavailable(db: sqlite3.Connection, config: Config, online: bool) -> list[dict]:
    """Nach Serien zusammengefasst; was im Papierkorb liegt, gehört nicht dazu."""
    bin_paths = [LOCAL + entry["path"] for entry in trash.entries(config.upload_dir)]
    groups: dict[tuple, dict] = {}
    rows = db.execute(
        "SELECT b.id, b.path, b.missing, b.shelf_id, s.title,"
        " EXISTS (SELECT 1 FROM progress WHERE book_id = b.id)"
        " OR EXISTS (SELECT 1 FROM bookmarks WHERE book_id = b.id) AS used"
        " FROM books b JOIN series s ON s.id = b.shelf_id"
        " WHERE b.missing OR (? AND substr(b.path, 1, ?) != ?)",
        (not online, len(LOCAL), LOCAL),
    )
    for row in sorted(rows, key=lambda r: natural_key(r["path"])):
        if any(files.inside(row["path"], path) for path in bin_paths):
            continue
        state = "gone" if row["missing"] else "offline"
        group = groups.setdefault(
            (state, row["shelf_id"]),
            {"id": row["shelf_id"], "state": state, "title": row["title"], "books": []},
        )
        path = str(real_path(config, row["path"]))
        group["books"].append({"id": row["id"], "path": path, "used": bool(row["used"])})
    return sorted(groups.values(), key=lambda g: natural_key(g["title"] or g["books"][0]["path"]))
