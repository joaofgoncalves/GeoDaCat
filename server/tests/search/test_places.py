import pytest

from geodacat.search.places import coordinates, find


def test_towns_are_found_by_the_start_of_their_name() -> None:
    assert find("evora")[0].name == "Évora"
    assert find("Évo")[0].country == "PT"
    assert any(p.name == "Vila do Conde" for p in find("vila do con"))
    assert any(p.name == "São Paulo" for p in find("paulo"))
    assert find("lisboa")[0].country == "PT"
    assert find("München")[0].country == "DE"
    assert find("x") == []
    assert find("[a-z") == []


@pytest.mark.parametrize(
    ("text", "lat", "lon"),
    [
        ("38.72, -9.14", 38.72, -9.14), ("38.72 -9.14", 38.72, -9.14),
        ("38.72 N 9.14 W", 38.72, -9.14), ("9.14W, 38.72N", 38.72, -9.14),
        ("38.72° N, 9.14° W", 38.72, -9.14),
    ],
)  # fmt: skip
def test_coordinates(text: str, lat: float, lon: float) -> None:
    place = coordinates(text)
    assert place is not None
    assert (place.lat, place.lon) == (lat, lon)


def test_not_coordinates() -> None:
    for text in ("2019", "95.1, 10", "Road 12", ""):
        assert coordinates(text) is None
