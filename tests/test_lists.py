from conftest import HEADERS, make_cbz
from fastapi.testclient import TestClient


def books(client, title="Testserie"):
    number = next(s["id"] for s in client.get("/api/series").json() if s["title"] == title)
    return number, [b["id"] for b in client.get(f"/api/series/{number}").json()["books"]]


def content(client, number):
    return [b["id"] for b in client.get(f"/api/lists/{number}").json()["books"]]


def test_favorites_are_personal(admin, reader):
    number, _ = books(reader)
    url = f"/api/series/{number}/favorite"
    assert reader.put(url).status_code == reader.put(url).status_code == 204
    assert [s["id"] for s in reader.get("/api/series?status=favorites").json()] == [number]
    assert reader.get(f"/api/series/{number}").json()["favorite"]
    assert admin.get("/api/series?status=favorites").json() == []
    reader.delete(url)
    assert reader.get("/api/series?status=favorites").json() == []
    assert reader.put("/api/series/999/favorite").status_code == 404


def test_list_and_its_order(admin, reader):
    series, (one, two, ten) = books(reader)
    _, (single,) = books(reader, "Einzelband")
    number = reader.post("/api/lists", json={"name": " Sommer "}).json()["id"]
    url = f"/api/lists/{number}"
    assert reader.post(f"{url}/books", json={"book_id": single}).json() == {"added": 1}
    assert reader.post(f"{url}/books", json={"series_id": series}).json() == {"added": 3}
    assert reader.post(f"{url}/books", json={"series_id": series}).json() == {"added": 0}
    assert content(reader, number) == [single, one, two, ten]
    reader.put(f"{url}/books", json={"ids": [ten, 999, one]})  # der Rest folgt dahinter
    assert content(reader, number) == [ten, one, single, two]

    around = reader.get(f"/api/books/{one}?list={number}").json()
    assert (around["previous"]["id"], around["next"]["id"]) == (ten, single)
    assert reader.get(f"/api/books/{two}?list={number}").json()["next"] is None
    # Ohne oder mit fremder Liste gilt die Serie.
    assert reader.get(f"/api/books/{one}").json()["next"]["id"] == two
    assert admin.get(f"/api/books/{one}?list={number}").json()["next"]["id"] == two

    reader.put(f"/api/books/{ten}/read", json={"completed": True})
    assert reader.get("/api/lists").json() == [
        {"id": number, "name": "Sommer", "book_count": 4, "read_count": 1}
    ]
    reader.delete(f"{url}/books/{one}")
    reader.patch(url, json={"name": "Winter"})
    assert content(reader, number) == [ten, single, two]
    assert reader.post("/api/lists", json={"name": "  "}).status_code == 400

    for method in ("get", "patch"):
        extra = {"json": {"name": "x"}} if method == "patch" else {}
        assert getattr(admin, method)(url, **extra).status_code == 404
    assert admin.post(f"{url}/books", json={"book_id": one}).status_code == 404
    admin.delete(url)
    assert reader.get(url).json()["name"] == "Winter"

    admin.post("/api/admin/locks", json={"path": "Testserie"})
    assert content(reader, number) == [single]
    assert reader.get("/api/lists").json()[0]["book_count"] == 1
    reader.delete(url)
    assert reader.get("/api/lists").json() == []


def test_guest_lists_move_into_the_account(app, admin):
    guest = TestClient(app, headers=HEADERS)
    guest.post("/api/profile")
    series, (one, *_) = books(guest)
    guest.put(f"/api/series/{series}/favorite")
    number = guest.post("/api/lists", json={"name": "Gast"}).json()["id"]
    guest.post(f"/api/lists/{number}/books", json={"book_id": one})
    assert guest.get("/api/me").json()["browser"]["lists"] == 1
    guest.post("/api/login", json={"username": "chef", "password": "geheim-123"})
    guest.post("/api/me/take-over")
    assert content(admin, number) == [one]
    assert admin.get(f"/api/series/{series}").json()["favorite"]


def test_list_follows_the_local_copy(admin, library):
    _, (one, two, _) = books(admin)
    number = admin.post("/api/lists", json={"name": "L"}).json()["id"]
    for book in (one, two):
        admin.post(f"/api/lists/{number}/books", json={"book_id": book})
    copy = library.upload_dir / "Testserie" / "Band 1.cbz"
    make_cbz(copy)
    admin.app.state.scanner.scan_local()
    first, second = content(admin, number)
    assert first != one and second == two
    copy.unlink()
    admin.app.state.scanner.scan_local()
    assert content(admin, number) == [one, two]


def test_hidden_series(admin, reader):
    number, (one, two, _) = books(reader)
    _, (single,) = books(reader, "Einzelband")
    titles = lambda client, query="": [  # noqa: E731
        s["title"] for s in client.get(f"/api/series?{query}").json()
    ]
    reader.put(f"/api/books/{one}/read", json={"completed": True})
    assert [b["id"] for b in reader.get("/api/home").json()["up_next"]] == [two]
    assert reader.put(f"/api/series/{number}/hidden").status_code == 204
    home = reader.get("/api/home").json()
    assert home["up_next"] == [] and not home["empty"]
    assert [s["title"] for s in home["new_series"]] == ["Einzelband"]
    assert titles(reader) == ["Einzelband"] and titles(reader, "q=test") == []
    assert titles(reader, "status=hidden") == ["Testserie"]
    assert titles(admin) == ["Einzelband", "Testserie"]
    assert reader.get(f"/api/series/{number}").json()["hidden"]

    reader.put(f"/api/books/{two}/progress", json={"page": 1})
    assert reader.get("/api/home").json()["reading"] == []
    reader.delete(f"/api/series/{number}/hidden")
    assert [b["id"] for b in reader.get("/api/home").json()["reading"]] == [two]
    assert reader.put("/api/series/999/hidden").status_code == 404
    assert single
