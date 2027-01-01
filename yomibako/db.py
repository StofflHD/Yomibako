"""SQLite-Zugriff und Schema-Migrationen."""

import sqlite3
from pathlib import Path

# Jede Migration wird genau einmal ausgeführt. Neue Einträge nur anhängen,
# bestehende nie ändern.
MIGRATIONS = [
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'reader')),
        created_at REAL NOT NULL
    );
    CREATE TABLE sessions (
        id INTEGER PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        user_agent TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        last_seen REAL NOT NULL
    );
    CREATE INDEX sessions_user ON sessions(user_id);

    CREATE TABLE series (
        id INTEGER PRIMARY KEY,
        path TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        sort_key TEXT NOT NULL,
        search TEXT NOT NULL,
        writer TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        direction TEXT,
        updated_at REAL NOT NULL
    );
    CREATE TABLE books (
        id INTEGER PRIMARY KEY,
        series_id INTEGER NOT NULL REFERENCES series(id),
        path TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL CHECK (kind IN ('zip', 'dir')),
        size INTEGER NOT NULL,
        mtime INTEGER NOT NULL,
        title TEXT NOT NULL,
        position INTEGER NOT NULL DEFAULT 0,
        info TEXT NOT NULL DEFAULT '{}',
        pages TEXT NOT NULL DEFAULT '[]',
        page_count INTEGER NOT NULL DEFAULT 0,
        dimensions TEXT,
        error TEXT,
        missing INTEGER NOT NULL DEFAULT 0,
        added_at REAL NOT NULL
    );
    CREATE INDEX books_series ON books(series_id, position);

    CREATE TABLE progress (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
        page INTEGER NOT NULL,
        completed INTEGER NOT NULL DEFAULT 0,
        updated_at REAL NOT NULL,
        PRIMARY KEY (user_id, book_id)
    ) WITHOUT ROWID;
    CREATE TABLE bookmarks (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
        page INTEGER NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        UNIQUE (user_id, book_id, page)
    );
    CREATE TABLE series_settings (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
        mode TEXT NOT NULL,
        direction TEXT NOT NULL,
        fit TEXT NOT NULL,
        PRIMARY KEY (user_id, series_id)
    ) WITHOUT ROWID;
    """,
    """
    ALTER TABLE users ADD COLUMN guest INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE books ADD COLUMN shelf_id INTEGER;
    ALTER TABLE books ADD COLUMN hidden_by INTEGER;
    UPDATE books SET shelf_id = series_id;
    CREATE INDEX books_shelf ON books(shelf_id, position);
    """,
    """
    ALTER TABLE series_settings ADD COLUMN crop INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE book_settings (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
        solo TEXT NOT NULL,
        PRIMARY KEY (user_id, book_id)
    ) WITHOUT ROWID;
    """,
    """
    ALTER TABLE progress ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0;
    """,
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
    -- Geschützte Ordner; Pfade wie in books, ohne Schrägstrich am Ende
    CREATE TABLE locks (id INTEGER PRIMARY KEY, path TEXT NOT NULL);
    CREATE TABLE lock_users (
        lock_id INTEGER NOT NULL REFERENCES locks(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        PRIMARY KEY (lock_id, user_id)
    ) WITHOUT ROWID;
    """,
    """
    -- Bestätigte Zuordnung zu AniList; anilist_id NULL heißt „keiner passt“
    CREATE TABLE metadata (
        series_id INTEGER PRIMARY KEY REFERENCES series(id) ON DELETE CASCADE,
        anilist_id INTEGER,
        summary TEXT NOT NULL DEFAULT '',
        writer TEXT NOT NULL DEFAULT '',
        info TEXT NOT NULL DEFAULT '{}',
        search TEXT NOT NULL DEFAULT '',
        cover_url TEXT NOT NULL DEFAULT ''
    );
    """,
    """
    -- Wann das Buch begonnen wurde; was danach dazukommt, ist in der Serie neu
    ALTER TABLE progress ADD COLUMN started_at REAL NOT NULL DEFAULT 0;
    UPDATE progress SET started_at = updated_at;
    """,
    """
    -- Deutsche Fassung der Beschreibung, maschinell übersetzt
    ALTER TABLE metadata ADD COLUMN summary_de TEXT NOT NULL DEFAULT '';
    UPDATE metadata SET info =
        replace(replace(info, '"Sports"', '"Sport"'), '"Slice of Life"', '"Alltag"');
    """,
    """
    -- title ist der angezeigte Titel, folder_title der aus Ordner oder ComicInfo.xml
    ALTER TABLE series ADD COLUMN folder_title TEXT NOT NULL DEFAULT '';
    UPDATE series SET folder_title = title;
    -- Von Hand geändert; NULL heißt automatisch
    CREATE TABLE edits (
        series_id INTEGER PRIMARY KEY REFERENCES series(id) ON DELETE CASCADE,
        title TEXT,
        writer TEXT,
        summary TEXT,
        summary_de TEXT,
        cover BLOB,
        cover_version INTEGER
    );
    CREATE TABLE favorites (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
        PRIMARY KEY (user_id, series_id)
    ) WITHOUT ROWID;
    CREATE TABLE lists (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL
    );
    CREATE INDEX lists_user ON lists(user_id);
    CREATE TABLE list_books (
        list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
        book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        PRIMARY KEY (list_id, book_id)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE hidden_series (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
        PRIMARY KEY (user_id, series_id)
    ) WITHOUT ROWID;
    """,
    """
    ALTER TABLE edits ADD COLUMN direction TEXT;
    -- Leserichtung nach dem Blick auf die Seiten; NULL heißt noch nicht angesehen
    ALTER TABLE series ADD COLUMN look TEXT;
    -- Wer nur die Ansicht geändert hat, soll die erkannte Richtung bekommen.
    UPDATE series_settings SET direction = 'auto' WHERE direction = coalesce(
        (SELECT direction FROM series WHERE id = series_id), 'rtl');
    """,
    """
    -- Angaben aus der Datei, eigene Änderungen daran und (in info) das Ergebnis
    ALTER TABLE books ADD COLUMN file_info TEXT NOT NULL DEFAULT '{}';
    ALTER TABLE books ADD COLUMN edits TEXT NOT NULL DEFAULT '{}';
    -- Aus ComicInfo.xml werden jetzt alle Felder gelesen: einmal neu ansehen.
    ALTER TABLE books ADD COLUMN reread INTEGER NOT NULL DEFAULT 0;
    UPDATE books SET file_info = info, reread = info NOT IN ('{}', '{"split":true}');
    -- Zuordnung zu Comic Vine; 0 heißt „keiner passt“
    ALTER TABLE metadata ADD COLUMN comicvine_id INTEGER;
    """,
    # Zuordnung zur Grand Comics Database
    "ALTER TABLE metadata ADD COLUMN gcd_id INTEGER;",
]


def connect(path: Path) -> sqlite3.Connection:
    # FastAPI kann eine Anfrage auf mehrere Threads verteilen, nutzt die
    # Verbindung dabei aber nie gleichzeitig.
    db = sqlite3.connect(path, timeout=15, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA synchronous = NORMAL")
    return db


def migrate(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("Die Datenbank stammt von einer neueren Yomibako-Version.")
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            db.executescript(f"BEGIN;{script};PRAGMA user_version = {number};COMMIT;")
    finally:
        db.close()
