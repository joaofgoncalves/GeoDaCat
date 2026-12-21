"""Reduce the public Natural Earth 10m admin-0 countries GeoJSON to outlines for printing.

Run with pixi run python scripts/locator_data.py build/ne10.geojson using the downloaded
asset from https://github.com/nvkelso/natural-earth-vector/tree/master/geojson.
"""

import gzip
import sys
from pathlib import Path

import shapely

if __name__ == "__main__":
    countries = shapely.from_geojson(Path(sys.argv[1]).read_bytes())
    pieces = shapely.get_parts(shapely.get_parts(countries))
    # Preserve small islands while removing detail finer than about 300 metres.
    pieces = shapely.simplify(pieces, 0.003)
    shapes = shapely.geometrycollections(pieces)
    target = Path("server/geodacat/composer/countries.wkb.gz")
    target.write_bytes(gzip.compress(shapely.to_wkb(shapes), mtime=0))
