"""The formats GeoDaCat looks for. The crawler, the readers and the interface all use this list."""

from dataclasses import dataclass
from typing import Literal

from geodacat.online.address import KINDS


@dataclass(frozen=True)
class Format:
    name: str
    suffixes: tuple[str, ...]
    # With GDAL as raster, vector or both. `own`: with a reader in `extract/` of its own.
    reads: Literal["raster", "vector", "both", "own"]
    # Can hold several datasets with names of their own.
    container: bool = False
    # Often something else entirely (.json, .csv): then it is left out instead of reported.
    ambiguous: bool = False
    options: tuple[str, ...] = ()


# Without WRITE_GFS=NO, GDAL saves what it learns about a GML file next to that file.
FORMATS = (
    Format("GeoTIFF", (".tif", ".tiff", ".btf"), "raster"),
    Format("JPEG 2000", (".jp2", ".j2k"), "raster"),
    Format("NetCDF", (".nc", ".nc4", ".cdf"), "raster", container=True),
    Format("HDF5", (".h5", ".hdf5", ".he5"), "raster", container=True, ambiguous=True),
    Format("HDF4", (".hdf", ".hdf4", ".he4"), "raster", container=True, ambiguous=True),
    Format("GRIB", (".grib", ".grib2", ".grb", ".grb2"), "raster"),
    Format("Virtual dataset", (".vrt",), "both"),
    Format("ASCII grid", (".asc",), "raster", ambiguous=True),
    Format("Erdas Imagine", (".img",), "raster", ambiguous=True),
    Format("Raw raster", (".bil", ".bip", ".bsq", ".flt"), "raster"),
    Format("SRTM height", (".hgt",), "raster"),
    Format("DTED", (".dt0", ".dt1", ".dt2"), "raster"),
    Format("Surfer or GMT grid", (".grd",), "raster", ambiguous=True),
    Format("Image with position", (".jpg", ".jpeg", ".png", ".bmp", ".gif"), "raster"),
    Format("Satellite scene", (), "own"),
    Format("Esri grid", (), "raster"),
    Format("MBTiles", (".mbtiles",), "both"),
    Format("PMTiles", (".pmtiles",), "both", ambiguous=True),
    Format("GeoPackage", (".gpkg",), "both", container=True),
    Format("SpatiaLite", (".sqlite", ".spatialite"), "vector", container=True, ambiguous=True),
    Format("Shapefile", (".shp",), "vector"),
    Format("File geodatabase", (".gdb",), "both", container=True),
    Format("GeoJSON", (".geojson", ".json", ".geojsonl"), "vector", ambiguous=True),
    Format("TopoJSON", (".topojson",), "vector"),
    Format("FlatGeobuf", (".fgb",), "vector"),
    Format("GeoParquet", (".parquet", ".geoparquet"), "vector", ambiguous=True),
    Format("KML", (".kml", ".kmz"), "vector", container=True),
    Format("GML", (".gml",), "vector", container=True, options=("WRITE_GFS=NO",)),
    Format("GPX", (".gpx",), "vector", container=True),
    Format("CSV", (".csv", ".tsv"), "vector", ambiguous=True),
    Format("MapInfo", (".tab", ".mif"), "vector", ambiguous=True),
    Format("LAS point cloud", (".las", ".laz"), "own", ambiguous=True),
    Format("E57", (".e57",), "own"),
    Format("Wavefront OBJ", (".obj",), "own", ambiguous=True),
    Format("PLY", (".ply",), "own", ambiguous=True),
    Format("STL", (".stl",), "own", ambiguous=True),
    Format("glTF", (".glb", ".gltf"), "own"),
    Format("CityJSON", (".city.json", ".city.jsonl"), "own"),
    Format("3D Tiles", (), "own"),
    Format("QGIS project", (".qgz", ".qgs"), "own"),
    Format("ArcGIS project", (".aprx", ".mapx", ".lyrx"), "own"),
    Format("ArcMap document", (".mxd",), "own"),
    Format("DXF", (".dxf",), "vector"),
    Format("PostGIS", (), "own"),
    *(Format(name, (), "own") for name in KINDS.values()),  # layers of web services
    Format("DWG", (".dwg",), "own"),
    Format("IFC", (".ifc",), "own"),
    Format("ECW", (".ecw",), "own"),
    Format("MrSID", (".sid",), "own"),
)

BY_NAME = {f.name: f for f in FORMATS}
BY_SUFFIX = {suffix: f for f in FORMATS for suffix in f.suffixes}
