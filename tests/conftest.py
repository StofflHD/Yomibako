import io
import os
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from yomibako import auth
from yomibako import db as database
from yomibako.app import create_app
from yomibako.config import Config
from yomibako.scanner import scan

HEADERS = {"X-Yomibako": "1"}
auth._N = 2**4  # Passwort-Hashes nur im Test billig machen


def image(width=60, height=90, color="white", fmt="JPEG"):
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, fmt)
    return out.getvalue()


def make_cbz(path, pages=3, info=None, names=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name in names or [f"{n}.jpg" for n in range(1, pages + 1)]:
            archive.writestr(name, image())
        if info:
            archive.writestr("ComicInfo.xml", f"<ComicInfo>{info}</ComicInfo>")
    # Eindeutige Zeitstempel, damit Umbenennungen erkennbar sind.
    make_cbz.clock += 1_000_000_000
    os.utime(path, ns=(make_cbz.clock, make_cbz.clock))
    return path


make_cbz.clock = 1_700_000_000_000_000_000


@pytest.fixture
def config(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    config = Config(media_dir=media, data_dir=tmp_path / "data", scan_interval=0)
    database.migrate(config.db_path)
    return config


@pytest.fixture
def db(config):
    connection = database.connect(config.db_path)
    yield connection
    connection.close()


@pytest.fixture
def library(config, db):
    for n in (1, 2, 10):
        make_cbz(config.media_dir / "Testserie" / f"Band {n}.cbz")
    make_cbz(config.media_dir / "Einzelband.cbz", pages=1)
    scan(db, config.media_dir)
    return config


@pytest.fixture
def app(library, db):
    auth.create_user(db, "chef", "geheim-123", "admin")
    auth.create_user(db, "leser", "geheim-456", "reader")
    return create_app(library)


@pytest.fixture
def login(app):
    clients = []

    def _login(name, password):
        client = TestClient(app, headers=HEADERS)
        client.__enter__() if not clients else None
        clients.append(client)
        response = client.post("/api/login", json={"username": name, "password": password})
        assert response.status_code == 200, response.text
        return client

    yield _login
    if clients:
        clients[0].__exit__(None, None, None)


@pytest.fixture
def admin(login):
    client = login("chef", "geheim-123")
    while client.get("/api/admin/scan").json()["running"]:
        time.sleep(0.01)
    return client


@pytest.fixture
def reader(admin, login):
    return login("leser", "geheim-456")


@pytest.fixture
def app_client(config, db):
    """Client für eine Bibliothek, die der Test selbst zusammenstellt."""
    clients = []

    def _client():
        auth.create_user(db, "chef", "geheim-123", "admin")
        client = TestClient(create_app(config), headers=HEADERS)
        client.__enter__()
        clients.append(client)
        client.post("/api/login", json={"username": "chef", "password": "geheim-123"})
        while client.get("/api/admin/scan").json()["running"]:
            time.sleep(0.01)
        return client

    yield _client
    for client in clients:
        client.__exit__(None, None, None)
