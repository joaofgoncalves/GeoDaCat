"""Translate a bounded subset of a QGIS style in a disposable reader. Never evaluate expressions."""

import base64
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from pydantic import BaseModel

from geodacat.composer import model as m
from geodacat.crawl.listing import CLOUD_ONLY
from geodacat.crawl.readers import ReaderProcess
from geodacat.databases import is_database
from geodacat.errors import Refused
from geodacat.paths import extended

LIMIT = 2_000_000


class Imported(BaseModel):
    style: m.VectorStyle | m.RasterStyle
    skipped: int = 0
    opacity: float = 1


def hex_colour(value: str) -> str:
    if value.startswith("#"):
        return value[:7]
    return "#" + bytes(int(s) for s in value.split(",")[:3]).hex()


def simple(node: ET.Element) -> tuple[m.Simple, str]:
    props = {
        o.get("name", o.get("k", "")): o.get("value", o.get("v", ""))
        for o in node.findall("./Option/Option") + node.findall("./prop")
    }
    line = node.get("class") == "SimpleLine"
    prefix = "line_" if line else "outline_"
    edge = hex_colour(props.get(prefix + "color", "#333333"))
    dash = props.get(prefix + "style", "solid")
    stroke = m.LineLook.model_validate(
        dict(
            colour=edge,
            width=max(0.05, float(props.get(prefix + "width", 0.26))),
            dash={"dash": "dashed", "dot": "dotted", "dash dot": "dash-dot"}.get(dash, "solid"),
        )
    )
    if line:
        return m.Simple(line=stroke), edge
    fill = hex_colour(props.get("color", "#2f66cf"))
    outline = None if dash == "no" else stroke
    if node.get("class") == "SimpleFill":
        return m.Simple(
            area=m.AreaLook(fill=None if props.get("style") == "no" else fill, outline=outline)
        ), fill
    shape = props.get("name", "circle")
    return m.Simple(
        point=m.PointLook.model_validate(
            dict(
                shape={"cross": "plus", "cross2": "cross", "equilateral_triangle": "triangle"}.get(
                    shape, shape
                ),
                size=props.get("size", 2),
                fill=fill,
                outline=outline,
            )
        )
    ), fill


def vector(root: ET.Element, node: ET.Element) -> Imported:
    skipped = 0
    symbols = {}
    for sym in node.findall("./symbols/symbol"):
        parts = sym.findall("layer")
        for part in parts:
            if (
                part.get("class") in ("SimpleMarker", "SimpleLine", "SimpleFill")
                and part.get("enabled") != "0"
            ):
                try:
                    symbols[sym.get("name", "")] = simple(part)
                    skipped += len(parts) - 1
                    break
                except ValueError:
                    pass
        else:
            skipped += 1
    if not symbols:
        raise ValueError()
    first = next(iter(symbols.values()))[0]
    style = m.VectorStyle.model_validate(first.model_dump(exclude_none=True))
    kind = node.get("type")
    if kind in ("categorizedSymbol", "graduatedSymbol"):
        grouped = kind == "categorizedSymbol"
        classes: list[m.Category] = []
        edges = []
        other = None
        for row in node.findall("./categories/category" if grouped else "./ranges/range"):
            value = row.get("value" if grouped else "upper", "")
            if row.get("symbol") not in symbols or len(classes) >= (12 if grouped else 9):
                skipped += 1
                continue
            look, colour = symbols[row.get("symbol", "")]
            item = m.Category(
                value=value,
                colour=colour,
                name=row.get("label", ""),
                visible=row.get("render") != "false",
                look=look,
            )
            if grouped and not value:
                other = item
                continue
            classes.append(item)
            if not grouped:
                edges.append(float(value))
        style.by = m.Classification(
            field=node.get("attr", "").strip('"'),
            method="categories" if grouped else "equal",
            classes=classes,
            edges=edges,
            other=other,
        )
    elif kind != "singleSymbol":
        raise ValueError()
    if root.get("labelsEnabled") == "1":
        label = root.find("./labeling/settings/text-style")
        if label is not None and label.get("fieldName") and label.get("isExpression", "0") == "0":
            style.labels = m.Labels(
                halo="#ffffff"
                if root.find('./labeling/settings/text-buffer[@bufferDraw="1"]') is not None
                else None,
                field=label.get("fieldName", ""),
                size=float(label.get("fontSize", "9")),
                colour=hex_colour(label.get("textColor", "#222222")),
            )
        else:
            skipped += 1
    skipped += len(node.findall(".//rule"))
    return Imported(style=style, skipped=skipped, opacity=float(root.findtext("layerOpacity", "1")))


def raster(node: ET.Element) -> Imported:
    mode = node.get("type")
    style = m.RasterStyle(ramp="grey", ranges=[(0, 255)])

    def limits(tag: str) -> tuple[float, float]:
        a = float(node.findtext(tag + "/minValue", "0"))
        b = float(node.findtext(tag + "/maxValue", "255"))
        return (a, b) if b > a else (0, 255)

    style.bands = [int(node.get("band", node.get("grayBand", "1")))]
    if mode == "singlebandgray":
        style.ranges = [limits("contrastEnhancement")]
        style.reverse = (
            node.findtext("rastershader/colorrampshader") == "WhiteToBlack"
            or node.get("gradient") == "WhiteToBlack"
        )
    elif mode == "multibandcolor":
        style.mode = "rgb"
        style.bands = [
            int(node.get(k + "Band", str(i + 1))) for i, k in enumerate(("red", "green", "blue"))
        ]
        style.ranges = [limits(k + "ContrastEnhancement") for k in ("red", "green", "blue")]
    elif mode == "hillshade":
        style.mode = "relief"
        style.sun = m.Sun(
            azimuth=float(node.get("azimuth", "315")),
            angle=float(node.get("angle", "45")),
            factor=float(node.get("zfactor", "1")),
        )
    elif mode in ("singlebandpseudocolor", "paletted"):
        items = (
            node.findall(".//paletteEntry")
            if mode == "paletted"
            else node.findall(".//colorrampshader/item")
        )
        if not items:
            raise ValueError()
        stops = sorted(
            [
                m.Swatch(
                    value=float(i.get("value", "")),
                    colour=hex_colour(i.get("color", "")),
                    name=i.get("label", ""),
                    visible=i.get("alpha") != "0",
                )
                for i in items
            ],
            key=lambda s: s.value,
        )
        style.classes = stops[:256]
        shader = node.find(".//colorrampshader")
        if (
            mode == "paletted"
            or len(stops) == 1
            or (shader is not None and shader.get("colorRampType") == "EXACT")
        ):
            style.mode = "classes"
        else:
            style.ranges = [(stops[0].value, stops[-1].value)]
            if shader is not None and shader.get("colorRampType") == "DISCRETE":
                style.mode = "steps"
    else:
        raise ValueError()
    return Imported(
        style=m.RasterStyle.model_validate(style.model_dump()),
        opacity=float(node.get("opacity", "1")),
        skipped=max(0, len(items) - 256)
        if mode in ("singlebandpseudocolor", "paletted")
        else int(node.get("multidirection") == "1"),
    )


def parse(data: bytes) -> Imported:
    if len(data) > LIMIT or b"\x00" in data:
        raise ValueError()
    xml = data.decode("utf-8-sig")
    xml = re.sub(
        r"""<!DOCTYPE qgis PUBLIC ['"]http://mrcc.com/qgis.dtd['"] ['"]SYSTEM['"]>""",
        "",
        xml,
        count=1,
    )
    if "<!ENTITY" in xml or "<!DOCTYPE" in xml:
        raise ValueError()
    root = ET.fromstring(xml)
    if root.tag != "qgis":
        raise ValueError()
    if (v := root.find("renderer-v2")) is not None:
        return vector(root, v)
    if (r := root.find(".//rasterrenderer")) is not None:
        return raster(r)
    raise ValueError()


def read(task: dict[str, Any]) -> dict[str, Any]:
    if "xml" in task:
        data = base64.b64decode(task["xml"])
    else:
        if is_database(task["path"]):
            return {"status": "absent"}
        file = Path(extended(task["path"])).with_suffix(".qml")
        if not file.is_file() or getattr(file.lstat(), "st_file_attributes", 0) & (
            CLOUD_ONLY | 1024
        ):
            return {"status": "absent"}
        with file.open("rb") as stream:
            data = stream.read(LIMIT + 1)
    return {"status": "read", "qml": parse(data).model_dump()}


PATIENCE = 30.0  # seconds, with the start of the reader on a busy computer


def upload(data: bytes) -> Imported:
    reader = ReaderProcess(limit=PATIENCE, in_front=True)
    try:
        result = reader.ask(
            {"do": "qml", "path": "style.qml", "xml": base64.b64encode(data).decode()}
        )
    finally:
        reader.close()
    if "took longer" in result.get("problem", ""):
        raise Refused("Reading the style took too long. The computer may be busy, so try again.")
    if result["status"] != "read":
        raise Refused("Choose a supported QGIS layer style.")
    return Imported.model_validate(result["qml"])
