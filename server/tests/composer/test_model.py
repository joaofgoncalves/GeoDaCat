"""What a document of a map may hold, and how old ones stay readable."""

import json
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from geodacat.composer import model
from geodacat.composer.model import MapDocument
from geodacat.errors import Refused

FRAME: dict[str, Any] = {
    "id": "main", "box": {"width": 200, "height": 150}, "centre": [-8.4, 41.5], "scale": 25000,
}  # fmt: skip
# As version 0.15 writes it. Never change this text: maps like it lie in the catalogues of users.
OF_VERSION_1 = """{"version":1,"page":{"width":297.0,"height":210.0,"margin":10.0,
"background":"#ffffff"},"font":"Arial","layers":[{"id":"l1","name":"Roads","visible":true,
"opacity":0.5,"blend":"normal","in_legend":true,"kind":"vector",
"dataset":"0193e7a0-0000-7000-8000-000000000001","style":{"line":{"colour":"#7a3b12","width":0.4,
"dash":"dashed","casing":null,"casing_width":0.25}}},{"id":"l2","kind":"raster",
"dataset":"0193e7a0-0000-7000-8000-000000000002","blend":"multiply"},{"id":"l3",
"kind":"footprints","datasets":["0193e7a0-0000-7000-8000-000000000001"]}],
"frames":[{"id":"main","box":{"anchor":"top-left","dx":0.0,"dy":14.0,"width":200.0,
"height":150.0},"centre":[-8.4,41.5],"scale":25000.0,"crs":"EPSG:3763","border":null}],
"elements":[{"id":"e1","kind":"title","text":"Estradas","size":16.0,"bold":true},
{"id":"e2","kind":"scale_bar","frame":"main","box":{"anchor":"bottom-left"}},
{"id":"e3","kind":"scale","frame":"main"},{"id":"e4","kind":"north_arrow","frame":"main"}]}"""


def document(**parts: Any) -> MapDocument:
    return MapDocument.model_validate({"frames": [FRAME], **parts})


def test_a_map_of_version_1_opens_and_loses_nothing() -> None:
    read = model.read(OF_VERSION_1)
    stored, again = json.loads(OF_VERSION_1), json.loads(model.write(read))

    def holds(new: Any, old: Any) -> bool:
        if isinstance(old, dict):
            return all(holds(new[key], value) for key, value in old.items())
        if isinstance(old, list):
            return len(new) == len(old) and all(map(holds, new, old))
        return bool(new == old)

    assert holds(again, stored)
    assert model.read(model.write(read)) == read
    assert read.datasets() == [
        "0193e7a0-0000-7000-8000-000000000001", "0193e7a0-0000-7000-8000-000000000002",
    ]  # fmt: skip


def test_older_documents_go_through_every_step(monkeypatch: pytest.MonkeyPatch) -> None:
    def second(stored: dict[str, Any]) -> dict[str, Any]:
        stored["page"]["margin"] = stored["page"].pop("edge")
        return stored

    monkeypatch.setattr(model, "UPGRADES", {0: second})
    old = '{"version": 0, "page": {"edge": 7}}'
    assert model.read(old).page.margin == 7


@pytest.mark.parametrize(
    ("text", "reason"),
    [('{"version": 99}', "newer version"), ('{"version": 1, "pages": []}', "damaged")],
)
def test_what_cannot_be_read_says_why(text: str, reason: str) -> None:
    with pytest.raises(Refused, match=reason):
        model.read(text)


def test_colours_are_written_in_one_way() -> None:
    page = document(page={"background": "#AABBCC"}).page
    assert page.background == "#aabbcc"


WRONG: list[tuple[str, dict[str, Any]]] = [
    ("a field nobody knows", {"layer": []}),
    ("a name instead of a colour", {"page": {"background": "red"}}),
    ("margins as wide as the page", {"page": {"width": 100, "height": 50, "margin": 25}}),
    ("a page like a line", {"page": {"width": 100, "height": 5, "margin": 0}}),
    ("a size that is no number", {"page": {"width": float("nan")}}),
    ("a map without a size", {"frames": [{**FRAME, "box": {}}]}),
    ("a place that is not on Earth", {"frames": [{**FRAME, "centre": [200, 0]}]}),
    ("a system that does not exist", {"frames": [{**FRAME, "crs": "EPSG:999999"}]}),
    ("a system as a file", {"frames": [{**FRAME, "crs": "C:/secret.prj"}]}),
    ("two parts with one id", {"frames": [FRAME, FRAME]}),
    ("a scale bar without its map", {"elements": [{"id": "e", "kind": "scale_bar", "frame": "x"}]}),
    ("an unknown kind of layer", {"layers": [{"id": "l", "kind": "video"}]}),
    ("a layer without data", {"layers": [{"id": "l", "kind": "footprints", "datasets": []}]}),
    ("too many layers", {"layers": [
        {"id": f"l{i}", "kind": "raster", "dataset": str(uuid4())} for i in range(31)]}),
]  # fmt: skip


@pytest.mark.parametrize("parts", [parts for _, parts in WRONG], ids=[name for name, _ in WRONG])
def test_nonsense_is_refused(parts: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        document(**parts)


def test_a_document_has_a_largest_size() -> None:
    text = {"kind": "text", "text": "x" * 5000}
    few = document(elements=[{"id": f"e{i}", **text} for i in range(60)])
    assert len(model.write(few)) < model.LARGEST
    datasets = [str(uuid4()) for _ in range(model.MOST_DATASETS)]
    many = document(
        layers=[{"id": f"l{i}", "kind": "footprints", "datasets": datasets} for i in range(30)]
    )
    with pytest.raises(Refused, match="too much"):
        model.write(many)
