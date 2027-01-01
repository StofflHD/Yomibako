"""Einstellungen des Servers aus der Verwaltung.

Sie liegen in settings.json neben der Datenbank und gehen /etc/yomibako.env vor.
Die .env selbst bleibt unberührt: Setup und Updates führen sie als root aus, der
Dienst darf sie deshalb nicht ändern. Gespeichert wird nur, was von ihr abweicht.
"""

import ipaddress
import json
import logging
import os
import socket
from pathlib import Path

from .config import Config

log = logging.getLogger("yomibako")

KINDS = {
    "media_dir": str,
    "upload_dir": str,
    "backup_copy_dir": str,
    "host": str,
    "port": int,
    "scan_interval": float,
    "cache_mb": int,
    "session_days": int,
    "trusted_proxies": str,
}


class OptionError(Exception):
    """Eine Angabe ergibt keinen Sinn oder würde Yomibako unerreichbar machen."""


def current(config: Config) -> dict:
    return {
        "media_dir": str(config.media_dir),
        "upload_dir": str(config.upload_dir),
        "backup_copy_dir": str(config.backup_copy_dir or ""),
        **{key: getattr(config, key) for key in list(KINDS)[3:]},
    }


def read(config: Config) -> dict:
    """Abweichungen von der .env; Unbrauchbares zählt nicht."""
    try:
        saved = json.loads(config.options_file.read_text())
        return {k: kind(saved[k]) for k, kind in KINDS.items() if k in saved}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError) as exc:
        log.warning("%s ist nicht lesbar, es gilt die .env: %s", config.options_file, exc)
        return {}


def load() -> Config:
    """Konfiguration aus der .env und den Einstellungen der Verwaltung."""
    config = Config()
    config.base = current(config)
    for key, value in read(config).items():
        if key == "media_dir":
            config.media_dir = Path(value)
        elif key in ("upload_dir", "backup_copy_dir"):
            setattr(config, f"own_{key}", value)
        else:
            setattr(config, key, value)
    return config


def save(config: Config, changes: dict) -> None:
    """Prüft und speichert; gilt nach dem nächsten Start."""
    old = current(config)
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in changes.items()}
    changes = {k: v for k, v in changes.items() if v != old[k]}
    base = config.base or old
    # Zurück zur .env geht immer, auch wenn sie etwas Ungewöhnliches enthält.
    check({k: v for k, v in changes.items() if v != base[k]}, old)
    new = old | changes
    if changes.keys() & {"media_dir", "upload_dir", "backup_copy_dir"}:
        check_apart(new)
    write(config.options_file, {k: v for k, v in new.items() if v != base[k]})


def write(file: Path, values: dict) -> None:
    partial = file.with_suffix(".neu")
    partial.write_text(json.dumps(values, ensure_ascii=False, indent=2))
    os.replace(partial, file)


def check(changes: dict, old: dict) -> None:
    for key in ("media_dir", "upload_dir", "backup_copy_dir"):
        if key in changes and (changes[key] or key != "backup_copy_dir"):
            check_folder(changes[key], writable=key != "media_dir")
    if "trusted_proxies" in changes:
        check_proxies(changes["trusted_proxies"])
    if "host" in changes or "port" in changes:
        host, port = changes.get("host", old["host"]), changes.get("port", 0)
        if "host" in changes:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                raise OptionError("Die Adresse muss eine IP-Adresse sein, etwa 0.0.0.0.") from None
        # Auf dem bisherigen Port lauscht Yomibako selbst; dann nur die Adresse probieren.
        if not free(host, 0):
            raise OptionError(f"Die Adresse {host} gehört nicht zu diesem Container.")
        if port and not free(host, port):
            raise OptionError(f"Port {port} ist belegt oder nicht erlaubt.")


def check_folder(path: str, writable: bool) -> None:
    if not path.startswith("/"):
        raise OptionError("Gib den Ordner mit vollem Pfad an, etwa /mnt/backup.")
    if not os.path.isdir(path):
        raise OptionError(f"Den Ordner {path} gibt es im Container nicht.")
    if not os.access(path, os.R_OK | os.X_OK):
        raise OptionError(f"Den Ordner {path} darf Yomibako nicht lesen.")
    if writable and not os.access(path, os.W_OK):
        raise OptionError(f"In den Ordner {path} darf Yomibako nicht schreiben.")


def check_apart(values: dict) -> None:
    """In den Medienordner schreibt Yomibako nie, also auch keine Uploads und Sicherungen."""
    media, upload = (Path(values[k]).resolve() for k in ("media_dir", "upload_dir"))
    if media.is_relative_to(upload) or upload.is_relative_to(media):
        raise OptionError("Medienordner und Ordner für Uploads müssen getrennt sein.")
    copy = values["backup_copy_dir"]
    if copy and Path(copy).resolve().is_relative_to(media):
        raise OptionError("Sicherungen dürfen nicht im Medienordner liegen.")


def check_proxies(text: str) -> None:
    for part in filter(None, map(str.strip, text.split(","))):
        try:
            ipaddress.ip_network(part)
        except ValueError:
            raise OptionError(
                f"„{part}“ ist keine IP-Adresse und kein Netz wie 192.168.1.0/24."
            ) from None


def free(host: str, port: int) -> bool:
    """Ob sich dort lauschen lässt."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((host, port))
            probe.listen(1)
        return True
    except (OSError, OverflowError):
        return False


def ensure_reachable(config: Config) -> None:
    """Lieber unter der Adresse aus der .env erreichbar als gar nicht."""
    own = (config.base["host"], config.base["port"])
    if (config.host, config.port) != own and not free(config.host, config.port):
        log.warning("%s:%s geht nicht, es gilt die .env", config.host, config.port)
        config.host, config.port = own
