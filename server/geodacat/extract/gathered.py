"""Joins what a web service handed over, so that it can be read like any file. Runs only in a
worker process: pictures and shapes of strangers may be damaged."""

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from osgeo import gdal, ogr, osr
from PIL import Image, ImageDraw, ImageFont

from geodacat.extract.handing import OWN_FILE
from geodacat.extract.services import plain, system

PICTURES = ("PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF")
LARGEST = 60_000_000  # pixels


def reference(code: str) -> Any:
    ref = osr.SpatialReference()
    found = system(code)
    if found is None:
        raise ValueError("GeoDaCat does not know this coordinate system.")
    ref.ImportFromWkt(found.to_wkt())
    ref.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return ref


def picture(task: dict[str, Any]) -> dict[str, Any]:
    """Lays pieces side by side and turns them into the wanted system, size and extent. Writes a
    GeoTIFF or a NumPy file as finished maps need it, or answers with a WebP."""
    pieces = task["pieces"]
    west = min(p["bounds"][0] for p in pieces)
    south = min(p["bounds"][1] for p in pieces)
    east = max(p["bounds"][2] for p in pieces)
    north = max(p["bounds"][3] for p in pieces)
    one = pieces[0]
    across = (one["bounds"][2] - one["bounds"][0]) / one["size"][0]
    down = (one["bounds"][3] - one["bounds"][1]) / one["size"][1]
    width, height = max(1, round((east - west) / across)), max(1, round((north - south) / down))
    if width * height > LARGEST:
        raise ValueError("The picture is too large.")
    joined = np.zeros((height, width, 4), np.uint8)
    for piece in pieces:
        with Image.open(io.BytesIO(Path(piece["file"]).read_bytes()), formats=PICTURES) as found:
            if found.width * found.height > LARGEST:
                raise ValueError("The picture is too large.")
            image = found.convert("RGBA")
        size = tuple(piece["size"])
        if image.size != size:  # some services keep to limits that they do not mention
            image = image.resize(size, Image.Resampling.BILINEAR)
        left = round((piece["bounds"][0] - west) / across)
        top = round((north - piece["bounds"][3]) / down)
        part = joined[top : top + size[1], left : left + size[0]]
        part[:] = np.asarray(image)[: part.shape[0], : part.shape[1]]
    if not joined[:, :, 3].any():
        return {"status": "read", "empty": True}
    source = gdal.GetDriverByName("MEM").Create("", width, height, 4, gdal.GDT_Byte)
    source.SetSpatialRef(reference(task["from"]))
    source.SetGeoTransform((west, (east - west) / width, 0, north, 0, (south - north) / height))
    for i in range(4):
        source.GetRasterBand(i + 1).WriteArray(joined[:, :, i])
    source.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
    out = task.get("out")
    file = out if out and out.endswith(".tif") else ""
    options: dict[str, Any] = {"format": "MEM"}
    if file:
        small = ["COMPRESS=DEFLATE", "ZLEVEL=1", "TILED=YES", "PHOTOMETRIC=RGB"]
        options = {"format": "GTiff", "creationOptions": small}
    wide, high = task["size"]
    made = gdal.Warp(
        file, source, dstSRS=reference(task["crs"]), outputBounds=task["bounds"],
        width=wide, height=high, dstAlpha=True, resampleAlg="bilinear", multithread=False,
        **options,
    )  # fmt: skip
    if file:
        made.FlushCache()
        return {"status": "read", "empty": False}
    pixels = made.ReadAsArray().transpose(1, 2, 0)
    if not pixels[:, :, 3].any():
        return {"status": "read", "empty": True}
    if out:
        np.save(out, pixels)
        return {"status": "read", "empty": False}
    data = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(pixels), "RGBA").save(data, "WEBP", quality=88, method=1)
    return {
        "status": "read", "empty": False,
        "image": base64.b64encode(data.getvalue()).decode("ascii"),
    }  # fmt: skip


def shapes(task: dict[str, Any]) -> dict[str, Any]:
    """Adds one page of shapes to a GeoPackage in degrees. Says how many there are in all, and
    where the next page is."""
    path, out = Path(task["path"]), task["out"]
    said: dict[str, Any] = {}
    if task["form"] == "json":
        found = json.loads(path.read_bytes())
        if not isinstance(found, dict) or not isinstance(found.get("features"), list):
            raise ValueError("The service hands over no shapes.")
        links = [one for one in found.get("links") or [] if isinstance(one, dict)]
        following = next((one for one in links if one.get("rel") == "next"), {})
        if following.get("method", "GET").upper() == "GET":
            said["next"] = str(following.get("href") or "")
        total = found.get("numberMatched", found.get("totalFeatures"))
        context = found.get("context")
        if total is None and isinstance(context, dict):  # older STAC services
            total = context.get("matched")
        said["matched"] = total if isinstance(total, int) and total >= 0 else None
        said["count"] = len(found["features"])
        if not found["features"]:
            return {"status": "read", **said}
    else:
        beginning = path.read_bytes()[:4000].decode("utf-8", "replace")
        said["matched"] = number_in(beginning, "numberMatched")
    drivers = ["GeoJSON"] if task["form"] == "json" else ["GML"]
    options = [] if task["form"] == "json" else ["WRITE_GFS=NO", "DOWNLOAD_SCHEMA=NO"]
    source = gdal.OpenEx(str(path), gdal.OF_VECTOR | gdal.OF_READONLY, allowed_drivers=drivers,
                         open_options=options)  # fmt: skip
    layer = source.GetLayer(0) if source is not None and source.GetLayerCount() else None
    if layer is None:
        return {"status": "read", "count": 0, **said}
    said["count"] = int(layer.GetFeatureCount())
    if said["count"] == 0:
        return {"status": "read", **said}
    is_turned = turned(layer, task.get("expected"))
    exists = Path(out).exists()
    names = [] if exists else ["FID=geodacat_fid", "GEOMETRY_NAME=geodacat_shape"]
    with gdal.config_options(OWN_FILE):
        gdal.VectorTranslate(
            out, source, format="GPKG", layerName="layer", layers=[layer.GetName()],
            accessMode="append" if exists else None, addFields=exists, skipFailures=True,
            srcSRS=None if layer.GetSpatialRef() else "EPSG:4326",
            dstSRS="EPSG:4326", reproject=True, geometryType=None if exists else "GEOMETRY",
            layerCreationOptions=names,
        )  # fmt: skip
    source = layer = None
    if is_turned:
        turn(out)
    return {"status": "read", **said}


def number_in(beginning: str, name: str) -> int | None:
    found = re.search(rf'{name}="(\d+)"', beginning)
    return int(found[1]) if found else None


def turned(layer: Any, expected: list[float] | None) -> bool:
    """A few services mix up latitude and longitude. The place gives it away."""
    if not expected:
        return False
    x0, x1, y0, y1 = layer.GetExtent()
    west, south, east, north = expected
    if west > east:
        return False

    def meets(a: tuple[float, float, float, float]) -> bool:
        return a[0] <= east and a[2] >= west and a[1] <= north and a[3] >= south

    return not meets((x0, y0, x1, y1)) and meets((y0, x0, y1, x1))


def turn(path: str) -> None:
    source = ogr.Open(path, update=1)
    layer = source.GetLayer(0)
    layer.StartTransaction()
    for feature in layer:
        shape = feature.GetGeometryRef()
        if shape is not None:
            shape.SwapXY()
            feature.SetGeometry(shape)
            layer.SetFeature(feature)
    layer.CommitTransaction()


def words(task: dict[str, Any]) -> dict[str, Any]:
    """What a service says about a place, as lines of a name and a value."""
    data = Path(task["path"]).read_bytes()[:500_000]
    lines: list[list[str]] = []
    if task["form"] == "arcgis":
        return {"status": "read", "lines": esri_words(json.loads(data))}
    if "json" in task["form"]:
        found = json.loads(data)
        for feature in (found.get("features") or [])[:10] if isinstance(found, dict) else []:
            if lines:
                lines.append(["", ""])
            for name, value in list((feature.get("properties") or {}).items())[:60]:
                if value is not None and not isinstance(value, (dict, list)):
                    lines.append([str(name)[:200], str(value)[:1000]])
        return {"status": "read", "lines": lines}
    text = data.decode("utf-8", "replace")
    if "html" in task["form"]:
        text = "\n".join(filter(None, (plain(row) for row in re.split(
            r"(?i)</tr>|<br\s*/?>|</p>|</li>|</h\d>", text))))  # fmt: skip
    for line in text.splitlines()[:100]:
        name, sign, value = line.partition("=")
        if set(line.strip()) <= set("-=_* "):
            continue
        lines.append([name.strip()[:200], value.strip()[:1000]] if sign else ["", line.strip()])
    return {"status": "read", "lines": lines}


def esri_words(found: Any) -> list[list[str]]:
    if not isinstance(found, dict) or "error" in found:
        return []
    value = found.get("value")
    if isinstance(value, (str, int, float)):  # pictures: what is in the pixel
        return [] if value in ("", "NoData") else [["Value", str(value)[:1000]]]
    lines: list[list[str]] = []
    results = [one for one in found.get("results") or [] if isinstance(one, dict)]
    layers = {one.get("layerName") for one in results}
    for one in results[:10]:
        if lines:
            lines.append(["", ""])
        if len(layers) > 1:
            lines.append(["", str(one.get("layerName"))[:200]])
        said = one.get("attributes")
        for name, value in list(said.items() if isinstance(said, dict) else [])[:60]:
            is_empty = value is None or value in ("", "Null")
            if not is_empty and not isinstance(value, (dict, list)) and name.lower() != "shape":
                lines.append([str(name)[:200], str(value)[:1000]])
    return lines


FONT = Path(__file__).parents[1] / "composer" / "fonts" / "IBMPlexSansCondensed-Regular.ttf"
MOST_SIGNS = 80


def legend(task: dict[str, Any]) -> dict[str, Any]:
    """Signs with their words, one below the other, from what an ArcGIS server says."""
    found = json.loads(Path(task["path"]).read_bytes())
    wanted = task["layers"]
    rows: list[tuple[Image.Image | None, str]] = []
    listed = found.get("layers") if isinstance(found, dict) else None
    layers = [
        one for one in listed or []
        if isinstance(one, dict) and (wanted is None or str(one.get("layerId")) in wanted)
    ]  # fmt: skip
    for layer in layers:
        signs = [one for one in layer.get("legend") or [] if isinstance(one, dict)]
        name = plain(layer.get("layerName"))[:80]
        if len(layers) > 1 and len(signs) > 1:
            rows.append((None, name))
        for one in signs:
            data = base64.b64decode(str(one.get("imageData") or "")[:200_000])
            sign = None
            if data:
                with Image.open(io.BytesIO(data), formats=PICTURES) as opened:
                    if max(opened.size) <= 600:
                        sign = opened.convert("RGBA")
            words_ = plain(one.get("label"))[:80] or (name if len(signs) == 1 else "")
            if sign is not None or words_:
                rows.append((sign, words_))
    if not rows:
        return {"status": "read", "image": None}
    rows = [*rows[:MOST_SIGNS], *([(None, "…")] if len(rows) > MOST_SIGNS else [])]
    font = ImageFont.truetype(str(FONT), 13)
    indent = max((sign.width for sign, _ in rows if sign), default=0) + 6
    width = round(max(font.getlength(said) + (indent if sign else 0) for sign, said in rows)) + 10
    heights = [max(18, sign.height + 2 if sign else 0) for sign, _ in rows]
    picture = Image.new("RGB", (max(width, indent + 4), sum(heights) + 4), "white")
    pen, top = ImageDraw.Draw(picture), 2
    for (sign, said), height in zip(rows, heights, strict=True):
        if sign:
            picture.paste(sign, (2, top + (height - sign.height) // 2), sign)
        at = (4 + (indent if sign else 0), top + height / 2)
        pen.text(at, said, "#222", font=font, anchor="lm")
        top += height
    out = io.BytesIO()
    picture.save(out, "PNG")
    return {"status": "read", "image": base64.b64encode(out.getvalue()).decode("ascii")}
