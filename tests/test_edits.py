import io

from conftest import image, make_cbz
from PIL import Image

from yomibako.anilist import convert, store
from yomibako.scanner import scan


def find(client, title):
    return next((s for s in client.get("/api/series").json() if s["title"] == title), None)


def detail(client, number):
    return client.get(f"/api/series/{number}").json()


def test_edit_and_reset(admin, reader, library, db):
    number = find(admin, "Testserie")["id"]
    url = f"/api/admin/series/{number}"
    assert reader.patch(url, json={"title": "x"}).status_code == 403
    edit = {"title": " Älteres Werk ", "writer": "Aki", "summary_de": "Von Hand."}
    assert admin.patch(url, json=edit).status_code == 204
    for _ in range(2):
        item = detail(reader, number)
        assert (item["title"], item["writer"]) == ("Älteres Werk", "Aki")
        assert item["summary_de"] == item["summary"] == "Von Hand."
        for query in ("testserie", "älteres", "aki"):
            assert [s["id"] for s in reader.get(f"/api/series?q={query}").json()] == [number]
        # Übersteht einen Scan, der die Serie neu berechnet.
        make_cbz(library.media_dir / "Testserie" / "Band 11.cbz")
        scan(db, library.media_dir)
    book = item["books"][0]
    assert reader.get(f"/api/books/{book['id']}").json()["series_title"] == "Älteres Werk"

    admin.patch(url, json={"title": ""})  # der Rest bleibt
    item = detail(reader, number)
    assert (item["title"], item["writer"]) == ("Testserie", "Aki")
    assert admin.patch("/api/admin/series/999", json={"title": "x"}).status_code == 404


def test_edits_win_over_anilist(admin, db):
    number = find(admin, "Testserie")["id"]
    media = convert({"id": 7, "description": "Hello.", "status": None})
    store(db, number, media, False)
    admin.put("/api/admin/metadata", json={"enabled": True})
    url = "/api/admin/metadata"
    admin.put(f"{url}/{number}/translation", json={"anilist_id": 7, "text": "Katzensäge."})
    item = detail(admin, number)
    assert (item["summary"], item["summary_de"]) == ("Hello.", "Katzensäge.")
    assert item["translated"]
    admin.patch(f"/api/admin/series/{number}", json={"summary_de": "Kettensäge."})
    item = detail(admin, number)
    assert (item["summary"], item["summary_de"]) == ("Hello.", "Kettensäge.")
    assert not item["translated"]
    store(db, number, media, False)  # neu zugeordnet: von Hand Geändertes bleibt
    assert admin.get(f"{url}/untranslated").json() == []
    assert detail(admin, number)["summary_de"] == "Kettensäge."


def test_own_cover(admin, reader):
    number = find(admin, "Testserie")["id"]
    url = f"/api/admin/series/{number}/cover"
    assert admin.put(url, content=b"kein Bild").status_code == 422
    assert admin.put(url, content=image(600, 900, "red", "PNG")).status_code == 204
    item = detail(reader, number)
    assert item["own_cover"] and item["art"] == find(reader, "Testserie")["art"]
    cover = Image.open(io.BytesIO(reader.get(f"/api/series/{number}/cover").content))
    assert cover.size == (400, 600) and cover.getpixel((5, 5))[0] > 200
    admin.post("/api/admin/locks", json={"path": "Testserie"})
    assert reader.get(f"/api/series/{number}/cover").status_code == 404
    admin.delete(url)
    assert detail(admin, number)["art"] is None


def test_edits_follow_the_shelf(admin, library, db):
    """Liegt die Serie auch auf dem NAS, zieht die lokale samt Änderungen dorthin um."""
    make_cbz(library.upload_dir / "Neu" / "Band 1.cbz")
    admin.app.state.scanner.scan_local()
    old = find(admin, "Neu")["id"]
    admin.patch(f"/api/admin/series/{old}", json={"title": "Schöner Titel"})
    admin.put(f"/api/series/{old}/favorite")
    make_cbz(library.media_dir / "Neu" / "Band 2.cbz")
    scan(db, library.media_dir)
    item = find(admin, "Schöner Titel")
    assert item["id"] != old and item["book_count"] == 2 and item["favorite"]
