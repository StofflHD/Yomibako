import io
import threading

import pytest
from PIL import Image

from yomibako import pdf
from yomibako.archive import Book, BookError


def make_pdf(path, sizes=((1200, 1800), (2400, 1800), (1200, 1800)), rotate=None):
    """Wie ein Scan: jede Seite ist ein einziges Bild, 200 Pixel je Zoll."""
    path.parent.mkdir(parents=True, exist_ok=True)
    colors = ("red", "green", "blue")
    pages = [Image.new("RGB", size, colors[n % 3]) for n, size in enumerate(sizes)]
    pages[0].save(path, "PDF", save_all=True, append_images=pages[1:], resolution=200)
    if rotate:
        document = pdf.pdfium.PdfDocument(path.read_bytes())
        document[0].set_rotation(rotate)
        document.save(path)
        document.close()
    return path


def opened(raw):
    return Image.open(io.BytesIO(raw))


def test_scanned_pages_keep_their_resolution(tmp_path):
    with Book(make_pdf(tmp_path / "a.pdf"), "zip") as book:
        assert book.pages() == ["1.jpg", "2.jpg", "3.jpg"]
        page = opened(book.read("1.jpg"))
        assert (
            page.format == "JPEG" and abs(page.width - 1200) <= 2 and abs(page.height - 1800) <= 2
        )
        assert page.getpixel((600, 900))[0] > 240
        assert opened(book.read("2.jpg")).width == 2400
        ratios = [round(w / h, 2) for w, h in book.dimensions(book.pages())]
        assert ratios == [0.67, 1.33, 0.67]
        small = opened(book.preview("3.jpg", 200))
        assert small.format == "WEBP" and small.size == (200, 300)


def test_rotation_and_long_strips(tmp_path):
    with Book(make_pdf(tmp_path / "a.pdf", rotate=90), "zip") as book:
        assert opened(book.read("1.jpg")).size == (1800, 1200)
        assert book.dimensions([])[0][0] > book.dimensions([])[0][1]
    with Book(make_pdf(tmp_path / "b.pdf", sizes=[(800, 24000)]), "zip") as book:
        page = opened(book.read("1.jpg"))
        assert page.width * page.height <= pdf.MAX_PIXELS * 1.01


def test_broken_and_protected(tmp_path):
    broken = tmp_path / "kaputt.pdf"
    broken.write_bytes(b"%PDF-1.7\nnix")
    with Book(broken, "zip") as book, pytest.raises(BookError, match="beschädigt"):
        book.pages()
    # Nach einem Fehler geht es normal weiter.
    with Book(make_pdf(tmp_path / "a.pdf"), "zip") as book:
        assert len(book.pages()) == 3


def test_password(tmp_path):
    with Book(PASSWORD_PDF(tmp_path), "zip") as book, pytest.raises(BookError, match="Passwort"):
        book.pages()


def PASSWORD_PDF(tmp_path):
    # Kleinstes PDF mit RC4-Schutz; der Schlüssel passt zu keinem leeren Passwort.
    raw = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]>>endobj\n"
        b"4 0 obj<</Filter/Standard/V 1/R 2/P -4/O<"
        + b"11" * 32
        + b">/U<"
        + b"22" * 32
        + b">>>endobj\ntrailer<</Root 1 0 R/Encrypt 4 0 R/ID[<00><00>]/Size 5>>\n%%EOF"
    )
    path = tmp_path / "p.pdf"
    path.write_bytes(raw)
    return path


def test_threads_do_not_disturb_each_other(tmp_path):
    path, results = make_pdf(tmp_path / "a.pdf"), []

    def read(number):
        with Book(path, "zip") as book:
            results.append((number, opened(book.read(f"{number}.jpg")).getpixel((50, 50))))

    threads = [threading.Thread(target=read, args=(n % 3 + 1,)) for n in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 12
    assert len({n: color for n, color in results}) == 3 == len(set(results))


def test_waiting_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "WAIT", 0.01)
    path = make_pdf(tmp_path / "a.pdf")
    with pdf._lock, Book(path, "zip") as book, pytest.raises(BookError, match="anderes PDF"):
        book.pages()


def test_upload_and_read(admin, tmp_path):
    raw = make_pdf(tmp_path / "x.pdf").read_bytes()
    url = "/api/admin/uploads?folder=Akte&name="
    assert admin.post(url + "Band 1.pdf", content=raw).status_code == 201
    assert admin.post(url + "Band 2.pdf", content=b"%PDF-nix").status_code == 422
    # Der Inhalt zählt, nicht die Endung.
    assert admin.post(url + "Band 3.cbz", content=raw).status_code == 201
    item = next(s for s in admin.get("/api/series").json() if s["title"] == "Akte")
    book = admin.get(f"/api/series/{item['id']}").json()["books"][0]
    assert (book["title"], book["page_count"], book["error"]) == ("Band 1", 3, None)
    detail = admin.get(f"/api/books/{book['id']}").json()
    assert len(detail["dimensions"]) == 3
    page = admin.get(f"/api/books/{book['id']}/pages/1")
    assert page.headers["content-type"] == "image/jpeg" and opened(page.content).width == 2400
    for path in ("cover", "thumbs/2"):
        assert opened(admin.get(f"/api/books/{book['id']}/{path}").content).format == "WEBP"
