import shutil
from collections import namedtuple
from pathlib import Path

import pytest
from conftest import make_cbz

from yomibako import uploads
from yomibako.scanner import scan

DATA = Path(__file__).parent / "data"


@pytest.fixture
def cbz(tmp_path):
    return make_cbz(tmp_path / "quelle.cbz").read_bytes()


def send(client, name, content, folder=""):
    return client.post(
        "/api/admin/uploads", params={"name": name, "folder": folder}, content=content
    )


def titles(client):
    return [s["title"] for s in client.get("/api/series").json()]


def test_upload_is_readable_at_once(admin, library, cbz):
    assert send(admin, "Band 2.cbz", cbz, "Neue Serie").status_code == 201
    assert send(
        admin, "Band 1.cbr", (DATA / "rar5-solid.rar").read_bytes(), "Neue Serie"
    ).is_success
    assert send(admin, "Solo.cbz", cbz).is_success
    assert titles(admin) == ["Einzelband", "Neue Serie", "Solo", "Testserie"]
    series = next(s for s in admin.get("/api/series").json() if s["title"] == "Neue Serie")
    books = admin.get(f"/api/series/{series['id']}").json()["books"]
    assert [b["page_count"] for b in books] == [4, 3]
    assert admin.get(f"/api/books/{books[0]['id']}/pages/3").status_code == 200
    assert (library.upload_dir / "Neue Serie" / "Band 2.cbz").read_bytes() == cbz
    listed = admin.get("/api/admin/files").json()["entries"]
    assert [(e["type"], e["path"]) for e in listed] == [
        ("folder", "Neue Serie"),
        ("book", "Solo.cbz"),
    ]


def test_works_while_nas_is_off(admin, library, cbz):
    shutil.rmtree(library.media_dir)
    assert send(admin, "Solo.cbz", cbz).is_success
    assert titles(admin) == ["Einzelband", "Solo", "Testserie"]
    admin.post("/api/admin/scan")
    while (status := admin.get("/api/admin/scan").json())["running"]:
        pass
    assert "nicht erreichbar" in status["error"]
    assert titles(admin) == ["Einzelband", "Solo", "Testserie"]


def test_scans_do_not_touch_the_other_folder(admin, library, db, cbz):
    send(admin, "Band 1.cbz", cbz, "Testserie")
    scan(db, library.media_dir)
    scan(db, library.upload_dir, local=True)
    assert db.execute("SELECT count(*) FROM books WHERE NOT missing").fetchone()[0] == 5


def test_delete_and_upload_again_keeps_progress(admin, library, cbz):
    send(admin, "Solo.cbz", cbz, "S")
    book = admin.get("/api/admin/files", params={"path": "S"}).json()["entries"][0]
    admin.put(f"/api/books/{book['book_id']}/progress", json={"page": 1})
    assert admin.post("/api/admin/files/delete", json={"paths": ["S"]}).status_code == 204
    assert [p.name for p in library.upload_dir.iterdir()] == [".papierkorb"]
    assert "S" not in titles(admin)
    send(admin, "Solo.cbz", cbz, "S")
    assert admin.get("/api/home").json()["reading"][0]["page"] == 1


def test_nested_folder(admin, cbz):
    assert send(admin, "1.cbz", cbz, "Genre/Serie").status_code == 201
    assert "Serie" in titles(admin)


@pytest.mark.parametrize(
    "name,series",
    [
        ("../x.cbz", ""),
        ("x.cbz", ".."),
        ("x.cbz", "a//b"),
        ("x.cbz", "a/../../b"),
        ("x.cbz", "/etc"),
        ("a\\b.cbz", ""),
        (".x.cbz", ""),
        ("x.cbz", "@lokal"),
        ("x.exe", ""),
        ("x\n.cbz", ""),
        ("x" * 250 + ".cbz", ""),
    ],
)
def test_bad_names(admin, library, cbz, name, series):
    assert send(admin, name, cbz, series).status_code == 400
    assert list(library.upload_dir.iterdir()) == []


def test_duplicates_and_broken_files(admin, library, cbz):
    assert send(admin, "a.cbz", cbz).status_code == 201
    assert send(admin, "a.cbz", cbz).status_code == 409
    assert send(admin, "b.cbz", b"kaputt").status_code == 422
    assert send(admin, "c.cbz", cbz, "a.cbz").status_code == 409
    assert [f.name for f in library.upload_dir.iterdir()] == ["a.cbz"]


def test_full_disk(admin, library, cbz, monkeypatch):
    usage = namedtuple("usage", "free")
    monkeypatch.setattr(uploads.shutil, "disk_usage", lambda _: usage(uploads.RESERVE + 10))
    assert send(admin, "a.cbz", cbz).status_code == 507
    # Auch ohne Größenangabe im Kopf
    assert send(admin, "a.cbz", iter([cbz])).status_code == 507
    assert list(library.upload_dir.iterdir()) == []


def test_only_admins(reader, cbz):
    assert send(reader, "a.cbz", cbz).status_code == 403


def test_image_folder(admin, library):
    from conftest import image

    for name, last in (("1.jpg", False), ("2.jpg", True)):
        params = {"name": name, "folder": "Neu/Kapitel 1", "scan": last}
        response = admin.post("/api/admin/uploads", params=params, content=image())
        assert response.status_code == 201
        assert ("Neu" in titles(admin)) == last
    entry = admin.get("/api/admin/files", params={"path": "Neu"}).json()["entries"][0]
    assert (entry["type"], entry["page_count"]) == ("book", 2)
    # Lose Bilder ohne Ordner ergeben kein Buch.
    assert send(admin, "1.jpg", image()).status_code == 400


def test_check_reports_existing_files(admin, library, reader, cbz):
    send(admin, "1.cbz", cbz, "A")
    paths = ["A/1.cbz", "A/2.cbz", "A", "../media/Einzelband.cbz", "x\0y", ""]
    url = "/api/admin/uploads/check"
    assert admin.post(url, json={"paths": paths}).json() == {"A/1.cbz": len(cbz)}
    assert reader.post(url, json={"paths": paths}).status_code == 403
