import io
import sys
import threading
from pathlib import Path

import pytest
from conftest import HEADERS
from fastapi.testclient import TestClient
from PIL import Image

from yomibako.anilist import AniList, AniListError, convert, plain

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from fake_anilist import make_server, media  # noqa: E402

URL = "/api/admin/metadata"


@pytest.fixture
def server():
    server = make_server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(admin, server):
    admin.app.state.anilist = AniList(f"http://127.0.0.1:{server.server_port}")
    return admin


def series_id(client, title="Testserie"):
    return next(s["id"] for s in client.get("/api/series").json() if s["title"] == title)


def test_nothing_is_sent_until_switched_on(client, server):
    number = series_id(client)
    assert client.get(URL).json()["enabled"] is False
    assert client.get(f"{URL}/{number}/search?q=x").status_code == 409
    assert client.put(f"{URL}/{number}", json={"anilist_id": 11}).status_code == 409
    assert client.get(f"{URL}/covers/11").status_code == 409
    assert server.asked == []


def test_match_and_remove(client, server, app):
    client.put(URL, json={"enabled": True})
    number = series_id(client)
    assert {s["title"] for s in client.get(URL).json()["open"]} == {"Testserie", "Einzelband"}
    found = client.get(f"{URL}/{number}/search?q=Blume").json()
    assert [f["title"] for f in found] == ["Blume", "Blume Gaiden"]
    assert [f["adult"] for f in found] == [False, True]
    preview = client.get(f"{URL}/covers/11")
    assert Image.open(io.BytesIO(preview.content)).width == 200
    body = {"anilist_id": 11, "cover": True}
    assert client.put(f"{URL}/{number}", json=body).status_code == 204
    # Nur der Suchbegriff ging hinaus, und das Übernehmen kostet keine weitere Abfrage.
    assert server.asked == [{"search": "Blume"}]

    guest = TestClient(app, headers=HEADERS)
    detail = guest.get(f"/api/series/{number}").json()
    assert detail["title"] == "Testserie"  # der Ordnername bleibt
    assert detail["writer"] == "Aki Beispiel"
    assert detail["summary"] == "Erste Zeile.\n\nKursiv & mehr."
    assert detail["info"]["genres"] == ["Komödie", "Drama"]
    assert detail["info"]["url"] == "https://anilist.co/manga/11"
    assert detail["art"] == 11
    cover = guest.get(f"/api/series/{number}/cover")
    assert Image.open(io.BytesIO(cover.content)).getpixel((9, 9))[2] > 100
    # Auch der andere Titel und der Autor sind auffindbar.
    for query in ("blume rom", "beispiel"):
        assert [s["id"] for s in guest.get(f"/api/series?q={query}").json()] == [number]

    client.delete(f"{URL}/{number}")
    detail = guest.get(f"/api/series/{number}").json()
    assert (detail["art"], detail["summary"], detail["info"]) == (None, "", {})
    client.put(f"{URL}/{number}", json={"anilist_id": None})
    assert [s["title"] for s in client.get(URL).json()["open"]] == ["Einzelband"]


def test_choose_where_covers_come_from(client, server, reader):
    client.put(URL, json={"enabled": True})
    number = series_id(client)

    def art():
        listed = next(s["art"] for s in reader.get("/api/series").json() if s["id"] == number)
        assert listed == reader.get(f"/api/series/{number}").json()["art"]
        return listed

    assert client.get(URL).json()["covers"] == "anilist"
    client.put(f"{URL}/{number}", json={"anilist_id": 11, "cover": True})
    assert art() == 11
    assert client.put(f"{URL}/covers", json={"source": "book"}).status_code == 204
    assert client.get(URL).json()["covers"] == "book" and art() is None
    # Auch später Zugeordnetes lässt sich zurückstellen, ohne neu zuzuordnen.
    client.put(f"{URL}/{number}", json={"anilist_id": 5, "cover": True})
    assert art() is None
    image = io.BytesIO()
    Image.new("RGB", (40, 60), "red").save(image, "PNG")
    client.put(f"/api/admin/series/{number}/cover", content=image.getvalue())
    assert art().startswith("eigen-")
    client.delete(f"/api/admin/series/{number}/cover")
    client.put(f"{URL}/covers", json={"source": "anilist"})
    assert art() == 5
    assert client.put(f"{URL}/covers", json={"source": "x"}).status_code == 422
    assert reader.put(f"{URL}/covers", json={"source": "book"}).status_code == 403


def test_cover_falls_back_to_the_book(client, server):
    client.put(URL, json={"enabled": True})
    number = series_id(client)
    client.put(f"{URL}/{number}", json={"anilist_id": 5, "cover": True})
    client.app.state.anilist.picture = lambda url: b"kaputt"
    response = client.get(f"/api/series/{number}/cover")
    assert response.status_code == 200 and "immutable" not in response.headers["cache-control"]


def test_locked_series_are_never_searched(client, server, reader):
    client.put(URL, json={"enabled": True})
    number = series_id(client)
    client.put(f"{URL}/{number}", json={"anilist_id": 5, "cover": True})
    client.post("/api/admin/locks", json={"path": "Testserie"})
    server.asked.clear()
    assert client.get(f"{URL}/{number}/search?q=x").status_code == 409
    assert client.put(f"{URL}/{number}", json={"anilist_id": 11}).status_code == 409
    client.delete(f"{URL}/{number}")
    assert [s["title"] for s in client.get(URL).json()["open"]] == ["Einzelband"]
    assert server.asked == []


def test_locked_series_stay_hidden(client, reader):
    client.put(URL, json={"enabled": True})
    number = series_id(client)
    client.put(f"{URL}/{number}", json={"anilist_id": 5, "cover": True})
    client.post("/api/admin/locks", json={"path": "Testserie"})
    assert reader.get(f"/api/series/{number}/cover").status_code == 404
    assert reader.get("/api/series?q=beispiel").json() == []


def test_errors(client, server):
    client.put(URL, json={"enabled": True})
    number = series_id(client)
    assert client.get(f"{URL}/{number}/search?q=nichts").json() == []
    for query in ("zu viel", "danach"):  # hält sich an die Pause
        response = client.get(f"{URL}/{number}/search?q={query}")
        assert response.status_code == 429 and "30 s" in response.json()["detail"]
    assert server.asked[-1] == {"search": "zu viel"}
    client.app.state.anilist = AniList("http://127.0.0.1:9")
    response = client.get(f"{URL}/{number}/search?q=x")
    assert response.status_code == 502 and "nicht erreichbar" in response.json()["detail"]


def test_covers_only_from_anilist():
    for url in ("http://192.168.1.1/", "https://anilist.co.example.com/x", "file:///etc/passwd"):
        with pytest.raises(AniListError, match="Unbekannte Adresse"):
            AniList("https://graphql.anilist.co").picture(url)


def test_sparse_answers():
    empty = dict.fromkeys(media(1, "x", ""), None) | {"id": 3}
    assert convert(empty)["title"] == "Ohne Titel"
    assert plain("a < b<br/>c") == "a < b\nc"
