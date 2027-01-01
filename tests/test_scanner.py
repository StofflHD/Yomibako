import shutil

import pytest
from conftest import image, make_cbz

from yomibako.archive import parse_info
from yomibako.scanner import scan


def books(db, where="NOT missing"):
    return [
        r["path"]
        for r in db.execute(
            f"SELECT b.path FROM books b JOIN series s ON s.id = b.series_id WHERE {where}"
            " ORDER BY s.sort_key, b.position"
        )
    ]


def test_layout_and_natural_order(library, db):
    assert books(db) == [
        "Einzelband.cbz",
        "Testserie/Band 1.cbz",
        "Testserie/Band 2.cbz",
        "Testserie/Band 10.cbz",
    ]
    titles = [r[0] for r in db.execute("SELECT title FROM series ORDER BY sort_key")]
    assert titles == ["Einzelband", "Testserie"]


def test_image_folders_and_loose_cover(config, db):
    chapter = config.media_dir / "Serie" / "Kapitel 1"
    chapter.mkdir(parents=True)
    for n in (1, 2, 10):
        (chapter / f"{n}.png").write_bytes(image(fmt="PNG"))
    (config.media_dir / "Serie" / "cover.jpg").write_bytes(image())
    (config.media_dir / "Serie" / "@eaDir").mkdir()
    (config.media_dir / "Serie" / "@eaDir" / "x.jpg").write_bytes(image())
    scan(db, config.media_dir)
    row = db.execute("SELECT * FROM books").fetchall()
    assert [r["path"] for r in row] == ["Serie/Kapitel 1"]
    assert row[0]["pages"] == '["1.png","2.png","10.png"]'


def test_archive_ignores_junk(config, db):
    names = ["b/2.jpg", "a/10.jpg", "a/9.jpg", "__MACOSX/a/9.jpg", "a/.x.jpg", "info.txt"]
    make_cbz(config.media_dir / "x.cbz", names=names)
    scan(db, config.media_dir)
    assert db.execute("SELECT pages FROM books").fetchone()[0] == '["a/9.jpg","a/10.jpg","b/2.jpg"]'


def test_comicinfo(config, db):
    info = (
        "<Series>Echter Titel</Series><Volume>3</Volume><Title>Anfang</Title>"
        "<Writer>Ä. Autor</Writer><Manga>No</Manga>"
    )
    make_cbz(config.media_dir / "ordner" / "a.cbz", info=info)
    scan(db, config.media_dir)
    series = db.execute("SELECT * FROM series").fetchone()
    assert (series["title"], series["direction"]) == ("Echter Titel", "ltr")
    assert "ä. autor" in series["search"]
    assert db.execute("SELECT title FROM books").fetchone()[0] == "Band 3: Anfang"


def test_comicinfo_rejects_entities():
    with pytest.raises(Exception, match="Entities"):
        parse_info(b'<!DOCTYPE a [<!ENTITY b "c">]><ComicInfo><Title>&b;</Title></ComicInfo>')


def test_broken_archive_is_reported_and_recovers(config, db):
    broken = config.media_dir / "S" / "kaputt.cbz"
    broken.parent.mkdir()
    broken.write_bytes(b"halb kopiert")
    assert scan(db, config.media_dir)["errors"] == 1
    make_cbz(broken)
    assert scan(db, config.media_dir)["errors"] == 0


def test_deleted_book_returns_with_same_id(library, db):
    path = library.media_dir / "Testserie" / "Band 2.cbz"
    before = db.execute("SELECT id FROM books WHERE path LIKE '%Band 2%'").fetchone()[0]
    backup = library.data_dir / "b.cbz"
    shutil.move(path, backup)
    assert scan(db, library.media_dir)["removed"] == 1
    assert "Testserie/Band 2.cbz" not in books(db)
    shutil.move(backup, path)
    scan(db, library.media_dir)
    after = db.execute("SELECT id, missing FROM books WHERE path LIKE '%Band 2%'").fetchone()
    assert tuple(after) == (before, 0)


def test_rename_keeps_identity(library, db):
    ids = {r[0] for r in db.execute("SELECT id FROM books")}
    series = db.execute("SELECT id FROM series WHERE path = 'Testserie'").fetchone()[0]
    (library.media_dir / "Testserie").rename(library.media_dir / "Neuer Name")
    scan(db, library.media_dir)
    assert {r[0] for r in db.execute("SELECT id FROM books")} == ids
    row = db.execute("SELECT * FROM series WHERE id = ?", (series,)).fetchone()
    assert (row["path"], row["title"]) == ("Neuer Name", "Neuer Name")


def test_converted_to_cbz_keeps_identity(config, db):
    folder = config.media_dir / "Serie"
    for name in ("1.cbr", "2.part1.rar", "3.cb7", "3.cbr"):  # am Inhalt erkannt: eigentlich ZIP
        make_cbz(folder / name)
    make_cbz(config.media_dir / "Lose.cbr")
    scan(db, config.media_dir)
    before = {r["path"]: r["id"] for r in db.execute("SELECT id, path FROM books")}
    series = {r["path"]: r["id"] for r in db.execute("SELECT id, path FROM series")}
    for path in folder.iterdir():
        path.unlink()
    (config.media_dir / "Lose.cbr").unlink()
    for name in ("Serie/1", "Serie/2", "Serie/3", "Lose"):
        make_cbz(config.media_dir / f"{name}.cbz", pages=4)
    scan(db, config.media_dir)
    after = {r["path"]: r["id"] for r in db.execute("SELECT id, path FROM books WHERE NOT missing")}
    assert after["Serie/1.cbz"] == before["Serie/1.cbr"]
    assert after["Serie/2.cbz"] == before["Serie/2.part1.rar"]
    assert after["Lose.cbz"] == before["Lose.cbr"]
    assert after["Serie/3.cbz"] not in before.values()  # CB7 oder CBR? Nicht eindeutig.
    row = db.execute("SELECT id FROM series WHERE path = 'Serie'").fetchone()
    assert row["id"] == series["Serie"]


def test_empty_mount_does_not_wipe_library(library, db):
    shutil.rmtree(library.media_dir)
    with pytest.raises(RuntimeError):
        scan(db, library.media_dir)
    library.media_dir.mkdir()
    with pytest.raises(RuntimeError):
        scan(db, library.media_dir)
    assert len(books(db)) == 4


def test_second_scan_changes_nothing(library, db):
    result = scan(db, library.media_dir)
    assert (result["added"], result["changed"], result["removed"]) == (0, 0, 0)
