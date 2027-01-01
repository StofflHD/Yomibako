"""Seiten aus PDF-Dateien als Bilder.

PDFium ist nicht für mehrere Threads gedacht. Deshalb arbeitet hier immer nur
einer, vom Öffnen bis zum Schließen der Datei.
"""

import io
import threading
from contextlib import contextmanager
from pathlib import Path

import pypdfium2 as pdfium
from pypdfium2.raw import FPDF_ERR_PASSWORD, FPDF_PAGEOBJ_IMAGE

from .nas import NasPath

# Breite der erzeugten Bilder in Pixeln. Gescannte Seiten behalten ihre eigene.
MIN_WIDTH, DEFAULT_WIDTH, MAX_WIDTH = 1000, 1600, 2400
MAX_PIXELS = 20_000_000  # sehr lange Streifen
WAIT = 30

_lock = threading.Lock()


class PdfError(Exception):
    pass


def is_pdf(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return b"%PDF-" in file.read(1024)


@contextmanager
def _document(path: Path):
    # Hängt das NAS mitten im Lesen, sollen andere nicht ewig warten.
    if not _lock.acquire(timeout=WAIT):
        raise PdfError("Gerade wird noch ein anderes PDF gelesen. Bitte versuch es erneut.")
    try:
        document = file = None
        try:
            # Auch vom NAS liest PDFium nur die Stellen, die es braucht.
            file = path.open("rb") if isinstance(path, NasPath) else None
            document = pdfium.PdfDocument(file or path)
            yield document
        except pdfium.PdfiumError as exc:
            if getattr(exc, "err_code", None) == FPDF_ERR_PASSWORD:
                raise PdfError("PDFs mit Passwort gehen nicht.") from exc
            raise PdfError("Das PDF ist beschädigt oder nicht lesbar.") from exc
        finally:
            if document:
                document.close()
            if file:
                file.close()
    finally:
        _lock.release()


def page_count(path: Path) -> int:
    with _document(path) as document:
        return len(document)


def dimensions(path: Path) -> list[list[int]]:
    """Seitenverhältnisse; die Bildgröße steht erst beim Zeichnen fest."""
    result = []
    with _document(path) as document:
        for number in range(len(document)):
            try:
                width, height = document.get_page_size(number)
                result.append([max(1, round(width * 4)), max(1, round(height * 4))])
            except pdfium.PdfiumError:
                result.append([0, 0])
    return result


def render(path: Path, number: int, width: int | None = None) -> bytes:
    """Zeichnet eine Seite als JPEG; width nur für kleine Vorschaubilder."""
    with _document(path) as document:
        page = document[number]
        points, height = page.get_size()
        if points <= 0 or height <= 0:
            raise PdfError("Diese Seite ist leer.")
        target = width or min(max(_scan_width(page), MIN_WIDTH), MAX_WIDTH)
        scale = min(target / points, (MAX_PIXELS / (points * height)) ** 0.5)
        image = page.render(scale=scale).to_pil().convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return out.getvalue()


def _scan_width(page) -> int:
    """Breite, bei der das größte Bild der Seite seine eigene Auflösung behält."""
    width, height = page.get_size()
    best, largest = DEFAULT_WIDTH, width * height / 4  # kleine Bilder im Text zählen nicht
    for item in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE], max_depth=3):
        left, bottom, right, top = item.get_bounds()
        area = (right - left) * (top - bottom)
        if area > largest:
            across, down = item.get_px_size()
            # Über die Fläche gerechnet, damit gedrehte Seiten und Bilder stimmen.
            best, largest = round(width * (across * down / area) ** 0.5), area
    return best
