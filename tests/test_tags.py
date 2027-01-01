import json
import zipfile

import pytest
from conftest import make_cbz

from yomibako import db as database
from yomibako import tags
from yomibako.archive import Book, parse_info
from yomibako.scanner import scan


def listed(client, title):
    return next(s for s in client.get("/api/series").json() if s["title"] == title)


def overview(client, title="Testserie"):
    number = listed(client, title)["id"]
    return client.get(f"/api/admin/series/{number}/tags").json()


def edit(client, ids, values):
    return client.patch("/api/admin/tags", json={"books": ids, "values": values})


def test_edit_hide_and_reset(config, db, app_client):
    make_cbz(
        config.media_dir / "Blume" / "b1.cbz",
        info="<Series>Blume</Series><Volume>1</Volume><Writer>Aki</Writer><Month>-1</Month>",
    )
    make_cbz(config.media_dir / "Blume" / "b2.cbz")
    client = app_client()
    first, second = overview(client, "Blume")
    assert first["info"] == {"series": "Blume", "volume": "1", "writer": "Aki"}
    assert (first["edited"], first["local"], first["writable"]) == (False, False, False)

    values = {"volume": " 02 ", "title": "Der\nAnfang", "writer": "", "genre": "Drama"}
    assert edit(client, [first["id"]], values).status_code == 204
    now = overview(client, "Blume")[0]
    assert now["title"] == "Band 2: Der Anfang" and now["edited"]
    assert now["info"] == {
        "series": "Blume",
        "volume": "2",
        "title": "Der Anfang",
        "genre": "Drama",
    }
    # Ein erneuter Scan behält die Änderung, auch wenn sich die Datei ändert.
    make_cbz(
        config.media_dir / "Blume" / "b1.cbz",
        info="<Series>Blume</Series><Volume>1</Volume><Publisher>Neu</Publisher>",
    )
    scan(db, config.media_dir)
    now = overview(client, "Blume")[0]
    assert (now["info"]["volume"], now["info"]["publisher"]) == ("2", "Neu")

    # Mehrere auf einmal
    edit(client, [first["id"], second["id"]], {"publisher": "Verlag"})
    assert [b["info"]["publisher"] for b in overview(client, "Blume")] == ["Verlag"] * 2
    assert edit(client, [first["id"]], None).status_code == 204
    now = overview(client, "Blume")[0]
    assert now["info"]["publisher"] == "Neu" and not now["edited"]


def test_bad_values(admin, reader):
    book = overview(admin)[0]["id"]
    for values in ({"month": "13"}, {"year": "früher"}, {"count": "٣"}, {"quatsch": "x"}):
        assert edit(admin, [book], values).status_code == 400, values
    assert edit(reader, [book], {"title": "x"}).status_code == 403
    # Zeichen, die es in XML nicht gibt
    edit(admin, [book], {"title": "a\x00b\x1f"})
    assert overview(admin)[0]["info"]["title"] == "ab"


def test_readers_see_details_but_not_of_locked_books(admin, reader):
    book = overview(admin)[0]["id"]
    edit(admin, [book], {"summary": "Worum es geht"})
    assert reader.get(f"/api/books/{book}/info").json() == {"summary": "Worum es geht"}
    series = reader.get(f"/api/series/{listed(reader, 'Testserie')['id']}").json()
    assert [b["described"] for b in series["books"]] == [True, False, False]
    admin.post("/api/admin/locks", json={"path": "Testserie"})
    assert reader.get(f"/api/books/{book}/info").status_code == 404


@pytest.fixture
def local(config, app_client):
    path = config.upload_dir / "Nacht" / "scan_007 (2016).cbz"
    make_cbz(path, names=["b/2.jpg", "b/1.jpg"], info="<Manga>No</Manga><Custom>x</Custom>")
    with zipfile.ZipFile(path, "a") as archive:
        archive.comment = b"Kommentar"
    return path, app_client()


def test_write_into_a_local_file(local):
    path, client = local
    (book,) = overview(client, "Nacht")
    assert book["local"] and book["writable"] and book["new_name"] is None
    client.put(f"/api/books/{book['id']}/progress", json={"page": 1})
    with zipfile.ZipFile(path) as archive:
        before = {n: archive.read(n) for n in archive.namelist() if n.endswith("jpg")}
    values = {"series": "Nacht & Tag", "volume": "2016", "number": "7", "summary": "a\nb"}
    edit(client, [book["id"]], values)
    assert client.post(f"/api/admin/books/{book['id']}/tags/write").status_code == 204
    with zipfile.ZipFile(path) as archive:
        assert archive.comment == b"Kommentar"
        assert {n: archive.read(n) for n in archive.namelist() if n.endswith("jpg")} == before
        xml = archive.read("ComicInfo.xml")
    assert b"<Custom>x</Custom>" in xml and xml.count(b"<Number>") == 1
    assert parse_info(xml) == values | {"direction": "ltr"}
    assert [p.name for p in path.parent.iterdir()] == [path.name]

    # Gleiches Buch, gleicher Lesestand, und ein Scan findet nichts Neues.
    (now,) = overview(client, "Nacht & Tag (2016)")
    assert now["id"] == book["id"] and not now["edited"] and now["title"] == "Nr. 7"
    assert client.app.state.scanner.scan_local()["changed"] == 0
    assert client.get(f"/api/books/{book['id']}").json()["page"] == 1
    assert client.get(f"/api/books/{book['id']}/pages/1").status_code == 200

    assert now["new_name"] == "Nacht & Tag (2016) 007.cbz"
    answer = client.post(f"/api/admin/books/{book['id']}/tags/rename")
    assert answer.json() == {"name": "Nacht & Tag (2016) 007.cbz"}
    (now,) = overview(client, "Nacht & Tag (2016)")
    assert (now["id"], now["file"], now["new_name"]) == (book["id"], answer.json()["name"], None)


def test_the_nas_is_never_changed(admin, library):
    book = overview(admin)[0]["id"]
    edit(admin, [book], {"series": "Neu", "number": "1"})
    files = sorted(library.media_dir.rglob("*"))
    before = [(f, f.stat().st_mtime_ns) for f in files]
    for action in ("write", "rename"):
        assert admin.post(f"/api/admin/books/{book}/tags/{action}").status_code == 409
    assert [(f, f.stat().st_mtime_ns) for f in sorted(library.media_dir.rglob("*"))] == before


def test_failed_write_keeps_the_file(local, monkeypatch):
    path, client = local
    (book,) = overview(client, "Nacht")
    raw = path.read_bytes()
    monkeypatch.setattr(
        tags, "copy_entry", lambda source, target, entry: target.writestr(entry, b"")
    )
    assert client.post(f"/api/admin/books/{book['id']}/tags/write").status_code == 500
    assert path.read_bytes() == raw
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_xml_with_namespace_and_broken_xml():
    old = b'<ComicInfo xmlns="urn:x"><Title>a</Title><Title>b</Title><Year>1</Year></ComicInfo>'
    new = tags.to_xml({"title": "c"}, old)
    assert parse_info(new) == {"title": "c"} and new.count(b"Title>") == 2
    assert parse_info(tags.to_xml({"title": "c"}, b"<kaputt")) == {"title": "c"}


def test_file_names():
    def name(**info):
        return tags.file_name(info, ".CBZ")

    assert name(series="Blume", volume="3") == "Blume Band 03.cbz"
    assert name(series="Blume", volume="3", number="7.5") == "Blume Band 03 Kapitel 007.5.cbz"
    assert name(series="A/B: C?", volume="1999", number="1/2") == "A - B - C - (1999) 001 - 2.cbz"
    assert name(series="Solo", title="Ende") == "Solo - Ende.cbz"
    assert name(series="../..") is None and name(title="x") is None
    assert len(name(series="漫" * 300).encode()) < 220


def test_copies_on_the_nas_stay_hidden(config, db, app_client):
    for folder in (config.media_dir, config.upload_dir):
        make_cbz(folder / "Blume" / "Band 1.cbz")
        make_cbz(folder / "Blume" / "Band 2.cbz")
    client = app_client()
    books = overview(client, "Blume")
    assert len(books) == 2
    edit(client, [b["id"] for b in books], {"series": "Blume", "volume": "5"})
    assert len(overview(client, "Blume")) == 2
    client.app.state.scanner.scan_local()
    assert len(overview(client, "Blume")) == 2


def test_old_databases_read_all_fields_once(config, db, monkeypatch):
    make_cbz(config.media_dir / "S" / "a.cbz", info="<Title>T</Title><Publisher>V</Publisher>")
    make_cbz(config.media_dir / "S" / "b.cbz")
    old = config.data_dir / "alt.db"
    monkeypatch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:11])
    database.migrate(old)
    monkeypatch.undo()
    connection = database.connect(old)
    with connection:
        connection.execute(
            "INSERT INTO series (path, title, sort_key, search, updated_at)"
            " VALUES ('S', 'S', '', '', 0)"
        )
        for name, info in (("a", '{"title":"T"}'), ("b", "{}")):
            stat = (config.media_dir / "S" / f"{name}.cbz").stat()
            connection.execute(
                "INSERT INTO books (series_id, shelf_id, path, kind, size, mtime, title, info,"
                " added_at) VALUES (1, 1, ?, 'zip', ?, ?, '', ?, 0)",
                (f"S/{name}.cbz", stat.st_size, stat.st_mtime_ns, info),
            )
    connection.close()
    database.migrate(old)
    connection = database.connect(old)
    assert scan(connection, config.media_dir)["changed"] == 1
    assert scan(connection, config.media_dir)["changed"] == 0
    row = connection.execute("SELECT info, file_info FROM books WHERE path = 'S/a.cbz'").fetchone()
    assert (
        json.loads(row["info"]) == json.loads(row["file_info"]) == {"title": "T", "publisher": "V"}
    )
    connection.close()


def test_book_reads_own_xml(tmp_path):
    path = make_cbz(tmp_path / "a.cbz")
    tags.write(path, {"title": "Neu"})
    with Book(path, "zip") as book:
        assert book.info() == {"title": "Neu"} and len(book.pages()) == 3
