import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from conftest import HEADERS

from yomibako import options

URL = "/api/admin/options"


@pytest.fixture
def env(tmp_path, monkeypatch):
    for name in ("media", "data", "data/uploads", "backup"):
        (tmp_path / name).mkdir(exist_ok=True)
    for name in options.KINDS:
        monkeypatch.delenv(f"YOMIBAKO_{name.upper()}", raising=False)
    monkeypatch.setenv("YOMIBAKO_MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("YOMIBAKO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("YOMIBAKO_SCAN_INTERVAL", "7")
    return tmp_path


def change(**changes):
    options.save(options.load(), changes)
    return options.load()


def test_changes_override_the_env(env):
    config = change(scan_interval=0, cache_mb=500, backup_copy_dir=f" {env}/backup ")
    assert (config.scan_interval, config.cache_mb) == (0, 500)
    assert config.backup_copy_dir == env / "backup"
    assert config.base["scan_interval"] == 7
    config = change(scan_interval=7, backup_copy_dir="")
    # Gleich wie in der .env heißt: Ab jetzt gilt wieder sie.
    assert json.loads(config.options_file.read_text()) == {"cache_mb": 500}
    assert config.backup_copy_dir is None


def test_empty_overrides_the_env_too(env, monkeypatch):
    monkeypatch.setenv("YOMIBAKO_BACKUP_COPY_DIR", str(env / "backup"))
    assert change(backup_copy_dir="").backup_copy_dir is None
    assert change(backup_copy_dir=str(env / "backup")).backup_copy_dir == env / "backup"


def test_folders_are_checked(env):
    (env / "media" / "drin").mkdir()
    (env / "link").symlink_to(env / "media")
    for changes in (
        {"media_dir": ""},
        {"media_dir": "media"},
        {"media_dir": f"{env}/fehlt"},
        {"upload_dir": ""},
        {"upload_dir": f"{env}/media"},
        {"upload_dir": f"{env}/media/drin"},
        {"upload_dir": f"{env}/link/drin"},
        {"media_dir": f"{env}/data"},
        {"backup_copy_dir": f"{env}/link"},
        {"trusted_proxies": "192.168.1.20, proxy"},
        {"trusted_proxies": "*"},
        {"host": "localhost"},
        {"host": "192.0.2.1"},
    ):
        with pytest.raises(options.OptionError):
            change(**changes)
    assert not options.load().options_file.exists()
    assert change(trusted_proxies="192.168.1.20, 10.0.0.0/8").trusted_proxies


@pytest.mark.parametrize("text", ["{", "[]", '{"port": "abc"}', '{"port": null}'])
def test_damaged_file_falls_back_to_the_env(env, text):
    options.load().options_file.write_text(text)
    assert options.load().port == 8080


def test_busy_port(env):
    with socket.socket() as other:
        other.bind(("0.0.0.0", 0))
        other.listen()
        port = other.getsockname()[1]
        with pytest.raises(options.OptionError):
            change(port=port)
        # Ist er erst später belegt, bleibt Yomibako unter der alten Adresse erreichbar.
        options.write(options.load().options_file, {"port": port})
        config = options.load()
        options.ensure_reachable(config)
        assert config.port == 8080


def test_api(admin, reader, config):
    shown = admin.get(URL).json()
    assert shown["values"]["media_dir"] == shown["env"]["media_dir"] == str(config.media_dir)
    assert "data_dir" in shown["values"] and "data_dir" not in shown["env"]
    assert reader.get(URL).status_code == reader.patch(URL, json={}).status_code == 403
    for wrong in (
        {"data_dir": "/tmp"},
        {"port": 0},
        {"scan_interval": -1},
        {"cache_mb": None},
        {"media_dir": "/gibt/es/nicht"},
    ):
        assert admin.patch(URL, json=wrong).status_code == 422, wrong
    calls = []
    admin.app.state.restart = lambda: calls.append(1)
    assert admin.patch(URL, json={"session_days": 9}).status_code == 204
    assert calls and json.loads(config.options_file.read_text()) == {"session_days": 9}


def test_missing_upload_folder_does_not_stop_the_server(env):
    from fastapi.testclient import TestClient

    from yomibako.app import create_app

    (env / "datei").touch()
    options.write(options.load().options_file, {"upload_dir": f"{env}/datei/weg"})
    with TestClient(create_app(options.load()), headers=HEADERS) as client:
        assert client.get("/api/health").status_code == 200


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_server_restarts_itself(env):
    """Der echte Server: speichern, neu starten, auch auf einem anderen Port."""
    first, second = free_port(), free_port()
    environ = os.environ | {"YOMIBAKO_HOST": "127.0.0.1", "YOMIBAKO_PORT": str(first)}
    run = [sys.executable, "-m", "yomibako"]
    subprocess.run(
        [*run, "user-add", "--admin", "--stdin", "chef"],
        input=b"geheim-123",
        env=environ,
        check=True,
    )
    server = subprocess.Popen([*run, "serve"], env=environ)
    client = httpx.Client(headers=HEADERS)

    def wait(port, before=None):
        for _ in range(100):
            try:
                answer = client.get(f"http://127.0.0.1:{port}{URL}")
                if answer.status_code == 401 or answer.json()["started"] != before:
                    return answer
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        raise AssertionError("antwortet nicht")

    try:
        wait(first)
        login = {"username": "chef", "password": "geheim-123"}
        assert client.post(f"http://127.0.0.1:{first}/api/login", json=login).status_code == 200
        before = wait(first).json()
        url = f"http://127.0.0.1:{first}{URL}"
        assert client.patch(url, json={"scan_interval": 3}).status_code == 204
        after = wait(first, before["started"]).json()
        assert (after["values"]["scan_interval"], after["env"]["scan_interval"]) == (3, 7)
        assert client.patch(url, json={"port": second}).status_code == 204
        assert wait(second).json()["values"]["port"] == second
        shown = subprocess.run([*run, "address"], env=environ, capture_output=True, text=True)
        assert shown.stdout.strip() == f"127.0.0.1:{second}"
        subprocess.run([*run, "settings-reset"], env=environ, check=True)
        assert options.load().scan_interval == 7
    finally:
        client.close()
        server.terminate()
        code = server.wait(20)
    assert code in (0, -15)
