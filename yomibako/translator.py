"""Sprachmodell für Beschreibungen: Englisch nach Deutsch, aus Firefox (Mozilla).

Übersetzt wird im Browser des Admins (frontend/src/lib/translator.worker.js).
Der Server lädt das Modell nur einmal herunter und reicht es weiter.
"""

import gzip
import hashlib
import os
import threading
import urllib.request
import zlib
from pathlib import Path

BASE = (
    "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data"
    "/models/en-de/retrain_hr_fix_names_SCgGhxUPQ2WAECHLRtzrMg/exported/"
)
# Name: Datei und SHA-256 des gepackten Inhalts
FILES = {
    "model": (
        "model.ende.intgemm.alphas.bin.gz",
        "e3a74458faba3ab2752ed8355c5e3979f13395279c8fc1bd3f54a3c2316e4975",
    ),
    "shortlist": (
        "lex.50.50.ende.s2t.bin.gz",
        "0370d79cda6fed5dfa8f9b2a0009459bd2766893825bb5b8b5114169d18da6c4",
    ),
    "vocab": (
        "vocab.ende.spm.gz",
        "3b2ddbfac73f994f151a8994447d6b3d41ab0d3435da56f79c233f34d03e45c2",
    ),
}
MAX_SIZE = 50 * 1024 * 1024
_lock = threading.Lock()


class TranslatorError(Exception):
    pass


def model_file(folder: Path, name: str) -> Path:
    file, digest = FILES[name]
    # Mit Prüfsumme im Namen, damit ein neues Modell das alte ablöst.
    target = folder / f"{name}-{digest[:12]}"
    with _lock:
        if target.exists():
            return target
        try:
            request = urllib.request.Request(BASE + file, headers={"User-Agent": "Yomibako"})
            with urllib.request.urlopen(request, timeout=20) as response:
                packed = response.read(MAX_SIZE)
        except OSError as exc:
            raise TranslatorError("Das Sprachmodell lässt sich nicht herunterladen.") from exc
        if hashlib.sha256(packed).hexdigest() != digest:
            raise TranslatorError("Das heruntergeladene Sprachmodell ist beschädigt.")
        partial = target.with_suffix(".tmp")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(gzip.decompress(packed))
            os.replace(partial, target)
        except (OSError, EOFError, zlib.error) as exc:
            partial.unlink(missing_ok=True)
            raise TranslatorError("Das Sprachmodell lässt sich nicht speichern.") from exc
        for old in folder.glob(f"{name}-*"):
            if old != target:
                old.unlink()
        return target
