import io
import random
import sqlite3
import zipfile

import pytest
from conftest import make_cbz
from PIL import Image, ImageDraw, ImageOps

from yomibako import anilist, direction
from yomibako import db as database
from yomibako.scanner import ScanWorker, scan


def draw(colors, seed=0, tint=None, fmt="JPEG"):
    """Seite aus zufälligen Flächen, auf Wunsch auf vergilbtem Papier."""
    rng = random.Random(seed)
    page = Image.new("RGB", (300, 450), "white")
    canvas = ImageDraw.Draw(page)
    for _ in range(25):
        x, y = rng.randrange(300), rng.randrange(450)
        canvas.rectangle([x, y, x + 90, y + 90], fill=rng.choice(colors), outline="black", width=3)
    if tint:
        page = ImageOps.colorize(page.convert("L"), "#20180c", tint)
    out = io.BytesIO()
    page.save(out, fmt)
    return out.getvalue()


GREY = ["white", "black", "#777", "#bbb"]
BRIGHT = ["#c33", "#36a", "#eb5", "#494", "#eca"]


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        (draw(GREY), False),
        (draw(GREY, tint="#eedfb8"), False),
        (draw(GREY, tint="#f7c9a0"), False),
        (draw(BRIGHT), True),
        (draw(["#248", "#d72", "#111"]), True),
        (draw(["#765", "#986", "#456", "#a87"]), True),
        (draw(GREY, fmt="PNG"), False),
    ],
)
def test_colorful(page, expected):
    assert direction.colorful(page) is expected


def book(path, kinds, info=""):
    """Je Zeichen eine Seite: c farbig, g grau."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for n, kind in enumerate(kinds):
            archive.writestr(f"{n:03}.jpg", draw(BRIGHT if kind == "c" else GREY, n))
        if info:
            archive.writestr("ComicInfo.xml", f"<ComicInfo>{info}</ComicInfo>")


@pytest.fixture
def read(admin, library):
    """Legt Bücher an und liefert die Leserichtung beim Öffnen."""

    def run(path, *args):
        book(library.upload_dir / path, *args)
        admin.app.state.scanner.scan_local()
        return opened(admin, path.split("/")[-2])

    return run


def opened(client, title):
    found = client.get("/api/series", params={"q": title}).json()
    (item,) = [s for s in found if s["title"] == title]
    first = client.get(f"/api/series/{item['id']}").json()["books"][0]
    return client.get(f"/api/books/{first['id']}").json()["default_direction"]


def test_pages_decide(read):
    assert read("Held/1.cbz", "c" * 20) == "ltr"
    assert read("Ninja/1.cbz", "g" * 20) == "rtl"
    assert read("Farbstart/1.cbz", "cccc" + "g" * 20) == "rtl"  # farbige Seiten am Anfang
    assert read("Rückblende/1.cbz", "c" * 14 + "gg" + "c" * 8) == "ltr"
    assert read("Kurz/1.cbz", "ccc") == "rtl"  # zu wenig zum Urteilen


def test_better_hints_go_first(read):
    assert read("Bunt/1.cbz", "c" * 20, "<Manga>Yes</Manga>") == "rtl"
    assert read("Noir/1.cbz", "g" * 20, "<Manga>No</Manga>") == "ltr"
    assert read("Comics/Grau/1.cbz", "g" * 20) == "ltr"
    assert read("Manga/Farbig/1.cbz", "c" * 20) == "rtl"


def test_country_from_anilist(read, admin, db):
    assert read("Turm/1.cbz", "g" * 20) == "rtl"
    (series_id,) = db.execute("SELECT id FROM series WHERE title = 'Turm'").fetchone()
    found = {"id": 7, "title": {"english": "Turm"}, "countryOfOrigin": "KR"}
    anilist.store(db, series_id, anilist.convert(found), cover=False)
    assert opened(admin, "Turm") == "ltr"


def test_judged_once_and_corrected_by_hand(read, admin, db, monkeypatch):
    assert read("Held/1.cbz", "c" * 20) == "ltr"
    monkeypatch.setattr(direction, "look", lambda *_: pytest.fail("schon angesehen"))
    assert opened(admin, "Held") == "ltr"
    (series_id,) = db.execute("SELECT id FROM series WHERE title = 'Held'").fetchone()
    url = f"/api/admin/series/{series_id}"
    assert admin.patch(url, json={"direction": "rtl"}).status_code == 204
    assert opened(admin, "Held") == "rtl"
    assert admin.get(f"/api/series/{series_id}").json()["direction"] == "rtl"
    assert admin.patch(url, json={"direction": "oben"}).status_code == 422
    admin.patch(url, json={"direction": ""})
    assert opened(admin, "Held") == "ltr"


def test_old_settings_become_automatic(tmp_path, monkeypatch):
    """Die Ansicht zu ändern hat früher auch die Vorgabe der Richtung festgehalten."""
    path = tmp_path / "alt.db"
    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:10])
        database.migrate(path)
    db = sqlite3.connect(path)
    db.execute(
        "INSERT INTO users (id, username, password_hash, role, created_at)"
        " VALUES (1, 'a', 'x', 'reader', 0)"
    )
    for number, given, chosen in ((1, None, "rtl"), (2, None, "ltr"), (3, "ltr", "ltr")):
        db.execute(
            "INSERT INTO series (id, path, title, sort_key, search, updated_at, direction)"
            " VALUES (?, ?, '', '', '', 0, ?)",
            (number, str(number), given),
        )
        db.execute(
            "INSERT INTO series_settings (user_id, series_id, mode, direction, fit)"
            " VALUES (1, ?, 'double', ?, 'page')",
            (number, chosen),
        )
    db.commit()
    database.migrate(path)
    rows = db.execute("SELECT direction FROM series_settings ORDER BY series_id").fetchall()
    db.close()
    assert [r[0] for r in rows] == ["auto", "ltr", "auto"]


def names(client, kind):
    return [e["title"] for e in client.get("/api/home").json()[f"new_{kind}"]]


def test_home_splits_mangas_and_comics(admin, library, db):
    for n in range(1, 10):
        book(library.upload_dir / "Comic's" / f"Held {n}.cbz", "g")
    book(library.upload_dir / "Manga's" / "Einzeln.cbz", "c" * 20)
    book(library.upload_dir / "Manga’s" / "Serie" / "1.cbz", "c" * 20)
    worker = admin.app.state.scanner
    worker.scan_local()
    book(library.upload_dir / "Bunt" / "1.cbz", "c" * 20)
    book(library.upload_dir / "Grau" / "1.cbz", "g" * 20)
    worker.scan_local()
    worker.judge_series()
    comics, mangas = names(admin, "comics"), names(admin, "mangas")
    assert len(comics) == 7
    assert comics == ["Bunt", *(f"Held {n}" for n in range(9, 3, -1))]
    listed = {s["title"]: s["comic"] for s in admin.get("/api/series").json()}
    assert listed["Held 1"] and listed["Bunt"] and not listed["Serie"] and not listed["Grau"]
    assert set(mangas) == {"Einzeln", "Serie", "Grau", "Testserie", "Einzelband"}
    # Von AniList zugeordnet: auch farbig und aus Korea ein Manga
    (series_id,) = db.execute("SELECT id FROM series WHERE title = 'Bunt'").fetchone()
    found = {"id": 7, "title": {"english": "Bunt"}, "countryOfOrigin": "KR"}
    anilist.store(db, series_id, anilist.convert(found), cover=False)
    assert "Bunt" in names(admin, "mangas")


def test_judges_each_series_once(library, monkeypatch):
    worker = ScanWorker(library)
    asked = []
    monkeypatch.setattr(direction, "look", lambda book, _: asked.append(book.path.name))
    worker.judge_series()
    assert sorted(asked) == ["Band 1.cbz", "Einzelband.cbz"]
    worker.judge_series()
    assert len(asked) == 2


def test_loose_books_are_split_up_after_an_update(admin, library, db, monkeypatch):
    for name in ("Held.cbz", "Fee.cbz", "Reihe/1.cbz", "Reihe/2.cbz"):
        make_cbz(library.upload_dir / "Comic's" / name)
        make_cbz(library.media_dir / "Manga's" / name)
    worker = admin.app.state.scanner
    with monkeypatch.context() as patch:
        patch.setattr(direction, "is_collection", lambda _: False)  # Stand bis 0.26
        worker.scan_local()
        scan(db, library.media_dir)
    (old,) = [s for s in admin.get("/api/series").json() if s["title"] == "Comic's"]
    books = admin.get(f"/api/series/{old['id']}").json()["books"]
    assert [b["title"] for b in books] == ["Fee", "Held"]
    held = books[1]["id"]
    admin.put(f"/api/books/{held}/progress", json={"page": 1})
    admin.put(f"/api/series/{old['id']}/favorite")
    settings = {"mode": "double", "direction": "ltr", "fit": "width", "crop": True}
    admin.put(f"/api/series/{old['id']}/settings", json=settings)
    admin.patch(f"/api/admin/series/{old['id']}", json={"summary": "Alles Mögliche"})

    worker.scan_local()  # teilt auch die vom NAS auf, ohne sie zu lesen
    found = [s["title"] for s in admin.get("/api/series").json()]
    assert "Comic's" not in found and "Manga's" not in found
    # Gleichnamige vom NAS und aus dem lokalen Ordner gehören weiter zusammen.
    assert found.count("Held") == found.count("Fee") == found.count("Reihe") == 1
    detail = admin.get(f"/api/books/{held}").json()
    assert (detail["page"], detail["settings"], detail["next"]) == (1, settings, None)
    series = admin.get(f"/api/series/{detail['series_id']}").json()
    assert (series["title"], series["favorite"], series["summary"]) == ("Held", 1, "")
    before = [tuple(r) for r in db.execute("SELECT id, series_id, shelf_id FROM books")]
    scan(db, library.media_dir)
    worker.scan_local()
    assert before == [tuple(r) for r in db.execute("SELECT id, series_id, shelf_id FROM books")]


def test_moving_in_and_out_of_a_collection(admin, library, db):
    for n in (1, 2):
        make_cbz(library.upload_dir / "Reihe" / f"Band {n}.cbz")
    admin.app.state.scanner.scan_local()

    def shelves():
        rows = db.execute(
            "SELECT b.id, s.path FROM books b JOIN series s ON s.id = b.shelf_id"
            " WHERE b.path LIKE '@lokal/%' AND NOT b.missing ORDER BY b.path"
        )
        return [tuple(r) for r in rows]

    before = shelves()
    assert [path for _, path in before] == ["@lokal/Reihe"] * 2
    for source, target, expected in (
        ("Reihe", "Comics", ["@lokal/Comics/Band 1.cbz", "@lokal/Comics/Band 2.cbz"]),
        ("Comics", "Reihe", ["@lokal/Reihe"] * 2),
    ):
        body = {"path": source, "name": target}
        assert admin.post("/api/admin/files/rename", json=body).status_code in (200, 204)
        assert [path for _, path in shelves()] == expected
        assert [n for n, _ in shelves()] == [n for n, _ in before]
