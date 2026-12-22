"""What every process must do before it uses GDAL, whether it reads files or writes them."""

import os

from osgeo import gdal, osr


def use_own_files() -> None:
    """The libraries misread accents in environment variables, for example when GeoDaCat is
    installed below C:/Users/José. Their own functions take the same folders correctly."""
    gdal.UseExceptions()  # for ogr and osr too
    if folder := os.environ.get("PROJ_DATA"):
        osr.SetPROJSearchPaths([folder])
    if folder := os.environ.get("GDAL_DATA"):
        gdal.SetConfigOption("GDAL_DATA", folder)
