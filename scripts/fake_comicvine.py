"""Kleiner Ersatz für Comic Vine, damit die Tests ohne Internet auskommen."""

import io
import json
import re
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw

KEY = "richtig"
VOLUMES = {
    1: ("Nachtfalke", "2016", "Beispielverlag", 12),
    2: ("Nachtfalke", "1999", "Anderer Verlag", 12),
    3: ("Nachtfalke und Freunde", "2018", "Beispielverlag", 2),
}


def picture(seed: int) -> bytes:
    """Je Nummer ein deutlich anderes Bild."""
    image = Image.new("RGB", (240, 360), "white")
    draw = ImageDraw.Draw(image)
    for n in range(24):
        if (seed * 2654435761 >> n) & 1:
            x, y = n % 4 * 60, n // 4 * 60
            draw.rectangle((x, y, x + 59, y + 59), "navy")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def volume(number, base):
    name, year, publisher, count = VOLUMES[number]
    return {
        "id": number,
        "name": name,
        "aliases": "Night Falcon" if number == 1 else None,
        "start_year": year,
        "publisher": {"id": 1, "name": publisher},
        "count_of_issues": count,
        "description": "<p>A falcon at <b>night</b>.</p><p>Second line.</p>",
        "image": {"small_url": f"{base}/pic/{number * 100 + 1}.png"},
        "site_detail_url": f"https://comicvine.gamespot.com/x/4050-{number}/",
    }


def issue(volume_id, number, base):
    return {
        "id": volume_id * 100 + number,
        "volume": {"id": volume_id, "name": VOLUMES[volume_id][0]},
        "issue_number": str(number),
        "name": f"Folge {number}",
        "cover_date": f"{VOLUMES[volume_id][1]}-{number:02}-00",
        "image": {"small_url": f"{base}/pic/{volume_id * 100 + number}.png"},
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def results(self, results, total=None, status=1):
        count = len(results) if isinstance(results, list) else 1
        body = {
            "status_code": status,
            "error": "OK",
            "results": results,
            "number_of_total_results": count if total is None else total,
        }
        self.answer(200, json.dumps(body).encode())

    def do_GET(self):
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        base = f"http://{self.headers['Host']}"
        if match := re.fullmatch(r"/pic/(\d+)\.png", parts.path):
            return self.answer(200, picture(int(match[1])), "image/png")
        self.server.asked.append((parts.path, {k: v for k, v in query.items() if k != "api_key"}))
        if query.get("api_key") != KEY:
            return self.results([], status=100)
        if query.get("query") == "zu viel":
            return self.answer(420, b"")
        if parts.path == "/api/search/":
            found = [] if query["query"] == "nichts" else [volume(n, base) for n in VOLUMES]
            return self.results(found)
        if match := re.fullmatch(r"/api/volume/4050-(\d+)/", parts.path):
            return self.results(volume(int(match[1]), base))
        if parts.path == "/api/issues/":
            wanted = dict(part.split(":") for part in query["filter"].split(","))
            found = [
                issue(v, n, base)
                for v in map(int, wanted["volume"].split("|"))
                for n in range(1, VOLUMES[v][3] + 1)
                if wanted.get("issue_number", str(n)) == str(n)
            ]
            start = int(query.get("offset", 0))
            return self.results(found[start : start + 10], len(found))
        if match := re.fullmatch(r"/api/issue/4000-(\d+)/", parts.path):
            volume_id, number = divmod(int(match[1]), 100)
            return self.results(
                issue(volume_id, number, base)
                | {
                    "description": "<p>What happens &amp; why.</p><h4>List of covers and their"
                    " creators:</h4><table><tr><td>Regular</td></tr></table>",
                    "site_detail_url": f"https://comicvine.gamespot.com/x/4000-{match[1]}/",
                    "person_credits": [
                        {"name": "Kim Beispiel, Jr.", "role": "writer, cover"},
                        {"name": "Alex Muster", "role": "artist"},
                    ],
                    "character_credits": [{"name": "Falke"}, {"name": "Eule"}],
                }
            )
        self.results([], status=101)


def make_server(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.asked = []
    return server


def write_comic(folder: Path) -> None:
    folder.mkdir(parents=True)
    for number, cover in ((1, 101), (2, 777)):
        with zipfile.ZipFile(folder / f"Nachtfalke {number:03}.cbz", "w") as archive:
            for page in range(3):
                archive.writestr(f"{page}.png", picture(cover + page * 1000))


if __name__ == "__main__":
    if sys.argv[1] == "--comic":
        write_comic(Path(sys.argv[2]))
    else:
        make_server(int(sys.argv[1])).serve_forever()
