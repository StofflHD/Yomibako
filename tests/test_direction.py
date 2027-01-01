import io
import random
import sqlite3
import zipfile

import pytest
from PIL import Image, ImageDraw, ImageOps

from yomibako import anilist, direction
from yomibako import db as database
from yomibako.scanner import ScanWorker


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
    assert set(mangas) == {"Einzeln", "Serie", "Grau", "Testserie", "Einzelband"}
    # Lose Bücher führen direkt zum Buch, Serien zur Serie.
    home = admin.get("/api/home").json()
    assert {e["title"]: "series_id" in e for e in home["new_mangas"]}["Einzeln"]
    assert not any("series_id" in e for e in home["new_comics"] if e["title"] == "Bunt")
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
