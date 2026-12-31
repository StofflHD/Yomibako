import pytest
from conftest import make_cbz

from yomibako.scanner import scan


@pytest.fixture
def local(admin, library):
    """Zwei Bände in einer Serie und ein Einzelband, alle mit gleichem Inhalt."""
    root = library.upload_dir
    for name in ("Serie/Band 1.cbz", "Serie/Band 2.cbz", "Solo.cbz"):
        make_cbz(root / name)
    admin.app.state.scanner.scan_local()
    return root


def ls(client, path=""):
    response = client.get("/api/admin/files", params={"path": path})
    assert response.status_code == 200, response.text
    return {e["name"]: e for e in response.json()["entries"]}


def call(client, action, **body):
    return client.post(f"/api/admin/files/{action}", json=body)


def titles(client):
    return [s["title"] for s in client.get("/api/series").json()]


def mark(client, book_id):
    client.put(f"/api/books/{book_id}/progress", json={"page": 1})
    client.post("/api/bookmarks", json={"book_id": book_id, "page": 2, "note": "hier"})


def marked(client):
    return (
        [b["id"] for b in client.get("/api/home").json()["reading"]],
        [m["book_id"] for m in client.get("/api/bookmarks").json()],
    )


def test_listing(admin, local):
    (local / "notiz.txt").write_text("x")
    (local / ".versteckt").write_text("x")
    entries = ls(admin)
    assert [(n, e["type"]) for n, e in entries.items()] == [
        ("Serie", "folder"),
        ("notiz.txt", "other"),
        ("Solo.cbz", "book"),
    ]
    assert entries["Serie"]["count"] == 2


def test_move_into_new_folder_keeps_progress(admin, local):
    book = ls(admin)["Solo.cbz"]["book_id"]
    mark(admin, book)
    assert call(admin, "folders", parent="", name="Neu").status_code == 201
    assert call(admin, "folders", parent="Neu", name="Tiefer").json() == {"path": "Neu/Tiefer"}
    assert admin.get("/api/admin/files/folders").json() == ["Neu", "Neu/Tiefer", "Serie"]
    assert call(admin, "move", paths=["Solo.cbz"], folder="Neu/Tiefer").status_code == 204
    assert ls(admin, "Neu/Tiefer")["Solo.cbz"]["book_id"] == book
    assert marked(admin) == ([book], [book])
    assert "Tiefer" in titles(admin) and "Solo" not in titles(admin)


def test_identical_files_keep_their_own_progress(admin, local):
    """Der Scanner allein könnte gleiche Dateien nicht unterscheiden."""
    import os

    for name in ("Band 1.cbz", "Band 2.cbz"):
        os.utime(local / "Serie" / name, ns=(10**18, 10**18))
    admin.app.state.scanner.scan_local()
    book = ls(admin, "Serie")["Band 2.cbz"]["book_id"]
    mark(admin, book)
    call(admin, "folders", name="Ziel")
    call(admin, "move", paths=["Serie/Band 1.cbz", "Serie/Band 2.cbz"], folder="Ziel")
    assert ls(admin, "Ziel")["Band 2.cbz"]["book_id"] == book
    assert marked(admin) == ([book], [book])


def test_rename_and_move_folder_keep_series(admin, local):
    entry = ls(admin, "Serie")["Band 1.cbz"]
    settings = {"mode": "double", "direction": "ltr", "fit": "width", "crop": True}
    admin.put(f"/api/series/{entry['series_id']}/settings", json=settings)
    mark(admin, entry["book_id"])
    assert call(admin, "rename", path="Serie", name="Anders").json() == {"path": "Anders"}
    assert "Anders" in titles(admin) and "Serie" not in titles(admin)
    call(admin, "folders", name="Genre")
    assert call(admin, "move", paths=["Anders"], folder="Genre").status_code == 204
    moved = ls(admin, "Genre/Anders")["Band 1.cbz"]
    assert (moved["series_id"], moved["book_id"]) == (entry["series_id"], entry["book_id"])
    assert admin.get(f"/api/books/{entry['book_id']}").json()["settings"] == settings
    assert marked(admin) == ([entry["book_id"]], [entry["book_id"]])


def test_move_out_and_into_existing_series(admin, local):
    solo = ls(admin)["Solo.cbz"]["book_id"]
    band = ls(admin, "Serie")["Band 2.cbz"]
    assert call(admin, "move", paths=["Solo.cbz"], folder="Serie").status_code == 204
    assert ls(admin, "Serie")["Solo.cbz"]["series_id"] == band["series_id"]
    assert call(admin, "move", paths=["Serie/Band 2.cbz"], folder="").status_code == 204
    assert ls(admin)["Band 2.cbz"]["book_id"] == band["book_id"]
    assert ls(admin, "Serie")["Solo.cbz"]["book_id"] == solo
    assert titles(admin) == ["Band 2", "Einzelband", "Serie", "Testserie"]


def test_rename_file(admin, local):
    book = ls(admin)["Solo.cbz"]["book_id"]
    assert call(admin, "rename", path="Solo.cbz", name="Band 7").json() == {"path": "Band 7.cbz"}
    entry = ls(admin)["Band 7.cbz"]
    assert (entry["book_id"], entry["title"]) == (book, "Band 7")


def test_target_of_deleted_book(admin, local):
    old = ls(admin, "Serie")["Band 1.cbz"]["book_id"]
    call(admin, "delete", paths=["Serie"])
    solo = ls(admin)["Solo.cbz"]["book_id"]
    mark(admin, solo)
    call(admin, "rename", path="Solo.cbz", name="Band 1.cbz")
    call(admin, "folders", name="Serie")
    assert call(admin, "move", paths=["Band 1.cbz"], folder="Serie").status_code == 204
    assert ls(admin, "Serie")["Band 1.cbz"]["book_id"] == solo != old
    assert marked(admin) == ([solo], [solo])


def test_conflicts_move_nothing(admin, local):
    make_cbz(local / "Band 2.cbz")
    admin.app.state.scanner.scan_local()
    both = ["Serie/Band 1.cbz", "Serie/Band 2.cbz"]
    assert call(admin, "move", paths=both, folder="").status_code == 409
    assert set(ls(admin, "Serie")) == {"Band 1.cbz", "Band 2.cbz"}
    assert call(admin, "rename", path="Solo.cbz", name="Band 2.cbz").status_code == 409
    assert call(admin, "folders", name="Serie").status_code == 409
    call(admin, "folders", parent="Serie", name="Innen")
    for folder in ("Serie", "Serie/Innen"):
        assert call(admin, "move", paths=["Serie"], folder=folder).status_code == 400
    assert call(admin, "move", paths=["Serie"], folder="Solo.cbz").status_code == 400


@pytest.mark.parametrize("path", ["..", "../media", "Serie/../..", "/etc", ".", "Serie//x", "link"])
def test_no_escape(admin, local, library, path):
    (local / "link").symlink_to(library.media_dir)
    assert admin.get("/api/admin/files", params={"path": path}).status_code == 400
    assert call(admin, "folders", parent=path, name="x").status_code == 400
    assert call(admin, "rename", path=path, name="x").status_code == 400
    assert call(admin, "delete", paths=[path]).status_code == 400
    assert call(admin, "move", paths=[path], folder="Serie").status_code == 400
    assert call(admin, "move", paths=["Solo.cbz"], folder=path).status_code == 400
    upload = admin.post(
        "/api/admin/uploads", params={"name": "a.cbz", "folder": path}, content=b"x"
    )
    assert upload.status_code == 400
    assert (library.media_dir / "Einzelband.cbz").exists()
    assert "link" not in ls(admin)


def test_root_is_protected(admin, local):
    assert call(admin, "delete", paths=[""]).status_code == 400
    assert call(admin, "rename", path="", name="x").status_code == 400
    assert call(admin, "move", paths=[""], folder="Serie").status_code == 400
    assert (local / "Solo.cbz").exists()


def test_following_scan_changes_nothing(admin, local, library, db):
    call(admin, "folders", name="Ziel")
    call(admin, "move", paths=["Serie", "Solo.cbz"], folder="Ziel")
    result = scan(db, library.upload_dir, local=True)
    assert (result["added"], result["changed"], result["removed"]) == (0, 0, 0)


def test_only_admins(reader):
    assert reader.get("/api/admin/files").status_code == 403
    assert call(reader, "delete", paths=["Solo.cbz"]).status_code == 403
    assert call(reader, "move", paths=["Solo.cbz"], folder="").status_code == 403
