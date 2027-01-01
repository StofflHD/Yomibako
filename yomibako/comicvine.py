"""Comic Vine: vor allem US-Comics, mit Beschreibungen und Figuren zu jedem Heft.

Braucht einen kostenlosen Schlüssel des Admins.
"""

import re
import urllib.parse

from .anilist import plain
from .archive import is_year
from .comics import Source, names, plain_words

VOLUME_FIELDS = (
    "id,name,aliases,start_year,publisher,image,description,count_of_issues,site_detail_url"
)
ISSUE_FIELDS = "id,volume,issue_number,name,image,cover_date,site_detail_url"
ROLES = {
    "writer": {"writer", "plotter", "scripter", "script"},
    "penciller": {"artist", "penciller", "penciler", "breakdowns", "pencils", "painter"},
    "inker": {"inker", "artist", "finishes", "inks", "painter"},
    "colorist": {"colorist", "colourist", "colorer", "colors", "painter"},
    "letterer": {"letterer", "letters"},
    "cover_artist": {"cover", "covers", "cover artist"},
    "editor": {"editor", "editor in chief"},
    "translator": {"translator", "translation"},
}


class ComicVine(Source):
    id, name = "comicvine", "Comic Vine"
    picture_hosts = ("comicvine.gamespot.com", "cbsistatic.com")
    column = "comicvine_id"

    def search(self, key: str, text: str, language: str = "") -> list[dict]:
        query = " ".join(plain_words(text).split())[:200]
        if not query:
            return []
        found = self._ask(
            key, "search/", resources="volume", query=query, field_list=VOLUME_FIELDS, limit="50"
        )
        return [self._volume(v) for v in found.get("results") or []]

    def volume(self, key: str, volume_id: int) -> dict:
        found = self._ask(key, f"volume/4050-{volume_id}/", field_list=VOLUME_FIELDS)
        return self._volume(self._single(found))

    def issues(self, key: str, volumes: list[int], number: str | None = None) -> list[dict]:
        wanted = "volume:" + "|".join(map(str, volumes))
        if number is not None:
            wanted += f",issue_number:{number}"
        result = []
        while len(result) < 3000:
            page = self._ask(
                key,
                "issues/",
                filter=wanted,
                field_list=ISSUE_FIELDS,
                sort="cover_date:asc",
                limit="100",
                offset=str(len(result)),
            )
            entries = page.get("results") or []
            result += entries
            if not entries or len(result) >= int(page.get("number_of_total_results") or 0):
                break
        return [self._issue(i) for i in result]

    def tags(self, key: str, issue_id: int) -> dict[str, str]:
        issue = self._single(self._ask(key, f"issue/4000-{issue_id}/"))
        volume = self.volume(key, int(issue["volume"]["id"]))
        tags = {
            "series": volume["title"],
            "number": str(issue.get("issue_number") or ""),
            "title": issue.get("name") or "",
            "volume": str(volume["year"] or ""),
            "count": str(volume["count"] or ""),
            "publisher": volume["publisher"],
            "summary": describe(issue.get("description")),
            "web": issue.get("site_detail_url") or "",
        }
        date = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", issue.get("cover_date") or "")
        if date:
            parts = zip(("year", "month", "day"), date.groups(), strict=True)
            tags |= {k: str(int(v)) for k, v in parts if int(v)}
        for field, source in (
            ("characters", "character_credits"),
            ("teams", "team_credits"),
            ("locations", "location_credits"),
            ("story_arc", "story_arc_credits"),
        ):
            tags[field] = names(c.get("name") for c in issue.get(source) or [])
        for field, known in ROLES.items():
            tags[field] = names(
                person.get("name")
                for person in issue.get("person_credits") or []
                if known & {r.strip().casefold() for r in (person.get("role") or "").split(",")}
            )
        return {k: v[:5000] for k, v in tags.items() if v}

    def check_key(self, key: str) -> None:
        self.forget()
        self._ask(key, "search/", resources="volume", query="Asterix", field_list="id", limit="1")

    def _volume(self, volume: dict) -> dict:
        number = int(volume["id"])
        year = str(volume.get("start_year") or "")
        return {
            "id": number,
            "title": volume.get("name") or "Ohne Titel",
            "aliases": (volume.get("aliases") or "").splitlines(),
            "year": int(year) if is_year(year) else None,
            "publisher": (volume.get("publisher") or {}).get("name") or "",
            "count": volume.get("count_of_issues"),
            "summary": describe(volume.get("description")),
            "url": volume.get("site_detail_url") or "",
            "cover": self._cover(f"v{number}", volume),
        }

    def _issue(self, issue: dict) -> dict:
        number = int(issue["id"])
        return {
            "id": number,
            "volume_id": int(issue["volume"]["id"]),
            "number": str(issue.get("issue_number") or ""),
            "title": issue.get("name") or "",
            "date": issue.get("cover_date") or "",
            "cover": self._cover(f"i{number}", issue),
            "url": issue.get("site_detail_url") or "",
        }

    def _cover(self, name: str, entry: dict) -> bool:
        image = entry.get("image") or {}
        url = image.get("small_url") or image.get("medium_url") or image.get("super_url") or ""
        return self._remember(name, None if "blank" in url.rpartition("/")[2] else url)

    def _single(self, answer: dict) -> dict:
        result = answer.get("results")
        if not isinstance(result, dict) or not result.get("id"):
            raise self._problem(404)
        return result

    def _ask(self, key: str, path: str, **params: str) -> dict:
        query = urllib.parse.urlencode(params)
        secret = urllib.parse.urlencode({"api_key": key, "format": "json"})

        def ask() -> dict:
            answer = self._json(f"{self.url}/api/{path}?{secret}&{query}")
            status = answer.get("status_code")
            if status != 1:
                # 100: falscher Schlüssel, 101: gibt es nicht, 107: zu viele Abfragen
                raise self._problem({100: 401, 101: 404, 107: 429}.get(status, status))
            return answer

        return self._cached(f"{path}?{query}", ask)


def describe(text: str | None) -> str:
    """Beschreibung ohne HTML und ohne die Tabelle der Cover-Varianten."""
    text = re.sub(r"<table.*?</table>|<figure.*?</figure>", "", text or "", flags=re.S | re.I)
    text = re.sub(r"<h[1-6][^>]*>\s*List of covers.*?</h[1-6]>", "", text, flags=re.S | re.I)
    text = re.sub(r"</(p|h[1-6]|ul|ol|div|blockquote)>", "<br><br>", text, flags=re.I)
    text = re.sub(r"</li>", "<br>", text, flags=re.I)
    return plain(text)
