import json
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from yomibako import comics
from yomibako.comics import ComicError
from yomibako.comicvine import ComicVine

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from fake_comicvine import make_server, picture  # noqa: E402

ALL = "/api/admin/comics"
URL = f"{ALL}/comicvine"


@pytest.fixture
def server():
    server = make_server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def comic(path, cover):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for n in range(3):
            archive.writestr(f"{n}.png", picture(cover if n == 0 else 900 + n))


@pytest.fixture
def client(config, server, app_client):
    folder = config.media_dir / "Comics" / "Nachtfalke"
    for n in (1, 2, 11):
        comic(folder / f"Nachtfalke {n:03}.cbz", 100 + n)
    comic(folder / "Nachtfalke 003.cbz", 777)  # anderes Cover
    comic(config.media_dir / "Manga" / "Blume" / "Blume 1.cbz", 5)
    client = app_client()
    client.app.state.comics["comicvine"] = ComicVine(
        f"http://127.0.0.1:{server.server_port}", spacing=0
    )
    return client


@pytest.fixture
def series(client):
    assert client.put(URL, json={"key": " richtig "}).status_code == 204
    return next(s["id"] for s in client.get("/api/series").json() if s["comic"])


def test_key_is_checked_and_never_shown(client, server):
    assert client.get(ALL).json() == {"sources": [], "gcd_account": False, "open": []}
    assert client.get(f"{URL}/1/search?q=x").status_code == 409
    assert server.asked == []
    answer = client.put(URL, json={"key": "falsch"})
    assert answer.status_code == 400 and "falsch" not in answer.text
    client.put(URL, json={"key": "richtig"})
    assert client.put(URL, json={"key": "falsch"}).status_code == 400
    shown = client.get(ALL)
    assert shown.json()["sources"] == ["comicvine"] and "richtig" not in shown.text
    # Nur Comics, und die stehen dann nicht mehr bei AniList an.
    assert [s["title"] for s in shown.json()["open"]] == ["Nachtfalke"]
    assert [s["title"] for s in client.get("/api/admin/metadata").json()["open"]] == ["Blume"]
    client.put(URL, json={"key": ""})
    assert client.get(ALL).json()["sources"] == []


def test_guess_compare_and_take_over(client, series, server):
    assert client.get(f"{URL}/{series}/guess").json() == {"volume_id": 1}
    found = client.get(f"{URL}/{series}/volumes/1").json()
    assert len(found["issues"]) == 12  # über zwei Seiten geholt
    books = {b["id"]: b for b in client.get(f"/api/series/{series}").json()["books"]}
    pairs = {books[p["book_id"]]["title"]: p for p in found["pairs"]}
    assert {t: p["issue_id"] for t, p in pairs.items()} == {
        "Nachtfalke 001": 101,
        "Nachtfalke 002": 102,
        "Nachtfalke 003": 103,
        "Nachtfalke 011": 111,
    }
    matches = [
        client.get(f"{URL}/compare/{p['book_id']}/{p['issue_id']}").json()["matches"]
        for p in found["pairs"]
    ]
    assert matches == [True, True, False, True]

    first = pairs["Nachtfalke 001"]
    answer = client.put(f"{URL}/books/{first['book_id']}", json={"issue_id": first["issue_id"]})
    assert answer.status_code == 204
    assert client.get(f"/api/books/{first['book_id']}/info").json() == {
        "series": "Nachtfalke",
        "number": "1",
        "title": "Folge 1",
        "volume": "2016",
        "count": "12",
        "publisher": "Beispielverlag",
        "summary": "What happens & why.",
        "web": "https://comicvine.gamespot.com/x/4000-101/",
        "year": "2016",
        "month": "1",
        "writer": "Kim Beispiel Jr.",
        "cover_artist": "Kim Beispiel Jr.",
        "penciller": "Alex Muster",
        "inker": "Alex Muster",
        "characters": "Falke, Eule",
    }
    client.put(f"{URL}/{series}", json={"volume_id": 1})
    detail = client.get(f"/api/series/{series}").json()
    assert detail["summary"] == "A falcon at night.\n\nSecond line."
    assert detail["info"]["publisher"] == "Beispielverlag" and detail["comicvine_id"] == 1
    assert detail["books"][0]["title"] == "Nr. 1: Folge 1"
    assert detail["gaps"] == {"numbers": [[4, 10]]}
    assert client.get(ALL).json()["open"] == []
    assert client.get("/api/series?q=night falcon").json()[0]["id"] == series

    # Auch diese Beschreibung lässt sich übersetzen.
    (missing,) = client.get("/api/admin/metadata/untranslated").json()
    assert missing["source"] == -1
    body = {"source": -1, "text": "Ein Falke."}
    client.put(f"/api/admin/metadata/{series}/translation", json=body)
    assert client.get(f"/api/series/{series}").json()["summary_de"] == "Ein Falke."

    client.delete(f"{ALL}/{series}")
    assert [s["id"] for s in client.get(ALL).json()["open"]] == [series]
    asked = json.dumps(server.asked)
    assert "richtig" not in asked and "cbz" not in asked


def test_nothing_fits(client, series):
    assert client.get(f"{URL}/{series}/search?q=nichts").json() == []
    client.post(f"{ALL}/{series}/skip")
    assert client.get(ALL).json()["open"] == []
    assert client.get(f"/api/series/{series}").json()["info"] == {}
    client.delete(f"{ALL}/{series}")
    assert len(client.get(ALL).json()["open"]) == 1


def test_locked_series_are_never_searched(client, series, server):
    client.post("/api/admin/locks", json={"path": "Comics/Nachtfalke"})
    server.asked.clear()
    for path in ("search?q=x", "volumes/1", "guess"):
        assert client.get(f"{URL}/{series}/{path}").status_code == 409
    assert client.put(f"{URL}/{series}", json={"volume_id": 1}).status_code == 409
    book = client.get(f"/api/series/{series}").json()["books"][0]["id"]
    assert client.put(f"{URL}/books/{book}", json={"issue_id": 101}).status_code == 409
    assert server.asked == [] and client.get(ALL).json()["open"] == []


def test_answers_are_kept_and_errors_hide_the_key(server):
    client = ComicVine(f"http://127.0.0.1:{server.server_port}", spacing=0)
    client.search("richtig", "Nachtfalke")
    client.search("richtig", "Nachtfalke")
    assert len(server.asked) == 1
    with pytest.raises(ComicError, match="aufgebraucht"):
        client.search("richtig", "zu viel")
    with pytest.raises(ComicError) as caught:
        ComicVine("http://127.0.0.1:9", spacing=0).search("geheim", "x")
    assert "geheim" not in str(caught.value) and caught.value.__cause__ is None
    client._pictures["v9"] = "http://169.254.169.254/x.png"
    with pytest.raises(ComicError, match="Unbekannte Adresse"):
        client.picture("v9")


def test_candidates():
    def volume(number, title, year):
        return {"id": number, "title": title, "year": year, "aliases": []}

    volumes = [
        volume(1, "Batman", 1940),
        volume(2, "The Batman", 2016),
        volume(3, "Batman: Year One", 2005),
        volume(4, "Batman", 2030),
    ]
    found = [v["id"] for v in comics.candidates("Batman", 2017, volumes)]
    assert found == [1, 2]
    assert [v["id"] for v in comics.candidates("Batman (2016)", None, volumes)] == [2]
    assert comics.similar("Spider-Man", "Spider Man") == 1


def test_clear_winner():
    assert comics.clear_winner([(1, 3), (2, 20)]) == 1
    assert comics.clear_winner([(1, 3), (2, 5)]) is None
    assert comics.clear_winner([(1, 30)]) is None
    assert comics.clear_winner([]) is None
