import io
import zipfile

from PIL import Image

from yomibako.archive import shrink


def encoded(image, fmt="JPEG", **options):
    out = io.BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


def noise(width, height):
    return Image.effect_noise((width, height), 60).convert("RGB")


def opened(raw):
    return Image.open(io.BytesIO(raw))


def test_sizes():
    raw = encoded(noise(1700, 2500))
    small = shrink(raw)
    assert opened(small).size == (1200, 1765) and len(small) < len(raw) / 2
    assert opened(shrink(encoded(noise(3400, 2500)))).width == 2000
    # Kleine Seiten behalten ihre Größe.
    assert opened(shrink(encoded(noise(800, 1200), "PNG"))).size == (800, 1200)


def test_original_when_better():
    assert shrink(b"kein Bild") is None
    assert shrink(encoded(noise(600, 900), "WEBP", quality=20)) is None
    frames = [noise(1300, 1400), noise(1300, 1400)]
    assert shrink(encoded(frames[0], "GIF", save_all=True, append_images=frames[1:])) is None
    assert shrink(encoded(Image.new("RGB", (800, 20_000)), "PNG")) is None  # zu lang für WebP


def test_orientation_and_transparency():
    exif = Image.Exif()
    exif[0x0112] = 6  # um 90 Grad gedreht gespeichert
    assert opened(shrink(encoded(noise(1600, 1000), exif=exif))).size == (1000, 1600)
    image = noise(1400, 1500).convert("RGBA")
    image.putalpha(0)
    assert opened(shrink(encoded(image, "PNG"))).getpixel((5, 5))[3] == 0
    assert opened(shrink(encoded(noise(1400, 1500).convert("CMYK")))).mode == "RGB"


def test_page_in_both_sizes(app_client, config):
    path = config.media_dir / "A" / "1.cbz"
    path.parent.mkdir()
    raw = encoded(noise(1700, 2500))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("1.jpg", raw)
        archive.writestr("2.jpg", b"kaputt")
    client = app_client()
    series = client.get("/api/series").json()[0]["id"]
    book = client.get(f"/api/series/{series}").json()["books"][0]["id"]
    url = f"/api/books/{book}/pages"
    assert client.get(f"{url}/0").content == raw
    small = client.get(f"{url}/0?small=true")
    assert small.headers["content-type"] == "image/webp" and len(small.content) < len(raw) / 2
    broken = client.get(f"{url}/1?small=true")
    assert (broken.content, broken.headers["content-type"]) == (b"kaputt", "image/jpeg")
