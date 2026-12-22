"""What names, metadata and files say about the time that data are from."""

from pathlib import Path

import pytest
from osgeo import gdal

from geodacat.catalog import dates
from geodacat.extract import raster


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # days
        ("ortho_2019-05-31", "2019-05-31"), ("img_2021-03-05", "2021-03-05"),
        ("S2A_20230714T112121", "2023-07-14"), ("carta_14-03-2005", "2005-03-14"),
        ("carta_14.03.2005", "2005-03-14"), ("levantamento_05-05-2005", "2005-05-05"),
        ("map_03-04-2005", "2005"),  # March for some, April for others
        ("scan_1932-07-01", "1932-07-01"), ("no_19320701", None), ("x_2019-02-30", "2019"),
        # months
        ("rain_2019-07", "2019-07"), ("rain_2019_07", "2019-07"), ("ndvi_07-2019", "2019-07"),
        ("rain_2019-13", "2019"), ("tile_200010", None), ("v2_07_2019", "2019"),
        # periods
        ("from_20190101_to_20191231", "2019-01-01/2019-12-31"),
        ("cover_2001-2010", "2001/2010"), ("cover_2001_2010", "2001/2010"),
        ("rain_2019-07_2020-06", "2019-07/2020-06"), ("orto-2015-2018", "2015/2018"),
        ("cover_2010-2001", "2010"), ("a_2001_roads_2010", "2010"), ("2001 2005 2010", "2010"),
        # years, and what only looks like one
        ("Lisboa_DTM_2019", "2019"), ("censos1991", "1991"), ("2004 roads", "2004"),
        ("grid_2000m", None), ("tile_2000x2000", None), ("height_1000-2000m", None),
        ("height_1950-2000m", None), ("dtm-2019-10m", "2019"),
        ("dtm_2019_10m", "2019"), ("ortho_2019_10cm", "2019"), ("ortho_2019_05_10m", "2019"),
        ("id_120195", None), ("plan_2050", None), ("v2", None),
        ("id_20191399", None),
        # years that are names
        ("Natura2000_2021", "2021"), ("N2000", None), ("natura_2000", None),
        ("roads_ETRS1989_2019", "2019"), ("limites_SIRGAS2000", None), ("plan2000", "2000"),
        ("NUTS_01M_2021", "2021"), ("CNTR_2020_01M", "2020"),
    ],
)  # fmt: skip
def test_names(name: str, expected: str | None) -> None:
    assert dates.span_in(name) == expected


def test_six_digits_are_a_month_when_the_year_is_confirmed() -> None:
    assert dates.when("tile_200010", [], []) is None
    assert dates.when("rain_201907", ["2019"], []) == ("2019-07", "name")
    assert dates.when("rain_201907", ["2018"], []) == ("2018", "folder")
    assert dates.when("rain_201907", [], ["2019-08-02"]) == ("2019-07", "name")


def test_what_counts_first() -> None:
    assert dates.when("dtm_2019", ["2010"], ["2021-06-30"], "2018/2019") == (
        "2018/2019", "metadata",
    )  # fmt: skip
    assert dates.when("dtm_2019", ["2010"], ["2021-06-30"]) == ("2019", "name")
    # The day in metadata may be that of the publication.
    assert dates.when("dtm", ["2010", "v2"], ["2021-06-30"]) == ("2021", "metadata")
    assert dates.when("dtm", ["2010", "2012-05", "old"], []) == ("2012-05", "folder")
    assert dates.when("dtm", ["maps"], []) is None


def test_archives_ordered_by_date() -> None:
    assert dates.when("dtm", ["photos", "2019", "07", "14", "raw"], []) == (
        "2019-07-14", "folder",
    )  # fmt: skip
    assert dates.when("dtm", ["2019", "07"], []) == ("2019-07", "folder")
    assert dates.when("dtm", ["2019", "44"], []) == ("2019", "folder")
    assert dates.when("dtm", ["2019", "02", "31"], []) == ("2019", "folder")
    assert dates.when("dtm", ["2019", "07", "2012"], []) == ("2012", "folder")  # the closest


def test_the_ends_of_a_date() -> None:
    ends = {d: (dates.first_day(d), dates.last_day(d)) for d in ("2024", "2024-02", "2023-02")}
    assert ends == {
        "2024": ("2024-01-01", "2024-12-31"), "2024-02": ("2024-02-01", "2024-02-29"),
        "2023-02": ("2023-02-01", "2023-02-28"),
    }  # fmt: skip
    assert dates.first_day("2001-05/2010") == "2001-05-01"
    assert dates.last_day("2001-05/2010") == "2010-12-31"
    assert dates.last_day("2015-06-23/..") == dates.LAST


@pytest.mark.parametrize(
    "text", ["2023-02-29", "2005-13", "0077", "05", "2010/2001", "x", "../2010"]
)
def test_dates_that_do_not_exist(text: str) -> None:
    assert not dates.is_right(text)


def test_layers_of_web_services() -> None:
    def time(*values: str) -> str | None:
        return dates.of_layer({"time": {"default": values[-1], "values": list(values)}})

    assert time("2000-02-24/2026-12-20/P1D") == "2000-02-24/2026-12-20"
    assert time("2018-01-01T00:00:00Z", "2019-01-01T00:00:00Z") == "2018-01-01/2019-01-01"
    assert time("2018-01-01") == "2018-01-01"
    assert time("current") is None
    assert dates.of_layer({"period": ["2015-06-23T00:00:00Z", None]}) == "2015-06-23/.."
    assert dates.of_layer({"period": [None, None]}) is None
    assert dates.of_layer({}) is None


def test_time_axes() -> None:
    assert dates.counted("days since 1900-01-01", "", [0, 31]) == "1900-01-01/1900-02-01"
    assert dates.counted("hours since 1970-01-01 00:00:00", "standard", [24.0]) == "1970-01-02"
    assert dates.counted("months since 2001-01-15", "", [0, 13]) == "2001-01/2002-02"
    # A year of 365 days: counting them as usual would be off by weeks after a century.
    assert dates.counted("days since 1850-01-01", "noleap", [0, 365 * 100]) == "1850/1950"
    assert dates.counted("days since 0001-01-01", "", [1.0]) is None  # not a date of our time
    assert dates.counted("days since 1900-01-01", "", [1e12]) is None
    assert dates.counted("K", "", [1.0]) is None


def test_climate_files_know_their_time(tmp_path: Path) -> None:
    made = gdal.GetDriverByName("MEM").Create("", 4, 4, 3, gdal.GDT_Float32)
    made.SetGeoTransform((-9, 1, 0, 42, 0, -1))
    made.SetMetadata({
        "NETCDF_DIM_EXTRA": "{time}", "NETCDF_DIM_time_DEF": "{3,6}",
        "NETCDF_DIM_time_VALUES": "{0,31,59}", "time#units": "days since 2001-01-01",
        "time#calendar": "standard",
    })  # fmt: skip
    path = tmp_path / "rain.nc"
    gdal.GetDriverByName("netCDF").CreateCopy(str(path), made)
    with gdal.OpenEx(str(path), gdal.OF_RASTER) as ds:
        bands = [ds.GetRasterBand(i + 1) for i in range(ds.RasterCount)]
        assert raster.period_of(ds, bands) == "2001-01-01/2001-03-01"
