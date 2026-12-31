"""Lesen von Büchern: CBZ/ZIP-Archive und Bildordner."""

import io
import json
import os
import re
import warnings
import zipfile
from pathlib import Path, PurePosixPath

from defusedxml import ElementTree
from PIL import Image

ARCHIVE_TYPES = {".cbz", ".zip"}
IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}
MAX_IMAGE_BYTES = 100 * 1024 * 1024  # Schutz vor ZIP-Bomben
MAX_INFO_BYTES = 1024 * 1024


class BookError(Exception):
    """Das Buch ist beschädigt oder nicht lesbar."""


def natural_key(text: str) -> list:
    """Sortiert „Band 2“ vor „Band 10“."""
    return [
        (0, int(part), "") if part.isdecimal() else (1, 0, part)
        for part in re.split(r"(\d+)", text.casefold())
        if part
    ]


def is_image(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        path.suffix.lower() in IMAGE_TYPES
        and not path.name.startswith(".")
        and "__MACOSX" not in path.parts
    )


class Book:
    """Einheitlicher Zugriff auf Archiv oder Ordner; als Kontextmanager benutzen."""

    def __init__(self, path: Path, kind: str):
        self.path, self.kind, self._zip = path, kind, None

    def __enter__(self):
        if self.kind == "zip":
            try:
                self._zip = zipfile.ZipFile(self.path)
            except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as exc:
                raise BookError(f"Archiv nicht lesbar: {exc}") from exc
        return self

    def __exit__(self, *_):
        if self._zip:
            self._zip.close()

    def pages(self) -> list[str]:
        if self._zip:
            names = [i.filename for i in self._zip.infolist() if not i.is_dir()]
        else:
            try:
                names = [e.name for e in os.scandir(self.path) if e.is_file(follow_symlinks=False)]
            except OSError as exc:
                raise BookError(f"Ordner nicht lesbar: {exc}") from exc
        # Nach Pfadteilen sortieren, damit Unterordner im Archiv zusammenbleiben.
        return sorted(filter(is_image, names), key=lambda n: [natural_key(p) for p in n.split("/")])

    def read(self, name: str, limit: int = MAX_IMAGE_BYTES) -> bytes:
        try:
            if self._zip:
                info = self._zip.getinfo(name)
                if info.file_size > limit:
                    raise BookError("Datei im Archiv ist zu groß.")
                return self._zip.read(info)
            file = self.path / name
            if file.stat().st_size > limit:
                raise BookError("Datei ist zu groß.")
            return file.read_bytes()
        except BookError:
            raise
        # RuntimeError: verschlüsselt; zlib.error erbt direkt von Exception.
        except Exception as exc:
            raise BookError(f"Seite nicht lesbar: {exc}") from exc

    def info(self) -> dict:
        """Liest ComicInfo.xml; fehlende oder kaputte Metadaten sind kein Fehler."""
        if self._zip:
            name = next(
                (n for n in self._zip.namelist() if n.lower().endswith("comicinfo.xml")), None
            )
        else:
            name = "ComicInfo.xml" if (self.path / "ComicInfo.xml").is_file() else None
        if not name:
            return {}
        try:
            return parse_info(self.read(name, MAX_INFO_BYTES))
        except Exception:
            return {}

    def dimensions(self, pages: list[str]) -> list[list[int]]:
        """Breite und Höhe jeder Seite; [0, 0], wenn eine Seite nicht lesbar ist."""
        result = []
        for name in pages:
            try:
                if self._zip:
                    with self._zip.open(name) as raw, _open_image(raw) as image:
                        result.append(list(image.size))
                else:
                    with _open_image(self.path / name) as image:
                        result.append(list(image.size))
            except Exception:
                result.append([0, 0])
        return result


def _open_image(source) -> Image.Image:
    with warnings.catch_warnings():
        # Lange Webtoon-Streifen lösen sonst eine Warnung aus; die harte
        # Obergrenze von Pillow bleibt aktiv.
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        return Image.open(source)


def parse_info(raw: bytes) -> dict:
    root = ElementTree.fromstring(raw)
    values = {
        child.tag.rsplit("}", 1)[-1]: child.text.strip()
        for child in root
        if child.text and child.text.strip()
    }
    info = {
        key: values[tag][:5000]
        for key, tag in {
            "series": "Series",
            "title": "Title",
            "number": "Number",
            "volume": "Volume",
            "writer": "Writer",
            "summary": "Summary",
        }.items()
        if tag in values
    }
    if info.get("volume") == "-1":  # Vorgabewert mancher Programme für „unbekannt“
        del info["volume"]
    manga = values.get("Manga")
    if manga == "YesAndRightToLeft":
        info["direction"] = "rtl"
    elif manga == "No":
        info["direction"] = "ltr"
    return info


def book_title(stem: str, info: dict) -> str:
    parts = []
    if "volume" in info:
        parts.append(f"Band {info['volume']}")
    if "number" in info:
        parts.append(f"Kapitel {info['number']}")
    label = ", ".join(parts)
    if "title" in info:
        return f"{label}: {info['title']}" if label else info["title"]
    return label or clean_name(stem)


def clean_name(name: str) -> str:
    """„One_Piece_v01 [Gruppe]“ → „One Piece v01“."""
    cleaned = re.sub(r"\[[^\]]*\]", " ", name.replace("_", " "))
    return re.sub(r"\s+", " ", cleaned).strip() or name


def make_cover(raw: bytes, width: int = 400) -> bytes:
    try:
        with _open_image(io.BytesIO(raw)) as image:
            image.draft("RGB", (width, width * 2))
            image = image.convert("RGB")
            # Sehr lange Webtoon-Seiten oben abschneiden.
            image = image.crop((0, 0, image.width, min(image.height, image.width * 3 // 2)))
            image.thumbnail((width, width * 3 // 2))
            out = io.BytesIO()
            image.save(out, "WEBP", quality=80)
            return out.getvalue()
    except Exception as exc:
        raise BookError(f"Cover nicht lesbar: {exc}") from exc


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
