import pytest
from conftest import make_cbz

from yomibako.gaps import find, numbers


def gaps(*names, hidden=()):
    return find([(f"S/{n}", "zip", {}, n not in hidden) for n in names])


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("One_Piece_v01 [Gruppe].cbz", ("volumes", "", {1})),
        ("Naruto Vol. 03 (2004).cbz", ("volumes", "", {3})),
        ("Naruto Band 3-5.cbz", ("volumes", "", {3, 4, 5})),
        ("Naruto v07-v09.cbz", ("volumes", "", {7, 8, 9})),
        ("Naruto v01 c003.cbz", ("chapters", "", {3})),
        ("Kapitel 10.5.cbz", ("chapters", "", set())),
        ("Ch. 12 - 20 Freunde.cbz", ("chapters", "", {12})),
        ("Vol. 1 - Vol. 3.cbz", ("volumes", "", {1, 2, 3})),
        ("Naruto 012.cbz", ("numbers", "naruto", {12})),
        ("007.cbz", ("numbers", "", {7})),
        ("Mac 3 und mehr.cbz", None),
        ("Solo.cbz", None),
        ("v1.part1.rar", ("volumes", "", {1})),
    ],
)
def test_numbers_from_names(name, expected):
    assert numbers(f"S/{name}", "zip", {"split": True} if "part" in name else {}) == expected


def test_comic_info_wins():
    assert numbers("S/v9.cbz", "zip", {"volume": "2"}) == ("volumes", "", {2})
    assert numbers("S/v9.cbz", "zip", {"volume": "2", "number": "5"}) == ("chapters", "", {5})
    assert numbers("S/Heft 4.cbz", "zip", {"volume": "2019"}) == ("numbers", "heft", {4})


def test_gaps():
    assert gaps("v1.cbz", "v2.cbz", "v3.cbz") == {}
    assert gaps("v3.cbz", "v5.cbz", "v9.cbz") == {"volumes": [[1, 2], [4, 4], [6, 8]]}
    assert gaps("c100.cbz", "c102.cbz") == {"chapters": [[101, 101]]}
    assert gaps("v1.cbz", "v3.cbz", "c20.cbz", "c22.cbz") == {
        "volumes": [[2, 2]],
        "chapters": [[21, 21]],
    }
    # Zahlen im Titel sind noch keine Zählung.
    assert gaps("Catch 22.cbz") == gaps("Gantz 2.cbz", "Akira 9.cbz") == gaps("Solo.cbz") == {}
    # Verborgenes zählt als vorhanden, das Ende der Serie bleibt geheim.
    names = ("v1.cbz", "v2.cbz", "v4.cbz", "v9.cbz")
    assert gaps(*names, hidden=("v2.cbz", "v9.cbz")) == {"volumes": [[3, 3]]}


def test_series_page(app_client, config):
    for n in (1, 2, 4):
        make_cbz(config.media_dir / "A" / f"Band {n}.cbz")
    client = app_client()
    number = client.get("/api/series").json()[0]["id"]
    assert client.get(f"/api/series/{number}").json()["gaps"] == {"volumes": [[3, 3]]}
