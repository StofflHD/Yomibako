import io
import shutil
from pathlib import Path

import pytest
from conftest import make_cbz
from PIL import Image

from yomibako import rar
from yomibako.archive import Book, BookError, RarCache
from yomibako.scanner import scan

DATA = Path(__file__).parent / "data"
SOLID = ["rar4-solid.rar", "rar5-solid.rar"]


def colors(book, names):
    return [Image.open(io.BytesIO(book.read(n))).convert("RGB").getpixel((0, 0)) for n in names]


EXPECTED = [(0, 128, 0), (255, 0, 0), (0, 0, 255), (255, 255, 255)]


@pytest.mark.parametrize("name", SOLID)
def test_direct_and_cached_reading_agree(tmp_path, name):
    with Book(DATA / name, "zip") as book:
        pages = book.pages()
        assert pages[:2] == ["9.png", "10.png"] and len(pages) == 4
        assert book.info() == {"volume": "7", "direction": "rtl"}
        assert colors(book, pages) == EXPECTED
    with RarCache(tmp_path / "cbr", 10**8).open("1", DATA / name, pages) as cached:
        assert colors(cached, pages) == EXPECTED
        assert cached.dimensions(pages) == [[50, 60], [40, 60], [60, 60], [70, 60]]
    assert [d.name for d in (tmp_path / "cbr").iterdir()] == ["1"]


@pytest.mark.parametrize("name", ["rar4-passwort.rar", "rar5-passwort.rar"])
def test_password_is_explained(tmp_path, name):
    with pytest.raises(BookError, match="Passwort"):
        with Book(DATA / name, "zip") as book:
            book.read(book.pages()[0])
    with pytest.raises(BookError, match="Passwort"):
        RarCache(tmp_path / "cbr", 10**8).open("1", DATA / name, ["x"] * 4)
    assert list((tmp_path / "cbr").iterdir()) == []


@pytest.mark.parametrize("name", SOLID)
def test_truncated_archive(tmp_path, name):
    broken = tmp_path / "x.cbr"
    broken.write_bytes((DATA / name).read_bytes()[:300])
    with pytest.raises(BookError):
        RarCache(tmp_path / "cbr", 10**8).open("1", broken, ["x"] * 4)


@pytest.mark.parametrize("name", SOLID)
def test_too_large_for_cache(tmp_path, name):
    with pytest.raises(BookError, match="zu groß"):
        RarCache(tmp_path / "cbr", 100).open("1", DATA / name, ["x"] * 4)


def test_cache_drops_oldest_book(tmp_path):
    with Book(DATA / SOLID[1], "zip") as book:
        pages = book.pages()
    cache = RarCache(tmp_path / "cbr", 1600)
    for key in "123":
        cache.open(key, DATA / SOLID[1], pages)
    kept = {d.name for d in (tmp_path / "cbr").iterdir()}
    assert "3" in kept and "1" not in kept


def test_wrong_extensions_and_api(config, db, app_client):
    folder = config.media_dir / "Serie"
    make_cbz(folder / "1 eigentlich zip.cbr")
    shutil.copy(DATA / SOLID[0], folder / "2.cbr")
    shutil.copy(DATA / SOLID[1], folder / "3 eigentlich rar.cbz")
    scan(db, config.media_dir)
    client = app_client()
    series = client.get("/api/series").json()[0]
    books = client.get(f"/api/series/{series['id']}").json()["books"]
    assert [(b["error"], b["page_count"]) for b in books] == [(None, 3), (None, 4), (None, 4)]
    for book in books:
        assert client.get(f"/api/books/{book['id']}/cover").status_code == 200
        assert client.get(f"/api/books/{book['id']}").json()["dimensions"][0][0] > 0
        assert client.get(f"/api/books/{book['id']}/pages/2").status_code == 200


def test_missing_tool_is_retried(config, db, monkeypatch):
    shutil.copy(DATA / SOLID[0], config.media_dir / "a.cbr")
    monkeypatch.setitem(rar.ENV, "PATH", "/nirgends")
    monkeypatch.setenv("PATH", "/nirgends")
    assert scan(db, config.media_dir)["errors"] == 1
    assert "lsar" in db.execute("SELECT error FROM books").fetchone()[0]
    monkeypatch.undo()
    assert scan(db, config.media_dir)["errors"] == 1
    assert scan(db, config.media_dir, retry_broken=True)["errors"] == 0
