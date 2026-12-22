"""Models that are written as text. A library that reads them line by line is the measure."""

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import trimesh
from PIL import Image
from solids import house

from geodacat.crawl.readers import patience
from geodacat.extract import blocks, meshes, stereo, wavefront
from geodacat.extract.solids import Scene
from geodacat.formats import BY_NAME
from geodacat.preview import solid
from geodacat.preview.image import Output

SQUARE = "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"


def write(folder: Path, text: str, name: str = "model.obj") -> Path:
    path = folder / name
    path.write_bytes(text.encode())
    return path


def corners(scene: Scene) -> np.ndarray:
    """All triangles in a fixed order."""
    found = np.concatenate([m.places[m.triangles] for m in scene.models]).reshape(-1, 9)
    return found[np.lexsort(found.T)]


@pytest.mark.parametrize("block", [64, 1000, 8_000_000])
def test_the_same_as_line_by_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, block: int
) -> None:
    monkeypatch.setattr(blocks, "BLOCK", block)
    shape = trimesh.creation.icosphere(subdivisions=3, radius=12.5)
    shape.vertices += (-431.123456, 77.5, 0.000012)
    path = tmp_path / "ball.obj"
    shape.export(path)
    ours = wavefront.scene(path)
    theirs, _ = meshes.load_with_trimesh(str(path), "obj", False, path.parent)
    assert np.allclose(corners(ours), corners(theirs), atol=1e-9)
    look = wavefront.survey(path)
    assert (look.faces, look.vertices) == (len(shape.faces), len(shape.vertices))
    assert look.bounds and np.allclose(look.bounds, shape.bounds, atol=1e-6)


@pytest.mark.parametrize(
    ("faces", "triangles"),
    [
        ("f 1 2 3 4\n", 2),
        ("f 1/1 2/1 3/1\nf 1//1 3//1 4//1\n", 2),
        ("f 1/1/1 2/1/1 3/1/1 4/1/1\nf 1 2 3\n", 3),
        ("f -4 -3 -2 -1\r\n", 2),
        ("  f 1 2 3\n\tf 1 3 4", 2),
        ("f 1 2\nf 1 2 3\n", 1),
    ],
)
def test_faces_in_every_way_of_writing(tmp_path: Path, faces: str, triangles: int) -> None:
    path = write(tmp_path, SQUARE + "vt 0 0\nvn 0 0 1\n" + faces)
    found = wavefront.scene(path)
    assert found.faces == triangles == wavefront.survey(path).faces
    assert len(corners(found)) == triangles
    assert corners(found).max() == 1


def test_numbers_that_count_back_from_the_middle(tmp_path: Path) -> None:
    """Each object can begin its places anew and name them from the end."""
    far = SQUARE.replace("0\n", "5\n")
    found = wavefront.scene(write(tmp_path, SQUARE + "f -4 -3 -2\n" + far + "f -4 -3 -2\n"))
    assert sorted(corners(found)[:, 2]) == [0, 5]


def test_powers_long_numbers_and_colours(tmp_path: Path) -> None:
    text = (
        "\ufeffv 1e2 -2.5E-1 0.12345678901234567890 1 0 0\n"
        "v +3. .5 -7 1 0 0\nv 0 0 0 1 0 0\nf 1 2 3\n"
    )
    found = wavefront.scene(write(tmp_path, text))
    assert np.allclose(found.models[0].places[0], [100, -0.25, 0.1234567890123])
    assert np.allclose(found.models[0].places[1], [3, 0.5, -7])
    assert found.models[0].colours is not None
    assert found.models[0].colours[0].tolist() == [255, 0, 0]


def test_materials_and_pictures(tmp_path: Path) -> None:
    Image.new("RGB", (8, 8), (10, 200, 30)).save(tmp_path / "my skin.png")
    write(tmp_path, "newmtl red\nKd 1 0 0\nnewmtl skin\nmap_Kd my skin.png\n", "a list.mtl")
    text = (
        f"mtllib a list.mtl\n{SQUARE}vt 0 0\nvt 1 0\nvt 1 1\nusemtl red\nf 1 2 3\n"
        "usemtl skin\nf 1/1 3/3 4/2\n"
    )
    path = write(tmp_path, text)
    found = wavefront.scene(path)
    assert [m.texture for m in found.models] == [None, 0]
    assert found.models[0].colours is not None
    assert found.models[0].colours[0].tolist() == [255, 0, 0]
    assert found.textures[0][0, 0].tolist() == [10, 200, 30]
    look = wavefront.survey(path)
    assert (look.parts, look.textures) == (2, 1)
    assert solid.draw(path, "Wavefront OBJ", Output(size=128), None).data


@pytest.mark.parametrize(
    "name", [r"\\stranger\share\a.png", "//stranger/share/a.png", "http://stranger/a.png",
             r"C:\work\a.png"],
)  # fmt: skip
def test_names_never_lead_to_another_computer(tmp_path: Path, name: str) -> None:
    assert wavefront.beside(tmp_path, name) is None
    (tmp_path / "a.png").touch()
    assert wavefront.beside(tmp_path, name) == tmp_path / "a.png"


PLACES = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype="<f4").tobytes()


def gltf(folder: Path, buffer: str) -> Path:
    path = folder / "model.gltf"
    view = {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}
    facts = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [view | {"min": [0, 0, 0], "max": [1, 1, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": 36}],
        "buffers": [{"uri": buffer, "byteLength": 36}],
    }  # fmt: skip
    path.write_text(json.dumps(facts), encoding="utf-8")
    return path


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every name of another computer that Windows would be asked about."""
    found: list[str] = []
    for owner, function in ((os.path, "realpath"), (os, "stat"), (Path, "is_file")):
        really = getattr(owner, function)

        def watched(path: Any, *more: Any, really: Any = really, **options: Any) -> Any:
            name = str(path).replace("/", "\\").removeprefix("\\\\?\\")
            if name.startswith(("\\\\", "UNC\\")):
                found.append(str(path))
                raise OSError("Nobody may be asked.")
            return really(path, *more, **options)

        monkeypatch.setattr(owner, function, watched)
    return found


@pytest.mark.parametrize("name", [r"\\stranger\share\x.bin", "%5C%5Cstranger/share/x.bin"])
def test_the_library_does_not_lead_to_another_computer_either(
    tmp_path: Path, asked: list[str], name: str
) -> None:
    path = gltf(tmp_path, name)
    with pytest.raises(FileNotFoundError):
        meshes.survey(path, "glTF")
    (tmp_path / "x.bin").write_bytes(PLACES)  # as the one who made it meant
    assert meshes.survey(path, "glTF").faces == 1
    ply = tmp_path / "model.ply"
    trimesh.Trimesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]]).export(ply)
    data = ply.read_bytes().replace(
        b"element vertex", b"comment TextureFile " + name.encode() + b"\nelement vertex", 1
    )
    ply.write_bytes(data)
    assert meshes.survey(ply, "PLY").faces == 1
    for content in (r"\\stranger\a\b.glb", "//stranger/a/b.glb", "https://stranger/b.glb"):
        tile = meshes.Tile(0, np.eye(4), content, {})
        assert meshes.local_content(tmp_path, tile) is None
    assert asked == []


def test_names_with_a_space_are_found(tmp_path: Path) -> None:
    (tmp_path / "my data.bin").write_bytes(PLACES)
    assert meshes.survey(gltf(tmp_path, "my%20data.bin"), "glTF").faces == 1


@pytest.mark.parametrize(
    "text", ["v 1 2 nan\n", "v 1 2 3\\\n\n", "v 1 2\n", "v 1 2 3\nf 1/ 1/ 1/ 1/"]
)
def test_what_is_unusual_is_left_to_the_library(tmp_path: Path, text: str) -> None:
    with pytest.raises(blocks.Unusual):
        wavefront.scene(write(tmp_path, text))


def test_stl_as_text(tmp_path: Path) -> None:
    path = tmp_path / "house.stl"
    house().export(path, file_type="stl_ascii")
    assert stereo.is_text(path)
    theirs, _ = meshes.load_with_trimesh(str(path), "stl", False, path.parent)
    assert np.allclose(corners(stereo.scene(path)), corners(theirs))
    house().export(tmp_path / "numbers.stl")
    assert not stereo.is_text(tmp_path / "numbers.stl")
    found = meshes.read_mesh(path, BY_NAME["STL"])[0]
    assert found.feature_count == len(house().faces)


def test_large_files_get_more_time(tmp_path: Path) -> None:
    file = tmp_path / "large.obj"
    with file.open("wb") as out:
        out.truncate(1000)
    assert patience(120, file) == 120
    with file.open("wb") as out:
        out.truncate(1_000_000_000)
    assert patience(120, file) == 250
    assert patience(20, file) == 100
    assert patience(120, "postgresql://somebody@server/db") == 120
