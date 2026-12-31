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


def send(client, name, content, series=""):
    return client.post(
        "/api/admin/uploads", params={"name": name, "series": series}, content=content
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
    listed = admin.get("/api/admin/uploads").json()
    assert {b["path"] for b in listed["books"]} == {
        "Neue Serie/Band 1.cbr",
        "Neue Serie/Band 2.cbz",
        "Solo.cbz",
    }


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
    book = admin.get("/api/admin/uploads").json()["books"][0]
    admin.put(f"/api/books/{book['id']}/progress", json={"page": 1})
    assert admin.delete(f"/api/admin/uploads/{book['id']}").status_code == 204
    assert list(library.upload_dir.iterdir()) == []
    assert "S" not in titles(admin)
    send(admin, "Solo.cbz", cbz, "S")
    assert admin.get("/api/home").json()["reading"][0]["page"] == 1


def test_nas_books_cannot_be_deleted(admin, library):
    series = admin.get("/api/series").json()[0]
    book = admin.get(f"/api/series/{series['id']}").json()["books"][0]
    assert admin.delete(f"/api/admin/uploads/{book['id']}").status_code == 400
    assert (library.media_dir / "Einzelband.cbz").exists()


@pytest.mark.parametrize(
    "name,series",
    [
        ("../x.cbz", ""),
        ("x.cbz", ".."),
        ("x.cbz", "a/b"),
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
    assert reader.get("/api/admin/uploads").status_code == 403
    assert reader.delete("/api/admin/uploads/1").status_code == 403
