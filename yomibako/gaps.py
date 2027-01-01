"""Findet Lücken in einer Serie, etwa „Band 4 fehlt“.

Die Nummern kommen aus ComicInfo.xml, sonst aus dem Dateinamen. Gesucht wird nur bis
zur höchsten vorhandenen Nummer: Ob danach noch etwas erschienen ist, weiß hier niemand.
"""

import re
from collections import defaultdict
from pathlib import PurePosixPath

from .archive import clean_name, file_stem, is_year

NUMBER = r"\s*(\d{1,4})(\.\d+)?(?:(?:-|\s*-\s*(?:%s)\s*)(\d{1,4})(?![\d.]))?(?!\d)"
VOLUME_WORDS = r"v|vol\.?|volume|band|bd\.?|tome"
CHAPTER_WORDS = r"c|ch\.?|chap\.?|chapter|kapitel|kap\.?"
# Ein einzelnes „v“ oder „c“ zählt nur direkt vor der Zahl.
VOLUME = re.compile(
    rf"(?<![^\W\d_])(?:v(?=\d)|(?:{VOLUME_WORDS[2:]}))" + NUMBER % VOLUME_WORDS, re.I
)
CHAPTER = re.compile(
    rf"(?<![^\W\d_])(?:c(?=\d)|(?:{CHAPTER_WORDS[2:]}))" + NUMBER % CHAPTER_WORDS, re.I
)
PLAIN = re.compile(r"(.*?)[\s#-]*(?<![\d.])(\d{1,4})")
MAX_SPAN = 200  # größere Bereiche in einem Namen sind eher keine Bandnummern


def numbers(path: str, kind: str, info: dict) -> tuple[str, str, set[int]] | None:
    """Art der Zählung, Namensanfang (nur bei bloßen Zahlen) und die Nummern dieses Buchs."""
    pure = PurePosixPath(path)
    name = clean_name(file_stem(pure, info) if kind == "zip" else pure.name)
    name = re.sub(r"\([^)]*\)", " ", name).strip()  # etwa „(2019)“
    # Ein Kapitel steckt oft in einem Band; gezählt werden dann die Kapitel.
    for sort, key, pattern in (("chapters", "number", CHAPTER), ("volumes", "volume", VOLUME)):
        if key in info:
            try:
                value = float(info[key])
            except ValueError:
                continue
            if is_year(info[key]):
                continue
            if 0 <= value < 1900:
                # Eine Heftnummer ist kein Kapitel.
                sort = "numbers" if is_year(info.get("volume", "")) else sort
                return sort, "", {int(value)} if value.is_integer() else set()
        elif match := pattern.search(name):
            first, fraction, last = match.groups()
            if fraction:
                return sort, "", set()
            first, last = int(first), int(last or first)
            return sort, "", set(range(first, last + 1)) if last - first < MAX_SPAN else {first}
    if match := PLAIN.fullmatch(name):
        return "numbers", match[1].casefold(), {int(match[2])}
    return None


def find(books: list[tuple[str, str, dict, bool]]) -> dict[str, list[list[int]]]:
    """Fehlende Nummern als Bereiche [von, bis]. Das letzte Feld je Buch: für die Person sichtbar.

    Geschützte Bände gelten als vorhanden, verraten aber nicht, wie weit die Serie geht.
    """
    present, visible = defaultdict(set), defaultdict(set)
    for path, kind, info, shown in books:
        if found := numbers(path, kind, info):
            sort, prefix, values = found
            present[sort, prefix] |= values
            if shown:
                visible[sort, prefix] |= values
    result = {}
    for (sort, prefix), shown in visible.items():
        if not shown or (sort == "numbers" and len(shown) < 2):
            continue
        # Kapitel und bloße Zahlen fangen nicht immer bei 1 an, Bände schon.
        start = 1 if sort == "volumes" else min(shown)
        known = present[sort, prefix]
        if sort == "numbers" and not prefix:
            # Sind nur manche Hefte zugeordnet, zählen die übrigen nach ihrem Dateinamen mit.
            known = set().union(*(v for (s, _), v in present.items() if s == sort))
        missing = [n for n in range(start, max(shown)) if n not in known]
        for number in missing:
            ranges = result.setdefault(sort, [])
            if ranges and ranges[-1][1] == number - 1:
                ranges[-1][1] = number
            else:
                ranges.append([number, number])
    return result
