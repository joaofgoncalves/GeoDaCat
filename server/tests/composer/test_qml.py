from pathlib import Path

import pytest

from geodacat.composer import model as m
from geodacat.composer import qml
from geodacat.errors import Refused


@pytest.mark.parametrize(
    "data",
    [
        b" " * (qml.LIMIT + 1),
        b'<!DOCTYPE qgis [<!ENTITY x "x">]><qgis>&x;</qgis>',
        b"<qgis/>".decode().encode("utf-16"),
    ],
)
def test_untrusted(data: bytes) -> None:
    with pytest.raises(ValueError):
        qml.parse(data)


@pytest.mark.parametrize(
    ("kind", "attr"), [("SimpleLine", "line"), ("SimpleMarker", "point"), ("SimpleFill", "area")]
)
def test_single(tmp_path: Path, kind: str, attr: str) -> None:
    file = tmp_path / "a.qml"
    file.write_text(
        f"""<qgis>
<renderer-v2 type="singleSymbol">
<symbols>
<symbol>
<layer class="{kind}"/>
<layer class="Bad"/>
</symbol>
</symbols>
</renderer-v2>
</qgis>"""
    )
    result = qml.read({"path": str(file.with_suffix(".shp"))})["qml"]
    assert result["skipped"] == 1 and result["style"][attr]


@pytest.mark.parametrize(
    ("kind", "rows"),
    [
        ("categorizedSymbol", '<categories><category symbol="0" value="farm"/></categories>'),
        ("graduatedSymbol", '<ranges><range upper="12" symbol="0"/></ranges>'),
    ],
)
def test_groups(kind: str, rows: str) -> None:
    xml = f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis labelsEnabled="1">
<renderer-v2 type="{kind}" attr="use">{rows}<symbols>
<symbol name="0">
<layer class="SimpleFill">
<Option>
<Option name="color" value="255,0,0,255"/>
</Option>
</layer>
</symbol>
</symbols>
</renderer-v2>
<labeling>
<settings>
<text-style fieldName="use"/>
</settings>
</labeling>
</qgis>"""
    style = qml.upload(xml.encode()).style
    assert isinstance(style, m.VectorStyle) and style.labels and style.labels.field == "use"
    assert style.by and style.by.classes[0].colour == "#ff0000"


@pytest.mark.parametrize(
    ("kind", "mode"),
    [
        ("singlebandgray", "stretched"),
        ("singlebandpseudocolor", "stretched"),
        ("paletted", "classes"),
        ("multibandcolor", "rgb"),
        ("hillshade", "relief"),
    ],
)
def test_images(kind: str, mode: str) -> None:
    xml = f"""<qgis>
<pipe>
<rasterrenderer type="{kind}">
<paletteEntry value="1" color="#110022"/>
<colorrampshader>
<item value="1" color="#110022"/>
<item value="2" color="#ffffff"/>
</colorrampshader>
</rasterrenderer>
</pipe>
</qgis>"""
    style = qml.parse(xml.encode()).style
    assert isinstance(style, m.RasterStyle) and style.mode == mode


def test_shade_uses_slope_not_elevation() -> None:
    import numpy as np

    from geodacat.composer.rasters import rgba

    style = qml.parse(b'<qgis><rasterrenderer type="hillshade" angle="30"/></qgis>').style
    assert isinstance(style, m.RasterStyle)
    data = np.ones((2, 4, 4))
    data[0] *= -200
    assert rgba(style, data, 1)[0, 0, 0] == 127
    data[0] += 500
    assert rgba(style, data, 1)[0, 0, 0] == 127


def test_a_busy_computer_is_not_the_fault_of_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qml, "PATIENCE", 0.01)
    with pytest.raises(Refused, match="too long"):
        qml.upload(b"<qgis/>")
