# ruff: noqa: E501
"""A small web service with invented layers, on this computer only.

The colour of a place says where it is: red grows from west to east, green from south to north.
So a test can tell whether a picture lies where it should.
"""

import base64
import io
import json
import math
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import numpy as np
from PIL import Image
from pyproj import Transformer

WEST, SOUTH, EAST, NORTH = -10.0, 36.0, -6.0, 43.0  # where the layers lie
EDGE = 20037508.342789244
WORLD = f"<ows:LowerCorner>{WEST} {SOUTH}</ows:LowerCorner><ows:UpperCorner>{EAST} {NORTH}</ows:UpperCorner>"


def colour_at(lon: Any, lat: Any) -> Any:
    red = np.clip((np.asarray(lon) - WEST) / (EAST - WEST) * 255, 0, 255)
    green = np.clip((np.asarray(lat) - SOUTH) / (NORTH - SOUTH) * 255, 0, 255)
    return red, green


def picture(crs: str, box: tuple[float, float, float, float], width: int, height: int) -> bytes:
    west, south, east, north = box
    x = west + (np.arange(width) + 0.5) / width * (east - west)
    y = north - (np.arange(height) + 0.5) / height * (north - south)
    grid = np.meshgrid(x, y)
    if crs not in ("CRS:84", "EPSG:4326"):
        grid = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(*grid)
    lon, lat = grid
    red, green = colour_at(lon, lat)
    inside = (lon >= WEST) & (lon <= EAST) & (lat >= SOUTH) & (lat <= NORTH)
    pixels = np.stack([red, green, np.full_like(red, 40), inside * 255.0], axis=2)
    out = io.BytesIO()
    Image.fromarray(pixels.round().astype(np.uint8), "RGBA").save(out, "PNG")
    return out.getvalue()


def wms(url: str, systems: str, version: str = "1.3.0") -> str:
    codes = "".join(f"<CRS>{code}</CRS>" for code in systems.split())
    return f"""<?xml version="1.0"?>
<WMS_Capabilities version="{version}" xmlns="http://www.opengis.net/wms"
  xmlns:xlink="http://www.w3.org/1999/xlink">
 <Service><Name>WMS</Name><Title>Invented maps</Title><Abstract>Nothing here is real.</Abstract>
  <ContactInformation><ContactPersonPrimary><ContactOrganization>Office of Inventions
  </ContactOrganization></ContactPersonPrimary></ContactInformation>
  <Fees>none</Fees><AccessConstraints>CC BY 4.0</AccessConstraints><MaxWidth>300</MaxWidth></Service>
 <Capability><Request><GetMap><Format>image/jpeg</Format><Format>image/png</Format>
   <DCPType><HTTP><Get><OnlineResource xlink:href="{url}"/></Get></HTTP></DCPType></GetMap>
   <GetFeatureInfo><Format>text/html</Format><Format>application/json</Format></GetFeatureInfo>
  </Request>
  <Layer><Title>Invented maps</Title>{codes}
   <EX_GeographicBoundingBox><westBoundLongitude>{WEST}</westBoundLongitude>
    <eastBoundLongitude>{EAST}</eastBoundLongitude><southBoundLatitude>{SOUTH}</southBoundLatitude>
    <northBoundLatitude>{NORTH}</northBoundLatitude></EX_GeographicBoundingBox>
   <Attribution><Title>Office of Inventions</Title></Attribution>
   <Layer><Title>Land/water</Title>
    <Layer queryable="1"><Name>cover</Name><Title>Land cover 2020</Title>
     <Abstract>&lt;p&gt;Forest and &lt;b&gt;water&lt;/b&gt;&lt;/p&gt;</Abstract>
     <KeywordList><Keyword>land cover</Keyword></KeywordList>
     <Style><Name>plain</Name><Title>Plain</Title>
      <LegendURL><OnlineResource xlink:href="{url}/legend.png"/></LegendURL></Style>
     <Style><Name>dark</Name><Title>Dark</Title></Style></Layer>
    <Layer><Name>rain</Name><Title>Rain</Title>
     <Dimension name="time" units="ISO8601" default="2024-03-01">2024-01-01/2024-03-01/P1D</Dimension>
     <MaxScaleDenominator>1000000</MaxScaleDenominator></Layer>
   </Layer>
   <Layer><Name>roads</Name><Title>Roads</Title></Layer>
  </Layer></Capability></WMS_Capabilities>"""


def wmts(url: str) -> str:
    def matrices(first: int, left: str, scale: float, columns: int) -> str:
        return "".join(
            f"""<TileMatrix><ows:Identifier>{z}</ows:Identifier>
            <ScaleDenominator>{scale / 2**z}</ScaleDenominator><TopLeftCorner>{left}</TopLeftCorner>
            <TileWidth>256</TileWidth><TileHeight>256</TileHeight>
            <MatrixWidth>{columns * 2**z}</MatrixWidth><MatrixHeight>{2**z}</MatrixHeight></TileMatrix>"""
            for z in range(first, 10)
        )

    return f"""<Capabilities xmlns="http://www.opengis.net/wmts/1.0"
  xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:xlink="http://www.w3.org/1999/xlink" version="1.0.0">
 <ows:ServiceIdentification><ows:Title>Invented tiles</ows:Title></ows:ServiceIdentification>
 <ows:ServiceProvider><ows:ProviderName>Office of Inventions</ows:ProviderName></ows:ServiceProvider>
 <Contents>
  <Layer><ows:Title>Daily picture</ows:Title><ows:Identifier>daily</ows:Identifier>
   <ows:WGS84BoundingBox>{WORLD}</ows:WGS84BoundingBox>
   <Style isDefault="true"><ows:Identifier>default</ows:Identifier></Style><Format>image/png</Format>
   <Dimension><ows:Identifier>Time</ows:Identifier><Default>2024-05-02</Default>
    <Value>2024-01-01/2024-05-02/P1D</Value></Dimension>
   <TileMatrixSetLink><TileMatrixSet>web</TileMatrixSet></TileMatrixSetLink>
   <ResourceURL format="image/png" resourceType="tile"
    template="{url}/tiles/{{Time}}/{{TileMatrixSet}}/{{TileMatrix}}/{{TileRow}}/{{TileCol}}.png"/></Layer>
  <Layer><ows:Title>Only degrees</ows:Title><ows:Identifier>degrees</ows:Identifier>
   <ows:WGS84BoundingBox>{WORLD}</ows:WGS84BoundingBox><Style><ows:Identifier/></Style>
   <Format>image/png</Format>
   <TileMatrixSetLink><TileMatrixSet>degrees</TileMatrixSet></TileMatrixSetLink>
   <ResourceURL format="image/png" resourceType="tile"
    template="{url}/tiles/x/{{TileMatrixSet}}/{{TileMatrix}}/{{TileRow}}/{{TileCol}}.png"/></Layer>
  <TileMatrixSet><ows:Identifier>web</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857</ows:SupportedCRS>
   {matrices(0, f"-{EDGE} {EDGE}", 559082264.0287178, 1)}</TileMatrixSet>
  <TileMatrixSet><ows:Identifier>degrees</ows:Identifier>
   <ows:SupportedCRS>urn:ogc:def:crs:EPSG::4326</ows:SupportedCRS>
   {matrices(0, "90 -180", 279541132.0143589, 2)}</TileMatrixSet>
 </Contents></Capabilities>"""


def wfs(form: str) -> str:
    return f"""<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0"
  xmlns:ows="http://www.opengis.net/ows/1.1">
 <ows:ServiceIdentification><ows:Title>Invented places</ows:Title></ows:ServiceIdentification>
 <ows:OperationsMetadata><ows:Operation name="GetFeature"><ows:Parameter name="outputFormat">
  <ows:AllowedValues><ows:Value>{form}</ows:Value></ows:AllowedValues></ows:Parameter></ows:Operation>
 </ows:OperationsMetadata>
 <wfs:FeatureTypeList><wfs:FeatureType><wfs:Name>inv:wells</wfs:Name><wfs:Title>Wells</wfs:Title>
  <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::3763</wfs:DefaultCRS>
  <ows:WGS84BoundingBox>{WORLD}</ows:WGS84BoundingBox></wfs:FeatureType></wfs:FeatureTypeList>
</wfs:WFS_Capabilities>"""


WELLS = 2500


def well(i: int) -> tuple[float, float]:
    return WEST + 0.05 + (i % 50) * 0.075, SOUTH + 0.05 + (i // 50) * 0.13


def wells(query: dict[str, str], swapped: bool = False) -> list[tuple[int, float, float]]:
    found = [(i, *well(i)) for i in range(WELLS)]
    if box := query.get("bbox"):
        a, b, c, d = map(float, box.split(",")[:4])
        w, s, e, n = (b, a, d, c) if swapped else (a, b, c, d)
        found = [one for one in found if w <= one[1] <= e and s <= one[2] <= n]
    return found


def as_json(found: list[tuple[int, float, float]], **more: Any) -> bytes:
    features = [
        {"type": "Feature", "id": f"well.{i}", "properties": {"number": i, "depth": i / 10},
         "geometry": {"type": "Point", "coordinates": [lon, lat]}}
        for i, lon, lat in found
    ]  # fmt: skip
    return json.dumps({"type": "FeatureCollection", "features": features, **more}).encode()


def as_gml(found: list[tuple[int, float, float]], matched: int) -> bytes:
    rows = "".join(
        f"""<wfs:member><inv:wells gml:id="w{i}"><inv:number>{i}</inv:number><inv:geom>
        <gml:Point srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>{lat} {lon}</gml:pos></gml:Point>
        </inv:geom></inv:wells></wfs:member>"""
        for i, lon, lat in found
    )
    return f"""<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
      xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:inv="http://example.org/inv"
      numberMatched="{matched}" numberReturned="{len(found)}">{rows}</wfs:FeatureCollection>""".encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: "Server"

    def log_message(self, *args: Any) -> None:
        pass

    def reply(self, data: bytes, kind: str, status: int = 200, **headers: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        at = urlsplit(self.path)
        query = {name.lower(): value for name, value in parse_qsl(at.query)}
        self.server.asked.append(self.path)
        self.server.agents.add(self.headers.get("User-Agent", ""))
        if self.headers.get("Authorization"):
            self.server.signed.append(self.path)
        own = self.server.url
        if at.path.startswith("/switch/"):  # for trying what happens when a service goes away
            self.server.down = at.path.endswith("/off")
            self.reply(b"", "text/plain", 204)
            return
        if self.server.down:
            self.reply(b"", "text/plain", 503)
            return
        name = at.path.strip("/").split("/")
        what = query.get("request", "").lower()
        if name[0] == "secret":
            pair = base64.b64encode(b"ana:w\xc3\xa4sser").decode()
            if self.headers.get("Authorization") != f"Basic {pair}" and query.get("token") != "t0p":
                self.reply(b"", "text/plain", 401)
                return
            name = ["wms"]
        if name[0] == "repeating":  # writes the key that it was given into its links
            text = wms(f"{own}/wms", "EPSG:3857")
            signed = f"/legend.png?style=light&amp;token={query.get('token', '')}"
            self.reply(text.replace(f"{own}/wms/legend.png", f"{own}{signed}").encode(), "text/xml")
            return
        if name[0] == "away":
            self.reply(b"", "text/plain", 302, Location=query["to"])
        elif name[0] == "moved":
            self.reply(b"", "text/plain", 302, Location=f"/wms?{at.query}")
        elif name[0] in ("wms", "degrees", "steep") and query.get("service", "").upper() == "WMS":
            systems = {"wms": "EPSG:3857 CRS:84 EPSG:4326 EPSG:32629", "degrees": "EPSG:4326",
                       "steep": "EPSG:3763"}[name[0]]  # fmt: skip
            if what == "getcapabilities":
                self.reply(wms(f"{own}/{name[0]}", systems).encode(), "text/xml")
            elif what == "getmap":
                self.map(query)
            elif what == "getfeatureinfo":
                self.reply(as_json([(7, -8.0, 40.0)]), "application/json")
            else:
                self.reply(b"", "text/plain", 400)
        elif name[0] == "stored":  # a description on a server of its own, whatever one asks
            other = own.replace("127.0.0.1", "localhost")
            self.reply(wms(f"{other}/wms", "EPSG:3857").encode(), "text/xml")
        elif name[-1] == "legend.png":
            self.reply(picture("CRS:84", (WEST, SOUTH, EAST, NORTH), 20, 40), "image/png")
        elif name[0] == "wmts":
            self.reply(wmts(own).encode(), "application/xml")
        elif name[0] == "tiles":
            self.tile(name)
        elif name[0] == "xyz":
            z, x, y = int(name[1]), int(name[2]), int(name[3].partition(".")[0])
            self.square(z, x, y)
        elif name[0] in ("wfs", "gml"):
            self.shapes(name[0], what, query)
        elif name[0] in ("api", "stac"):
            self.api(name, query)
        elif name[0] == "arcgis":
            self.arcgis(name, query)
        elif name[0] == "page":
            self.reply(b"<!DOCTYPE html><html><body>Welcome</body></html>", "text/html")
        else:
            self.reply(b"", "text/plain", 404)

    def arcgis(self, name: list[str], query: dict[str, str]) -> None:
        """`rest/services` lists maps. Nature is a map, Relief is pictures, Cache is tiles."""
        name = name[3:]
        if len(name) < 2:
            page: Any = {"currentVersion": 11.1, "folders": [], "services": [
                {"name": "Nature", "type": "MapServer"}, {"name": "Relief", "type": "ImageServer"},
            ]}  # fmt: skip
        elif name[0] not in ("Nature", "Relief", "Cache"):
            page = {"error": {"code": 404, "message": "Service not found", "details": []}}
        elif len(name) == 2:
            page = esri_service(name[0])
        elif name[2] == "layers":
            page = {"layers": [
                {"id": 1, "name": "Parks", "description": "Green &amp; quiet", "copyrightText": "Parks office",
                 "extent": esri_extent(WEST, SOUTH, (WEST + EAST) / 2, NORTH)},
            ], "tables": []}  # fmt: skip
        elif name[2] in ("export", "exportImage"):
            box = [float(v) for v in query["bbox"].split(",")]
            width, height = (int(v) for v in query["size"].split(","))
            if query.get("layers") == "show:9":
                page = {"error": {"code": 400, "message": "Unknown layer", "details": []}}
            else:
                # Square pixels, whatever was asked for.
                side = max((box[2] - box[0]) / width, (box[3] - box[1]) / height)
                x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                across, up = side * width / 2, side * height / 2
                seen = (x - across, y - up, x + across, y + up)
                data = picture(f"EPSG:{query['imagesr']}", seen, width, height)
                self.reply(data, "image/png")
                return
        elif name[2] == "tile":
            self.square(int(name[3]), int(name[5]), int(name[4]))
            return
        elif name[2] == "identify":
            page = {"value": "412", "name": "Pixel"} if name[1] == "ImageServer" else {"results": [
                {"layerId": 1, "layerName": "Parks",
                 "attributes": {"NAME": "Old wood", "Shape": "Polygon", "OWNER": "Null", "SIZE": "12"}},
            ]}  # fmt: skip
        else:
            sign = base64.b64encode(picture("CRS:84", (WEST, SOUTH, EAST, NORTH), 20, 20)).decode()
            page = {"layers": [
                {"layerId": 1, "layerName": "Parks", "legend": [
                    {"label": text, "imageData": sign, "contentType": "image/png"}
                    for text in ("National", "Local")]},
                {"layerId": 2, "layerName": "Hidden", "legend": [{"label": "", "imageData": sign}]},
            ]}  # fmt: skip
        self.reply(json.dumps(page).encode(), "application/json")

    def map(self, query: dict[str, str]) -> None:
        crs = query["crs"]
        box = [float(v) for v in query["bbox"].split(",")]
        if crs in ("EPSG:4326",):
            box = [box[1], box[0], box[3], box[2]]
        width, height = int(query["width"]), int(query["height"])
        if width > 300:
            text = b"<ServiceExceptionReport><ServiceException>Too wide</ServiceException></ServiceExceptionReport>"
            self.reply(text, "text/xml")
            return
        self.reply(picture(crs, (box[0], box[1], box[2], box[3]), width, height), "image/png")

    def square(self, z: int, x: int, y: int) -> None:
        size = 2 * EDGE / 2**z
        box = (-EDGE + x * size, EDGE - (y + 1) * size, -EDGE + (x + 1) * size, EDGE - y * size)
        self.reply(picture("EPSG:3857", box, 256, 256), "image/png")

    def tile(self, name: list[str]) -> None:
        z, row, column = int(name[3]), int(name[4]), int(name[5].partition(".")[0])
        if name[2] == "web":
            self.square(z, column, row)
            return
        size = 180 / 2**z
        box = (
            -180 + column * size,
            90 - (row + 1) * size,
            -180 + (column + 1) * size,
            90 - row * size,
        )
        self.reply(picture("CRS:84", box, 256, 256), "image/png")

    def shapes(self, kind: str, what: str, query: dict[str, str]) -> None:
        if what == "getcapabilities":
            self.reply(
                wfs("application/json" if kind == "wfs" else "text/xml").encode(), "text/xml"
            )
            return
        found = wells(query, swapped=True)
        start, count = int(query.get("startindex", 0)), int(query.get("count", 100_000))
        page = found[start : start + count]
        if kind == "wfs":
            data = as_json(page, numberMatched=len(found), numberReturned=len(page))
            self.reply(data, "application/json")
        else:
            self.reply(as_gml(page, len(found)), "text/xml")

    def api(self, name: list[str], query: dict[str, str]) -> None:
        own, is_stac = f"{self.server.url}/{name[0]}", name[0] == "stac"
        if len(name) == 1:
            page: dict[str, Any] = {
                "title": "Invented API", "description": "Nothing is real",
                "links": [{"rel": "data", "href": f"{own}/collections", "type": "application/json"}],
            }  # fmt: skip
            if is_stac:
                page |= {"stac_version": "1.0.0", "type": "Catalog", "id": "x"}
        elif len(name) == 2:
            page = {"collections": [{
                "id": "wells", "title": "Wells", "description": "Deep ones", "license": "CC0-1.0",
                "extent": {"spatial": {"bbox": [[WEST, SOUTH, EAST, NORTH]]},
                           "temporal": {"interval": [["2020-01-01T00:00:00Z", None]]}},
                "links": [{"rel": "items", "href": f"{own}/collections/wells/items",
                           "type": "application/geo+json"}],
                **({"stac_version": "1.0.0", "type": "Collection"} if is_stac else {}),
            }], "links": []}  # fmt: skip
        else:
            limit, start = int(query.get("limit", 10)), int(query.get("offset", 0))
            if limit > 500:
                self.reply(b"{}", "application/json", 400)
                return
            found = wells(query)
            after = start + limit
            links = []
            if after < len(found):
                box = f"&bbox={query['bbox']}" if "bbox" in query else ""
                href = f"{own}/collections/wells/items?limit={limit}&offset={after}{box}"
                links = [{"rel": "next", "href": href}]
            self.reply(as_json(found[start:after], links=links), "application/geo+json")
            return
        self.reply(json.dumps(page).encode(), "application/json")


def esri_extent(west: float, south: float, east: float, north: float) -> dict[str, Any]:
    turn = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True).transform
    (x0, y0), (x1, y1) = turn(west, south), turn(east, north)
    return {"xmin": x0, "ymin": y0, "xmax": x1, "ymax": y1,
            "spatialReference": {"wkid": 102100, "latestWkid": 3857}}  # fmt: skip


def esri_service(name: str) -> dict[str, Any]:
    extent = esri_extent(WEST, SOUTH, EAST, NORTH)
    page: dict[str, Any] = {
        "currentVersion": 11.1, "serviceDescription": "<p>Nothing here is real.</p>",
        "copyrightText": "Office of Inventions", "fullExtent": extent, "maxImageWidth": 300,
        "maxImageHeight": 300, "spatialReference": extent["spatialReference"],
    }  # fmt: skip
    if name == "Relief":  # one picture for each year
        years = [946684800000, 1262304000000]  # 2000 and 2010
        return page | {
            "name": "Relief", "extent": extent, "pixelType": "U8", "bandCount": 1,
            "capabilities": "Image",
            "timeInfo": {"timeExtent": years, "defaultTimeInterval": 1,
                         "defaultTimeIntervalUnits": "esriTimeUnitsYears"},
        }  # fmt: skip
    page |= {"mapName": "Layers", "documentInfo": {"Title": "", "Author": "Office"}}
    if name == "Cache":
        lods = [{"level": z, "resolution": 2 * EDGE / 256 / 2**z, "scale": 1} for z in range(12)]
        return page | {
            "capabilities": "Map,TilesOnly", "singleFusedMapCache": True, "layers": [], "tables": [],
            "tileInfo": {"rows": 256, "cols": 256, "origin": {"x": -EDGE, "y": EDGE}, "lods": lods},
        }  # fmt: skip
    return page | {
        "capabilities": "Map,Query,Data", "tables": [],
        "layers": [
            {"id": 0, "name": "Protected", "parentLayerId": -1, "subLayerIds": [1, 2],
             "minScale": 5000000, "maxScale": 0},
            {"id": 1, "name": "Parks", "parentLayerId": 0, "subLayerIds": None, "minScale": 0,
             "maxScale": 1000},
            {"id": 2, "name": "Hidden", "parentLayerId": 0, "subLayerIds": None, "minScale": 1000000,
             "maxScale": 0},
        ],
    }  # fmt: skip


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.asked: list[str] = []
        self.agents: set[str] = set()
        self.signed: list[str] = []  # what was asked with a password
        self.down = False


@contextmanager
def running(port: int = 0) -> Iterator[Server]:
    server = Server(port)
    Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def tile_at(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2
    return int((lon + 180) / 360 * n), int(y * n)


if __name__ == "__main__":
    server = Server(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(server.url, flush=True)
    server.serve_forever()
