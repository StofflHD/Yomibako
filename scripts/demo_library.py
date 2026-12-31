"""Erzeugt eine kleine Bibliothek aus selbst gezeichneten Seiten zum Ausprobieren.

Aufruf: python scripts/demo_library.py ./media
"""

import io
import math
import random
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK, PAPER = "#17191b", "#fbfbf9"


def font(size):
    return ImageFont.load_default(size)


def scenery(draw, box, rng, tone):
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=PAPER)
    kind = rng.choice(["berge", "linien", "stadt", "raster"])
    if kind == "linien":
        cx, cy = rng.randint(x0, x1), rng.randint(y0, y1)
        for n in range(0, 360, 5):
            angle = math.radians(n + rng.random() * 3)
            start, end = rng.randint(90, 160), 1500
            draw.line(
                [
                    cx + start * math.cos(angle),
                    cy + start * math.sin(angle),
                    cx + end * math.cos(angle),
                    cy + end * math.sin(angle),
                ],
                fill=INK,
                width=rng.randint(1, 5),
            )
    elif kind == "raster":
        for row, y in enumerate(range(y0, y1, 14)):
            for x in range(x0 + (row % 2) * 7, x1, 14):
                r = 1 + 5 * (y - y0) / (y1 - y0)
                draw.ellipse([x - r, y - r, x + r, y + r], fill=INK)
    elif kind == "berge":
        r = min(y1 - y0, x1 - x0) // 7
        sx = rng.randint(x0 + r, x1 - r)
        draw.ellipse(
            [sx - r, y0 + r // 2, sx + r, y0 + r // 2 + 2 * r], fill=tone, outline=INK, width=4
        )
        for layer, color in enumerate(["#b8bcbe", "#6c7276", INK]):
            base = y0 + (y1 - y0) * (45 + 17 * layer) // 100
            points = [(x, base + rng.randint(-60, 60)) for x in range(x0, x1 + 80, 80)]
            draw.polygon([*points, (x1 + 80, y1), (x0, y1)], fill=color)
    else:
        x = x0
        while x < x1:
            width, top = rng.randint(50, 110), rng.randint(y0 + (y1 - y0) // 4, y1 - 80)
            draw.rectangle([x, top, x + width, y1], fill=INK, outline=PAPER, width=3)
            for wy in range(top + 16, y1 - 12, 28):
                for wx in range(x + 12, x + width - 14, 22):
                    if rng.random() < 0.5:
                        draw.rectangle([wx, wy, wx + 8, wy + 13], fill=PAPER)
            x += width


def page(rng, tone, number, size=(900, 1300)):
    width, height = size
    canvas = Image.new("RGB", size, PAPER)
    y, margin = 40, 40
    rows = rng.choice([[0.5, 0.5], [0.3, 0.4, 0.3], [0.6, 0.4]])
    usable = height - 2 * margin - 30
    for share in rows:
        h, x = int(usable * share) - 14, margin
        splits = rng.choice([[1.0], [0.4, 0.6], [0.6, 0.4]])
        for part in splits:
            w = int((width - 2 * margin) * part) - (7 if len(splits) > 1 else 0)
            panel = Image.new("RGB", (w, h))
            scenery(ImageDraw.Draw(panel), (0, 0, w, h), rng, tone)
            canvas.paste(panel, (x, y))
            ImageDraw.Draw(canvas).rectangle([x, y, x + w, y + h], outline=INK, width=6)
            x += w + 14
        y += h + 14
    ImageDraw.Draw(canvas).text((width / 2, height - 28), str(number), INK, font(24), anchor="mm")
    return canvas


def cover(rng, tone, title, number):
    canvas = Image.new("RGB", (900, 1300), tone)
    draw = ImageDraw.Draw(canvas)
    panel = Image.new("RGB", (900, 860))
    scenery(ImageDraw.Draw(panel), (0, 0, 900, 860), rng, tone)
    canvas.paste(panel, (0, 440))
    for n, word in enumerate(title.split()):
        draw.text((50, 40 + n * 125), word, INK, font(120))
    draw.text(
        (850, 1250), str(number), tone, font(150), anchor="rs", stroke_width=10, stroke_fill=INK
    )
    return canvas


def save(path, images, info=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for n, image in enumerate(images):
            raw = io.BytesIO()
            image.save(raw, "JPEG", quality=82)
            archive.writestr(f"{n + 1:03}.jpg", raw.getvalue())
        if info:
            archive.writestr("ComicInfo.xml", f"<ComicInfo>{info}</ComicInfo>")


def main(target: Path):
    rng = random.Random(7)
    library = [
        ("Papierkraniche", "#e9b44c", 4),
        ("Nachtzug Nord", "#7fa8c9", 3),
        ("Bergwacht", "#9dbf8a", 3),
        ("Rote Laternen", "#e58a6f", 2),
        ("Zwei Inseln", "#79bdb5", 3),
        ("Glasstadt", "#b9a5cf", 2),
    ]
    for title, tone, volumes in library:
        for volume in range(1, volumes + 1):
            pages = [cover(rng, tone, title, volume)]
            pages += [page(rng, tone, n) for n in range(2, 13)]
            if volume == 1:
                pages[5] = page(rng, tone, 6, (1800, 1300))  # Panorama über zwei Seiten
            info = (
                f"<Volume>{volume}</Volume><Writer>Yomibako-Demo</Writer>"
                "<Summary>Automatisch gezeichnete Beispielseiten.</Summary>"
                "<Manga>YesAndRightToLeft</Manga>"
            )
            save(target / title / f"{title} v{volume:02}.cbz", pages, info)
    strips = [page(rng, "#f2c14e", n, (800, 2000)) for n in range(1, 9)]
    save(target / "Webtoon" / "Kapitel 1.cbz", strips[:5])
    save(target / "Webtoon" / "Kapitel 2.cbz", strips[5:])


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "./media"))
