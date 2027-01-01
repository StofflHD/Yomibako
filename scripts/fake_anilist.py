"""Kleiner Ersatz für AniList, damit die Tests ohne Internet auskommen."""

import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image


def media(number, title, base):
    return {
        "id": number,
        "status": "FINISHED",
        "volumes": 7,
        "countryOfOrigin": "KR" if "Manhwa" in title else "JP",
        "isAdult": title.endswith("Gaiden"),
        "startDate": {"year": 1998},
        "title": {"romaji": f"{title} Romaji", "english": title, "native": "漫画"},
        "description": "Erste Zeile.<br><br>\n<i>Kursiv</i> &amp; mehr. ~!Der Gärtner war es.!~",
        "genres": ["Comedy", "Drama"],
        "coverImage": {"extraLarge": f"{base}/cover.png"},
        "staff": {
            "edges": [
                {"role": "Story & Art", "node": {"name": {"full": "Aki Beispiel"}}},
                {"role": "Art Assistant", "node": {"name": {"full": "Hilfskraft"}}},
            ]
        },
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, status, body, kind="application/json", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        out = io.BytesIO()
        Image.new("RGB", (460, 650), "purple").save(out, "PNG")
        self.answer(200, out.getvalue(), "image/png")

    def do_POST(self):
        variables = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["variables"]
        self.server.asked.append(variables)
        base = f"http://{self.headers['Host']}"
        if variables.get("search") == "zu viel":
            return self.answer(429, b"{}", headers=[("Retry-After", "30")])
        if "id" in variables:
            data = {"Media": media(variables["id"], "Direkt", base)}
        elif variables["search"] == "nichts":
            data = {"Page": {"media": []}}
        else:
            name = variables["search"]
            data = {"Page": {"media": [media(11, name, base), media(12, f"{name} Gaiden", base)]}}
        self.answer(200, json.dumps({"data": data}).encode())


def make_server(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.asked = []
    return server


if __name__ == "__main__":
    make_server(int(sys.argv[1])).serve_forever()
