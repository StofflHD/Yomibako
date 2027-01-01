"""Grand Comics Database: Comics aus vielen Ländern, auch deutsche Ausgaben.

Geht ohne Konto, dann aber nur mit 30 Abfragen in der Stunde. Mit Konto sind es
2000 am Tag; gespeichert wird davon nur ein Token, nie das Passwort.
Schnittstelle: https://github.com/GrandComicsDatabase/gcd-django/wiki/API
"""

import json
import re
import urllib.parse

from .comics import ComicError, Source, names, normal

COVER, STORY = 6, 19  # Arten von Einträgen in einem Heft
ROLES = {
    "writer": "script",
    "penciller": "pencils",
    "inker": "inks",
    "colorist": "colors",
    "letterer": "letters",
}
PAGE = 200


class Gcd(Source):
    id, name = "gcd", "Grand Comics Database"
    picture_hosts, column = ("comics.org",), "gcd_id"
    max_candidates = 5  # jede Reihe kostet eine eigene Abfrage

    def sign_in(self, username: str, password: str) -> str:
        """Tauscht Name und Passwort gegen ein Token."""
        body = json.dumps({"username": username, "password": password}).encode()
        try:
            answer = self._json(
                f"{self.url}/api/v2/auth/token/", {"Content-Type": "application/json"}, body
            )
        except ComicError as exc:
            if exc.code in (400, 401, 403):
                raise ComicError("Benutzername oder Passwort ist falsch.", 400) from None
            raise
        self.forget()
        return str(answer.get("token") or "")

    def search(self, key: str, text: str, language: str = "") -> list[dict]:
        # Das Jahr in „Batman (2016)“ gehört nicht zum Namen.
        text = " ".join((re.sub(r"\([^)]*\)", " ", text).strip() or text).split())[:200]
        if not text:
            return []
        params = {"language": language} if language else {}
        try:
            found = self._ask(key, "series/", search=text, page_size="50", **params)
        except ComicError as exc:
            if exc.code is None or exc.code < 500:
                raise
            # Die bewertete Suche fällt laut Anleitung manchmal aus.
            found = self._ask(key, "series/", name=text, page_size="50", **params)
        return [self._volume(v) for v in found.get("results") or []]

    def volume(self, key: str, volume_id: int) -> dict:
        return self._volume(self._ask(key, f"series/{volume_id}/"))

    def issues(self, key: str, volumes: list[int], number: str | None = None) -> list[dict]:
        result = []
        for volume_id in volumes:
            page, found = 1, []
            while page < 20:
                answer = self._ask(
                    key,
                    "issues/",
                    series=str(volume_id),
                    variant_of="false",
                    page_size=str(PAGE),
                    page=str(page),
                )
                found += [self._issue(i, volume_id) for i in answer.get("results") or []]
                if not answer.get("next") or (number and any(is_number(i, number) for i in found)):
                    break
                page += 1
            result += [i for i in found if number is None or is_number(i, number)]
        return result

    def tags(self, key: str, issue_id: int) -> dict[str, str]:
        issue = self._ask(key, f"issues/{issue_id}/")
        series = self.volume(key, int(issue["series"]["id"]))
        entries = issue.get("stories") or []
        stories = [s for s in entries if (s.get("type") or {}).get("id") == STORY]
        covers = [s for s in entries if (s.get("type") or {}).get("id") == COVER]
        titles = [s["title"] for s in stories if s.get("title")]
        tags = {
            "series": series["title"],
            "number": number_of(issue),
            "title": issue.get("title") or (titles[0] if len(titles) == 1 else ""),
            "volume": str(series["year"] or ""),
            "publisher": series["publisher"],
            "language": series["language"],
            "editor": people(issue.get("editing_credits")),
            "cover_artist": people(p for s in covers for p in s.get("pencils") or []),
            "genre": listed(s.get("genre") for s in stories),
            "characters": listed(s.get("characters") for s in stories),
            "summary": contents(stories),
            "web": f"https://www.comics.org/issue/{issue_id}/",
        }
        for field, source in ROLES.items():
            tags[field] = people(p for s in stories for p in s.get(source) or [])
        date = re.match(
            r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?", issue.get("key_date") or issue["on_sale_date"] or ""
        )
        if date:
            parts = zip(("year", "month", "day"), date.groups(), strict=True)
            tags |= {k: str(int(v)) for k, v in parts if v and int(v)}
        return {k: v[:5000] for k, v in tags.items() if v}

    def _volume(self, series: dict) -> dict:
        number = int(series["id"])
        return {
            "id": number,
            "title": series.get("name") or "Ohne Titel",
            "aliases": [],
            "year": series.get("year_began"),
            "publisher": (series.get("publisher") or {}).get("name") or "",
            "count": series.get("issue_count"),
            "language": series.get("language") or "",
            # Die Anmerkungen unterscheiden Auflagen, beschreiben aber nicht den Inhalt.
            "summary": "",
            "notes": series.get("notes") or "",
            "url": f"https://www.comics.org/series/{number}/",
            "cover": False,
        }

    def _issue(self, issue: dict, volume_id: int) -> dict:
        number = int(issue["id"])
        return {
            "id": number,
            "volume_id": volume_id,
            "number": number_of(issue),
            "title": issue.get("title") or "",
            "date": (issue.get("key_date") or issue.get("on_sale_date") or "").replace("-00", ""),
            "cover": self._remember(f"i{number}", issue.get("cover_url")),
            "url": f"https://www.comics.org/issue/{number}/",
        }

    def _ask(self, key: str, path: str, **params: str) -> dict:
        url = f"{self.url}/api/v2/{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json"}
        if key:
            headers["Authorization"] = f"Token {key}"
        return self._cached(url, lambda: self._json(url, headers))


def number_of(issue: dict) -> str:
    """„[nn]“ steht dort für Hefte ohne Nummer."""
    number = issue.get("number") or ""
    return "" if number.startswith("[") else number


def is_number(issue: dict, number: str) -> bool:
    return normal(issue["number"]) == number


def people(values) -> str:
    """Ohne Zusätze wie „(painted)“ und ohne Unbekannte."""
    cleaned = (re.sub(r"\s*[(\[][^)\]]*[)\]]|\s*\?", "", v).strip() for v in values or [])
    return names(v for v in cleaned if v.casefold() not in ("", "none", "typeset", "various"))


def listed(texts) -> str:
    """Aus „Batman [Bruce Wayne]; Joker (villain)“ wird „Batman, Joker“."""
    bare = (re.sub(r"\[[^\]]*\]|\([^)]*\)", "", t or "") for t in texts)
    return names(" ".join(part.split()) for text in bare for part in text.split(";"))


def contents(stories: list[dict]) -> str:
    """Inhaltsangaben; bei Sammelbänden mit den Titeln der Geschichten."""
    lines = []
    for story in stories:
        title = story.get("title") if len(stories) > 1 else ""
        line = ": ".join(filter(None, (title, (story.get("synopsis") or "").strip())))
        if line:
            lines.append(line)
    return "\n".join(lines)
