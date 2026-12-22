"""Write print strips directly to a GeoTIFF or a disk-backed JPEG input."""

import mmap
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryFile
from typing import Any, cast

from osgeo import gdal, osr
from PIL import Image

from geodacat.composer import draw, pages
from geodacat.composer.model import MapDocument
from geodacat.geometry import reference
from geodacat.libraries import use_own_files


def tiff(
    out: Path,
    pieces: Iterable[draw.Array],
    columns: int,
    rows: int,
    dpi: int,
    document: MapDocument,
    layout: pages.Layout,
    texts: dict[str, str],
    alpha: bool,
) -> None:
    use_own_files()
    bands = 4 if alpha else 3
    with gdal.GetDriverByName("GTiff").Create(
        str(out),
        columns,
        rows,
        bands,
        gdal.GDT_Byte,
        options=["COMPRESS=DEFLATE", "PREDICTOR=2", "PHOTOMETRIC=RGB", "BLOCKYSIZE=64"],
    ) as ds:
        if alpha:
            ds.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
        ds.SetMetadataItem("TIFFTAG_XRESOLUTION", str(dpi))
        ds.SetMetadataItem("TIFFTAG_YRESOLUTION", str(dpi))
        ds.SetMetadataItem("TIFFTAG_RESOLUTIONUNIT", "2")
        for key, tag in (
            ("Title", "DOCUMENTNAME"),
            ("Author", "ARTIST"),
            ("Description", "IMAGEDESCRIPTION"),
            ("Software", "SOFTWARE"),
        ):
            if texts[key]:
                ds.SetMetadataItem("TIFFTAG_" + tag, texts[key])
        first = next((f for f in document.frames if f.role == "map"), None)
        if first:
            frame = layout.frames[first.id]
            ref = reference(frame.crs)
            if ref and ref.crs.is_projected:
                srs = osr.SpatialReference()
                srs.ImportFromWkt(ref.crs.to_wkt())
                ds.SetSpatialRef(srs)
                dx, dy = frame.unit
                left, _, _, top = frame.bounds
                box = layout.placed[first.id]
                step = draw.INCH / dpi
                ds.SetGeoTransform(
                    (left - box.x * dx, step * dx, 0, top + box.y * dy, 0, -step * dy)
                )
        y = 0
        for piece in pieces:
            for i in range(bands):
                ds.GetRasterBand(i + 1).WriteArray(piece[:, :, i], 0, y)
            ds.FlushCache()
            y += len(piece)


def jpeg(
    out: Path,
    pieces: Iterable[draw.Array],
    columns: int,
    rows: int,
    dpi: int,
    texts: dict[str, str],
) -> None:
    with TemporaryFile(dir=out.parent) as temp:
        for piece in pieces:
            temp.write(piece.tobytes())
        temp.flush()
        with mmap.mmap(temp.fileno(), 0, access=mmap.ACCESS_READ) as data:
            image = Image.frombuffer("RGBX", (columns, rows), cast(Any, data), "raw", "RGBX", 0, 1)
            try:
                notes = "\n".join(v for v in texts.values() if v)
                image.save(
                    out, "JPEG", quality=94, subsampling=0, dpi=(dpi, dpi), comment=notes.encode()
                )
            finally:
                image.close()
