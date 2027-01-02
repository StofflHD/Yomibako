import json
import os
import time

from conftest import make_cbz
from test_files import call, local, ls, mark, marked, titles  # noqa: F401

from yomibako import trash

URL = "/api/admin/trash"


def bin_of(client):
    return {e["path"]: e for e in client.get(URL).json()["entries"]}


def restore(client, *paths):
    ids = [bin_of(client)[p]["id"] for p in paths]
    return client.post(f"{URL}/restore", json={"ids": ids})


def test_restore_brings_everything_back(admin, local):  # noqa: F811
    book = ls(admin, "Serie")["Band 2.cbz"]["book_id"]
    mark(admin, book)
    assert call(admin, "delete", paths=["Serie", "Serie/Band 1.cbz", "Solo.cbz"]).status_code == 204
    assert ls(admin) == {} and "Serie" not in titles(admin)
    assert admin.get("/api/admin/files").json()["trash"] == 2
    entries = bin_of(admin)
    assert set(entries) == {"Serie", "Solo.cbz"}
    serie = entries["Serie"]
    assert (serie["name"], serie["folder"], serie["count"]) == ("Serie", True, 2)
    assert serie["size"] > 0 and serie["expires_at"] - serie["deleted_at"] == 30 * 86400
    # Im Papierkorb gilt nichts als verschwunden, sonst räumte jemand den Lesestand weg.
    assert admin.get("/api/admin/cleanup").json()["series"] == []
    assert restore(admin, "Serie").status_code == 204
    assert ls(admin, "Serie")["Band 2.cbz"]["book_id"] == book
    assert marked(admin) == ([book], [book])
    assert set(bin_of(admin)) == {"Solo.cbz"}


def test_delete_for_good(admin, local):  # noqa: F811
    call(admin, "delete", paths=["Serie", "Solo.cbz"])
    ids = [e["id"] for e in bin_of(admin).values()]
    assert admin.post(f"{URL}/delete", json={"ids": ids}).status_code == 204
    assert bin_of(admin) == {} and not list((local / trash.FOLDER).iterdir())
    groups = admin.get("/api/admin/cleanup").json()["series"]
    assert sum(len(g["books"]) for g in groups) == 3
    assert admin.post(f"{URL}/restore", json={"ids": ids[:1]}).status_code == 404


def test_folder_exists_again(admin, local):  # noqa: F811
    """Einzelner Band und danach der ganze Ordner gelöscht, dazwischen neu hochgeladen"""
    call(admin, "delete", paths=["Serie/Band 1.cbz"])
    call(admin, "delete", paths=["Serie"])
    make_cbz(local / "Serie" / "Band 3.cbz", pages=4)
    assert restore(admin, "Serie/Band 1.cbz", "Serie").status_code == 204
    assert list(ls(admin, "Serie")) == ["Band 1.cbz", "Band 2.cbz", "Band 3.cbz"]
    assert bin_of(admin) == {}


def test_conflict_keeps_both(admin, local):  # noqa: F811
    call(admin, "delete", paths=["Serie/Band 1.cbz", "Solo.cbz"])
    make_cbz(local / "Solo.cbz", pages=7)
    response = restore(admin, "Solo.cbz", "Serie/Band 1.cbz")
    assert response.status_code == 409 and "Solo.cbz" in response.json()["detail"]
    assert ls(admin)["Solo.cbz"]["page_count"] == 7 and "Solo.cbz" in bin_of(admin)
    call(admin, "rename", path="Solo.cbz", name="Neu.cbz")
    assert restore(admin, "Solo.cbz").status_code == 204
    assert {"Solo.cbz", "Neu.cbz"} <= set(ls(admin))


def test_picture_folder_is_not_mixed(admin, local):  # noqa: F811
    for page in ("1.png", "2.png"):
        (local / "Bilder" / "Kapitel").mkdir(parents=True, exist_ok=True)
        (local / "Bilder" / "Kapitel" / page).write_bytes(b"x")
    admin.app.state.scanner.scan_local()
    call(admin, "delete", paths=["Bilder/Kapitel"])
    (local / "Bilder" / "Kapitel").mkdir()
    (local / "Bilder" / "Kapitel" / "9.png").write_bytes(b"x")
    admin.app.state.scanner.scan_local()
    assert restore(admin, "Bilder/Kapitel").status_code == 409
    assert len(list((local / "Bilder" / "Kapitel").iterdir())) == 1


def test_follows_a_renamed_folder(admin, local):  # noqa: F811
    book = ls(admin, "Serie")["Band 1.cbz"]["book_id"]
    mark(admin, book)
    call(admin, "delete", paths=["Serie/Band 1.cbz"])
    call(admin, "rename", path="Serie", name="Anders")
    call(admin, "folders", name="Genre")
    call(admin, "move", paths=["Anders"], folder="Genre")
    assert restore(admin, "Genre/Anders/Band 1.cbz").status_code == 204
    assert ls(admin, "Genre/Anders")["Band 1.cbz"]["book_id"] == book
    assert marked(admin) == ([book], [book])
    assert "Serie" not in ls(admin)


def test_expires_after_thirty_days(admin, local):  # noqa: F811
    call(admin, "delete", paths=["Serie", "Solo.cbz"])
    entry = local / trash.FOLDER / bin_of(admin)["Serie"]["id"]
    info = json.loads((entry / trash.INFO).read_text())
    trash.write_info(entry, info | {"deleted_at": time.time() - 29 * 86400})
    admin.app.state.scanner.scan_local()
    assert "Serie" in bin_of(admin)
    trash.write_info(entry, info | {"deleted_at": time.time() - 31 * 86400})
    (local / trash.FOLDER / "123" / trash.CONTENT).mkdir(parents=True)
    admin.app.state.scanner.scan_local()
    assert set(bin_of(admin)) == {"Solo.cbz"}
    assert len(os.listdir(local / trash.FOLDER)) == 1


def test_damaged_info_hides_nothing(admin, local):  # noqa: F811
    call(admin, "delete", paths=["Serie/Band 1.cbz"])
    entry = local / trash.FOLDER / bin_of(admin)["Serie/Band 1.cbz"]["id"]
    (entry / trash.INFO).write_text("{")
    admin.app.state.scanner.scan_local()
    assert restore(admin, "Band 1.cbz").status_code == 204
    assert "Band 1.cbz" in ls(admin)


def test_no_escape_and_only_admins(admin, reader, local, library):  # noqa: F811
    for number in ("..", "../Serie", "", "1", "x"):
        for action in ("restore", "delete"):
            response = admin.post(f"{URL}/{action}", json={"ids": [number]})
            assert response.status_code == 404, number
    assert call(admin, "delete", paths=[trash.FOLDER]).status_code == 400
    call(admin, "delete", paths=["Serie/Band 1.cbz"])
    os.rename(local / "Serie", local / "Weg")
    (local / "Serie").symlink_to(library.media_dir)
    assert restore(admin, "Serie/Band 1.cbz").status_code == 400
    assert not (library.media_dir / "Band 1.cbz").exists()
    assert reader.get(URL).status_code == 403
    assert reader.post(f"{URL}/delete", json={"ids": ["1"]}).status_code == 403
