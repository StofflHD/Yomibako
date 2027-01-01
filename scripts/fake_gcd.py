"""Kleiner Ersatz für die Grand Comics Database, damit die Tests ohne Internet auskommen."""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from fake_comicvine import picture

TOKEN = "fake-token"
# Nummer: Name, Beginn, Sprache, Verlag, Hefte, erstes Cover
SERIES = {
    1: ("Nachtfalke", 2016, "de", "Beispielverlag", 250, 100),
    2: ("Nachtfalke", 1999, "de", "Anderer Verlag", 12, 500),
    3: ("Nachtfalke", 2016, "en", "Example Press", 12, 100),
    4: ("Der Einzelband", 2020, "de", "Beispielverlag", 1, 100),
}


def series(number):
    name, year, language, publisher, count, _ = SERIES[number]
    return {
        "id": number,
        "name": name,
        "year_began": year,
        "language": language,
        "publisher": {"id": 1, "name": publisher},
        "issue_count": count,
        "notes": "2. Auflage" if number == 2 else "",
    }


def story(kind, **values):
    empty = dict.fromkeys(("script", "pencils", "inks", "colors", "letters"), [])
    text = {"title": "", "genre": "", "characters": "", "synopsis": ""}
    return {"type": {"id": kind, "name": ""}, **empty, **text, **values}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def issue(self, series_id, n):
        number = series_id * 1000 + n
        cover = SERIES[series_id][5] + n
        return {
            "id": number,
            "series": {"id": series_id, "name": SERIES[series_id][0]},
            "number": "[nn]" if SERIES[series_id][4] == 1 else str(n),
            "title": f"Folge {n}" if n % 2 else "",
            "key_date": "2016-03-00" if n == 1 else "",
            "on_sale_date": "",
            "editing_credits": ["Kim Beispiel"],
            "variant_of": None,
            "cover_url": f"http://{self.headers['Host']}/pic/{cover}.png?verify=1",
        }

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/v2/auth/token/" and body["password"] == "richtig":
            return self.answer(200, {"token": TOKEN})
        self.answer(400, {"non_field_errors": ["Unable to log in."]})

    def do_GET(self):
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if match := re.fullmatch(r"/pic/(\d+)\.png", parts.path):
            return self.answer(200, picture(int(match[1])), "image/png")
        self.server.asked.append((parts.path, query, self.headers.get("Authorization")))
        if query.get("search") == "zu viel":
            return self.answer(429, {"detail": "Request was throttled."})
        if query.get("search") == "kaputt":
            return self.answer(500, b"<h1>Error</h1>", "text/html")
        if parts.path == "/api/v2/series/":
            language = query.get("language")
            found = [series(n) for n, s in SERIES.items() if not language or s[2] == language]
            return self.answer(200, {"count": len(found), "next": None, "results": found})
        if match := re.fullmatch(r"/api/v2/series/(\d+)/", parts.path):
            return self.answer(200, series(int(match[1])))
        if parts.path == "/api/v2/issues/":
            number, page = int(query["series"]), int(query["page"])
            size = int(query["page_size"])
            first, last = (page - 1) * size + 1, min(page * size, SERIES[number][4])
            more = "weiter" if last < SERIES[number][4] else None
            found = [self.issue(number, n) for n in range(first, last + 1)]
            return self.answer(200, {"count": SERIES[number][4], "next": more, "results": found})
        if match := re.fullmatch(r"/api/v2/issues/(\d+)/", parts.path):
            stories = [
                story(6, pencils=["Alex Muster"]),
                story(
                    19,
                    title="Der Flug",
                    script=["Kim Beispiel (Idee)", "?"],
                    pencils=["Alex Muster"],
                    letters=["typeset"],
                    characters="Falke [Max Flug]; Eule (Gegner)",
                    genre="superhero; animal",
                    synopsis="Es wird Nacht.",
                ),
                story(19, title="Die Landung", script=["Robin Test, Jr."]),
                story(16, title="Werbung", script=["Niemand"]),
            ]
            return self.answer(200, self.issue(*divmod(int(match[1]), 1000)) | {"stories": stories})
        self.answer(404, {"detail": "Not found."})


def make_server(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.asked = []
    return server


if __name__ == "__main__":
    make_server(int(sys.argv[1])).serve_forever()
