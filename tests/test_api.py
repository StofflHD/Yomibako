import io

import pytest
from conftest import HEADERS, make_cbz
from fastapi.testclient import TestClient
from PIL import Image

from yomibako import auth
from yomibako.auth import LoginLimiter
from yomibako.scanner import scan


def series(client, title="Testserie"):
    item = next(s for s in client.get("/api/series").json() if s["title"] == title)
    return client.get(f"/api/series/{item['id']}").json()


def test_reading_is_open_and_the_rest_is_not(app):
    """Ohne Anmeldung: lesen ja, verwalten und fremde Konten nein."""
    from yomibako.app import api

    account = {
        "/api/logout",
        "/api/me/take-over",
        "/api/me/password",
        "/api/me/sessions",
        "/api/me/sessions/1",
    }
    with TestClient(app, headers=HEADERS) as client:
        client.post("/api/profile")
        checked = 0
        for route in api.routes:
            url = route.path
            for name in (
                "series_id",
                "book_id",
                "bookmark_id",
                "session_id",
                "user_id",
                "page",
                "lock_id",
                "anilist_id",
                "list_id",
                "name",
            ):
                url = url.replace(f"{{{name}}}", "1")
            if url in ("/api/login", "/api/{path:path}"):
                continue
            protected = url.startswith("/api/admin/") or url in account
            for method in route.methods:
                status = client.request(method, url).status_code
                assert (status == 401) == protected, (method, url, status)
                checked += protected
        assert checked > 15


def guests(db):
    return db.execute("SELECT * FROM users WHERE guest").fetchall()


def test_visitor_gets_a_profile_only_when_needed(app, db):
    with TestClient(app, headers=HEADERS) as client:
        me = client.get("/api/me").json()
        assert (me["id"], me["role"], me["login_required"]) == (0, "guest", False)
        book = series(client)["books"][0]
        assert client.get(f"/api/books/{book['id']}/pages/0").status_code == 200
        url = f"/api/books/{book['id']}/progress"
        assert client.put(url, json={"page": 1}).status_code == 401
        assert not guests(db) and not client.cookies
        client.post("/api/profile")
        client.post("/api/profile")
        assert len(guests(db)) == 1
        assert client.put(url, json={"page": 1}).status_code == 204
        assert series(client)["books"][0]["page"] == 1
        # Ein zweiter Browser sieht davon nichts.
        other = TestClient(app, headers=HEADERS)
        other.post("/api/profile")
        assert series(other)["books"][0]["page"] is None


def test_login_keeps_the_browser_profile(app, db):
    with TestClient(app, headers=HEADERS) as client:
        client.post("/api/profile")
        book = series(client)["books"][0]["id"]
        client.put(f"/api/books/{book}/progress", json={"page": 1})
        client.post("/api/login", json={"username": "chef", "password": "geheim-123"})
        assert client.get("/api/me").json()["role"] == "admin"
        assert series(client)["books"][0]["page"] is None
        assert [u["username"] for u in client.get("/api/admin/users").json()] == ["chef", "leser"]
        (guest,) = guests(db)
        assert client.delete(f"/api/admin/users/{guest['id']}").status_code == 404
        client.post("/api/logout")
        assert client.get("/api/me").json()["role"] == "guest"
        assert series(client)["books"][0]["page"] == 1
        # Als Browser-Profil kann sich niemand anmelden.
        body = {"username": guest["username"], "password": ""}
        assert client.post("/api/login", json=body).status_code == 401


def test_old_profiles_expire(app, db):
    old = auth.create_guest(db, "")
    auth.create_session(db, 1, "", 0)  # Anmeldungen räumen Profile nicht weg
    assert auth.find_session(db, old, auth.GUEST_AGE)
    with db:
        db.execute("UPDATE users SET created_at = 0 WHERE guest")
        db.execute("UPDATE sessions SET last_seen = 0 WHERE user_id != 1")
    auth.create_guest(db, "")
    assert len(guests(db)) == 1


def test_untrusted_proxy_is_reported(admin):
    def status(headers):
        return admin.get("/api/admin/scan", headers=headers).json()["untrusted_proxy"]

    assert status({}) is None
    assert status({"X-Forwarded-For": "10.0.0.5"}) == "testclient"
    # Bei vertrauten Proxys hat uvicorn die Adresse des Besuchers schon übernommen.
    assert status({"X-Forwarded-For": "testclient"}) is None


def test_admin_routes_reject_readers(reader):
    assert reader.get("/api/admin/users").status_code == 403
    assert reader.post("/api/admin/scan").status_code == 403
    new = {"username": "x", "password": "langgenug"}
    assert reader.post("/api/admin/users", json=new).status_code == 403


def test_csrf_header_required(app):
    response = TestClient(app).post("/api/login", json={"username": "chef", "password": "x"})
    assert response.status_code == 403


def test_login_limit(app):
    client = TestClient(app, headers=HEADERS)
    codes = [
        client.post("/api/login", json={"username": "chef", "password": "falsch"}).status_code
        for _ in range(11)
    ]
    assert codes == [401] * 10 + [429]


def test_limiter_expires():
    limiter = LoginLimiter(limit=1, window=0)
    limiter.fail("a")
    assert not limiter.blocked("a")


def test_logout_ends_session(reader):
    token = reader.cookies["yomibako_session"]
    assert reader.post("/api/logout").status_code == 204
    reader.cookies.set("yomibako_session", token)
    assert reader.get("/api/me").json()["role"] == "guest"


def test_password_change_logs_out_other_devices(reader, login):
    other = login("leser", "geheim-456")
    wrong = {"current": "falsch", "new": "neues-passwort"}
    assert reader.put("/api/me/password", json=wrong).status_code == 400
    short = {"current": "geheim-456", "new": "kurz"}
    assert reader.put("/api/me/password", json=short).status_code == 400
    good = {"current": "geheim-456", "new": "neues-passwort"}
    assert reader.put("/api/me/password", json=good).status_code == 204
    assert reader.get("/api/me").status_code == 200
    assert other.get("/api/me").json()["role"] == "guest"
    login("leser", "neues-passwort")


def test_pages_and_cover(reader):
    book = series(reader)["books"][0]
    detail = reader.get(f"/api/books/{book['id']}").json()
    assert detail["dimensions"] == [[60, 90]] * 3
    assert detail["previous"] is None and detail["next"]["title"] == "Band 2"
    page = reader.get(f"/api/books/{book['id']}/pages/2")
    assert page.headers["content-type"] == "image/jpeg"
    assert "immutable" in page.headers["cache-control"]
    assert reader.get(f"/api/books/{book['id']}/pages/3").status_code == 404
    cover = reader.get(f"/api/books/{book['id']}/cover")
    assert Image.open(io.BytesIO(cover.content)).format == "WEBP"


def test_progress_is_per_user(admin, reader):
    book = series(reader)["books"][0]
    reader.put(f"/api/books/{book['id']}/progress", json={"page": 1})
    assert series(reader)["books"][0]["page"] == 1
    assert series(admin)["books"][0]["page"] is None
    assert [b["id"] for b in reader.get("/api/home").json()["reading"]] == [book["id"]]
    assert admin.get("/api/home").json()["reading"] == []


def test_late_progress_never_beats_newer(reader):
    book = series(reader)["books"][0]
    url = f"/api/books/{book['id']}"
    assert reader.put(f"{url}/progress", json={"page": 1, "age": 3600}).status_code == 204
    assert reader.get(url).json()["page"] == 1
    reader.put(f"{url}/progress", json={"page": 0, "age": 60})
    assert reader.get(url).json()["page"] == 0
    # Vor zwei Stunden offline zu Ende gelesen: gelesen ja, Seite nein.
    reader.put(f"{url}/progress", json={"page": 2, "age": 7200})
    detail = reader.get(url).json()
    assert (detail["page"], detail["completed"]) == (0, True)


def test_app_files(app):
    with TestClient(app) as client:
        manifest = client.get("/manifest.webmanifest")
        assert manifest.headers["content-type"].startswith("application/manifest+json")
        for icon in manifest.json()["icons"]:
            data = Image.open(io.BytesIO(client.get(icon["src"]).content))
            assert f"{data.width}x{data.height}" == icon["sizes"]
        worker = client.get("/sw.js")
        assert "javascript" in worker.headers["content-type"]
        assert worker.headers["cache-control"] == "no-cache"


def test_new_volume_in_a_started_series(admin, reader, library, db):
    item = series(reader)
    assert not any(b["fresh"] for b in item["books"])
    url = f"/api/books/{item['books'][0]['id']}/progress"
    reader.put(url, json={"page": 1})

    def state(client):
        books = client.get(f"/api/series/{item['id']}").json()["books"]
        listed = next(s for s in client.get("/api/series").json() if s["id"] == item["id"])
        return [b["title"] for b in books if b["fresh"]], listed["fresh"]

    # Was schon beim Beginnen da war, ist nicht neu.
    assert state(reader) == ([], 0)
    make_cbz(library.media_dir / "Testserie" / "Band 11.cbz")
    make_cbz(library.media_dir / "Testserie" / "Band 12.cbz")
    scan(db, library.media_dir)
    reader.put(url, json={"page": 2})  # Weiterlesen ändert daran nichts
    assert state(reader) == (["Band 11", "Band 12"], 2)
    assert state(admin) == ([], 0)  # hat die Serie nicht angefangen
    assert state(TestClient(admin.app, headers=HEADERS)) == ([], 0)

    book = reader.get(f"/api/series/{item['id']}").json()["books"][3]
    reader.put(f"/api/books/{book['id']}/progress", json={"page": 0})
    assert state(reader) == (["Band 12"], 1)
    with db:
        db.execute("UPDATE books SET added_at = added_at - 31 * 86400")
        db.execute("UPDATE progress SET started_at = started_at - 40 * 86400")
    assert state(reader) == ([], 0)


def test_local_copy_is_not_new(reader, admin, library):
    item = series(reader)
    reader.put(f"/api/books/{item['books'][0]['id']}/progress", json={"page": 1})
    copy = library.upload_dir / "Testserie" / "Band 2.cbz"
    make_cbz(copy)
    admin.app.state.scanner.scan_local()
    books = reader.get(f"/api/series/{item['id']}").json()["books"]
    assert len(books) == 3 and not any(b["fresh"] for b in books)


def test_hidden_until_opened_again(admin, reader):
    book = series(reader)["books"][0]
    url = f"/api/books/{book['id']}"
    for client in (admin, reader):
        client.put(f"{url}/progress", json={"page": 1})
    assert reader.put(f"{url}/hide").status_code == 204
    assert reader.get("/api/home").json()["reading"] == []
    assert reader.get("/api/home").json()["up_next"] == []
    assert series(reader)["books"][0]["page"] == 1
    assert len(admin.get("/api/home").json()["reading"]) == 1
    reader.put(f"{url}/progress", json={"page": 1})
    assert len(reader.get("/api/home").json()["reading"]) == 1


def test_finished_book_leads_to_next(reader):
    first, second, _ = series(reader)["books"]
    reader.put(f"/api/books/{first['id']}/progress", json={"page": 2})
    home = reader.get("/api/home").json()
    assert home["reading"] == []
    assert [b["id"] for b in home["up_next"]] == [second["id"]]
    # Zurückblättern macht ein beendetes Buch nicht wieder ungelesen.
    reader.put(f"/api/books/{first['id']}/progress", json={"page": 0})
    assert series(reader)["books"][0]["completed"]
    # Sobald das nächste Buch begonnen ist, steht es nur unter „Weiterlesen“.
    reader.put(f"/api/books/{second['id']}/progress", json={"page": 0})
    home = reader.get("/api/home").json()
    assert [b["id"] for b in home["reading"]] == [second["id"]]
    assert home["up_next"] == []


def test_mark_series_and_filters(reader):
    item = series(reader)
    url = f"/api/series/{item['id']}/read"
    count = lambda status: len(reader.get("/api/series", params={"status": status}).json())  # noqa: E731
    assert [count(s) for s in ("all", "unread", "reading", "read")] == [2, 2, 0, 0]
    reader.put(url, json={"completed": True})
    assert [count(s) for s in ("all", "unread", "reading", "read")] == [2, 1, 0, 1]
    reader.put(url, json={"completed": False})
    assert [count(s) for s in ("all", "unread", "reading", "read")] == [2, 2, 0, 0]


@pytest.mark.parametrize("query,hits", [("TEST", 1), ("%", 0), ("_", 0), ("", 2), ("\\", 0)])
def test_search(reader, query, hits):
    assert len(reader.get("/api/series", params={"q": query}).json()) == hits


def test_settings_per_series_and_user(admin, reader):
    item = series(reader)
    settings = {"mode": "webtoon", "direction": "ltr", "fit": "width", "crop": True}
    reader.put(f"/api/series/{item['id']}/settings", json=settings)
    url = f"/api/books/{item['books'][1]['id']}"
    assert reader.get(url).json()["settings"] == settings
    assert admin.get(url).json()["settings"] is None


def test_shifted_pages_per_book_and_user(admin, reader):
    first, second, _ = series(reader)["books"]
    url = f"/api/books/{first['id']}"
    assert reader.get(url).json()["solo"] == []
    assert reader.put(f"{url}/solo", json={"pages": [2, 1, 1]}).status_code == 204
    assert reader.get(url).json()["solo"] == [1, 2]
    assert admin.get(url).json()["solo"] == []
    assert reader.get(f"/api/books/{second['id']}").json()["solo"] == []
    assert reader.put(f"{url}/solo", json={"pages": [-1]}).status_code == 422


def test_thumbnail(reader):
    book = series(reader)["books"][0]
    response = reader.get(f"/api/books/{book['id']}/thumbs/2")
    assert Image.open(io.BytesIO(response.content)).format == "WEBP"
    assert "immutable" in response.headers["cache-control"]
    assert reader.get(f"/api/books/{book['id']}/thumbs/3").status_code == 404


def test_bookmarks_are_private(admin, reader):
    book = series(reader)["books"][0]
    body = {"book_id": book["id"], "page": 1, "note": "Tolle Szene"}
    mark = reader.post("/api/bookmarks", json=body).json()
    assert reader.get("/api/bookmarks").json()[0]["note"] == "Tolle Szene"
    assert admin.get("/api/bookmarks").json() == []
    url = f"/api/bookmarks/{mark['id']}"
    assert admin.patch(url, json={"note": "x"}).status_code == 404
    admin.delete(url)
    assert len(reader.get("/api/bookmarks").json()) == 1
    reader.patch(url, json={"note": "neu"})
    assert reader.get("/api/bookmarks").json()[0]["note"] == "neu"
    reader.delete(url)
    assert reader.get("/api/bookmarks").json() == []
    assert reader.post("/api/bookmarks", json={**body, "page": 99}).status_code == 404


def test_user_management(admin, login):
    new = {"username": "Neu", "password": "langgenug"}
    user_id = admin.post("/api/admin/users", json=new).json()["id"]
    assert admin.post("/api/admin/users", json={**new, "username": "neu"}).status_code == 400
    client = login("neu", "langgenug")
    admin.patch(f"/api/admin/users/{user_id}", json={"password": "ganz-anders"})
    assert client.get("/api/me").json()["role"] == "guest"
    client = login("neu", "ganz-anders")
    assert admin.delete(f"/api/admin/users/{user_id}").status_code == 204
    assert client.get("/api/me").json()["role"] == "guest"
    me = admin.get("/api/me").json()["id"]
    assert admin.delete(f"/api/admin/users/{me}").status_code == 400


def test_renamed_pages_are_readable_before_the_next_scan(reader, library):
    path = library.media_dir / "Testserie" / "Band 2.cbz"
    series = reader.get("/api/series").json()
    series_id = next(s["id"] for s in series if s["title"] == "Testserie")
    books = reader.get(f"/api/series/{series_id}").json()["books"]
    book = next(b["id"] for b in books if b["title"] == "Band 2")

    make_cbz(path, names=[f"Band 2 - {n:03}.jpg" for n in (1, 2, 3)])
    for url in ("pages/2", "thumbs/1", "cover"):
        response = reader.get(f"/api/books/{book}/{url}")
        assert response.status_code == 200, (url, response.text)
    dimensions = reader.get(f"/api/books/{book}").json()["dimensions"]
    assert len(dimensions) == 3 and [0, 0] not in dimensions

    # Andere Seitenzahl: Dann ist unklar, welche Seite gemeint war.
    make_cbz(path, names=["x1.jpg", "x2.jpg"])
    assert reader.get(f"/api/books/{book}/pages/0").status_code == 422
