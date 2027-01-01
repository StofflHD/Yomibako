"""Lesen von Büchern: CBZ/ZIP- und CBR/RAR- und CB7/7z-Archive, PDF sowie Bildordner."""

import io
import json
import os
import re
import shutil
import threading
import warnings
import zipfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath

from defusedxml import ElementTree
from PIL import Image, ImageOps

from . import pdf, rar
from .nas import scandir

ARCHIVE_TYPES = {".cbz", ".zip", ".cbr", ".rar", ".cb7", ".7z", ".pdf"}
IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}
MAX_IMAGE_BYTES = 100 * 1024 * 1024  # Schutz vor ZIP-Bomben
# Breite verkleinerter Seiten, hochkant und quer: scharf auf jedem Handy
SMALL, SMALL_WIDE = 1200, 2000
MAX_WEBP = 16383  # größer kann WebP nicht
MAX_INFO_BYTES = 1024 * 1024
# Feld → Name in ComicInfo.xml
FIELDS = {
    "series": "Series",
    "title": "Title",
    "number": "Number",
    "count": "Count",
    "volume": "Volume",
    "year": "Year",
    "month": "Month",
    "day": "Day",
    "writer": "Writer",
    "penciller": "Penciller",
    "inker": "Inker",
    "colorist": "Colorist",
    "letterer": "Letterer",
    "cover_artist": "CoverArtist",
    "editor": "Editor",
    "translator": "Translator",
    "publisher": "Publisher",
    "imprint": "Imprint",
    "genre": "Genre",
    "tags": "Tags",
    "language": "LanguageISO",
    "format": "Format",
    "age_rating": "AgeRating",
    "story_arc": "StoryArc",
    "characters": "Characters",
    "teams": "Teams",
    "locations": "Locations",
    "web": "Web",
    "notes": "Notes",
    "summary": "Summary",
}
# Ganze Zahlen mit ihrem erlaubten Bereich
NUMBERS = {
    "count": (1, 99_999),
    "volume": (0, 9999),
    "year": (1, 9999),
    "month": (1, 12),
    "day": (1, 31),
}


class BookError(Exception):
    """Das Buch ist beschädigt oder nicht lesbar."""


def natural_key(text: str) -> list:
    """Sortiert „Band 2“ vor „Band 10“."""
    return [
        (0, int(part), "") if part.isdecimal() else (1, 0, part)
        for part in re.split(r"(\d+)", text.casefold())
        if part
    ]


def sort_key(title: str) -> str:
    """Natürliche Sortierung als Text, damit SQLite danach ordnen kann."""
    return "".join(
        str(number).zfill(10) if kind == 0 else text for kind, number, text in natural_key(title)
    )


def page_key(name: str) -> list:
    """Nach Pfadteilen sortieren, damit Unterordner im Archiv zusammenbleiben."""
    return [natural_key(part) for part in name.split("/")]


def is_image(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        path.suffix.lower() in IMAGE_TYPES
        and not path.name.startswith(".")
        and "__MACOSX" not in path.parts
    )


class Book:
    """Einheitlicher Zugriff auf Archiv oder Ordner; als Kontextmanager benutzen.

    kind ist "dir" für Bildordner und "zip" für jede Datei. Ob ZIP, RAR, 7-Zip
    oder PDF, entscheidet der Inhalt, denn viele CBR-Dateien sind in Wahrheit ZIP.
    """

    def __init__(self, path: Path, kind: str):
        self.path, self.kind, self._zip, self._rar = path, kind, None, False
        self._pdf, self._open = False, ExitStack()

    def __enter__(self):
        if self.kind == "zip":
            try:
                self._rar = rar.archive_kind(self.path) is not None
                if self._rar:
                    # /var/tmp liegt auf der Platte, /tmp oft im knappen Arbeitsspeicher.
                    copy = rar.local_copy(self.path, Path("/var/tmp"))
                    self.path = self._open.enter_context(copy)
                self._pdf = not self._rar and pdf.is_pdf(self.path)
                if not self._rar and not self._pdf:
                    file = self._open.enter_context(self.path.open("rb"))
                    self._zip = self._open.enter_context(zipfile.ZipFile(file))
            except zipfile.BadZipFile as exc:
                self._open.close()
                raise BookError(
                    "Die Datei ist beschädigt oder kein CBZ, CBR, CB7 oder PDF."
                ) from exc
            except rar.RarError as exc:
                raise BookError(str(exc)) from exc
            except (zipfile.LargeZipFile, OSError, ValueError, NotImplementedError) as exc:
                self._open.close()
                raise BookError(f"Archiv nicht lesbar: {exc}") from exc
        return self

    def __exit__(self, *_):
        self._open.close()

    def pages(self) -> list[str]:
        if self._zip:
            names = [i.filename for i in self._zip.infolist() if not i.is_dir()]
        elif self._rar:
            names = self._rar_files()
        elif self._pdf:
            return [f"{n}.jpg" for n in range(1, self._from_pdf(pdf.page_count) + 1)]
        else:
            try:
                names = [e.name for e in scandir(self.path) if e.is_file(follow_symlinks=False)]
            except OSError as exc:
                raise BookError(f"Ordner nicht lesbar: {exc}") from exc
        return sorted(filter(is_image, names), key=page_key)

    def current(self, names: list[str]) -> list[str]:
        """Die Namen der Seiten, auch wenn sie seit dem letzten Scan umbenannt wurden."""
        if self._zip and any(name not in self._zip.NameToInfo for name in names):
            now = self.pages()
            if len(now) == len(names):
                return now
        return names

    def _from_pdf(self, action, *args):
        try:
            return action(self.path, *args)
        except (pdf.PdfError, OSError) as exc:
            raise BookError(str(exc)) from exc

    def _rar_files(self) -> list[str]:
        try:
            return rar.list_files(self.path)
        except (rar.RarError, OSError, ValueError) as exc:
            raise BookError(str(exc)) from exc

    def read(self, name: str, limit: int = MAX_IMAGE_BYTES) -> bytes:
        try:
            if self._zip:
                info = self._zip.getinfo(name)
                if info.file_size > limit:
                    raise BookError("Datei im Archiv ist zu groß.")
                return self._zip.read(info)
            if self._rar:
                return rar.read_file(self.path, name, limit)
            if self._pdf:
                return self._from_pdf(pdf.render, int(name.removesuffix(".jpg")) - 1)
            file = self.path / name
            if file.stat().st_size > limit:
                raise BookError("Datei ist zu groß.")
            return file.read_bytes()
        except BookError:
            raise
        except rar.RarError as exc:
            raise BookError(str(exc)) from exc
        # RuntimeError: verschlüsselt; zlib.error erbt direkt von Exception.
        except Exception as exc:
            raise BookError(f"Seite nicht lesbar: {exc}") from exc

    def preview(self, name: str, width: int) -> bytes:
        """Verkleinertes Bild für Cover und Seitenübersicht."""
        if self._pdf:
            # Klein zu zeichnen geht viel schneller als erst groß und dann zu schrumpfen.
            raw = self._from_pdf(pdf.render, int(name.removesuffix(".jpg")) - 1, width)
        else:
            raw = self.read(name)
        return make_cover(raw, width)

    def info(self) -> dict:
        """Liest ComicInfo.xml; fehlende oder kaputte Metadaten sind kein Fehler."""
        if self._pdf:
            return {}
        if self._zip or self._rar:
            names = self._zip.namelist() if self._zip else self._rar_files()
            name = info_name(names)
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
        if self._pdf:
            return self._from_pdf(pdf.dimensions)
        result = []
        for name in pages:
            try:
                if self._zip:
                    with self._zip.open(name) as raw, _open_image(raw) as image:
                        result.append(list(image.size))
                else:
                    with (self.path / name).open("rb") as raw, _open_image(raw) as image:
                        result.append(list(image.size))
            except Exception:
                result.append([0, 0])
        return result


class RarCache:
    """Entpackte CBR- und CB7-Dateien.

    Aus RAR und 7-Zip lässt sich nicht schnell eine einzelne Seite holen. Deshalb wird
    das ganze Buch beim Öffnen einmal entpackt. Die am längsten nicht
    benutzten Bücher fliegen raus, sobald das Limit erreicht ist.
    """

    def __init__(self, directory: Path, limit: int):
        self.directory, self.limit = directory, limit
        self._lock = threading.Lock()

    def open(self, key: str, path: Path, names: list[str]) -> "CachedBook":
        target = self.directory / key
        if not target.is_dir():
            with self._lock:
                if not target.is_dir():
                    self._extract(path, target, len(names))
        os.utime(target)
        return CachedBook(target, names)

    def forget(self, book_id: int) -> None:
        for old in self.directory.glob(f"{book_id}-*"):
            shutil.rmtree(old, ignore_errors=True)

    def _extract(self, path: Path, target: Path, expected: int) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        # Reste eines abgebrochenen Laufs; hier entpackt immer nur einer.
        for old in [*self.directory.glob("tmp-*"), *self.directory.glob("neu-*")]:
            shutil.rmtree(old, ignore_errors=True)
        # Bilder sind schon komprimiert: Die Archivgröße ist eine gute Schätzung.
        try:
            needed = sum(p.stat().st_size for p in rar.volumes(path))
        except (rar.RarError, OSError) as exc:
            raise BookError(str(exc)) from exc
        self._make_room(needed)
        partial = target.with_name(f"neu-{target.name}")
        try:
            with rar.local_copy(path, self.directory) as file:
                count = rar.extract(file, partial, is_image, page_key, self.limit)
            if count != expected:
                raise BookError("Das Archiv ist unvollständig lesbar.")
            partial.rename(target)
        except (rar.RarError, OSError) as exc:
            raise BookError(str(exc)) from exc
        finally:
            shutil.rmtree(partial, ignore_errors=True)

    def _make_room(self, needed: int) -> None:
        books = sorted(self.directory.iterdir(), key=lambda d: d.stat().st_mtime)
        sizes = {d: sum(f.stat().st_size for f in d.iterdir()) for d in books}
        used = sum(sizes.values())
        for book in books:
            if used + needed <= self.limit:
                return
            shutil.rmtree(book, ignore_errors=True)
            used -= sizes[book]


class CachedBook(Book):
    """Entpacktes Buch: Seite n liegt als Datei n im Ordner."""

    def __init__(self, path: Path, names: list[str]):
        super().__init__(path, "dir")
        self._numbers = {name: str(number) for number, name in enumerate(names)}

    def read(self, name: str, limit: int = MAX_IMAGE_BYTES) -> bytes:
        return super().read(self._numbers[name], limit)

    def dimensions(self, pages: list[str]) -> list[list[int]]:
        return super().dimensions([self._numbers[name] for name in pages])


def _open_image(source) -> Image.Image:
    with warnings.catch_warnings():
        # Lange Webtoon-Streifen lösen sonst eine Warnung aus; die harte
        # Obergrenze von Pillow bleibt aktiv.
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        return Image.open(source)


def info_name(names: list[str]) -> str | None:
    return next((n for n in names if n.lower().endswith("comicinfo.xml")), None)


def parse_info(raw: bytes) -> dict:
    root = ElementTree.fromstring(raw)
    values = {
        child.tag.rsplit("}", 1)[-1]: child.text.strip()
        for child in root
        if child.text and child.text.strip()
    }
    info = {key: values[tag][:5000] for key, tag in FIELDS.items() if tag in values}
    for key in NUMBERS:
        if info.get(key) == "-1":  # Vorgabewert mancher Programme für „unbekannt“
            del info[key]
    manga = values.get("Manga")
    if manga in ("Yes", "YesAndRightToLeft"):
        info["direction"] = "rtl"
    elif manga == "No":
        info["direction"] = "ltr"
    return info


def is_year(volume: str) -> bool:
    """US-Comics tragen als Band das Jahr ein, in dem die Serie begann."""
    return bool(re.fullmatch(r"(19|20)\d\d", volume))


def file_stem(path: PurePosixPath, info: dict) -> str:
    """Dateiname ohne Endung, bei mehrteiligen Archiven auch ohne „.part1“."""
    return re.sub(r"\.part\d+$", "", path.stem, flags=re.I) if info.get("split") else path.stem


def book_title(path: str, kind: str, info: dict) -> str:
    pure = PurePosixPath(path)
    stem = file_stem(pure, info) if kind == "zip" else pure.name
    parts = []
    comic = is_year(info.get("volume", ""))
    if "volume" in info and not comic:
        parts.append(f"Band {info['volume']}")
    if "number" in info:
        parts.append(f"Nr. {info['number']}" if comic else f"Kapitel {info['number']}")
    label = ", ".join(parts)
    if "title" in info:
        return f"{label}: {info['title']}" if label else info["title"]
    return label or clean_name(stem)


def clean_name(name: str) -> str:
    """„One_Piece_v01 [Gruppe]“ → „One Piece v01“."""
    cleaned = re.sub(r"\[[^\]]*\]", " ", name.replace("_", " "))
    return re.sub(r"\s+", " ", cleaned).strip() or name


def make_cover(raw: bytes, width: int) -> bytes:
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


def shrink(raw: bytes) -> bytes | None:
    """Seite in Handygröße als WebP, oder None, wenn das Original die bessere Wahl ist."""
    try:
        with _open_image(io.BytesIO(raw)) as source:
            if getattr(source, "is_animated", False):
                return None
            width = SMALL if source.height >= source.width else SMALL_WIDE
            source.draft("RGB", (width, width))  # JPEG gleich kleiner entpacken
            image = ImageOps.exif_transpose(source)
            image = image.convert("RGBA" if image.has_transparency_data else "RGB")
            if image.width > width:
                height = round(image.height * width / image.width)
                image = image.resize((width, height), Image.Resampling.LANCZOS)
            if image.height > MAX_WEBP:  # langer Webtoon-Streifen
                return None
            out = io.BytesIO()
            profile = source.info.get("icc_profile") if source.mode in ("RGB", "RGBA") else None
            image.save(out, "WEBP", quality=75, method=2, icc_profile=profile)
    except Exception:
        return None  # dann versucht es der Browser mit dem Original
    return out.getvalue() if out.tell() < len(raw) else None


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
