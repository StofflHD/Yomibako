import os
import shutil

import pytest
from conftest import HEADERS, make_cbz
from fastapi.testclient import TestClient

from yomibako import __version__
from yomibako.scanner import scan


@pytest.fixture
def locked(admin, reader, app, library, db):
    """Zwei geschützte Bücher in „Ab 18“; Zugriff hat vorerst nur der Admin."""
    for n in (1, 2):
        make_cbz(library.media_dir / "Ab 18" / "Nachtschicht" / f"Band {n}.cbz")
    make_cbz(library.media_dir / "Ab 180" / "Band 1.cbz")
    scan(db, library.media_dir)
    assert admin.post("/api/admin/locks", json={"path": "Ab 18"}).status_code == 204
    return admin


def titles(client):
    return sorted(s["title"] for s in client.get("/api/series").json())


OPEN = ["Ab 180", "Einzelband", "Testserie"]


def test_locked_folder_is_invisible_everywhere(locked, reader, app):
    guest = TestClient(app, headers=HEADERS)
    guest.post("/api/profile")
    assert titles(locked) == sorted([*OPEN, "Nachtschicht"])
    series = next(s for s in locked.get("/api/series").json() if s["title"] == "Nachtschicht")
    book, second = locked.get(f"/api/series/{series['id']}").json()["books"]
    settings = {"mode": "single", "direction": "rtl", "fit": "page"}
    calls = [
        ("GET", f"/api/series/{series['id']}", None),
        ("PUT", f"/api/series/{series['id']}/settings", settings),
        ("GET", f"/api/books/{book['id']}", None),
        ("GET", f"/api/books/{book['id']}/pages/0", None),
        ("GET", f"/api/books/{book['id']}/thumbs/0", None),
        ("GET", f"/api/books/{book['id']}/cover", None),
        ("PUT", f"/api/books/{book['id']}/progress", {"page": 1}),
        ("PUT", f"/api/books/{book['id']}/read", {"completed": True}),
        ("PUT", f"/api/books/{book['id']}/solo", {"pages": [1]}),
        ("POST", "/api/bookmarks", {"book_id": book["id"], "page": 0}),
    ]
    lock = locked.get("/api/admin/access").json()["locks"][0]
    assert lock["path"] == "Ab 18" and lock["count"] == 2 and lock["users"] == []
    leser = next(u["id"] for u in locked.get("/api/admin/users").json() if u["role"] == "reader")

    for client in (guest, reader):
        assert titles(client) == OPEN
        assert client.get("/api/series?q=nacht").json() == []
        assert "Nachtschicht" not in client.get("/api/home").text
        for method, url, body in calls:
            assert client.request(method, url, json=body).status_code == 404, url

    # Freischalten und wieder entziehen, auch wenn schon gelesen wurde.
    url = f"/api/admin/locks/{lock['id']}"
    assert locked.put(url, json={"users": [leser, 999]}).status_code == 204
    assert locked.get("/api/admin/access").json()["locks"][0]["users"] == [leser]
    assert "Nachtschicht" in titles(reader) and titles(guest) == OPEN
    for method, path, body in calls:
        assert reader.request(method, path, json=body).status_code < 300, path
    assert reader.get("/api/home").json()["up_next"][0]["id"] == second["id"]
    assert len(reader.get("/api/bookmarks").json()) == 1
    locked.put(url, json={"users": []})
    assert reader.get("/api/home").json()["up_next"] == []
    assert reader.get("/api/bookmarks").json() == []
    locked.delete(url)
    assert "Nachtschicht" in titles(guest)


def test_nested_lock_needs_both(locked, reader):
    leser = next(u["id"] for u in locked.get("/api/admin/users").json() if u["role"] == "reader")
    body = {"path": "Ab 18/Nachtschicht", "users": [leser]}
    assert locked.post("/api/admin/locks", json=body).status_code == 204
    assert titles(reader) == OPEN
    assert locked.post("/api/admin/locks", json=body).status_code == 409
    assert locked.post("/api/admin/locks", json={"path": "gibtsnicht"}).status_code == 404


def test_new_books_are_locked_at_once(locked, reader, library, db, monkeypatch):
    make_cbz(library.media_dir / "Ab 18" / "Neu" / "1.cbz")
    seen = []
    monkeypatch.setattr("yomibako.scanner.arrange", lambda db: seen.append(titles(reader)))
    scan(db, library.media_dir)
    assert seen == [OPEN]


@pytest.mark.parametrize("target", ["18+", "Regal/Erwachsene"])
def test_lock_follows_a_renamed_folder(locked, reader, library, db, target):
    (library.media_dir / target).parent.mkdir(exist_ok=True)
    os.rename(library.media_dir / "Ab 18", library.media_dir / target)
    # Gleichzeitig kommt noch ein Band dazu.
    make_cbz(library.media_dir / target / "Nachtschicht" / "Band 3.cbz")
    scan(db, library.media_dir)
    lock = locked.get("/api/admin/access").json()["locks"][0]
    assert lock["path"] == target and lock["count"] == 3
    assert titles(reader) == OPEN


def test_moving_a_book_out_unlocks_only_that_book(locked, reader, library, db):
    media = library.media_dir
    shutil.move(media / "Ab 18" / "Nachtschicht" / "Band 1.cbz", media / "Testserie" / "Band 7.cbz")
    scan(db, media)
    assert locked.get("/api/admin/access").json()["locks"][0]["path"] == "Ab 18"
    assert titles(reader) == OPEN
    # Auch der letzte Band macht aus einem offenen Ordner keinen geschützten.
    shutil.move(media / "Ab 18" / "Nachtschicht" / "Band 2.cbz", media / "Testserie" / "Band 8.cbz")
    scan(db, media)
    lock = locked.get("/api/admin/access").json()["locks"][0]
    assert lock["path"] == "Ab 18" and lock["count"] == 0
    assert titles(reader) == OPEN


def test_local_lock_moves_along(admin, reader, library, db):
    make_cbz(library.upload_dir / "Privat" / "Serie X" / "1.cbz")
    (library.upload_dir / "Leer").mkdir()
    admin.app.state.scanner.scan_local()
    folders = admin.get("/api/admin/access").json()["folders"]
    assert {"@lokal", "@lokal/Leer", "@lokal/Privat", "@lokal/Privat/Serie X"} <= set(folders)
    admin.post("/api/admin/locks", json={"path": "@lokal/Privat"})
    assert "Serie X" not in titles(reader)
    admin.post("/api/admin/files/rename", json={"path": "Privat", "name": "Geheim"})
    assert "Serie X" not in titles(reader)
    admin.post("/api/admin/files/move", json={"paths": ["Geheim"], "folder": "Leer"})
    assert "Serie X" not in titles(reader)
    assert admin.get("/api/admin/access").json()["locks"][0]["path"] == "@lokal/Leer/Geheim"


def test_login_switch(admin, reader, app):
    guest = TestClient(app, headers=HEADERS)
    guest.post("/api/profile")
    book = next(s for s in guest.get("/api/series").json() if s["title"] == "Testserie")
    book = guest.get(f"/api/series/{book['id']}").json()["books"][0]["id"]
    guest.put(f"/api/books/{book}/progress", json={"page": 1})

    assert reader.put("/api/admin/access", json={"login_required": True}).status_code == 403
    assert admin.put("/api/admin/access", json={"login_required": True}).status_code == 204
    for client in (guest, TestClient(app, headers=HEADERS)):
        assert client.get("/api/me").json()["login_required"]
        for url in ("series", "home", "bookmarks", f"books/{book}", f"books/{book}/pages/0"):
            response = client.get(f"/api/{url}")
            assert response.status_code == 401 and "x-yomibako-login" in response.headers
        assert client.post("/api/profile").status_code == 401
        assert client.put(f"/api/books/{book}/progress", json={"page": 0}).status_code == 401
    assert reader.get("/api/series").status_code == 200
    admin.put("/api/admin/access", json={"login_required": False})
    assert guest.get(f"/api/books/{book}").json()["page"] == 1


def test_take_over_reading_state(reader, app, db):
    item = next(s for s in reader.get("/api/series").json() if s["title"] == "Testserie")
    one, two, three = [b["id"] for b in reader.get(f"/api/series/{item['id']}").json()["books"]]
    guest = TestClient(app, headers=HEADERS)
    guest.post("/api/profile")
    guest.put(f"/api/books/{one}/progress", json={"page": 1})
    guest.put(f"/api/books/{two}/read", json={"completed": True})
    reader.put(f"/api/books/{two}/progress", json={"page": 1})
    guest.put(f"/api/books/{three}/progress", json={"page": 1})
    reader.put(f"/api/books/{one}/progress", json={"page": 0})  # neuer als der Browser
    guest.put(f"/api/books/{one}/solo", json={"pages": [1]})
    settings = {"mode": "double", "direction": "ltr", "fit": "width", "crop": True}
    guest.put(f"/api/series/{item['id']}/settings", json=settings)
    for client, page in ((guest, 0), (guest, 1), (reader, 1)):
        client.post("/api/bookmarks", json={"book_id": one, "page": page})

    assert guest.post("/api/me/take-over").status_code == 401
    assert guest.post("/api/login", json={"username": "leser", "password": "geheim-456"}).is_success
    assert guest.get("/api/me").json()["browser"] == {
        "books": 3,
        "bookmarks": 2,
        "favorites": 0,
        "hidden_series": 0,
        "lists": 0,
    }
    assert guest.get("/api/bookmarks").json()[0]["page"] == 1
    assert guest.post("/api/me/take-over").status_code == 204
    books = reader.get(f"/api/series/{item['id']}").json()["books"]
    assert [(b["page"], b["completed"]) for b in books] == [(0, False), (1, True), (1, False)]
    detail = reader.get(f"/api/books/{one}").json()
    assert detail["solo"] == [1] and detail["settings"] == settings
    assert [m["page"] for m in reader.get("/api/bookmarks").json()] == [0, 1]
    # Der Browser fängt danach leer an.
    assert not db.execute("SELECT 1 FROM users WHERE guest").fetchone()
    assert not any(guest.get("/api/me").json()["browser"].values())
    guest.post("/api/logout")
    assert guest.get("/api/bookmarks").json() == []


def test_version_is_hidden_before_a_required_login(admin, app):
    client = TestClient(app, headers=HEADERS)
    assert client.get("/api/me").json()["version"] == __version__
    admin.put("/api/admin/access", json={"login_required": True})
    assert client.get("/api/me").json()["version"] is None
    assert admin.get("/api/me").json()["version"] == __version__
