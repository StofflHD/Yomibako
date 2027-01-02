"""Zusammenspiel von NAS und lokalem Ordner."""

import shutil
import threading
import time

import pytest
from conftest import make_cbz

from yomibako import probe, scanner
from yomibako.probe import Probe


@pytest.fixture
def client(config, app_client):
    for n in (1, 2, 3):
        make_cbz(config.media_dir / "Nordwind" / f"Serie v{n}.cbz", pages=n + 2)
    make_cbz(config.media_dir / "Andere.cbz")
    return app_client()


def local(client, config, name, pages):
    path = make_cbz(config.upload_dir / name, pages=pages)
    client.app.state.scanner.scan_local()
    return path


def shelf(client, title="Nordwind"):
    (item,) = [s for s in client.get("/api/series").json() if s["title"] == title]
    return item, client.get(f"/api/series/{item['id']}").json()["books"]


def go_offline(client):
    client.app.state.scanner.probe._look = lambda: False
    client.app.state.scanner.probe._checked = float("-inf")


def test_same_series_is_merged_in_order(client, config):
    before, _ = shelf(client)
    local(client, config, "nordwind/Serie v10.cbz", 4)
    path = local(client, config, "nordwind/Serie v2a.cbz", 9)
    item, books = shelf(client)
    assert item["id"] == before["id"] and item["book_count"] == 5
    titles = ["Serie v1", "Serie v2", "Serie v2a", "Serie v3", "Serie v10"]
    assert [b["title"] for b in books] == titles
    # „Als Nächstes“ und Blättern gehen über die Grenze hinweg.
    detail = client.get(f"/api/books/{books[2]['id']}").json()
    assert (detail["previous"]["id"], detail["next"]["id"]) == (books[1]["id"], books[3]["id"])
    client.put(f"/api/books/{books[1]['id']}/progress", json={"page": 99})
    assert client.get("/api/home").json()["up_next"][0]["id"] == books[2]["id"]
    path.unlink()
    client.app.state.scanner.scan_local()
    assert len(shelf(client)[1]) == 4


def test_same_book_appears_once_and_progress_follows(client, config):
    item, books = shelf(client)
    remote = books[0]["id"]
    client.put(f"/api/books/{remote}/progress", json={"page": 1})
    client.post("/api/bookmarks", json={"book_id": remote, "page": 1})
    client.put(f"/api/books/{remote}/solo", json={"pages": [1]})
    path = local(client, config, "Nordwind/Serie v1.cbz", 3)
    _, books = shelf(client)
    assert len(books) == 3 and books[0]["id"] != remote and books[0]["page"] == 1
    assert [m["book_id"] for m in client.get("/api/bookmarks").json()] == [books[0]["id"]]
    assert len(client.get("/api/home").json()["reading"]) == 1
    assert client.get(f"/api/books/{books[0]['id']}").json()["solo"] == [1]
    client.put(f"/api/books/{books[0]['id']}/progress", json={"page": 2})
    client.put(f"/api/series/{item['id']}/read", json={"completed": True})
    path.unlink()
    client.app.state.scanner.scan_local()
    _, books = shelf(client)
    assert books[0]["id"] == remote and books[0]["completed"]
    assert [m["book_id"] for m in client.get("/api/bookmarks").json()] == [remote]


def test_settings_survive_merging(config, app_client):
    make_cbz(config.upload_dir / "Nordwind" / "9.cbz")
    client = app_client()
    settings = {"mode": "double", "direction": "ltr", "fit": "width", "crop": True}
    client.put(f"/api/series/{shelf(client)[0]['id']}/settings", json=settings)
    make_cbz(config.media_dir / "Nordwind" / "1.cbz")
    client.app.state.scanner._scan_media(False)
    _, books = shelf(client)
    assert client.get(f"/api/books/{books[0]['id']}").json()["settings"] == settings


def test_different_books_are_not_hidden(client, config):
    local(client, config, "Nordwind/Serie v1.cbz", 20)
    assert len(shelf(client)[1]) == 4


def test_offline_books_are_marked(client, config):
    local(client, config, "Nordwind/Serie v4.cbz", 5)
    _, books = shelf(client)
    assert all(b["available"] for b in books)
    assert client.get("/api/admin/scan").json()["media_online"]
    go_offline(client)
    assert not client.get("/api/admin/scan").json()["media_online"]
    item, books = shelf(client)
    assert item["available"]
    assert [b["available"] for b in books] == [False, False, False, True]
    assert not shelf(client, "Andere")[0]["available"]
    assert client.get(f"/api/books/{books[0]['id']}/pages/0").status_code == 503
    assert client.get(f"/api/books/{books[3]['id']}/pages/0").status_code == 200


def test_empty_mountpoint_counts_as_offline(tmp_path):
    assert not Probe(tmp_path).online()
    assert not Probe(tmp_path / "weg").online()
    (tmp_path / "x").touch()
    assert Probe(tmp_path).online()


@pytest.fixture
def frozen(monkeypatch):
    """Lässt jeden Zugriff auf das NAS hängen, bis das Ereignis gesetzt wird."""
    thaw = threading.Event()
    monkeypatch.setattr(probe, "LIST_WAIT", 0.05)
    monkeypatch.setattr(probe, "HANGING", 0.1)
    yield thaw
    thaw.set()


def test_hanging_nas_does_not_block_anything(client, config, monkeypatch, frozen):
    worker = client.app.state.scanner
    real_look, real_walk = worker.probe._look, scanner.walk

    def look():
        frozen.wait(10)
        return real_look()

    def walk(root):
        if root == config.media_dir:
            frozen.wait(10)
        return real_walk(root)

    monkeypatch.setattr(worker.probe, "_look", look)
    monkeypatch.setattr(worker.probe, "online", lambda wait=0.05: Probe.online(worker.probe, wait))
    monkeypatch.setattr(scanner, "walk", walk)
    worker.probe._checked = float("-inf")

    def wait_for_scan():
        while (status := client.get("/api/admin/scan").json())["running"]:
            time.sleep(0.02)
        return status

    started = time.monotonic()
    client.post("/api/admin/scan")
    assert "antwortet nicht" in wait_for_scan()["error"]
    # Neue lokale Bücher erscheinen weiterhin, auch über den normalen Scan.
    make_cbz(config.upload_dir / "Neu.cbz")
    client.post("/api/admin/scan")
    assert "antwortet nicht" in wait_for_scan()["error"]
    assert shelf(client, "Neu")[0]["available"] and not shelf(client)[0]["available"]
    assert time.monotonic() - started < 8

    # Ist das NAS zurück, wird von allein neu gescannt.
    make_cbz(config.media_dir / "Danach.cbz")
    frozen.set()
    for _ in range(300):
        if any(s["title"] == "Danach" for s in client.get("/api/series").json()):
            break
        time.sleep(0.02)
    assert shelf(client, "Danach")[0]["available"]
    assert wait_for_scan()["error"] is None


def test_purge_only_removes_missing_books(client, config, db):
    _, books = shelf(client)
    for book in books:
        client.put(f"/api/books/{book['id']}/progress", json={"page": 1})
        client.get(f"/api/books/{book['id']}/cover")
    (config.media_dir / "Nordwind" / "Serie v1.cbz").unlink()
    client.app.state.scanner._scan_media(False)
    groups = client.get("/api/admin/cleanup").json()["series"]
    assert [(g["state"], len(g["books"])) for g in groups] == [("gone", 1)]
    assert groups[0]["books"][0]["path"].endswith("Serie v1.cbz") and groups[0]["books"][0]["used"]
    body = {"ids": [b["id"] for b in books]}
    assert client.post("/api/admin/cleanup", json=body).json() == {"removed": 1}
    assert client.get("/api/admin/cleanup").json() == {"online": True, "series": []}
    assert [b["kind"] for b in client.get("/api/admin/backups").json()["backups"]].count("vorher")
    assert [b["page"] for b in shelf(client)[1]] == [1, 1]
    assert not list(config.cover_dir.glob(f"{books[0]['id']}-*"))
    # Ganze Serie weg: Auch sie verschwindet aus der Datenbank.
    shutil.rmtree(config.media_dir / "Nordwind")
    client.app.state.scanner._scan_media(False)
    client.post("/api/admin/cleanup", json=body)
    assert [r["path"] for r in db.execute("SELECT path FROM series")] == ["Andere.cbz"]


def test_books_of_an_unreachable_nas_can_be_removed(client, config, db):
    make_cbz(config.upload_dir / "Lokal.cbz")
    client.app.state.scanner.scan_local()
    _, books = shelf(client)
    body = {"ids": [r["id"] for r in db.execute("SELECT id FROM books")]}
    count = len(body["ids"])
    # Erreichbar: nichts davon ist verfügbar zum Entfernen, auch nicht mit Nachdruck.
    assert client.get("/api/admin/cleanup").json()["series"] == []
    assert client.post("/api/admin/cleanup", json={**body, "offline": True}).status_code == 409
    assert client.post("/api/admin/cleanup", json=body).json() == {"removed": 0}

    away = config.media_dir.with_name("weg")
    config.media_dir.rename(away)
    found = client.get("/api/admin/cleanup").json()
    assert not found["online"] and {g["state"] for g in found["series"]} == {"offline"}
    listed = [b["path"] for g in found["series"] for b in g["books"]]
    assert len(listed) == count - 1 and not any("Lokal" in path for path in listed)
    # Ohne ausdrücklichen Wunsch bleibt alles; lokale Bücher sind nie betroffen.
    assert client.post("/api/admin/cleanup", json=body).json() == {"removed": 0}
    answer = client.post("/api/admin/cleanup", json={**body, "offline": True})
    assert answer.json() == {"removed": count - 1}
    assert [r["path"] for r in db.execute("SELECT path FROM books")] == ["@lokal/Lokal.cbz"]

    # Die Dateien sind unberührt: Kommt das NAS zurück, sind die Bücher wieder da.
    away.rename(config.media_dir)
    client.app.state.scanner._scan_media(False)
    assert len(shelf(client)[1]) == len(books)
