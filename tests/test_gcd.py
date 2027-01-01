import sys
import threading
import zipfile
from pathlib import Path

import pytest

from yomibako.comics import ComicError
from yomibako.gcd import Gcd, listed, people

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from fake_comicvine import picture  # noqa: E402
from fake_gcd import make_server  # noqa: E402

ALL = "/api/admin/comics"
URL = f"{ALL}/gcd"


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
        archive.writestr("0.png", picture(cover))
        archive.writestr("1.png", picture(cover + 3000))


@pytest.fixture
def client(config, server, app_client):
    for n in (1, 2, 210):
        comic(config.media_dir / "Comics" / "Nachtfalke" / f"Nachtfalke {n:03}.cbz", 100 + n)
    comic(config.media_dir / "Comics" / "Der Einzelband" / "Der Einzelband.cbz", 101)
    client = app_client()
    client.app.state.comics["gcd"] = Gcd(f"http://127.0.0.1:{server.server_port}", spacing=0)
    return client


def find(client, title):
    return next(s["id"] for s in client.get("/api/series").json() if s["title"] == title)


def test_account_is_optional_and_never_shown(client, server):
    number = find(client, "Nachtfalke")
    assert client.get(f"{URL}/{number}/search?q=x").status_code == 409
    client.put(URL, json={"enabled": True})
    shown = client.get(ALL).json()
    assert (shown["sources"], shown["gcd_account"], len(shown["open"])) == (["gcd"], False, 2)
    client.get(f"{URL}/{number}/search?q=x")
    assert server.asked[-1][2] is None

    wrong = {"enabled": True, "username": "ich", "password": "geheim"}
    answer = client.put(URL, json=wrong)
    assert answer.status_code == 400
    assert answer.json()["detail"] == "Benutzername oder Passwort ist falsch."
    assert client.get(ALL).json()["sources"] == ["gcd"]
    client.put(URL, json=wrong | {"password": "richtig"})
    shown = client.get(ALL)
    assert shown.json()["gcd_account"] and "fake-token" not in shown.text
    client.get(f"{URL}/{number}/search?q=x")
    assert server.asked[-1][2] == "Token fake-token"
    client.put(URL, json={"enabled": False})
    assert client.get(ALL).json() == {"sources": [], "gcd_account": False, "open": []}


def test_match_a_german_series(client, server):
    client.put(URL, json={"enabled": True})
    number = find(client, "Nachtfalke")
    found = client.get(f"{URL}/{number}/search?q=Nachtfalke (2016)&language=de").json()
    assert [v["id"] for v in found] == [1, 2, 4] and found[1]["notes"] == "2. Auflage"
    assert server.asked[-1][1]["search"] == "Nachtfalke"
    # Ohne Sprache gibt es zwei Reihen mit demselben Cover: nicht eindeutig.
    assert client.get(f"{URL}/{number}/guess").json() == {"volume_id": None}
    assert client.get(f"{URL}/{number}/guess?language=de").json() == {"volume_id": 1}
    assert client.get(f"{URL}/{number}/guess?language=quatsch").status_code == 422

    compared = client.get(f"{URL}/{number}/volumes/1").json()
    assert len(compared["issues"]) == 250  # zwei Seiten
    pairs = compared["pairs"]
    assert [(p["issue_id"], p["done"]) for p in pairs] == [
        (1001, False),
        (1002, False),
        (1210, False),
    ]
    book = pairs[0]["book_id"]
    url = f"{URL}/compare/{book}"
    assert client.get(f"{url}/1001").json()["matches"] is True
    assert client.get(f"{url}/1002").json()["matches"] is False

    assert client.put(f"{URL}/books/{book}", json={"issue_id": 1001}).status_code == 204
    assert client.get(f"/api/books/{book}/info").json() == {
        "series": "Nachtfalke",
        "number": "1",
        "title": "Folge 1",
        "volume": "2016",
        "year": "2016",
        "month": "3",
        "publisher": "Beispielverlag",
        "language": "de",
        "editor": "Kim Beispiel",
        "cover_artist": "Alex Muster",
        "writer": "Kim Beispiel, Robin Test Jr.",
        "penciller": "Alex Muster",
        "genre": "superhero, animal",
        "characters": "Falke, Eule",
        "summary": "Der Flug: Es wird Nacht.\nDie Landung",
        "web": "https://www.comics.org/issue/1001/",
    }
    # Nach einem Abbruch geht es dort weiter.
    again = client.get(f"{URL}/{number}/volumes/1").json()["pairs"]
    assert [p["done"] for p in again] == [True, False, False]

    client.put(f"{URL}/{number}", json={"volume_id": 1})
    detail = client.get(f"/api/series/{number}").json()
    assert detail["gcd_id"] == 1 and detail["info"]["source"] == "Grand Comics Database"
    assert detail["info"]["url"] == "https://www.comics.org/series/1/"
    assert [s["title"] for s in client.get(ALL).json()["open"]] == ["Der Einzelband"]
    assert client.get("/api/admin/metadata/untranslated").json() == []


def test_single_volume_without_number(client):
    client.put(URL, json={"enabled": True})
    number = find(client, "Der Einzelband")
    (pair,) = client.get(f"{URL}/{number}/volumes/4").json()["pairs"]
    assert pair["issue_id"] == 4001
    client.put(f"{URL}/books/{pair['book_id']}", json={"issue_id": 4001})
    assert "number" not in client.get(f"/api/books/{pair['book_id']}/info").json()


def test_comics_outside_comic_folders_read_left_to_right(config, server, app_client):
    comic(config.media_dir / "Nachtfalke" / "Nachtfalke 001.cbz", 101)
    client = app_client()
    client.app.state.comics["gcd"] = Gcd(f"http://127.0.0.1:{server.server_port}", spacing=0)
    client.put(URL, json={"enabled": True})
    number = find(client, "Nachtfalke")
    client.put(f"{URL}/{number}", json={"volume_id": 1})
    assert next(s for s in client.get("/api/series").json() if s["id"] == number)["comic"]


def test_errors(server):
    client = Gcd(f"http://127.0.0.1:{server.server_port}", spacing=0)
    with pytest.raises(ComicError, match="aufgebraucht") as caught:
        client.search("", "zu viel")
    assert caught.value.status == 429
    # Fällt die bewertete Suche aus, hilft die einfache.
    assert client.search("", "kaputt")
    assert server.asked[-1][1]["name"] == "kaputt"
    with pytest.raises(ComicError, match="Nicht gefunden"):
        client._ask("", "gibt/es/nicht/")


def test_credits_and_lists():
    assert people(["Kim (painted)", "?", "typeset", "None", "Kim", "A ?"]) == "Kim, A"
    assert listed(["Batman [Bruce Wayne; Matches]; Joker (villain)", None, ""]) == "Batman, Joker"
