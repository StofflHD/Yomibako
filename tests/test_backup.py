import gzip
import os
import sqlite3
import time

import pytest
from conftest import HEADERS
from fastapi.testclient import TestClient

from yomibako import backup
from yomibako.backup import BackupWorker

LOGIN = {"username": "chef", "password": "geheim-123"}
URL = "/api/admin/backups"


def first_book(client):
    item = next(s for s in client.get("/api/series").json() if s["title"] == "Testserie")
    return client.get(f"/api/series/{item['id']}").json()["books"][0]


def settle(client):
    """Wartet, bis Scan und automatische Sicherung vom Start fertig sind."""
    while not client.get(URL).json()["backups"] or client.get("/api/admin/scan").json()["running"]:
        time.sleep(0.01)


def test_restore_brings_everything_back(admin, app):
    settle(admin)
    guest = TestClient(app, headers=HEADERS)
    guest.post("/api/profile")
    book = first_book(admin)["id"]
    for client in (admin, guest):
        client.put(f"/api/books/{book}/progress", json={"page": 1})
    name = admin.post(URL).json()["name"]
    download = admin.get(f"{URL}/{name}")
    assert name in download.headers["content-disposition"]

    # Weiterlesen, neuer Benutzer, neues Passwort: alles nach der Sicherung.
    guest.put(f"/api/books/{book}/progress", json={"page": 2})
    admin.post("/api/admin/users", json={"username": "neu", "password": "langgenug"})
    assert admin.post(f"{URL}/{name}/restore").status_code == 204
    assert first_book(guest)["page"] == 1
    # Anmeldungen leben nicht wieder auf.
    assert admin.get("/api/me").json()["role"] == "guest"
    assert admin.post("/api/login", json=LOGIN).status_code == 200
    assert [u["username"] for u in admin.get("/api/admin/users").json()] == ["chef", "leser"]
    assert first_book(admin)["page"] == 1

    # Der Stand davor ist auch gesichert, und die Datei lässt sich hochladen.
    before = next(b for b in admin.get(URL).json()["backups"] if b["kind"] == "vorher")
    settle(admin)
    assert admin.post(f"{URL}/{before['name']}/restore").status_code == 204
    assert first_book(guest)["page"] == 2
    admin.post("/api/login", json=LOGIN)
    settle(admin)
    assert admin.post(f"{URL}/restore", content=download.content).status_code == 204
    assert first_book(guest)["page"] == 1


def test_bad_files_change_nothing(admin, library, tmp_path):
    settle(admin)
    good = gzip.decompress((library.backup_dir / admin.post(URL).json()["name"]).read_bytes())

    def altered(sql):
        path = tmp_path / "x.db"
        path.write_bytes(good)
        db = sqlite3.connect(path)
        db.executescript(sql)
        db.close()
        return path.read_bytes()

    trigger = "CREATE TRIGGER t AFTER INSERT ON progress BEGIN DELETE FROM users; END"
    cases = {
        b"": "keine Sicherung",
        b"nix": "keine Sicherung",
        gzip.compress(good)[:-500]: "beschädigt",
        good[:9000] + b"\xff" * 5000 + good[14000:]: "beschädigt|keine Sicherung",
        altered(trigger): "keine Sicherung",
        altered("CREATE TABLE fremd (x)"): "keine Sicherung",
        altered("DELETE FROM users WHERE role = 'admin'"): "kein Admin-Konto",
        altered("PRAGMA user_version = 99"): "neueren",
    }
    import re

    for content, message in cases.items():
        response = admin.post(f"{URL}/restore", content=content)
        assert response.status_code == 400 and re.search(message, response.json()["detail"])
    assert admin.get("/api/me").json()["role"] == "admin"
    assert not [p for p in library.backup_dir.iterdir() if p.name.startswith(".")]


@pytest.mark.parametrize("name", ["..%2Fyomibako.db", "yomibako.db", "x"])
def test_only_backups_can_be_downloaded(admin, name):
    assert admin.get(f"{URL}/{name}").status_code == 404


def test_restore_waits_for_scan(admin, monkeypatch):
    settle(admin)
    name = admin.post(URL).json()["name"]
    lock = admin.app.state.scanner.media_lock
    monkeypatch.setattr(admin.app.state.scanner, "media_lock", BusyLock())
    assert admin.post(f"{URL}/{name}/restore").status_code == 409
    assert not lock.locked()


class BusyLock:
    def acquire(self, timeout):
        return False


def test_daily_copy_and_pruning(library, tmp_path, monkeypatch):
    target = tmp_path / "nas"
    monkeypatch.setenv("YOMIBAKO_BACKUP_COPY_DIR", str(target))
    worker = BackupWorker(library)
    worker.tick()
    # Der zweite Ort fehlt noch: gemeldet, aber lokal ist gesichert.
    assert "nicht erreichbar" in worker.error
    assert len(backup.listing(library.backup_dir)) == 1
    target.mkdir()
    worker.tick()
    assert worker.error is None and worker.copied_at
    names = lambda d: [b["name"] for b in backup.listing(d)]  # noqa: E731
    assert names(target) == names(library.backup_dir) and len(names(target)) == 1

    now = time.time()
    for day in range(20, 0, -1):
        file = library.backup_dir / backup.create(library, "auto")
        os.utime(file, (now - day * 86400,) * 2)
    manual = backup.create(library, "manuell")
    worker.tick()
    assert len(names(library.backup_dir)) == 15 and manual in names(target)
    assert names(target) == names(library.backup_dir)
