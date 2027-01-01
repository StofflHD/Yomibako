"""Konfiguration über Umgebungsvariablen (siehe deploy/yomibako.env.example).

Was die Verwaltung daran ändert, ergänzt options.py.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from .nas import Link, NasPath


def _env(name: str, default: str) -> str:
    return os.environ.get(f"YOMIBAKO_{name}", "").strip() or default


@dataclass
class Config:
    media_dir: Path = field(default_factory=lambda: Path(_env("MEDIA_DIR", "./media")))
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "./data")))
    host: str = field(default_factory=lambda: _env("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8080")))
    # Minuten zwischen zwei Scans; 0 schaltet den automatischen Scan ab.
    scan_interval: float = field(default_factory=lambda: float(_env("SCAN_INTERVAL", "5")))
    # Platz in MB für entpackte CBR-Dateien
    cache_mb: int = field(default_factory=lambda: int(_env("CACHE_MB", "1024")))
    session_days: int = field(default_factory=lambda: int(_env("SESSION_DAYS", "30")))
    # Adressen, deren X-Forwarded-*-Kopfzeilen vertraut wird (Reverse Proxy).
    trusted_proxies: str = field(default_factory=lambda: _env("TRUSTED_PROXIES", "127.0.0.1"))

    # Nur für Tests ohne Internet
    comicvine_url: str = field(
        default_factory=lambda: _env("COMICVINE_URL", "https://comicvine.gamespot.com")
    )
    gcd_url: str = field(default_factory=lambda: _env("GCD_URL", "https://www.comics.org"))
    anilist_url: str = field(
        default_factory=lambda: _env("ANILIST_URL", "https://graphql.anilist.co")
    )

    # In der Verwaltung geändert (siehe options.py); None heißt wie in der .env
    own_upload_dir: str | None = None
    own_backup_copy_dir: str | None = None
    base: dict | None = None  # Werte der .env

    # Im Browser eingerichtete Freigabe; ohne sie gilt media_dir
    share: Link | None = None

    @property
    def media(self) -> Path | NasPath:
        """Wo die Mangas wirklich liegen."""
        return self.share.root if self.share else self.media_dir

    @property
    def nas_file(self) -> Path:
        return self.data_dir / "nas.json"

    @property
    def options_file(self) -> Path:
        return self.data_dir / "settings.json"

    @property
    def upload_dir(self) -> Path:
        """Zweiter Medienordner auf der Platte des Containers, unabhängig vom NAS."""
        return Path(self.own_upload_dir or _env("UPLOAD_DIR", str(self.data_dir / "uploads")))

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def backup_copy_dir(self) -> Path | None:
        """Zweiter Ablageort für Sicherungen, damit sie den Container überleben."""
        own = self.own_backup_copy_dir
        path = _env("BACKUP_COPY_DIR", "") if own is None else own
        return Path(path) if path else None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "yomibako.db"

    @property
    def translator_dir(self) -> Path:
        return self.data_dir / "translator"

    @property
    def cover_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def rar_dir(self) -> Path:
        return self.data_dir / "cbr"
