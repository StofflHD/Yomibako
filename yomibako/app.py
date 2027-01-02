"""HTTP-Schnittstelle und Auslieferung der Weboberfläche."""

import json
import logging
import mimetypes
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, NamedTuple

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from . import (
    __version__,
    access,
    anilist,
    auth,
    backup,
    cleanup,
    comics,
    direction,
    edits,
    files,
    gaps,
    lists,
    nas,
    options,
    rar,
    tags,
    trash,
)
from . import db as database
from .access import allowed
from .anilist import AniList, AniListError
from .archive import IMAGE_TYPES, Book, BookError, RarCache, dumps, make_cover, shrink
from .backup import BackupError, BackupWorker
from .comics import ComicError, Source
from .comicvine import ComicVine
from .config import Config
from .duplicates import Finder
from .files import FileError
from .gcd import Gcd
from .probe import OPEN_WAIT
from .scanner import ScanWorker, inspect, is_local, real_path, refresh_series
from .shelves import LOCAL, VISIBLE, arrange, fresh, purge
from .tags import TagError
from .translator import FILES, TranslatorError, model_file
from .uploads import Upload, free_space, remove_leftovers

COOKIE = "yomibako_session"
# Browser ohne Anmeldung. Getrennt, damit ihr Lesestand ein An- und Abmelden übersteht.
GUEST_COOKIE = "yomibako_browser"
mimetypes.add_type("application/manifest+json", ".webmanifest")  # fehlt Python
mimetypes.add_type("font/woff2", ".woff2")  # kennt nicht jedes Python
STATIC_DIR = Path(__file__).parent / "static"
MAX_COVER = 20 * 1024 * 1024
IMMUTABLE = "private, max-age=31536000, immutable"
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data:;"
    " style-src 'self' 'unsafe-inline';"
    " object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)

log = logging.getLogger("yomibako")
api = APIRouter(prefix="/api")


# --- Abhängigkeiten ---------------------------------------------------------


def get_db(request: Request):
    db = database.connect(request.app.state.config.db_path)
    try:
        yield db
    finally:
        db.close()


Db = Annotated[sqlite3.Connection, Depends(get_db)]


# Wer die Seite zum ersten Mal öffnet. Lesen geht damit schon; ein Profil
# entsteht erst, wenn es etwas zu merken gibt.
ANONYMOUS = {"id": 0, "username": "", "role": "guest", "session_id": None}


def get_visitor(request: Request, db: Db) -> dict:
    """Angemeldeter Benutzer, sonst das Profil dieses Browsers, sonst ANONYMOUS."""
    for cookie, age in ((COOKIE, max_age(request)), (GUEST_COOKIE, auth.GUEST_AGE)):
        token = request.cookies.get(cookie)
        if token and (user := auth.find_session(db, token, age)):
            return dict(user)
    return ANONYMOUS


Visitor = Annotated[dict, Depends(get_visitor)]


def get_viewer(user: Visitor, db: Db) -> dict:
    """Wer lesen darf: alle, oder nur Konten, wenn der Admin das so eingestellt hat."""
    if user["role"] == "guest" and access.login_required(db):
        raise HTTPException(401, "Zum Lesen bitte anmelden.", {"X-Yomibako-Login": "1"})
    return user


Viewer = Annotated[dict, Depends(get_viewer)]


def get_profile(user: Viewer) -> dict:
    if not user["id"]:
        raise HTTPException(401, "Ohne Cookies kann sich Yomibako deinen Lesestand nicht merken.")
    return user


Profile = Annotated[dict, Depends(get_profile)]


def get_account(user: Viewer) -> dict:
    if user["role"] == "guest":
        raise HTTPException(401, "Bitte anmelden.")
    return user


Account = Annotated[dict, Depends(get_account)]


def get_admin(user: Account) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Nur für Administratoren.")
    return user


Admin = Annotated[dict, Depends(get_admin)]


def nas_online(request: Request) -> bool:
    return request.app.state.scanner.probe.online()


Online = Annotated[bool, Depends(nas_online)]


def max_age(request: Request) -> int:
    return request.app.state.config.session_days * 86400


def set_cookie(request: Request, response: Response, token: str, guest: bool = False) -> None:
    response.set_cookie(
        GUEST_COOKIE if guest else COOKIE,
        token,
        max_age=auth.GUEST_AGE if guest else max_age(request),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )


# --- Anmeldung und Konto ----------------------------------------------------


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=auth.MAX_PASSWORD)


@api.post("/login")
def login(body: Login, request: Request, response: Response, db: Db):
    limiter = request.app.state.limiter
    key = f"{request.client.host if request.client else ''}|{body.username.strip().casefold()}"
    if limiter.blocked(key):
        raise HTTPException(429, "Zu viele Fehlversuche. Bitte in ein paar Minuten erneut.")
    row = db.execute(
        "SELECT * FROM users WHERE username = ? AND NOT guest", (body.username.strip(),)
    ).fetchone()
    valid = auth.verify_password(body.password, row["password_hash"] if row else auth.DUMMY_HASH)
    if not row or not valid:
        limiter.fail(key)
        raise HTTPException(401, "Benutzername oder Passwort ist falsch.")
    limiter.reset(key)
    agent = request.headers.get("user-agent", "")
    set_cookie(request, response, auth.create_session(db, row["id"], agent, max_age(request)))
    return {"id": row["id"], "username": row["username"], "role": row["role"]}


@api.post("/logout", status_code=204)
def logout(user: Account, response: Response, db: Db):
    with db:
        db.execute("DELETE FROM sessions WHERE id = ?", (user["session_id"],))
    response.delete_cookie(COOKIE)


@api.get("/me")
def me(user: Visitor, request: Request, response: Response, db: Db):
    guest = user["role"] == "guest"
    closed = access.login_required(db)
    if user["id"]:
        # Cookie beim Öffnen der App verlängern, passend zur Sitzung in der Datenbank.
        token = request.cookies[GUEST_COOKIE if guest else COOKIE]
        set_cookie(request, response, token, guest)
    return {
        "id": user["id"],
        "username": "" if guest else user["username"],
        "role": user["role"],
        "login_required": closed,
        # Für die Fußzeile; vor einer nötigen Anmeldung nicht verraten.
        "version": None if guest and closed else __version__,
        "browser": access.reading_state(db, browser_profile(request, db)),
    }


def browser_profile(request: Request, db: sqlite3.Connection) -> int:
    """Profil dieses Browsers, auch wenn gerade ein Konto angemeldet ist; sonst 0."""
    token = request.cookies.get(GUEST_COOKIE)
    row = auth.find_session(db, token, auth.GUEST_AGE) if token else None
    return row["id"] if row and row["role"] == "guest" else 0


@api.post("/me/take-over", status_code=204)
def take_over(user: Account, request: Request, response: Response, db: Db):
    """Übernimmt den Lesestand, den dieser Browser ohne Anmeldung gesammelt hat."""
    if guest := browser_profile(request, db):
        access.take_over(db, guest, user["id"])
    response.delete_cookie(GUEST_COOKIE)


@api.post("/profile", status_code=204)
def create_profile(user: Viewer, request: Request, response: Response, db: Db):
    """Merkt sich diesen Browser, damit er Fortschritt und Lesezeichen behalten kann."""
    if not user["id"]:
        token = auth.create_guest(db, request.headers.get("user-agent", ""))
        set_cookie(request, response, token, guest=True)


class PasswordChange(BaseModel):
    current: str = Field(max_length=auth.MAX_PASSWORD)
    new: str


@api.put("/me/password", status_code=204)
def change_password(body: PasswordChange, request: Request, user: Account, db: Db):
    limiter, key = request.app.state.limiter, f"password|{user['id']}"
    if limiter.blocked(key):
        raise HTTPException(429, "Zu viele Fehlversuche. Bitte in ein paar Minuten erneut.")
    stored = db.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
    if not auth.verify_password(body.current, stored[0]):
        limiter.fail(key)
        raise HTTPException(400, "Das aktuelle Passwort ist falsch.")
    auth.set_password(db, user["id"], body.new, keep_session=user["session_id"])


@api.get("/me/sessions")
def list_sessions(request: Request, user: Account, db: Db):
    rows = db.execute(
        "SELECT id, user_agent, created_at, last_seen FROM sessions"
        " WHERE user_id = ? AND last_seen >= ? ORDER BY last_seen DESC",
        (user["id"], time.time() - max_age(request)),
    )
    return [{**dict(r), "current": r["id"] == user["session_id"]} for r in rows]


@api.delete("/me/sessions/{session_id}", status_code=204)
def end_session(session_id: int, user: Account, db: Db):
    with db:
        db.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user["id"]))


# --- Bibliothek -------------------------------------------------------------

# Kennung des Covers, wenn es nicht aus dem Buch kommt; Teil der Bild-URL
ART = """
    CASE WHEN e.cover IS NOT NULL THEN 'eigen-' || e.cover_version
         WHEN m.cover_url != '' AND NOT EXISTS
             (SELECT 1 FROM settings WHERE key = 'covers' AND value = 'book')
         THEN m.anilist_id END AS art
"""
BOOK_COLUMNS = f"""
    b.id, b.shelf_id AS series_id, b.path, b.title, b.position, b.page_count, b.error, b.added_at,
    b.size, b.mtime,
    (json_extract(b.info, '$.summary') IS NOT NULL OR json_extract(b.info, '$.writer') IS NOT NULL
     OR json_extract(b.info, '$.year') IS NOT NULL) AS described,
    s.title AS series_title, p.page, coalesce(p.completed, 0) AS completed,
    p.updated_at AS read_at, {fresh()} AS fresh
"""
BOOK_TABLES = """
    books b JOIN series s ON s.id = b.shelf_id
    LEFT JOIN progress p ON p.book_id = b.id AND p.user_id = :user
"""


def version(row: sqlite3.Row) -> str:
    """Ändert sich mit der Datei; macht Bild-URLs dauerhaft zwischenspeicherbar."""
    return f"{row['mtime']:x}-{row['size']:x}"


def book_json(row: sqlite3.Row, online: bool) -> dict:
    data = dict(row)
    data["version"] = version(row)
    data["completed"] = bool(row["completed"])
    data["fresh"] = bool(row["fresh"])
    data["described"] = bool(row["described"])
    data["available"] = online or is_local(row["path"])
    del data["size"], data["mtime"], data["path"]
    return data


def query_books(
    db: sqlite3.Connection, user: dict, online: bool, rest: str, **params
) -> list[dict]:
    rows = db.execute(
        f"SELECT {BOOK_COLUMNS} FROM {BOOK_TABLES} WHERE NOT b.missing AND {allowed(user)}"
        f" AND {rest}",
        {"user": user["id"], **params},
    )
    return [book_json(r, online) for r in rows]


def get_book(db: sqlite3.Connection, user: dict, book_id: int) -> sqlite3.Row:
    row = db.execute(
        f"SELECT * FROM books b WHERE id = ? AND NOT missing AND {allowed(user)}", (book_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Dieses Buch gibt es nicht (mehr).")
    return row


def series_query(user: dict) -> str:
    return f"""
    SELECT s.id, s.title, coalesce(e.writer, nullif(m.writer, ''), s.writer) AS writer,
           {ART},
           EXISTS (SELECT 1 FROM favorites v WHERE v.series_id = s.id AND v.user_id = :user)
             AS favorite,
           s.id IN (SELECT series_id FROM hidden_series WHERE user_id = :user) AS concealed,
           max(b.added_at) AS added_at, count(*) AS book_count,
           max(substr(b.path, 1, :length) = :local) AS has_local,
           sum(coalesce(p.completed, 0)) AS read_count, sum({fresh()}) AS fresh,
           max(p.updated_at) AS read_at,
           c.id AS cover_id, c.mtime, c.size
    FROM series s LEFT JOIN metadata m ON m.series_id = s.id
    LEFT JOIN edits e ON e.series_id = s.id
    JOIN books b ON b.shelf_id = s.id AND {VISIBLE} AND {allowed(user)}
    LEFT JOIN progress p ON p.book_id = b.id AND p.user_id = :user
    JOIN books c ON c.id = (
        SELECT f.id FROM books f WHERE f.shelf_id = s.id AND NOT f.missing
        AND f.hidden_by IS NULL AND {allowed(user, "f")}
        ORDER BY f.error IS NOT NULL, f.position LIMIT 1)
    WHERE s.id IN (
        SELECT o.shelf_id FROM books o JOIN series x ON x.id = o.series_id
        WHERE NOT o.missing AND {allowed(user, "o")} AND x.search LIKE :search ESCAPE '\\')
        OR m.search LIKE :search ESCAPE '\\'
    GROUP BY s.id
"""


@api.get("/series")
def list_series(
    user: Viewer,
    db: Db,
    online: Online,
    q: str = "",
    status: Literal["all", "unread", "reading", "read", "favorites", "hidden"] = "all",
    sort: Literal["title", "new", "recent"] = "title",
):
    escaped = q.strip().casefold()
    for char in "\\%_":
        escaped = escaped.replace(char, "\\" + char)
    having = {
        "all": "1",
        "unread": "read_at IS NULL",
        "reading": "read_at IS NOT NULL AND read_count < book_count",
        "read": "read_count = book_count",
        "favorites": "favorite",
        "hidden": "concealed",
    }[status]
    if status != "hidden":
        having = f"NOT concealed AND ({having})"
    order = {
        "title": "s.sort_key",
        "new": "added_at DESC",
        "recent": "read_at IS NULL, read_at DESC, s.sort_key",
    }[sort]
    rows = db.execute(
        f"{series_query(user)} HAVING {having} ORDER BY {order}",
        {
            "user": user["id"],
            "search": f"%{escaped}%",
            "local": LOCAL,
            "length": len(LOCAL),
        },
    )
    comics = direction.comics(db)
    result = []
    for row in rows:
        item = {
            **dict(row),
            "version": version(row),
            "available": online or bool(row["has_local"]),
            "comic": row["id"] in comics,
        }
        del item["mtime"], item["size"], item["has_local"], item["concealed"]
        result.append(item)
    return result


NEWEST = 7


def newest(user: dict, db: sqlite3.Connection, online: bool) -> dict[str, list[dict]]:
    found = {"new_mangas": [], "new_comics": []}
    for series in list_series(user, db, online, sort="new"):
        found["new_comics" if series["comic"] else "new_mangas"].append(series)
    return {key: entries[:NEWEST] for key, entries in found.items()}


@api.get("/home")
def home(user: Viewer, db: Db, online: Online):
    reading = query_books(
        db,
        user,
        online,
        "b.hidden_by IS NULL AND NOT p.hidden AND p.completed = 0 AND b.error IS NULL"
        " AND b.shelf_id NOT IN (SELECT series_id FROM hidden_series WHERE user_id = :user)"
        " ORDER BY p.updated_at DESC LIMIT 20",
    )
    # Nächstes ungelesenes Buch jeder Serie, in der zuletzt ein Buch beendet
    # wurde und gerade keins angefangen ist.
    up_next = query_books(
        db,
        user,
        online,
        f"""b.id IN (
            SELECT (SELECT n.id FROM books n
                    LEFT JOIN progress np ON np.book_id = n.id AND np.user_id = :user
                    WHERE n.shelf_id = done.shelf_id AND NOT n.missing AND n.error IS NULL
                      AND n.hidden_by IS NULL AND {allowed(user, "n")}
                      AND n.position > done.position AND np.book_id IS NULL
                    ORDER BY n.position LIMIT 1)
            FROM (SELECT d.shelf_id, max(d.position) AS position FROM books d
                  JOIN progress dp ON dp.book_id = d.id AND dp.user_id = :user
                  WHERE dp.completed AND NOT d.missing AND d.shelf_id NOT IN (
                      SELECT series_id FROM hidden_series WHERE user_id = :user)
                  GROUP BY d.shelf_id) done
            WHERE NOT EXISTS (
                SELECT 1 FROM books o JOIN progress op ON op.book_id = o.id AND op.user_id = :user
                WHERE o.shelf_id = done.shelf_id AND NOT o.missing AND NOT op.completed)
        ) ORDER BY (SELECT max(lp.updated_at) FROM progress lp JOIN books l ON l.id = lp.book_id
                    WHERE lp.user_id = :user AND l.shelf_id = b.shelf_id) DESC LIMIT 20""",
    )
    return {
        "reading": reading,
        "up_next": up_next,
        **newest(user, db, online),
        # Nicht dasselbe wie „keine neuen Serien“: Es können alle ausgeblendet sein.
        "empty": not db.execute(
            f"SELECT 1 FROM books b WHERE {VISIBLE} AND {allowed(user)} LIMIT 1"
        ).fetchone(),
    }


@api.get("/series/{series_id}")
def series_detail(series_id: int, user: Viewer, db: Db, online: Online):
    row = db.execute(
        f"""
        SELECT s.id, s.title, coalesce(e.writer, nullif(m.writer, ''), s.writer) AS writer,
               coalesce(nullif(m.summary, ''), s.summary) AS original,
               m.summary_de AS machine_de, e.summary AS own_summary, e.summary_de AS own_summary_de,
               m.anilist_id, m.comicvine_id, m.gcd_id, m.info,
               e.cover IS NOT NULL AS own_cover, e.direction,
               {ART},
               s.id IN (SELECT series_id FROM favorites WHERE user_id = :user) AS favorite,
               s.id IN (SELECT series_id FROM hidden_series WHERE user_id = :user) AS hidden
        FROM series s LEFT JOIN metadata m ON m.series_id = s.id
        LEFT JOIN edits e ON e.series_id = s.id WHERE s.id = :series
        """,
        {"user": user["id"], "series": series_id},
    ).fetchone()
    books = query_books(
        db,
        user,
        online,
        "b.shelf_id = :series AND b.hidden_by IS NULL ORDER BY b.position",
        series=series_id,
    )
    if not row or not books:
        raise HTTPException(404, "Diese Serie gibt es nicht (mehr).")
    keys = (
        "id",
        "title",
        "writer",
        "anilist_id",
        "comicvine_id",
        "gcd_id",
        "art",
        "favorite",
        "hidden",
        "own_cover",
        "direction",
    )
    return {
        **{key: row[key] for key in keys},
        **edits.summaries(row),
        "info": json.loads(row["info"] or "{}"),
        "gaps": gaps.find(
            [
                (r["path"], r["kind"], json.loads(r["info"]), r["shown"])
                for r in db.execute(
                    f"SELECT path, kind, info, {allowed(user)} AS shown FROM books b"
                    f" WHERE shelf_id = ? AND {VISIBLE} ORDER BY position",
                    (series_id,),
                )
            ]
        ),
        "books": books,
    }


@api.put("/series/{series_id}/favorite", status_code=204)
def add_favorite(series_id: int, user: Profile, db: Db):
    series_books(db, user, series_id)
    with db:
        db.execute("INSERT OR IGNORE INTO favorites VALUES (?, ?)", (user["id"], series_id))


@api.delete("/series/{series_id}/favorite", status_code=204)
def remove_favorite(series_id: int, user: Profile, db: Db):
    with db:
        db.execute(
            "DELETE FROM favorites WHERE user_id = ? AND series_id = ?", (user["id"], series_id)
        )


@api.put("/series/{series_id}/hidden", status_code=204)
def hide_series(series_id: int, user: Profile, db: Db):
    """Nimmt eine Serie aus Bibliothek und Startseite, bis sie wieder eingeblendet wird."""
    series_books(db, user, series_id)
    with db:
        db.execute("INSERT OR IGNORE INTO hidden_series VALUES (?, ?)", (user["id"], series_id))


@api.delete("/series/{series_id}/hidden", status_code=204)
def show_series(series_id: int, user: Profile, db: Db):
    with db:
        db.execute(
            "DELETE FROM hidden_series WHERE user_id = ? AND series_id = ?",
            (user["id"], series_id),
        )


def series_books(db: sqlite3.Connection, user: dict, series_id: int) -> list[int]:
    rows = db.execute(
        f"SELECT b.id FROM books b WHERE shelf_id = ? AND {VISIBLE} AND {allowed(user)}"
        " ORDER BY position",
        (series_id,),
    ).fetchall()
    if not rows:
        raise HTTPException(404, "Diese Serie gibt es nicht (mehr).")
    return [r["id"] for r in rows]


@api.get("/series/{series_id}/cover")
def series_cover(series_id: int, request: Request, user: Viewer, db: Db):
    """Eigenes Cover oder das von AniList; sonst als Ersatz das vom Buch."""
    state = request.app.state
    book = db.execute(
        f"SELECT b.id FROM books b WHERE shelf_id = ? AND {VISIBLE} AND {allowed(user)}"
        " ORDER BY error IS NOT NULL, position LIMIT 1",
        (series_id,),
    ).fetchone()
    own = db.execute(
        "SELECT cover FROM edits WHERE series_id = ? AND cover IS NOT NULL", (series_id,)
    ).fetchone()
    if book and own:
        headers = {"Cache-Control": IMMUTABLE}
        return Response(own["cover"], media_type="image/webp", headers=headers)
    row = db.execute(
        "SELECT anilist_id, cover_url FROM metadata WHERE series_id = ? AND cover_url != ''",
        (series_id,),
    ).fetchone()
    if not book or not row:
        raise HTTPException(404, "Kein Cover vorhanden.")
    target = state.config.cover_dir / f"anilist-{row['anilist_id']}.webp"
    if not target.exists():
        try:
            data = make_cover(state.anilist.picture(row["cover_url"]), 400)
        except (AniListError, BookError):
            response = cover(book["id"], request, user, db)
            response.headers["Cache-Control"] = "private, max-age=3600"
            return response
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(f".{threading.get_ident()}.tmp")
        partial.write_bytes(data)
        os.replace(partial, target)
    return FileResponse(target, media_type="image/webp", headers={"Cache-Control": IMMUTABLE})


class ReadState(BaseModel):
    completed: bool


def mark(db: sqlite3.Connection, user_id: int, books: list[sqlite3.Row], completed: bool) -> None:
    with db:
        for book in books:
            if completed:
                last = max(book["page_count"] - 1, 0)
                save_progress(db, user_id, book["id"], last, True)
            else:
                db.execute(
                    "DELETE FROM progress WHERE user_id = ? AND book_id = ?", (user_id, book["id"])
                )


def save_progress(
    db, user_id: int, book_id: int, page: int, completed: bool, at: float | None = None
) -> None:
    # Einmal beendete Bücher bleiben beim erneuten Durchblättern „gelesen“.
    db.execute(
        "INSERT INTO progress (user_id, book_id, page, completed, updated_at, started_at)"
        " VALUES (:user, :book, :page, :completed, :at, :at) ON CONFLICT DO UPDATE SET"
        " page = CASE WHEN excluded.updated_at >= updated_at THEN excluded.page ELSE page END,"
        " hidden = CASE WHEN excluded.updated_at >= updated_at THEN 0 ELSE hidden END,"
        " completed = max(completed, excluded.completed),"
        " updated_at = max(updated_at, excluded.updated_at),"
        " started_at = min(started_at, excluded.started_at)",
        {
            "user": user_id,
            "book": book_id,
            "page": page,
            "completed": completed,
            "at": at or time.time(),
        },
    )


@api.put("/series/{series_id}/read", status_code=204)
def mark_series(series_id: int, body: ReadState, user: Profile, db: Db):
    books = db.execute(
        f"SELECT id, page_count FROM books b WHERE shelf_id = ? AND {VISIBLE} AND {allowed(user)}",
        (series_id,),
    ).fetchall()
    mark(db, user["id"], books, body.completed)


class ReaderSettings(BaseModel):
    mode: Literal["single", "double", "webtoon"]
    direction: Literal["auto", "rtl", "ltr"]
    fit: Literal["page", "width"]
    crop: bool = False


@api.put("/series/{series_id}/settings", status_code=204)
def save_settings(series_id: int, body: ReaderSettings, user: Profile, db: Db):
    if not db.execute(
        f"SELECT 1 FROM books b WHERE shelf_id = ? AND {VISIBLE} AND {allowed(user)}", (series_id,)
    ).fetchone():
        raise HTTPException(404, "Diese Serie gibt es nicht (mehr).")
    with db:
        db.execute(
            "INSERT OR REPLACE INTO series_settings (user_id, series_id, mode, direction, fit,"
            " crop) VALUES (?, ?, ?, ?, ?, ?)",
            (user["id"], series_id, body.mode, body.direction, body.fit, body.crop),
        )


# --- Bücher -----------------------------------------------------------------


def media_path(request: Request, book: sqlite3.Row) -> Path:
    return real_path(request.app.state.config, book["path"])


@api.get("/books/{book_id}")
def book_detail(
    book_id: int,
    request: Request,
    user: Viewer,
    db: Db,
    list_id: Annotated[int | None, Query(alias="list")] = None,
):
    """Mit list folgt auf das Buch das nächste der Leseliste statt der Serie."""
    book = get_book(db, user, book_id)
    if book["error"]:
        raise HTTPException(422, f"Dieses Buch kann nicht geöffnet werden. {book['error']}")
    dimensions = book["dimensions"]
    if dimensions is None:
        # Erst beim ersten Öffnen ermitteln, damit der Scan schnell bleibt.
        with open_book(request, book) as archive:
            dimensions = dumps(archive.dimensions(archive.current(json.loads(book["pages"]))))
        with db:
            db.execute(
                "UPDATE books SET dimensions = ? WHERE id = ? AND mtime = ?",
                (dimensions, book_id, book["mtime"]),
            )
    reading = direction.known(db, book["shelf_id"]) or judge(request, db, book)
    settings = db.execute(
        "SELECT mode, direction, fit, crop FROM series_settings"
        " WHERE user_id = ? AND series_id = ?",
        (user["id"], book["shelf_id"]),
    ).fetchone()

    solo = db.execute(
        "SELECT solo FROM book_settings WHERE user_id = ? AND book_id = ?", (user["id"], book_id)
    ).fetchone()

    def neighbour(compare: str, order: str):
        row = db.execute(
            f"SELECT id, title FROM books b WHERE shelf_id = ? AND {VISIBLE} AND error IS NULL"
            f" AND {allowed(user)} AND position {compare} ? ORDER BY position {order} LIMIT 1",
            (book["shelf_id"], book["position"]),
        ).fetchone()
        return dict(row) if row else None

    around = lists.neighbours(db, user, list_id, book_id) if list_id else None
    before, after = around or (neighbour("<", "DESC"), neighbour(">", "ASC"))
    return {
        **query_books(db, user, True, "b.id = :id", id=book_id)[0],
        "dimensions": json.loads(dimensions),
        "settings": {**dict(settings), "crop": bool(settings["crop"])} if settings else None,
        "solo": json.loads(solo["solo"]) if solo else [],
        "default_direction": reading,
        "previous": before,
        "next": after,
        "list_id": list_id if around else None,
        "bookmarks": [
            dict(r)
            for r in db.execute(
                "SELECT id, page, note FROM bookmarks WHERE user_id = ? AND book_id = ?"
                " ORDER BY page",
                (user["id"], book_id),
            )
        ],
    }


def judge(request: Request, db: sqlite3.Connection, book: sqlite3.Row) -> str:
    """Leserichtung nach den Seiten, einmal je Serie beim ersten Öffnen."""
    series_id = book["shelf_id"]
    found = db.execute("SELECT look FROM series WHERE id = ?", (series_id,)).fetchone()["look"]
    if not found:
        try:
            with open_book(request, book) as archive:
                found = direction.look(archive, json.loads(book["pages"]))
        except (HTTPException, BookError):
            pass  # etwa weil das NAS aus ist; beim nächsten Mal wieder
        if found:
            with db:
                db.execute("UPDATE series SET look = ? WHERE id = ?", (found, series_id))
    return found or "rtl"


def open_book(request: Request, book: sqlite3.Row, whole: bool = True) -> Book:
    """whole=False, wenn nur eine einzelne Datei gebraucht wird (Cover)."""
    path = media_path(request, book)
    online = is_local(book["path"]) or request.app.state.scanner.probe.online(OPEN_WAIT)
    if not online or not path.exists():
        raise HTTPException(503, "Dieses Buch ist gerade nicht erreichbar. Ist das NAS an?")
    if whole and book["kind"] == "zip" and rar.archive_kind(path):
        cache = request.app.state.rar_cache
        return cache.open(f"{book['id']}-{version(book)}", path, json.loads(book["pages"]))
    return Book(path, book["kind"])


@api.get("/books/{book_id}/pages/{page}")
def page_image(
    book_id: int, page: int, request: Request, user: Viewer, db: Db, small: bool = False
):
    """small: in Handygröße, sofern das Daten spart."""
    book = get_book(db, user, book_id)
    names = json.loads(book["pages"])
    if not 0 <= page < len(names):
        raise HTTPException(404, "Diese Seite gibt es nicht.")
    with open_book(request, book) as archive:
        name = archive.current(names)[page]
        data = archive.read(name)
    if small:
        with request.app.state.cover_slots:
            reduced = shrink(data)
        if reduced:
            headers = {"Cache-Control": IMMUTABLE}
            return Response(reduced, media_type="image/webp", headers=headers)
    media_type = IMAGE_TYPES[PurePosixPath(name).suffix.lower()]
    return Response(data, media_type=media_type, headers={"Cache-Control": IMMUTABLE})


@api.get("/books/{book_id}/cover")
def cover(book_id: int, request: Request, user: Viewer, db: Db):
    book, state = get_book(db, user, book_id), request.app.state
    names = json.loads(book["pages"])
    if not names:
        raise HTTPException(404, "Kein Cover vorhanden.")
    target = state.config.cover_dir / f"{book_id}-{version(book)}.webp"
    if not target.exists():
        with state.cover_slots:  # auf kleinen Containern nicht alles zugleich rechnen
            if not target.exists():
                with open_book(request, book, whole=False) as archive:
                    data = archive.preview(archive.current(names)[0], 400)
                target.parent.mkdir(parents=True, exist_ok=True)
                for old in target.parent.glob(f"{book_id}-*.webp"):
                    old.unlink(missing_ok=True)
                partial = target.with_suffix(f".{threading.get_ident()}.tmp")
                partial.write_bytes(data)
                os.replace(partial, target)
    return FileResponse(target, media_type="image/webp", headers={"Cache-Control": IMMUTABLE})


@api.get("/books/{book_id}/thumbs/{page}")
def thumbnail(book_id: int, page: int, request: Request, user: Viewer, db: Db):
    """Kleines Vorschaubild für die Seitenübersicht; der Browser behält es."""
    book = get_book(db, user, book_id)
    names = json.loads(book["pages"])
    if not 0 <= page < len(names):
        raise HTTPException(404, "Diese Seite gibt es nicht.")
    with request.app.state.cover_slots, open_book(request, book) as archive:
        data = archive.preview(archive.current(names)[page], 200)
    return Response(data, media_type="image/webp", headers={"Cache-Control": IMMUTABLE})


class Solo(BaseModel):
    pages: list[Annotated[int, Field(ge=0)]] = Field(max_length=5000)


@api.put("/books/{book_id}/solo", status_code=204)
def save_solo(book_id: int, body: Solo, user: Profile, db: Db):
    """Seiten, die in der Doppelseiten-Ansicht allein stehen. Das versetzt die folgenden Paare."""
    get_book(db, user, book_id)
    with db:
        db.execute(
            "INSERT OR REPLACE INTO book_settings (user_id, book_id, solo) VALUES (?, ?, ?)",
            (user["id"], book_id, dumps(sorted(set(body.pages)))),
        )


class PageRead(BaseModel):
    page: int = Field(ge=0)
    # Sekunden seit dem Lesen, wenn ein Gerät ohne Verbindung war und nachträgt
    age: float = Field(0, ge=0, le=auth.GUEST_AGE)


@api.put("/books/{book_id}/progress", status_code=204)
def update_progress(book_id: int, body: PageRead, user: Profile, db: Db):
    last = max(get_book(db, user, book_id)["page_count"] - 1, 0)
    page = min(body.page, last)
    with db:
        save_progress(db, user["id"], book_id, page, page == last, time.time() - body.age)


@api.put("/books/{book_id}/read", status_code=204)
def mark_book(book_id: int, body: ReadState, user: Profile, db: Db):
    mark(db, user["id"], [get_book(db, user, book_id)], body.completed)


@api.put("/books/{book_id}/hide", status_code=204)
def hide_book(book_id: int, user: Profile, db: Db):
    """Nimmt ein Buch aus „Weiterlesen“, bis es wieder geöffnet wird."""
    with db:
        db.execute(
            "UPDATE progress SET hidden = 1 WHERE user_id = ? AND book_id = ?",
            (user["id"], book_id),
        )


# --- Lesezeichen ------------------------------------------------------------


class NewBookmark(BaseModel):
    book_id: int
    page: int = Field(ge=0)
    note: str = Field("", max_length=500)


class BookmarkNote(BaseModel):
    note: str = Field(max_length=500)


@api.get("/bookmarks")
def list_bookmarks(user: Viewer, db: Db, online: Online):
    rows = db.execute(
        "SELECT m.id, m.book_id, m.page, m.note, m.created_at, b.title, b.path,"
        " b.shelf_id AS series_id, b.mtime, b.size, s.title AS series_title"
        " FROM bookmarks m JOIN books b ON b.id = m.book_id JOIN series s ON s.id = b.shelf_id"
        f" WHERE m.user_id = ? AND NOT b.missing AND {allowed(user)}"
        " ORDER BY s.sort_key, b.position, m.page",
        (user["id"],),
    )
    result = []
    for row in rows:
        item = {**dict(row), "version": version(row), "available": online or is_local(row["path"])}
        del item["mtime"], item["size"], item["path"]
        result.append(item)
    return result


@api.post("/bookmarks", status_code=201)
def add_bookmark(body: NewBookmark, user: Profile, db: Db):
    if body.page >= get_book(db, user, body.book_id)["page_count"]:
        raise HTTPException(404, "Diese Seite gibt es nicht.")
    with db:
        row = db.execute(
            "INSERT INTO bookmarks (user_id, book_id, page, note, created_at)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET note = excluded.note"
            " RETURNING id, page, note",
            (user["id"], body.book_id, body.page, body.note.strip(), time.time()),
        ).fetchone()
    return dict(row)


@api.patch("/bookmarks/{bookmark_id}", status_code=204)
def edit_bookmark(bookmark_id: int, body: BookmarkNote, user: Profile, db: Db):
    with db:
        changed = db.execute(
            "UPDATE bookmarks SET note = ? WHERE id = ? AND user_id = ?",
            (body.note.strip(), bookmark_id, user["id"]),
        ).rowcount
    if not changed:
        raise HTTPException(404, "Dieses Lesezeichen gibt es nicht.")


@api.delete("/bookmarks/{bookmark_id}", status_code=204)
def delete_bookmark(bookmark_id: int, user: Profile, db: Db):
    with db:
        db.execute("DELETE FROM bookmarks WHERE id = ? AND user_id = ?", (bookmark_id, user["id"]))


# --- Leselisten --------------------------------------------------------------


class ListName(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ListBooks(BaseModel):
    ids: list[int] = Field(max_length=5000)


class ListAddition(BaseModel):
    """Ein Buch oder alle Bücher einer Serie."""

    book_id: int | None = None
    series_id: int | None = None


def list_name(body: ListName) -> str:
    if name := body.name.strip():
        return name
    raise HTTPException(400, "Die Liste braucht einen Namen.")


def get_list(db: sqlite3.Connection, user: dict, list_id: int) -> dict:
    if row := lists.find(db, user, list_id):
        return dict(row)
    raise HTTPException(404, "Diese Leseliste gibt es nicht (mehr).")


@api.get("/lists")
def all_lists(user: Viewer, db: Db):
    return lists.overview(db, user)


@api.post("/lists", status_code=201)
def create_list(body: ListName, user: Profile, db: Db):
    with db:
        cursor = db.execute(
            "INSERT INTO lists (user_id, name) VALUES (?, ?)", (user["id"], list_name(body))
        )
    return {"id": cursor.lastrowid}


@api.get("/lists/{list_id}")
def show_list(list_id: int, user: Viewer, db: Db, online: Online):
    books = query_books(
        db,
        user,
        online,
        "b.hidden_by IS NULL AND b.id IN (SELECT book_id FROM list_books WHERE list_id = :list)"
        " ORDER BY (SELECT position FROM list_books WHERE list_id = :list AND book_id = b.id)",
        list=list_id,
    )
    return {**get_list(db, user, list_id), "books": books}


@api.patch("/lists/{list_id}", status_code=204)
def rename_list(list_id: int, body: ListName, user: Profile, db: Db):
    get_list(db, user, list_id)
    with db:
        db.execute("UPDATE lists SET name = ? WHERE id = ?", (list_name(body), list_id))


@api.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: int, user: Profile, db: Db):
    with db:
        db.execute("DELETE FROM lists WHERE id = ? AND user_id = ?", (list_id, user["id"]))


@api.post("/lists/{list_id}/books")
def add_to_list(list_id: int, body: ListAddition, user: Profile, db: Db):
    get_list(db, user, list_id)
    if body.series_id is not None:
        books = series_books(db, user, body.series_id)
    else:
        books = [get_book(db, user, body.book_id or 0)["id"]]
    return {"added": lists.add(db, list_id, books)}


@api.put("/lists/{list_id}/books", status_code=204)
def reorder_list(list_id: int, body: ListBooks, user: Profile, db: Db):
    get_list(db, user, list_id)
    lists.reorder(db, list_id, body.ids)


@api.delete("/lists/{list_id}/books/{book_id}", status_code=204)
def remove_from_list(list_id: int, book_id: int, user: Profile, db: Db):
    get_list(db, user, list_id)
    with db:
        db.execute("DELETE FROM list_books WHERE list_id = ? AND book_id = ?", (list_id, book_id))


# --- Verwaltung -------------------------------------------------------------


class NewUser(BaseModel):
    username: str
    password: str
    role: Literal["admin", "reader"] = "reader"


class UserChange(BaseModel):
    password: str | None = None
    role: Literal["admin", "reader"] | None = None


@api.get("/admin/users")
def list_users(admin: Admin, db: Db):
    rows = db.execute(
        "SELECT u.id, u.username, u.role, max(s.last_seen) AS last_seen FROM users u"
        " LEFT JOIN sessions s ON s.user_id = u.id WHERE NOT u.guest"
        " GROUP BY u.id ORDER BY u.username"
    )
    return [dict(r) for r in rows]


@api.post("/admin/users", status_code=201)
def add_user(body: NewUser, admin: Admin, db: Db):
    return {"id": auth.create_user(db, body.username, body.password, body.role)}


# Das eigene Konto ist hier gesperrt. So bleibt immer mindestens ein Admin übrig.
def other_user(db: sqlite3.Connection, user_id: int, admin: dict) -> None:
    if user_id == admin["id"]:
        raise HTTPException(400, "Das eigene Konto lässt sich hier nicht ändern.")
    if not db.execute("SELECT 1 FROM users WHERE id = ? AND NOT guest", (user_id,)).fetchone():
        raise HTTPException(404, "Diesen Benutzer gibt es nicht.")


@api.patch("/admin/users/{user_id}", status_code=204)
def change_user(user_id: int, body: UserChange, admin: Admin, db: Db):
    other_user(db, user_id, admin)
    if body.password is not None:
        auth.set_password(db, user_id, body.password)
    if body.role is not None:
        with db:
            db.execute("UPDATE users SET role = ? WHERE id = ?", (body.role, user_id))


@api.delete("/admin/users/{user_id}", status_code=204)
def delete_user(user_id: int, admin: Admin, db: Db):
    other_user(db, user_id, admin)
    with db:
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))


# --- Zugriff ----------------------------------------------------------------


class Access(BaseModel):
    login_required: bool


class LockUsers(BaseModel):
    users: list[int] = Field([], max_length=1000)


class NewLock(LockUsers):
    path: str


def lockable(request: Request, db: sqlite3.Connection) -> list[str]:
    # Leere lokale Ordner dazu, damit sich einer vor dem Hochladen schützen lässt.
    root = request.app.state.config.upload_dir
    local = LOCAL.rstrip("/")
    return sorted({*access.folders(db), local, *(LOCAL + f for f in files.folders(db, root))})


@api.get("/admin/access")
def show_access(request: Request, admin: Admin, db: Db):
    return {
        "login_required": access.login_required(db),
        "locks": access.overview(db),
        "folders": lockable(request, db),
    }


@api.put("/admin/access", status_code=204)
def change_access(body: Access, admin: Admin, db: Db):
    access.require_login(db, body.login_required)


@api.post("/admin/locks", status_code=204)
def add_lock(body: NewLock, request: Request, admin: Admin, db: Db):
    if body.path not in lockable(request, db):
        raise HTTPException(404, "Diesen Ordner gibt es nicht.")
    if db.execute("SELECT 1 FROM locks WHERE path = ?", (body.path,)).fetchone():
        raise HTTPException(409, "Dieser Ordner ist schon geschützt.")
    with db:
        access.add_lock(db, body.path, body.users)


@api.put("/admin/locks/{lock_id}", status_code=204)
def change_lock(lock_id: int, body: LockUsers, admin: Admin, db: Db):
    if not db.execute("SELECT 1 FROM locks WHERE id = ?", (lock_id,)).fetchone():
        raise HTTPException(404, "Diesen Schutz gibt es nicht mehr.")
    with db:
        access.set_users(db, lock_id, body.users)


@api.delete("/admin/locks/{lock_id}", status_code=204)
def remove_lock(lock_id: int, admin: Admin, db: Db):
    with db:
        db.execute("DELETE FROM locks WHERE id = ?", (lock_id,))


# --- Serien bearbeiten -------------------------------------------------------


class SeriesEdit(BaseModel):
    title: str | None = Field(None, max_length=300)
    writer: str | None = Field(None, max_length=300)
    summary: str | None = Field(None, max_length=20_000)
    summary_de: str | None = Field(None, max_length=20_000)
    direction: Literal["", "rtl", "ltr"] | None = None


def existing_series(series_id: int, db: Db) -> int:
    if not db.execute(
        f"SELECT 1 FROM books b WHERE shelf_id = ? AND {VISIBLE}", (series_id,)
    ).fetchone():
        raise HTTPException(404, "Diese Serie gibt es nicht (mehr).")
    return series_id


@api.patch("/admin/series/{series_id}", status_code=204)
def edit_series(series_id: int, body: SeriesEdit, admin: Admin, db: Db):
    existing_series(series_id, db)
    edits.save(db, series_id, body.model_dump(exclude_unset=True))


@api.put("/admin/series/{series_id}/cover", status_code=204)
async def upload_cover(series_id: int, request: Request, admin: Admin):
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_COVER:
            raise HTTPException(413, "Das Bild ist zu groß. Erlaubt sind 20 MB.")
    await run_in_threadpool(store_cover, request.app.state.config, series_id, bytes(raw))


def store_cover(config: Config, series_id: int, raw: bytes) -> None:
    image = make_cover(raw, 400)
    db = database.connect(config.db_path)
    try:
        edits.save_cover(db, existing_series(series_id, db), image)
    finally:
        db.close()


@api.delete("/admin/series/{series_id}/cover", status_code=204)
def reset_cover(series_id: int, admin: Admin, db: Db):
    edits.save_cover(db, existing_series(series_id, db), None)


# --- Metadaten von AniList ---------------------------------------------------


class Switch(BaseModel):
    enabled: bool


class Match(BaseModel):
    anilist_id: int | None  # None: keiner passt
    cover: bool = False


def check_series(db: sqlite3.Connection, series_id: int) -> None:
    if not anilist.enabled(db):
        raise HTTPException(409, "AniList ist in der Verwaltung ausgeschaltet.")
    if not db.execute(
        f"SELECT 1 FROM books b WHERE shelf_id = ? AND {VISIBLE}", (series_id,)
    ).fetchone():
        raise HTTPException(404, "Diese Serie gibt es nicht (mehr).")
    if not anilist.searchable(db, series_id):
        raise HTTPException(
            409, "Diese Serie liegt in einem geschützten Ordner und wird nicht bei AniList gesucht."
        )


@api.get("/admin/metadata")
def show_metadata(request: Request, admin: Admin, db: Db):
    return {
        "enabled": anilist.enabled(db),
        "covers": "book" if anilist.book_covers(db) else "anilist",
        # Ist eine Quelle für Comics eingeschaltet, sind sie dort besser aufgehoben.
        "open": [
            s
            for s in anilist.open_series(db)
            if not comic_sources(request, db) or s["id"] not in direction.comics(db)
        ],
    }


@api.put("/admin/metadata", status_code=204)
def switch_metadata(body: Switch, admin: Admin, db: Db):
    anilist.enable(db, body.enabled)


class CoverSource(BaseModel):
    source: Literal["anilist", "book"]


@api.put("/admin/metadata/covers", status_code=204)
def choose_covers(body: CoverSource, admin: Admin, db: Db):
    anilist.choose_covers(db, body.source)


@api.get("/admin/metadata/untranslated")
def list_untranslated(admin: Admin, db: Db):
    return anilist.untranslated(db) if anilist.enabled(db) or comics.access(db, "comicvine") else []


@api.get("/admin/translator/{name}")
def translator_file(name: str, request: Request, admin: Admin):
    if name not in FILES:
        raise HTTPException(404, "Unbekannte Adresse.")
    path = model_file(request.app.state.config.translator_dir, name)
    # Rund 35 MB: Der Browser soll sie behalten, ein neues Modell aber bemerken.
    headers = {"Cache-Control": "private, no-cache"}
    return FileResponse(path, media_type="application/octet-stream", headers=headers)


class Translation(BaseModel):
    source: int
    text: str = Field(min_length=1, max_length=20_000)


@api.put("/admin/metadata/{series_id}/translation", status_code=204)
def save_translation(series_id: int, body: Translation, admin: Admin, db: Db):
    anilist.store_translation(db, series_id, body.source, body.text)


@api.get("/admin/metadata/{series_id}/search")
def search_metadata(series_id: int, q: str, request: Request, admin: Admin, db: Db):
    check_series(db, series_id)
    return request.app.state.anilist.search(q)


@api.get("/admin/metadata/covers/{anilist_id}")
def preview_cover(anilist_id: int, request: Request, admin: Admin, db: Db):
    """Über den Server, damit der Browser keine Verbindung zu AniList aufbaut."""
    if not anilist.enabled(db):
        raise HTTPException(409, "AniList ist in der Verwaltung ausgeschaltet.")
    client = request.app.state.anilist
    url = client.get(anilist_id)["cover_url"]
    if not url:
        raise HTTPException(404, "Kein Cover vorhanden.")
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(make_cover(client.picture(url), 200), media_type="image/webp", headers=headers)


@api.put("/admin/metadata/{series_id}", status_code=204)
def match_series(series_id: int, body: Match, request: Request, admin: Admin, db: Db):
    check_series(db, series_id)
    if body.anilist_id is None:
        anilist.skip(db, series_id)
    else:
        media = request.app.state.anilist.get(body.anilist_id)
        anilist.store(db, series_id, media, body.cover)


@api.delete("/admin/metadata/{series_id}", status_code=204)
def unmatch_series(series_id: int, admin: Admin, db: Db):
    anilist.remove(db, series_id)


# --- Angaben zu einzelnen Büchern --------------------------------------------


@api.get("/books/{book_id}/info")
def book_info(book_id: int, user: Viewer, db: Db):
    info = json.loads(get_book(db, user, book_id)["info"])
    return {key: value for key, value in info.items() if key in tags.FIELDS}


def shelf_books(db: sqlite3.Connection, series_id: int) -> list[sqlite3.Row]:
    existing_series(series_id, db)
    return db.execute(
        f"SELECT * FROM books b WHERE shelf_id = ? AND {VISIBLE} ORDER BY position", (series_id,)
    ).fetchall()


@api.get("/admin/series/{series_id}/tags")
def show_tags(series_id: int, request: Request, admin: Admin, db: Db):
    config = request.app.state.config

    def local_file(book: sqlite3.Row) -> Path | None:
        return real_path(config, book["path"]) if is_local(book["path"]) else None

    return tags.overview(shelf_books(db, series_id), local_file)


def save_tags(request: Request, db: sqlite3.Connection, ids: list[int], values: dict | None):
    with request.app.state.scanner.local_lock:
        for series_id in tags.save(db, ids, values):
            refresh_series(db, series_id)
        arrange(db)


class TagEdit(BaseModel):
    books: list[int] = Field(min_length=1, max_length=5000)
    values: dict[str, Annotated[str, Field(max_length=20_000)]] | None  # None: zurücksetzen


@api.patch("/admin/tags", status_code=204)
def edit_tags(body: TagEdit, request: Request, admin: Admin, db: Db):
    save_tags(request, db, body.books, body.values)


def local_book(book_id: int, admin: dict, db: sqlite3.Connection) -> sqlite3.Row:
    book = get_book(db, admin, book_id)
    if not is_local(book["path"]):
        raise HTTPException(409, "Dateien auf dem NAS ändert Yomibako nicht.")
    return book


@api.post("/admin/books/{book_id}/tags/write", status_code=204)
def write_tags(book_id: int, request: Request, admin: Admin, db: Db):
    """Schreibt die Angaben als ComicInfo.xml in die Datei; nur im lokalen Ordner."""
    state = request.app.state
    with state.scanner.local_lock:
        book = local_book(book_id, admin, db)
        path = real_path(state.config, book["path"])
        if not tags.writable(path):
            raise HTTPException(409, "Angaben lassen sich nur in CBZ-Dateien schreiben.")
        tags.write(path, json.loads(book["info"]))
        content, stat = inspect(path, book["kind"]), path.stat()
        with db:
            db.execute(
                "UPDATE books SET size = ?, mtime = ?, pages = ?, error = ?, reread = 0"
                " WHERE id = ?",
                (
                    stat.st_size,
                    stat.st_mtime_ns,
                    dumps(content["pages"]),
                    content["error"],
                    book_id,
                ),
            )
            tags.store(db, book, content["info"], {})
        refresh_series(db, book["series_id"])
        arrange(db)


@api.post("/admin/books/{book_id}/tags/rename")
def rename_by_tags(book_id: int, request: Request, admin: Admin, db: Db):
    """Benennt die Datei nach ihren Angaben; nur im lokalen Ordner."""
    state = request.app.state
    with state.scanner.local_lock:
        book = local_book(book_id, admin, db)
        path = book["path"].removeprefix(LOCAL)
        name = tags.file_name(json.loads(book["info"]), PurePosixPath(path).suffix)
        if not name or book["kind"] != "zip":
            raise HTTPException(409, "Zum Umbenennen fehlt der Name der Serie.")
        path = files.rename(db, state.config.upload_dir, path, name)
        state.scanner.scan_local()
    return {"name": PurePosixPath(path).name}


# --- Comicdaten --------------------------------------------------------------


def comic_sources(request: Request, db: sqlite3.Connection) -> list[str]:
    """Eingeschaltete Quellen."""
    return [s for s in request.app.state.comics if comics.access(db, s) is not None]


class Access(NamedTuple):
    client: Source
    key: str


def open_source(source: str, request: Request, db: Db) -> Access:
    client = request.app.state.comics.get(source)
    key = comics.access(db, source)
    if not client or key is None:
        raise HTTPException(409, "Diese Quelle ist in der Verwaltung nicht eingeschaltet.")
    return Access(client, key)


ComicSource = Annotated[Access, Depends(open_source)]


def check_open(db: sqlite3.Connection, series_id: int) -> None:
    existing_series(series_id, db)
    if not anilist.searchable(db, series_id):
        raise HTTPException(
            409, "Diese Serie liegt in einem geschützten Ordner und wird nirgends gesucht."
        )


@api.get("/admin/comics")
def show_comics(request: Request, admin: Admin, db: Db):
    sources = comic_sources(request, db)
    return {
        "sources": sources,
        "gcd_account": bool(comics.access(db, "gcd")),
        "open": comics.open_series(db) if sources else [],
    }


class ApiKey(BaseModel):
    key: str = Field(max_length=200)


@api.put("/admin/comics/comicvine", status_code=204)
def save_comicvine(body: ApiKey, request: Request, admin: Admin, db: Db):
    """Prüft den Schlüssel, bevor er gespeichert wird; ein leerer schaltet Comic Vine aus."""
    key = body.key.strip()
    if key:
        request.app.state.comics["comicvine"].check_key(key)
    comics.save_access(db, "comicvine", key or None)


class GcdAccess(BaseModel):
    enabled: bool
    username: str = Field("", max_length=200)
    password: str = Field("", max_length=200)


@api.put("/admin/comics/gcd", status_code=204)
def save_gcd(body: GcdAccess, request: Request, admin: Admin, db: Db):
    """Ohne Namen geht es ohne Konto weiter, nur mit weniger Abfragen."""
    token = ""
    if body.enabled and body.username:
        token = request.app.state.comics["gcd"].sign_in(body.username, body.password)
    comics.save_access(db, "gcd", token if body.enabled else None)


@api.get("/admin/comics/{source}/covers/{name}")
def comic_cover(name: str, admin: Admin, source: ComicSource):
    """Über den Server, damit der Browser keine Verbindung zur Quelle aufbaut."""
    headers = {"Cache-Control": "private, max-age=86400"}
    picture = make_cover(source.client.picture(name), 200)
    return Response(picture, media_type="image/webp", headers=headers)


Language = Annotated[str, Query(pattern="^([a-z]{2})?$")]


@api.get("/admin/comics/{source}/{series_id}/search")
def search_comics(
    series_id: int, q: str, admin: Admin, db: Db, source: ComicSource, language: Language = ""
):
    check_open(db, series_id)
    return source.client.search(source.key, q, language)


@api.get("/admin/comics/{source}/{series_id}/volumes/{volume_id}")
def compare_volume(series_id: int, volume_id: int, admin: Admin, db: Db, source: ComicSource):
    """Die Hefte einer Reihe und welches davon zu welchem Buch passt."""
    check_open(db, series_id)
    issues = source.client.issues(source.key, [volume_id])
    return {"issues": issues, "pairs": comics.pair(shelf_books(db, series_id), issues)}


def own_cover(request: Request, db: sqlite3.Connection, admin: dict, book_id: int) -> bytes:
    response = cover(book_id, request, admin, db)
    return Path(response.path).read_bytes()


@api.get("/admin/comics/{source}/compare/{book_id}/{issue_id}")
def compare_covers(
    book_id: int, issue_id: int, request: Request, admin: Admin, db: Db, source: ComicSource
):
    """Ob das Cover des Buchs zu dem des Hefts passt. Kostet keine Abfrage vom Kontingent."""
    try:
        own = own_cover(request, db, admin, book_id)
        other = source.client.picture(f"i{issue_id}")
    except (BookError, ComicError, HTTPException):
        return {"matches": None}
    return {"matches": comics.distance(own, other) <= comics.SIMILAR}


@api.get("/admin/comics/{source}/{series_id}/guess")
def guess_volume(
    series_id: int,
    request: Request,
    admin: Admin,
    db: Db,
    source: ComicSource,
    language: Language = "",
):
    """Sucht die Reihe selbst. Nur ein eindeutig passendes Cover zählt als Treffer."""
    check_open(db, series_id)
    (client, key), books = source, shelf_books(db, series_id)
    title = db.execute("SELECT title FROM series WHERE id = ?", (series_id,)).fetchone()["title"]
    numbered = [
        (b, number)
        for b in books
        if not b["error"] and (number := comics.number_of(b, len(books) == 1))
    ]
    if not numbered:
        return {"volume_id": None}
    book, number = numbered[0]
    year = comics.year_of(book["path"], json.loads(book["info"]))
    found = client.search(key, title, language)
    volumes = comics.candidates(title, year, found, client.max_candidates)
    if not volumes:
        return {"volume_id": None}
    try:
        own = own_cover(request, db, admin, book["id"])
    except (BookError, HTTPException):
        return {"volume_id": None}
    distances = []
    for issue in client.issues(key, [v["id"] for v in volumes], number):
        if issue["cover"]:
            picture = client.picture(f"i{issue['id']}")
            distances.append((issue["volume_id"], comics.distance(own, picture)))
    return {"volume_id": comics.clear_winner(distances)}


class IssueMatch(BaseModel):
    issue_id: int


@api.put("/admin/comics/{source}/books/{book_id}", status_code=204)
def match_issue(
    book_id: int, body: IssueMatch, request: Request, admin: Admin, db: Db, source: ComicSource
):
    check_open(db, get_book(db, admin, book_id)["shelf_id"])
    save_tags(request, db, [book_id], source.client.tags(source.key, body.issue_id))


class VolumeMatch(BaseModel):
    volume_id: int


@api.put("/admin/comics/{source}/{series_id}", status_code=204)
def match_volume(series_id: int, body: VolumeMatch, admin: Admin, db: Db, source: ComicSource):
    check_open(db, series_id)
    volume = source.client.volume(source.key, body.volume_id)
    comics.store(db, series_id, source.client, volume)


@api.post("/admin/comics/{series_id}/skip", status_code=204)
def skip_comic(series_id: int, admin: Admin, db: Db):
    existing_series(series_id, db)
    comics.skip(db, series_id)


@api.delete("/admin/comics/{series_id}", status_code=204)
def unmatch_volume(series_id: int, admin: Admin, db: Db):
    comics.remove(db, series_id)


def untrusted_proxy(request: Request) -> str | None:
    """Adresse eines Proxys, der noch nicht in YOMIBAKO_TRUSTED_PROXIES steht.

    Vertrauten Proxys glaubt uvicorn die Adresse des Besuchers. Dann steht sie
    selbst in der Kopfzeile, sonst die des Proxys nur in der Verbindung.
    """
    forwarded = request.headers.get("x-forwarded-for")
    host = request.client.host if request.client else ""
    if not forwarded or host in [part.strip() for part in forwarded.split(",")]:
        return None
    return host


@api.get("/admin/scan")
def scan_status(request: Request, admin: Admin, db: Db, online: Online):
    config = request.app.state.config
    broken = db.execute(
        "SELECT path, error FROM books WHERE error IS NOT NULL AND NOT missing ORDER BY path"
    )
    return {
        **request.app.state.scanner.status,
        "media_online": online,
        "untrusted_proxy": untrusted_proxy(request),
        "media_dir": str(config.media),
        "upload_dir": str(config.upload_dir),
        "version": __version__,
        "broken": [
            {"path": str(real_path(config, r["path"])), "error": r["error"]} for r in broken
        ],
    }


@api.post("/admin/scan", status_code=202)
def start_scan(request: Request, admin: Admin):
    request.app.state.scanner.trigger()


@api.get("/admin/cleanup")
def show_cleanup(request: Request, admin: Admin, db: Db):
    state = request.app.state
    state.scanner.probe.forget()  # hier zählt der Stand von jetzt
    online = state.scanner.probe.online()
    return {"online": online, "series": cleanup.unavailable(db, state.config, online)}


class Cleanup(BaseModel):
    ids: list[int] = Field(min_length=1)
    # Auch Bücher, die nur fehlen, weil der ganze Medienordner fehlt
    offline: bool = False


@api.post("/admin/cleanup")
def clean_up(body: Cleanup, request: Request, admin: Admin, db: Db):
    state = request.app.state
    if body.offline:
        # Vielleicht ist das NAS seit dem Anzeigen zurück: lieber neu nachsehen.
        state.scanner.probe.forget()
        if state.scanner.probe.online(OPEN_WAIT):
            raise HTTPException(
                409, "Der Medienordner ist wieder erreichbar. Es wurde nichts entfernt."
            )
    state.backups.create("vorher")
    with state.scanner.local_lock:
        removed = purge(db, body.ids, body.offline)
    for book_id in removed:
        state.rar_cache.forget(book_id)
        for old in state.config.cover_dir.glob(f"{book_id}-*.webp"):
            old.unlink(missing_ok=True)
    return {"removed": len(removed)}


@api.get("/admin/duplicates")
def show_duplicates(request: Request, admin: Admin, db: Db):
    return request.app.state.duplicates.result(db)


@api.post("/admin/duplicates", status_code=202)
def find_duplicates(request: Request, admin: Admin):
    request.app.state.duplicates.start()


# --- NAS ---------------------------------------------------------------------


class NasPlace(BaseModel):
    kind: Literal["smb", "nfs"] = "smb"
    server: str = Field("", max_length=255)
    share: str = Field("", max_length=255)
    folder: str = Field("", max_length=1000)
    username: str = Field("", max_length=255)
    # None: das gespeicherte Passwort weiter benutzen
    password: str | None = Field(None, max_length=255)


class NasChoice(NasPlace):
    enabled: bool


def nas_settings(config: Config, body: NasPlace, enabled: bool = True) -> nas.Settings:
    saved = nas.load(config.nas_file)
    values = body.model_dump()
    if values["password"] is None:
        # Ein gespeichertes Passwort nie an einen anderen Server schicken.
        same = (body.server.strip(), body.username.strip()) == (saved.server, saved.username)
        if body.kind == "smb" and saved.password and not same:
            raise HTTPException(400, "Bitte gib das Passwort noch einmal ein.")
        values["password"] = saved.password
    return nas.Settings(**{**values, "enabled": enabled}).checked()


@api.get("/admin/nas")
def show_nas(request: Request, admin: Admin):
    config = request.app.state.config
    saved = asdict(nas.load(config.nas_file))
    return {
        **saved,
        "password": bool(saved["password"]),
        "media_dir": str(config.media_dir),
    }


@api.post("/admin/nas/folders")
def nas_folders(body: NasPlace, request: Request, admin: Admin):
    return nas.folders(nas_settings(request.app.state.config, body))


@api.put("/admin/nas", status_code=204)
def save_nas(body: NasChoice, request: Request, admin: Admin):
    """Schaltet erst um, wenn die neue Freigabe wirklich lesbar ist."""
    config, old = request.app.state.config, request.app.state.config.share
    if body.enabled:
        settings = nas_settings(config, body)
        share = nas.connect(settings)
    else:
        settings, share = replace(nas.load(config.nas_file), enabled=False), None
    nas.save(config.nas_file, settings)
    config.share = share
    request.app.state.scanner.move()
    if old:
        old.close()


# --- Server-Einstellungen ----------------------------------------------------


class OptionChanges(BaseModel):
    model_config = {"extra": "forbid"}

    media_dir: str = Field("", max_length=1000)
    upload_dir: str = Field("", max_length=1000)
    backup_copy_dir: str = Field("", max_length=1000)
    host: str = Field("", max_length=45)
    port: int = Field(8080, ge=1, le=65535)
    scan_interval: float = Field(5, ge=0, le=10080, allow_inf_nan=False)
    cache_mb: int = Field(1024, ge=100, le=1_000_000)
    session_days: int = Field(30, ge=1, le=3650)
    trusted_proxies: str = Field("", max_length=1000)


@api.get("/admin/options")
def show_options(request: Request, admin: Admin):
    config = request.app.state.config
    values = options.current(config)
    return {
        "values": {**values, "data_dir": str(config.data_dir)},
        "env": config.base or values,
        "started": request.app.state.started,
    }


@api.patch("/admin/options", status_code=204)
def save_options(body: OptionChanges, request: Request, admin: Admin):
    """Speichert und startet neu; die Antwort geht vorher noch hinaus."""
    options.save(request.app.state.config, body.model_dump(exclude_unset=True))
    request.app.state.restart()


# --- Sicherung --------------------------------------------------------------


@api.get("/admin/backups")
def list_backups(request: Request, admin: Admin):
    state = request.app.state
    copy_dir = state.config.backup_copy_dir
    return {
        "backups": backup.listing(state.config.backup_dir),
        "copy_dir": str(copy_dir) if copy_dir else None,
        "copied_at": state.backups.copied_at,
        "error": state.backups.error,
    }


@api.post("/admin/backups", status_code=201)
def create_backup(request: Request, admin: Admin):
    return {"name": request.app.state.backups.create("manuell")}


@api.get("/admin/backups/{name}")
def download_backup(name: str, request: Request, admin: Admin):
    path = backup.find(request.app.state.config, name)
    return FileResponse(path, media_type="application/gzip", filename=name)


def replace_database(state, source: Path) -> None:
    try:
        with state.scanner.paused(), state.backups.lock:
            backup.restore(state.config, source)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    state.scanner.trigger()


@api.post("/admin/backups/{name}/restore", status_code=204)
def restore_backup(name: str, request: Request, admin: Admin):
    state = request.app.state
    replace_database(state, backup.find(state.config, name))


# Wie beim Upload von Büchern: die Datei roh im Body.
@api.post("/admin/backups/restore", status_code=204)
async def restore_upload(request: Request, admin: Admin):
    state = request.app.state
    directory = state.config.backup_dir
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=".hochgeladen-", dir=directory) as file:
        try:
            async for chunk in request.stream():
                if len(chunk) > free_space(directory):
                    raise BackupError("Dafür ist im Container nicht genug Platz frei.", 507)
                file.write(chunk)
        except ClientDisconnect:
            raise BackupError("Der Upload wurde abgebrochen.") from None
        file.flush()
        await run_in_threadpool(replace_database, state, Path(file.name))


# --- Dateiverwaltung (lokaler Ordner) ----------------------------------------


@api.get("/admin/files")
def list_files(request: Request, admin: Admin, db: Db, path: str = ""):
    root = request.app.state.config.upload_dir
    return {
        "path": path,
        "free": free_space(root),
        "trash": len(trash.entries(root)),
        "entries": files.listing(db, root, path),
    }


@api.get("/admin/files/folders")
def list_folders(request: Request, admin: Admin, db: Db):
    return files.folders(db, request.app.state.config.upload_dir)


class NewFolder(BaseModel):
    parent: str = ""
    name: str


class Rename(BaseModel):
    path: str
    name: str


class Selection(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=5000)


class Move(Selection):
    folder: str


@api.post("/admin/files/folders", status_code=201)
def add_folder(body: NewFolder, request: Request, admin: Admin):
    return {
        "path": files.create_folder(request.app.state.config.upload_dir, body.parent, body.name)
    }


# Die Sperre verhindert, dass ein Scan den halb erledigten Umzug sieht.
@api.post("/admin/files/rename")
def rename_file(body: Rename, request: Request, admin: Admin, db: Db):
    state = request.app.state
    with state.scanner.local_lock:
        path = files.rename(db, state.config.upload_dir, body.path, body.name)
        state.scanner.scan_local()
    return {"path": path}


@api.post("/admin/files/move", status_code=204)
def move_files(body: Move, request: Request, admin: Admin, db: Db):
    state = request.app.state
    with state.scanner.local_lock:
        files.move(db, state.config.upload_dir, body.paths, body.folder)
        state.scanner.scan_local()


@api.post("/admin/files/delete", status_code=204)
def delete_files(body: Selection, request: Request, admin: Admin, db: Db):
    state = request.app.state
    with state.scanner.local_lock:
        gone = [
            book["id"]
            for path, book in files.local_books(db).items()
            if any(files.inside(path, p) for p in body.paths)
        ]
        trash.put(db, state.config.upload_dir, body.paths)
        state.scanner.scan_local()
    for book_id in gone:
        state.rar_cache.forget(book_id)


@api.get("/admin/trash")
def show_trash(request: Request, admin: Admin):
    entries = trash.listing(request.app.state.config.upload_dir)
    return {"entries": entries, "size": sum(e["size"] for e in entries), "days": trash.DAYS}


class TrashSelection(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)


@api.post("/admin/trash/restore", status_code=204)
def restore_trash(body: TrashSelection, request: Request, admin: Admin, db: Db):
    state = request.app.state
    with state.scanner.local_lock:
        try:
            trash.restore(db, state.config.upload_dir, body.ids)
        finally:
            state.scanner.scan_local()  # auch was vor einem Fehler zurückkam


@api.post("/admin/trash/delete", status_code=204)
def empty_trash(body: TrashSelection, request: Request, admin: Admin):
    state = request.app.state
    with state.scanner.local_lock:
        trash.remove(state.config.upload_dir, body.ids)


class UploadCheck(BaseModel):
    paths: list[str] = Field(max_length=100_000)


@api.post("/admin/uploads/check")
def check_uploads(body: UploadCheck, request: Request, admin: Admin):
    """Sagt vorab, was schon da ist. So lässt sich ein Ordner erneut hochladen."""
    return files.existing(request.app.state.config.upload_dir, body.paths)


# Der Dateiinhalt kommt roh im Body. So landet er direkt auf der Platte, statt
# erst als Formular zwischengespeichert zu werden.
@api.post("/admin/uploads", status_code=201)
async def upload_book(
    request: Request, admin: Admin, name: str, folder: str = "", scan: bool = True
):
    """scan=false, wenn noch weitere Seiten desselben Bildordners folgen."""
    state = request.app.state
    length = request.headers.get("content-length", "")
    size = int(length) if length.isdecimal() else 0
    upload = await run_in_threadpool(Upload, state.config.upload_dir, name, folder, size)
    try:
        buffer = bytearray()
        async for chunk in request.stream():
            buffer += chunk
            if len(buffer) >= 1024 * 1024:
                await run_in_threadpool(upload.write, bytes(buffer))
                buffer.clear()
        await run_in_threadpool(upload.write, bytes(buffer))
        await run_in_threadpool(upload.finish)
    except ClientDisconnect:
        raise FileError(400, "Der Upload wurde abgebrochen.") from None
    finally:
        upload.discard()
    if scan:
        await run_in_threadpool(state.scanner.scan_local)
    return {"path": upload.path}


@api.get("/health")
def health():
    return {"status": "ok"}


@api.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def unknown(path: str):
    raise HTTPException(404, "Unbekannte Adresse.")


# --- Anwendung --------------------------------------------------------------


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.migrate(config.db_path)
        try:
            config.upload_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            # Die Verwaltung muss erreichbar bleiben, um das zu beheben.
            log.warning("Ordner für Uploads: %s", exc)
        remove_leftovers(config.upload_dir)
        app.state.scanner.start()
        app.state.backups.start()
        yield
        app.state.backups.stop()
        app.state.scanner.stop()

    app = FastAPI(
        title="Yomibako", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    saved = nas.load(config.nas_file)
    if saved.enabled:
        config.share = nas.link(saved)  # verbindet erst beim ersten Zugriff
    app.state.config = config
    app.state.started = time.time()
    app.state.restart = lambda: None  # setzt der Server ein, siehe cli.py
    app.state.scanner = ScanWorker(config)
    app.state.duplicates = Finder(config, app.state.scanner.probe)
    app.state.backups = BackupWorker(config)
    app.state.anilist = AniList(config.anilist_url)
    app.state.comics = {
        s.id: s for s in (Gcd(config.gcd_url, 0.3), ComicVine(config.comicvine_url))
    }
    app.state.limiter = auth.LoginLimiter()
    app.state.rar_cache = RarCache(config.rar_dir, config.cache_mb * 1024 * 1024)
    app.state.cover_slots = threading.BoundedSemaphore(2)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Fremde Seiten können diese Kopfzeile nicht ohne CORS-Freigabe setzen.
        # Zusammen mit SameSite schützt das vor Cross-Site-Request-Forgery.
        if request.method not in ("GET", "HEAD") and "x-yomibako" not in request.headers:
            return JSONResponse({"detail": "Kopfzeile X-Yomibako fehlt."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        path = request.url.path
        if path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(BookError)
    async def book_error(request: Request, exc: BookError):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(options.OptionError)
    async def option_error(request: Request, exc: options.OptionError):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(FileError)
    async def file_error(request: Request, exc: FileError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(nas.NasError)
    async def nas_error(request: Request, exc: nas.NasError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(BackupError)
    async def backup_error(request: Request, exc: BackupError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(AniListError)
    async def anilist_error(request: Request, exc: AniListError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(ComicError)
    async def comic_error(request: Request, exc: ComicError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(TagError)
    async def tag_error(request: Request, exc: TagError):
        return JSONResponse({"detail": str(exc)}, exc.status)

    @app.exception_handler(TranslatorError)
    async def translator_error(request: Request, exc: TranslatorError):
        return JSONResponse({"detail": str(exc)}, 502)

    @app.exception_handler(ValueError)
    async def value_error(request: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, 400)

    app.include_router(api)
    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
