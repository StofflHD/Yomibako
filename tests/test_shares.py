"""Mangas direkt vom NAS, gegen echte Server für SMB und NFS."""

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import ganesha
import pytest
import samba
from conftest import HEADERS, make_cbz
from fastapi.testclient import TestClient
from test_pdf import make_pdf

from yomibako import nas, scanner
from yomibako.app import create_app

DATA = Path(__file__).parent / "data"
SERVERS = {"smb": (samba.Samba, samba.available), "nfs": (ganesha.Ganesha, ganesha.available)}


def start(kind, folder, **options):
    create, available = SERVERS[kind]
    if not available():
        pytest.skip("braucht root und smbd oder ganesha.nfsd")
    folder.mkdir()
    server = create(folder, **options)
    server.folder = folder
    return server


@pytest.fixture(params=["smb", "nfs"])
def server(request, tmp_path):
    server = start(getattr(request, "param", "smb"), tmp_path / "nas")
    yield server
    server.close()


only_smb = pytest.mark.parametrize("server", ["smb"], indirect=True)
only_nfs = pytest.mark.parametrize("server", ["nfs"], indirect=True)


def body(used, **changes):
    return {
        "enabled": True,
        "server": used.address,
        "folder": "",
        **used.login,
        **changes,
    }


def settle(client):
    while (status := client.get("/api/admin/scan").json())["running"]:
        time.sleep(0.02)
    return status


def choose(client, server, **changes):
    response = client.put("/api/admin/nas", json=body(server, **changes))
    assert response.status_code == 204, response.text
    return settle(client)


def library(client):
    return {
        s["title"]: client.get(f"/api/series/{s['id']}").json()["books"]
        for s in client.get("/api/series").json()
    }


def test_every_format_from_the_share(app_client, config, server):
    folder = server.folder / "Comics" / "Große Serie"
    make_cbz(folder / "Band 1.cbz", pages=3)
    make_pdf(folder / "Band 2.pdf")
    shutil.copy(DATA / "rar5-solid.rar", folder / "Band 3.cbr")
    shutil.copy(DATA / "rar4-solid.rar", folder / "Band 4.cbr")
    (folder / "Band 5").mkdir()
    (folder / "@eaDir").mkdir()
    shutil.copy(folder / "Band 1.cbz", folder / "@eaDir" / "Band 1.cbz")
    subprocess.run(
        ["bsdtar", "-xf", str(folder / "Band 1.cbz"), "-C", str(folder / "Band 5")], check=True
    )
    client = app_client()
    assert library(client) == {}
    status = choose(client, server, folder="\\Comics/")
    assert (status["error"], status["broken"], status["media_online"]) == (None, [], True)
    assert status["media_dir"] == f"//{server.address}/{server.login['share'].strip('/')}/Comics"
    books = library(client)["Große Serie"]
    assert len(books) == 5
    for book in books:
        detail = client.get(f"/api/books/{book['id']}").json()
        assert (
            len(detail["dimensions"]) == book["page_count"] and [0, 0] not in detail["dimensions"]
        )
        assert client.get(f"/api/books/{book['id']}/cover").status_code == 200
        last = client.get(f"/api/books/{book['id']}/pages/{book['page_count'] - 1}")
        assert last.status_code == 200 and len(last.content) > 100
    assert not list(config.rar_dir.glob("tmp-*"))

    shutil.copy(folder / "Band 1.cbz", folder / "Kopie.cbz")
    client.post("/api/admin/scan")
    settle(client)
    client.post("/api/admin/duplicates")
    while (found := client.get("/api/admin/duplicates").json())["running"]:
        time.sleep(0.02)
    assert [f["path"].rpartition("/")[2] for f in found["identical"][0]] == [
        "Band 1.cbz",
        "Kopie.cbz",
    ]


def test_progress_survives_the_switch(app_client, config, server):
    """Derselbe Bestand, erst eingehängt, dann direkt: nichts wird neu eingelesen."""
    for n in (1, 2):
        path = make_cbz(config.media_dir / "Serie" / f"Band {n}.cbz")
        time_ns = path.stat().st_mtime_ns + 737
        os.utime(path, ns=(time_ns, time_ns))
    shutil.copytree(config.media_dir / "Serie", server.folder / "Manga" / "Serie")
    client = app_client()
    before = library(client)["Serie"]
    client.put(f"/api/books/{before[0]['id']}/progress", json={"page": 1})
    client.post("/api/admin/locks", json={"path": "Serie"})
    status = choose(client, server, folder="Manga")
    assert (status["result"]["added"], status["result"]["changed"]) == (0, 0)
    after = library(client)["Serie"]
    assert [b["id"] for b in after] == [b["id"] for b in before] and after[0]["page"] == 1

    # Auch eine Ebene höher findet alles wieder zusammen, samt Schutz.
    choose(client, server, folder="")
    after = library(client)["Serie"]
    assert [b["id"] for b in after] == [b["id"] for b in before] and after[0]["page"] == 1
    guest = TestClient(client.app, headers=HEADERS)
    assert guest.get("/api/series").json() == []

    client.put("/api/admin/nas", json=body(server, enabled=False))
    assert settle(client)["media_dir"] == str(config.media_dir)
    assert [b["id"] for b in library(client)["Serie"]] == [b["id"] for b in before]


@only_smb
def test_settings_are_kept_and_private(app_client, config, server):
    make_cbz(server.folder / "Serie" / "1.cbz")
    client = app_client()
    choose(client, server)
    shown = client.get("/api/admin/nas").json()
    assert shown["password"] is True and samba.PASSWORD not in str(shown)
    assert stat.S_IMODE(config.nas_file.stat().st_mode) == 0o600
    assert samba.PASSWORD.encode() not in config.db_path.read_bytes()
    # Ohne neues Passwort gilt das gespeicherte, aber nur für denselben Server.
    choose(client, server, password=None)
    other = client.put("/api/admin/nas", json=body(server, server="127.0.0.2", password=None))
    assert other.status_code == 400 and "Passwort" in other.json()["detail"]
    config.share = None
    with TestClient(create_app(config), headers=HEADERS) as restarted:
        restarted.post("/api/login", json={"username": "chef", "password": "geheim-123"})
        assert settle(restarted)["media_online"] and library(restarted)["Serie"]


@only_smb
def test_mistakes_are_explained_and_change_nothing(app_client, config, server):
    make_cbz(config.media_dir / "Alt" / "1.cbz")
    make_cbz(server.folder / "Serie" / "1.cbz")
    (server.folder / "Leer").mkdir()
    client = app_client()
    for changes, expected in (
        ({"password": "falsch"}, "Passwort stimmt nicht"),
        ({"username": "niemand"}, "kennt diesen Benutzer nicht"),
        ({"share": "fehlt"}, "Freigabe gibt es"),
        ({"folder": "fehlt"}, "Ordner gibt es"),
        ({"folder": "Serie/1.cbz"}, "kein Ordner"),
        ({"folder": "Leer"}, "leer"),
        ({"folder": "../.."}, "nicht möglich"),
        ({"server": "127.0.0.1:1"}, "nicht erreichbar"),
        ({"server": ""}, "Adresse"),
        ({"server": "-x"}, "Adresse"),
        ({"share": "a/b"}, "Schrägstriche"),
    ):
        response = client.put("/api/admin/nas", json=body(server, **changes))
        assert response.status_code == 400, changes
        assert expected in response.json()["detail"], (changes, response.json())
    assert list(library(client)) == ["Alt"] and not config.nas_file.exists()


@only_smb
def test_browse_folders_and_guest_access(app_client, server):
    for name in ("b", "A", ".versteckt", "@eaDir"):
        (server.folder / name).mkdir()
    make_cbz(server.folder / "A" / "Serie" / "1.cbz")
    client = app_client()
    url = "/api/admin/nas/folders"
    assert client.post(url, json=body(server)).json() == ["A", "b"]
    guest = {"share": "offen", "username": "", "password": ""}
    assert client.post(url, json=body(server, folder="A", **guest)).json() == ["Serie"]
    choose(client, server, **guest)
    assert library(client)["Serie"]


def test_nas_goes_away_and_comes_back(app_client, server, monkeypatch):
    monkeypatch.setattr("yomibako.probe.MAX_AGE", 0)
    make_cbz(server.folder / "Serie" / "1.cbz")
    client = app_client()
    choose(client, server)
    (book,) = library(client)["Serie"]
    page = f"/api/books/{book['id']}/pages/0"
    assert client.get(page).status_code == 200
    server.stop()
    assert client.get(page).status_code == 503
    client.post("/api/admin/scan")
    assert settle(client)["error"]
    assert [b["available"] for b in library(client)["Serie"]] == [False]
    server.start()
    assert client.get(page).status_code == 200


def test_nothing_is_ever_written(app_client, server):
    make_cbz(server.folder / "1.cbz")
    client = app_client()
    choose(client, server)
    with pytest.raises(PermissionError):
        (client.app.state.config.media / "1.cbz").open("wb")


def test_lost_connection_marks_no_book_as_broken(app_client, server, monkeypatch):
    for n in (1, 2, 3):
        make_cbz(server.folder / "Serie" / f"{n}.cbz")
    inspect, seen = scanner.inspect, []

    def drop_after_first(path, kind):
        seen.append(path)
        if len(seen) == 2:
            server.stop()
        return inspect(path, kind)

    monkeypatch.setattr(scanner, "inspect", drop_after_first)
    client = app_client()
    status = choose(client, server)
    assert "nicht erreichbar" in status["error"] and len(seen) == 2
    server.start()
    client.post("/api/admin/scan")
    status = settle(client)
    assert (status["error"], status["broken"]) == (None, [])
    assert len(library(client)["Serie"]) == 3


@only_smb
def test_idle_connection_is_released(server, monkeypatch):
    monkeypatch.setattr(nas, "IDLE", 0.3)
    (server.folder / "a").write_bytes(b"abc")
    share = nas.connect(nas.Settings(True, server.address, "manga", "", "root", samba.PASSWORD))
    connection = share._cache[share._key]
    time.sleep(0.8)
    assert not share._cache and not connection.transport.connected
    assert (share.root / "a").read_bytes() == b"abc"
    share.close()


@only_nfs
def test_nfs_settings_and_mistakes(app_client, config, server):
    make_cbz(server.folder / "A" / "Serie" / "1.cbz")
    (server.folder / "b").mkdir()
    client = app_client()
    url = "/api/admin/nas/folders"
    assert client.post(url, json=body(server)).json() == ["A", "b"]
    for changes, expected in (
        ({"share": "/gibt/es/nicht"}, f"Vorhanden: {server.login['share']}"),
        ({"share": "/"}, "/volume1/manga"),
        ({"share": "/a/../b"}, "nicht möglich"),
        ({"folder": "fehlt"}, "Ordner gibt es"),
        ({"folder": "A/Serie/1.cbz"}, "kein Ordner"),
        ({"folder": "b"}, "leer"),
        ({"username": "chef"}, "Zahl"),
        ({"username": "99999999999"}, "Zahl"),
        ({"server": "127.0.0.1:1"}, "nicht eingeschaltet"),
    ):
        response = client.put("/api/admin/nas", json=body(server, **changes))
        assert response.status_code == 400, changes
        assert expected in response.json()["detail"], (changes, response.json())
    assert not config.nas_file.exists()
    choose(client, server, share=server.login["share"] + "/", password="egal")
    shown = client.get("/api/admin/nas").json()
    assert (shown["kind"], shown["share"]) == ("nfs", server.login["share"])
    assert shown["password"] is False


@only_nfs
def test_nfs_user_id_decides_what_is_readable(app_client, server):
    private = make_cbz(server.folder / "Serie" / "1.cbz").parent
    private.chmod(0o750)
    if os.geteuid():
        pytest.skip("braucht root, um den Besitzer zu ändern")
    os.chown(private, 4321, 1234)
    client = app_client()
    for who, allowed in (("4321", True), ("77:1234", True), ("77", False), ("77:78", False)):
        response = client.put("/api/admin/nas", json=body(server, folder="Serie", username=who))
        assert (response.status_code == 204) == allowed, (who, response.text)
        if not allowed:
            assert "Benutzer-ID" in response.json()["detail"]


def test_nfs_refuses_unknown_clients(app_client, tmp_path):
    server = start("nfs", tmp_path / "nas", clients="10.9.9.9")
    try:
        make_cbz(server.folder / "1.cbz")
        response = app_client().put("/api/admin/nas", json=body(server))
        assert response.status_code == 400 and "IP-Adresse" in response.json()["detail"]
    finally:
        server.close()


@only_nfs
def test_nfs_details(server, monkeypatch):
    """Große Ordner, fremde Zeichen, lange Dateien, Umbenennen und Ruhe."""
    folder = server.folder / "viel"
    folder.mkdir()
    names = {f"Ein ziemlich langer Dateiname für Band {n}.txt" for n in range(1500)}
    for name in names:
        (folder / name).touch()
    content = os.urandom(3_000_001)
    (server.folder / "groß").write_bytes(content)
    os.utime(server.folder / "groß", ns=(5, 1_700_000_000_123_456_789))
    os.symlink("groß", server.folder / "verweis")
    with open(os.fsencode(server.folder) + b"/\xff", "wb"):
        pass
    monkeypatch.setattr(nas, "IDLE", 0.4)
    share = nas.connect(nas.Settings(True, server.address, server.login["share"], kind="nfs"))
    root = share.root
    assert {e.name for e in (root / "viel").scandir()} == names
    found = {e.name: e for e in root.scandir()}
    assert set(found) == {"viel", "groß", "verweis", "\udcff"}
    assert not found["verweis"].is_file() and not found["verweis"].is_dir()
    assert found["groß"].stat().st_mtime_ns == 1_700_000_000_123_456_789
    assert (root / "\udcff").is_file() and not (root / "nix").exists()
    assert (root / "groß").read_bytes() == content
    with (root / "groß").open() as file:
        file.seek(-5, 2)
        assert file.read() == content[-5:] and file.read() == b""
        file.seek(1_234_567)
        assert file.read(10) == content[1_234_567:1_234_577]
    folder.rename(server.folder / "neu")
    (folder).mkdir()
    (folder / "x").touch()
    root.scandir()
    assert [e.name for e in (root / "viel").scandir()] == ["x"]
    assert share._idle
    time.sleep(1)
    assert not share._idle and (root / "neu").is_dir()
    share.close()
