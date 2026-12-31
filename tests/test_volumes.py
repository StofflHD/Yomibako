"""Mehrteilige RAR-Archive."""

import io
import shutil
from pathlib import Path

import pytest
from conftest import make_cbz
from PIL import Image

from yomibako import rar
from yomibako.archive import Book, BookError, RarCache
from yomibako.scanner import scan, walk

DATA = Path(__file__).parent / "data" / "teile"
SETS = {"v5": "v5.part1.rar", "v4": "v4.part1.rar", "alt": "alt.rar"}
COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]


@pytest.fixture(params=SETS)
def first(request, tmp_path):
    folder = tmp_path / "teile"
    folder.mkdir()
    for file in DATA.glob(f"{request.param}.*"):
        shutil.copy2(file, folder)
    return folder / SETS[request.param]


def colors(book, pages):
    return [Image.open(io.BytesIO(book.read(n))).convert("RGB").getpixel((0, 0)) for n in pages]


def test_reads_all_parts(first, tmp_path):
    with Book(first, "zip") as book:
        pages = book.pages()
        assert pages == ["1.png", "2.png", "10.png"]
        assert colors(book, pages) == COLORS
    with RarCache(tmp_path / "cbr", 10**6).open("1", first, pages) as cached:
        assert colors(cached, pages) == COLORS


@pytest.mark.parametrize("position", [1, -1])
def test_missing_part_is_explained(first, position):
    rar.volumes(first)[position].unlink()
    with pytest.raises(BookError, match="fehlen Teile|beschädigt"):
        with Book(first, "zip") as book:
            book.pages()


def test_one_book_in_the_library(first, config, db):
    shutil.copytree(first.parent, config.media_dir / "S")
    # Heißt nur so, ist aber ein eigenes Buch.
    make_cbz(config.media_dir / "S" / "Echt.part1.cbr")
    make_cbz(config.media_dir / "S" / "Echt.part2.cbr")
    found, _ = walk(config.media_dir)
    assert len(found) == 3
    assert found[f"S/{first.name}"].size == sum(f.stat().st_size for f in first.parent.iterdir())
    scan(db, config.media_dir)
    titles = [r["title"] for r in db.execute("SELECT title FROM books WHERE error IS NULL")]
    assert sorted(titles) == sorted(["Echt.part1", "Echt.part2", first.name.split(".")[0]])
    assert scan(db, config.media_dir)["changed"] == 0


def test_upload_and_manage(first, config, app_client):
    client = app_client()
    parts = rar.volumes(first)
    # Reihenfolge egal; erst mit dem letzten Teil ist das Buch lesbar.
    for part in reversed(parts):
        response = client.post(
            "/api/admin/uploads", params={"name": part.name}, content=part.read_bytes()
        )
        assert response.status_code == 201, response.text
    entries = lambda path="": client.get(  # noqa: E731
        "/api/admin/files", params={"path": path}
    ).json()["entries"]
    (entry,) = entries()
    assert (entry["error"], entry["page_count"], entry["parts"]) == (None, 3, len(parts))
    client.put(f"/api/books/{entry['book_id']}/progress", json={"page": 1})

    renamed = client.post("/api/admin/files/rename", json={"path": entry["path"], "name": "Neu"})
    path = renamed.json()["path"]
    assert path == first.name.replace(first.name.split(".")[0], "Neu", 1)
    client.post("/api/admin/files/folders", json={"name": "Ordner"})
    client.post("/api/admin/files/move", json={"paths": [path], "folder": "Ordner"})
    assert len(list((config.upload_dir / "Ordner").iterdir())) == len(parts)
    (moved,) = entries("Ordner")
    assert (moved["book_id"], moved["title"], moved["error"]) == (entry["book_id"], "Neu", None)
    assert client.get(f"/api/books/{moved['book_id']}/pages/2").status_code == 200
    client.post("/api/admin/files/delete", json={"paths": [moved["path"]]})
    assert list((config.upload_dir / "Ordner").iterdir()) == []


def test_fake_part_is_rejected(app_client):
    client = app_client()
    url = "/api/admin/uploads"
    assert client.post(url, params={"name": "x.r00"}, content=b"nix").status_code == 422
