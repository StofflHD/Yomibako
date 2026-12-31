import gzip
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from yomibako import translator
from yomibako.anilist import convert, store
from yomibako.translator import TranslatorError, model_file


@pytest.fixture
def mozilla(monkeypatch):
    """Liefert statt des Modells ein paar Bytes."""
    packed, asked = gzip.compress(b"modell"), []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(packed)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(translator, "BASE", f"http://127.0.0.1:{server.server_port}/")
    files = {"model": ("m.gz", hashlib.sha256(packed).hexdigest()), "vocab": ("v.gz", "0" * 64)}
    monkeypatch.setattr(translator, "FILES", files)
    monkeypatch.setattr("yomibako.app.FILES", files)
    yield asked
    server.shutdown()
    server.server_close()


def test_model_is_downloaded_once_and_checked(mozilla, tmp_path, monkeypatch):
    old = tmp_path / "model-alt"
    old.write_bytes(b"alt")
    assert model_file(tmp_path, "model").read_bytes() == b"modell"
    model_file(tmp_path, "model")
    assert mozilla == ["/m.gz"] and not old.exists()
    with pytest.raises(TranslatorError, match="beschädigt"):
        model_file(tmp_path, "vocab")
    monkeypatch.setattr(translator, "BASE", "http://127.0.0.1:9/")
    with pytest.raises(TranslatorError, match="herunterladen"):
        model_file(tmp_path, "vocab")
    assert len(list(tmp_path.iterdir())) == 1


def test_model_route(mozilla, admin, reader):
    assert admin.get("/api/admin/translator/model").content == b"modell"
    assert admin.get("/api/admin/translator/vocab").status_code == 502
    assert admin.get("/api/admin/translator/passwd").status_code == 404
    assert reader.get("/api/admin/translator/model").status_code == 403


def test_translation_is_kept_for_everyone(admin, reader, db):
    admin.put("/api/admin/metadata", json={"enabled": True})
    number = next(s["id"] for s in admin.get("/api/series").json() if s["title"] == "Testserie")
    media = convert({"id": 7, "description": "Hello.", "status": None})
    store(db, number, media, False)
    url = "/api/admin/metadata"
    expected = [{"series_id": number, "anilist_id": 7, "summary": "Hello."}]
    assert admin.get(f"{url}/untranslated").json() == expected
    # Veraltet: Die Serie gehört inzwischen zu einem anderen Eintrag.
    admin.put(f"{url}/{number}/translation", json={"anilist_id": 6, "text": "Falsch."})
    assert admin.get(f"{url}/untranslated").json() == expected
    admin.put(f"{url}/{number}/translation", json={"anilist_id": 7, "text": "Hallo."})
    assert admin.get(f"{url}/untranslated").json() == []
    detail = reader.get(f"/api/series/{number}").json()
    assert (detail["summary"], detail["summary_de"]) == ("Hello.", "Hallo.")
    store(db, number, media | {"summary": "New."}, False)  # neu zugeordnet, neu übersetzen
    assert not reader.get(f"/api/series/{number}").json()["translated"]
