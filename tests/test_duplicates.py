import shutil
import time

from conftest import make_cbz

from yomibako.duplicates import SAMPLES, fingerprint

URL = "/api/admin/duplicates"


def search(client):
    assert client.post(URL).status_code == 202
    while (result := client.get(URL).json())["running"]:
        time.sleep(0.01)
    return result


def names(groups):
    return [[f["path"].split("/media/")[1] for f in group] for group in groups]


def test_finds_copies_and_double_volumes(app_client, config):
    media = config.media_dir
    one = make_cbz(media / "A" / "Band 1.cbz")
    (media / "B").mkdir()
    shutil.copy(one, media / "B" / "ganz anders.cbz")
    make_cbz(media / "A" / "Band 2 [X].cbz", pages=4)
    make_cbz(media / "A" / "Band 2 [Y].cbz", pages=5)
    same_size = bytearray(one.read_bytes())
    same_size[50] ^= 1
    (media / "A" / "Band 3.cbz").write_bytes(same_size)
    # Lokale Kopien fasst Yomibako selbst zusammen.
    (config.upload_dir / "A").mkdir(parents=True)
    shutil.copy(one, config.upload_dir / "A" / "Band 1.cbz")
    client = app_client()
    assert client.get(URL).json()["finished_at"] is None
    result = search(client)
    assert names(result["identical"]) == [["A/Band 1.cbz", "B/ganz anders.cbz"]]
    assert names(result["similar"]) == [["A/Band 2 [X].cbz", "A/Band 2 [Y].cbz"]]
    assert result["error"] is None

    book = next(
        b
        for s in client.get("/api/series").json()
        if s["title"] == "B"
        for b in client.get(f"/api/series/{s['id']}").json()["books"]
    )
    client.put(f"/api/books/{book['id']}/progress", json={"page": 1})
    assert [f["used"] for f in client.get(URL).json()["identical"][0]] == [False, True]

    # Aufgeräumt: Nach dem nächsten Scan verschwindet das Paar aus dem Ergebnis.
    one.unlink()
    client.post("/api/admin/scan")
    while client.get("/api/admin/scan").json()["running"]:
        time.sleep(0.01)
    assert client.get(URL).json()["identical"] == []
    assert (media / "B" / "ganz anders.cbz").exists()


def test_nas_is_off(app_client, config):
    one = make_cbz(config.media_dir / "A" / "1.cbz")
    shutil.copy(one, config.media_dir / "A" / "2.cbz")
    client = app_client()
    client.app.state.duplicates.probe.online = lambda wait=0: False
    assert "NAS" in search(client)["error"]


def test_fingerprint_covers_begin_middle_and_end(tmp_path):
    file = tmp_path / "x"
    data = bytearray(5_000_000)
    file.write_bytes(data)
    before = fingerprint(file)
    step = (len(data) - 65536) // (SAMPLES - 1)
    for position in (0, step * 7 + 9, len(data) - 1):
        changed = bytearray(data)
        changed[position] = 1
        file.write_bytes(changed)
        assert fingerprint(file) != before
    file.write_bytes(b"")
    assert fingerprint(file)
